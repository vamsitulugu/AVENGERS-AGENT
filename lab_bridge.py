"""
Live link between the AVENGERS agents and the 3D Lab (no characters, no new dependencies).

  * LabState  - turns the events that avengers_core emits (request/route/thinking/tool/plan/step/plan_done/idle)
                into one small JSON snapshot the lab page polls.
  * send()    - used by the desktop window: forwards each event to the lab server in a background thread.
                It never blocks, never raises and quietly gives up while the lab is not running.

avengers_core.py is not imported or changed here.
"""
import json
import os
import queue
import threading
import time
import urllib.request

PORT = int(os.environ.get("AVENGERS_LAB_PORT", "8765"))
AGENTS = ("IRON_MAN", "CAPTAIN", "SPIDER_MAN", "HULK", "BLACK_WIDOW", "CHAT")
LOG_LEN = 8
_MAX = 120


def _s(v, n=_MAX):
    return str(v if v is not None else "")[:n]


class LabState:
    def __init__(self):
        self._lock = threading.Lock()
        self.reset()

    def reset(self):
        self.seq = 0
        self.active = None
        self.status = "idle"
        self.detail = ""
        self.plan = None
        self.agents = {a: {"status": "idle", "detail": ""} for a in AGENTS}
        self.log = []

    def _focus(self, label, status, detail):
        label = label if label in self.agents else None
        for a in self.agents.values():
            a["status"], a["detail"] = "idle", ""
        self.active, self.status, self.detail = label, (status if label else "idle"), (_s(detail) if label else "")
        if label:
            self.agents[label].update(status=status, detail=_s(detail))

    def apply(self, kind, info=None):
        info = info if isinstance(info, dict) else {}
        label, kind = info.get("label"), _s(kind, 24)
        with self._lock:
            if kind == "request":
                self._focus("CHAT", "thinking", "routing")
            elif kind == "route":
                self._focus(label, "picked", "picked")
            elif kind == "thinking":
                self._focus(label, "thinking", "thinking")
            elif kind == "tool":
                self._focus(label, "working", "using " + _s(info.get("name"), 40))
            elif kind == "plan":
                steps = info.get("steps") or []
                self.plan = {"state": "planning", "index": 0, "total": len(steps), "task": "",
                             "steps": [_s(x if not isinstance(x, dict) else x.get("task", x), 80) for x in list(steps)[:12]]}
            elif kind == "step":
                i, n = int(info.get("index") or 0), int(info.get("total") or 0)
                self._focus(label, "picked", f"step {i}/{n}")
                if self.plan is None:
                    self.plan = {"steps": []}
                self.plan.update(state="running", index=i, total=n, task=_s(info.get("task"), 80))
            elif kind == "plan_done":
                if self.plan is not None:
                    self.plan.update(state="done" if info.get("ok") else "failed", index=int(info.get("done") or self.plan.get("index", 0)))
                self._focus(None, "idle", "")
            elif kind == "idle":
                self._focus(None, "idle", "")
            else:
                return
            self.seq += 1
            self.log = (self.log + [{"t": round(time.time(), 1), "kind": kind, "label": _s(label, 24), "detail": self.detail}])[-LOG_LEN:]

    def snapshot(self):
        with self._lock:
            return {"seq": self.seq, "active": self.active, "status": self.status, "detail": self.detail,
                    "plan": self.plan, "agents": self.agents, "log": self.log, "server_time": round(time.time(), 1)}


# ---- sender side (desktop window) ---------------------------------------------------------------
_q = queue.Queue(maxsize=200)
_started = False
_down_until = 0.0
_start_lock = threading.Lock()


def _worker():
    global _down_until
    while True:
        kind, info = _q.get()
        if time.time() < _down_until:
            continue
        try:
            body = json.dumps({"kind": kind, "info": info}, default=str).encode()
            req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/event", data=body, method="POST",
                                         headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=0.5).close()
        except Exception:
            _down_until = time.time() + 3  # lab not running: stop trying for a moment


def send(kind, info=None):
    """Fire-and-forget. Safe to call from any thread, including the agent worker."""
    global _started
    try:
        with _start_lock:
            if not _started:
                threading.Thread(target=_worker, daemon=True).start()
                _started = True
        _q.put_nowait((kind, info or {}))
    except Exception:
        pass
