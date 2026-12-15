"""What each kind of action may do. Enforced by the engine (backend), never by the UI.

  auto      runs at once (read-only)
  approval  waits for an explicit approve call
  never     refused, whatever anyone clicks
"""
import re
from pathlib import Path

READ, BROWSE, UI_INPUT, WRITE, EXEC, GATE = "read", "browse", "ui_input", "write", "exec", "gate"
MEDIA, LAUNCH = "media", "launch"   # Phase 7: media keys, and opening an installed app by name
DECISION = {READ: "auto", BROWSE: "auto", UI_INPUT: "approval", WRITE: "approval", EXEC: "approval", GATE: "approval",
            MEDIA: "auto", LAUNCH: "auto"}

# Same list as avengers_core.BLOCKED plus a few extras. A match is refused even after approval.
NEVER_RE = re.compile(
    r"(remove-item.*-recurse|\brm\s+-[a-z]*r|\bdel\s+/s|\brd\s+/s|\brmdir\s+/s|\bformat\b|diskpart|"
    r"reg\s+delete|shutdown|restart-computer|bcdedit|net\s+user|set-executionpolicy|"
    r"\biex\b|invoke-expression|invoke-webrequest|\bcurl\b|\bwget\b|start-process.*-verb\s+runas|"
    r"\bmkfs\b|:\(\)\s*\{|\bgit\s+push\b.*--force|\bgit\s+reset\s+--hard\b)", re.I)

# Not refused, but shown to the user as a warning on the approval request.
RISK_TAGS = [
    (re.compile(r"\bgit\s+push\b", re.I), "pushes code to a remote"),
    (re.compile(r"\b(pip3?|npm|yarn|winget|choco|scoop|apt|apt-get)\s+(install|add|i)\b", re.I), "installs software"),
    (re.compile(r"\b(deploy|vercel|netlify|firebase\s+deploy|docker\s+push|kubectl\s+apply)\b", re.I), "may deploy"),
    (re.compile(r"\b(remove-item|del|rm|rmdir|rd|erase)\b", re.I), "deletes data"),
    (re.compile(r"\b(set-itemproperty|new-itemproperty|reg\s+add|setx|netsh|sc\s+(config|stop)|schtasks)\b", re.I), "changes system configuration"),
    (re.compile(r"\b(send-mailmessage|smtp|mailto:)\b", re.I), "sends an external message"),
    (re.compile(r"\b(taskkill|stop-process|kill)\b", re.I), "stops running programs"),
    (re.compile(r"\b(clear-content|move-item|rename-item)\b|\s-force\b", re.I), "moves, renames or force-changes files"),
]


# ------------------------------------------------------------------ keyboard (Phase 7)
_KEY_ALIASES = {
    "control": "ctrl", "ctl": "ctrl", "windows": "win", "window": "win", "super": "win", "command": "win", "meta": "win",
    "option": "alt", "escape": "esc", "return": "enter", "del": "delete", "page down": "pagedown", "page up": "pageup",
    "pgdn": "pagedown", "pgup": "pageup", "up arrow": "up", "down arrow": "down", "left arrow": "left", "right arrow": "right",
    "spacebar": "space", "plus": "+",
}
_MODS = ("ctrl", "alt", "shift", "win")
_NAMED = {"esc", "enter", "tab", "space", "backspace", "delete", "home", "end", "pageup", "pagedown", "up", "down", "left",
          "right", "insert", "printscreen"}
_FKEY = re.compile(r"^f([1-9]|1[0-2])$")


def normalise_keys(said):
    """A spoken or written key combination -> 'ctrl+shift+s' (modifiers first, fixed order), or None when it is not one.
    A single plain key such as 'enter' is allowed; a lone modifier, empty text or loose words are not."""
    s = str(said or "").lower().strip()
    if not s or len(s) > 40:
        return None
    s = re.sub(r"\bplus\b", " ", s)
    for k in sorted(_KEY_ALIASES, key=len, reverse=True):
        s = re.sub(r"\b" + re.escape(k) + r"\b", _KEY_ALIASES[k].replace("+", " plus "), s)
    toks = [t for t in re.split(r"[\s+\-]+", s) if t]
    if not toks or len(toks) > 4:
        return None
    mods, keys = [], []
    for t in toks:
        (mods if t in _MODS else keys).append(t)
    if len(keys) != 1 or len(set(mods)) != len(mods):
        return None
    k = keys[0]
    if not (len(k) == 1 and k.isalnum() or k in _NAMED or _FKEY.match(k)):
        return None
    return "+".join([m for m in _MODS if m in mods] + [k])


# Never sent as keys, even when approved or inside an autonomy session.
_NEVER_COMBOS = {"ctrl+alt+delete", "ctrl+shift+esc", "ctrl+alt+shift+delete", "alt+ctrl+delete"}
# Phase 50: show desktop plus a short list of harmless Windows-key shortcuts (snip, clipboard history, voice typing, notifications, quick settings,
# task view, project, widgets, virtual desktops). Run (win+r), Win+X, Settings (win+i), Search and everything else stay blocked.
_WIN_OK = {"win+d", "shift+win+s", "win+tab", "win+v", "win+h", "win+n", "win+a", "win+p", "win+w",
           "ctrl+win+d", "ctrl+win+right", "ctrl+win+left", "ctrl+win+f4"}


def key_never(norm):
    if norm is None:
        return "that is not a key combination I know"
    if norm in _NEVER_COMBOS:
        return "that key combination opens the system security screen and is blocked"
    if "win" in norm.split("+") and norm not in _WIN_OK:
        return "Windows-key shortcuts (Run, Win+X, Settings...) are blocked"
    return ""


MEDIA_KEYS = {"playpause", "nexttrack", "prevtrack", "stop", "volumeup", "volumedown", "volumemute"}

# ------------------------------------------------------------------ windows the agent may never type or click into
_BLOCKED_EXACT = {"run", "services", "services (local)", "windows security", "task manager", "registry editor",
                  "command prompt", "windows terminal", "terminal", "ubuntu", "git bash", "windows powershell",
                  "user account control", "windows defender firewall", "local security policy", "device manager",
                  "computer management", "disk management", "group policy editor", "environment variables", "system properties"}
_BLOCKED_RE = re.compile(r"(powershell|command prompt|\bcmd\.exe|\\cmd\b|windows terminal|git bash|registry editor|task manager|"
                         r"windows security|user account control|services \(local\)|^ubuntu\b|^administrator:)", re.I)
_BROWSER_TAIL = re.compile(r"\s[-\u2013\u2014]\s(google chrome|microsoft.? edge|mozilla firefox|brave|opera|chrome|edge|firefox)\s*$", re.I)


def window_blocked(title):
    """True for shells, admin tools and security prompts. A web page whose tab title merely mentions one is NOT blocked."""
    t = str(title or "").strip()
    if not t:
        return False
    if _BROWSER_TAIL.search(t):
        return False
    return t.lower() in _BLOCKED_EXACT or bool(_BLOCKED_RE.search(t))


KEY_RISK = [(re.compile(r"(^|\+)(delete|f4)$"), "can delete or close things"),
            (re.compile(r"^ctrl\+(w|q)$"), "closes the current tab or window")]


# ------------------------------------------------------------------ Phase 8: Python scripts, downloads, file writes
# A script can do anything Python can, so this list is a speed bump, NOT a sandbox. The real protection is: approval by default,
# a time-limited builder session, the audit log (every script is kept on disk), and Emergency Stop.
# (The shell never-list above can not be reused here: its "format" would match every  "{}".format(x)  in normal code.)
PY_NEVER_RE = re.compile(
    r"(diskpart|bcdedit|restart-computer|shutdown(?:\.exe)?\s+/|\bformat\s+[a-z]:|\bmkfs\b|reg(?:\.exe)?\s+delete|\bnet\s+user\b|"
    r"set-executionpolicy|windows[\\/]+system32|winreg\.(?:DeleteKey|DeleteValue)|InitiateSystemShutdown|ExitWindowsEx|"
    # wiping the whole home folder or a whole drive, written in the usual ways (a variable holding it is NOT caught here, but any rmtree still asks)
    r"rmtree\(\s*(?:(?:pathlib\.)?path\.home\(\)|os\.path\.expanduser\(\s*[\"']~[\"']\s*\)|"
    r"os\.(?:environ\[\s*|getenv\(\s*)[\"'](?:userprofile|homepath|homedrive)[\"']\s*[\])]|r?[\"'][a-z]:[\\/]*[\"'])\s*[,)]|"
    r"physicaldrive|[\"']/dev/sd[a-z])", re.I)

PY_RISK_TAGS = [
    (re.compile(r"(?:\bos\.(?:remove|unlink|rmdir|removedirs)\b|\bshutil\.rmtree\b|\bsend2trash\b|\.unlink\(|\.rmdir\()", re.I), "deletes data"),
    (re.compile(r"\b(?:subprocess|os\.system|os\.popen|os\.exec\w*|os\.spawn\w*|Popen|pty\.spawn)\b", re.I), "starts other programs"),
    (re.compile(r"\bctypes\b|\bwindll\b", re.I), "uses low-level system calls"),
    (re.compile(r"\bpip3?\s+install|-m\s+pip\b|\bensurepip\b", re.I), "installs software"),
    (re.compile(r"\b(?:winreg|setx|schtasks|netsh|SystemParametersInfo)\b|\breg\s+add\b", re.I), "changes system configuration"),
    (re.compile(r"\b(?:smtplib|sendmail|ftplib|paramiko|twilio)\b|requests\.(?:post|put|patch)\b|socket\.socket|urlopen\([^)]*\bdata\s*=", re.I),
     "sends data out of the laptop"),
]

# Files that start programs, and the agent's own code: writing them always asks, even inside a builder session.
PROGRAM_EXT = {".bat", ".cmd", ".ps1", ".vbs", ".wsf", ".reg", ".exe", ".dll", ".msi", ".scr", ".lnk", ".hta", ".jar"}
SELF_DIR = Path(__file__).resolve().parent.parent


def _write_tags(path_str):
    try:
        from . import paths
        p = paths.safe_path(path_str)
    except Exception:
        return []
    tags = []
    if p.exists():
        tags.append("overwrites an existing file")
    if p.suffix.lower() in PROGRAM_EXT:
        tags.append("writes a program or script file")
    if "startup" in [x.lower() for x in p.parts]:
        tags.append("writes into a startup folder")
    if p == SELF_DIR or SELF_DIR in p.parents:
        tags.append("changes the agent's own code")
    return tags


def _download_tags(url):
    from urllib.parse import urlparse
    ext = Path(urlparse(str(url or "")).path).suffix.lower()
    return ["downloads a program or script file"] if ext in PROGRAM_EXT else []


def decide(klass: str, name: str, args: dict):
    """Returns (decision, reason). 'never' wins over everything."""
    if name == "py_run" and PY_NEVER_RE.search(str(args.get("code", ""))):
        return "never", "that script touches disks, boot settings, the registry or shutdown and will not run"
    if name == "terminal_run":
        cmd = str(args.get("command", ""))
        if NEVER_RE.search(cmd):
            return "never", "that command matches a dangerous pattern and will not run"
    if name == "ui_hotkey":
        why = key_never(normalise_keys(args.get("keys", "")))
        if why:
            return "never", why
    if name == "media_key" and str(args.get("key", "")).strip().lower() not in MEDIA_KEYS:
        return "never", "only play/pause, next, previous, stop and volume keys are allowed"
    if name in ("ui_scroll", "ui_focus", "app_open", "screen_look"):
        return "auto", ""
    return DECISION.get(klass, "approval"), ""


def risk_tags(name: str, args: dict):
    if name == "ui_hotkey":
        k = normalise_keys(args.get("keys", "")) or ""
        return [tag for rx, tag in KEY_RISK if rx.search(k)]
    if name == "py_run":
        code = str(args.get("code", ""))
        return [tag for rx, tag in PY_RISK_TAGS if rx.search(code)]
    if name == "fs_write":
        return _write_tags(args.get("path", ""))
    if name == "download_file":
        return _download_tags(args.get("url", ""))
    if name != "terminal_run":
        return []
    cmd = str(args.get("command", ""))
    return [tag for rx, tag in RISK_TAGS if rx.search(cmd)]
