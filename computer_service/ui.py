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


def walk(root, max_depth=2, max_items=60):
    """Breadth-first list of controls below root: [(depth, control)], capped."""
    out, q = [], deque((ch, 1) for ch in (root.GetChildren() or []))
    while q and len(out) < max_items:
        c, d = q.popleft()
        out.append((d, c))
        if d < max_depth:
            q.extend((ch, d + 1) for ch in (c.GetChildren() or []))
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
