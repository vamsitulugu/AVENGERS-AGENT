"""Live Telugu <-> English interpreter.

  you:   interpreter mode                       (or: interpret Telugu to English / interpret English to Telugu)
  then:  people talk, the agent LISTENS to every phrase, and
         Telugu speech   -> English  (spoken in the hero's voice, shown on screen with the original)
         English speech  -> Telugu   (spoken by the Telugu voice, shown in Roman letters + Telugu letters)
  stop:  interpreter off                        (also: the Stop button, or typing it)

Works for a conversation next to the laptop or for a video playing on it. The Lab's Talk mode (open mic) does the listening; this
module only decides what to do with each phrase while interpreter mode is ON.

Words:  interpreter mode | start interpreter | interpret Telugu to English | interpret English to Telugu    turn on (the second and
        third fix the direction; plain "interpreter mode" works both ways, one phrase at a time)
        interpreter off | stop interpreter | stop interpreting                                             turn off
        interpreter status                                                                                  what it is doing

Rules it keeps:
  - Nothing is typed, clicked or run. It only listens, translates, shows and speaks.
  - Phrases are NOT treated as commands while it is on (so a video saying "delete everything" is only translated). The only commands
    it obeys are the words above ("interpreter off" etc.).
  - Translation uses the free Google endpoint, and Telugu speech uses Google speech: the audio and text go over the internet. No internet:
    it says so (once in a while) and translates nothing. Never leave it on in a private conversation you do not want sent to Google.
  - It turns itself off after 10 minutes without any speech (the microphone is open the whole time it is on).
  - Its own voice coming back into the microphone is ignored, and while it speaks the microphone is muted: pause after each sentence.
  - Phrases are interpreted one after another in order; a long queue (more than 6 waiting) drops the oldest.

Turn off completely with AVENGERS_INTERPRETER=0. AVENGERS_INTERP_HERO=HULK (any hero name) changes the English voice.
"""
import os
import re
import threading
import time
from collections import deque

IDLE_OFF = 600            # seconds without any speech, then it switches itself off
MAX_QUEUE = 6             # phrases waiting to be spoken
NET_WARN_GAP = 30         # tell about "no internet" at most this often (seconds)
MIN_CHARS = 2

_TE = re.compile(r"[ఀ-౿]")
_PUNCT_ONLY = re.compile(r"^[\W_]*$")

_ON = re.compile(
    r"^(?:please\s+)?(?:(?:start|turn on|enable|begin|switch on|activate|go to|open)\s+)?(?:the\s+|your\s+)?(?:live\s+)?interpreter(?:\s+mode)?(?:\s+on)?$"
    r"|^(?:please\s+)?(?:start\s+|begin\s+)?interpret(?:ing)?(?:\s+for me)?$", re.I)
_DIR = re.compile(
    r"^(?:please\s+)?(?:(?:start|turn on|begin|switch to)\s+)?(?:(?:live\s+)?interpret(?:er|ing)?|translate(?: live)?)\s*(?:mode\s+)?(?:from\s+)?"
    r"(?P<a>telugu|english)\s+(?:to|into|2)\s+(?P<b>telugu|english)(?:\s+(?:live|mode))?$", re.I)
_OFF = re.compile(
    r"^(?:please\s+)?(?:(?:stop|turn off|disable|end|quit|exit|switch off|close|cancel)\s+)(?:the\s+|your\s+)?(?:live\s+)?(?:interpreter(?:\s+mode)?|interpreting)$"
    r"|^(?:the\s+)?interpreter(?:\s+mode)?\s+(?:off|stop|end)$", re.I)
_STATUS = re.compile(r"^(?:interpreter\s+status|status\s+of\s+(?:the\s+)?interpreter|are you interpreting\??|is (?:the\s+)?interpreter\s+(?:on|running)\??)$", re.I)

_SAY = threading.Lock()
INTERP = None


def has_telugu(text):
    return bool(_TE.search(text or ""))


def _clean(text):
    return re.sub(r"\s+", " ", str(text or "")).strip()


def parse_control(text):
    """-> ('on', mode) | ('off', None) | ('status', None) | None.   mode is auto | te2en | en2te"""
    s = re.sub(r"^(?:(?:hey|ok|okay|please|avengers|captain|boss)\W+)+", "", _clean(text), flags=re.I).rstrip(".!? ,")
    if not s or len(s.split()) > 8:
        return None
    m = _DIR.match(s)
    if m:
        a, b = m.group("a").lower(), m.group("b").lower()
        if a != b:
            return ("on", "te2en" if a == "telugu" else "en2te")
        return None
    if _OFF.match(s):
        return ("off", None)
    if _STATUS.match(s):
        return ("status", None)
    if _ON.match(s):
        return ("on", "auto")
    return None


class Interpreter:
    """Everything that touches the real world (speech to text, translation, voice, the clock) is passed in, so tests use fakes."""

    def __init__(self, core=None, stt=None, translate=None, speak=None, show=None, clock=time.time, hero=None):
        self.core = core
        self.active = False
        self.mode = "auto"
        self.hero = (hero or os.environ.get("AVENGERS_INTERP_HERO", "CAPTAIN")).strip().upper().replace(" ", "_") or "CAPTAIN"
        self._stt, self._translate, self._speak, self._show, self.clock = stt, translate, speak, show, clock
        self.last_speech = 0.0
        self.count = 0
        self.queue = deque()
        self._cv = threading.Condition()
        self._worker = None
        self._talking = False
        self._net_warned = -1e9
        self.on_change = None            # the window sets this: called with True / False when the mode flips
        self.echo_lines = None           # the window sets this: returns what the heroes said lately, [(time, text), ...]
        self.log = []                    # [(direction, source, target)] for the last phrases (status and tests)

    # ---------------------------------------------------------------- real-world pieces (replaceable)
    def _do_stt(self, audio):
        if self._stt:
            return self._stt(audio, self.mode)
        import voice_engine
        from team import telugu
        if self.mode == "te2en":                      # Google Telugu speech first (falls back to offline Whisper by itself)
            return _clean(telugu.hear(audio)), "te"
        res = voice_engine.STT_AUTO.transcribe(audio, mode="en" if self.mode == "en2te" else "auto")
        text, lang = _clean(res.text), getattr(res, "lang", "en")
        if lang == "te" and self.mode == "auto":      # Whisper decided it is Telugu: Google writes Telugu better
            text = _clean(telugu.hear(audio)) or text
        return text, lang

    def _do_translate(self, text, sl, tl):
        if self._translate:
            return self._translate(text, sl, tl)
        from team import telugu
        return telugu._translate(text, sl, tl)

    def _do_speak(self, label, english, telugu_text):
        if self._speak:
            return self._speak(label, english, telugu_text)
        core = self.core
        import avengers_voice
        if hasattr(core, "_speaking"):
            core._speaking(+1)
        try:
            avengers_voice.speak_as(label, english, fallback=getattr(core, "speak", None), telugu_text=telugu_text)
        finally:
            if hasattr(core, "_speaking"):
                core._speaking(-1)

    def _do_show(self, line):
        if self._show:
            return self._show(line)
        try:
            print("  " + line)
        except Exception:
            pass

    # ---------------------------------------------------------------- on / off
    def set_active(self, on, mode=None, why=""):
        on = bool(on)
        if mode:
            self.mode = mode
        changed = on != self.active
        self.active = on
        if on:
            self.last_speech = self.clock()
            self._start_worker()
        else:
            with self._cv:
                self.queue.clear()
                self._cv.notify_all()
        if changed and self.on_change:
            try:
                self.on_change(on)
            except Exception:
                pass
        return changed

    def _start_worker(self):
        with self._cv:
            if self._worker is not None:
                return
            self._worker = threading.Thread(target=self._work, daemon=True, name="interpreter")
            self._worker.start()

    def check_idle(self, now=None):
        """Called every few seconds: True if it switched itself off."""
        now = self.clock() if now is None else now
        if self.active and now - self.last_speech >= IDLE_OFF:
            self.set_active(False, why="idle")
            self._do_show("Interpreter off: nobody spoke for 10 minutes.")
            return True
        return False

    def describe(self):
        way = {"auto": "both ways (Telugu to English, English to Telugu)", "te2en": "Telugu to English only",
               "en2te": "English to Telugu only"}[self.mode]
        if not self.active:
            return "Interpreter mode is off. Say: interpreter mode, to start it."
        return f"Interpreter mode is ON, {way}. {self.count} phrase{'s' if self.count != 1 else ''} so far. Say: interpreter off, to stop."

    # ---------------------------------------------------------------- one phrase
    def direction_for(self, text, lang=None):
        if self.mode == "te2en":
            return "te2en"
        if self.mode == "en2te":
            return "en2te"
        return "te2en" if has_telugu(text) else "en2te"

    def interpret_text(self, text, lang=None):
        """Translate one phrase. -> dict(direction, source, target, voice, roman) or None (nothing to say / no internet)."""
        text = _clean(text)
        if len(text) < MIN_CHARS or _PUNCT_ONLY.match(text):
            return None
        d = self.direction_for(text, lang)
        if d == "te2en":
            if not has_telugu(text) and lang != "te":
                pass          # Telugu mode was forced but Whisper wrote Roman letters: still ask the translator, it copes
            out = self._do_translate(text, "te", "en")
            if not out:
                return self._no_net()
            return {"direction": d, "source": text, "target": out, "voice": None, "roman": None}
        out = self._do_translate(text, "en", "te")
        if not out:
            return self._no_net()
        roman = None
        try:
            from team import telugu
            roman = telugu.romanize(out)
        except Exception:
            pass
        return {"direction": d, "source": text, "target": out, "voice": out, "roman": roman}

    def _no_net(self):
        now = self.clock()
        if now - self._net_warned >= NET_WARN_GAP:
            self._net_warned = now
            self._do_show("Interpreter: I could not translate that. Check the internet (translation needs it).")
        return None

    def _is_echo(self, text):
        if not self.echo_lines:
            return False
        try:
            from team import interrupt
            return interrupt.is_echo(text, self.echo_lines())
        except Exception:
            return False

    def on_audio(self, audio):
        """The window calls this for every finished phrase while interpreter mode is on. Returns True (the phrase was used here)."""
        if not self.active:
            return False
        text, lang = self._do_stt(audio)
        return self.on_text(text, lang)

    def on_text(self, text, lang=None):
        if not self.active:
            return False
        text = _clean(text)
        if not text:
            return True
        c = parse_control(text)
        if c:                                   # "interpreter off" / direction change said out loud
            self.control(c)
            return True
        if self._is_echo(text):
            return True
        self.last_speech = self.clock()
        r = self.interpret_text(text, lang)
        if r:
            self._deliver(r)
        return True

    # ---------------------------------------------------------------- show + speak
    def _deliver(self, r):
        self.count += 1
        self.log.append((r["direction"], r["source"], r["target"]))
        del self.log[:-20]
        if r["direction"] == "te2en":
            self._do_show(f"Telugu: {r['source']}")
            self._do_show(f"English: {r['target']}")
            item = (self.hero, r["target"], None)
        else:
            self._do_show(f"English: {r['source']}")
            self._do_show(f"Telugu: {r['roman'] or ''}   {r['target']}".rstrip())
            item = (self.hero, r["source"], r["voice"])
        with self._cv:
            self.queue.append(item)
            while len(self.queue) > MAX_QUEUE:
                self.queue.popleft()
            self._cv.notify()

    def _work(self):
        while True:
            with self._cv:
                while self.active and not self.queue:
                    self._cv.wait(timeout=3)
                    if self.active and self.check_idle():
                        break
                if not self.active:
                    self._worker = None
                    return
                if not self.queue:
                    continue
                label, english, te = self.queue.popleft()
                self._talking = True
            try:
                self._do_speak(label, english, te)
            except Exception:
                pass
            self._talking = False
            self.last_speech = self.clock()

    def drain(self, timeout=3.0):
        """Wait until everything queued has been spoken (tests, and the window when closing)."""
        end = time.time() + timeout
        while time.time() < end:
            with self._cv:
                if not self.queue and not self._talking:
                    break
            time.sleep(0.01)

    # ---------------------------------------------------------------- spoken / typed control
    def control(self, c):
        kind, mode = c
        if kind == "on":
            was = self.active
            self.set_active(True, mode)
            way = {"auto": "I will translate Telugu to English and English to Telugu.", "te2en": "I will translate Telugu to English.",
                   "en2te": "I will translate English to Telugu."}[self.mode]
            msg = ("Interpreter mode is on. " if not was else "Okay, changed. ") + way + " Say: interpreter off, to stop."
        elif kind == "off":
            self.set_active(False)
            msg = "Interpreter mode is off."
        else:
            msg = self.describe()
        self._do_show(msg)
        return msg


# ------------------------------------------------------------------ typed / voice rule (called by run_request before anything else)
def handle(text, chat_log=None):
    """True = this was an interpreter control phrase ('interpreter mode', 'interpreter off', ...) and it has been dealt with."""
    i = INTERP
    if i is None:
        return False
    c = parse_control(text)
    if not c:
        return False
    msg = i.control(c)          # control() also shows the message on screen
    core = i.core
    if core is not None:
        try:
            if getattr(core, "VOICE_ON", False):
                with _SAY:
                    core.say("CAPTAIN", msg if len(msg) < 160 else msg[:160])
        except Exception:
            pass
        if chat_log is not None:
            chat_log.append((str(text), msg))
        core.LAST_OK = True
        try:
            core.emit("idle")
        except Exception:
            pass
    return True


def is_active():
    return bool(INTERP and INTERP.active)


def on_audio(audio):
    """For the Lab: True when interpreter mode used this phrase (so it is NOT run as a command)."""
    i = INTERP
    return bool(i and i.active and i.on_audio(audio))


def watch_idle():
    """Start (once) the small thread that switches the mode off after IDLE_OFF seconds of silence, even if nothing is being spoken."""
    def loop():
        while True:
            time.sleep(15)
            try:
                if INTERP:
                    INTERP.check_idle()
            except Exception:
                pass
    threading.Thread(target=loop, daemon=True, name="interpreter-idle").start()


# ------------------------------------------------------------------ tools + registration
def interpreter_set(state: str = "on", direction: str = "both") -> str:
    on = str(state).strip().lower() not in ("off", "false", "no", "0", "stop")
    d = str(direction).lower()
    mode = "te2en" if "telugu to english" in d or d == "te2en" else ("en2te" if "english to telugu" in d or d == "en2te" else "auto")
    INTERP.control(("on", mode) if on else ("off", None))
    return INTERP.describe()


def interpreter_status() -> str:
    return INTERP.describe()


S = {"type": "string"}
SPEC = {
    "interpreter_set": (interpreter_set, "Turn the live Telugu/English interpreter on or off. state = on or off. direction = both, telugu to english, or english to telugu.",
                        {"state": S, "direction": S}, ["state"]),
    "interpreter_status": (interpreter_status, "Say whether the live interpreter is on and how many phrases it has translated.", {}, []),
}


def install(core):
    global INTERP
    if INTERP is None or INTERP.core is not core:
        INTERP = Interpreter(core)
    for name, (func, desc, props, req) in SPEC.items():
        core.TOOLS[name] = (func, core._tool(name, desc, props, req))
        if name not in core.SPECIALISTS["CAPTAIN"]["tools"]:
            core.SPECIALISTS["CAPTAIN"]["tools"].append(name)
    core.SELF_EXPLAINING |= set(SPEC)
    core.DISPLAY_TOOLS |= set(SPEC)
    if hasattr(core, "BRAIN_GROUPS"):
        core.BRAIN_GROUPS["interpreter"] = list(SPEC)
        core.BRAIN_KEYWORDS["interpreter"] = r"\b(interpret(?:er|ing)?|live translat\w*)\b"
