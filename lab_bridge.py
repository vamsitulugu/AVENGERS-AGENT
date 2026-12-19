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
CHAT_LEN = 80      # chat lines kept for the hologram screens
PANEL_MAX = 3000   # tasks / memory text sent to the lab (the lab accepts at most 16 KB per message)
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
        self.chat = []        # [{label, k: you|bot|sys, text}] shown on each character's hologram screen
        self.tasks = ""
        self.memory = ""
        self.missions = {}     # id -> background mission info (team/missions.py)
        self.approvals = None  # {online, stopped, pending: [str], running: [str]}
        self.pending_you = ""  # what you typed; it goes to whichever hero gets picked

    def _add_chat(self, label, k, text):
        if label in self.agents and label != "CHAT" and text:
            self.chat = (self.chat + [{"label": label, "k": k, "text": _s(text, 600)}])[-CHAT_LEN:]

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
            if kind == "you":
                self.pending_you = _s(info.get("text"), 600)
                self.seq += 1
                return
            if kind in ("route", "thinking", "tool", "step") and self.pending_you and label:
                self._add_chat(label, "you", self.pending_you)
                self.pending_you = ""
            if kind == "chat":
                self._add_chat(label, _s(info.get("k"), 4) or "bot", info.get("text"))
                self.seq += 1
                return
            if kind == "panels":
                self.tasks, self.memory = _s(info.get("tasks"), PANEL_MAX), _s(info.get("memory"), PANEL_MAX)
                self.seq += 1
                return
            if kind == "approvals":
                self.approvals = {"online": bool(info.get("online")), "stopped": bool(info.get("stopped")),
                                  "pending": [_s(x, 160) for x in list(info.get("pending") or [])[:6]],
                                  "running": [_s(x, 160) for x in list(info.get("running") or [])[:6]]}
                self.seq += 1
                return
            if kind == "mission":
                mid = info.get("id")
                if mid is not None:
                    self.missions[mid] = {"id": mid, "label": _s(label, 24), "hero": _s(info.get("hero"), 24), "task": _s(info.get("task"), 80),
                                          "state": _s(info.get("state"), 12), "detail": _s(info.get("detail"), 140)}
                    for old in [k for k, v in self.missions.items() if v["state"] not in ("running", "waiting")][:-8]:
                        del self.missions[old]
                self.seq += 1
                return
            if info.get("mission") is not None and kind in ("thinking", "tool"):
                # a background mission must never steal the single spotlight: only that hero's own status line changes
                if label in self.agents and self.active != label:
                    self.agents[label].update(status="working", detail="mission: " + (_s(info.get("name"), 40) or "thinking"))
                    self.seq += 1
                return
            if kind == "clear_chat":
                self.chat = []
                self.seq += 1
                return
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
                    "plan": self.plan, "agents": self.agents, "log": self.log, "chat": self.chat,
                    "tasks": self.tasks, "memory": self.memory, "approvals": self.approvals, "missions": list(self.missions.values()), "server_time": round(time.time(), 1)}


# ---- sender side (desktop window) ---------------------------------------------------------------
_q = queue.Queue(maxsize=200)
_started = False
_down_until = 0.0
_start_lock = threading.Lock()
_cache = {"chat": [], "panels": None, "approvals": None}
_was_down = False


def _post(kind, info):
    body = json.dumps({"kind": kind, "info": info}, default=str).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/event", data=body, method="POST",
                                 headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=0.5).close()


def _remember(kind, info):
    if kind == "chat":
        _cache["chat"] = (_cache["chat"] + [info])[-CHAT_LEN:]
    elif kind == "clear_chat":
        _cache["chat"] = []
    elif kind in ("panels", "approvals"):
        _cache[kind] = info


def _worker():
    global _down_until, _was_down
    while True:
        kind, info = _q.get()
        if time.time() < _down_until:
            continue
        try:
            if _was_down:  # the lab just (re)started: give it everything it missed
                _was_down = False
                for c in list(_cache["chat"]):
                    _post("chat", c)
                for k in ("panels", "approvals"):
                    if _cache[k] is not None:
                        _post(k, _cache[k])
            _post(kind, info)
        except Exception:
            _was_down = True
            _down_until = time.time() + 3  # lab not running: stop trying for a moment


def send(kind, info=None):
    """Fire-and-forget. Safe to call from any thread, including the agent worker."""
    global _started
    try:
        with _start_lock:
            if not _started:
                threading.Thread(target=_worker, daemon=True).start()
                _started = True
        _remember(kind, info or {})
        _q.put_nowait((kind, info or {}))
    except Exception:
        pass
