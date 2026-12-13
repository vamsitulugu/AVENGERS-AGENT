"""The decision point. Every action goes through Engine.submit(); the policy is applied HERE, so no client can skip it.

Life of an action:   submit -> (auto) run            -> finished
                     submit -> approval_required -> approve -> running -> finished
                                                  -> reject / cancel / expire / emergency stop -> finished
Every action has ONE final record, readable with wait(id), and every decision is written to the audit log.
"""
import json
import threading
import time
import uuid
from collections import OrderedDict

from . import actions, paths, policy, verify
from .ui import ActionError

APPROVAL_TTL = 600      # seconds a pending request stays valid
ACTION_TIMEOUT = 330    # hard cap for any single action
KEEP_RECORDS = 300

BASE_KEYS = ("id", "action", "agent", "mission_id", "klass", "decision")

# Autonomy sessions (Phase 7): the person says "you can click and type for 15 minutes". Only these low-risk UI inputs can be
# granted. Shell commands, file writes/moves and approval gates are NEVER auto-approved, and the never-list still wins.
GRANTABLE = ("ui_hotkey", "ui_type", "ui_click", "browser_click", "browser_type", "fs_copy")
# Phase 8 "builder session" ("full control for 30 minutes"): ALSO lets code, shell commands, file writes and downloads run
# without asking. It can only be started with builder=True (the voice rule does that), never by a scope list alone. Anything with a
# risk tag (deleting, installing, starting programs, changing settings, sending data out, overwriting, program files) still asks,
# and the never-list still wins.
BUILDER_EXTRA = ("terminal_run", "py_run", "fs_write", "fs_move", "download_file")
GRANT_DEFAULT_MIN, GRANT_MAX_MIN = 15, 60


class _Ctx:
    """What a running handler may use: track its processes (for cancel / emergency stop) and report ran-but-failed."""
    def __init__(self, engine):
        self.e, self.ok = engine, True
        self.cancelled = self.timed_out = False
        self.procs = set()

    def track(self, p):
        with self.e._lock:
            self.e._procs.add(p)
            self.procs.add(p)
            late = self.cancelled or self.e.stop_flag
        if late:   # cancel / emergency stop arrived while the process was still starting: kill it now
            actions.kill_tree(p)

    def untrack(self, p):
        with self.e._lock:
            self.e._procs.discard(p)
            self.procs.discard(p)

    def stopped(self):
        return self.e.stop_flag or self.cancelled

    def set_ok(self, ok):
        self.ok = bool(ok)

    def cancel(self):
        self.cancelled = True
        for p in list(self.procs):
            actions.kill_tree(p)


def _short(args):
    out = {}
    for k, v in (args or {}).items():
        s = v if isinstance(v, (int, float, bool)) or v is None else str(v)
        out[k] = (f"<{len(s)} chars>" if k in ("content", "text") and isinstance(s, str)
                  else (s[:160] if isinstance(s, str) else s))
    return out


class Engine:
    def __init__(self, registry=None):
        self.registry = registry if registry is not None else actions.REGISTRY
        self._lock = threading.RLock()
        self._procs, self.stop_flag = set(), False
        self.seq, self.events, self.listeners = 0, [], []
        self.pending = {}                 # id -> pending request
        self.running = {}                 # id -> {"ctx", "base", "started"}
        self.records = OrderedDict()      # id -> {"event", "final", "state"}
        self.audit_path = paths.data_dir() / "service_audit.jsonl"
        self.grants = {}                  # id -> {"id","scope","until","by","created"}

    # ------------------------------------------------------------ events, audit, records
    def _event(self, **e):
        with self._lock:
            self.seq += 1
            e.update(seq=self.seq, ts=round(time.time(), 2))
            self.events = (self.events + [e])[-500:]
            ls = list(self.listeners)
        for fn in ls:
            try:
                fn(e)
            except Exception:
                pass
        return e

    def _audit(self, rec):
        rec["ts"] = time.strftime("%Y-%m-%d %H:%M:%S")
        try:
            with open(self.audit_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, default=str) + "\n")
        except Exception:
            pass

    def audit_tail(self, n=50):
        try:
            lines = self.audit_path.read_text(encoding="utf-8").splitlines()[-n:]
            return [json.loads(x) for x in lines]
        except Exception:
            return []

    def _rec(self, rid, state):
        with self._lock:
            r = self.records.get(rid)
            if r is None:
                r = self.records[rid] = {"event": threading.Event(), "final": None, "state": state}
                while len(self.records) > KEEP_RECORDS:
                    old = next((k for k, v in self.records.items() if v["final"] is not None), None)
                    if old is None:
                        break
                    self.records.pop(old)
            r["state"] = state
            return r

    def _finish(self, base, status, result=None, error="", t0=None, by="", extra=None):
        ok = status == "completed"
        rec = {**base, "status": status, "ok": ok, "error": error, "result": result,
               "duration_ms": int((time.time() - t0) * 1000) if t0 else 0}
        r = self._rec(base["id"], "done")
        r["final"] = rec
        r["event"].set()
        self._event(kind="finished", **{k: rec[k] for k in ("id", "action", "agent", "mission_id", "status", "ok")})
        row = {k: rec[k] for k in ("id", "action", "agent", "status", "ok", "error")}
        row.update(klass=base.get("klass", ""), approved=base.get("approved", False))
        if by:
            row["by"] = by
        if extra:
            row.update(extra)
        self._audit(row)
        return rec

    def _finish_pending(self, p, status, error, by=""):
        base = {k: p[k] for k in BASE_KEYS if k in p}
        return self._finish(base, status, error=error, by=by,
                            extra={"description": p.get("description", "")[:300], "affected": p.get("affected", [])[:6]})

    # ------------------------------------------------------------ main entry
    def submit(self, name, args=None, agent="", mission_id=""):
        args = args if isinstance(args, dict) else {}
        rid = uuid.uuid4().hex[:12]
        base = {"id": rid, "action": name, "agent": agent, "mission_id": mission_id}
        spec = self.registry.get(name)
        if not spec:
            return self._finish(base, "failed", error=f"unknown action '{name}'")
        base["klass"] = spec.klass
        bad = sorted(set(args) - set(spec.params))
        if bad:   # a wrong argument must fail loudly, never be silently ignored
            return self._finish(base, "failed", error=f"unknown argument(s) {bad} for {name}; allowed: {list(spec.params) or 'none'}")
        if self.stop_flag:
            return self._finish(base, "stopped", error="emergency stop is active; call resume first")
        decision, why = policy.decide(spec.klass, name, args)
        base["decision"] = decision
        if decision == "never":
            return self._finish(base, "blocked", error=why)
        if decision == "approval":
            gid = self._session_for(name, args)
            if gid:
                if spec.check:
                    try:
                        spec.check(args)
                    except (ActionError, PermissionError) as ex:
                        return self._finish(base, "failed", error=str(ex))
                base["approved"], base["decision"] = True, "session"
                self._audit({**base, "status": "approved", "by": f"session:{gid}", "args": _short(args)})
                return self._execute(spec, args, base)
            if spec.check:
                try:   # never ask the user to approve something that cannot work
                    spec.check(args)
                except (ActionError, PermissionError) as e:
                    return self._finish(base, "failed", error=str(e))
            text, affected = spec.describe(args)
            tags = policy.risk_tags(name, args)
            with self._lock:
                self._expire()
                self.pending[rid] = {**base, "args": args, "description": text, "affected": affected,
                                     "tags": tags, "created": time.time()}
                self._rec(rid, "pending")
            self._event(kind="approval_required", **base)
            self._audit({**base, "status": "approval_required", "args": _short(args),
                         "description": text[:300], "affected": affected[:6], "tags": tags})
            return {**base, "ok": False, "status": "approval_required", "description": text,
                    "affected": affected, "tags": tags}
        return self._execute(spec, args, base)

    # ------------------------------------------------------------ autonomy sessions
    def _prune_grants(self):
        now = time.time()
        for k in [k for k, g in self.grants.items() if g["until"] <= now]:
            g = self.grants.pop(k)
            self._audit({"action": "AUTONOMY_END", "status": "expired", "id": k, "scope": g["scope"]})
            self._event(kind="grant_ended", id=k)

    def _session_for(self, name, args):
        """Id of a live session that covers this action, else ''. Risky key combos (delete, close) still ask."""
        with self._lock:
            self._prune_grants()
            if self.stop_flag or name not in GRANTABLE + BUILDER_EXTRA or policy.risk_tags(name, args):
                return ""
            for g in self.grants.values():
                if name in g["scope"]:
                    return g["id"]
        return ""

    def grant(self, scope=None, minutes=GRANT_DEFAULT_MIN, by="", builder=False):
        allowed = GRANTABLE + BUILDER_EXTRA if builder else GRANTABLE
        want = [s for s in (scope or allowed) if s in allowed]
        if not want:
            return {"ok": False, "error": f"nothing grantable in that scope; allowed: {list(allowed)}"}
        try:
            minutes = max(1, min(int(minutes), GRANT_MAX_MIN))
        except (TypeError, ValueError):
            minutes = GRANT_DEFAULT_MIN
        if self.stop_flag:
            return {"ok": False, "error": "emergency stop is active; call resume first"}
        g = {"id": uuid.uuid4().hex[:8], "scope": want, "until": time.time() + minutes * 60, "by": by[:40], "created": time.time()}
        with self._lock:
            self.grants[g["id"]] = g
        self._audit({"action": "BUILDER_START" if builder else "AUTONOMY_START", "status": "granted", "id": g["id"], "scope": want,
                     "minutes": minutes, "by": by[:40]})
        self._event(kind="grant_started", id=g["id"], minutes=minutes)
        return {"ok": True, "id": g["id"], "scope": want, "minutes": minutes, "builder": bool(builder)}

    def revoke(self, gid=None, by=""):
        with self._lock:
            ids = [gid] if gid else list(self.grants)
            gone = [self.grants.pop(i) for i in ids if i in self.grants]
        for g in gone:
            self._audit({"action": "AUTONOMY_END", "status": "revoked", "id": g["id"], "by": by[:40]})
            self._event(kind="grant_ended", id=g["id"])
        return {"ok": True, "revoked": len(gone)}

    def list_grants(self):
        with self._lock:
            self._prune_grants()
            now = time.time()
            return [{"id": g["id"], "scope": g["scope"], "seconds_left": int(g["until"] - now)} for g in self.grants.values()]

    def _expire(self):
        now = time.time()
        for k in [k for k, v in self.pending.items() if now - v["created"] > APPROVAL_TTL]:
            self._finish_pending(self.pending.pop(k), "expired", "nobody answered in time", by="system")

    # ------------------------------------------------------------ decisions
    def approve(self, rid, by="", wait=True):
        with self._lock:
            self._expire()
            p = self.pending.pop(rid, None)
        if not p:
            return {"id": rid, "ok": False, "status": "failed", "error": "no such pending approval (expired or already handled)"}
        base = {k: p[k] for k in BASE_KEYS if k in p}
        if self.stop_flag:
            return self._finish(base, "stopped", error="emergency stop is active", by=by)
        base["approved"] = True
        self._audit({**base, "status": "approved", "by": by, "description": p["description"][:300], "affected": p["affected"][:6]})
        self._rec(rid, "running")
        spec = self.registry[p["action"]]
        if not wait:
            threading.Thread(target=self._execute, args=(spec, p["args"], base), daemon=True).start()
            return {**base, "ok": False, "status": "running"}
        return self._execute(spec, p["args"], base)

    def reject(self, rid, by="", reason="rejected by user"):
        with self._lock:
            p = self.pending.pop(rid, None)
        if not p:
            return {"id": rid, "ok": False, "status": "failed", "error": "no such pending approval"}
        return self._finish_pending(p, "rejected", reason, by=by)

    def cancel(self, rid, by=""):
        """Cancel a pending request (nothing runs) or a RUNNING action (its processes are killed)."""
        with self._lock:
            p = self.pending.pop(rid, None)
            run = self.running.get(rid)
        if p:
            return self._finish_pending(p, "cancelled", "cancelled before it ran", by=by)
        if run:
            self._audit({**run["base"], "status": "cancel_requested", "by": by})
            run["ctx"].cancel()
            return self.wait(rid, 15)
        r = self.records.get(rid)
        if r and r["final"]:
            return r["final"]
        return {"id": rid, "ok": False, "status": "failed", "error": "no such action"}

    # ------------------------------------------------------------ execution
    def _execute(self, spec, args, base):
        self._event(kind="started", **base)
        ctx, t0 = _Ctx(self), time.time()
        rid = base["id"]
        self._rec(rid, "running")
        with self._lock:
            self.running[rid] = {"ctx": ctx, "base": base, "started": t0}

        def on_timeout():
            ctx.timed_out = True
            ctx.cancel()
        timer = threading.Timer(ACTION_TIMEOUT, on_timeout)
        timer.daemon = True
        timer.start()
        before = verify.snapshot(spec.name, args)
        try:
            result, err = spec.handler(args, ctx), ""
        except (ActionError, PermissionError) as e:
            result, err = None, str(e)
        except Exception as e:
            result, err = None, f"{type(e).__name__}: {str(e)[:200]}"
        finally:
            timer.cancel()
            with self._lock:
                self.running.pop(rid, None)
        by = base.get("approved") and "approved" or ""
        if ctx.timed_out:
            return self._finish(base, "failed", result, "action timed out", t0)
        if self.stop_flag:
            return self._finish(base, "stopped", result, "emergency stop", t0)
        if ctx.cancelled:
            return self._finish(base, "cancelled", result, "cancelled by user", t0)
        if err:
            return self._finish(base, "failed", None, err, t0)
        if ctx.ok:   # Phase 10: look at the outcome before calling it done
            try:
                problem, note = verify.check(spec.name, args, result, before)
            except Exception:
                problem, note = "", ""   # a broken checker never breaks an action
            if problem:
                return self._finish(base, "failed", result, "it ran, but the check failed: " + problem, t0)
            if note and isinstance(result, dict):
                result["verified"] = note
        return self._finish(base, "completed" if ctx.ok else "failed", result, t0=t0,
                            error="" if ctx.ok else "the command ran but reported failure (see result)")

    # ------------------------------------------------------------ views
    def wait(self, rid, timeout=25):
        with self._lock:
            self._expire()
            r = self.records.get(rid)
        if r is None:
            return {"id": rid, "ok": False, "status": "unknown"}
        if r["final"] is None:
            r["event"].wait(max(0, min(float(timeout), 60)))
            with self._lock:
                self._expire()
        if r["final"] is not None:
            return r["final"]
        return {"id": rid, "ok": False, "status": r["state"]}

    def list_pending(self):
        with self._lock:
            self._expire()
            now = time.time()
            return [{**{k: v for k, v in p.items() if k != "args"}, "age": int(now - p["created"])} for p in self.pending.values()]

    def list_running(self):
        with self._lock:
            now = time.time()
            return [{**{k: v["base"].get(k) for k in ("id", "action", "agent", "mission_id")}, "seconds": int(now - v["started"])}
                    for v in self.running.values()]

    def state(self):
        return {"stopped": self.stop_flag, "pending": self.list_pending(), "running": self.list_running()}

    # ------------------------------------------------------------ emergency stop
    def stop(self):
        with self._lock:
            self.stop_flag = True
            pend = list(self.pending.values())
            self.pending.clear()
            runs = list(self.running.values())
            procs = list(self._procs)
        self.revoke(by="stop")   # an emergency stop also ends every autonomy session
        for p in pend:
            self._finish_pending(p, "stopped", "emergency stop", by="stop")
        for r in runs:
            r["ctx"].cancel()
        for p in procs:
            actions.kill_tree(p)
        self._event(kind="emergency_stop", killed=len(procs), dropped_approvals=len(pend))
        self._audit({"action": "EMERGENCY_STOP", "status": "stopped", "killed": len(procs), "dropped": len(pend), "running": len(runs)})
        return {"stopped": True, "killed_processes": len(procs), "dropped_approvals": len(pend), "cancelled_running": len(runs)}

    def resume(self):
        self.stop_flag = False
        self._event(kind="resumed")
        self._audit({"action": "RESUME", "status": "resumed"})
        return {"stopped": False}
