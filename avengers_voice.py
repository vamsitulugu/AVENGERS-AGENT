"""
Voices for AVENGERS AGENT. Free, no API key, no voice cloning.

  English  -> Kokoro-82M (open model, runs on this PC, fast, natural). One distinct voice per hero.
  Telugu   -> Microsoft Edge neural voices via edge-tts (Mohan / Shruti), translated live from English.
  Fallback -> if Kokoro is not installed or fails, English uses edge-tts voices; if that fails too, the Windows voice.

    pip install kokoro soundfile edge-tts

The text is whatever the agent really answered; this module only turns it into speech with the voice of the
character who answered. Sentence 2 is prepared while sentence 1 is playing, so replies start quickly.

Language:  AVENGERS_VOICE_LANG=te  (or the GUI checkbox) for Telugu. Default: en.
"""
import asyncio
import collections
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time

LANG = os.environ.get("AVENGERS_VOICE_LANG", "en").lower()

# ------------------------------------------------------------------ English voices (Kokoro)
# label -> (kokoro voice, speed).  a* = American, b* = British; m = male, f = female.
# Change a voice here and restart: the whole list is at https://huggingface.co/hexgrad/Kokoro-82M/blob/main/VOICES.md
# Each hero = a blend of Kokoro voices + speed + pitch (semitones, negative = deeper) + grit (0..1, a little growl)
# + optional gain (volume, 1.0 = normal, 0.7 = quieter).
# These are character voices (type, age, attitude), not imitations of any actor.  Tune them without touching code:
# put overrides in avengers_voices.json next to this file, e.g.  {"HULK": {"voices": {"bm_george": 1.0}, "pitch": -5}}
# and audition with:  python voice_test.py HULK
PROFILES = {
    "IRON_MAN":    {"voices": {"bm_fable": 0.6, "bm_george": 0.4},   "speed": 0.98, "pitch": -1.5, "grit": 0.0},   # deep, wise British narrator (like the "Cornelius" voice)
    "CAPTAIN":     {"voices": {"am_fenrir": 0.6, "am_onyx": 0.4},    "speed": 0.96, "pitch": -0.5, "grit": 0.0},   # steady, deep, calm leader
    "SPIDER_MAN":  {"voices": {"am_liam": 1.0},                      "speed": 0.95, "pitch": 1.0,  "grit": 0.0, "gain": 0.7},   # dry, flat, young and a little tired (like the "Cavendish" voice)
    "HULK":        {"voices": {"bm_george": 0.5, "bm_lewis": 0.5},   "speed": 0.85, "pitch": -4.0, "grit": 0.35},  # huge, slow, rough
    "BLACK_WIDOW": {"voices": {"af_nicole": 0.7, "af_bella": 0.3},   "speed": 0.98, "pitch": -0.5, "grit": 0.0},   # cool, low, precise
    "CHAT":        {"voices": {"am_adam": 0.6, "am_echo": 0.4},     "speed": 1.00, "pitch": -0.5, "grit": 0.0},   # the Core assistant: a good, clear male voice
}


def _load_profile_overrides():
    """avengers_voices.json (optional): {"HULK": {"voices": {...}, "speed": .., "pitch": .., "grit": ..}} changes only what it names."""
    try:
        import json
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "avengers_voices.json"), encoding="utf-8") as f:
            for label, o in json.load(f).items():
                if label in PROFILES and isinstance(o, dict):
                    PROFILES[label].update({k: o[k] for k in ("voices", "speed", "pitch", "grit", "gain") if k in o})
    except FileNotFoundError:
        pass
    except Exception as e:
        print(f"  [voice] avengers_voices.json ignored ({type(e).__name__}: {e})")


_load_profile_overrides()
# label -> (main voice, speed): the old table, still used to decide which language pack to load
KOKORO = {k: (next(iter(v["voices"])), v["speed"]) for k, v in PROFILES.items()}

# English fallback if Kokoro is missing: label -> (edge voice, pitch, rate)
EN_EDGE = {
    "IRON_MAN":    ("en-US-GuyNeural",         "+0Hz",  "+8%"),
    "CAPTAIN":     ("en-US-ChristopherNeural", "-4Hz",  "+0%"),
    "SPIDER_MAN":  ("en-US-AndrewNeural",      "+8Hz",  "+10%"),
    "HULK":        ("en-GB-RyanNeural",        "-40Hz", "-15%"),
    "BLACK_WIDOW": ("en-US-AriaNeural",        "-2Hz",  "+3%"),
    "CHAT":        ("en-IN-PrabhatNeural",     "+0Hz",  "+0%"),
}

# ------------------------------------------------------------------ Telugu voices (edge-tts)
# Microsoft has only two Telugu voices (Mohan = male, Shruti = female), so each hero differs by pitch and speed.
TE_EDGE = {
    "IRON_MAN":    ("te-IN-MohanNeural",  "+4Hz",   "+10%"),
    "CAPTAIN":     ("te-IN-MohanNeural",  "-6Hz",   "-2%"),
    "SPIDER_MAN":  ("te-IN-MohanNeural",  "+16Hz",  "+16%"),
    "HULK":        ("te-IN-MohanNeural",  "-40Hz",  "-18%"),
    "BLACK_WIDOW": ("te-IN-ShrutiNeural", "-4Hz",   "+4%"),
    "CHAT":        ("te-IN-ShrutiNeural", "+6Hz",   "+0%"),
}

_PLAY_LOCK = threading.Lock()   # one voice at a time, so an instant "on it" and the final answer never overlap
_STOP = threading.Event()       # set by stop_speaking(): cuts the current line short (barge-in)
# phase 11: the echo canceller needs to know exactly what the speakers play, and the echo guard what was said
REFERENCE_HOOK = None           # REFERENCE_HOOK(samples, rate) just before a clip plays; REFERENCE_END_HOOK() when it stops
REFERENCE_END_HOOK = None
SPOKEN = collections.deque(maxlen=12)   # (time, text) of the last lines a hero said aloud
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


# ------------------------------------------------------------------ English -> Telugu (free, no key)
_TR_CACHE = {}


def to_telugu(text):
    """Translate one short English line to Telugu with the free Google endpoint. None if it fails."""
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


# ------------------------------------------------------------------ Kokoro (English, runs on this PC)
_PIPES = {}                      # 'a' (American) / 'b' (British) -> KPipeline
_K_LOCK = threading.Lock()
_KOKORO_BROKEN = [False]
SAMPLE_RATE = 24000


def _get_pipe(lang_code):
    with _K_LOCK:
        if lang_code not in _PIPES:
            from kokoro import KPipeline
            device = None
            try:
                import torch
                device = "cuda" if torch.cuda.is_available() else "cpu"
            except Exception:
                pass
            try:
                _PIPES[lang_code] = KPipeline(lang_code=lang_code, repo_id="hexgrad/Kokoro-82M", device=device)
            except TypeError:                      # older kokoro without the device argument
                _PIPES[lang_code] = KPipeline(lang_code=lang_code, repo_id="hexgrad/Kokoro-82M")
        return _PIPES[lang_code]


_VOICE_CACHE = {}


def _voice_pack(pipe, voices):
    """One voice name, or a weighted blend of several (same accent family), as something KPipeline accepts."""
    names = tuple(sorted(voices.items()))
    if len(names) == 1:
        return names[0][0]
    if names in _VOICE_CACHE:
        return _VOICE_CACHE[names]
    try:
        total = float(sum(w for _, w in names)) or 1.0
        pack = None
        for n, w in names:
            t = pipe.load_single_voice(n) * (w / total)
            pack = t if pack is None else pack + t
        _VOICE_CACHE[names] = pack
        return pack
    except Exception as e:                       # older kokoro: plain equal blend, or just the first voice
        _warn(f"voice blend not available ({type(e).__name__}); using the main voice only.")
        _VOICE_CACHE[names] = names[0][0]
        return names[0][0]


def shape_audio(a, pitch=0.0, grit=0.0, sr=SAMPLE_RATE):
    """pitch: semitones (negative = deeper, also a bigger-sounding body). grit: 0..1 soft-clip growl. Same length ratio as set by caller."""
    import numpy as np
    a = np.asarray(a, dtype="float32")
    if pitch and len(a) > 1:
        f = 2.0 ** (-pitch / 12.0)                     # deeper pitch -> play the samples slower -> longer
        n = max(2, int(len(a) * f))
        a = np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a).astype("float32")
    if grit > 0:
        drive = 1.0 + 5.0 * float(grit)
        g = np.tanh(a * drive) / np.tanh(drive)
        a = (1 - 0.6 * grit) * a + 0.6 * grit * g
    peak = float(np.max(np.abs(a))) if len(a) else 0.0
    if peak > 0.98:
        a = a * (0.98 / peak)
    return a


def kokoro_audio(text, label_or_profile):
    """Text -> float32 samples at 24 kHz in a hero's voice. Accepts a hero label or a profile dict (used by voice_test.py)."""
    import numpy as np
    pr = PROFILES.get(label_or_profile, PROFILES["CHAT"]) if isinstance(label_or_profile, str) else label_or_profile
    voices, pitch, grit = pr["voices"], float(pr.get("pitch", 0)), float(pr.get("grit", 0))
    speed = float(pr.get("speed", 1.0)) * (2.0 ** (-pitch / 12.0))   # the pitch shift slows speech down; ask Kokoro for that much faster
    pipe = _get_pipe(next(iter(voices))[0])
    parts = []
    with _K_LOCK:                                  # one sentence at a time
        pack = _voice_pack(pipe, voices)
        for _gs, _ps, audio in pipe(text, voice=pack, speed=min(speed, 2.0)):
            if audio is None:
                continue
            parts.append(audio.detach().cpu().numpy() if hasattr(audio, "detach") else np.asarray(audio))
    if not parts:
        raise RuntimeError("Kokoro returned no audio")
    return shape_audio(np.concatenate(parts), pitch, grit) * float(pr.get("gain", 1.0))   # gain < 1 = quieter


def _kokoro_synth(text, label, path):
    import soundfile
    soundfile.write(path, kokoro_audio(text, label).astype("float32"), SAMPLE_RATE)


# ------------------------------------------------------------------ instant voice (built into Windows, offline)
# Used when AVENGERS_VOICE_ENGINE=fast
def _default_engine():
    """Kokoro (the movie-style voices) whenever it is installed; otherwise the instant Windows voice."""
    try:
        import importlib.util
        if importlib.util.find_spec("kokoro") and importlib.util.find_spec("soundfile"):
            return "natural"
    except Exception:
        pass
    return "fast"


ENGINE = os.environ.get("AVENGERS_VOICE_ENGINE", "").lower() or _default_engine()   # natural (Kokoro) | fast (Windows, instant) | online (edge-tts, needs internet)
FAST = ENGINE == "fast" and sys.platform == "win32"
if ENGINE == "online":
    _KOKORO_BROKEN[0] = True   # skip the slow local model, go straight to the online voices
_SAPI_RATE = {"IRON_MAN": 2, "CAPTAIN": 0, "SPIDER_MAN": 3, "HULK": -2, "BLACK_WIDOW": 1, "CHAT": 1}
_SAPI_PITCH = {"IRON_MAN": "medium", "CAPTAIN": "low", "SPIDER_MAN": "high", "HULK": "x-low", "BLACK_WIDOW": "medium", "CHAT": "medium"}
_SAPI_SCRIPT = r"""
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
while (($line = [Console]::In.ReadLine()) -ne $null) {
  try {
    $rate, $gender, $pitch, $b64 = $line.Split('|')
    try { $s.SelectVoiceByHints($gender) } catch {}
    $s.Rate = [int]$rate
    $txt = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($b64))
    try {
      $esc = [Security.SecurityElement]::Escape($txt)
      $s.SpeakSsml("<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xml:lang='en-US'><prosody pitch='$pitch'>$esc</prosody></speak>")
    } catch { try { $s.Speak($txt) } catch {} }
  } catch {}
  [Console]::Out.WriteLine('DONE'); [Console]::Out.Flush()
}
"""
_SAPI = [None]


def _sapi_speak(label, text):
    """One PowerShell process stays open, so there is no start-up delay per sentence. Blocks until spoken."""
    import base64
    p = _SAPI[0]
    if p is None or p.poll() is not None:
        p = _SAPI[0] = subprocess.Popen(["powershell", "-NoProfile", "-Command", _SAPI_SCRIPT], stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    gender = "Female" if label == "BLACK_WIDOW" else "Male"
    p.stdin.write(f"{_SAPI_RATE.get(label, 1)}|{gender}|{_SAPI_PITCH.get(label, 'medium')}|{base64.b64encode(text.encode('utf-8')).decode()}\n")
    p.stdin.flush()
    got = []
    t = threading.Thread(target=lambda: got.append(p.stdout.readline().strip()), daemon=True)
    t.start()
    deadline = time.time() + 30   # never let a stuck voice freeze the whole app
    while t.is_alive() and time.time() < deadline:
        if _STOP.is_set():        # barge-in: you started talking, the hero stops at once
            try:
                p.kill()
            except Exception:
                pass
            _SAPI[0] = None
            return
        t.join(0.05)
    if got != ["DONE"]:
        try:
            p.kill()
        except Exception:
            pass
        _SAPI[0] = None
        raise RuntimeError("Windows voice stopped or took too long")


def prewarm_kokoro():
    """Load Kokoro in the background (and warm it up) so the first sentence is not slow."""
    if FAST or LANG.startswith("te") or _KOKORO_BROKEN[0]:
        return

    def load():
        try:
            for code in {v[0][0] for v in KOKORO.values()}:
                pipe = _get_pipe(code)
                voice = next(v[0] for v in KOKORO.values() if v[0][0] == code)
                with _K_LOCK:
                    for _ in pipe("Ready.", voice=voice):   # first run compiles/loads the voice file
                        pass
        except Exception as e:
            _KOKORO_BROKEN[0] = True
            _warn(f"Kokoro is not available ({type(e).__name__}: {e}). Using edge-tts English voices. "
                  "Install it with:  pip install kokoro soundfile")
    threading.Thread(target=load, daemon=True).start()


async def _synth(text, voice, pitch, rate, path):
    import edge_tts
    await edge_tts.Communicate(text, voice, pitch=pitch, rate=rate).save(path)


def _edge_file(text, voice, pitch, rate):
    """edge-tts mp3 with one retry. Returns the path, or raises."""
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


def _synth_file(text, label, telugu=False):
    """One chunk of text -> an audio file in `label`'s voice. Kokoro first (English), edge-tts otherwise."""
    if telugu:
        return _edge_file(text, *TE_EDGE.get(label, TE_EDGE["CHAT"]))
    if not _KOKORO_BROKEN[0]:
        fd, path = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        try:
            t0 = time.time()
            _kokoro_synth(text, label, path)
            if os.path.getsize(path) > 0:
                return path
            raise RuntimeError("empty audio")
        except Exception as e:
            if not _PIPES:                         # the model itself could not load: stop trying this session
                _KOKORO_BROKEN[0] = True
            _warn(f"Kokoro failed ({type(e).__name__}: {e}); using edge-tts for English.")
            try:
                os.remove(path)
            except OSError:
                pass
    return _edge_file(text, *EN_EDGE.get(label, EN_EDGE["CHAT"]))


def _synth_cached(text, label, telugu=False):
    """Same as _synth_file, but a short line that was spoken before (\"Iron Man here. What do you need?\") is copied from a cache instead of
    being made again. The first time costs the same; every later time starts at once. AVENGERS_TTS_CACHE=0 turns it off."""
    if telugu or len(text) > 90 or os.environ.get("AVENGERS_TTS_CACHE", "1") == "0":
        return _synth_file(text, label, telugu)
    import hashlib
    import shutil
    folder = os.path.join(tempfile.gettempdir(), "avengers_tts_cache")
    key = hashlib.sha1(f"{label}|{text}|{KOKORO.get(label)}|{EN_EDGE.get(label)}".encode("utf8")).hexdigest()[:24]
    try:
        os.makedirs(folder, exist_ok=True)
        for ext in (".wav", ".mp3"):
            hit = os.path.join(folder, key + ext)
            if os.path.exists(hit) and os.path.getsize(hit) > 0:
                fd, path = tempfile.mkstemp(suffix=ext)   # the player deletes its file after playing, so it gets a copy
                os.close(fd)
                shutil.copyfile(hit, path)
                return path
    except OSError:
        pass
    path = _synth_file(text, label, telugu)
    try:
        shutil.copyfile(path, os.path.join(folder, key + os.path.splitext(path)[1]))
    except OSError:
        pass
    return path


def warm_phrases(pairs):
    """Make the audio for lines the heroes say all the time (their greetings), in the background, so the first \"Iron Man.\" is already instant.
    pairs = [(label, text), ...]. Runs through the same cleaning and splitting as real speech, so the cache keys match."""
    if FAST or LANG.startswith("te"):
        return
    for label, text in pairs:
        try:
            for chunk in split_sentences(clean_for_speech(say_naturally(text)), min_len=16):
                path = _synth_cached(chunk, label)
                try:
                    os.remove(path)
                except OSError:
                    pass
        except Exception as e:
            _warn(f"could not prepare a greeting ({type(e).__name__}: {e})")
            return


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


def _safe(fn):
    try:
        fn()
    except Exception:
        pass


def _play_audio_powershell(path):
    """Backup: a fresh PowerShell per clip (slow start) - only used if the persistent player breaks."""
    script = ("Add-Type -AssemblyName presentationCore; $p=New-Object System.Windows.Media.MediaPlayer; "
              "$p.Open([Uri]$env:AV_MP3); while(-not $p.NaturalDuration.HasTimeSpan){Start-Sleep -Milliseconds 50}; "
              "$p.Play(); Start-Sleep -Milliseconds ([int]$p.NaturalDuration.TimeSpan.TotalMilliseconds + 150); $p.Close()")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.run(["powershell", "-NoProfile", "-Command", script], env={**os.environ, "AV_MP3": path},
                   timeout=120, creationflags=flags)


_PERSISTENT_OK = [True]
_DIRECT_OK = [os.environ.get("AVENGERS_PLAYER", "direct") != "powershell"]
PLAY_RATE = 24000


def _decode(path):
    """mp3 / wav -> mono float32 samples. Uses PyAV, which faster-whisper already installed (no new package)."""
    import numpy as np
    try:
        from faster_whisper.audio import decode_audio
        return decode_audio(path, sampling_rate=PLAY_RATE)
    except Exception:   # a newer/older PyAV than faster-whisper expects: decode with PyAV directly
        import av
        parts = []
        with av.open(path) as box:
            rs = av.AudioResampler(format="s16", layout="mono", rate=PLAY_RATE)
            for frame in box.decode(audio=0):
                for f in rs.resample(frame) or []:
                    parts.append(f.to_ndarray().reshape(-1))
            for f in rs.resample(None) or []:
                parts.append(f.to_ndarray().reshape(-1))
        return (np.concatenate(parts).astype("float32") / 32768.0) if parts else np.zeros(0, "float32")


def _play_direct(path):
    """Play straight from Python through the speakers (sounddevice, same library as the mic).
    The hidden PowerShell media player never learned the clip length without a window, gave up after 8 s
    and closed the clip before it made a sound: that was the silent Telugu voice."""
    import sounddevice as sd
    audio = _decode(path)
    if audio is None or not len(audio):
        raise RuntimeError("empty audio")
    dev = os.environ.get("AVENGERS_SPEAKER")
    dev = int(dev) if dev and dev.isdigit() else (dev or None)
    hook = REFERENCE_HOOK
    if hook:
        try:
            hook(audio, PLAY_RATE)
        except Exception:
            pass
    sd.play(audio, PLAY_RATE, device=dev)
    end = time.time() + len(audio) / PLAY_RATE + 2.0
    try:
        while time.time() < end:
            if _STOP.is_set():          # barge-in: you started talking
                return
            st = sd.get_stream()
            if not st.active:
                return
            time.sleep(0.03)
    finally:
        sd.stop()
        if REFERENCE_END_HOOK:
            try:
                REFERENCE_END_HOOK()
            except Exception:
                pass


def _play_audio(path):
    """Play an mp3 and block until it ends. Direct Python playback first; PowerShell players only as a backup.
    (The old MCI player is gone: your Windows cannot load its driver, error 266.)"""
    if _DIRECT_OK[0]:
        try:
            return _play_direct(path)
        except Exception as e:
            _DIRECT_OK[0] = False
            _warn(f"direct playback failed ({type(e).__name__}: {e}); trying the PowerShell player")
    if sys.platform == "win32" and _PERSISTENT_OK[0]:
        try:
            return _PS_PLAYER.play(path)
        except Exception as e:
            _PERSISTENT_OK[0] = False
            _warn(f"persistent player failed ({e}); using the slower one-shot player")
    _play_audio_powershell(path)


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


def prewarm():
    """Start the player and the voice model in the background so the first sentence has no start-up delay."""
    if sys.platform == "win32" and not _DIRECT_OK[0]:
        threading.Thread(target=lambda: _safe(_PS_PLAYER.start), daemon=True).start()
    prewarm_kokoro()


def stop_speaking():
    """Cut the hero off mid-sentence (call this when you start talking)."""
    _STOP.set()


def shutdown():
    """App is closing: silence everything and release the speakers. Kills the helper PowerShell players too,
    so nothing keeps talking after the lab window is closed."""
    _STOP.set()
    try:
        import sounddevice as sd
        sd.stop()
    except Exception:
        pass
    try:
        _PS_PLAYER.kill()
    except Exception:
        pass
    p, _SAPI[0] = _SAPI[0], None
    if p:
        try:
            p.kill()
        except Exception:
            pass


def say_naturally(text):
    """Screen text -> spoken text: 17:00 -> 5 PM, #2 -> number 2, and no bracketed side notes."""
    def clock(m):
        h, mi = int(m.group(1)), m.group(2)
        return f"{h % 12 or 12}{'' if mi == '00' else ':' + mi} {'AM' if h < 12 else 'PM'}"
    text = re.sub(r"\((?:Keep|card)[^)]*\)", "", text)
    text = re.sub(r"\b([01]?\d|2[0-3]):([0-5]\d)\b(?!\s*[APap]\.?[Mm])", clock, text)
    text = re.sub(r"#(\d+)", r"number \1,", text)
    return re.sub(r"\s+([.,])", r"\1", text).strip()


def speak_as(label, text, fallback=None, telugu_text=None):
    """Speak `text` in `label`'s voice, sentence by sentence: sentence 2 is prepared while sentence 1 plays.
    `fallback(text)` (the plain Windows voice) is used only for a part that no voice engine could do."""
    text = clean_for_speech(say_naturally(text))
    if not text:
        return
    SPOKEN.append((time.time(), text))
    te = LANG.startswith("te") or bool(telugu_text)
    if FAST and not te:
        with _PLAY_LOCK:
            _STOP.clear()
            try:
                _sapi_speak(label, text[:400])
            except Exception as e:
                _warn(f"Windows voice failed ({e})")
                if fallback:
                    fallback(text)
        return
    chunks = split_sentences(telugu_text if telugu_text else text, min_len=16)
    q = queue.Queue(maxsize=3)
    prewarm()

    def producer():
        for i, c in enumerate(chunks):
            if _STOP.is_set():
                break
            try:
                say, is_te = c, False
                if telugu_text:
                    is_te = True                  # already Telugu (everyday English words kept), no second translation
                elif te:
                    tt = to_telugu(c)
                    if tt:
                        say, is_te = tt, True      # else: the English line is read by the English voice
                q.put((c, _synth_cached(say, label, telugu=is_te)))
            except Exception as e:
                _warn(f"voice failed ({type(e).__name__}: {e}). Using the plain Windows voice. "
                      "Check your internet / VPN.")
                q.put((text if telugu_text else " ".join(chunks[i:]), None))   # the rest goes to the fallback voice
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
                    _play_audio(path)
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


SPEAK_SHORT = int(os.environ.get("AVENGERS_SPEAK_MAX", "170"))   # a longer answer is summarised for the ears; the full text stays on screen


def brief(text, limit=None):
    """The first sentence or two of a text, cut at a sentence end, at most `limit` characters (what is safe to read out loud)."""
    limit = limit or SPEAK_SHORT
    t = re.sub(r"^\W*(?:sure|certainly|of course|okay|ok|absolutely|great|alright)\b[!.,]*\s*", "", clean_for_speech(text), flags=re.I)
    if len(t) <= limit:
        return t
    out = ""
    for part in re.split(r"(?<=[.!?])\s+", t):
        if out and len(out) + len(part) + 1 > limit:
            if len(out) < 40:                 # too short to be useful: take on from the next sentence and cut below
                out = out + " " + part
            break
        out = (out + " " + part).strip()
        if len(out) >= limit * 0.6:
            break
    if len(out) > limit:
        out = out[:limit].rsplit(" ", 1)[0].rstrip(",;:- ") + "."
    return out


def _speak_ai_on():
    """Does the hero use the model to put what happened into his own words? That is one more model call before he can speak.
    AVENGERS_SPEAK_AI=1 always, 0 never. Default (auto): only when a small fast model is set (AVENGERS_FAST_MODEL), because with only the big
    model that extra call can add 5 to 20 seconds. Without it he says a short ready-made line built from what really happened."""
    v = os.environ.get("AVENGERS_SPEAK_AI", "auto").strip().lower()
    if v in ("0", "off", "no"):
        return False
    if v in ("1", "on", "yes"):
        return True
    return bool(os.environ.get("AVENGERS_FAST_MODEL", "").strip())


def short_spoken(label, user_text, reply, ok, call_model):
    """What the hero SAYS for a long answer: 'Yes boss, ... <the result in one simple sentence>. Details are on your screen.'
    Short answers are read as they are. The model writes the summary; if it is slow or off-topic, the first sentence is used."""
    clean = clean_for_speech(reply)
    if len(clean) <= SPEAK_SHORT:
        return clean
    tail = " The full answer is on your screen."
    fallback = ("Yes boss, done. " if ok else "Sorry boss, that did not work. ") + brief(clean, SPEAK_SHORT - 30) + tail
    if not _speak_ai_on():
        return fallback
    sysmsg = (f"You are {NAMES.get(label, NAMES['CHAT'])}. You are talking OUT LOUD to your boss. "
              + ("It worked, so start with 'Yes boss'. " if ok else "It did not work, so start with 'Sorry boss'. ")
              + "Then say the main result in ONE simple short sentence (under 25 words), using only facts from the text. "
              "No lists, no markdown, no emojis. Do not read the whole text. Do not add a question.")
    msg = [{"role": "system", "content": sysmsg},
           {"role": "user", "content": f"Boss asked: {user_text}\nText: {clean[:1500]}"}]
    out = " ".join(_ask_model(call_model, msg).replace("*", "").replace("#", "").split())
    if not out or len(out) > SPEAK_SHORT + 60 or not relates_to(out, clean):
        return fallback
    return out + tail


def persona_line(label, user_text, result, ok, call_model, acked=False, tools=()):
    """What the hero SAYS to you: made live by the model from what really happened, then a follow-up question."""
    result = brief(result)
    fallback = (f"{HELLO.get(label, 'Hi boss.')} " if not acked else "") + (result if ok else "That did not work. " + result)
    fallback = fallback.strip() + " " + ASK.get(label, "What next?")
    if not _speak_ai_on():
        return fallback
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
