"""Developer hero: "run my tests", "what did I change", "commit and push".

Order for shipping: tests -> secret check -> ONE approval showing files and message -> commit -> push.
No shell is used, nothing is ever force-pushed, and a failing test stops everything.
The project is this folder; set AVENGERS_DEV_REPO to work on another one.
"""
import os
import re
import subprocess
import sys
from pathlib import Path

_CORE = None
SECRET_FILE = re.compile(r"(^|/)(\.env(\..*)?|brain_api(?!\.example)[^/]*\.json[^/]*|credentials[^/]*\.json[^/]*|id_rsa[^/]*|id_ed25519[^/]*|[^/]*\.(pem|key|pfx))$", re.I)
SECRET_TEXT = re.compile(r"(sk-[A-Za-z0-9_\-]{20,}|gsk_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_\-]{35}|gh[pousr]_[A-Za-z0-9]{36}|"
                         r"github_pat_\w{40,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----)")


def repo():
    return Path(os.environ.get("AVENGERS_DEV_REPO") or Path(__file__).resolve().parent.parent)


def _run(args, timeout=60):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", PYTHONIOENCODING="utf-8")
    try:
        p = subprocess.run(args, cwd=repo(), capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, env=env, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return 1, f"timed out after {timeout} seconds"
    except OSError as e:
        return 1, str(e)
    return p.returncode, (p.stdout + p.stderr).rstrip()


def _git(*args, timeout=60):
    return _run(["git", "-c", "core.quotepath=off", *args], timeout)


def changes():
    """[(status, path)] for everything that would be committed, or None when git fails."""
    code, out = _git("status", "--porcelain", "-z", "--untracked-files=all", "--no-renames")
    if code:
        return None
    return [(e[:2].strip(), e[3:]) for e in out.split("\0") if len(e) > 3]


def secrets_in(files):
    bad = []
    for status, name in files:
        if status == "D":
            continue
        if SECRET_FILE.search(name):
            bad.append(name)
            continue
        if status == "??":
            f = repo() / name
            text = f.read_text(encoding="utf-8", errors="ignore") if f.is_file() and f.stat().st_size < 2_000_000 else ""
        else:   # only the lines being added
            text = "\n".join(l for l in _git("diff", "HEAD", "--", name)[1].splitlines() if l.startswith("+"))
        if SECRET_TEXT.search(text):
            bad.append(name)
    return bad


def run_tests():
    """(passed, summary)"""
    cmd = [sys.executable, "run_tests.py"] if (repo() / "run_tests.py").exists() else [sys.executable, "-m", "pytest", "-q"]
    code, out = _run(cmd, timeout=900)
    lines = out.splitlines()
    total = next((l.strip("= ") for l in reversed(lines) if re.search(r"\d+ (passed|failed|error)", l)), "")
    if code == 0:
        return True, f"Tests passed: {total}"
    failed = [l.split(" - ")[0].replace("FAILED ", "").split("::")[-1] for l in lines if l.startswith(("FAILED ", "ERROR "))]
    if not total and not failed:
        return False, "Tests could not run: " + " | ".join(lines[-3:])
    return False, f"Tests failed: {total}" + ("".join(f"\n  {n}" for n in failed[:8]))


def suggest_message(files):
    names = [Path(p).stem for _, p in files]
    verb = "Add" if all(s in ("??", "A") for s, _ in files) else "Remove" if all(s == "D" for s, _ in files) else "Update"
    return f"{verb} {', '.join(names[:3])}" + (f" and {len(names) - 3} more" if len(names) > 3 else "")


def _listing(files):
    return "\n".join(f"  {s:2} {p}" for s, p in files[:25]) + (f"\n  ...and {len(files) - 25} more" if len(files) > 25 else "")


def dev_test():
    ok, text = run_tests()
    return text if ok else "ERROR: " + text


def dev_changes():
    files = changes()
    if files is None:
        return "ERROR: this folder is not a git project, or git is not installed."
    return f"{len(files)} changed file(s):\n{_listing(files)}" if files else "Nothing has changed."


def dev_ship(message=""):
    code, branch = _git("symbolic-ref", "--short", "HEAD")
    if code:
        return "ERROR: you are not on a branch, so I will not commit."
    if not changes():
        return "Nothing to commit."
    passed, summary = run_tests()
    if not passed:
        return "ERROR: nothing was committed. " + summary
    files = changes()   # read again: tests can create files
    if not files:
        return "Nothing to commit."
    bad = secrets_in(files)
    if bad:
        return "BLOCKED: these look like they hold a key or password, so nothing was committed: " + ", ".join(bad[:5])
    message = str(message or "").strip() or suggest_message(files)
    before = _git("diff", "HEAD")[1]
    if not _CORE.confirm(f"Commit and push to '{branch}'\nWarning: pushes code to a remote\n{summary}\nMessage: {message}\n{_listing(files)}"):
        return "DENIED: nothing was committed or pushed."
    if changes() != files or _git("diff", "HEAD")[1] != before:
        return "ERROR: files changed while I was waiting. Nothing was committed, please ask again."
    for step in (["add", "-A"], ["commit", "-m", message]):
        code, out = _git(*step)
        if code:
            return f"ERROR: git {step[0]} failed: {out[-300:]}"
    code, out = _git("push", "-u", "origin", branch, timeout=180)
    if code:
        return f"ERROR: committed '{message}', but the push failed: {out[-300:]}"
    return f"Committed and pushed to {branch}: {message}"


# ------------------------------------------------------------------ voice / typed rules
def dev_fast(text):
    t = str(text or "").strip().rstrip(".!?")
    low = t.lower()
    m = re.match(r"^(?:run (?:my |the )?tests?,? and if (?:they|it) pass(?:es)?,? )?(?:commit and push|ship (?:it|my code))"
                 r"(?:\s+(?:with (?:the )?message|saying)\s+(.+))?$", t, re.I)
    if m:
        return [("IRON_MAN", "dev_ship", {"message": m.group(1)} if m.group(1) else {})]
    if re.match(r"^(?:run|check) (?:my |the |all )?tests$", low):
        return [("IRON_MAN", "dev_test", {})]
    if re.match(r"^(?:what did i change|show (?:me )?(?:my |the )?(?:git )?changes|git status)$", low):
        return [("IRON_MAN", "dev_changes", {})]
    return None


# ------------------------------------------------------------------ registration
SPEC = {
    "dev_test": (dev_test, "Run the project's tests and report failures.", {}),
    "dev_changes": (dev_changes, "List the files changed in the project (git).", {}),
    "dev_ship": (dev_ship, "Run tests, then commit and push after the user approves. message = optional commit message.",
                 {"message": {"type": "string"}}),
}


def install(core):
    global _CORE
    _CORE = core
    for name, (func, desc, props) in SPEC.items():
        core.TOOLS[name] = (func, core._tool(name, desc, props, []))
        if name not in core.SPECIALISTS["IRON_MAN"]["tools"]:
            core.SPECIALISTS["IRON_MAN"]["tools"].append(name)
    core.SELF_EXPLAINING |= set(SPEC)
    core.DISPLAY_TOOLS |= set(SPEC)
    if hasattr(core, "BRAIN_GROUPS"):
        core.BRAIN_GROUPS["devhero"] = list(SPEC)
        core.BRAIN_KEYWORDS["devhero"] = r"\b(tests?|commit|push|git|ship)\b"
