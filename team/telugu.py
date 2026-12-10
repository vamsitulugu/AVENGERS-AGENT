"""Phase 9: talk to the heroes in Telugu / Telugu+English mix.

  you speak Telugu  ->  Google (or offline Whisper) writes it down  ->  names, numbers and everyday words are
  mapped by strict rules, the rest is translated to an English command  ->  the normal AVENGERS rules run it.
  the hero's English reply  ->  Telugu (everyday English words like alarm / reminder / boss stay English)
  ->  shown on screen in Roman letters ("Telugu> sare boss, alarm pettanu") and spoken by the Telugu voice.

Needs internet for Google speech, translation and the Telugu voice. If Google speech is unreachable it falls back
to offline Whisper ('small' model, downloaded once)."""
import json
import os
import re
import threading
import urllib.parse
import urllib.request
from pathlib import Path

ENABLED = False
_TE = re.compile(r"[ఀ-౿]")
_SETTINGS = Path(__file__).resolve().parent.parent / "avengers_settings.json"
_WARNED = set()


def has_telugu(text):
    return bool(_TE.search(text or ""))


def _warn(msg):
    if msg not in _WARNED:
        _WARNED.add(msg)
        try:
            print(f"  [telugu] {msg}")
        except Exception:
            pass


def saved_on():
    try:
        return bool(json.loads(_SETTINGS.read_text(encoding="utf-8")).get("telugu"))
    except Exception:
        return False


def save(on):
    try:
        _SETTINGS.write_text(json.dumps({"telugu": bool(on)}), encoding="utf-8")
    except Exception:
        pass


# ------------------------------------------------------------------ Telugu letters -> Roman letters (casual spelling)
_VOWELS = {"అ": "a", "ఆ": "aa", "ఇ": "i", "ఈ": "ee", "ఉ": "u", "ఊ": "oo", "ఋ": "ru", "ఎ": "e", "ఏ": "e",
           "ఐ": "ai", "ఒ": "o", "ఓ": "o", "ఔ": "au"}
_SIGNS = {"ా": "a", "ి": "i", "ీ": "ee", "ు": "u", "ూ": "oo", "ృ": "ru", "ె": "e", "ే": "e", "ై": "ai",
          "ొ": "o", "ో": "o", "ౌ": "au"}
_CONS = {"క": "k", "ఖ": "kh", "గ": "g", "ఘ": "gh", "ఙ": "ng", "చ": "ch", "ఛ": "chh", "జ": "j", "ఝ": "jh", "ఞ": "ny",
         "ట": "t", "ఠ": "th", "డ": "d", "ఢ": "dh", "ణ": "n", "త": "t", "థ": "th", "ద": "d", "ధ": "dh", "న": "n",
         "ప": "p", "ఫ": "ph", "బ": "b", "భ": "bh", "మ": "m", "య": "y", "ర": "r", "ఱ": "r", "ల": "l", "ళ": "l",
         "వ": "v", "శ": "sh", "ష": "sh", "స": "s", "హ": "h"}
_DIGITS = {c: str(i) for i, c in enumerate("౦౧౨౩౪౫౬౭౮౯")}


def romanize(text):
    """'అలారం పెట్టు' -> 'alaram pettu'. Everything that is not Telugu is kept as it is."""
    text = (text or "").replace("‌", "").replace("‍", "")
    out, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if c in _CONS:
            base = _CONS[c]
            if nxt in _SIGNS:
                out.append(base + _SIGNS[nxt])
                i += 2
                continue
            if nxt == "్":
                out.append(base)
                i += 2
                continue
            out.append(base + "a")
        elif c in _VOWELS:
            out.append(_VOWELS[c])
        elif c == "ం":   # "గంట" = ganta, "కంపెనీ" = kampeni, "అలారం" = alaram
            out.append("n" if nxt in _CONS and nxt not in "పఫబభమ" else "m")
        elif c == "ఁ":
            out.append("n")
        elif c == "ః":
            out.append("h")
        elif c in _DIGITS:
            out.append(_DIGITS[c])
        elif c in _SIGNS:
            out.append(_SIGNS[c])
        elif c == "్":
            pass
        else:
            out.append(c)
        i += 1
    return re.sub(r"[ \t]+", " ", "".join(out)).strip()


# ------------------------------------------------------------------ Telugu speech -> English command
_B = r"(?<![ఀ-౿])"          # not in the middle of a Telugu word
_NAMES = (
    ("Iron Man", ("ఐరన్ మ్యాన్", "ఐరన్ మేన్", "ఐరన్ మాన్", "ఐరన్మ్యాన్", "ఐరన్ మెన్", "అయరన్ మ్యాన్", "ఐరన్ మన్")),
    ("Captain America", ("కెప్టెన్ అమెరికా", "కాప్టెన్ అమెరికా", "కెప్టన్ అమెరికా", "కెప్టెన్")),
    ("Spider-Man", ("స్పైడర్ మ్యాన్", "స్పైడర్ మేన్", "స్పైడర్ మాన్", "స్పైడర్మ్యాన్", "స్పైడర్ మెన్")),
    ("Peter", ("పీటర్",)),
    ("Hulk", ("హల్క్", "హల్కు", "హాల్క్", "హల్క")),
    ("Black Widow", ("బ్లాక్ విడో", "బ్లాక్ విడోవ్", "బ్లాక్ వీడో")),
    ("Avengers", ("అవెంజర్స్", "ఎవెంజర్స్", "అవెంజర్", "ఎవెంజర్", "అవేంజర్స్", "అవెంజెర్స్")),
)
_WORDS = (   # Telugu spelling of everyday English words -> English
    ("రీసైకిల్ బిన్", "Recycle Bin"), ("నోట్ప్యాడ్", "notepad"), ("రిమైండర్లు", "reminders"), ("రిమైండర్స్", "reminders"),
    ("రిమైండర్", "reminder"), ("అలారాలు", "alarms"), ("అలారం", "alarm"), ("టాస్క్లు", "tasks"), ("టాస్కులు", "tasks"),
    ("టాస్క్", "task"), ("జిమ్", "gym"), ("ఫోల్డర్", "folder"), ("ఫైల్", "file"), ("డెస్క్టాప్", "desktop"),
    ("డౌన్లోడ్స్", "downloads"), ("డాక్యుమెంట్స్", "documents"), ("లిస్ట్", "list"), ("డిలీట్", "delete"),
    ("బాస్", "boss"), ("యాడ్", "add"), ("సెట్", "set"), ("నోట్", "note"), ("టైమింగ్", "timing"), ("షాపింగ్", "shopping"),
)
_NUMBERS = {"ఒకటి": 1, "రెండు": 2, "మూడు": 3, "నాలుగు": 4, "ఐదు": 5, "ఆరు": 6, "ఏడు": 7, "ఎనిమిది": 8, "తొమ్మిది": 9,
            "పది": 10, "పదకొండు": 11, "పన్నెండు": 12}
_AT_HOUR = {"ఒకటింటికి": 1, "రెండింటికి": 2, "మూడింటికి": 3, "నాలుగింటికి": 4, "ఐదింటికి": 5, "ఆరింటికి": 6, "ఏడింటికి": 7,
            "ఎనిమిదింటికి": 8, "తొమ్మిదింటికి": 9, "పదింటికి": 10, "పదకొండింటికి": 11, "పన్నెండింటికి": 12}
_DAYPART = {"ఉదయం": "in the morning", "సాయంత్రం": "in the evening", "రాత్రి": "at night", "మధ్యాహ్నం": "in the afternoon"}
_YES = ("అవును", "అవునండి", "సరే", "సరేనండి", "ఓకే", "అలాగే", "యెస్", "ఎస్")
_REMOVE = ("తీసేయ్", "తీసెయ్", "తీసేయి", "తీసెయ్యి", "తీసేయండి", "తీసివేయి", "తీసివేయండి", "తొలగించు", "తొలగించండి", "డిలీట్")
_NO = ("వద్దు", "వద్దండి", "కాదు", "లేదు", "ఆపు", "నో", "క్యాన్సిల్")


def _tokens(text):
    return [t for t in re.split(r"[\s,.!?]+", text) if t]


def confirm_word(text):
    """'అవును తీసేయ్' -> 'yes, remove it'. A bare yes is only 'yes', which never removes anything."""
    toks = _tokens(text.replace("‌", ""))
    if len(toks) <= 4 and any(t in _NO for t in toks):
        return "no"
    if len(toks) <= 8 and any(t in _YES for t in toks) and any(t in _REMOVE for t in toks):
        return "yes, remove it"
    if len(toks) <= 2 and any(t in _YES for t in toks):
        return "yes"
    return None


def apply_lexicon(text):
    """Telugu names / numbers / everyday English words -> English, by strict rules (no network)."""
    t = (text or "").replace("‌", "").replace("‍", "")
    for en, variants in _NAMES:
        for v in sorted(variants, key=len, reverse=True):
            t = re.sub(_B + re.escape(v), en, t)
    t = re.sub(_B + r"(?:హే|హేయ్|హాయ్|హలో|ఓయ్)(?![ఀ-౿])", "hey", t)
    for te, en in sorted(_WORDS, key=lambda p: -len(p[0])):
        t = re.sub(_B + re.escape(te), en, t)
    for te, n in _AT_HOUR.items():
        t = re.sub(_B + re.escape(te) + r"(?![ఀ-౿])", f"at {n}", t)
    for te, n in _NUMBERS.items():
        t = re.sub(_B + re.escape(te) + r"(?![ఀ-౿])", str(n), t)
    t = re.sub(r"(?<=\d)\s*గంటల?కు?(?![ఀ-౿])", " o'clock", t)
    for te, en in _DAYPART.items():
        t = re.sub(_B + re.escape(te) + r"(?![ఀ-౿])", en, t)
    return re.sub(r"[ \t]+", " ", t).strip()


_CACHE = {}


def _translate(text, sl, tl):
    """Free Google endpoint, no key. None if the internet is not reachable."""
    key = (text, sl, tl)
    if key in _CACHE:
        return _CACHE[key]
    try:
        url = (f"https://translate.googleapis.com/translate_a/single?client=gtx&sl={sl}&tl={tl}&dt=t&q="
               + urllib.parse.quote(text))
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=6) as r:
            data = json.loads(r.read().decode("utf-8"))
        out = "".join(part[0] for part in data[0] if part and part[0]).strip()
        if out:
            _CACHE[key] = out
            return out
    except Exception as e:
        _warn(f"translation failed ({type(e).__name__}). Check your internet.")
    return None


_ADDRESS = re.compile(r"^\s*((?:hey\s+|hi\s+|hello\s+)?(?:Avengers|Iron Man|Captain America|Spider-Man|Peter|Hulk|Black Widow))\b[\s,.!?]*", re.I)


def to_english_command(text):
    """Telugu (or Telugu+English) speech/text -> one English command the normal rules understand.
    Text without any Telugu letters is returned unchanged."""
    if not has_telugu(text):
        return text
    c = confirm_word(text)
    if c:
        return c
    t = apply_lexicon(text)
    m = _ADDRESS.match(t)
    address, rest = (m.group(1), t[m.end():].strip()) if m else ("", t)
    if has_telugu(rest):
        rest = _translate(rest, "te", "en") or rest
    rest = rest.strip(" ,.")
    return f"{address}, {rest}" if address and rest else (address or rest)


# ------------------------------------------------------------------ English reply -> Telugu (voice) + Roman Telugu (screen)
_LOAN = (   # English words that stay English in everyday Telugu, with their Telugu spelling for the voice
    ("Recycle Bin", "రీసైకిల్ బిన్"), ("Emergency Stop", "ఎమర్జెన్సీ స్టాప్"), ("Captain America", "కెప్టెన్ అమెరికా"),
    ("Black Widow", "బ్లాక్ విడో"), ("Spider-Man", "స్పైడర్ మ్యాన్"), ("Iron Man", "ఐరన్ మ్యాన్"),
    ("reminders", "రిమైండర్లు"), ("reminder", "రిమైండర్"), ("alarms", "అలారాలు"), ("alarm", "అలారం"),
    ("tasks", "టాస్క్లు"), ("task", "టాస్క్"), ("notepad", "నోట్ప్యాడ్"), ("desktop", "డెస్క్టాప్"),
    ("downloads", "డౌన్లోడ్స్"), ("documents", "డాక్యుమెంట్స్"), ("folder", "ఫోల్డర్"), ("laptop", "ల్యాప్టాప్"),
    ("Avengers", "అవెంజర్స్"), ("OneDrive", "వన్ డ్రైవ్"), ("file", "ఫైల్"), ("gym", "జిమ్"), ("boss", "బాస్"),
    ("Hulk", "హల్క్"),
)
_LOAN_RE = re.compile(r"\b(" + "|".join(re.escape(k) for k, _ in _LOAN) + r")\b", re.I)
_LOAN_TE = {k.lower(): v for k, v in _LOAN}
_RENDER_CACHE = {}


def render(english):
    """English reply -> (roman_text_for_screen, telugu_script_for_voice). (None, None) if translation is not possible."""
    if not english or not english.strip():
        return None, None
    if english in _RENDER_CACHE:
        return _RENDER_CACHE[english]
    kept = []

    def protect(m):
        kept.append(m.group(1))
        return f"ZZ{len(kept) - 1}ZZ"
    guarded = _LOAN_RE.sub(protect, english)
    te = _translate(guarded, "en", "te")
    if te is not None and kept and any(f"ZZ{i}ZZ" not in te for i in range(len(kept))):
        te, kept = _translate(english, "en", "te"), []      # the translator mangled a marker: do it plainly
    if not te:
        return None, None
    voice, screen = te, te
    for i, word in enumerate(kept):
        voice = voice.replace(f"ZZ{i}ZZ", _LOAN_TE.get(word.lower(), word))
        screen = screen.replace(f"ZZ{i}ZZ", word.lower())
    result = (romanize(screen), voice)
    _RENDER_CACHE[english] = result
    return result


# ------------------------------------------------------------------ hearing Telugu
TE_PROMPT = ("హే అవెంజర్స్. ఐరన్ మ్యాన్, కెప్టెన్ అమెరికా, స్పైడర్ మ్యాన్, హల్క్, బ్లాక్ విడో. "
             "జిమ్ అలారం సాయంత్రం ఆరింటికి పెట్టు. రిమైండర్లు చూపించు. టాస్క్ పన్నెండు పూర్తి చేయి. అవును తీసేయ్.")
_WH = [None]
_WH_LOCK = threading.Lock()


def _google_stt(audio, rate):
    import numpy as np
    import speech_recognition as sr
    pcm = (np.clip(np.asarray(audio, dtype="float32"), -1, 1) * 32767).astype("<i2").tobytes()
    try:
        return sr.Recognizer().recognize_google(sr.AudioData(pcm, rate, 2), language="te-IN")
    except sr.UnknownValueError:
        return ""


def _whisper_stt(audio):
    with _WH_LOCK:
        if _WH[0] is None:
            from faster_whisper import WhisperModel
            name = os.environ.get("AVENGERS_WHISPER_TE", "small")
            opts = {"device": "cpu", "compute_type": "int8", "cpu_threads": min(8, os.cpu_count() or 4)}
            print(f"  Loading offline Telugu speech model '{name}' (first time downloads about 460 MB)...")
            try:
                _WH[0] = WhisperModel(name, local_files_only=True, **opts)
            except Exception:
                _WH[0] = WhisperModel(name, **opts)
    segs, _ = _WH[0].transcribe(audio, language="te", beam_size=1, vad_filter=False,
                                condition_on_previous_text=False, initial_prompt=TE_PROMPT, temperature=0.0)
    parts = [s.text.strip() for s in segs
             if not (getattr(s, "no_speech_prob", 0) > 0.6 and getattr(s, "avg_logprob", 0) < -0.7)
             and getattr(s, "compression_ratio", 0) <= 2.4]
    return " ".join(parts).strip()


def hear(audio, rate=16000):
    """Audio -> text as recognised (Telugu letters, with English words where they were spoken). '' = nothing clear.
    AVENGERS_TELUGU_STT = google_first (default) | google | whisper"""
    mode = os.environ.get("AVENGERS_TELUGU_STT", "google_first").lower()
    if mode in ("google_first", "google"):
        try:
            return _google_stt(audio, rate)
        except ImportError:
            _warn("Google speech needs:  pip install SpeechRecognition   (using offline Whisper for now)")
        except Exception as e:
            _warn(f"Google speech not reachable ({type(e).__name__}); using offline Whisper instead.")
        if mode == "google":
            return ""
    return _whisper_stt(audio)
