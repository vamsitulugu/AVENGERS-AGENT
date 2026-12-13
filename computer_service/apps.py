"""Find and open ANY installed app by name (Phase 7). Windows: the Start menu list (desktop programs AND Store apps).

The matching is plain Python so it can be tested anywhere; only start_apps() and launch() need Windows.
"""
import difflib
import json
import re
import subprocess
import sys
import threading
import time

from .ui import ActionError

_CACHE = {"at": 0.0, "apps": []}
_LOCK = threading.Lock()
CACHE_SECONDS = 300

# AppIDs that must never be launched by voice (shells, registry, admin tools, installers).
DENY_ID_RE = re.compile(
    r"(powershell|pwsh|cmd\.exe|\\cmd\b|regedit|mmc\.exe|taskmgr|wt\.exe|windowsterminal|"
    r"bash\.exe|wsl\.exe|msiexec|setup\.exe|uninstall|diskmgmt|compmgmt|secpol|gpedit|control\.exe|"
    r"services\.msc|eventvwr|certmgr|lusrmgr)", re.I)
DENY_NAME_RE = re.compile(r"\b(powershell|command prompt|terminal|registry editor|task manager|"
                          r"windows security|services|uninstall|setup|installer)\b", re.I)


def _norm(s):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]+", " ", str(s or "").lower())).strip()


def parse_start_apps(raw):
    """Output of  Get-StartApps | ConvertTo-Json  ->  [{'name','id'}], de-duplicated, sorted."""
    try:
        data = json.loads(raw or "[]")
    except (TypeError, ValueError):
        return []
    if isinstance(data, dict):
        data = [data]
    seen, out = set(), []
    for d in data if isinstance(data, list) else []:
        name, aid = str((d or {}).get("Name") or "").strip(), str((d or {}).get("AppID") or "").strip()
        if name and aid and (name.lower(), aid.lower()) not in seen:
            seen.add((name.lower(), aid.lower()))
            out.append({"name": name, "id": aid})
    return sorted(out, key=lambda a: a["name"].lower())


def start_apps(force=False):
    """The installed apps (cached for 5 minutes)."""
    with _LOCK:
        if not force and _CACHE["apps"] and time.time() - _CACHE["at"] < CACHE_SECONDS:
            return list(_CACHE["apps"])
    if sys.platform != "win32":
        raise ActionError("opening installed apps by name needs Windows")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-StartApps | ConvertTo-Json -Compress"],
                           capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ActionError(f"cannot read the Start menu: {type(e).__name__}")
    apps = parse_start_apps(r.stdout)
    if not apps:
        raise ActionError("the Start menu list came back empty")
    with _LOCK:
        _CACHE.update(at=time.time(), apps=apps)
    return list(apps)


ALIASES = {"vs code": "visual studio code", "vscode": "visual studio code", "code": "visual studio code", "chrome": "google chrome",
           "edge": "microsoft edge", "word": "microsoft word", "excel": "microsoft excel", "powerpoint": "microsoft powerpoint",
           "whatsapp web": "whatsapp", "calc": "calculator", "files": "file explorer", "settings": "settings"}


def resolve(query, apps):
    """Best installed app for a spoken name. Returns (best_or_None, other_close_names).
    Order: exact, starts-with, every word present, fuzzy. A tie between different apps is NOT guessed."""
    q = _norm(query)
    q = _norm(ALIASES.get(q, q))
    if not q:
        return None, []
    scored = []
    for a in apps:
        n = _norm(a["name"])
        if not n:
            continue
        if n == q:
            s = 1.0
        elif n.startswith(q) or q.startswith(n):
            s = 0.92 - min(0.2, abs(len(n) - len(q)) / 100)
        elif all(w in n.split() or any(x.startswith(w) for x in n.split()) for w in q.split()):
            s = 0.85 - min(0.2, abs(len(n) - len(q)) / 100)
        else:
            s = difflib.SequenceMatcher(None, q, n).ratio()
            s = s if s >= 0.75 else 0.0
        if s:
            scored.append((s, a))
    scored.sort(key=lambda x: (-x[0], len(x[1]["name"])))
    if not scored:
        return None, []
    best = scored[0]
    close = [a["name"] for s, a in scored[1:6] if best[0] - s < 0.06 and _norm(a["name"]) != _norm(best[1]["name"])]
    if close and best[0] < 1.0:
        return None, [best[1]["name"]] + close     # ambiguous: ask, do not guess
    return best[1], [a["name"] for s, a in scored[1:4]]


def allowed(app):
    return not (DENY_ID_RE.search(app["id"]) or DENY_NAME_RE.search(app["name"]))


def launch(app):
    """Start one app from its Start-menu AppID (a Store AUMID or a file path)."""
    if sys.platform != "win32":
        raise ActionError("opening installed apps needs Windows")
    aid = app["id"]
    target = aid if re.match(r"^[A-Za-z]:\\", aid) else "shell:AppsFolder\\" + aid
    try:
        subprocess.Popen(["explorer.exe", target])
    except OSError as e:
        raise ActionError(f"could not start {app['name']}: {type(e).__name__}")
    return {"opened": app["name"], "id": aid}


def open_by_name(query, apps=None, launcher=None):
    """Resolve + safety check + launch. `apps` and `launcher` are injectable for tests."""
    apps = apps if apps is not None else start_apps()
    best, close = resolve(query, apps)
    if not best:
        if close:
            raise ActionError("more than one app matches: " + ", ".join(close[:5]) + ". Say which one.")
        raise ActionError(f"no installed app matches '{query}'")
    if not allowed(best):
        raise ActionError(f"{best['name']} is a system tool and is not opened by voice")
    return (launcher or launch)(best)
