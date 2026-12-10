"""Phase 10: the always-on ears of AVENGERS.

Before: every phrase opened the microphone, recorded, closed it, transcribed, spoke, waited 0.9 s, opened it again.
Now:    ONE microphone stream stays open the whole time. Speech is cut into phrases while the heroes are thinking,
        so nothing you say between two answers is lost, and the next phrase is ready the moment you stop talking.

  mic stream -> Endpointer (adaptive noise floor, adaptive end-of-speech) -> utterance queue -> Transcriber
  Transcriber: offline Whisper. English mode = 'base.en'. Telugu mode = multilingual 'small' that first decides
               between Telugu and English for each phrase, because Tenglish people switch in the middle of a sentence.
  Half duplex: while a hero speaks the ears are muted (nothing the speakers say is ever heard back).
  Barge-in (optional, best with headphones): talk over a hero and he stops at once.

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
        if self._silent * BLOCK_SECONDS >= self.end_silence(speech_s) or total_s >= self.max_seconds:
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
        lang = self.detect(audio) if mode == "auto" else mode
        prompt = te.TE_PROMPT if lang == "te" else core.WHISPER_HINT
        use_vad = os.environ.get("AVENGERS_VAD", "1") != "0"
        kw = dict(language=lang, beam_size=1, condition_on_previous_text=False, initial_prompt=prompt, temperature=0.0)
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
        self._barge_loud = 0
        self.ep.reset()
        self._set("muted")

    def unmute(self, tail=0.6):
        """Hero finished. A short tail is still ignored so the end of the speaker sound is not heard."""
        self._speaking = False
        self._muted_until = time.time() + tail
        self.ep.reset()
        self._drain()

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
            if self._speaking:
                if self.barge_in:
                    self._barge_loud = self._barge_loud + 1 if _rms(block) > max(barge_thr, self.ep.floor * 8) else 0
                    self.ep._pre.append(block)
                    if self._barge_loud * BLOCK_SECONDS >= 0.4:   # real speech over the hero, not a click
                        self._barge_loud = 0
                        if self.on_barge:
                            self.on_barge()
                        self._speaking = False
                        self.ep.speaking, self.ep._chunks = True, list(self.ep._pre)
                        self.ep._loud, self.ep._silent = self.ep.onset_blocks, 0
                        self._set("hearing")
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
