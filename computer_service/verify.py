"""Phase 10: check the RESULT of an action instead of trusting that it ran.
check(name, args, result) -> (problem, note)
  problem: text when the action ran but the outcome is wrong (the action is then reported as FAILED), else ""
  note:    short proof ("file exists, 11 bytes match") or "" when this action has no check.
A broken checker must never break an action: the engine ignores any exception raised here."""
import hashlib
import sys
import time
from pathlib import Path

SOFT_WINDOW_WAIT = 8   # seconds to look for the window of an app we just opened


def _p(x):
    return Path(str(x))


def _sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _tree(p):
    """(file count, total bytes) of a file or folder."""
    p = _p(p)
    if p.is_file():
        return 1, p.stat().st_size
    n = size = 0
    for q in p.rglob("*"):
        if q.is_file():
            n += 1
            size += q.stat().st_size
    return n, size


def _fs_write(args, res):
    p = _p(res.get("path", ""))
    if not p.is_file():
        return f"the file {p} does not exist after writing", ""
    want = str(args.get("content", "")).encode("utf-8")
    got = p.read_bytes()
    if got != want:
        return f"{p} was written but its content does not match what was sent ({len(got)} bytes on disk, {len(want)} sent)", ""
    return "", f"checked: file is on disk and its {len(got)} bytes match"


def _fs_move(args, res, src_before=None):
    dest = _p(res.get("moved_to", ""))
    if not dest.exists():
        return f"nothing is at the new place {dest}", ""
    if src_before is not None and _p(src_before).exists():
        return f"the original {src_before} is still there, so it was copied, not moved", ""
    return "", "checked: it is at the new place and gone from the old one"


def _fs_copy(args, res, src_counts=None):
    dest = _p(res.get("copied_to", ""))
    if not dest.exists():
        return f"nothing is at the copy's place {dest}", ""
    got = _tree(dest)
    if src_counts is not None and got != src_counts:
        return f"the copy differs from the original ({got[0]} files / {got[1]} bytes vs {src_counts[0]} / {src_counts[1]})", ""
    return "", f"checked: the copy has {got[0]} file(s), {got[1]} bytes"


def _download(args, res):
    from . import actions
    p = _p(res.get("path", ""))
    if not p.is_file():
        return f"the downloaded file {p} is not on disk", ""
    size = p.stat().st_size
    if size != res.get("bytes"):
        return f"the file on disk is {size} bytes but {res.get('bytes')} were downloaded", ""
    ext = p.suffix.lower()
    if ext in actions._MAGIC:
        with open(p, "rb") as f:
            head = f.read(16)
        if not head.startswith(actions._MAGIC[ext]):
            return f"{p.name} is not a real {ext} file", ""
    return "", f"checked: a real {ext.lstrip('.') or 'file'}, {size:,} bytes on disk"


def _app_open(args, res):
    """Soft check: on Windows, look for a window whose title shares a word with the app. Never fails the action."""
    if sys.platform != "win32":
        return "", ""
    try:
        from . import ui
        words = [w for w in str(res.get("opened") or args.get("name", "")).lower().replace("-", " ").split() if len(w) >= 3]
        end = time.time() + SOFT_WINDOW_WAIT
        while time.time() < end:
            for t in ui.list_windows().get("windows", []):
                if any(w in t.lower() for w in words):
                    return "", f"checked: a window titled '{t[:60]}' is open"
            time.sleep(0.7)
        return "", "NOT CONFIRMED: no window for it appeared yet (it may still be starting). Check with ui_list_windows or screen_look before saying it is open"
    except Exception:
        return "", ""


def snapshot(name, args):
    """Facts that must be read BEFORE the action runs (the source of a move or copy is gone or changed afterwards)."""
    try:
        from . import paths
        if name in ("fs_move", "fs_copy"):
            src = paths.safe_path(args.get("src", ""))
            return {"src": str(src), "counts": _tree(src)}
    except Exception:
        pass
    return {}


def check(name, args, result, before=None):
    if not isinstance(result, dict):
        return "", ""
    before = before or {}
    if name == "fs_write":
        return _fs_write(args, result)
    if name == "fs_move":
        return _fs_move(args, result, before.get("src"))
    if name == "fs_copy":
        return _fs_copy(args, result, before.get("counts"))
    if name == "download_file":
        return _download(args, result)
    if name == "app_open":
        return _app_open(args, result)
    return "", ""
