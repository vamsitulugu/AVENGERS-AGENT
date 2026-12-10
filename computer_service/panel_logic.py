"""Pure logic behind the Approvals panel (no Tk here, so it is testable anywhere)."""
import json
import threading
import time

from . import client


def fmt_pending(p):
    lines = [str(p.get("description", p.get("action", "?")))]
    if p.get("tags"):
        lines.append("WARNING: " + "; ".join(p["tags"]))
    if p.get("affected"):
        lines.append("Affects: " + ", ".join(p["affected"][:5]))
    who = p.get("agent") or "agent"
    lines.append(f"From: {who}  ·  waiting {p.get('age', 0)}s")
    return "\n".join(lines)


def fmt_running(r):
    return f"Running: {r.get('action')} ({r.get('agent') or 'agent'}) {r.get('seconds', 0)}s"


def fmt_audit(row):
    t = row.get("ts", "")[-8:]
    what = row.get("action", "?")
    st = row.get("status", "?")
    extra = []
    if row.get("agent"):
        extra.append(row["agent"])
    if row.get("by"):
        extra.append("by " + str(row["by"]))
    if row.get("description"):
        extra.append(str(row["description"]).replace("\n", " ")[:90])
    elif row.get("error"):
        extra.append(str(row["error"])[:90])
    return f"{t}  {st:<17} {what}  " + "  ·  ".join(extra)


def new_pending(seen_ids, snapshot):
    """Pending requests we have not announced yet."""
    return [p for p in snapshot.get("pending", []) if p["id"] not in seen_ids]


def snapshot_key(snap):
    return json.dumps({"o": snap.get("online"), "s": snap.get("stopped"),
                       "p": [(p["id"]) for p in snap.get("pending", [])],
                       "r": [(r["id"]) for r in snap.get("running", [])]}, sort_keys=True)


class Watcher(threading.Thread):
    """Polls the service and calls on_snapshot(snapshot) when pending/running/stopped/online changes."""
    def __init__(self, on_snapshot, interval=0.7, fetch=None):
        super().__init__(daemon=True)
        self.on_snapshot, self.interval = on_snapshot, interval
        self.fetch = fetch or client.state
        self._stop_evt = threading.Event()
        self._last = None

    def poll_once(self):
        try:
            snap = dict(self.fetch(), online=True)
        except Exception:
            snap = {"online": False, "stopped": False, "pending": [], "running": []}
        key = snapshot_key(snap)
        # age/seconds tick every second, so also refresh while something is waiting
        if key != self._last or snap["pending"] or snap["running"]:
            self._last = key
            self.on_snapshot(snap)

    def run(self):
        while not self._stop_evt.is_set():
            self.poll_once()
            time.sleep(self.interval)

    def stop(self):
        self._stop_evt.set()
