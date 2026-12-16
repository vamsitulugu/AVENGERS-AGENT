"""Phrases that had to wait for a model, so you know which rules to add next.

Kept only on this PC, in avengers_data/slow_phrases.jsonl.   See them:  python -m team.slow_log
AVENGERS_SLOW_LOG=0 turns it off."""
import json
import os
import re
import sys
import time
from pathlib import Path

NAME = "slow_phrases.jsonl"
MAX_BYTES = 512 * 1024


def mask(text):
    """Hide what you dictated and anything that looks private. The command words stay, which is what a rule needs."""
    t = " ".join(str(text or "").split())
    t = re.sub(r"\b(password|passcode|pin|otp|cvv)\b.*", r"\1 ...", t, flags=re.I)
    t = re.sub(r"\b(saying|that says|with the message|message is)\b.*", r"\1 ...", t, flags=re.I)
    t = re.sub(r"^((?:please )?tell \S+) .+", r"\1 ...", t, flags=re.I)
    t = re.sub(r'"[^"]*"|“[^”]*”', '"..."', t)
    t = re.sub(r"\S+@\S+", "<email>", t)
    t = re.sub(r"\+?\d[\d -]{5,}\d", "<number>", t)
    return t[:160]


def record(data_dir, text, brain, seconds):
    """Never raises: a log must not break a request."""
    try:
        data_dir = Path(data_dir)
        if os.environ.get("AVENGERS_SLOW_LOG", "1") == "0" or not str(text or "").strip():
            return
        if "unittest" in sys.modules and data_dir == Path.home().resolve() / "avengers_data":
            return   # test sentences stay out of your real log
        data_dir.mkdir(parents=True, exist_ok=True)
        path = data_dir / NAME
        if path.exists() and path.stat().st_size > MAX_BYTES:   # keep the newer half
            lines = path.read_text(encoding="utf-8").splitlines(True)
            path.write_text("".join(lines[len(lines) // 2:]), encoding="utf-8")
        row = {"at": time.strftime("%Y-%m-%d %H:%M"), "text": mask(text), "brain": bool(brain), "secs": round(seconds, 1)}
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except Exception:
        pass


def summary(data_dir):
    """[(times, average seconds, used the Brain, phrase)], the biggest total wait first."""
    groups = {}
    try:
        lines = (Path(data_dir) / NAME).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    for line in lines:
        try:
            r = json.loads(line)
            key = re.sub(r"[^\w<>. ]+", "", r["text"].lower()).strip(" .")
            g = groups.setdefault(key, [0, 0.0, False, r["text"]])
            g[0] += 1
            g[1] += float(r["secs"])
            g[2] = g[2] or bool(r["brain"])
        except (ValueError, KeyError, TypeError):
            continue
    ranked = sorted(groups.values(), key=lambda g: -g[1])
    return [(n, total / n, brain, text) for n, total, brain, text in ranked]


def main():
    for stream in (sys.stdout,):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")   # Telugu text on an old Windows console
    rows = summary(Path.home().resolve() / "avengers_data")
    if not rows:
        print("Nothing logged yet. Use AVENGERS for a while, then run this again.")
        return
    print("times  avg secs  path   phrase")
    for n, avg, brain, text in rows[:30]:
        print(f"{n:5}  {avg:8.1f}  {'Brain' if brain else 'model':5}  {text}")


if __name__ == "__main__":
    main()
