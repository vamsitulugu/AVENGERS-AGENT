"""
Per-character voices for AVENGERS AGENT (free, no API key): Microsoft Edge neural voices via `edge-tts`.

    pip install edge-tts

The text is whatever the agent really answered (so it is live, not a stored recording); this module only turns
it into speech with the voice of the character who answered. Falls back to the built-in Windows voice if
edge-tts is missing or you are offline.

Language:  set AVENGERS_VOICE_LANG=te  for Telugu voices (default: en).
           For Telugu speech the model must also WRITE Telugu - see the hint in the README of this patch.
"""
import asyncio
import os
import subprocess
import tempfile
import time

LANG = os.environ.get("AVENGERS_VOICE_LANG", "en").lower()

# label -> (english voice, telugu voice, pitch, rate)   pitch/rate are edge-tts strings
# Big pitch shifts make the sound crackly, so each hero gets a different base voice and only a MILD shift.
PROFILES = {
    "IRON_MAN":    ("en-US-GuyNeural",         "te-IN-MohanNeural",  "+0Hz",   "+8%"),
    "CAPTAIN":     ("en-US-ChristopherNeural", "te-IN-MohanNeural",  "-4Hz",   "+0%"),
    "SPIDER_MAN":  ("en-US-AndrewNeural",      "te-IN-MohanNeural",  "+8Hz",   "+10%"),
    "HULK":        ("en-GB-RyanNeural",        "te-IN-MohanNeural",  "-40Hz",  "-15%"),
    "BLACK_WIDOW": ("en-US-AriaNeural",        "te-IN-ShrutiNeural", "-2Hz",   "+3%"),
    "CHAT":        ("en-IN-PrabhatNeural",     "te-IN-MohanNeural",  "+0Hz",   "+0%"),
}

import queue
import re
import sys
import threading

# Telugu mode. Microsoft Edge has only TWO Telugu voices (Mohan = male, Shruti = female), so each hero gets a
# different pitch / speed on top of them. (Real Telugu-dub actors' voices cannot be copied with a free engine.)
#   label -> (voice, pitch, rate)
TE_PROFILES = {
    "IRON_MAN":    ("te-IN-MohanNeural",  "+6Hz",   "+12%"),   # quick, confident
    "CAPTAIN":     ("te-IN-MohanNeural",  "-6Hz",   "-2%"),    # deep, calm
    "SPIDER_MAN":  ("te-IN-MohanNeural",  "+16Hz",  "+16%"),   # young, fast
    "HULK":        ("te-IN-MohanNeural",  "-40Hz",  "-18%"),   # very deep, slow
    "BLACK_WIDOW": ("te-IN-ShrutiNeural", "-4Hz",   "+4%"),    # cool, steady
    "CHAT":        ("te-IN-ShrutiNeural", "+6Hz",   "+0%"),    # the Core assistant
}

_PLAY_LOCK = threading.Lock()   # one voice at a time, so an instant "on it" and the final answer never overlap
_STOP = threading.Event()       # set by stop_speaking(): cuts the current line short (barge-in)
_WARNED = set()


def set_language(lang):
    """'en' or 'te'. Used by the GUI checkbox."""
    global LANG
    LANG = "te" if str(lang).lower().startswith("te") else "en"


def _warn(msg):
    """Tell the user ONCE why the voice fell back, instead of failing silently."""
    if msg not in _WARNED:
        _WARNED.add(msg)
        try:
            print(f"  [voice] {msg}")
        except Exception:
            pass


def _profile(label):
    if LANG.startswith("te"):
        return TE_PROFILES.get(label, TE_PROFILES["CHAT"])
    en, _te, pitch, rate = PROFILES.get(label, PROFILES["CHAT"])
    return en, pitch, rate


# ------------------------------------------------------------------ English -> Telugu (free, no key)
_TR_CACHE = {}


def to_telugu(text):
    """Translate one short English line to Telugu with the free Google endpoint. Returns the original text if it fails
    (then the line is spoken in English by an English voice)."""
    if text in _TR_CACHE:
        return _TR_CACHE[text]
    try:
        import json
        import urllib.parse
        import urllib.request
        url = ("https://translate.googleapis.com/translate_a/single?client=gtx&sl=en&tl=te&dt=t&q="
               + urllib.parse.quote(text))
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=6) as r:
            data = json.loads(r.read().decode("utf-8"))
        out = "".join(part[0] for part in data[0] if part and part[0]).strip()
        if out:
            _TR_CACHE[text] = out
            return out
    except Exception as e:
        _warn(f"Telugu translation failed ({type(e).__name__}); speaking English instead. Check your internet.")
    return None


async def _synth(text, voice, pitch, rate, path):
    import edge_tts
    await edge_tts.Communicate(text, voice, pitch=pitch, rate=rate).save(path)


# ------------------------------------------------------------------ playback
_PS_SCRIPT = r"""
Add-Type -AssemblyName presentationCore
$p = New-Object System.Windows.Media.MediaPlayer
[Console]::Out.WriteLine('READY'); [Console]::Out.Flush()
while ($true) {
  $f = [Console]::In.ReadLine()
  if ($f -eq $null) { break }
  try {
    $p.Open([Uri]$f)
    $t0 = Get-Date
    while (-not $p.NaturalDuration.HasTimeSpan -and ((Get-Date) - $t0).TotalSeconds -lt 8) { Start-Sleep -Milliseconds 20 }
    $ms = 0
    if ($p.NaturalDuration.HasTimeSpan) { $ms = [int]$p.NaturalDuration.TimeSpan.TotalMilliseconds }
    $p.Play()
    Start-Sleep -Milliseconds ($ms + 80)
    $p.Close()
    [Console]::Out.WriteLine('DONE')
  } catch { [Console]::Out.WriteLine('ERR ' + $_.Exception.Message) }
  [Console]::Out.Flush()
}
"""


class _PsPlayer:
    """ONE PowerShell stays open; each mp3 path is sent to it, so there is no start-up delay per sentence."""
    cmd = None          # overridable for tests

    def __init__(self):
        self.proc = None
        self.lines = queue.Queue()

    def _command(self):
        if self.cmd:
            return self.cmd
        import base64
        enc = base64.b64encode(_PS_SCRIPT.encode("utf-16-le")).decode()
        return ["powershell", "-NoProfile", "-NoLogo", "-NonInteractive", "-EncodedCommand", enc]

    def start(self):
        if self.proc and self.proc.poll() is None:
            return
        self.lines = queue.Queue()
        self.proc = subprocess.Popen(self._command(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, text=True, encoding="utf-8", bufsize=1,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        q = self.lines
        out = self.proc.stdout

        def reader():
            for line in out:
                q.put(line.strip())
            q.put("EOF")
        threading.Thread(target=reader, daemon=True).start()

    def kill(self):
        p, self.proc = self.proc, None
        if p:
            try:
                p.kill()
            except Exception:
                pass

    def play(self, path):
        """Blocks until the clip ends, or _STOP is set (then the player is restarted next time)."""
        self.start()
        self.proc.stdin.write(path + "\n")
        self.proc.stdin.flush()
        deadline = time.time() + 130
        while time.time() < deadline:
            if _STOP.is_set():
                self.kill()
                return
            try:
                line = self.lines.get(timeout=0.05)
            except queue.Empty:
                continue
            if line == "DONE":
                return
            if line.startswith("ERR"):
                raise RuntimeError(line)
            if line == "EOF":
                self.kill()
                raise RuntimeError("player process ended")
        self.kill()
        raise RuntimeError("player timed out")


_PS_PLAYER = _PsPlayer()


def prewarm():
    """Start the player in the background so the first sentence has no start-up delay."""
    if sys.platform == "win32":
        threading.Thread(target=lambda: _safe(_PS_PLAYER.start), daemon=True).start()


def _safe(fn):
    try:
        fn()
    except Exception:
        pass


def _play_mp3_powershell(path):
    """Backup: a fresh PowerShell per clip (slow start) - only used if the persistent player breaks."""
    script = ("Add-Type -AssemblyName presentationCore; $p=New-Object System.Windows.Media.MediaPlayer; "
              "$p.Open([Uri]$env:AV_MP3); while(-not $p.NaturalDuration.HasTimeSpan){Start-Sleep -Milliseconds 50}; "
              "$p.Play(); Start-Sleep -Milliseconds ([int]$p.NaturalDuration.TimeSpan.TotalMilliseconds + 150); $p.Close()")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.run(["powershell", "-NoProfile", "-Command", script], env={**os.environ, "AV_MP3": path},
                   timeout=120, creationflags=flags)


_PERSISTENT_OK = [True]


def _play_mp3(path):
    """Play an mp3 and block until it ends. Persistent PowerShell player first; one-shot PowerShell as the backup.
    (The old MCI player is gone: your Windows cannot load its driver, error 266.)"""
    if sys.platform == "win32" and _PERSISTENT_OK[0]:
        try:
            return _PS_PLAYER.play(path)
        except Exception as e:
            _PERSISTENT_OK[0] = False
            _warn(f"persistent player failed ({e}); using the slower one-shot player")
    _play_mp3_powershell(path)


# ------------------------------------------------------------------ text -> something nice to listen to
_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200d]")


def clean_for_speech(text):
    """Remove everything a voice would read badly: markdown, code, links, file paths, emoji."""
    t = text or ""
    t = re.sub(r"```.*?```", " ", t, flags=re.S)
    t = re.sub(r"`([^`]*)`", r"\1", t)
    t = re.sub(r"https?://\S+", "link", t)
    t = re.sub(r"\b[A-Za-z]:\\[^\s,;]*", "the file", t)           # C:\Users\...
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)               # [text](url)
    t = re.sub(r"^\s{0,3}#{1,6}\s*", "", t, flags=re.M)             # headings
    t = re.sub(r"^\s*[-*\u2022]\s+", "", t, flags=re.M)            # bullets
    t = re.sub(r"[*_~|<>]{1,}", " ", t)
    t = _EMOJI.sub("", t)
    t = t.replace("->", " to ").replace("=>", " to ").replace("&", " and ")
    t = re.sub(r"\s+", " ", t).strip()
    return t


def split_sentences(text, min_len=16, max_len=220):
    """Short natural chunks: the first one is ready fast, the rest are prepared while it plays."""
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    chunks, cur = [], ""
    for p in parts:
        if not p:
            continue
        cur = (cur + " " + p).strip() if cur else p
        if len(cur) >= min_len:
            chunks.append(cur)
            cur = ""
    if cur:
        if chunks and len(cur) < min_len:
            chunks[-1] += " " + cur
        else:
            chunks.append(cur)
    out = []
    for c in chunks:                      # very long sentence: cut at a comma/space
        while len(c) > max_len:
            cut = max(c.rfind(", ", 0, max_len), c.rfind(" ", 0, max_len))
            cut = cut if cut > 40 else max_len
            out.append(c[:cut].strip())
            c = c[cut:].strip(" ,")
        if c:
            out.append(c)
    return out


def _synth_file(text, voice, pitch, rate):
    """edge-tts -> temp mp3, with one retry. Returns the path, or raises."""
    last = None
    for _ in range(2):
        fd, path = tempfile.mkstemp(suffix=".mp3")
        os.close(fd)
        try:
            asyncio.run(asyncio.wait_for(_synth(text, voice, pitch, rate, path), timeout=12))
            if os.path.getsize(path) > 0:
                return path
            last = RuntimeError("empty audio")
        except Exception as e:
            last = e
        try:
            os.remove(path)
        except OSError:
            pass
    raise last


def stop_speaking():
    """Cut the hero off mid-sentence (call this when you start talking)."""
    _STOP.set()


def speak_as(label, text, fallback=None):
    """Speak `text` in `label`'s voice, sentence by sentence: sentence 2 is prepared while sentence 1 plays.
    `fallback(text)` (the old Windows voice) is used only for the part edge-tts could not do."""
    text = clean_for_speech(text)
    if not text:
        return
    chunks = split_sentences(text)
    te = LANG.startswith("te")
    voice, pitch, rate = _profile(label)
    q = queue.Queue(maxsize=2)
    prewarm()

    def producer():
        for i, c in enumerate(chunks):
            if _STOP.is_set():
                break
            try:
                v_, p_, r_ = voice, pitch, rate
                if te:
                    tt = to_telugu(c)
                    if tt:
                        c_say = tt
                    else:   # translation failed: an English voice reads the English text
                        c_say = c
                        v_, p_, r_ = PROFILES.get(label, PROFILES["CHAT"])[0], PROFILES.get(label, PROFILES["CHAT"])[2], PROFILES.get(label, PROFILES["CHAT"])[3]
                else:
                    c_say = c
                q.put((c, _synth_file(c_say, v_, p_, r_)))
            except Exception as e:
                _warn(f"edge-tts failed ({type(e).__name__}: {e}). Using the plain Windows voice. "
                      "Check your internet / VPN.")
                q.put((" ".join(chunks[i:]), None))   # the rest goes to the fallback voice
                break
        q.put(None)

    with _PLAY_LOCK:
        _STOP.clear()
        threading.Thread(target=producer, daemon=True).start()
        while True:
            item = q.get()
            if item is None:
                break
            chunk, path = item
            if _STOP.is_set():
                if path:
                    try: os.remove(path)
                    except OSError: pass
                continue
            try:
                if path:
                    _play_mp3(path)
                elif fallback:
                    fallback(chunk)
            except Exception as e:
                _warn(f"playback failed ({type(e).__name__}: {e})")
                if fallback:
                    try: fallback(chunk)
                    except Exception: pass
            finally:
                if path:
                    try: os.remove(path)
                    except OSError: pass


# ------------------------------------------------------------------ never say something that did not happen
_CLAIM = re.compile(r"\b(open(?:ing|ed)?|launch\w*|mov(?:ing|ed)|organi[sz]\w*|delet\w*|sav(?:ing|ed)|typ(?:ing|ed)|"
                    r"writ(?:ing|ten)|wrote|clos(?:ing|ed)|ran|running|sent|sending|copi\w*|start(?:ing|ed))\b", re.I)
_OFFER = re.compile(r"\b(would you like|do you want|want me to|shall i|should i|should we|can i|let me know|need me to)\b", re.I)
_STEMS = {"open_app": ("open", "launch", "start"), "open_path": ("open",), "open_url": ("open", "launch"),
          "close_app": ("clos",), "type_text": ("typ", "writ", "wrote"), "write_file": ("sav", "writ", "wrote"),
          "organize_apply": ("organi", "mov"), "organize_undo": ("mov", "undo"),
          "run_powershell": ("run", "ran", "start"), "clipboard_set": ("copi",), "notify": ("sen",),
          "speak": ("spoke", "speak")}


def claims_ok(line, tools):
    """False when `line` says an action is happening/happened (opening, moving, typing...) that none of the
    tools that REALLY ran can account for. Questions and offers ("want me to open it?") are fine."""
    allowed = tuple(s for t in (tools or ()) for s in _STEMS.get(t, ()))
    for sent in re.split(r"(?<=[.!?])\s+", line or ""):
        if sent.rstrip().endswith("?") or _OFFER.search(sent):
            continue
        for m in _CLAIM.finditer(sent):
            if not m.group(1).lower().startswith(allowed or ("\0",)):
                return False
    return True


_STOPW = {"that", "this", "with", "your", "have", "will", "from", "what", "next", "done", "just", "here", "there", "then",
          "than", "they", "them", "were", "been", "about", "would", "could", "should", "boss", "hulk", "ready"}


def relates_to(line, result):
    """The spoken line must reuse at least one real word from what happened (blocks 'Glad you liked it!' nonsense)."""
    words = lambda s: {w for w in re.findall(r"[a-z]{4,}", (s or "").lower())} - _STOPW
    return bool(words(line) & words(result))


# ------------------------------------------------------------------ live, in-character talking
NAMES = {"IRON_MAN": "Iron Man (Tony Stark): witty, confident, a little cocky",
         "CAPTAIN": "Captain America: calm, polite, a leader",
         "SPIDER_MAN": "Spider-Man: young, energetic, jokes",
         "HULK": "Hulk: strong, simple short words, friendly to the boss",
         "BLACK_WIDOW": "Black Widow: cool, precise, confident",
         "CHAT": "the AVENGERS core assistant: friendly"}
HELLO = {"IRON_MAN": "Hey boss!", "CAPTAIN": "Yes, boss.", "SPIDER_MAN": "Hey boss!",
         "HULK": "Hi boss!", "BLACK_WIDOW": "Boss.", "CHAT": "Hi boss."}
ASK = {"IRON_MAN": "Anything else you need?", "CAPTAIN": "What is the next task?",
       "SPIDER_MAN": "What are we doing next?", "HULK": "Hulk ready. What next?",
       "BLACK_WIDOW": "What is next?", "CHAT": "What next?"}


def ack_text(label, name, args):
    """Instant (no model) line spoken the moment a task starts."""
    h = HELLO.get(label, "Hi boss.")
    app = str((args or {}).get("name", "")).strip()
    if name == "open_app" and app:
        return f"{h} Opening {app}."
    if name == "type_text":
        return f"{h} Typing that now."
    return f"{h} On it."


def _ask_model(call_model, messages):
    box = {}

    def run():
        try:
            box["m"] = call_model(messages, temp=0.7, opts={"num_predict": 60})
        except Exception:
            pass
    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(8)   # a slow model must never freeze the conversation: fall back to the template
    try:
        return (box["m"].get("content") or "").strip()
    except Exception:
        return ""


def persona_line(label, user_text, result, ok, call_model, acked=False, tools=()):
    """What the hero SAYS to you: made live by the model from what really happened, then a follow-up question."""
    fallback = (f"{HELLO.get(label, 'Hi boss.')} " if not acked else "") + (result if ok else "That did not work. " + result)
    fallback = fallback.strip() + " " + ASK.get(label, "What next?")
    sysmsg = (f"You are {NAMES.get(label, NAMES['CHAT'])}. You are talking OUT LOUD to your boss. Reply in 1 or 2 SHORT spoken sentences, "
              "in character, plain words, no emojis, no markdown, no lists. "
              + ("You already said hi and that you started, so do not greet again. " if acked else "Start with a quick hello to the boss. ")
              + "State ONLY what the result says really happened (never invent actions). "
              "Then ask ONE short helpful follow-up question (for example, if an app was opened, ask what to do in it).")
    msg = [{"role": "system", "content": sysmsg},
           {"role": "user", "content": f"Boss asked: {user_text}\nResult: {result}\nSucceeded: {ok}"}]
    out = _ask_model(call_model, msg)
    out = " ".join(out.replace("*", "").replace("#", "").split())
    if not out or len(out) > 300 or not claims_ok(out, tools) or not relates_to(out, result):
        return fallback   # empty, too long, or it claimed an action that did not happen
    return out
