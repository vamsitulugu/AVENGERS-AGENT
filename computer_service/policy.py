"""What each kind of action may do. Enforced by the engine (backend), never by the UI.

  auto      runs at once (read-only)
  approval  waits for an explicit approve call
  never     refused, whatever anyone clicks
"""
import re

READ, BROWSE, UI_INPUT, WRITE, EXEC, GATE = "read", "browse", "ui_input", "write", "exec", "gate"
DECISION = {READ: "auto", BROWSE: "auto", UI_INPUT: "approval", WRITE: "approval", EXEC: "approval", GATE: "approval"}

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


def decide(klass: str, name: str, args: dict):
    """Returns (decision, reason). 'never' wins over everything."""
    if name == "terminal_run":
        cmd = str(args.get("command", ""))
        if NEVER_RE.search(cmd):
            return "never", "that command matches a dangerous pattern and will not run"
    return DECISION.get(klass, "approval"), ""


def risk_tags(name: str, args: dict):
    if name != "terminal_run":
        return []
    cmd = str(args.get("command", ""))
    return [tag for rx, tag in RISK_TAGS if rx.search(cmd)]
