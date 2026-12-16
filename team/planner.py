"""Planner storage for the lab. Reminders and routines use the same files as the voice commands."""
import datetime
import json
import re
import threading

FILES = {"reminders": ("reminders.json", []), "events": ("events.json", []), "classes": ("timetable.json", []),
         "routines": ("routines.json", {}), "log": ("routine_log.json", {})}
_LOCK = threading.Lock()


def _read(folder, key):
    name, empty = FILES[key]
    path = folder / name
    # a damaged file raises here, so it is never overwritten with an empty one
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else type(empty)()


def _write(folder, key, data):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / FILES[key][0]).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def _clock(v):
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(v)):
        raise ValueError("Pick a time.")
    return v


def handle(folder, d):
    op, today = d.get("op", "get"), datetime.date.today()
    text = str(d.get("text") or "").strip()[:200]
    with _LOCK:
        if op in ("reminders", "events", "classes"):
            if not text:
                raise ValueError("Type a name first.")
            rows = _read(folder, op)
            row = {"id": max([r["id"] for r in rows], default=0) + 1, "text": text, "time": _clock(d.get("time"))}
            if op == "classes":
                row["day"] = int(d.get("day")) % 7   # 0 = Monday
            else:
                day = datetime.date.fromisoformat(d.get("date") or today.isoformat())
                if op == "reminders":
                    row["repeat"] = "daily" if d.get("repeat") == "daily" else "once"
                    if row["repeat"] == "once" and f"{day} {row['time']}" <= datetime.datetime.now().strftime("%Y-%m-%d %H:%M"):
                        raise ValueError("That time has already passed.")
                row["date"] = day.isoformat()
            _write(folder, op, rows + [row])
        elif op == "delete" and d.get("kind") in ("reminders", "events", "classes"):
            _write(folder, d["kind"], [r for r in _read(folder, d["kind"]) if r["id"] != d.get("id")])
        elif op in ("routine", "unroutine"):
            name = str(d.get("name") or "").strip().lower()[:60]
            routines = _read(folder, "routines")
            if op == "unroutine":
                routines.pop(name, None)
            else:
                steps = [s.strip() for s in text.split(",") if s.strip()]
                if not name or not steps:
                    raise ValueError("Give a routine name and its steps.")
                routines[name] = steps
            _write(folder, "routines", routines)
        elif op == "tick":
            log = _read(folder, "log")
            done = log.setdefault(today.isoformat(), {}).setdefault(d.get("name"), [])
            done.remove(text) if text in done else done.append(text)
            _write(folder, "log", log)
        out = {k: _read(folder, k) for k in FILES}
    out["log"] = out["log"].get(today.isoformat(), {})
    return {"ok": True, "today": today.isoformat(), **out}
