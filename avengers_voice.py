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
# A hero is spoken in the CLONED voice as soon as its sample file exists (see CLONE_REFS below); until then it keeps
# its normal edge-tts voice, so you can add the voices one at a time. Samples: <PREFIX>_VOICE_final.wav (English),
# <PREFIX>_TE_REF.wav + <PREFIX>_TE_REF.txt (Telugu). Make them with:  python prepare_voice.py <hero> <recording>
PROFILES = {
    "IRON_MAN":    ("clone:iron_man",          "te-IN-MohanNeural",  "+0Hz",   "+8%"),   # cloned from IRONMAN_VOICE_final.wav (XTTS-v2); falls back to Guy
    "CAPTAIN":     ("en-US-ChristopherNeural", "te-IN-MohanNeural",  "-4Hz",   "+0%"),
    "SPIDER_MAN":  ("en-US-AndrewNeural",      "te-IN-MohanNeural",  "+8Hz",   "+10%"),
    "HULK":        ("en-GB-RyanNeural",        "te-IN-MohanNeural",  "-40Hz",  "-15%"),
    "BLACK_WIDOW": ("en-US-AriaNeural",        "te-IN-ShrutiNeural", "-2Hz",   "+3%"),
    "CHAT":        ("en-IN-PrabhatNeural",     "te-IN-MohanNeural",  "+0Hz",   "+0%"),
}
_EN_EDGE = dict(PROFILES)    # untouched copy: the edge-tts voice each hero falls back to

import queue
import re
import sys
import threading

# Telugu mode. Microsoft Edge has only TWO Telugu voices (Mohan = male, Shruti = female), so each hero gets a
# different pitch / speed on top of them. (Real Telugu-dub actors' voices cannot be copied with a free engine.)
#   label -> (voice, pitch, rate)
TE_PROFILES = {
    "IRON_MAN":    ("clone-te:iron_man",  "+0Hz",   "+0%"),    # YOUR recorded voice via IndicF5; falls back to Mohan
    "CAPTAIN":     ("te-IN-MohanNeural",  "-6Hz",   "-2%"),    # deep, calm
    "SPIDER_MAN":  ("te-IN-MohanNeural",  "+16Hz",  "+16%"),   # young, fast
    "HULK":        ("te-IN-MohanNeural",  "-40Hz",  "-18%"),   # very deep, slow
    "BLACK_WIDOW": ("te-IN-ShrutiNeural", "-4Hz",   "+4%"),    # cool, steady
    "CHAT":        ("te-IN-ShrutiNeural", "+6Hz",   "+0%"),    # the Core assistant
}
_TE_EDGE = dict(TE_PROFILES)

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


# ------------------------------------------------------------------ cloned voice (XTTS-v2, runs on this PC)
# A profile whose voice is "clone:<name>" is spoken by XTTS in the voice of the sample in CLONE_REFS.
# Personal use only: do not publish the sample or audio made from it if it is a real actor's voice.
CLONE_PREFIX = "clone:"
_HERE = os.path.dirname(os.path.abspath(__file__))
# hero key -> (file prefix, XTTS speed). Speed gives each hero a different pace; 1.0 = the sample's own pace.
HEROES = {"iron_man": ("IRONMAN", 1.0), "captain": ("CAPTAIN", 0.95), "spider_man": ("SPIDERMAN", 1.08),
          "hulk": ("HULK", 0.85), "black_widow": ("BLACKWIDOW", 1.0)}
_LABEL = {"iron_man": "IRON_MAN", "captain": "CAPTAIN", "spider_man": "SPIDER_MAN", "hulk": "HULK", "black_widow": "BLACK_WIDOW"}
CLONE_REFS = {k: os.path.join(_HERE, f"{v[0]}_VOICE_final.wav") for k, v in HEROES.items()}
CLONE_SPEED = {k: v[1] for k, v in HEROES.items()}
CLONE_TEMPERATURE = 0.55   # lower = steadier and closer to the sample (but flatter); higher = livelier but less consistent
CLONE_MIN_CHUNK = 45       # merge short sentences into chunks of at least this many characters: XTTS is weakest on tiny lines
_GEN_KW_OK = [True]
CLONE_FALLBACK = ("en-US-GuyNeural", "+0Hz", "+8%")     # used if the clone cannot run (Iron Man)
def _enable_clones():
    """Point each hero at its cloned voice if its sample files exist (call again after adding a sample)."""
    for key, label in _LABEL.items():
        if os.path.exists(CLONE_REFS[key]):
            _, te_v, pitch, rate = _EN_EDGE[label]
            PROFILES[label] = (CLONE_PREFIX + key, te_v, pitch, rate)
        wav, txt = TE_CLONE_REFS[key]
        if os.path.exists(wav) and os.path.exists(txt):
            _, p, r = _TE_EDGE[label]
            TE_PROFILES[label] = (TE_CLONE_PREFIX + key, p, r)


_XTTS = None
_XTTS_LOCK = threading.Lock()
_REF_CACHE = {}
_CLONE_BROKEN = [False]


def _clone_ref(name):
    """XTTS reads wav most reliably: convert the sample once (mono, 22.05 kHz, max 30 s) and keep it next to it."""
    if name in _REF_CACHE:
        return _REF_CACHE[name]
    src = CLONE_REFS[name]
    if not os.path.exists(src):
        raise FileNotFoundError(f"voice sample not found: {src}")
    wav = os.path.splitext(src)[0] + "_ref.wav"
    if not os.path.exists(wav) or os.path.getmtime(wav) < os.path.getmtime(src):
        try:
            import librosa
            import soundfile
            y, sr = librosa.load(src, sr=22050, mono=True, duration=30)
            soundfile.write(wav, y, sr)
        except Exception as e:
            _warn(f"could not convert the voice sample to wav ({type(e).__name__}); using the original file")
            wav = src
    _REF_CACHE[name] = wav
    return wav


def _patch_torchaudio_load():
    """torchaudio >= 2.9 reads audio through torchcodec, which needs FFmpeg DLLs that are easy to get wrong on Windows.
    Our voice sample is a plain wav, so read it with soundfile instead (the original loader stays as the backup)."""
    import soundfile
    import torch
    import torchaudio
    orig = torchaudio.load
    if getattr(orig, "_av_patched", False):
        return

    def load(path, *args, **kwargs):
        try:
            data, sr = soundfile.read(str(path), dtype="float32", always_2d=True)
            return torch.from_numpy(data.T.copy()), sr
        except Exception:
            return orig(path, *args, **kwargs)
    load._av_patched = True
    torchaudio.load = load


def _load_xtts():
    global _XTTS
    with _XTTS_LOCK:
        if _XTTS is None:
            from TTS.api import TTS
            try:
                _patch_torchaudio_load()
            except Exception as e:
                _warn(f"could not patch torchaudio.load ({type(e).__name__}: {e})")
            tts = TTS("tts_models/multilingual/multi-dataset/xtts_v2")
            try:
                import torch
                if torch.cuda.is_available():
                    tts.to("cuda")
            except Exception:
                pass
            _XTTS = tts
        return _XTTS


def _clone_synth(text, name, path):
    tts = _load_xtts()
    ref = _clone_ref(name)
    with _XTTS_LOCK:                      # XTTS makes one sentence at a time
        if _GEN_KW_OK[0]:
            try:
                tts.tts_to_file(text=text, speaker_wav=ref, language="en", file_path=path, temperature=CLONE_TEMPERATURE,
                                speed=CLONE_SPEED.get(name, 1.0))
                return
            except Exception as e:
                _GEN_KW_OK[0] = False
                _warn(f"temperature option not accepted ({type(e).__name__}); using the default settings")
        tts.tts_to_file(text=text, speaker_wav=ref, language="en", file_path=path)


# ------------------------------------------------------------------ Telugu cloned voice (IndicF5, runs on this PC)
# Reference = a recording of YOUR OWN voice (or someone who agreed to it) + the exact words said in it.
#   IRONMAN_TE_REF.wav   8-10 seconds of clean Telugu speech, one speaker
#   IRONMAN_TE_REF.txt   exactly what is said in that recording (UTF-8 text)
TE_CLONE_PREFIX = "clone-te:"
TE_CLONE_REFS = {k: (os.path.join(_HERE, f"{v[0]}_TE_REF.wav"), os.path.join(_HERE, f"{v[0]}_TE_REF.txt"))
                 for k, v in HEROES.items()}
TE_CLONE_FALLBACK = ("te-IN-MohanNeural", "+6Hz", "+12%")     # used if the Telugu clone cannot run
_INDICF5 = None
_INDICF5_LOCK = threading.Lock()
_TE_BROKEN = [False]
_TE_BAD = set()            # heroes whose Telugu sample is missing/too long (the others keep their cloned voice)
_TE_REF_CACHE = {}
_enable_clones()


def _te_ref(name):
    """Returns (24 kHz mono wav path, transcript) for the Telugu reference, converting the recording once."""
    audio, text_file = TE_CLONE_REFS[name]
    if not os.path.exists(audio):
        raise FileNotFoundError(f"Telugu voice sample not found: {audio}")
    if not os.path.exists(text_file):
        raise FileNotFoundError(f"Telugu sample transcript not found: {text_file}")
    key = (os.path.getmtime(audio), os.path.getmtime(text_file))
    if _TE_REF_CACHE.get(name, (None,))[0] == key:
        return _TE_REF_CACHE[name][1]
    import librosa
    import soundfile
    y, sr = librosa.load(audio, sr=24000, mono=True)
    if len(y) / sr > 12.5:
        raise ValueError("the Telugu sample is longer than 12 seconds; trim it to about 8-10 seconds so it matches the transcript")
    wav = os.path.splitext(audio)[0] + "_ref24.wav"
    soundfile.write(wav, y, sr)
    with open(text_file, "r", encoding="utf-8-sig") as f:
        text = " ".join(f.read().split())
    if not text:
        raise ValueError("the Telugu sample transcript is empty")
    _TE_REF_CACHE[name] = (key, (wav, text))
    return wav, text


def _load_indicf5():
    global _INDICF5
    with _INDICF5_LOCK:
        if _INDICF5 is None:
            from transformers import AutoModel
            _INDICF5 = AutoModel.from_pretrained("ai4bharat/IndicF5", trust_remote_code=True)
        return _INDICF5


def _te_clone_synth(text, name, path):
    import numpy as np
    import soundfile
    model = _load_indicf5()
    ref_wav, ref_text = _te_ref(name)
    with _INDICF5_LOCK:                   # one sentence at a time
        audio = model(text, ref_audio_path=ref_wav, ref_text=ref_text)
    if getattr(audio, "dtype", None) == np.int16:
        audio = audio.astype(np.float32) / 32768.0
    soundfile.write(path, np.array(audio, dtype=np.float32), 24000)


def prewarm_clone():
    """Load the voice model for the current language in the background so the first sentence is not slow."""
    if LANG.startswith("te"):
        if _INDICF5 is None and not _TE_BROKEN[0] and any(p[0].startswith(TE_CLONE_PREFIX) for p in TE_PROFILES.values()):
            threading.Thread(target=lambda: _safe(_load_indicf5), daemon=True).start()
        return
    if _XTTS is None and not _CLONE_BROKEN[0] and any(p[0].startswith(CLONE_PREFIX) for p in PROFILES.values()):
        threading.Thread(target=lambda: _safe(_load_xtts), daemon=True).start()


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
    prewarm_clone()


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
    """Cloned voice (XTTS, wav) or edge-tts (mp3, with one retry). Returns the path, or raises."""
    if voice.startswith(TE_CLONE_PREFIX):
        te_name = voice[len(TE_CLONE_PREFIX):]
        if not _TE_BROKEN[0] and te_name not in _TE_BAD:
            fd, path = tempfile.mkstemp(suffix=".wav")
            os.close(fd)
            try:
                t0 = time.time()
                _te_clone_synth(text, voice[len(TE_CLONE_PREFIX):], path)
                if os.path.getsize(path) > 0:
                    print(f"  [voice] Telugu cloned voice made {len(text)} characters in {time.time() - t0:.1f}s")
                    return path
                raise RuntimeError("empty audio")
            except Exception as e:
                if _INDICF5 is None:
                    _TE_BROKEN[0] = True      # the model itself could not load: stop trying until the app is restarted
                elif isinstance(e, (FileNotFoundError, ValueError)):
                    _TE_BAD.add(te_name)      # this hero's sample is the problem: only this hero falls back
                _warn(f"Telugu cloned voice for {te_name} failed ({type(e).__name__}: {e}); using its normal Telugu voice instead.")
                try:
                    os.remove(path)
                except OSError:
                    pass
        tf = _TE_EDGE.get(_LABEL.get(te_name, ""), TE_CLONE_FALLBACK)
        voice, pitch, rate = TE_CLONE_FALLBACK if tf[0].startswith(TE_CLONE_PREFIX) else tf
    if voice.startswith(CLONE_PREFIX):
        en_name = voice[len(CLONE_PREFIX):]
        if not _CLONE_BROKEN[0]:
            fd, path = tempfile.mkstemp(suffix=".wav")
            os.close(fd)
            try:
                t0 = time.time()
                _clone_synth(text, en_name, path)
                if os.path.getsize(path) > 0:
                    print(f"  [voice] cloned voice made {len(text)} characters in {time.time() - t0:.1f}s")
                    return path
                raise RuntimeError("empty audio")
            except Exception as e:
                if _XTTS is None:         # the model itself could not load: stop trying this session
                    _CLONE_BROKEN[0] = True
                _warn(f"cloned voice for {en_name} failed ({type(e).__name__}: {e}); using its normal voice instead.")
                try:
                    os.remove(path)
                except OSError:
                    pass
        ef = _EN_EDGE.get(_LABEL.get(en_name, ""))
        voice, pitch, rate = CLONE_FALLBACK if (not ef or ef[0].startswith(CLONE_PREFIX)) else (ef[0], ef[2], ef[3])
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
    te = LANG.startswith("te")
    voice, pitch, rate = _profile(label)
    chunks = split_sentences(text, min_len=CLONE_MIN_CHUNK if voice.startswith((CLONE_PREFIX, TE_CLONE_PREFIX)) else 16)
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
