"""Starts the computer service in the background when the desktop window opens (and stops it again on exit)."""
import atexit
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path


def _healthy(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/v1/health", timeout=1.0) as r:
            return r.status == 200
    except Exception:
        return False


REQUIRED = ("py_run", "download_file")   # actions a current service must have (Phase 8)


def _stale(port):
    """True when a service is listening but it is an OLD build (it does not know the newer actions), for example one left running
    from before an update. Such a service answers 'unknown action', so it is replaced."""
    import json
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/v1/health", timeout=1.5) as r:
            names = json.loads(r.read().decode("utf-8")).get("names") or []
    except Exception:
        return False
    return not all(n in names for n in REQUIRED)


def _kill_listener(port):
    """Windows: stop whatever listens on the port (only used on a stale service). Returns True when something was stopped."""
    if sys.platform != "win32":
        return False
    try:
        out = subprocess.run(["netstat", "-ano", "-p", "tcp"], capture_output=True, text=True, timeout=10).stdout
        pids = {ln.split()[-1] for ln in out.splitlines() if f"127.0.0.1:{port}" in ln and "LISTENING" in ln}
        for pid in pids:
            if pid.isdigit() and int(pid) != os.getpid():
                subprocess.run(["taskkill", "/F", "/PID", pid], capture_output=True, timeout=10)
        time.sleep(1.0)
        return bool(pids)
    except Exception:
        return False


def ensure_running(port=None, wait=10.0, repo=None):
    """Returns (is_running, process_or_None). Never raises."""
    port = int(port or os.environ.get("AVENGERS_SERVICE_PORT", "8766"))
    if _healthy(port):
        if not (_stale(port) and _kill_listener(port)):
            return True, None
    repo = Path(repo or Path(__file__).resolve().parent.parent)
    env = dict(os.environ, AVENGERS_SERVICE_PORT=str(port))
    flags = 0x08000000 if sys.platform == "win32" else 0     # CREATE_NO_WINDOW
    try:
        proc = subprocess.Popen([sys.executable, "-m", "computer_service"], cwd=str(repo), env=env,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                                creationflags=flags)
    except Exception:
        return False, None
    atexit.register(stop, proc)
    end = time.time() + wait
    while time.time() < end:
        if _healthy(port):
            return True, proc
        if proc.poll() is not None:
            return False, None
        time.sleep(0.25)
    return False, proc


def stop(proc):
    try:
        if proc and proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=5)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
