"""Tiny standard-library client used by avengers_core and the desktop window (no new dependency for the agent process)."""
import json
import os
import urllib.error
import urllib.request

from . import paths

PORT = int(os.environ.get("AVENGERS_SERVICE_PORT", "8766"))
BASE = f"http://127.0.0.1:{PORT}"


class ServiceDown(Exception):
    pass


def _token():
    try:
        return (paths.data_dir() / "service_token").read_text(encoding="utf-8").strip()
    except Exception:
        raise ServiceDown("no service token yet (start the service once)")


def _req(method, path, body=None, timeout=360):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(BASE + path, data=data, method=method,
                               headers={"Content-Type": "application/json", "X-Avengers-Token": _token()})
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return json.loads(resp.read() or b"null")
    except urllib.error.HTTPError as e:
        raise ServiceDown(f"service refused the request ({e.code})")
    except (urllib.error.URLError, OSError):
        raise ServiceDown("service is not running")


def healthy(timeout=1.5):
    try:
        with urllib.request.urlopen(BASE + "/v1/health", timeout=timeout) as resp:
            return bool(json.loads(resp.read()).get("ok"))
    except Exception:
        return False


def call(action, args=None, agent="", mission_id=""):
    return _req("POST", "/v1/action", {"action": action, "args": args or {}, "agent": agent, "mission_id": mission_id})


def approve(rid, by="", wait=True):
    return _req("POST", f"/v1/approvals/{rid}/approve?by={by}&wait={'true' if wait else 'false'}", {})


def reject(rid, by=""):
    return _req("POST", f"/v1/approvals/{rid}/reject?by={by}", {})


def cancel(rid, by=""):
    return _req("POST", f"/v1/actions/{rid}/cancel?by={by}", {}, timeout=30)


def wait(rid, timeout=25):
    return _req("GET", f"/v1/actions/{rid}/wait?timeout={timeout}", timeout=timeout + 15)


def state():
    return _req("GET", "/v1/state", timeout=5)


def audit(limit=100):
    return _req("GET", f"/v1/audit?limit={limit}", timeout=10)


def grant(minutes=15, scope=None, by="user:voice", builder=False):
    return _req("POST", "/v1/grants", {"minutes": minutes, "scope": scope, "by": by, "builder": bool(builder)}, timeout=10)


def grants():
    return _req("GET", "/v1/grants", timeout=5)


def revoke(by="user:voice"):
    return _req("DELETE", f"/v1/grants?by={by}", timeout=10)


def stop():
    return _req("POST", "/v1/stop", {}, timeout=15)


def resume():
    return _req("POST", "/v1/resume", {}, timeout=10)
