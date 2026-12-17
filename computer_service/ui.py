"""Windows UI Automation helpers (uiautomation package). The tree walking is plain Python so it can be tested anywhere."""
from collections import deque


class ActionError(Exception):
    """A clean, user-readable failure (becomes status 'failed')."""


def _auto():
    try:
        import uiautomation as auto
        return auto
    except Exception:
        raise ActionError("Windows UI Automation is not available here (needs Windows and: pip install uiautomation).")


def describe_control(c):
    return {"type": str(getattr(c, "ControlTypeName", "") or "").replace("Control", ""),
            "name": str(getattr(c, "Name", "") or "")[:80],
            "id": str(getattr(c, "AutomationId", "") or "")[:60]}


def walk(root, max_depth=2, max_items=60, stop_at=(), max_seconds=0):
    """Breadth-first list of controls below root: [(depth, control)], capped.
    A control whose type is in stop_at is listed but not opened. max_seconds > 0 stops the walk when the time is up."""
    import time
    end = time.time() + max_seconds if max_seconds else 0
    out, q = [], deque((ch, 1) for ch in (root.GetChildren() or []))
    while q and len(out) < max_items and not (end and time.time() > end):
        c, d = q.popleft()
        out.append((d, c))
        if d < max_depth and str(getattr(c, "ControlTypeName", "") or "") not in stop_at:
            q.extend((ch, d + 1) for ch in (c.GetChildren() or []))
    return out


_HOLDERS = ("PaneControl", "WindowControl", "GroupControl", "CustomControl", "DocumentControl")


def find_page(root, max_depth=16, max_nodes=700):
    """The web page of a browser is a Document control that sits under many layers of panes, much deeper than walk() looks, so the
    page's buttons and links were never found. Open only the layers that can hold it (never the toolbar buttons) and stop at the first Document."""
    q, seen = deque((ch, 1) for ch in (root.GetChildren() or [])), 0
    while q and seen < max_nodes:
        c, d = q.popleft()
        seen += 1
        t = str(getattr(c, "ControlTypeName", "") or "")
        if t == "DocumentControl":
            return c
        if d < max_depth and t in _HOLDERS:
            q.extend((ch, d + 1) for ch in (c.GetChildren() or []))
    return None


def walk_page(root, max_depth=9, max_items=900, page_depth=24, page_items=2500, page_seconds=4.0):
    """walk(), plus the inside of the page when the window is a browser: [(depth, control)]. The toolbar is walked as before; the page gets its own,
    deeper walk with a time limit, so a huge page can never hold a command for more than a few seconds."""
    out = walk(root, max_depth, max_items, stop_at=("DocumentControl",))
    try:
        doc = find_page(root)
    except Exception:
        doc = None
    if doc is not None:
        out.extend((max_depth + d, c) for d, c in walk(doc, page_depth, page_items, max_seconds=page_seconds))
    return out


def find_matches(root, name="", automation_id="", control_type="", max_depth=6, limit=200):
    n, a, t = name.strip().lower(), automation_id.strip().lower(), control_type.strip().lower()
    if not (n or a):
        raise ActionError("give a control name or automation_id")
    found = []
    for _, c in walk(root, max_depth, limit):
        d = describe_control(c)
        if n and d["name"].strip().lower() != n:
            continue
        if a and d["id"].strip().lower() != a:
            continue
        if t and d["type"].lower() != t:
            continue
        found.append(c)
    return found


def find_window(title):
    auto = _auto()
    title = (title or "").strip()
    if not title:
        raise ActionError("window_title is required")
    w = auto.WindowControl(searchDepth=1, SubName=title)
    if not w.Exists(2, 0.2):
        raise ActionError(f"no open window with '{title}' in its title")
    return w


def list_windows():
    auto = _auto()
    titles = []
    for w in auto.GetRootControl().GetChildren():
        nm = str(getattr(w, "Name", "") or "").strip()
        if nm:
            titles.append(nm[:90])
    return {"windows": titles[:40]}


def ui_inspect(window_title, depth=2, max_items=60):
    w = find_window(window_title)
    depth, max_items = max(1, min(int(depth), 4)), max(1, min(int(max_items), 120))
    items = [dict(describe_control(c), depth=d) for d, c in walk(w, depth, max_items)]
    return {"window": str(w.Name)[:90], "controls": items, "count": len(items)}


def ui_click(window_title, name="", automation_id="", control_type=""):
    w = find_window(window_title)
    m = find_matches(w, name, automation_id, control_type)
    if not m:
        raise ActionError("no control matched; run ui_inspect to see the real names")
    if len(m) > 1:
        raise ActionError(f"{len(m)} controls matched; add automation_id or control_type to be exact")
    c = m[0]
    try:
        c.GetInvokePattern().Invoke()
        how = "invoke"
    except Exception:
        c.Click(simulateMove=False)
        how = "click"
    return {"clicked": describe_control(c), "how": how}


# ------------------------------------------------------------------ Phase 7: keyboard, typing, scrolling, focus, media
# pyautogui and the Windows foreground-window calls are only touched inside these functions, so tests can replace them.
import ctypes
import sys

from . import policy

MAX_TYPE = 2000


def _pag():
    try:
        import pyautogui
        pyautogui.FAILSAFE = True    # mouse in a screen corner aborts, as an extra safety net
        pyautogui.PAUSE = 0.02
        return pyautogui
    except Exception:
        raise ActionError("keyboard control is not available here (needs Windows and: pip install pyautogui).")


def foreground_title():
    """Title of the window that has the focus right now ('' if unknown)."""
    if sys.platform != "win32":
        return ""
    try:
        u = ctypes.windll.user32
        h = u.GetForegroundWindow()
        n = u.GetWindowTextLengthW(h)
        buf = ctypes.create_unicode_buffer(n + 1)
        u.GetWindowTextW(h, buf, n + 1)
        return buf.value
    except Exception:
        return ""


def _foreground_center():
    try:
        class R(ctypes.Structure):
            _fields_ = [("l", ctypes.c_long), ("t", ctypes.c_long), ("r", ctypes.c_long), ("b", ctypes.c_long)]
        u = ctypes.windll.user32
        r = R()
        u.GetWindowRect(u.GetForegroundWindow(), ctypes.byref(r))
        return (r.l + r.r) // 2, (r.t + r.b) // 2
    except Exception:
        return None


def guard_foreground(title=None):
    """Refuse to send keys or text into a shell, admin tool or security prompt."""
    t = foreground_title() if title is None else title
    if policy.window_blocked(t):
        raise ActionError(f"the active window '{t[:50]}' is a system tool; keys and typing are not sent there")
    return t


def check_hotkey(a):
    norm = policy.normalise_keys(a.get("keys", ""))
    why = policy.key_never(norm)
    if why:
        raise ActionError(why)
    return norm


def check_type(a):
    txt = str(a.get("text", ""))
    if not txt.strip():
        raise ActionError("nothing to type")
    if len(txt) > MAX_TYPE:
        raise ActionError(f"too long to type in one go ({len(txt)} characters, limit {MAX_TYPE})")


def ui_hotkey(keys):
    norm = check_hotkey({"keys": keys})
    title = guard_foreground()
    _pag().hotkey(*norm.split("+"))
    return {"sent": norm, "window": title[:80]}


def ui_type(text, window_title="", pag=None, clip=None):
    """Type into the active window (or focus `window_title` first). Plain text is typed key by key;
    anything with non-ASCII letters (Telugu, accents) is pasted through the clipboard, which is restored afterwards."""
    check_type({"text": text})
    if window_title:
        focus_window(window_title)
    title = guard_foreground()
    pag = pag or _pag()
    text = str(text)
    if text.isascii():
        pag.write(text, interval=0.005)
        how = "typed"
    else:
        clip = clip or _Clipboard()
        old = clip.get()
        clip.set(text)
        try:
            pag.hotkey("ctrl", "v")
        finally:
            clip.set(old or "")
        how = "pasted"
    return {"how": how, "characters": len(text), "window": title[:80]}


class _Clipboard:
    """Text clipboard through tkinter (standard library, handles Unicode)."""
    def _root(self):
        import tkinter
        r = tkinter.Tk()
        r.withdraw()
        return r

    def get(self):
        r = self._root()
        try:
            return r.clipboard_get()
        except Exception:
            return ""
        finally:
            r.destroy()

    def set(self, text):
        r = self._root()
        try:
            r.clipboard_clear()
            r.clipboard_append(text)
            r.update()
        finally:
            r.destroy()


def ui_scroll(direction="down", amount=5, pag=None):
    """Scroll the window that has the focus (the mouse is moved to its centre first)."""
    d = str(direction or "down").lower()
    if d not in ("up", "down", "top", "bottom"):
        raise ActionError("direction must be up, down, top or bottom")
    guard_foreground()
    pag = pag or _pag()
    c = _foreground_center()
    if c:
        pag.moveTo(*c)
    if d in ("top", "bottom"):
        pag.hotkey("ctrl", "home" if d == "top" else "end")
        return {"scrolled": d}
    n = max(1, min(int(amount or 5), 30))
    pag.scroll(n * 120 if d == "up" else -n * 120)
    return {"scrolled": d, "notches": n}


def focus_window(window_title):
    w = find_window(window_title)
    if policy.window_blocked(str(w.Name)):
        raise ActionError(f"'{str(w.Name)[:50]}' is a system tool and is not brought forward")
    try:
        w.SetActive()
    except Exception:
        w.SetFocus()
    return {"focused": str(w.Name)[:90]}


def media_key(key, pag=None):
    k = str(key or "").strip().lower()
    if k not in policy.MEDIA_KEYS:
        raise ActionError("only play/pause, next, previous, stop and volume keys are allowed")
    (pag or _pag()).press(k)
    return {"pressed": k}
