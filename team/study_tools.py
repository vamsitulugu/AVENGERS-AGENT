"""Phase 5: learn from your own files (PDF / Word / text), and reminders at a set time. Free and offline."""
import os
import datetime
import json
import re
import threading
import time
import zipfile
from pathlib import Path

CHUNK = 3500            # characters of a document handled per call (small enough for a 7B model)
S = {"type": "string"}


# ------------------------------------------------------------------ reading documents
def extract_text(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in (".txt", ".md", ".csv", ".py", ".json", ".log"):
        return path.read_text(encoding="utf-8", errors="replace")
    if ext == ".docx":
        with zipfile.ZipFile(path) as z:
            xml = z.read("word/document.xml").decode("utf-8", errors="replace")
        xml = re.sub(r"</w:p>", "\n", xml)
        text = re.sub(r"<[^>]+>", "", xml)
        return (text.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"'))
    if ext == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError:
            try:
                from PyPDF2 import PdfReader
            except ImportError:
                raise RuntimeError("PDF reading needs a free package: run  pip install pypdf  then try again.")
        return "\n".join((pg.extract_text() or "") for pg in PdfReader(str(path)).pages)
    raise RuntimeError(f"unsupported file type '{ext}'. Use .pdf, .docx, .txt or .md.")


def chunks_of(text: str, size: int = CHUNK):
    text = re.sub(r"[ \t]+", " ", text).strip()
    parts, cur = [], ""
    for para in re.split(r"\n\s*\n|\n", text):
        if len(cur) + len(para) + 1 > size and cur:
            parts.append(cur); cur = ""
        while len(para) > size:
            parts.append(para[:size]); para = para[size:]
        cur += para + "\n"
    if cur.strip():
        parts.append(cur)
    return parts


def _norm(s):
    return re.sub(r"[\W_]+", "", str(s).lower())


_NOISE = {"appdata", "node_modules", "site-packages", "venv", ".venv", "__pycache__", "$recycle.bin", "windows", "program files"}


def find_by_name(core, want, seconds=8):
    """Files in the user folder whose name matches `want` ignoring case, spaces, underscores and dashes.
    Looks in Desktop, Documents and Downloads first, then the rest of the home folder (each folder is walked once)."""
    w = Path(str(want).strip().strip("<>\"' "))
    stem, ext = _norm(w.stem), w.suffix.lower()
    if not stem:
        return []
    home = core.HOME
    first = [home / n for n in ("Desktop", "Documents", "Downloads") if (home / n).is_dir()]
    skip = {d.lower() for d in getattr(core, "SKIP_DIRS", set())} | _NOISE
    out, seen, deadline = [], set(), time.time() + seconds
    for start in first + [home]:
        for dirpath, dirnames, filenames in os.walk(start):
            here = Path(dirpath)
            dirnames[:] = [d for d in dirnames if d.lower() not in skip and not d.startswith(".")
                           and (start != home or here / d not in first)]   # do not walk Desktop/Documents/Downloads twice
            for name in filenames:
                f = Path(name)
                if (not ext or f.suffix.lower() == ext) and _norm(f.stem) == stem and here / name not in seen:
                    seen.add(here / name); out.append(here / name)
            if len(out) >= 6 or time.time() > deadline:
                return out
    return out


_ADMIN = re.compile(r"\b(course\s+(?:code|title|name|number)|credits?|instructors?|professor|semester|syllabus|page\s+\d+)\b", re.I)


def make_docs(core, add_card, load=None):
    def _load(path, part):
        try:
            p = core.safe_path(str(path).strip().strip("<>\"' "))
        except PermissionError as e:
            return None, f"ERROR: {e}"
        if not p.is_file():
            found = find_by_name(core, p.name)   # "AIML handout.pdf" also finds AIML_handout.pdf
            if len(found) == 1:
                p = found[0]
            elif len(found) > 1:
                return None, "ERROR: several files match " + p.name + ": " + "; ".join(str(f) for f in found[:5]) + ". Give the full path."
            else:
                return None, f"ERROR: file not found: {p.name}. Check the name, or ask me to find it (find files {p.stem})."
        try:
            parts = chunks_of(extract_text(p))
        except Exception as e:
            return None, f"ERROR: cannot read {p.name}: {e}"
        if not parts:
            return None, f"ERROR: {p.name} has no readable text (a scanned PDF needs OCR)."
        try:
            n = int(str(part).strip() or 1)
        except ValueError:
            return None, "ERROR: part must be a number."
        if not 1 <= n <= len(parts):
            return None, f"ERROR: {p.name} has {len(parts)} part(s); part must be 1 to {len(parts)}."
        return (p, parts, n), ""

    def read_document(path: str, part: str = "1") -> str:
        got, err = _load(path, part)
        if err:
            return err
        p, parts, n = got
        return f"{p.name} - part {n} of {len(parts)}:\n{parts[n - 1].strip()}"

    def doc_summary(path: str, part: str = "1") -> str:
        got, err = _load(path, part)
        if err:
            return err
        p, parts, n = got
        msg = core.call_model([
            {"role": "system", "content": "Summarise the text for a student in 4 to 6 short bullet points using ONLY what the text says. "
                                          "Do not add facts. No intro, no markdown headers."},
            {"role": "user", "content": parts[n - 1]}], None, temp=0.2)
        out = core.clean(msg.get("content", "")).strip()
        if not out:
            return "ERROR: the model returned no summary."
        return f"Summary of {p.name} (part {n} of {len(parts)}, written by the model from the text):\n{out}"

    def doc_flashcards(path: str, count: str = "8", part: str = "1", deck: str = "") -> str:
        got, err = _load(path, part)
        if err:
            return err
        p, parts, n = got
        try:
            k = max(1, min(15, int(str(count).strip() or 8)))
        except ValueError:
            return "ERROR: count must be a number."
        msg = core.call_model([
            {"role": "system", "content": f"Make up to {k} study flashcards from the text. Use ONLY facts stated in the text. "
                                          "Each question must test one concept, definition, formula or fact in a full sentence of at least 5 words. "
                                          "Skip titles, headings, course names, authors, dates, page numbers and administrative information. "
                                          'Reply with ONLY a JSON list like [{"q":"question","a":"short answer"}].'},
            {"role": "user", "content": parts[n - 1]}], None, temp=0.2)
        found = re.search(r"\[.*\]", msg.get("content", ""), re.S)
        try:
            raw = json.loads(found.group(0)) if found else []
        except json.JSONDecodeError:
            raw = []
        deck_name = (str(deck).strip() or p.stem)[:40].strip()
        seen, added, dupes = set(), 0, 0
        if load:   # questions already in this deck are never added twice (re-running a part is safe)
            try:
                seen = {str(c["q"]).strip().lower() for c in load(core, "flashcards.json", []) if c.get("deck") == deck_name.lower()}
            except Exception:
                seen = set()
        for item in raw if isinstance(raw, list) else []:
            if not isinstance(item, dict):
                continue
            q, a = str(item.get("q", "")).strip(), str(item.get("a", "")).strip()
            if len(q.split()) < 4 or len(a) < 2 or _ADMIN.search(q):   # "Course Title" style cards are not worth studying
                continue
            if q.lower() in seen:
                dupes += 1
                continue
            if q and a and not add_card(q, a, deck_name).startswith("ERROR"):
                seen.add(q.lower()); added += 1
            if added >= k:
                break
        if not added and dupes:
            return f"No new flashcards: all {dupes} from part {n} of {p.name} are already in deck '{deck_name.lower()}'."
        if not added:
            return "ERROR: the model did not produce usable flashcards. Try again or use a smaller part."
        more = f" There are {len(parts)} parts; say part {n + 1} for the next." if len(parts) > 1 and n < len(parts) else ""
        skipped = f" Skipped {dupes} already in the deck." if dupes else ""
        return f"Added {added} flashcards from {p.name} (part {n} of {len(parts)}) to deck '{deck_name.lower()}'.{skipped}{more}"
    return read_document, doc_summary, doc_flashcards


# ------------------------------------------------------------------ reminders
def parse_clock(text):
    """'19:00', '7pm', '7:30 pm', '07.30' -> 'HH:MM' or None."""
    m = re.fullmatch(r"\s*(\d{1,2})(?:[:.](\d{2}))?\s*([ap]\.?m\.?)?\s*", str(text).lower())
    if not m:
        return None
    h, mi, ap = int(m.group(1)), int(m.group(2) or 0), m.group(3)
    if ap:
        if not 1 <= h <= 12:
            return None
        h = h % 12 + (12 if ap.startswith("p") else 0)
    if not (0 <= h <= 23 and 0 <= mi <= 59):
        return None
    return f"{h:02d}:{mi:02d}"


def due_reminders(rows, now):
    """Pure: which reminders should fire at `now`. A reminder fires once per day at/after its time."""
    today, hm = now.date().isoformat(), now.strftime("%H:%M")
    return [r for r in rows if r["time"] <= hm and r.get("last") != today
            and (r["repeat"] == "daily" or r.get("date", today) <= today)]


def make_reminders(core, load, save):
    state = {"thread": None}

    def _tick():
        rows = load(core, "reminders.json", [])
        fired = due_reminders(rows, datetime.datetime.now())
        if not fired:
            return []
        for r in fired:
            try:
                core.notify("AVENGERS reminder", r["text"])
                if getattr(core, "VOICE_ON", False):
                    core.speak(f"Reminder. {r['text']}")
            except Exception:
                pass
            r["last"] = datetime.date.today().isoformat()
        rows = [r for r in rows if not (r in fired and r["repeat"] == "once")]
        save(core, "reminders.json", rows)
        return fired

    def _loop():
        while True:
            try:
                _tick()
            except Exception:
                pass
            time.sleep(20)

    def start():
        if getattr(core, "REMINDER_THREAD", True) is False:   # tests turn the background ringer off so they can tick by hand
            return
        if state["thread"] is None or not state["thread"].is_alive():
            state["thread"] = threading.Thread(target=_loop, daemon=True)
            state["thread"].start()

    def reminder_add(text: str, time: str, repeat: str = "once") -> str:
        hm = parse_clock(time)
        if not str(text).strip():
            return "ERROR: what should I remind you about?"
        if not hm:
            return "ERROR: time not understood. Use a clock time like 19:00 or 7pm."
        rep = "daily" if str(repeat).strip().lower() in ("daily", "every day", "everyday") else "once"
        rows = load(core, "reminders.json", [])
        rid = max([r["id"] for r in rows], default=0) + 1
        today = datetime.date.today().isoformat()
        rows.append({"id": rid, "text": str(text).strip(), "time": hm, "repeat": rep, "date": today})
        # a once-reminder whose time already passed today is moved to tomorrow, never fired late
        if rep == "once" and hm <= datetime.datetime.now().strftime("%H:%M"):
            rows[-1]["date"] = (datetime.date.today() + datetime.timedelta(days=1)).isoformat()
        save(core, "reminders.json", rows)
        start()
        when = "every day" if rep == "daily" else ("tomorrow" if rows[-1]["date"] != today else "today")
        return f"Reminder #{rid} set: '{str(text).strip()}' {when} at {hm}. (Keep AVENGERS open so I can notify you.)"

    def reminder_list() -> str:
        rows = load(core, "reminders.json", [])
        if not rows:
            return "No reminders."
        return "\n".join(f"#{r['id']} {r['time']} {r['repeat']}: {r['text']}" for r in sorted(rows, key=lambda r: r["time"]))

    def reminder_remove(reminder_id: str) -> str:
        try:
            rid = int(str(reminder_id).lstrip("#"))
        except ValueError:
            return "ERROR: reminder_id must be a number."
        rows = load(core, "reminders.json", [])
        keep = [r for r in rows if r["id"] != rid]
        if len(keep) == len(rows):
            return f"ERROR: no reminder #{rid}."
        save(core, "reminders.json", keep)
        return f"Removed reminder #{rid}."
    reminder_add.tick, reminder_add.start = _tick, start
    return reminder_add, reminder_list, reminder_remove


def make_card_admin(core, load, save):
    def flashcard_delete(card_id: str = "", deck: str = "") -> str:
        cards = load(core, "flashcards.json", [])
        if str(card_id).strip():
            try:
                cid = int(str(card_id).lstrip("#"))
            except ValueError:
                return "ERROR: card_id must be a number."
            keep = [c for c in cards if c["id"] != cid]
            if len(keep) == len(cards):
                return f"ERROR: no flashcard #{cid}."
            save(core, "flashcards.json", keep)
            return f"Deleted flashcard #{cid}."
        d = str(deck).strip().lower()
        if not d:
            return "ERROR: give a card number or a deck name."
        keep = [c for c in cards if c["deck"] != d]
        if len(keep) == len(cards):
            return f"ERROR: no deck named '{d}'."
        save(core, "flashcards.json", keep)
        return f"Deleted deck '{d}' ({len(cards) - len(keep)} cards)."
    return (flashcard_delete,)


SPEC = {
    "flashcard_delete": ("Delete one flashcard by number, or a whole deck by exact name. Only when the user asks to delete.", {"card_id": S, "deck": S}, []),
    "read_document": ("Read a PDF, Word (.docx), .txt or .md file inside the user's home folder, one part at a time. Returns the text.", {"path": S, "part": S}, ["path"]),
    "doc_summary": ("Summarise a PDF / Word / text file for studying (one part at a time, part defaults to 1).", {"path": S, "part": S}, ["path"]),
    "doc_flashcards": ("Make study flashcards from a PDF / Word / text file and save them (count default 8, part default 1, optional deck name).", {"path": S, "count": S, "part": S, "deck": S}, ["path"]),
    "reminder_add": ("Set a reminder at a clock time (e.g. 19:00 or 7pm). repeat = 'daily' or 'once'. Use this whenever the user gives a time of day; use add_task for tasks without a time.", {"text": S, "time": S, "repeat": S}, ["text", "time"]),
    "reminder_list": ("List all reminders.", {}, []),
    "reminder_remove": ("Remove a reminder by its number.", {"reminder_id": S}, ["reminder_id"]),
}
HEROES = {
    "CAPTAIN": ["flashcard_delete", "read_document", "doc_summary", "doc_flashcards", "reminder_add", "reminder_list", "reminder_remove"],
    "BLACK_WIDOW": ["read_document", "doc_summary"],
    "IRON_MAN": ["read_document"],
    "SPIDER_MAN": ["reminder_add", "reminder_list"],
}
DISPLAY = {"reminder_list", "doc_summary", "read_document"}
SELF_EXPLAINING = {"flashcard_delete", "reminder_add", "reminder_remove", "doc_flashcards", "doc_summary", "reminder_list"}
ROUTE_RULES = [
    ("CAPTAIN", r"^(?!\s*(?:create|write|edit|delete|rename|move)\b)(?=.*\b(?:summari[sz]e|flash ?cards?|quiz|notes)\b).*(\.pdf|\.docx|\.txt|\.md|\b(file|pdf|document|chapter|lecture)\b)"),
    ("CAPTAIN", r"\b(remind me|reminders?|every (day|morning|evening|night))\b.*\b(at|every)\b|\bset (a )?reminder\b"),
    ("CAPTAIN", r"\b(i )?(got it|was) (right|wrong|correct)\b|\bmy answer was (right|wrong|correct)\b"),
]


def install(core, load, save, add_card):
    funcs = {}
    for fn in (*make_docs(core, add_card, load), *make_reminders(core, load, save), *make_card_admin(core, load, save)):
        funcs[fn.__name__] = fn
    for name, (desc, props, req) in SPEC.items():
        core.TOOLS[name] = (funcs[name], core._tool(name, desc, props, req))
    for hero, names in HEROES.items():
        for n in names:
            if hero in core.SPECIALISTS and n not in core.SPECIALISTS[hero]["tools"]:
                core.SPECIALISTS[hero]["tools"].append(n)
    core.DISPLAY_TOOLS |= DISPLAY
    core.SELF_EXPLAINING |= SELF_EXPLAINING
    # study words count as actions, so a reply with no tool run says "nothing was done" instead of inventing a result
    core.ACTION_HINT = re.compile(core.ACTION_HINT.pattern + r"|\b(?:quiz|flash ?cards?|remind\w*|got it (?:right|wrong)|exams?|timer|expenses?|habits?|journal)\b", re.I)
    for i, rule in enumerate(ROUTE_RULES):
        core.ROUTE_RULES.insert(1 + i, rule)
    core.SPECIALISTS["CAPTAIN"]["role"] += (" For a PDF, Word or text file use doc_summary or doc_flashcards. "
                                           "For anything at a clock time use reminder_add.")
    try:   # reminders saved earlier start ringing again as soon as the app is open
        if load(core, "reminders.json", []):
            funcs["reminder_add"].start()
    except Exception:
        pass
