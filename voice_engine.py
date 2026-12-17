"""Phase 10: the always-on ears of AVENGERS.

Before: every phrase opened the microphone, recorded, closed it, transcribed, spoke, waited 0.9 s, opened it again.
Now:    ONE microphone stream stays open the whole time. Speech is cut into phrases while the heroes are thinking,
        so nothing you say between two answers is lost, and the next phrase is ready the moment you stop talking.

  mic stream -> Endpointer (adaptive noise floor, adaptive end-of-speech) -> utterance queue -> Transcriber
  Transcriber: offline Whisper. English mode = 'base.en'. Telugu mode = multilingual 'small' that first decides
               between Telugu and English for each phrase, because Tenglish people switch in the middle of a sentence.
  Half duplex until the echo canceller has learned the room: while a hero speaks the ears are muted.
  Phase 11 full duplex: the sound a hero plays is also fed to an echo canceller (EchoCanceller below), which subtracts it
  from the microphone. Once it has learned your room (about 8 dB, 1-2 s of speech) you can talk over a hero: he stops at
  once and your sentence is heard. Without a reference (other players) or before it has learned, nothing changes.
  Barge-in on raw loudness (best with headphones): AVENGERS_BARGE_IN=1.   Turn the canceller off: AVENGERS_AEC=0.

Everything that is not the microphone or the Whisper model is plain logic and is unit-tested without any hardware."""
import collections
import os
import queue
import threading
import time

RATE = 16000
BLOCK_SECONDS = 0.04            # 640 samples: fine enough to catch the start of a word
BLOCK = int(RATE * BLOCK_SECONDS)


def _rms(block):
    import numpy as np
    return float(np.sqrt(np.mean(np.square(block)))) if len(block) else 0.0


# Phase 72: set by the lab to a function that says "a yes/no question is waiting". While it is true, a short answer is cut after a
# very short pause and read with the quick English-only path (no language detection, no beam search).
ANSWER_PENDING = None
ANSWER_SILENCE = float(os.environ.get("AVENGERS_ANSWER_SILENCE", "0.28"))
ANSWER_MAX_SECONDS = 2.5


def answer_pending():
    try:
        return bool(ANSWER_PENDING and ANSWER_PENDING())
    except Exception:
        return False


# ============================================================== end-of-speech detection (pure logic)
class Endpointer:
    """Feed 40 ms blocks. Returns None, ("start",), ("drop",) or ("utt", audio)."""

    def __init__(self, floor=0.004, min_thr=0.012, mult=4.0, onset_blocks=2, preroll=0.35, min_speech=0.25,
                 max_seconds=20.0):
        self.floor, self.min_thr, self.mult = floor, min_thr, mult
        self.onset_blocks = onset_blocks
        self.min_speech, self.max_seconds = min_speech, max_seconds
        self._pre = collections.deque(maxlen=max(1, int(preroll / BLOCK_SECONDS)))
        self.reset()

    def reset(self):
        self._pre.clear()
        self.speaking = False
        self._chunks, self._loud, self._silent, self._above, self._pauses = [], 0, 0, 0, 0

    @property
    def threshold(self):
        return max(self.min_thr, self.floor * self.mult)

    def calibrate(self, blocks):
        """Learn the room noise from a moment of quiet (the first second after start)."""
        import numpy as np
        levels = [_rms(b) for b in blocks]
        if levels:
            self.floor = min(0.03, max(0.0005, float(np.median(levels))))

    @staticmethod
    def end_silence(speech_seconds):
        """Short phrases ('Hey Avengers') end quickly; long sentences may contain a thinking pause."""
        return min(0.8, 0.42 + 0.07 * speech_seconds)

    def feed(self, block):
        level = _rms(block)
        thr = self.threshold
        if not self.speaking:
            if level < thr * 0.8:   # only quiet blocks teach the noise floor, so speech never raises it
                self.floor = 0.97 * self.floor + 0.03 * max(level, 0.0005)
            self._pre.append(block)
            self._above = self._above + 1 if level > thr else 0
            if self._above >= self.onset_blocks:
                self.speaking = True
                self._chunks = list(self._pre)
                self._loud, self._silent = self._above, 0
                return ("start",)
            return None
        self._chunks.append(block)
        if level > thr * 0.7:       # hysteresis: a word's quiet tail still counts as speech
            self._loud += 1
            self._silent = 0
        else:
            self._silent += 1
            self._pauses += 1
        speech_s = self._loud * BLOCK_SECONDS
        total_s = len(self._chunks) * BLOCK_SECONDS
        need = self.end_silence(speech_s)
        if self._silent * BLOCK_SECONDS >= ANSWER_SILENCE and speech_s <= 1.6 and need > ANSWER_SILENCE and answer_pending():
            need = ANSWER_SILENCE    # a yes / no is short: do not wait for a thinking pause
        if self._silent * BLOCK_SECONDS >= need or total_s >= self.max_seconds:
            import numpy as np
            chunks = self._chunks
            ok = speech_s >= self.min_speech
            if total_s >= self.max_seconds and self._pauses == 0:
                # "speech" that never paused is a fan, music or a TV: raise the floor so it stops counting as speech
                self.floor = min(0.05, max(self.floor, 0.35 * _rms(np.concatenate(chunks))))
                ok = False
            self.reset()
            return ("utt", np.concatenate(chunks)) if ok else ("drop",)
        return None


# ============================================================== speech to text
NOISE_TEXT = {"", "you", "thank you", "thanks", "thanks for watching", "bye", "okay", "ok", "hmm", "uh", "um", "mm",
              "ధన్యవాదాలు", "థాంక్యూ", "ఉమ్", "హ్మ్"}


class Result:
    def __init__(self, text="", lang="", seconds=0.0):
        self.text, self.lang, self.seconds = text, lang, seconds

    def __repr__(self):
        return f"Result({self.text!r}, {self.lang}, {self.seconds:.2f}s)"


class Transcriber:
    """Offline Whisper. mode: 'en' (English only), 'te' (Telugu), 'auto' (per phrase: Telugu or English)."""

    def __init__(self, model_name):
        self.model_name = model_name
        self._model = None
        self._lock = threading.Lock()

    def load(self):
        with self._lock:
            if self._model is None:
                try:
                    from faster_whisper import WhisperModel
                except ImportError:
                    raise RuntimeError("Voice packages missing. Run:  pip install faster-whisper sounddevice numpy")
                opts = {"device": "cpu", "compute_type": "int8", "cpu_threads": min(8, os.cpu_count() or 4)}
                print(f"  Loading speech model '{self.model_name}' (first run downloads it once)...")
                try:   # already downloaded: straight from disk, no internet check
                    self._model = WhisperModel(self.model_name, local_files_only=True, **opts)
                except Exception:
                    self._model = WhisperModel(self.model_name, **opts)
        return self._model

    def detect(self, audio):
        """'te' or 'en' for this phrase (only these two are allowed: Tenglish is never Hindi or Tamil)."""
        try:
            res = self.load().detect_language(audio)
            probs = dict(res[2]) if len(res) > 2 and res[2] else {res[0]: res[1]}
        except Exception:
            return "te"
        p_te, p_en = probs.get("te", 0.0), probs.get("en", 0.0)
        bias = float(os.environ.get("AVENGERS_TELUGU_BIAS", "0.5"))   # lower = switch to English more easily
        return "te" if p_te >= bias * p_en and p_te > 0.15 else "en"

    def transcribe(self, audio, mode="auto"):
        from team import telugu as te
        import avengers_core as core
        t0 = time.time()
        quick = len(audio) / RATE <= ANSWER_MAX_SECONDS and answer_pending()   # Phase 72: a yes / no answer
        lang = "en" if quick else (self.detect(audio) if mode == "auto" else mode)
        prompt = "yes, no, approve, deny, stop, cancel" if quick else (te.TE_PROMPT if lang == "te" else core.WHISPER_HINT)
        use_vad = os.environ.get("AVENGERS_VAD", "1") != "0" and not quick
        beam = 1 if quick else int(os.environ.get("AVENGERS_STT_BEAM", "4"))
        kw = dict(language=lang, beam_size=beam, condition_on_previous_text=False, initial_prompt=prompt, temperature=0.0)
        try:
            segs, _ = self.load().transcribe(audio, vad_filter=use_vad, vad_parameters={"min_silence_duration_ms": 300}, **kw)
            segs = list(segs)
        except Exception:   # onnxruntime missing or VAD failed: decode without it
            segs, _ = self.load().transcribe(audio, vad_filter=False, **kw)
            segs = list(segs)
        parts = []
        for s in segs:
            if getattr(s, "no_speech_prob", 0) > 0.6 and getattr(s, "avg_logprob", 0) < -0.7:
                continue        # probably noise
            if getattr(s, "compression_ratio", 0) > 2.4:
                continue        # repeated-word hallucination
            parts.append(s.text.strip())
        text = " ".join(parts).strip()
        if text.lower().strip(" .!?,") in NOISE_TEXT:
            text = ""
        return Result(text, lang, time.time() - t0)


STT_AUTO = Transcriber(os.environ.get("AVENGERS_STT_MODEL", "small"))   # multilingual: Telugu + English


# ============================================================== echo cancellation (pure numpy)
class EchoCanceller:
    """Partitioned-block frequency-domain adaptive filter (the classic PBFDAF used in speakerphones).

    It learns how the speaker sound (reference) reaches the microphone and subtracts that prediction, so a hero can keep
    talking while your own voice still comes through.  Blocks are BLOCK samples (40 ms) at 16 kHz; `partitions` blocks of
    history are modelled (default 12 = 480 ms: output latency + room).  Pure numpy, no hardware.

    process(mic, ref) -> cleaned block.  Adaptation is frozen when the mic is much louder than the predicted echo
    (you are talking over the hero, 'double talk') so your voice is not learned as echo."""

    def __init__(self, block=BLOCK, partitions=12, mu=0.6):
        import numpy as np
        self.np = np
        self.B, self.P, self.mu = block, partitions, mu
        n = 2 * block
        self.W = np.zeros((partitions, n // 2 + 1), dtype=np.complex64)
        self.X = np.zeros((partitions, n // 2 + 1), dtype=np.complex64)
        self.xbuf = np.zeros(n, dtype=np.float32)
        self.pow = np.full(n // 2 + 1, 1e-3, dtype=np.float32)
        self.erle = 0.0                  # smoothed echo reduction in dB (how well the filter has learned the room)
        self._pm, self._pe = 1e-8, 1e-8
        self._base = None                # slow baseline of the residual while only the hero is talking
        self._coup = None                # slow baseline of mic power / reference power while only the hero is talking
        self._hang = 0                   # blocks still frozen after double talk was last seen
        self._conv, self._bad = False, 0 # latched 'the filter knows this room' + how long it has looked wrong
        self.frozen = 0                  # blocks skipped because of double talk (for tests / status)

    def reset(self):
        self.W[:] = 0
        self.X[:] = 0
        self.xbuf[:] = 0
        self.erle, self._pm, self._pe, self._base, self._coup, self._hang = 0.0, 1e-8, 1e-8, None, None, 0
        self._conv, self._bad = False, 0

    def process(self, mic, ref):
        np, B = self.np, self.B
        mic = np.asarray(mic, dtype=np.float32)
        ref = np.asarray(ref, dtype=np.float32)
        if len(ref) != B:
            ref = np.pad(ref[:B], (0, max(0, B - len(ref))))
        self.xbuf = np.concatenate([self.xbuf[B:], ref])
        Xn = np.fft.rfft(self.xbuf).astype(np.complex64)
        self.X = np.roll(self.X, 1, axis=0)
        self.X[0] = Xn
        y = np.fft.irfft((self.W * self.X).sum(axis=0))[B:].astype(np.float32)
        e = mic - y
        ref_pow = float(np.mean(ref * ref))
        mic_pow, e_pow, y_pow = float(np.mean(mic * mic)), float(np.mean(e * e)), float(np.mean(y * y))
        self.pow = 0.9 * self.pow + 0.1 * (np.abs(Xn) ** 2).astype(np.float32)
        if ref_pow < 1e-7:
            return e                      # nothing is playing: nothing to learn
        # echo return loss tracking
        self._pm = 0.9 * self._pm + 0.1 * mic_pow
        self._pe = 0.9 * self._pe + 0.1 * e_pow
        self.erle = 10.0 * float(np.log10((self._pm + 1e-9) / (self._pe + 1e-9)))
        # double talk: once the filter has some skill, a residual that suddenly jumps far above its own baseline is YOUR
        # voice (or the room changed). Do not learn from it, and do not let it move the baseline.
        if self._base is None:
            self._base = e_pow
        ratio = mic_pow / (ref_pow + 1e-9)
        if self._coup is None:
            self._coup = ratio
        if self.erle > 8.0:
            self._conv, self._bad = True, 0
        elif self._conv and self._hang == 0:
            self._bad = self._bad + 1 if self.erle < 3.0 else 0
            if self._bad > 75:            # 3 s of no echo reduction outside double talk: the room or the device changed
                self._conv, self._bad, self._base = False, 0, None
        conv = self._conv
        talk = conv and e_pow > 3.0 * self._base + 1e-6
        if talk:
            self._hang = 8                # 320 ms of caution after the last sign of your voice
        if self._hang > 0:
            self._hang -= 1
            self.frozen += 1
            return e
        self._base = (0.98 * self._base + 0.02 * e_pow) if conv else max(e_pow, 1e-9)
        self._coup = 0.98 * self._coup + 0.02 * ratio
        E = np.fft.rfft(np.concatenate([np.zeros(B, dtype=np.float32), e])).astype(np.complex64)
        denom = self.P * self.pow + 1e-4
        G = np.conj(self.X) * E / denom
        g = np.fft.irfft(G, axis=1)
        g[:, B:] = 0                      # gradient constraint: keeps each partition a true B-sample filter
        self.W += (self.mu if self._conv else min(1.0, self.mu * 1.7)) * np.fft.rfft(g, axis=1).astype(np.complex64)
        return e


# ============================================================== the always-open microphone
class Ears:
    """Keeps the microphone open and hands every finished phrase to on_utterance(audio) on a worker thread.
    on_state(name): 'loading', 'listening', 'hearing', 'muted', 'mic lost'."""

    def __init__(self, on_utterance, on_state=None, barge_in=None, on_barge=None, source=None):
        self.on_utterance, self.on_state, self.on_barge = on_utterance, on_state, on_barge
        self.barge_in = (os.environ.get("AVENGERS_BARGE_IN", "0") == "1") if barge_in is None else barge_in
        self.source = source             # tests pass an iterator of blocks instead of a real microphone
        self.ep = Endpointer()
        self._blocks = queue.Queue(maxsize=400)
        self._utts = queue.Queue()
        self._run = threading.Event()
        self._muted_until = 0.0
        self._speaking = False
        self._barge_loud = 0
        self.state = "stopped"
        self._threads = []
        # phase 11: echo canceller + the reference (what the speakers are playing, at 16 kHz, consumed one mic block at a time)
        self.aec_on = os.environ.get("AVENGERS_AEC", "1") != "0"
        self.aec = EchoCanceller() if self.aec_on else None
        self._ref, self._ref_pos, self._tail = None, 0, 0
        self._ref_lock = threading.Lock()
        self._res_base = 0.0
        self.aec_barges = 0
        self._barged = False
        # talk-over that works before (or without) a trained canceller: how loud the hero normally is in YOUR mic
        self.talkover = os.environ.get("AVENGERS_TALKOVER", "1") != "0"
        self._refs = collections.deque(maxlen=15)                       # speaker loudness, last 0.6 s (covers the delay)
        self._hist = collections.deque(maxlen=int(0.8 / BLOCK_SECONDS))  # so the start of your sentence is not lost
        self._leak, self._learned, self._over, self._ref_seen, self._now_ref = 0.0, 0, 0, False, None

    # ---- control
    def start(self):
        if self._run.is_set():
            return
        self._run.set()
        self._threads = [threading.Thread(target=self._listen_loop, daemon=True),
                         threading.Thread(target=self._worker_loop, daemon=True)]
        if self.source is None:
            self._threads.append(threading.Thread(target=self._mic_loop, daemon=True))
        for t in self._threads:
            t.start()

    def stop(self):
        self._run.clear()
        self._utts.put(None)

    def mute(self):
        """A hero is speaking. Nothing is heard until unmute()."""
        self._speaking = True
        self._barged = False
        self._barge_loud = 0
        self._over = 0
        if not (self.ep.speaking and self.ep._loud * BLOCK_SECONDS >= 0.4):   # keep a sentence you already started
            self.ep.reset()
        self._set("muted")

    def unmute(self, tail=0.35):
        """Hero finished. A short tail is still ignored so the end of the speaker sound is not heard."""
        if self._barged:                  # you talked over the hero: what you are saying right now must not be thrown away
            self._barged = False
            self._speaking = False
            return
        self._speaking = False
        self._muted_until = time.time() + tail
        self.ep.reset()
        self._drain()

    def feed_reference(self, audio, rate):
        """A hero starts playing `audio` (mono float samples at `rate`). Called right before the sound goes out."""
        try:
            import numpy as np
            a = np.asarray(audio, dtype=np.float32).reshape(-1)
            if rate != RATE and len(a):
                n = int(len(a) * RATE / rate)
                a = np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a).astype(np.float32)
            with self._ref_lock:
                self._ref, self._ref_pos = a, 0
                self._ref_seen = True
        except Exception:
            pass

    def end_reference(self):
        """Playback stopped or finished: the canceller keeps running for 0.5 s for the tail of the echo."""
        with self._ref_lock:
            self._ref = None

    def _ref_block(self):
        """The next 40 ms of what the speakers are playing, or None when nothing is playing and the echo tail is over."""
        import numpy as np
        with self._ref_lock:
            if self._ref is not None:
                seg = self._ref[self._ref_pos:self._ref_pos + BLOCK]
                self._ref_pos += BLOCK
                if self._ref_pos >= len(self._ref):
                    self._ref = None
                self._tail = 14                      # ~0.56 s of room echo after the last reference sample
                return np.pad(seg, (0, BLOCK - len(seg))) if len(seg) < BLOCK else seg
            if self._tail > 0:
                self._tail -= 1
                return np.zeros(BLOCK, dtype=np.float32)
        return None

    def _clean(self, block):
        """Mic block -> mic block with the hero's own voice subtracted (unchanged when nothing is playing)."""
        if len(block) != BLOCK:
            return block
        ref = self._now_ref = self._ref_block()
        if ref is None or not self.aec_on:
            return block
        try:
            return self.aec.process(block, ref)
        except Exception:
            self.aec_on = False                      # a canceller that breaks must never break the ears
            return block

    def aec_ready(self):
        # latched on purpose: the smoothed ERLE number drops while YOU talk, which is exactly when this must stay on
        return bool(self.aec_on and self.aec is not None and self.aec._conv)

    def _aec_barge(self, raw, clean):
        """True when YOU are talking over a hero: the cleaned signal rises clearly above the leftover-echo baseline."""
        level = _rms(clean)
        thr = max(float(os.environ.get("AVENGERS_AEC_BARGE_LEVEL", "0.02")), self.ep.floor * 6)
        rise = level > max(thr, 2.5 * self._res_base)
        if not rise:
            self._res_base = 0.95 * self._res_base + 0.05 * level
        self._barge_loud = self._barge_loud + 1 if rise else 0
        return self._barge_loud * BLOCK_SECONDS >= 0.32

    def _level_barge(self, raw):
        """You are louder than the hero normally sounds in your mic. Learns that level from the first second of playback."""
        level = _rms(raw)
        thr = max(float(os.environ.get("AVENGERS_TALKOVER_LEVEL", "0.025")), self.ep.floor * 6)
        if self._now_ref is None:      # nothing is playing (the voice is still being prepared): plain speech detection
            self._refs.clear()
            rise = self._ref_seen and level > thr     # only if we can tell when the speakers are playing
        else:
            self._refs.append(_rms(self._now_ref))
            loud = max(self._refs)
            thr = max(thr, float(os.environ.get("AVENGERS_TALKOVER_RATIO", "2.0")) * self._leak * loud)
            rise = self._learned >= 25 and level > thr
            if not rise and loud > 0.01:
                self._leak = max(level / loud, self._leak * 0.995)
                self._learned += 1
        self._over = self._over + 1 if rise else max(0, self._over - 1)
        return self._over * BLOCK_SECONDS >= 0.28

    def _take_over(self, chunks):
        """Stop the hero and carry on recording what you are saying."""
        self._over = self._barge_loud = 0
        self._barged, self._speaking = True, False
        if self.on_barge:
            self.on_barge()
        self.ep.speaking, self.ep._chunks = True, chunks
        self.ep._loud, self.ep._silent = max(self.ep.onset_blocks, self.ep._loud), 0
        self._set("hearing")

    def _drain(self):
        try:
            while True:
                self._blocks.get_nowait()
        except queue.Empty:
            pass

    def _set(self, state):
        if state != self.state:
            self.state = state
            if self.on_state:
                try:
                    self.on_state(state)
                except Exception:
                    pass

    # ---- audio in
    def _mic_loop(self):
        while self._run.is_set():
            try:
                import sounddevice as sd
            except Exception as e:   # not installed, or its sound driver (PortAudio) cannot load
                self._set("mic lost")
                print(f"  Microphone library could not load ({type(e).__name__}: {e}). "
                      "Run:  pip install --force-reinstall sounddevice")
                return
            dev = os.environ.get("AVENGERS_MIC")
            try:
                dev = int(dev) if dev and dev.isdigit() else dev
                with sd.InputStream(samplerate=RATE, channels=1, dtype="float32", blocksize=BLOCK, device=dev or None,
                                    callback=self._callback):
                    while self._run.is_set():
                        time.sleep(0.2)
            except Exception as e:
                self._set("mic lost")
                print(f"  Microphone problem ({type(e).__name__}: {e}). Trying again in 3 seconds.")
                time.sleep(3)

    def _callback(self, indata, frames, t, status):
        try:
            self._blocks.put_nowait(indata[:, 0].copy())
        except queue.Full:
            pass

    def _blocks_iter(self):
        if self.source is not None:
            yield from self.source
            return
        while self._run.is_set():
            try:
                yield self._blocks.get(timeout=0.3)
            except queue.Empty:
                continue

    # ---- phrase detection
    def _listen_loop(self):
        self._set("listening")
        barge_thr = float(os.environ.get("AVENGERS_BARGE_LEVEL", "0.09"))
        first = []
        for block in self._blocks_iter():
            if not self._run.is_set():
                break
            if len(first) < 20:     # the first 0.8 s: learn how noisy the room is before listening for speech
                first.append(block)
                if len(first) == 20:
                    self.ep.calibrate(first)
                continue
            raw = block
            block = self._clean(raw)               # hero's own sound removed (when a reference is playing)
            self._hist.append(block)
            if self._speaking:
                if self.ep.speaking:                      # you were already talking when he started: he yields
                    self.ep._chunks.append(block)
                    self._take_over(self.ep._chunks)
                elif self.aec_ready() and self._aec_barge(raw, block):
                    self.aec_barges += 1
                    self._take_over(list(self._hist))
                elif self.barge_in and not self.aec_ready():
                    self._barge_loud = self._barge_loud + 1 if _rms(block) > max(barge_thr, self.ep.floor * 8) else 0
                    if self._barge_loud * BLOCK_SECONDS >= 0.4:   # real speech over the hero, not a click
                        self._take_over(list(self._hist))
                elif self.talkover and not self.aec_ready() and self._level_barge(raw):
                    self._take_over(list(self._hist))
                continue
            if time.time() < self._muted_until:
                continue
            ev = self.ep.feed(block)
            if ev is None:
                continue
            if ev[0] == "start":
                self._set("hearing")
            elif ev[0] == "drop":
                self._set("listening")
            elif ev[0] == "utt":
                self._set("listening")
                self._utts.put(ev[1])
        self._utts.put(None)

    def _worker_loop(self):
        while True:
            audio = self._utts.get()
            if audio is None:
                return
            try:
                self.on_utterance(audio)
            except Exception as e:
                print(f"ERROR: {type(e).__name__}: {e}")
