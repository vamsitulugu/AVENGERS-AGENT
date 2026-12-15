"""Phase 46 - DESK HANDS: find, open and delete files/folders BY NAME, and open/close apps, websites and folders by voice.

Why: "delete the folder IOS on my desktop" used to take six tries and removed a FILE named IOS, because the name was never
looked up properly (the Desktop is often inside OneDrive) and the file/folder difference was ignored. Now:

  find_target     looks in the REAL Desktop/Documents/Downloads/Pictures/Music/Videos folders (OneDrive-aware), ranks exact name
                  first, respects the words "file" / "folder", and ASKS when two different things match. It never guesses.
  open_target     opens the found file or folder (or a website / app) and checks that it really opened.
  delete_target   asks you first (showing file or folder, size, full path), sends it to the RECYCLE BIN (undo is possible),
                  then CHECKS it is gone and that nothing else changed.
  close_target    closes an app, a website tab or a folder window politely (like the X button, never a force-kill). Apps with
                  unsaved work, editors, Office and browsers ask first; if an app shows a "save?" box it is left alone.

Turn off with AVENGERS_DESK=0. Pure logic (matching, ranking, rules) is unit-tested in tests/test_desk_hands.py.
"""
import difflib
import os
import re
import sys
import time
from pathlib import Path

WIN = sys.platform == "win32"

# ------------------------------------------------------------------ where things live
KNOWN = {  # spoken place -> (known-folder name, plain fallback under the home folder)
    "desktop": "Desktop", "documents": "Documents", "downloads": "Downloads",
    "pictures": "Pictures", "music": "Music", "videos": "Videos",
}
PLACE_WORDS = {"desktop": "desktop", "downloads": "downloads", "download": "downloads", "documents": "documents", "document": "documents",
               "pictures": "pictures", "photos": "pictures", "music": "music", "videos": "videos"}
_FOLDERID = {"Desktop": "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}", "Documents": "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}",
             "Downloads": "{374DE290-123F-4565-9164-39C4925E467B}", "Pictures": "{33E28130-4E1E-4676-835A-98395C3BC3BB}",
             "Music": "{4BD8D571-6D19-48D3-BE97-422220080E43}", "Videos": "{18989B1D-99B5-42FB-8D03-CE73D4B2BC5D}"}


def _known_folder(name):
    """The real path of a Windows known folder (follows OneDrive redirection). None when not on Windows or on any error."""
    if not WIN:
        return None
    try:
        import ctypes
        from ctypes import wintypes
        guid = ctypes.c_byte * 16

        class GUID(ctypes.Structure):
            _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]
        import uuid
        u = uuid.UUID(_FOLDERID[name])
        g = GUID(u.time_low, u.time_mid, u.time_hi_version, (ctypes.c_ubyte * 8)(*(u.bytes[8:])))
        out = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(out)) != 0:
            return None
        p = Path(out.value)
        ctypes.windll.ole32.CoTaskMemFree(out)
        return p if p.exists() else None
    except Exception:
        return None


def place_paths(home, place):
    """Every real folder for one spoken place (the redirected OneDrive one first), existing ones only."""
    name = KNOWN[place]
    found = []
    kf = _known_folder(name)
    if kf:
        found.append(kf)
    found.append(Path(home) / name)
    try:   # OneDrive, OneDrive - Personal, OneDrive - Company ...
        for od in sorted(Path(home).glob("OneDrive*")):
            found.append(od / name)
    except OSError:
        pass
    out, seen = [], set()
    for p in found:
        try:
            if p.is_dir() and str(p).lower() not in seen:
                seen.add(str(p).lower())
                out.append(p)
        except OSError:
            pass
    return out


def search_roots(home, place=None):
    """[(folder, depth)]: the place the person named (deep), or the usual places (Desktop first), then the home folder (shallow)."""
    roots = []
    places = [place] if place else ["desktop", "documents", "downloads", "pictures", "music", "videos"]
    for pl in places:
        for p in place_paths(home, pl):
            roots.append((p, 3 if place else 2))
    if not place:
        roots.append((Path(home), 1))
    return roots


# ------------------------------------------------------------------ matching (pure)
def norm(s):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]+", " ", str(s or "").lower())).strip()


def name_score(query, entry_name, is_dir):
    """0..1 how well a spoken name matches a real file/folder name. Exact beats stem beats starts-with beats words beats fuzzy."""
    q = norm(query)
    full = norm(entry_name)
    stem = norm(entry_name if is_dir else Path(entry_name).stem)
    if not q or not full:
        return 0.0
    if q == full:
        return 1.0
    if q == stem:
        return 0.97
    if q.replace(" ", "") == stem.replace(" ", ""):
        return 0.95        # "i o s" / "my resume" vs "MyResume"
    if stem.startswith(q) and len(q) >= 3:
        return 0.86 - min(0.1, (len(stem) - len(q)) / 200)
    qw = q.split()
    if len(qw) >= 1 and all(w in stem.split() or (len(w) >= 3 and any(x.startswith(w) for x in stem.split())) for w in qw) and len(q) >= 3:
        return 0.80 - min(0.1, (len(stem) - len(q)) / 200)
    r = difflib.SequenceMatcher(None, q, stem).ratio()
    return r * 0.9 if r >= 0.84 else 0.0     # small mishearing only ("downlods", "resumee")


SKIP_NAMES = {"desktop.ini", "thumbs.db", ".ds_store"}
SKIP_DIRS = {"appdata", "node_modules", ".git", ".venv", "venv", "__pycache__", "$recycle.bin", "site-packages"}


def scan(roots, limit=6000, lister=None):
    """Yield (Path, is_dir, depth, root_index). Depth-limited, skips junk folders. `lister` is injectable for tests."""
    count = 0
    for ri, (root, depth) in enumerate(roots):
        stack = [(Path(root), 0)]
        while stack:
            cur, d = stack.pop()
            try:
                items = list(lister(cur)) if lister else list(os.scandir(cur))
            except OSError:
                continue
            for it in items:
                nm = it.name
                if nm.lower() in SKIP_NAMES:
                    continue
                try:
                    isd = it.is_dir()
                except OSError:
                    continue
                count += 1
                if count > limit:
                    return
                yield Path(it.path), isd, d, ri
                if isd and d + 1 < depth and nm.lower() not in SKIP_DIRS and not nm.startswith("."):
                    stack.append((Path(it.path), d + 1))


def rank(query, entries, kind=None):
    """entries from scan() -> [(score, Path, is_dir)] best first. kind = 'file' | 'folder' | None (words the person said)."""
    out = []
    for path, isd, depth, ri in entries:
        s = name_score(query, path.name, isd)
        if s <= 0:
            continue
        if kind == "folder" and not isd:
            s *= 0.35
        elif kind == "file" and isd:
            s *= 0.35
        s -= depth * 0.03 + ri * 0.01            # nearer to the top and earlier places win ties
        out.append((round(s, 4), path, isd))
    out.sort(key=lambda x: (-x[0], len(str(x[1]))))
    return out


MIN_SCORE = 0.62


def pick(ranked, ambiguity=0.05):
    """-> ('one', (score, path, is_dir)) | ('ask', [options]) | ('none', None). Different things with near-equal scores are never guessed."""
    good = [r for r in ranked if r[0] >= MIN_SCORE]
    if not good:
        return "none", None
    best = good[0]
    close = [r for r in good[1:6] if best[0] - r[0] < ambiguity and str(r[1]).lower() != str(best[1]).lower()]
    if close:
        return "ask", [best] + close
    return "one", best


def describe(path, is_dir):
    kind = "folder" if is_dir else "file"
    try:
        if is_dir:
            n = size = 0
            for q in Path(path).rglob("*"):
                try:
                    if q.is_file():
                        n += 1
                        size += q.stat().st_size
                except OSError:
                    pass
                if n > 20000:
                    break
            return f"{kind} with {n}{'+' if n > 20000 else ''} file{'s' if n != 1 else ''}, {_human(size)}"
        return f"{kind}, {_human(Path(path).stat().st_size)}"
    except OSError:
        return kind


def _human(n):
    for unit in ("bytes", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "bytes" else f"{n:.1f} {unit}"
        n /= 1024.0


def spoken_options(options):
    return "; ".join(f"{'folder' if d else 'file'} {p.name} in {p.parent.name or p.parent}" for _s, p, d in options[:4])


# ------------------------------------------------------------------ websites (pure)
SITES = {
    "youtube": "https://www.youtube.com", "google": "https://www.google.com", "gmail": "https://mail.google.com",
    "github": "https://github.com", "instagram": "https://www.instagram.com", "facebook": "https://www.facebook.com",
    "linkedin": "https://www.linkedin.com", "netflix": "https://www.netflix.com", "wikipedia": "https://www.wikipedia.org",
    "amazon": "https://www.amazon.in", "flipkart": "https://www.flipkart.com", "chatgpt": "https://chatgpt.com",
    "reddit": "https://www.reddit.com", "stack overflow": "https://stackoverflow.com",
    "stackoverflow": "https://stackoverflow.com", "google maps": "https://maps.google.com",
    "google drive": "https://drive.google.com", "twitter": "https://x.com",
    "whatsapp web": "https://web.whatsapp.com", "google docs": "https://docs.google.com", "vercel": "https://vercel.com",
    "hotstar": "https://www.hotstar.com", "prime video": "https://www.primevideo.com",
}
_DOMAIN = re.compile(r"^(?:https?://)?((?:[a-z0-9-]+\.)+(?:com|in|org|net|io|dev|app|ai|co|edu|gov|me|tv|xyz))(/\S*)?$", re.I)


def site_url(name):
    """Spoken website -> https URL, or None. 'youtube' -> youtube.com, 'github dot com' / 'example.org' -> that domain."""
    n = re.sub(r"\s+dot\s+", ".", str(name or "").strip().lower()).strip(" .")
    n = re.sub(r"^(?:the\s+)?(?:website|site|web ?page)\s+", "", n)
    n = re.sub(r"\s+(?:website|site|web ?page|dot com)$", "", n).strip()
    if n in SITES:
        return SITES[n]
    m = _DOMAIN.match(n.replace(" ", ""))
    if m:
        return "https://" + m.group(1) + (m.group(2) or "")
    return None


def site_key(name):
    """The word a browser window title would contain for this site ('youtube')."""
    n = re.sub(r"\s+(?:website|site|tab|page|web ?page)$", "", str(name or "").strip().lower()).strip()
    return n


# ------------------------------------------------------------------ apps: which windows belong to a spoken app name (pure)
PROCESS_ALIASES = {
    "chrome": {"chrome"}, "google chrome": {"chrome"}, "edge": {"msedge"}, "microsoft edge": {"msedge"}, "firefox": {"firefox"},
    "notepad": {"notepad"}, "calculator": {"calculatorapp", "calc", "calculator"}, "calc": {"calculatorapp", "calc"}, "paint": {"mspaint", "paintstudio.view"},
    "word": {"winword"}, "excel": {"excel"}, "powerpoint": {"powerpnt"}, "vs code": {"code"}, "vscode": {"code"}, "visual studio code": {"code"},
    "code": {"code"}, "spotify": {"spotify"}, "whatsapp": {"whatsapp", "whatsapp.root"}, "vlc": {"vlc"}, "discord": {"discord"},
    "telegram": {"telegram"}, "teams": {"ms-teams", "teams"}, "zoom": {"zoom"}, "blender": {"blender"}, "obs": {"obs64"},
    "photos": {"microsoft.photos"}, "settings": {"systemsettings"}, "file explorer": {"explorer"},
}
# Never closed by voice: the desktop itself, shells, this agent and its helpers.
NEVER_CLOSE_PROC = {"explorer", "dwm", "csrss", "winlogon", "services", "lsass", "svchost", "taskmgr", "cmd", "powershell", "pwsh", "wt",
                    "windowsterminal", "conhost", "python", "pythonw", "py", "ollama", "electron", "avengers", "searchhost", "startmenuexperiencehost",
                    "shellexperiencehost", "textinputhost", "applicationframehost", "msedgewebview2"}
GENERIC_CLOSE = {"window", "windows", "app", "apps", "tab", "tabs", "this", "that", "it", "browser", "program", "programs", "everything", "all"}
NEVER_CLOSE_WORDS = {"explorer", "desktop", "start menu", "taskbar", "task manager", "windows security", "avengers"}
# Closing these (or any window whose title shows a "modified" star) asks first: unsaved work can be lost.
RISKY_PROC = {"winword", "excel", "powerpnt", "code", "devenv", "pycharm64", "idea64", "blender", "photoshop", "illustrator", "premiere",
              "obs64", "chrome", "msedge", "firefox", "brave", "notepad++", "sublime_text", "onenote", "acrobat", "figma"}
UNSAVED_TITLE = re.compile(r"^[*\u25cf\u2022]|[*\u25cf\u2022]\s*(?:[-\u2013\u2014]|$)|\bunsaved\b|\(modified\)|\bmodified\b", re.I)
BROWSER_PROC = {"chrome", "msedge", "firefox", "brave", "opera"}


def proc_names_for(query):
    q = norm(query)
    names = set(PROCESS_ALIASES.get(q, set()))
    names.add(q.replace(" ", ""))
    names.add(q.replace(" ", "_"))
    return {n for n in names if n}


def match_windows(query, windows):
    """windows: [{'hwnd','title','proc'}]. -> those that belong to the spoken app name (process name first, else title word)."""
    q = norm(query)
    if not q:
        return []
    procs = proc_names_for(query)
    by_proc = [w for w in windows if str(w.get("proc", "")).lower().removesuffix(".exe") in procs]
    if by_proc:
        return by_proc
    return [w for w in windows if len(q) >= 4 and q in norm(w.get("title", ""))]


def close_risk(windows):
    """-> reason string if a window might hold unsaved work or is a browser/editor, else ''."""
    for w in windows:
        proc = str(w.get("proc", "")).lower().removesuffix(".exe")
        if UNSAVED_TITLE.search(str(w.get("title", ""))):
            return f"'{w.get('title', '')[:60]}' looks like it has unsaved changes"
        if proc in RISKY_PROC:
            return f"{proc} may hold unsaved work"
    return ""


def never_close(query, windows):
    q = norm(query)
    if q in NEVER_CLOSE_WORDS or any(w in q for w in ("explorer exe", "system32")):
        return f"closing {q} could break the desktop or this agent"
    for w in windows:
        proc = str(w.get("proc", "")).lower().removesuffix(".exe")
        if proc in NEVER_CLOSE_PROC or "avengers" in norm(w.get("title", "")):
            return f"{proc or w.get('title', '')} is protected (desktop, shell or this agent)"
    return ""


# ------------------------------------------------------------------ Windows helpers (each is injectable in tests)
def list_top_windows():
    """[{'hwnd','title','proc','explorer_folder'}] for visible, titled top-level windows (Windows only)."""
    if not WIN:
        return []
    import ctypes
    from ctypes import wintypes
    u32, k32 = ctypes.windll.user32, ctypes.windll.kernel32
    out = []

    def proc_of(hwnd):
        pid = wintypes.DWORD()
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        h = k32.OpenProcess(0x1000, False, pid.value)   # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return ""
        try:
            buf = ctypes.create_unicode_buffer(520)
            n = wintypes.DWORD(520)
            if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
                return Path(buf.value).stem.lower()
        finally:
            k32.CloseHandle(h)
        return ""

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _lp):
        if u32.IsWindowVisible(hwnd):
            n = u32.GetWindowTextLengthW(hwnd)
            if n:
                buf = ctypes.create_unicode_buffer(n + 1)
                u32.GetWindowTextW(hwnd, buf, n + 1)
                if buf.value.strip() and buf.value not in ("Program Manager",):
                    out.append({"hwnd": int(hwnd), "title": buf.value, "proc": proc_of(hwnd)})
        return True
    u32.EnumWindows(cb, 0)
    return out


def post_close(hwnd):
    """Ask one window to close, exactly like its X button (WM_CLOSE). Never a force-kill."""
    import ctypes
    ctypes.windll.user32.PostMessageW(int(hwnd), 0x0010, 0, 0)


def _tab_close_button(hwnd, key):
    """The little X of the browser tab whose name contains `key`, found with UI Automation (no focus or mouse needed). None if not found."""
    from pywinauto import Desktop
    win = Desktop(backend="uia").window(handle=int(hwnd))
    for tab in win.descendants(control_type="TabItem"):
        name = ""
        try:
            name = (tab.window_text() or tab.element_info.name or "").lower()
        except Exception:
            continue
        if key and key in name:
            for b in tab.descendants(control_type="Button"):
                try:
                    if "close" in (b.window_text() or b.element_info.name or "").lower():
                        return b
                except Exception:
                    continue
    return None


def close_tab(hwnd, key=""):
    """Close ONE browser tab. Method 1: press the tab's own X through UI Automation (works without focus).
    Method 2: Ctrl+W, but only after Windows confirms that window has focus (otherwise nothing is pressed).
    Raises OSError with what was tried when neither worked."""
    import ctypes
    hwnd = int(hwnd)
    tried = []
    try:
        btn = _tab_close_button(hwnd, str(key).lower())
        if btn is not None:
            btn.invoke()
            return "tab button"
        tried.append("no tab button found")
    except Exception as e:
        tried.append(f"tab button: {type(e).__name__}")
    u32 = ctypes.windll.user32
    u32.ShowWindow(hwnd, 9)
    for attempt in range(4):
        if attempt:
            u32.keybd_event(0x12, 0, 0, 0)       # tap Alt so Windows allows the focus change
            u32.keybd_event(0x12, 0, 2, 0)
        u32.SetForegroundWindow(hwnd)
        time.sleep(0.35)
        if u32.GetForegroundWindow() == hwnd:
            break
    else:
        raise OSError("I could not close the tab (" + "; ".join(tried) + "; and could not bring the browser to the front), so I pressed nothing")
    time.sleep(0.2)
    if u32.GetForegroundWindow() != hwnd:
        raise OSError("the browser lost focus, so I pressed nothing")
    for vk, up in ((0x11, 0), (0x57, 0), (0x57, 2), (0x11, 2)):     # Ctrl down, W down, W up, Ctrl up
        u32.keybd_event(vk, 0, up, 0)
        time.sleep(0.05)
    return "Ctrl+W"


def send_to_recycle_bin(path):
    """Move to the Recycle Bin (undoable). Uses the Windows shell; falls back to the send2trash package."""
    p = str(Path(path))
    if WIN:
        import ctypes
        from ctypes import wintypes

        class SHFILEOPSTRUCTW(ctypes.Structure):
            _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR), ("pTo", wintypes.LPCWSTR),
                        ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wintypes.BOOL), ("hNameMappings", ctypes.c_void_p),
                        ("lpszProgressTitle", wintypes.LPCWSTR)]
        op = SHFILEOPSTRUCTW()
        op.hwnd, op.wFunc, op.pFrom, op.pTo = None, 3, p + "\0\0", None      # FO_DELETE
        op.fFlags = 0x0040 | 0x0010 | 0x0004 | 0x0400                      # ALLOWUNDO | NOCONFIRMATION | SILENT | NOERRORUI
        rc = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        if rc != 0 or op.fAnyOperationsAborted:
            raise OSError(f"Windows could not move it to the Recycle Bin (code {rc})")
        return
    try:
        from send2trash import send2trash
    except ImportError:
        raise OSError("no Recycle Bin available here (pip install send2trash)")
    send2trash(p)


# ------------------------------------------------------------------ tools
def make_tools(core, roots_fn=None, trasher=None, opener=None, windows_fn=None, closer=None, tab_closer=None, browser_open=None, sleep=time.sleep):
    home = core.HOME
    roots_fn = roots_fn or (lambda place: search_roots(home, place))
    trasher = trasher or send_to_recycle_bin
    windows_fn = windows_fn or list_top_windows
    closer = closer or post_close

    def _open_os(p):
        (opener or os.startfile)(str(p))

    def _clean_kind(kind):
        k = str(kind or "").strip().lower()
        return "folder" if k in ("folder", "directory", "dir", "folders") else "file" if k in ("file", "document", "files") else None

    def _clean_place(where):
        w = norm(where)
        w = re.sub(r"^(?:my|the)\s+", "", w)
        return PLACE_WORDS.get(w)

    def _resolve(name, kind, where):
        """-> ('one', (score,path,is_dir)) | ('ask', options) | ('none', None), place"""
        k, place = _clean_kind(kind), _clean_place(where)
        q = str(name or "").strip().strip("\"'")
        # the name IS a whole place: "downloads folder", "desktop"
        if not place and norm(q) in PLACE_WORDS and k in (None, "folder"):
            paths = place_paths(home, PLACE_WORDS[norm(q)])
            if paths:
                return ("one", (1.0, paths[0], True)), None
        ranked = rank(q, scan(roots_fn(place)), k)
        res = pick(ranked)
        if res[0] == "none" and place:   # not where they said: look everywhere once, and say so
            res2 = pick(rank(q, scan(roots_fn(None)), k))
            if res2[0] != "none":
                return res2, place
        return res, place

    def find_target(name: str, kind: str = "", where: str = "") -> str:
        res, place = _resolve(name, kind, where)
        if res[0] == "none":
            return f"I could not find a {_clean_kind(kind) or 'file or folder'} called {name}" + (f" on your {place}" if place else " on your Desktop, Documents, Downloads, Pictures, Music or Videos") + "."
        if res[0] == "ask":
            return "ERROR: more than one thing matches " + name + ": " + spoken_options(res[1]) + ". Say which one (file or folder, and where)."
        s, p, d = res[1]
        return f"Found the {'folder' if d else 'file'} {p.name} at {p} ({describe(p, d)})."

    def open_target(name: str, kind: str = "", where: str = "") -> str:
        res, place = _resolve(name, kind, where)
        if res[0] == "none":
            url = site_url(name) if not _clean_kind(kind) and not where else None
            if url:
                return open_site(name)
            return f"ERROR: I could not find a {_clean_kind(kind) or 'file or folder'} called {name}."
        if res[0] == "ask":
            return "ERROR: more than one thing matches " + name + ": " + spoken_options(res[1]) + ". Say which one (file or folder, and where)."
        s, p, d = res[1]
        risky = getattr(core, "RISKY_EXT", set())
        if not d and p.suffix.lower() in risky:
            return f"BLOCKED: {p.suffix} files can run code, so they are not opened automatically."
        try:
            _open_os(p)
        except OSError as e:
            return f"ERROR: Windows could not open {p.name}: {e}"
        what = "folder" if d else "file"
        if d and windows_fn is not None:
            sleep(1.2)
            titles = [w["title"].lower() for w in windows_fn()]
            if not any(p.name.lower() in t for t in titles):
                return f"Opened the folder {p.name}, but I could not see its window yet. NOT CONFIRMED."
            return f"Opened the folder {p.name} (checked: its window is on screen). Path: {p}"
        return f"Opened the {what} {p.name} from {p.parent}."

    def delete_target(name: str, kind: str = "", where: str = "") -> str:
        res, place = _resolve(name, kind, where)
        if res[0] == "none":
            return f"ERROR: I could not find a {_clean_kind(kind) or 'file or folder'} called {name}, so nothing was deleted."
        if res[0] == "ask":
            return "ERROR: nothing deleted. More than one thing matches " + name + ": " + spoken_options(res[1]) + ". Say which one (file or folder, and where)."
        s, p, d = res[1]
        why = protected(p, home)
        if why:
            return f"BLOCKED: {why}."
        before = sorted(x.name for x in p.parent.iterdir())
        kind_word = "FOLDER" if d else "FILE"
        if not core.confirm(f"Move this {kind_word} to the Recycle Bin?\n    {p.name}  ({describe(p, d)})\n    {p}"):
            return "DENIED by user."
        try:
            trasher(p)
        except OSError as e:
            return f"ERROR: it was NOT deleted: {e}"
        sleep(0.2)
        if p.exists():
            return f"ERROR: NOT CONFIRMED: {p.name} is still there after the delete."
        after = sorted(x.name for x in p.parent.iterdir())
        gone = set(before) - set(after)
        extra = [n for n in gone if n != p.name]
        if gone != {p.name}:
            return f"Deleted the {kind_word.lower()} {p.name}, but the check found other changes in that folder: {', '.join(sorted(extra))[:100]}. Please look."
        return f"Deleted the {kind_word.lower()} {p.name} (checked: it is gone from {p.parent.name}, nothing else changed). It is in the Recycle Bin if you want it back."

    def open_site(name: str) -> str:
        url = site_url(name)
        if not url:
            return f"ERROR: I do not know a website called {name}. Say the address, like example.com."
        (browser_open or __import__("webbrowser").open)(url)
        key = site_key(name).split(".")[0].split()[0] if site_key(name) else ""
        if windows_fn is not None and key and WIN:
            for _ in range(6):
                sleep(1.0)
                if any(key in w["title"].lower() for w in windows_fn()):
                    return f"Opened {url} (checked: a browser window with {key} is on screen)."
            return f"Opened {url} in the browser (the page title did not show {key} yet, it may still be loading)."
        return f"Opened {url} in the browser."

    def close_target(name: str, kind: str = "") -> str:
        k = str(kind or "").strip().lower()
        wins = windows_fn()
        if norm(name) in GENERIC_CLOSE:
            return f"ERROR: say which app, website or folder to close (I did not close anything)."
        by_title_only, as_tab = False, False
        if k in ("folder", "directory"):
            cand = [w for w in wins if w.get("proc") == "explorer" and norm(name) in norm(w["title"]) and "avengers" not in norm(w["title"])]
            label = f"the folder window {name}"
        elif k in ("website", "site", "tab", "page") or (not k and site_url(name) and not match_windows(name, [w for w in wins if w.get("proc") not in BROWSER_PROC])):
            key = site_key(name).split(".")[0]
            cand = [w for w in wins if w.get("proc") in BROWSER_PROC and key and key in norm(w["title"])][:1]
            label, as_tab = f"the {name} tab", True
        else:
            cand = match_windows(name, wins)
            label = name
            procs = proc_names_for(name)
            by_title_only = bool(cand) and not any(str(w.get("proc", "")).lower() in procs for w in cand)
        if not cand:
            extra = " (I can only see a website when it is the tab you are looking at)" if as_tab else ""
            return f"I could not find an open window for {name}{extra}. Nothing was closed."
        if not as_tab and k not in ("folder", "directory"):
            bad = never_close(name, cand)
            if bad:
                return f"BLOCKED: {bad}."
        risk = close_risk(cand) if not as_tab else (f"'{cand[0]['title'][:50]}' looks like it has unsaved changes" if UNSAVED_TITLE.search(cand[0]["title"]) else "")
        if by_title_only:
            risk = risk or "I only matched it by its window title"
        if risk and not core.confirm(f"Close {label} ({len(cand)} window{'s' if len(cand) != 1 else ''})? {risk}. Unsaved work may be lost."):
            return "DENIED by user."
        try:
            for w in cand:
                (tab_closer or close_tab)(w["hwnd"], site_key(name).split(".")[0]) if as_tab else closer(w["hwnd"])
        except OSError as e:
            return f"ERROR: nothing was closed: {e}."
        left = []
        for _ in range(8):
            sleep(0.5)
            now = windows_fn()
            if as_tab:
                key = site_key(name).split(".")[0]
                left = [w for w in now if w["hwnd"] == cand[0]["hwnd"] and key in norm(w["title"])]
            else:
                alive = {w["hwnd"] for w in now}
                left = [w for w in cand if w["hwnd"] in alive]
            if not left:
                break
        if left:
            return f"NOT CONFIRMED: {label} is still open" + (", probably asking whether to save. I did not force it closed. Answer its box, then ask me again." if not as_tab else ".")
        return f"Closed {label} (checked: it is gone from the screen)."

    return find_target, open_target, delete_target, close_target, open_site


def protected(p, home):
    """Why this path must never be deleted by voice, or '' when it is fine to ask."""
    p, home = Path(p), Path(home)
    try:
        rp = p.resolve()
    except OSError:
        return "that path cannot be read"
    if rp == home or home not in rp.parents:
        return "it is not inside your user folder"
    names = [x.lower() for x in rp.relative_to(home).parts]
    if len(names) == 1 and names[0] in {k.lower() for k in KNOWN.values()} | {"appdata", "onedrive", "avengers"}:
        return f"{rp.name} is a main folder and is never deleted by voice"
    if names and names[0].startswith("onedrive") and len(names) == 1:
        return "the OneDrive folder is never deleted by voice"
    if any(n in (".git", ".ssh", "appdata", ".venv") for n in names):
        return "it is inside a system, key or project-internal folder"
    agent = Path(__file__).resolve().parents[1]
    if rp == agent or agent in rp.parents:
        return "it is part of the AVENGERS agent itself"
    return ""


# ------------------------------------------------------------------ strict voice rules (no model needed)
_PLACE = r"(?:desktop|downloads?|documents?|pictures|photos|music|videos)"
_TAIL_WHERE = re.compile(rf"\s+(?:from|on|in|inside|under|at)\s+(?:my\s+|the\s+)?({_PLACE})(?:\s+(?:folder|directory))?$", re.I)
_NOT_FILES = re.compile(r"\b(tasks?|notes?|reminders?|alarms?|flashcards?|habits?|expenses?|facts?|memor(?:y|ies)|exams?|journal|lists?|"
                        r"everything|all|every|messages?|emails?|mails?|chats?|history|cache|clipboard|"
                        r"last|previous|that|it|this|these|those)\b", re.I)


def _split_target(rest):
    """'the folder IOS on my desktop' -> ('IOS', 'folder', 'desktop')."""
    t = rest.strip().strip(".!?,\"' ")
    t = re.sub(r"^(?:the|my|a|an)\s+", "", t, flags=re.I)
    where = ""
    m = _TAIL_WHERE.search(t)
    if m:
        where, t = m.group(1).lower(), t[:m.start()].strip()
    kind = ""
    m = re.match(r"^(file|folder|directory)\s+(?:named\s+|called\s+)?(.+)$", t, re.I)
    if m:
        kind, t = m.group(1).lower(), m.group(2).strip()
    else:
        m = re.match(r"^(.+?)\s+(file|folder|directory)$", t, re.I)
        if m:
            t, kind = m.group(1).strip(), m.group(2).lower()
    t = re.sub(r"^(?:named|called)\s+", "", t, flags=re.I).strip(" \"'")
    return t, ("folder" if kind == "directory" else kind), where


def desk_fast(text):
    """Strict rules -> (HERO, tool, args) or None. Only fires on clear words so it never steals 'open notepad' or 'delete task 3'."""
    t = re.sub(r"\s+", " ", text.strip()).rstrip(".!? ")
    t = re.sub(r"^(?:please|hey|ok|okay|can you|could you|will you)\s+", "", t, flags=re.I)
    t = re.sub(r"\s+(?:please|now|for me)$", "", t, flags=re.I)
    m = re.match(r"^(?:delete|remove|trash|erase)\s+(.+)$", t, re.I)
    if m and not _NOT_FILES.search(m.group(1)):
        name, kind, where = _split_target(m.group(1))
        if name and len(name) <= 60:
            return ("IRON_MAN", "delete_target", {"name": name, "kind": kind, "where": where})
    m = re.match(r"^(?:open|show|launch|go to|start)\s+(.+)$", t, re.I)
    if m:
        rest = m.group(1)
        name, kind, where = _split_target(rest)
        if not name:
            return None
        explicit = bool(kind or where)
        if re.match(rf"^{_PLACE}$", name, re.I) and not explicit:
            return ("IRON_MAN", "open_target", {"name": name, "kind": "folder", "where": ""})
        if explicit and not _NOT_FILES.search(name):
            return ("IRON_MAN", "open_target", {"name": name, "kind": kind, "where": where})
        site = re.sub(r"^(?:the\s+)?(?:website|site|web ?page)\s+", "", name, flags=re.I)
        if re.search(r"\b(website|site|web ?page)\b", rest, re.I) or site_url(name):
            if site_url(site):
                return ("HULK", "open_site", {"name": site})
    m = re.match(r"^(?:close|quit|exit|shut)\s+(?:down\s+)?(?:the\s+|my\s+)?(.+)$", t, re.I)
    if m:
        rest = m.group(1).strip()
        kind = ""
        mk = re.match(r"^(.+?)\s+(app|application|window|program|website|site|tab|page|folder|directory)$", rest, re.I)
        if mk:
            rest, kind = mk.group(1).strip(), mk.group(2).lower()
        else:
            mk = re.match(r"^(website|site|tab|folder)\s+(.+)$", rest, re.I)
            if mk:
                kind, rest = mk.group(1).lower(), mk.group(2).strip()
        if rest and not _NOT_FILES.search(rest) and len(rest) <= 40 and not re.search(r"\b(all|everything|computer|laptop|pc|system|session|conversation|chat)\b", rest, re.I):
            kind = {"app": "", "application": "", "window": "", "program": "", "directory": "folder", "page": "website", "site": "website", "tab": "website"}.get(kind, kind)
            return ("HULK", "close_target", {"name": rest, "kind": kind})
    return None


# ------------------------------------------------------------------ install
S = {"type": "string"}
SPEC = {
    "find_target": ("Find a file or folder BY NAME in the real Desktop/Documents/Downloads/Pictures/Music/Videos. Say whether it is a file or a folder. Asks when two things match.",
                    {"name": S, "kind": S, "where": S}, ["name"]),
    "open_target": ("Open a file or folder by name (kind = file or folder, where = desktop/downloads/documents/pictures/music/videos). Checks it opened.",
                    {"name": S, "kind": S, "where": S}, ["name"]),
    "delete_target": ("Delete ONE file or folder by name: asks first, moves it to the Recycle Bin, then checks it is gone. kind = file or folder as the user said it.",
                      {"name": S, "kind": S, "where": S}, ["name"]),
    "close_target": ("Close an app, a website tab (kind=website) or a folder window (kind=folder) politely. Asks first when unsaved work is possible. Never force-kills.",
                     {"name": S, "kind": S}, ["name"]),
    "open_site": ("Open a website by name (youtube, github) or address (example.com) in the browser.", {"name": S}, ["name"]),
}
HEROES = {"IRON_MAN": ["find_target", "open_target", "delete_target"], "HULK": ["find_target", "open_target", "delete_target", "close_target", "open_site"]}


def install(core):
    funcs = dict(zip(("find_target", "open_target", "delete_target", "close_target", "open_site"), make_tools(core)))
    for name, (desc, props, req) in SPEC.items():
        core.TOOLS[name] = (funcs[name], core._tool(name, desc, props, req))
    for hero, names in HEROES.items():
        for n in names:
            if hero in core.SPECIALISTS and n not in core.SPECIALISTS[hero]["tools"]:
                core.SPECIALISTS[hero]["tools"].append(n)
    core.DISPLAY_TOOLS |= set(SPEC)
    core.SELF_EXPLAINING |= set(SPEC)
    if hasattr(core, "BRAIN_GROUPS"):
        for g in ("files", "apps"):
            core.BRAIN_GROUPS[g] = list(dict.fromkeys(core.BRAIN_GROUPS.get(g, []) + list(SPEC)))
