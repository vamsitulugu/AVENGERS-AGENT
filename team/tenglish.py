"""Phase 10: real Tenglish, the way Telugu people talk to each other (Telugu + English words in one sentence).

  understanding:  "hey avengers ahh test1 file remove cheyyu"   ->  "Hey Avengers, delete the file test1"
                  "hey hulk nenu evening gym ki vellali, koncham alarm pettu"  ->  "Hulk, add gym alarm in the evening"
                  Roman letters or Telugu letters, any mix. Strict rules, no network, no translator.
  replying:       the hero's English line -> a hand-written Tenglish line shown in Roman letters
                  ("Haa boss, nenu Iron Man ni.") and the same line in Telugu letters for the Telugu voice.
Anything these rules do not know returns None, and the caller falls back to Google translation (team/telugu.py)."""
import difflib
import re
import time

from team import telugu as te


# ============================================================== words -> meaning
def canon(word):
    """Casual spellings of one word become one key: cheppu = cheepuu = chepu."""
    w = re.sub(r"[^a-z0-9]", "", (word or "").lower())
    w = re.sub(r"(.)\1+", r"\1", w)
    return w.translate(str.maketrans("oew", "uiv"))


_LEX = {}


def _add(kind, *words):
    for w in words:
        _LEX.setdefault(canon(w), kind)


_add("SET", "set", "pettu", "pettandi", "pettava", "petteyyi", "petteyandi", "pettamani", "pettara", "add")
_add("SHOW", "show", "list", "tell", "cheppu", "cheppandi", "cheppava", "chupinchu", "chupinchandi", "chupinchava",
     "chupu", "chupandi", "choopinchu", "chupettu", "read")
_add("REMOVE", "remove", "delete", "erase", "cancel", "teseyyi", "teseyandi", "tiseyyi", "tiseyandi", "tisey", "tesey",
     "tholaginchu", "thiseyyi", "teeseyyi", "teeseyandi")
_add("DONE", "complete", "completed", "done", "finish", "finished", "purti", "aipoyindi", "ayipoyindi", "ayindi", "ipoyindi")
_add("OPEN", "open", "teruvu", "teravandi", "teravu", "launch", "start")
_add("DROP", "cheyyu", "cheyyi", "cheyandi", "cheyyandi", "chey", "cheyava", "cheyali", "cheyyali", "cheyyara", "chesey", "cheyyava")
_add("ALARM", "alarm", "alarams", "alaram", "alarum", "timing", "timings", "alarmu")
_add("REMINDER", "reminder", "reminders", "remainder", "remainders", "remindar")
_add("TASK", "task", "tasks", "taskulu", "taasks")
_add("FILE", "file", "files", "phail", "pail", "fyle", "phile")
_add("FOLDER", "folder", "folders", "pholdar", "poldar", "pholder")
_add("YES", "yes", "yeah", "yep", "avunu", "avnu", "haa", "haan", "sare", "ok", "okay", "okey", "sarey")
_add("NO", "no", "nope", "vaddu", "vaddhu", "vaddandi", "kadu", "kaadu", "aapu", "apu", "ledu", "cheyyaddu", "cheyaddu",
     "cheyyakandi", "cheyakandi", "cheyoddu", "cheyyoddu", "oddu", "teseyaddu", "tiseyaddu", "dont")
_add("DAILY", "daily", "everyday", "roju", "prathiroju", "pratiroju")
_add("TIMEQ", "time")
_add("FIND", "vethuku", "vetuku", "vedhuku", "vedaku", "vethakandi", "vetakandi", "vedakandi", "vethikipettu", "kanipinchu", "kanipinchandi",
     "kanipinchatledu", "kanapadatledu", "kanapadadu", "dorakatledu", "dorakadam", "dorukutunda")
_add("EXISTQ", "undha", "unda", "undi", "undaa", "undhaa", "vundha", "vunda", "vundi", "undemo", "unnada", "unnadha", "unnaya", "unnayaa", "unnayi", "unnai")
_add("ANE", "ane", "anna", "ante", "anu")
_add("FILLER", "ahh", "ah", "aa", "ee", "oka", "the", "a", "an", "my", "naa", "naaku", "naku", "nee", "mee", "nenu", "meeru",
     "koncham", "kontha", "please", "pls", "plz", "ra", "raa", "ri", "bro", "anna", "boss", "bossu", "sir", "so", "ani",
     "anukuntunanu", "anukuntunna", "anukunta", "kani", "kaani", "ippudu", "ipudu", "ippude", "anni", "annee", "motham",
     "ki", "ku", "ni", "ne", "lo", "emaina", "emanna", "meeda", "meda", "medha", "paina", "lona", "na", "nunchi", "tho", "to", "and", "then", "um", "uh", "vellali", "vellanu", "velthunna",
     "ayithe", "aithe", "kuda", "kooda", "okasari", "once", "me", "for", "at", "on", "in", "of", "can", "you", "could",
     "would", "will", "gantalaku", "gantaku", "gantaki", "gantalaki", "ganta", "gantalu", "clock", "oclock", "kosam", "ippatiki",
     "ipatiki", "chesi", "chesthe", "ante", "ela", "enti", "pettu", "that", "it", "is", "this", "okate")

_PARTS = {"evening": "in the evening", "sayantram": "in the evening", "saayantram": "in the evening", "sayantramu": "in the evening",
          "sandhya": "in the evening", "morning": "in the morning", "udayam": "in the morning", "udhayam": "in the morning",
          "tellavarujam": "in the morning", "night": "at night", "ratri": "at night", "raatri": "at night",
          "afternoon": "pm", "madhyahnam": "pm", "madhyanam": "pm"}
_PARTS = {canon(k): v for k, v in _PARTS.items()}
_WHAT = {"gym": "gym", "jim": "gym", "study": "study", "medicine": "medicine", "tablet": "medicine", "tablets": "medicine",
         "wake": "wake up", "class": "class", "meeting": "meeting", "exam": "exam", "water": "water"}
_WHERE = {**{w: "desktop" for w in ("distap", "distop", "disktop", "dekstop", "destop", "desctop", "dasktop", "deskstop", "desktap")},
          "desktop": "desktop", "documents": "documents", "downloads": "downloads", "download": "downloads", "document": "documents"}
_APPS = {"notepad", "chrome", "calculator", "paint", "edge", "explorer", "word", "excel", "powerpoint", "settings", "spotify", "vscode"}

_NUMWORDS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
             "ten": 10, "eleven": 11, "twelve": 12, "okati": 1, "oka": 1, "rendu": 2, "moodu": 3, "mudu": 3, "naalugu": 4,
             "nalugu": 4, "aidu": 5, "ayidu": 5, "aaru": 6, "aru": 6, "eedu": 7, "edu": 7, "enimidi": 8, "enimmidi": 8,
             "enimadi": 8, "tommidi": 9, "padi": 10, "padakondu": 11, "pannendu": 12}
_STEMS = sorted({"okat": 1, "rend": 2, "mood": 3, "naalug": 4, "nalug": 4, "aid": 5, "ayid": 5, "aar": 6, "eed": 7, "ed": 7,
                 "enimid": 8, "enimmid": 8, "tommid": 9, "pad": 10, "padakond": 11, "pannend": 12}.items(), key=lambda kv: -len(kv[0]))
_AT_HOUR = re.compile(r"^(?P<stem>[a-z]+?)(?:intiki|intaki|intik|intiki|ingtiki)$")

_HERO = re.compile(
    r"\b(?P<h>iron\s*man|ironman|tony(?:\s+stark)?|stark|capt(?:ain|ian)\s+america|captain|captian|cap|steve(?:\s+rogers)?|rogers|"
    r"spider[\s-]*man|spidey|spidy|(?:peter|peeter)(?:\s+parker)?|parker|peater|pitar|robert(?:\s+bruce)?(?:\s+banner)?|natas(?:h)?a(?:\s+roman\w+)?|"
    r"hulk|bruce(?:\s+banner)?|black\s+widow|widow|avengers?|avengars|avenjers|avenjars)\b", re.I)
_HERO_NAME = (("iron", "Iron Man"), ("tony", "Iron Man"), ("captain", "Captain America"), ("cap", "Captain America"), ("steve", "Captain America"),
              ("spid", "Spider-Man"), ("parker", "Spider-Man"), ("stark", "Iron Man"), ("rogers", "Captain America"),
              ("robert", "Hulk"), ("natasa", "Black Widow"), ("peter", "Spider-Man"), ("peater", "Spider-Man"), ("peeter", "Spider-Man"), ("pitar", "Spider-Man"),
              ("hulk", "Hulk"), ("bruce", "Hulk"), ("black", "Black Widow"), ("widow", "Black Widow"), ("natasha", "Black Widow"),
              ("aven", "Avengers"))
_GREET = {"hey", "hi", "hello", "ey", "ore", "arey", "oy", "yo", "ok", "okay", "hay", "he", "hei"}

_MARKERS = {canon(w) for w in (
    "cheyyu", "cheyyi", "cheyandi", "cheyyandi", "pettu", "pettandi", "chupinchu", "chupinchandi", "cheppu", "cheppandi",
    "naa", "nenu", "koncham", "kontha", "anni", "teseyyi", "teseyandi", "tiseyyi", "tiseyandi", "chesthunna", "ayindi", "kavali",
    "vellali", "anukuntunanu", "avunu", "vaddu", "sare", "memu", "meeru", "mee", "naaku", "naku", "enti", "ekkada", "eppudu",
    "ippudu", "gantalaku", "sayantram", "udayam", "ratri", "chupu", "tholaginchu", "ayipoyindi", "unnara", "cheyava", "pettava")}


def has_telugu(text):
    return te.has_telugu(text)


def is_tenglish(text):
    """True only if the sentence has Telugu letters or a word that is never English. Plain English is never touched."""
    if te.has_telugu(text):
        return True
    return any(canon(w) in _MARKERS for w in re.findall(r"[A-Za-z]+", text or ""))


_TE_LOAN = (("టెస్ట్", "test"), ("రిమూవ్", "remove"), ("ఓపెన్", "open"), ("కంప్లీట్", "complete"), ("డన్", "done"),
            ("ఈవెనింగ్", "evening"), ("మార్నింగ్", "morning"), ("నైట్", "night"), ("ఆఫ్టర్నూన్", "afternoon"), ("వన్", "1"), ("టూ", "2"),
            ("త్రీ", "3"), ("ఫోర్", "4"), ("ఫైవ్", "5"), ("సిక్స్", "6"), ("సెవెన్", "7"), ("ఎయిట్", "8"), ("నైన్", "9"), ("టెన్", "10"),
            ("ఎలెవెన్", "11"), ("ట్వెల్వ్", "12"), ("క్రోమ్", "chrome"), ("కాలిక్యులేటర్", "calculator"), ("పెయింట్", "paint"),
            ("నోట్‌ప్యాడ్", "notepad"), ("సరే", "sare"), ("ఓకే", "ok"), ("యెస్", "yes"), ("ఎస్", "yes"), ("నో", "no"))


def _prepare(text):
    t = text or ""
    if te.has_telugu(t):
        for tel, en in _TE_LOAN:
            t = re.sub(r"(?<![\u0c00-\u0c7f])" + re.escape(tel) + r"(?![\u0c00-\u0c7f])", f" {en} ", t)
        t = te.apply_lexicon(t)
        t = te.romanize(t)
    t = re.sub(r"\b(test|file|folder)\s+(\d)\b(?!\s*(?:gantal|:|am|pm))", r"\1\2", t, flags=re.I) if te.has_telugu(text or "") else t
    t = t.lower()
    t = re.sub(r"\b(?:o|oh)\s+(?:es|ess)\b|\bes\s+(?:aar|ar|are)\b", "os", t)   # "OS" is often heard as "o es" / "es aar"
    t = t.replace("o'clock", " oclock").replace("a.m.", "am").replace("p.m.", "pm")
    t = re.sub(r"(\d)\s*[.:]\s*(\d{2})\b", r"\1:\2", t)
    return t


def _hero_of(m):
    h = re.sub(r"[\s-]+", " ", m.group("h").lower())
    for key, name in _HERO_NAME:
        if h.startswith(key):
            return name
    return None


def _tok_kind(tok):
    c = canon(tok)
    if c in _LEX:
        return _LEX[c]
    if len(c) >= 6 and not c.isdigit():
        close = difflib.get_close_matches(c, list(_LEX), n=1, cutoff=0.84)
        if close:
            return _LEX[close[0]]
    return None


def _number(tok):
    t = tok.lower()
    if re.fullmatch(r"\d{1,2}(?::\d{2})?", t):
        return t
    if t in _NUMWORDS:
        return str(_NUMWORDS[t])
    m = _AT_HOUR.match(t)
    if m:
        for stem, n in _STEMS:
            if m.group("stem") == stem or m.group("stem").startswith(stem):
                return str(n)
    return None


PENDING = {"alarm": None}   # an alarm whose time was not said yet: {"what", "part", "daily", "time"}
PENDING_SECONDS = 60


def _alarm_cmd(what, hour, part, daily):
    bits = ["add", what, "alarm"] + ([f"at {hour}"] if hour else []) + ([part] if part else []) + (["every day"] if daily else [])
    return " ".join(b for b in bits if b)


def understand(text):
    """Tenglish (Roman or Telugu letters) -> one English command the normal rules run. None = not understood by rules."""
    if not (text or "").strip():
        return None
    raw = _prepare(text)
    address = None
    greeted = False
    first = _HERO.search(raw)
    if first:
        address = _hero_of(first)
        raw = raw[:first.start()] + " " + raw[first.end():]
    else:   # "he avenjars": a misheard name still counts if it sounds like Avengers
        for w in re.findall(r"[a-z]{5,}", raw):
            if difflib.SequenceMatcher(None, w, "avengers").ratio() >= 0.75:
                address = "Avengers"
                raw = raw.replace(w, " ", 1)
                break
    words = re.findall(r"[a-z0-9:']+", raw)
    if words and words[0] in _GREET:
        greeted = True
    toks = [w for w in words if w not in _GREET or not greeted]
    kinds = [_tok_kind(w) for w in toks]
    kset = {k for k in kinds if k}
    nums = [n for n in (_number(w) for w in toks) if n]

    def with_address(cmd):
        if address == "Avengers":
            return f"Hey Avengers, {cmd}" if cmd else "Hey Avengers"
        if address:
            return f"{address}, {cmd}" if cmd else address
        return cmd

    nouns = {"ALARM", "REMINDER", "TASK", "FILE", "FOLDER"} & kset
    known = set(_WHAT) | set(_WHERE) | _APPS | {"am", "pm"} | {w for w in toks if canon(w) in _PARTS}
    content = [w for w, k in zip(toks, kinds) if not k and not _number(w) and w not in known]

    # ---- "test1 ane file undha naa desktop lo" = is there a file called test1 on my desktop
    if ("EXISTQ" in kset or ({"FIND", "SHOW"} & kset and not {"REMOVE", "SET", "OPEN", "NO"} & kset)) and ({"FILE", "FOLDER"} & kset):
        kind = "folder" if "FOLDER" in kset else "file"
        where = next((_WHERE[w] for w in toks if w in _WHERE), "")
        idx = next(i for i, k in enumerate(kinds) if k == kind.upper())
        name = []
        for j in range(idx - 1, max(idx - 4, -1), -1):
            if kinds[j] in (None, "ANE") and toks[j] not in _WHERE:
                if kinds[j] is None:
                    name.insert(0, toks[j])
            else:
                break
        if name:
            nm = " ".join(name)
            return with_address(f"check if there is any {kind} named {nm}" + (f" on my {where}" if where else ""))
    if toks == ["cancel"]:
        return "no"
    # ---- a "no" / "don't" anywhere always wins: nothing is done, never a delete by mistake
    if "NO" in kset and (len(toks) <= 3 or {"REMOVE", "DROP", "SET", "OPEN", "YES"} & kset):
        return "no"   # (a long harmless question that merely contains "no" - e.g. a misheard word - is not a cancel)
    # ---- yes / no (only when there is no object in the sentence)
    if not nouns and len(toks) <= 8 and not nums and not content:
        if "YES" in kset and "REMOVE" in kset:
            return "yes, remove it"
        if "YES" in kset and len(toks) <= 2:
            return "yes"
    # ---- only a name / greeting
    if not toks and address:
        return with_address("")
    if not kset - {"FILLER"} and not nums and not content and address:
        return with_address("")

    # ---- delete a file or folder
    if {"FILE", "FOLDER"} & kset and ("REMOVE" in kset or "DROP" in kset and not {"SET", "SHOW", "OPEN", "FIND"} & kset):
        kind = "folder" if "FOLDER" in kset else "file"
        where = next((_WHERE[w] for w in toks if w in _WHERE), "")
        idx = next(i for i, k in enumerate(kinds) if k == kind.upper())
        name = []
        for j in range(idx - 1, max(idx - 4, -1), -1):
            if kinds[j] is None and toks[j] not in _WHERE:
                name.insert(0, toks[j])
            else:
                break
        if not name:
            for j in range(idx + 1, min(idx + 4, len(toks))):
                if kinds[j] is None and toks[j] not in _WHERE:
                    name.append(toks[j])
                else:
                    break
        nm = " ".join(name)
        if len([w for w in content if w not in name]) > 1:
            return None   # more was said than a delete: let the translator read the whole sentence
        if not nm:
            return with_address(f"delete the {kind}")
        return with_address(f"delete the {kind} {nm}" + (f" on my {where}" if where else ""))

    if len(content) > 1 and not ("TASK" in kset and "SET" in kset):
        return None       # an unknown extra request is in the sentence: never drop it silently
    # ---- tasks and reminders by number
    for noun, word in (("TASK", "task"), ("REMINDER", "reminder")):
        if noun in kset and nums:
            if "DONE" in kset:
                return with_address(f"complete task {nums[0]}" if noun == "TASK" else f"remove reminder {nums[0]}")
            if "REMOVE" in kset:
                return with_address(f"remove {word} {nums[0]}")
    if "TASK" in kset and "REMOVE" not in kset and ("SHOW" in kset or not (kset - {"TASK", "FILLER", "DROP"})):
        return with_address("list my tasks")
    if "TASK" in kset and "SET" in kset and content:
        return with_address("add task " + " ".join(content))

    # ---- alarms and reminders with a time
    hour = None
    for i, w in enumerate(toks):
        n = _number(w)
        if n and not (i > 0 and kinds[i - 1] in ("TASK", "REMINDER") and "ALARM" not in kset):
            hour = n
            break
    part = next((_PARTS[canon(w)] for w in toks if canon(w) in _PARTS), "")
    ampm = next((w for w in toks if w in ("am", "pm")), "")
    if ampm:
        part = ampm
    daily = "DAILY" in kset
    what = next((_WHAT[w] for w in toks if w in _WHAT), "")
    wants_alarm = "ALARM" in kset or ("REMINDER" in kset and ("SET" in kset or hour))
    if wants_alarm and "SHOW" not in kset and "REMOVE" not in kset:
        if hour:
            PENDING["alarm"] = None
            return with_address(_alarm_cmd(what, hour, part, daily))
        PENDING["alarm"] = {"what": what, "part": part, "daily": daily, "time": time.time()}
        return with_address(_alarm_cmd(what, None, part, daily))
    # a bare time right after "set an alarm": "6 gantalaku" completes it
    p = PENDING["alarm"]
    if p and hour and time.time() - p["time"] < PENDING_SECONDS and not nouns:
        PENDING["alarm"] = None
        return with_address(_alarm_cmd(p["what"], hour, part or p["part"], p["daily"]))
    if "REMINDER" in kset or ("ALARM" in kset and "SHOW" in kset):
        if "REMOVE" in kset:
            return with_address("remove reminder")
        return with_address("list my reminders")

    # ---- "sayantram" alone answers "6 in the morning or evening?"
    if part and not nums and not content and not (kset - {"FILLER"}) and part != "pm":
        return part
    # ---- open an app
    if "OPEN" in kset:
        app = next((w for w in toks if w in _APPS), None)
        if app:
            return with_address(f"open {app}")
    if "TIMEQ" in kset and ("enti" in toks or "entha" in toks or "ela" in toks or "what" in toks):
        return with_address("what time is it")
    return None


# ============================================================== English reply -> Tenglish
# Written once in Roman letters. Capitals are only markers for the voice: E/O long vowel, T/D/N/L retroflex.
_NAME = r"([A-Za-z][\w .'-]*?)"
_RULES = (
    (r"hey boss!?", "haa boss!"), (r"yes, boss\.?", "haa boss."), (r"hi boss[.!]?", "hi boss!"), (r"boss\.", "boss."),
    (r"hi boss, this is (.+?)\.", "haa boss, nenu {1} ni."), (r"hello boss, (.+?) here\.", "haa boss, {1} ikkade unnanu."), (r"(.+?) here\.", "haa boss, {1} ikkade unnanu."),
    (r"what can we do for you, boss\?", "cheppandi boss, memu mee kosam Em cheyyali?"),
    (r"yes boss, i am here\.", "haa boss, nenu ikkade unnanu."),
    (r"what can we do for you\?", "cheppandi, Em cheyyali?"),
    (r"okay boss\.", "sare boss."), (r"call me when you need me\.", "avasaram aithe pilavandi."),
    (r"anything else you need\?", "inkEmaina kaavaalaa boss?"), (r"what is the next task\?", "next task EnTi boss?"),
    (r"what are we doing next\?", "inka Em chEddaam?"), (r"hulk ready\.", "hulk ready."), (r"what is next\?", "next EnTi?"),
    (r"what next\?", "next EnTi?"), (r"on it\.", "koncham wait cheyyandi, ippude chEstunnaanu."), (r"typing that now\.", "ippude type chEstunnaanu."),
    (r"opening (.+?)\.", "{1} open chEstunnaanu."),
    (r"boss, is it okay to remove the (file|folder) (.+?)\?",
     "boss, aa {k1} {2} ni delete chEstunnaanu, meeku ok aithe 'yes remove' ani cheppandi."),
    (r"done boss\. (.+?) is in the recycle bin\.", "ayipOyindi boss. {1} Recycle Bin lO undi."),
    (r"okay boss, i kept it\.", "sare boss, alAnE unchEsAnu."),
    (r"i am still waiting, boss\.", "nEnu inkaa wait chEstunnaanu boss."),
    (r"say: yes, remove it\.", "'yes remove' anandi."), (r"or say no\.", "vaddu anTE 'no' anandi."),
    (r"i found nothing called (.+?)\.", "{1} ani EmI dorakaledu boss."),
    (r"i looked in: .*", ""),
    (r"i found more than one, so i removed nothing: (.*)", "okati kanTE ekkuva dorikAyi, anduke EmI remove cheyyaledu: {1}"),
    (r"boss, (\d{1,2}(?::\d{2})?) in the morning or evening\?", "boss, {1} gantalaku udayamA leka sAyantramA?"),
    (r"which (file|folder), boss\?", "ye {k1} boss?"), (r"say: delete the (?:file|folder) and its name\.", "peru kooDa cheppandi."),
    (r"say: delete the folder, then its name\.", "folder peru cheppandi."),
    (r"i removed nothing, boss\.", "EmI remove cheyyaledu boss."),
    (r"i did not catch that, boss\.", "naaku ardham kaaledu boss."),
    (r"say it like this: add gym alarm at 6 in the evening\.", "ilaa cheppandi: gym alarm sAyantram 6 ki pettu."),
    (r"i did not catch the number, boss\.", "number ardham kaaledu boss."),
    (r"say it like this: complete task 12\.", "ilaa cheppandi: task 12 complete cheyyi."),
    (r"say it like this: remove reminder 1\.", "ilaa cheppandi: reminder 1 remove cheyyi."),
    (r"reminder #(\d+) set: '(.+?)' (today|tomorrow|daily|every day|.+?) at (\d{1,2}:\d{2})\.",
     "reminder {1} set ayindi boss: '{2}', {4} ki."),
    (r"\(keep avengers open so i can notify you\.\)", "(avengers open lO unchandi, appudu nEnu cheptaanu.)"),
    (r"removed reminder #(\d+)\.", "reminder {1} remove chEsAnu."), (r"error: no reminder #(\d+)\.", "reminder {1} lEdu boss."),
    (r"added task #(\d+): (.+)", "task {1} add chEsAnu: {2}"), (r"marked task #(\d+) as done: (.+)", "task {1} ayipOyindi: {2}"),
    (r"it is (.+?)\.", "ippudu time {1}."),
    (r"what time, boss\?", "ye time ki pettaali boss?"),
    (r"say: 6 in the evening\.", "udaaharanaki 'sAyantram 6 gantalaku' anandi."),
    (r"what do you need\?", "cheppandi boss, Em kaavaali?"),
    (r"no reminders\.", "reminders EmI lEvu boss."), (r"you have no open tasks\.", "open tasks EmI lEvu boss."),
)
_COMPILED = [(re.compile(p + r"$", re.I), t.replace("A", "aa").replace("I", "ee")) for p, t in _RULES]


def _split(english):
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z(])", english.strip())
    return [p.strip() for p in parts if p.strip()]


def _segments(tpl, m):
    """Template -> [("lit", own words), ("val", value copied from the English line)]."""
    segs = []
    for part in re.split(r"(\{k?\d+\})", tpl):
        mm = re.fullmatch(r"\{(k?)(\d+)\}", part)
        if mm:
            v = m.group(int(mm.group(2)))
            segs.append(("val", v.lower() if mm.group(1) else v))
        elif part:
            segs.append(("lit", part))
    return segs


def _translate_sentence(s):
    for rx, tpl in _COMPILED:
        m = rx.match(s)
        if m:
            return _segments(tpl, m), m
    return None, None


# ---------------------------------------------------------------- Roman -> Telugu letters (for the voice only)
_LOAN = {"boss": "బాస్", "ok": "ఓకే", "wait": "వెయిట్", "file": "ఫైల్", "folder": "ఫోల్డర్", "alarm": "అలారం",
         "reminder": "రిమైండర్", "reminders": "రిమైండర్లు", "tasks": "టాస్క్లు", "alarms": "అలారాలు", "files": "ఫైల్స్", "task": "టాస్క్", "gym": "జిమ్", "yes": "యెస్", "no": "నో", "remove": "రిమూవ్",
         "delete": "డిలీట్", "complete": "కంప్లీట్", "open": "ఓపెన్", "type": "టైప్", "set": "సెట్", "add": "యాడ్",
         "time": "టైమ్", "number": "నంబర్", "next": "నెక్స్ట్", "ready": "రెడీ", "hi": "హాయ్", "recycle": "రీసైకిల్",
         "bin": "బిన్", "avengers": "అవెంజర్స్", "open": "ఓపెన్", "hulk": "హల్క్", "iron": "ఐరన్", "man": "మ్యాన్",
         "captain": "కెప్టెన్", "america": "అమెరికా", "spider": "స్పైడర్", "black": "బ్లాక్", "widow": "విడో",
         "peter": "పీటర్", "notepad": "నోట్ప్యాడ్", "chrome": "క్రోమ్", "calculator": "కాలిక్యులేటర్", "paint": "పెయింట్", "desktop": "డెస్క్టాప్", "documents": "డాక్యుమెంట్స్", "downloads": "డౌన్లోడ్స్"}
_CONS = [("ksh", "క్ష"), ("chh", "ఛ"), ("ch", "చ"), ("kh", "ఖ"), ("gh", "ఘ"), ("jh", "ఝ"), ("Th", "ఠ"), ("Dh", "ఢ"), ("th", "త"),
         ("dh", "ద"), ("ph", "ఫ"), ("bh", "భ"), ("sh", "శ"), ("tt", "ట్ట"), ("dd", "ద్ద"), ("T", "ట"), ("D", "డ"), ("N", "ణ"),
         ("L", "ళ"), ("k", "క"), ("g", "గ"), ("c", "క"), ("j", "జ"), ("t", "త"), ("d", "ద"), ("n", "న"), ("p", "ప"), ("f", "ఫ"),
         ("b", "బ"), ("m", "మ"), ("y", "య"), ("r", "ర"), ("l", "ల"), ("v", "వ"), ("w", "వ"), ("s", "స"), ("h", "హ"), ("z", "జ"),
         ("q", "క")]
_VOW = [("aa", "ఆ", "ా"), ("ai", "ఐ", "ై"), ("au", "ఔ", "ౌ"), ("ee", "ఈ", "ీ"), ("oo", "ఊ", "ూ"), ("E", "ఏ", "ే"), ("O", "ఓ", "ో"),
        ("a", "అ", ""), ("i", "ఇ", "ి"), ("u", "ఉ", "ు"), ("e", "ఎ", "ె"), ("o", "ఒ", "ొ")]


def _word_to_telugu(w):
    units, i = [], 0
    while i < len(w):
        if w.endswith("ndi", i) and i + 3 == len(w) and units and units[-1][0] == "V":
            units += [("A",), ("C", "డ" if units[-1][1] == "a" else "ద"), ("V", "i")]
            i += 3
            continue
        for key, tel in _CONS:
            if w.startswith(key, i):
                if key in ("tt", "dd"):
                    units.append(("CC", tel))
                elif key == "n" and (i + 1 < len(w) and w[i + 1] not in "aeiouAEIOUn" and w[i + 1].isalpha()):
                    units.append(("A",))
                elif key == "m" and i + 1 == len(w):
                    units.append(("A",))
                else:
                    units.append(("C", tel))
                i += len(key)
                break
        else:
            for key, ind, mat in _VOW:
                if w.startswith(key, i):
                    if key in ("e", "o") and i + 1 == len(w):   # a final e/o is long: sare, ante
                        key, ind, mat = ("E", "ఏ", "ే") if key == "e" else ("O", "ఓ", "ో")
                    units.append(("V", key, ind, mat))
                    i += len(key)
                    break
            else:
                units.append(("X", w[i]))
                i += 1
    for n, u in enumerate(units):   # e / o before one consonant and a vowel is long: nEnu, kOsam, lEdu
        if u[0] == "V" and u[1] in ("e", "o") and n + 2 < len(units) and units[n + 1][0] == "C" and units[n + 2][0] == "V":
            units[n] = ("V", "E" if u[1] == "e" else "O", "ఏ" if u[1] == "e" else "ఓ", "ే" if u[1] == "e" else "ో")
    out, prev = [], False
    for u in units:
        if u[0] == "V":
            key = u[1]
            ind, mat = (u[2], u[3]) if len(u) > 2 else next((a, b) for k, a, b in _VOW if k == key)[0:2]
            out.append(mat if prev else ind)
            prev = False
        elif u[0] == "C":
            if prev:
                out.append("్")
            out.append(u[1])
            prev = True
        elif u[0] == "CC":
            if prev:
                out.append("్")
            out.append(u[1])
            prev = True
        elif u[0] == "A":
            out.append("ం")
            prev = False
        else:
            out.append(u[1])
            prev = False
    if prev:
        out.append("్")
    return "".join(out)


_WORDS = {"vaddu": "వద్దు", "ippude": "ఇప్పుడే", "ippudu": "ఇప్పుడు", "appudu": "అప్పుడు", "ardham": "అర్థం", "aithe": "ఐతే",
          "ante": "అంటే", "undi": "ఉంది", "ayindi": "అయింది", "ayipoyindi": "అయిపోయింది", "kaaledu": "కాలేదు", "inkaa": "ఇంకా",
          "inka": "ఇంకా", "chestunnaanu": "చేస్తున్నాను", "unnanu": "ఉన్నాను", "chestunnanu": "చేస్తున్నాను", "emi": "ఏమీ",
          "cheppandi": "చెప్పండి", "cheyyali": "చేయాలి", "cheyyi": "చెయ్యి", "pettu": "పెట్టు", "peru": "పేరు", "ilaa": "ఇలా",
          "alane": "అలాగే", "unchesaanu": "ఉంచేసాను", "unchesanu": "ఉంచేసాను", "chesaanu": "చేసాను", "chesanu": "చేసాను",
          "ekkuva": "ఎక్కువ", "okati": "ఒకటి", "dorakaledu": "దొరకలేదు", "dorikaayi": "దొరికాయి", "cheyyaledu": "చెయ్యలేదు",
          "kante": "కంటే", "anduke": "అందుకే", "leka": "లేక", "ledu": "లేదు", "kooda": "కూడా", "pilavandi": "పిలవండి",
          "avasaram": "అవసరం", "meeku": "మీకు", "naaku": "నాకు", "kosam": "కోసం", "memu": "మేము", "nenu": "నేను", "mee": "మీ",
          "sare": "సరే", "haa": "హా", "ikkade": "ఇక్కడే", "ikkada": "ఇక్కడ", "ayyindi": "అయ్యింది", "anandi": "అనండి",
          "cheptaanu": "చెప్తాను", "ani": "అని", "aa": "ఆ", "ki": "కి", "ni": "ని", "lo": "లో", "tho": "తో", "gantalaku": "గంటలకు",
          "udayama": "ఉదయమా", "sayantrama": "సాయంత్రమా", "sayantram": "సాయంత్రం", "udayam": "ఉదయం", "unchandi": "ఉంచండి",
          "chesthunna": "చేస్తున్నా", "kavalaa": "కావాలా", "inkemaina": "ఇంకేమైనా", "emaina": "ఏమైనా", "edaina": "ఏదైనా"}


def roman_to_telugu(text):
    """Controlled Roman Tenglish -> Telugu letters. Digits, punctuation and English loan words are handled as written."""
    def conv(m):
        w = m.group(0)
        return _LOAN.get(w.lower()) or _WORDS.get(w.lower()) or _word_to_telugu(w)
    return re.sub(r"[A-Za-z]+", conv, text)


def _display(roman):
    t = roman.replace("E", "e").replace("O", "o").replace("T", "t").replace("D", "d").replace("N", "n").replace("L", "l")
    return t[:1].upper() + t[1:] if t else t


def _plain(lit):
    return lit.replace("E", "e").replace("O", "o").replace("T", "t").replace("D", "d").replace("N", "n").replace("L", "l")


def _clock_te(m):
    h, mi = int(m.group(1)), m.group(2)
    part = "ఉదయం" if h < 12 else ("సాయంత్రం" if h < 19 else "రాత్రి") if h >= 16 else "మధ్యాహ్నం"
    return f"{part} {h % 12 or 12}" + ("" if mi == "00" else f":{mi}")


def _voice_slot(v):
    v = re.sub(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", _clock_te, v)
    return re.sub(r"[A-Za-z]+", lambda m: _LOAN.get(m.group(0).lower(), m.group(0)), v)


def reply(english):
    """English reply -> (roman_text_for_screen, telugu_script_for_voice), or None if any sentence is not known
    (the caller then falls back to Google translation)."""
    if not english or not english.strip():
        return None
    shown, spoken = [], []
    for s in _split(english):
        segs, _m = _translate_sentence(s)
        if segs is None:
            return None
        if not segs:
            continue
        line = "".join(_plain(t) if k == "lit" else t for k, t in segs)
        shown.append(line[:1].upper() + line[1:])
        if s.startswith("("):
            continue
        spoken.append("".join(roman_to_telugu(t) if k == "lit" else _voice_slot(t) for k, t in segs))
    if not shown:
        return None
    return " ".join(shown), " ".join(spoken)
