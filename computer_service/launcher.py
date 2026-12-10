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


def ensure_running(port=None, wait=10.0, repo=None):
    """Returns (is_running, process_or_None). Never raises."""
    port = int(port or os.environ.get("AVENGERS_SERVICE_PORT", "8766"))
    if _healthy(port):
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
