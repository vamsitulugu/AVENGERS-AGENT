"""What each kind of action may do. Enforced by the engine (backend), never by the UI.

  auto      runs at once (read-only)
  approval  waits for an explicit approve call
  never     refused, whatever anyone clicks
"""
import re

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
_WIN_OK = {"win+d"}   # show desktop is the only Windows-key shortcut allowed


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


def decide(klass: str, name: str, args: dict):
    """Returns (decision, reason). 'never' wins over everything."""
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
    if name != "terminal_run":
        return []
    cmd = str(args.get("command", ""))
    return [tag for rx, tag in RISK_TAGS if rx.search(cmd)]
