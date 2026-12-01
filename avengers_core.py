"""
AVENGERS Core v0.1
A small local agent: Ollama model + a few safe tools + a permission layer.

Run:  python avengers_core.py
Model: set AVENGERS_MODEL to change (default: qwen-ufo, i.e. qwen2.5:7b with 12k context)

Permission levels
  1 SAFE       runs automatically (open allowed apps, read/list files, type into a chosen window)
  2 CONTROLLED asks you y/N first (write files)
  3 SENSITIVE  asks you y/N first, and dangerous patterns are blocked outright (PowerShell)
"""
import ctypes
import json
import os
import re
import subprocess
import time
from pathlib import Path

import requests

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434/api/chat")
MODEL = os.environ.get("AVENGERS_MODEL", "qwen-ufo")
MAX_STEPS = 8
HOME = Path.home().resolve()

# Only these apps can be opened by name.
APPS = {
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "calc": "calc.exe",
    "paint": "mspaint.exe",
    "explorer": "explorer.exe",
    "chrome": "chrome.exe",
    "edge": "msedge.exe",
    "terminal": "wt.exe",
}

# Never allowed, even if you press y.
BLOCKED = re.compile(
    r"(remove-item.*-recurse|\brm\s+-r|\bdel\s+/s|\brd\s+/s|\bformat\b|diskpart|"
    r"reg\s+delete|shutdown|restart-computer|bcdedit|net\s+user|set-executionpolicy|"
    r"\biex\b|invoke-expression|invoke-webrequest|\bcurl\b|\bwget\b|start-process.*-verb\s+runas)",
    re.I,
)

TERMINAL_WORDS = ("powershell", "command prompt", "terminal", "cmd.exe")


# ---------------------------------------------------------------- helpers
def confirm(message: str) -> bool:
    answer = input(f"\n[PERMISSION] {message}\nAllow? (y/N): ").strip().lower()
    return answer in ("y", "yes")


def safe_path(path_str: str) -> Path:
    """Resolve a path and make sure it is inside your user folder."""
    p = Path(os.path.expandvars(os.path.expanduser(path_str)))
    if not p.is_absolute():
        p = HOME / p
    p = p.resolve()
    if p != HOME and HOME not in p.parents:
        raise PermissionError(f"Path is outside your user folder: {p}")
    return p


# ------------------------------------------------------------------ tools
def open_app(name: str) -> str:
    key = name.strip().lower()
    exe = APPS.get(key)
    if not exe:
        return f"ERROR: '{name}' is not in the allowed apps: {', '.join(sorted(APPS))}"
    subprocess.Popen(f'start "" {exe}', shell=True)
    time.sleep(1.5)
    return f"Opened {key}."


def type_text(text: str, window_title: str) -> str:
    """Focus a window whose title contains window_title, then type text into it."""
    low = window_title.lower()
    if any(w in low for w in TERMINAL_WORDS):
        return "ERROR: typing into terminal windows is blocked."
    try:
        import pyautogui
        from pywinauto import Desktop
    except ImportError as e:
        return f"ERROR: missing package: {e}"
    wins = Desktop(backend="uia").windows(title_re=f".*{re.escape(window_title)}.*")
    wins = [w for w in wins if w.is_visible()]
    if not wins:
        return f"ERROR: no visible window with '{window_title}' in its title."
    wins[0].set_focus()
    time.sleep(0.5)
    # Safety check: confirm the focused window is the one we meant.
    hwnd = ctypes.windll.user32.GetForegroundWindow()
    buf = ctypes.create_unicode_buffer(256)
    ctypes.windll.user32.GetWindowTextW(hwnd, buf, 256)
    active = buf.value
    if any(w in active.lower() for w in TERMINAL_WORDS):
        return "ERROR: a terminal window had focus, so nothing was typed."
    pyautogui.write(text, interval=0.02)
    return f"Typed {len(text)} characters into '{active}'."


def list_dir(path: str) -> str:
    p = safe_path(path)
    if not p.is_dir():
        return f"ERROR: not a folder: {p}"
    items = sorted(p.iterdir(), key=lambda x: (x.is_file(), x.name.lower()))[:100]
    return "\n".join(("[D] " if i.is_dir() else "[F] ") + i.name for i in items) or "(empty)"


def read_file(path: str) -> str:
    p = safe_path(path)
    if not p.is_file():
        return f"ERROR: not a file: {p}"
    return p.read_text(encoding="utf-8", errors="replace")[:4000]


def write_file(path: str, content: str) -> str:
    p = safe_path(path)
    exists = "OVERWRITE existing file" if p.exists() else "create new file"
    if not confirm(f"Write file ({exists}): {p}  [{len(content)} chars]"):
        return "DENIED by user."
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return f"Wrote {p}"


def run_powershell(command: str) -> str:
    if BLOCKED.search(command):
        return "BLOCKED: that command matches a dangerous pattern and will not run."
    if not confirm(f"Run PowerShell command:\n    {command}"):
        return "DENIED by user."
    r = subprocess.run(
        ["powershell", "-NoProfile", "-Command", command],
        capture_output=True, text=True, timeout=60,
    )
    out = (r.stdout + ("\n" + r.stderr if r.stderr else "")).strip()
    return out[:3000] or "(no output)"


def _tool(name, description, props, required):
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": props, "required": required},
        },
    }


S = {"type": "string"}
TOOLS = {
    "open_app": (open_app, 1, _tool("open_app", "Open an allowed app by name (notepad, calculator, paint, explorer, chrome, edge, terminal).", {"name": S}, ["name"])),
    "type_text": (type_text, 1, _tool("type_text", "Type text into a window. window_title is part of the window title, e.g. 'Notepad'.", {"text": S, "window_title": S}, ["text", "window_title"])),
    "list_dir": (list_dir, 1, _tool("list_dir", "List files in a folder inside the user's home folder.", {"path": S}, ["path"])),
    "read_file": (read_file, 1, _tool("read_file", "Read a text file inside the user's home folder.", {"path": S}, ["path"])),
    "write_file": (write_file, 2, _tool("write_file", "Create or overwrite a text file. Asks the user first.", {"path": S, "content": S}, ["path", "content"])),
    "run_powershell": (run_powershell, 3, _tool("run_powershell", "Run a PowerShell command. Asks the user first. Dangerous commands are blocked.", {"command": S}, ["command"])),
}

SYSTEM_PROMPT = (
    "You are AVENGERS Core, a personal assistant that controls the user's Windows laptop through tools. "
    "Use a tool whenever the user asks you to do something on the computer. "
    "Only say a task is done after a tool result confirms it. "
    "If a tool returns ERROR, DENIED or BLOCKED, tell the user plainly and do not retry the same call. "
    "Keep replies short."
)


# ------------------------------------------------------------- agent loop
def call_model(messages):
    r = requests.post(
        OLLAMA_URL,
        json={
            "model": MODEL,
            "messages": messages,
            "tools": [t[2] for t in TOOLS.values()],
            "stream": False,
            "options": {"temperature": 0},
        },
        timeout=300,
    )
    r.raise_for_status()
    return r.json()["message"]


def run_task(history, user_text):
    history.append({"role": "user", "content": user_text})
    for step in range(1, MAX_STEPS + 1):
        msg = call_model(history)
        history.append(msg)
        calls = msg.get("tool_calls") or []
        if not calls:
            return msg.get("content", "").strip() or "(no reply)"
        for call in calls:
            name = call["function"]["name"]
            args = call["function"].get("arguments") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {}
            entry = TOOLS.get(name)
            print(f"  [step {step}] {name}({args})")
            if not entry:
                result = f"ERROR: unknown tool '{name}'"
            else:
                try:
                    result = entry[0](**args)
                except TypeError as e:
                    result = f"ERROR: bad arguments: {e}"
                except Exception as e:  # keep the agent alive
                    result = f"ERROR: {type(e).__name__}: {e}"
            print(f"           -> {str(result)[:200]}")
            history.append({"role": "tool", "tool_name": name, "content": str(result)})
    return "Stopped: too many steps without finishing."


def main():
    print(f"AVENGERS Core v0.1  |  model: {MODEL}  |  type 'exit' to quit")
    history = [{"role": "system", "content": SYSTEM_PROMPT}]
    while True:
        try:
            text = input("\nYou> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if text.lower() in ("exit", "quit"):
            break
        if not text:
            continue
        try:
            print("AVENGERS>", run_task(history, text))
        except requests.exceptions.ConnectionError:
            print("ERROR: cannot reach Ollama. Is it running?  (try: ollama serve)")
        except Exception as e:
            print(f"ERROR: {type(e).__name__}: {e}")
        # keep memory small: system prompt + last 20 messages
        if len(history) > 21:
            history[:] = [history[0]] + history[-20:]


if __name__ == "__main__":
    main()
