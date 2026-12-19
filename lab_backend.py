"""
AVENGERS Lab backend - everything the old desktop window (avengers_gui.py) did, without Tk.

One process now runs the 3D lab AND the agents. The lab's control panel (right side of the lab window) talks to this class
through the small HTTP API in avengers_lab.py:

  * console       - what the agents print, sorted into chat bubbles (you / hero reply / tool use / ok / failed / plan)
  * jobs          - one worker thread runs requests, /plan, /team ... one at a time, exactly like the old window
  * voice         - always-open mic (talk mode), push-to-talk, Telugu mode, speak-replies toggle
  * approvals     - the computer service's Approve / Reject / Cancel / EMERGENCY STOP, plus its audit history
  * prompts       - "allow this?" and "move to the Recycle Bin?" questions that block the agent until you answer
  * tasks/memory  - the same two side panels

avengers_core.py is not changed. Heavy imports (core, whisper, ...) happen on a background thread, so the lab window opens
instantly; if they fail, the panel shows why instead of the whole lab dying.
"""
import os
import queue
import re
import sys
import threading
import time
import uuid
from types import SimpleNamespace

from team import interrupt

ANSI = re.compile(r"\x1b\[[0-9;]*m")
AWAKE_SECONDS = float(os.environ.get("AVENGERS_AWAKE", "180"))  # after an answer you can keep talking without saying "Hey Avengers"
LABELS = ("IRON_MAN", "CAPTAIN", "SPIDER_MAN", "HULK", "BLACK_WIDOW", "CHAT")
CONSOLE_LEN = 400      # chat rows kept
ROW_MAX = 4000         # characters kept per row
PROMPT_TIMEOUT = 600   # an unanswered permission question is DENIED after this many seconds
BY = "user:lab"        # who the computer service's audit trail names for decisions made in this panel
TOGGLES = ("voice", "talk", "telugu", "autorun")


def classify(line, titles):
    """One printed line -> (kind, who, text). kind is None for a plain line. titles maps a hero's title to its label."""
    t = line.strip()
    if "[OK]" in t or "[PASS]" in t:
        return "ok", "", t
    if "[FAILED]" in t or "[FAIL]" in t or t.startswith(("ERROR", "[PLAN] Stopped")):
        return "bad", "", t
    if t.startswith("[PLAN]") or t.startswith("--- Step"):
        return "plan", "", t
    if t.startswith("[PERMISSION]"):
        return "perm", "", t
    m = re.match(r"AVENGERS \[([^\]]+)\]>\s*(.*)", t, re.S)
    if m:
        return "agent", titles.get(m.group(1), ""), m.group(2).strip()
    m = re.match(r"\[([^\]]+)\]\s*(.*)", t, re.S)
    if m and m.group(1) in titles:
        return "tool", titles[m.group(1)], m.group(2).strip() or t
    return None, "", t


class _Writer:
    """Replaces sys.stdout / sys.stderr so everything the agents print lands in the panel."""
    encoding, errors = "utf-8", "replace"

    def __init__(self, sink):
        self.sink = sink

    def write(self, s):
        if s:
            self.sink(s)
        return len(s or "")

    def flush(self):
        pass

    def isatty(self):
        return False


class Backend:
    def __init__(self, state, modules=None):
        """state: lab_bridge.LabState (agent status for the characters). modules: tests pass fakes here."""
        self.state = state
        self._m = modules
        self._lock = threading.RLock()
        self.seq, self.epoch, self._next = 1, 0, 1
        self.console, self._tail, self._break = [], "", True
        self.jobs = queue.Queue()
        self.chat_log = []
        self.forced = None
        self.busy = False
        self.ready, self.init_error = False, ""
        self.version, self.model = "", ""
        self.titles = {}
        self.tasks, self.memory, self.plan_text = "", "", ""
        self.missions = {}
        self.ollama = {"ok": None, "text": "checking..."}
        self.approvals = None
        self._seen = set()
        self.toggles = {k: False for k in TOGGLES}
        self.mic = ""
        self.speaking = False   # a hero is talking right now (the lab characters move their mouths and hands)
        self.prompts, self._answers = {}, {}
        self.prefill = {"id": 0, "text": ""}
        self.ears, self.waiting_heard, self.awake_until = None, [], 0.0
        self.auto_face_started = False
        self.gate = os.environ.get("AVENGERS_FACE_GATE", "1") != "0"   # the panel stays blurred until your face is recognised (set AVENGERS_FACE_GATE=0 to turn off)
        self.face_running, self.talk_started = False, False
        self._noise, self._mic_job = None, False
        self._old_io = None
        self._plan_timer = None

    # ------------------------------------------------------------------ small helpers
    def _bump(self):
        with self._lock:
            self.seq += 1
            return self.seq

    def _add(self, kind, who, text):
        with self._lock:
            row = {"id": self._next, "kind": kind, "who": who, "text": str(text)[:ROW_MAX], "t": round(time.time(), 1), "v": 0}
            self._next += 1
            self.console.append(row)
            del self.console[:-CONSOLE_LEN]
            row["v"] = self._bump()
        return row

    def note(self, text, kind="dim"):
        """A message from the lab itself (not from an agent)."""
        text = str(text).rstrip("\n")
        if text.strip():
            self._add(kind, "", text)
            self._break = True

    def feed(self, chunk):
        """Everything printed anywhere in the process arrives here, possibly in pieces; rows are made per finished line."""
        with self._lock:
            s = ANSI.sub("", str(chunk)).replace("\r\n", "\n")
            if "\r" in s:  # progress bars rewrite the same line
                s = "\n".join(p.rsplit("\r", 1)[-1] for p in s.split("\n"))
            parts = (self._tail + s).split("\n")
            self._tail = parts.pop()[-ROW_MAX:]
            for line in parts:
                self._line(line)
            self._bump()

    def _line(self, line):
        if not line.strip():
            self._break = True
            return
        kind, who, text = classify(line, self.titles)
        last = self.console[-1] if self.console else None
        if kind is None:
            if last and not self._break and last["kind"] == "agent" and not line.startswith("  "):  # the rest of a hero's multi-line reply
                last["text"] = (last["text"] + "\n" + line.strip())[:ROW_MAX]
                last["v"] = self._bump()
            else:
                self._add("dim" if line.lstrip().startswith("(") else "plain", "", line.rstrip())
        else:
            self._add(kind, who, text)
        self._break = False

    def clear(self):
        with self._lock:
            self.console, self._tail, self._break = [], "", True
            self.epoch += 1
            self._bump()

    # ------------------------------------------------------------------ start up
    def start(self, hook_stdio=True):
        if hook_stdio:
            self._old_io = (sys.stdout, sys.stderr)
            sys.stdout = sys.stderr = _Writer(self.feed)
        threading.Thread(target=self._boot, daemon=True, name="lab-boot").start()

    def stop(self):
        """App is closing (window closed, Ctrl+C, crash of the window): the mic stops listening, nobody keeps talking."""
        self._closing = True
        try:
            if self.ears:
                self._stop_ears()
        except Exception:
            pass
        try:
            import avengers_voice
            avengers_voice.shutdown()
        except Exception:
            pass
        if self._old_io:
            sys.stdout, sys.stderr = self._old_io
            self._old_io = None

    def _load(self):
        if self._m is not None:
            return
        import avengers_core as core
        import computer_service.launcher as launcher
        import voice_engine
        from computer_service import client, panel_logic
        from team import telugu, tenglish, voice_rules
        self._m = SimpleNamespace(core=core, telugu=telugu, tenglish=tenglish, voice_rules=voice_rules, voice_engine=voice_engine,
                                  launcher=launcher, client=client, panel_logic=panel_logic)

    def _boot(self):
        try:
            self._load()
            m = self._m
            core = m.core
            core.USE_COLOR = False  # the panel does its own colours
            core.EVENT_HOOK = self._hook
            core.CONFIRM_HOOK = self._confirm_from_worker
            core.SPEAK_HOOK = self._speak_hook()  # always on, so the characters know when a hero is speaking (talk mode or not)
            m.voice_rules.ON_ASK = self._delete_ask
            m.voice_engine.ANSWER_PENDING = lambda: bool(self._voice_pending())   # Phase 72: quick ears while a yes/no waits
            m.voice_rules.ON_DONE = self._delete_done
            self.version, self.model = core.VERSION, core.MODEL
            self.titles = {s["title"]: lb for lb, s in core.SPECIALISTS.items()}
        except Exception as e:
            self.init_error = f"{type(e).__name__}: {e}"
            self.note(f"ERROR: the agent could not start - {self.init_error}\n  The lab still works, but nothing can be asked yet. "
                      "Start it from the AVENGERS virtual environment (start_avengers_lab.bat).", "bad")
            self._bump()
            return
        threading.Thread(target=self._worker, daemon=True, name="lab-worker").start()
        threading.Thread(target=self._ollama_watch, daemon=True, name="lab-ollama").start()
        threading.Thread(target=self._start_service, daemon=True, name="lab-service").start()
        threading.Thread(target=self._preload_speech, daemon=True, name="lab-speech").start()
        threading.Thread(target=self._warm_brain, daemon=True, name="lab-warm").start()
        self.ready = True
        try:   # proactive Jarvis: yes/no suggestions. It keeps quiet while a hero works or talks, and keeps the mic open for your answer
            from team import proactive
            from team import interpreter
            proactive.BUSY_FN = lambda: bool(self.busy or self.speaking or interpreter.is_active())
            proactive.ON_ASK = lambda _q: setattr(self, "awake_until", time.time() + 60)
            proactive.start(core)
        except Exception as e:
            self.note(f"  (suggestions not started: {e})")
        try:   # live interpreter: shows both languages in the chat, opens Talk mode, turns off talk-over while it is on
            from team import interpreter
            if interpreter.INTERP is not None:
                interpreter.INTERP._show = self.note
                interpreter.INTERP.echo_lines = self._echo_lines
                interpreter.INTERP.on_change = self._interpreter_changed
                interpreter.watch_idle()
        except Exception as e:
            self.note(f"  (interpreter not started: {e})")
        print(f"AVENGERS Core v{self.version}  |  model: {self.model}  |  type /help for commands")
        print("Ask in plain words, or use the mic button. Click a hero to force that specialist.")
        self._submit_job(("panels",))
        try:
            if m.telugu.saved_on() or os.environ.get("AVENGERS_TELUGU") == "1":
                self.toggle("telugu", True)
        except Exception:
            pass
        if self.gate:
            self.auto_face()  # camera opens now; the speech model keeps loading in the background meanwhile
        else:
            self._start_talk_later(2.5)
        self._bump()

    def _start_talk_later(self, delay):
        """Hands-free mode (just say "Hey Avengers"), once, and only after the face scan let you in."""
        if self.talk_started or os.environ.get("AVENGERS_AUTOTALK", "1") == "0":
            return
        self.talk_started = True
        threading.Timer(delay, lambda: self.toggle("talk", True)).start()

    def skip_face(self):
        self._start_talk_later(1.0)
        return {"ok": True}

    def _preload_speech(self):
        try:
            self._m.core._load_whisper()
        except Exception:
            pass  # the mic button reports the problem
        self._bump()  # the scan screen shows "Speech model ready"

    def _warm_brain(self):
        """Load the language model into memory right now. A cold 7B model needs 10 to 30 seconds for its FIRST answer, and that wait used to land on
        your first "hi". Then check that it fits on the graphics card: a model that is partly on the CPU answers 3 to 5 times slower.
        Afterwards, prepare the heroes' greeting voices so calling a hero by name answers at once."""
        core = self._m.core
        try:
            core.call_model([{"role": "user", "content": "hi"}], None, temp=0, opts={"num_predict": 1})
            self.note("  (language model is loaded and ready)")
        except Exception as e:
            self.note(f"  (could not warm up the language model: {type(e).__name__})")
            return
        try:
            import requests
            for mm in requests.get(core.OLLAMA_BASE + "/api/ps", timeout=5).json().get("models", []):
                size, vram = mm.get("size") or 0, mm.get("size_vram") or 0
                if size and vram < 0.9 * size and core.MODEL.split(":")[0] in (mm.get("name") or ""):
                    on_gpu = round(100 * vram / size)
                    self.note(f"  WARNING: {core.MODEL} runs {100 - on_gpu}% on the CPU, only {on_gpu}% fits on the graphics card, so every answer is slow.\n"
                              "  Faster: lower num_ctx in the Modelfile (12288 to 8192), start Ollama with OLLAMA_FLASH_ATTENTION=1 and "
                              "OLLAMA_KV_CACHE_TYPE=q8_0, or close apps that use the graphics card.", "bad")
        except Exception:
            pass
        try:
            time.sleep(6)   # let the speech model finish loading first
            import avengers_voice
            pairs = []
            for lb, spec in core.SPECIALISTS.items():
                t = spec["title"]
                pairs.append((lb, f"{t} here. What do you need?" if lb != "CHAT" else "I am listening. What do you need?"))
                pairs.append((lb, f"Hi boss, {t} here. What do you need?" if lb != "CHAT" else "Hi boss, I am listening. What do you need?"))
            avengers_voice.warm_phrases(pairs)
        except Exception:
            pass

    # ------------------------------------------------------------------ agent events -> characters + plan line
    def _hook(self, kind, info):
        try:
            self.state.apply(kind, info)  # drives the characters / camera in the lab
        except Exception:
            pass
        info = info or {}
        if kind == "mission" and info.get("id") is not None:
            with self._lock:
                self.missions[info["id"]] = {k: info.get(k) for k in ("id", "label", "hero", "task", "state", "detail")}
                done = [k for k, v in self.missions.items() if v["state"] not in ("running", "waiting")]
                for k in done[:-8]:
                    del self.missions[k]
        elif kind == "plan":
            self._set_plan(f"Plan: {len(info.get('steps') or [])} steps")
        elif kind == "step":
            self._set_plan(f"Plan: step {info.get('index')} of {info.get('total')} - {str(info.get('task', ''))[:60]}")
        elif kind == "plan_done":
            self._set_plan("Plan finished" if info.get("ok") else "Plan stopped: a step failed", clear_after=6)
        self._bump()

    def _set_plan(self, text, clear_after=0):
        with self._lock:
            self.plan_text = text
            if self._plan_timer:
                self._plan_timer.cancel()
            if clear_after:
                self._plan_timer = threading.Timer(clear_after, lambda: self._set_plan(""))
                self._plan_timer.daemon = True
                self._plan_timer.start()
            self._bump()

    # ------------------------------------------------------------------ input
    def send(self, text, voice=False):
        text = (text or "").strip()[:2000]
        if not text:
            return {"ok": False, "error": "empty"}
        if not self.ready:
            self.note(self.init_error and f"ERROR: {self.init_error}" or "The agents are still starting. Try again in a moment.", "bad" if self.init_error else "dim")
            return {"ok": False, "error": "not ready"}
        if self.busy and not voice:
            return {"ok": False, "error": "busy"}
        self._add("you", "", text)
        self._break = True
        self._handle(text)
        return {"ok": True}

    def auto_face(self, retry=False):
        """Scan the boss's face without any button or typing. Starts by itself when the agents are up; `retry` runs it again after a failed scan."""
        if not self.ready:
            return {"ok": False, "error": "not ready"}
        if self.face_running or (self.auto_face_started and not retry):
            return {"ok": True, "already": True}
        self.auto_face_started = self.face_running = True
        self._submit_job(("fn", self._auto_face_job))
        return {"ok": True}

    def _auto_face_job(self):
        try:
            from team import vision
            core = self._m.core
            core.emit("route", label="IRON_MAN")
            msg = vision.make_tools(core)[0](via_rule="1")
            user = vision.LAST.get("name")
            if msg == vision.GREETING and user:
                self.note(f"FACE ID: {user} recognised. Access granted.", "ok")
                self._add("agent", "IRON_MAN", msg)
                self._start_talk_later(1.0)
                if core.VOICE_ON:
                    try:
                        core.say("IRON_MAN", msg)
                    except Exception:
                        pass
            else:
                self.note("FACE ID: " + msg, "bad")
            core.emit("idle")
        except Exception as e:  # never leave the screen stuck on "scanning"
            self.note(f"FACE ID: scan could not run ({type(e).__name__}: {e})", "bad")
            try:
                from team import vision
                vision.LAST.update(state="fail", name="", text="Camera error")
            except Exception:
                pass
        finally:
            self.face_running = False
            self._bump()

    def _handle(self, text):
        core, low = self._m.core, text.lower()
        if low in ("exit", "quit"):
            self.note("  Close this window to exit.")
        elif low == "/help":
            self.note(core.HELP.replace("  /talk ", "  (/talk and /listen are for the terminal; use the Mic button here)\n  /talk ", 1))
        elif low == "/tools":
            for s in core.SPECIALISTS.values():
                self.note(f"  {s['title']}: " + (", ".join(s["tools"]) or "(no tools, talk only)"))
        elif low.startswith("/agent"):
            lb = core.pick_agent(text[6:])
            if lb:
                self.forced = None
                self.force(lb)
            else:
                self.note("  Unknown specialist. Try: iron, captain, spider, hulk, widow, chat", "bad")
        elif low == "/auto":
            if self.forced:
                self.force(self.forced)
        elif low.startswith("/voice"):
            self.toggle("voice", low.endswith("on"))
            self.note(f"  Voice replies: {'on' if core.VOICE_ON else 'off'}")
        elif low == "/reset":
            self.chat_log.clear()
            self.note("  Conversation memory cleared.")
        elif low in ("/talk", "/listen", "/mictest"):
            self.note("  Use the Mic button here. (/talk, /listen and /mictest run in the terminal version.)")
        elif low == "/memory":
            self._submit_job(("fn", lambda: print(core.recall())))
        elif low == "/selftest":
            self._submit_job(("fn", core.selftest))
        elif low == "/undo":
            self._submit_job(("fn", lambda: print(core.organize_undo())))
        elif low.startswith(("/organize", "/organise")):
            parts = text.split(None, 1)
            self._submit_job(("organize", parts[1].strip() if len(parts) > 1 else "Downloads"))
        elif low.startswith("/team"):
            goal = text[5:].strip()
            if goal:
                import team.orchestrator as _team
                self._submit_job(("fn", lambda g=goal: _team.run_team(core, g, self.chat_log)))
            else:
                self.note("  Usage: /team make a 5 day study plan for physics, then add a note about it")
        elif low.startswith("/plan"):
            goal = text[5:].strip()
            if goal:
                self._submit_job(("plan", goal))
            else:
                self.note("  Usage: /plan research the latest python version, then add a note about it")
        elif low in ("/face", "/look"):
            self._submit_job(("req", "scan my face" if low == "/face" else "what do you see"))
        elif low.startswith("/"):
            self.note("  Unknown command. Type /help.")
        elif core.looks_like_shell(text):
            self.note("  That looks like a terminal command, not a request for me. Run it in PowerShell.", "bad")
        else:
            self._submit_job(("req", text))

    def force(self, label):
        """Click a hero: force that specialist; click again for automatic routing."""
        if label not in LABELS:
            return {"ok": False, "error": "unknown agent"}
        self.forced = None if self.forced == label else label
        if self.ready:
            title = self._m.core.SPECIALISTS[self.forced]["title"] if self.forced else ""
            self.note(f"Forced specialist: {title} (click the hero again for automatic routing)" if self.forced else "Automatic routing on.")
        self._bump()
        return {"ok": True, "forced": self.forced}

    # ------------------------------------------------------------------ toggles
    def toggle(self, name, on):
        if name not in TOGGLES:
            return {"ok": False, "error": "unknown switch"}
        on = bool(on)
        if name == "autorun":
            self.toggles["autorun"] = on
        elif not self.ready:
            return {"ok": False, "error": "not ready"}
        elif name == "voice":
            self.toggles["voice"] = self._m.core.VOICE_ON = on
        elif name == "telugu":
            self._set_telugu(on)
        elif name == "talk":
            self._set_talk(on)
        self._bump()
        return {"ok": True, "toggles": dict(self.toggles)}

    def _set_telugu(self, on):
        m = self._m
        import avengers_voice
        avengers_voice.set_language("te" if on else "en")
        m.telugu.ENABLED = on
        m.telugu.save(on)
        self.toggles["telugu"] = on
        if on:
            m.core.VOICE_ON = self.toggles["voice"] = True
            self.note("Telugu mode on. Talk in Telugu or Telugu+English. Replies show in Roman Telugu and are spoken in Telugu. Needs internet.")
        else:
            self.note("English mode on.")

    def _set_talk(self, on):
        self.toggles["talk"] = on
        if on:
            self._m.core.VOICE_ON = self.toggles["voice"] = True
            self.note("Talk mode on: say 'Hey Avengers' or a hero's name first. Say 'stop listening' to end.")
            self._start_ears()
        else:
            self._stop_ears()
            self.note("Talk mode off.")

    # ------------------------------------------------------------------ voice
    _EAR_TEXT = {"listening": "listening - speak now", "hearing": "hearing you...", "muted": "hero speaking...", "mic lost": "mic problem - retrying"}

    def _set_mic(self, text):
        self.mic = text
        self._bump()

    def _start_ears(self):
        if self.ears or getattr(self, "_closing", False):
            return
        self.awake_until = time.time() + AWAKE_SECONDS   # just opened: you can talk straight away
        try:
            import avengers_voice
            self.ears = self._m.voice_engine.Ears(self._on_utterance, on_state=lambda st: self._set_mic(self._EAR_TEXT.get(st, st)),
                                                  on_barge=self._on_barge)
            self._m.core.SPEAK_HOOK = self._speak_hook()
            # phase 11: what the speakers play is the echo canceller's reference, so you can talk over a hero
            avengers_voice.REFERENCE_HOOK = self.ears.feed_reference
            avengers_voice.REFERENCE_END_HOOK = self.ears.end_reference
            self.ears.start()
        except Exception as e:
            self.ears = None
            self.toggles["talk"] = False
            self.note(f"ERROR: the microphone could not start - {type(e).__name__}: {e}\n  Talk mode switched off.", "bad")

    def _speak_hook(self):
        """(on_start, on_end) for avengers_core.SPEAK_HOOK: tracks `speaking` and still mutes the open mic while a hero talks."""
        def on():
            self.speaking = True
            self._bump()
            if self.ears:
                self.ears.mute()

        def off():
            self.speaking = False
            self._bump()
            if self.ears:
                self.ears.unmute()
        return on, off

    def _on_barge(self):
        """You started talking over a hero: he stops at once."""
        try:
            import avengers_voice
            avengers_voice.stop_speaking()
        except Exception:
            pass
        self.awake_until = time.time() + AWAKE_SECONDS     # what you are saying now needs no wake word
        self.note("  (you talked over him: listening)")

    def _stop_ears(self):
        ears, self.ears = self.ears, None
        try:
            import avengers_voice
            avengers_voice.REFERENCE_HOOK = avengers_voice.REFERENCE_END_HOOK = None
        except Exception:
            pass
        self._m.core.SPEAK_HOOK = self._speak_hook()
        if ears:
            try:
                ears.stop()
            except Exception:
                pass
        self._set_mic("")

    def _gesture_off(self):
        """Emergency Stop also lets go of the mouse and the camera (hand control)."""
        try:
            from team import gesture
            gesture.emergency_stop()
        except Exception:
            pass

    def _interpreter_changed(self, on):
        """Interpreter mode flipped: it needs the open mic (Talk mode), and a hero must not be cut off by the speaker talking on."""
        if on:
            self._interp_saved = None
            if not self.toggles["talk"]:
                self._interp_opened_talk = True
                self._set_talk(True)
            else:
                self._interp_opened_talk = False
            if self.ears:
                self._interp_saved = (self.ears.barge_in, self.ears.talkover)
                self.ears.barge_in = self.ears.talkover = False
            self.awake_until = 0
        else:
            if self.ears and getattr(self, "_interp_saved", None):
                self.ears.barge_in, self.ears.talkover = self._interp_saved
            self._interp_saved = None
            if getattr(self, "_interp_opened_talk", False):
                self._interp_opened_talk = False
                threading.Thread(target=self._set_talk, args=(False,), daemon=True).start()   # may be called from the mic's own thread
        self._bump()

    def _on_utterance(self, audio):
        """Runs on the ears' own thread for every finished phrase, while the heroes may still be busy."""
        self._m.voice_rules.ON_SLEEP = lambda: setattr(self, "awake_until", 0)
        self._set_mic("understanding...")
        try:
            try:   # live interpreter: every phrase is translated, none is run as a command ("interpreter off" is the only control)
                from team import interpreter
                if interpreter.is_active():
                    interpreter.on_audio(audio)
                    return
            except Exception as e:
                self.note(f"  (interpreter problem: {type(e).__name__}: {e})")
                return
            heard, shown, took = self._understand(audio)
            if self._voice_control(heard):     # stop / correction / yes-no to a permission popup: no wake word needed
                return
            cmd = self._accept(heard, talk=True)
            if cmd:
                self.note(f"  (speech to text took {took:.1f}s)")
                if shown:
                    self.note(f"  You said: {shown}")
                self._heard(cmd)
        finally:
            if self.ears:
                self._set_mic(self._EAR_TEXT.get(self.ears.state, "listening - speak now"))

    # ------------------------------------------------------------------ phase 11: talk to the agent while it works
    def _echo_lines(self):
        try:
            import avengers_voice
            return list(avengers_voice.SPOKEN)
        except Exception:
            return []

    def _voice_pending(self):
        """Every permission question waiting right now, oldest first: [(kind, id, text, low_risk, needs_approve_word)].
        LOW-RISK ones are answered by a plain "yes" / "no". RISKY ones (shell commands, overwrites, moves, deletes, anything with a warning)
        are answered by "no", or by a clear "approve" (a bare "yes" is not enough) unless AVENGERS_VOICE_APPROVE_RISKY=0.
        The mini window shows the same first question, so what you see is what your voice answers."""
        core = self._m.core
        ok_re = getattr(core, "VOICE_OK_RE", None)
        allowed = bool(getattr(core, "VOICE_APPROVE", True))
        risky_ok = allowed and bool(getattr(core, "VOICE_APPROVE_RISKY", True))

        def low(text, tags=""):
            return bool(allowed and ok_re and ok_re.match(str(text or "")) and "Warning:" not in str(text or "") and not tags)
        out = []
        with self._lock:
            for pid, p in self.prompts.items():
                if p.get("kind") in ("confirm", "delete"):
                    lo = p.get("kind") == "confirm" and low(p.get("text"))
                    out.append(("prompt", pid, p.get("text", ""), lo, bool(risky_ok and not lo)))
            for p in (self.approvals or {}).get("pending", []):
                lo = low(p.get("title"), p.get("warn"))
                out.append(("approval", p["id"], p.get("title", ""), lo, bool(risky_ok and not lo)))
        return out

    def _voice_ask(self):
        """For the mini window's card: the oldest waiting question (the one a spoken answer goes to) and what the voice must say for it."""
        if not self._m:
            return None
        try:
            pend = self._voice_pending()
        except Exception:
            return None
        if not pend:
            return None
        kind, pid, _text, low, strong = pend[0]
        return {"id": pid, "via": "answer" if kind == "prompt" else "decide", "need": "yes" if low else ("approve" if strong else "screen"), "n": len(pend)}

    def _say_bg(self, text):
        core = self._m.core
        if getattr(core, "VOICE_ON", False):
            threading.Thread(target=lambda: core.say("CHAT", text), daemon=True).start()

    def _voice_control(self, heard):
        """True when the phrase was a control command (handled here). Runs for every phrase, busy or not."""
        core = self._m.core
        if not heard or heard.lower().strip(" .!?,") in self._m.voice_engine.NOISE_TEXT:
            return False
        said = (core.parse_wake(heard) if hasattr(core, "parse_wake") else None) or heard
        named = core.parse_address(said) if hasattr(core, "parse_address") else None
        if not interrupt.is_stop(named[1] if named else said) and interrupt.is_echo(heard, self._echo_lines()):
            self.note(f"  (ignored: that was a hero's own voice: {heard[:50]})")
            return True
        from team.power_words import close_intent
        if close_intent(heard):   # checked on the whole sentence, before "go to sleep" only mutes the mic
            self.send("close avengers", voice=True)
            return True
        text = (core.parse_wake(heard) or heard) if hasattr(core, "parse_wake") else heard
        named = core.parse_address(text) if hasattr(core, "parse_address") else None
        if named and named[1]:
            text = named[1]                      # "Tony, stop" is a stop
        pend = self._voice_pending()
        first = pend[0] if pend else None      # the oldest question: it is the one the mini window shows and the one a spoken answer is for
        kind, rest = interrupt.classify(text, busy=self.busy, speaking=self.speaking,
                                        pending_voice_ok=1 if (first and first[3]) else 0, pending=1 if first else 0,
                                        pending_strong=1 if (first and first[4]) else 0)
        working = self.busy or self.speaking
        # stopping is always safe, so a bare "stop" never needs the wake word while something is running.
        # A correction starts a NEW job, so it still needs one (or the awake window).
        if kind == "correct" or (kind == "stop" and not working):
            called = core.parse_wake(heard) is not None or bool(core.parse_address(heard))
            if not (called or time.time() < self.awake_until):
                return False
        if kind is None and first and (interrupt._YES.match(text) or interrupt._NO.match(text)):
            if first[4]:      # a risky request and only a bare "yes": ask for the clear word, do nothing
                self.note("  (that request is risky: say \"approve\" to allow it, or \"no\" to refuse)")
                self._say_bg("That one is risky. Say approve to allow it, or no to refuse.")
            else:
                self.note("  (that request needs the screen: use Approve / Reject)")
                self._say_bg("That one needs the screen.")
            return True
        if kind == "deny" and interrupt.is_stop(text):
            kind = "stop"                        # "stop" on an open question means: refuse it AND drop the job
        if kind in ("approve", "deny"):
            ok = kind == "approve"
            who, pid, title = pend[0][0], pend[0][1], pend[0][2]
            core.log(f"[voice approval] heard {heard!r} -> {'approved' if ok else 'denied'}: {str(title)[:120]}")
            self.note(f"  Voice: {'approved' if ok else 'denied'} - {str(title).splitlines()[0][:100]}", "ok" if ok else "bad")
            self.answer(pid, ok) if who == "prompt" else self.decide(pid, ok)
            more = len(pend) - 1
            self._say_bg(("Approved." if ok else "Denied.") + (f" {more} more waiting." if more else ""))
            return True
        if kind == "emergency":
            self.note("  Voice: EMERGENCY STOP", "bad")
            self._gesture_off()
            self._cancel_current("emergency stop")
            if not (self.approvals and self.approvals.get("stopped")):
                self.stop_toggle()          # engaging is allowed by voice; RESUME stays a button on purpose
            self._say_bg("Emergency stop. Everything is halted. Press resume on the screen when you are ready.")
            return True
        if kind == "stop":
            self.note("  Voice: stop")
            self._cancel_current("stop")
            self._say_bg("Stopped.")
            return True
        if kind is None and not working and not pend and interrupt.is_stop(text) and not self._m.voice_rules.waiting():
            if core.parse_wake(heard) is not None or time.time() < self.awake_until:
                self.note("  (nothing is running right now, so there is nothing to stop)")
                return True
        if kind == "correct":
            self.note(f"  Voice: correction - dropping the current job. New order: {rest}")
            self._cancel_current("correction")
            self.awake_until = time.time() + AWAKE_SECONDS
            self.send(rest, voice=True)
            return True
        return False

    def stop_job(self):
        """The Stop button: same as saying "stop" - stop talking, stop the running job at its next step, drop what was queued."""
        if not self.ready:
            return {"ok": False, "error": "not ready"}
        try:   # the Stop button also ends interpreter mode (the one switch that keeps the mic open)
            from team import interpreter
            if interpreter.is_active():
                interpreter.INTERP.control(("off", None))
        except Exception:
            pass
        if not (self.busy or self.speaking):
            return {"ok": True, "idle": True}
        self.note("  Stopped.")
        self._cancel_current("stop button")
        return {"ok": True}

    def _cancel_current(self, why):
        """Stop talking, stop the running job at its next step, forget what was queued, refuse open questions, cancel running commands."""
        try:
            import avengers_voice
            avengers_voice.stop_speaking()
        except Exception:
            pass
        if self.busy:
            interrupt.CANCEL.set()          # the Brain / specialist / plan loops look at this between steps
        keep = []
        try:
            while True:
                j = self.jobs.get_nowait()
                if j[0] == "panels":
                    keep.append(j)
        except queue.Empty:
            pass
        for j in keep:
            self.jobs.put(j)
        self.waiting_heard.clear()
        with self._lock:
            pids = list(self.prompts)
            rids = [p["id"] for p in (self.approvals or {}).get("pending", [])]
            runs = [r["id"] for r in (self.approvals or {}).get("running", [])]
        for pid in pids:
            self.answer(pid, False)
        if self.ready:
            for rid in rids:
                self.decide(rid, False)
            for rid in runs:
                self.cancel(rid)
        self._bump()

    def _understand(self, audio):
        """audio -> (English command, what you said in Roman letters or '', seconds). Tenglish is turned into English by strict rules."""
        m, t0, shown = self._m, time.time(), ""
        orig = m.telugu.hear(audio) if m.telugu.ENABLED else m.core.transcribe(audio)
        heard = orig
        if orig and m.tenglish.is_tenglish(orig):
            shown = m.telugu.romanize(orig) if m.telugu.has_telugu(orig) else orig
            heard = m.core.understand_tenglish(orig)
        return heard, shown, time.time() - t0

    def _accept(self, heard, talk):
        """The command to run, or None (noise, chatter, or nobody was called in hands-free mode)."""
        m, core = self._m, self._m.core
        if not heard or heard.lower().strip(" .!?,") in m.voice_engine.NOISE_TEXT:
            return None
        cmd = core.parse_wake(heard)
        if talk and re.fullmatch(r"\W*(?:beep\W*)+|\W*(?:you|thank you|thanks for watching|hmm|uh|um)\W*", heard, re.I):
            return None  # background noise
        if talk:  # hands-free: only act when called, or shortly after you were just talking to us
            morning = getattr(core, "is_good_morning", None)
            called = cmd is not None or core.parse_address(heard) or core.STOP_ANY.search(heard) or (morning and morning(heard))
            from team.mishear import is_command, looks_like_request
            # a long job must not put the heroes to sleep: you are still in the conversation while they work or talk
            # a clear order needs no wake word ("open planner"); chatter still does. AVENGERS_NEEDS_NAME=1 turns this off
            if not called and os.environ.get("AVENGERS_NEEDS_NAME", "0") != "1":
                fast = getattr(core, "fast_command", None)
                called = is_command(heard) or bool(fast and fast(heard))
            if not (called or m.voice_rules.waiting() or self.busy or self.speaking or time.time() < self.awake_until):
                if is_command(heard) or (len(heard.split()) >= 3 and time.time() - getattr(self, "_hint_at", 0) > 15):
                    self._hint_at = time.time()
                    self.note(f"  (not called yet: say 'Hey Avengers' or a hero's name first. Heard: {heard[:60]})")
                return None
            anything = os.environ.get("AVENGERS_OPEN_MIC", "0") == "1" and len(heard.split()) >= 3  # opt-in: no chatter filter
            # you are in the conversation (called, or spoke to them within the awake time): any sentence of 2+ words is for them;
            # the strict filter only applies while a hero is talking (their own voice) and nobody called one
            talking_now = (time.time() < self.awake_until or self.busy) and not self.speaking and len(heard.split()) >= 2
            if not (called or anything or talking_now or m.voice_rules.waiting() or is_command(heard) or looks_like_request(heard)
                    or re.match(r"\W*(?:gather|assemble|yes|no|in the (?:morning|evening)|at night)\b", heard, re.I)):
                self.note(f"  (ignored, not a command: {heard[:60]})")  # chatter never reaches the AI model
                return None
            self.awake_until = time.time() + AWAKE_SECONDS
            if cmd is None:                      # "and then close it" -> "close it"
                heard = re.sub(r"^\W*(?:(?:and|then|also|so|now)\b[\s,]*)+(?=\w)", "", heard, flags=re.I)
        return cmd or heard

    def _heard(self, cmd):
        core = self._m.core
        if self.toggles["talk"] and core.STOP_ANY.search(cmd) and len(cmd.split()) <= 8:
            self.toggles["talk"] = False
            self._stop_ears()
            self.note("Talk mode off (you said the stop phrase).")
            return
        if self.busy and self.ears:  # a hero is still working: this phrase runs right after him
            self.waiting_heard.append(cmd)
            self.note(f"  Heard (next in line): {cmd}")
            return
        self.note(f"  Heard: {cmd}")
        if self.toggles["autorun"] or self.toggles["talk"]:
            self.send(cmd, voice=True)
        else:
            self.prefill = {"id": self.prefill["id"] + 1, "text": cmd}
            self.note("  Check the text, then press Enter to run it (or edit it first).")
            self._bump()

    def mic_button(self):
        if self.ears:
            self.note("  The mic is already open in Talk mode. Just speak.")
            return {"ok": True}
        if not self.ready or self.busy or self._mic_job:
            return {"ok": False, "error": "busy"}  # one listener at a time
        self._mic_job = True
        self._submit_job(("mic",))
        return {"ok": True}

    def _do_mic(self):
        core, talk = self._m.core, self.toggles["talk"]
        stream = None
        try:
            stream, read_block = core._open_mic()
            core._flush(stream)  # drop audio from while the agent was speaking
            self._set_mic("loading speech model...")
            core._load_whisper()
            if self._noise is None:
                self._noise = min(core._calibrate(read_block), 0.015)
            try:
                import winsound
                if not talk:
                    winsound.Beep(900, 120)
            except Exception:
                pass
            self._set_mic("listening - speak now")
            audio = core.record_utterance(read_block, wait_seconds=8, noise_level=self._noise)
            if audio is None:
                self.note("  Heard nothing. Try again, closer and a little louder.")
                return
            heard, shown, took = self._understand(audio)
            heard = self._accept(heard, talk)
            if not heard:
                self.note("  Heard nothing clear. Try again.")
                return
            self.note(f"  (speech to text took {took:.1f}s)")
            if shown:
                self.note(f"  You said: {shown}")
            self._heard(heard)
        except Exception as e:
            self.note(f"ERROR: {type(e).__name__}: {e}", "bad")
        finally:
            self._mic_job = False
            if stream is not None:
                try:
                    stream.stop()
                    stream.close()
                except Exception:
                    pass
            self._set_mic("")

    # ------------------------------------------------------------------ the one worker thread
    def _submit_job(self, job):
        self.jobs.put(job)
        if job[0] != "panels":
            self.busy = True
            self._bump()

    def _refresh_panels(self):
        try:
            tasks, mem = self._m.core.list_tasks(), self._m.core.recall()
        except Exception:
            tasks, mem = "", ""
        self.tasks, self.memory = (tasks or "").strip(), (mem or "").strip()

    def _worker(self):
        core = self._m.core
        while True:
            job = self.jobs.get()
            interrupt.CANCEL.clear()      # a stop said for the PREVIOUS job must not kill this one
            try:
                kind = job[0]
                if kind == "req":
                    core.run_request(job[1], self.chat_log, self.forced)
                elif kind == "plan":
                    core.plan_request(job[1], self.chat_log)
                elif kind == "organize":
                    out = core.organize_preview(job[1])
                    print(out)
                    if "PREVIEW ONLY" in out:
                        print(core.organize_apply(job[1]))
                elif kind == "fn":
                    job[1]()
                elif kind == "mic":
                    self._do_mic()
            except Exception as e:
                print(f"ERROR: {type(e).__name__}: {e}")
            finally:
                if self.toggles["talk"]:  # the awake window starts when the heroes finish talking, not when you called them
                    self.awake_until = time.time() + AWAKE_SECONDS
                self._refresh_panels()
                self._job_done()

    def _job_done(self):
        nxt = None
        if self.jobs.empty():
            self.busy = False
            if self.waiting_heard:  # something you said while he was busy: run it now
                nxt = self.waiting_heard.pop(0)
        self._bump()
        if nxt:
            self._heard(nxt)

    # ------------------------------------------------------------------ questions that block the agent
    def _ask(self, kind, text, extra=None):
        pid = uuid.uuid4().hex[:10]
        box, ev = {}, threading.Event()
        with self._lock:
            self.prompts[pid] = {"id": pid, "kind": kind, "text": str(text)[:600], **(extra or {})}
            self._answers[pid] = (ev, box)
            self._bump()
        return pid, ev, box

    def _end_ask(self, pid):
        with self._lock:
            self.prompts.pop(pid, None)
            self._answers.pop(pid, None)
            self._bump()

    def answer(self, pid, ok):
        with self._lock:
            ev_box = self._answers.get(pid)
        if not ev_box:
            return {"ok": False, "error": "no such question"}
        ev, box = ev_box
        box["ok"] = bool(ok)
        ev.set()
        return {"ok": True}

    def _confirm_from_worker(self, message):
        core = self._m.core
        if core.VOICE_ON:
            try:
                core.say("CHAT", self._ask_line(message))
            except Exception:
                pass
        self.note(f"[PERMISSION] {message}", "perm")
        pid, ev, box = self._ask("confirm", message)
        ev.wait(PROMPT_TIMEOUT)
        ok = box.get("ok", False)  # no answer = denied
        self._end_ask(pid)
        self.note("  -> allowed" if ok else "  -> denied", "ok" if ok else "bad")
        return ok

    def _ask_line(self, message, tags=None):
        """What the hero says out loud when he needs permission. Low-risk: 'yes' / 'no'. Risky: he reads out what he wants to do,
        then 'approve' / 'no' (unless AVENGERS_VOICE_APPROVE_RISKY=0, then he sends you to the screen)."""
        core = self._m.core
        ok_re = getattr(core, "VOICE_OK_RE", None)
        msg = str(message or "")
        if self.ears and getattr(core, "VOICE_APPROVE", True):
            if ok_re and ok_re.match(msg) and "Warning:" not in msg and not tags:
                return f"{msg.strip().splitlines()[0][:120]}. Say yes or no."
            if getattr(core, "VOICE_APPROVE_RISKY", True):
                return f"{self._spoken_request(msg, tags)} " + ("Say approve, or no." if interrupt.STRICT else "Say yes, or no.")
        return "I need your permission. Please check the screen."

    @staticmethod
    def _spoken_request(msg, tags=""):
        """The request in a few spoken words: its first two lines (the command itself is on the second) and any warning."""
        lines = [ln.strip() for ln in str(msg or "").splitlines() if ln.strip()]
        warn = [ln for ln in lines if ln.lower().startswith("warning:")] or ([f"Warning: {tags}"] if tags else [])
        body = [ln for ln in lines if not ln.lower().startswith("warning:")][:2]
        text = ", ".join(body)[:170].rstrip(" :,")
        if warn:
            text += ". " + warn[0].replace("Warning:", "Warning,", 1)[:60]
        return (text or "I need your permission") + "."

    def _delete_ask(self, p):
        """voice_rules asks (from any thread) whether to delete a file; the answer is reported back through the worker."""
        self._delete_done()
        pid, ev, box = self._ask("delete", f"Move this to the Recycle Bin?\n\n{p.get('path', '')}", {"path": str(p.get("path", ""))})

        def waiter():
            ev.wait(PROMPT_TIMEOUT)
            ok = box.get("ok", False)
            if pid in self.prompts:
                self._end_ask(pid)
                self._submit_job(("fn", lambda: print("  " + self._m.voice_rules.decide(p["id"], ok))))
        threading.Thread(target=waiter, daemon=True).start()

    def _delete_done(self):
        with self._lock:
            for pid in [k for k, v in self.prompts.items() if v["kind"] == "delete"]:
                self.prompts.pop(pid, None)
                ev_box = self._answers.pop(pid, None)
                if ev_box:
                    ev_box[1]["ok"] = False
                    ev_box[0].set()
            self._bump()

    # ------------------------------------------------------------------ computer service + approvals
    def _start_service(self):
        """Start the computer service (if it is not already running) and send permission questions to the Approvals card."""
        m = self._m
        ok, _ = m.launcher.ensure_running()
        if ok:
            m.core.APPROVAL_PANEL = True
            m.panel_logic.Watcher(self._on_approvals, interval=0.2).start()
            self.note("  Computer service ready. Permission requests appear in the Approvals card.")
        else:
            self.note("  Computer service could not start. Run start_computer_service.bat to see why. "
                      "Commands and file writes are refused without it.", "bad")

    def _on_approvals(self, snap):
        pl = self._m.panel_logic
        fresh = pl.new_pending(self._seen, snap)
        pend = [{"id": p["id"], "title": str(p.get("description", p.get("action", "?")))[:300], "warn": "; ".join(p.get("tags") or []),
                 "affects": ", ".join((p.get("affected") or [])[:5]), "agent": p.get("agent") or "agent", "age": p.get("age", 0)}
                for p in snap.get("pending", [])]
        run = [{"id": r["id"], "text": pl.fmt_running(r)} for r in snap.get("running", [])]
        with self._lock:
            self.approvals = {"online": bool(snap.get("online")), "stopped": bool(snap.get("stopped")), "pending": pend, "running": run}
            self._bump()
        for p in fresh:
            self._seen.add(p["id"])
            self.note(f"[PERMISSION] {p.get('description', '')}", "perm")
            if self._m.core.VOICE_ON:
                line = self._ask_line(p.get("description", ""), p.get("tags"))
                threading.Thread(target=lambda ln=line: self._m.core.say("CHAT", ln), daemon=True).start()

    @staticmethod
    def _bg(fn, *a):
        def run():
            try:
                fn(*a)
            except Exception:
                pass
        threading.Thread(target=run, daemon=True).start()

    def decide(self, rid, approve):
        if not self.ready:
            return {"ok": False, "error": "not ready"}
        c = self._m.client
        self._bg(c.approve, str(rid), BY, False) if approve else self._bg(c.reject, str(rid), BY)
        return {"ok": True}

    def cancel(self, rid):
        if not self.ready:
            return {"ok": False, "error": "not ready"}
        self._bg(self._m.client.cancel, str(rid), BY)
        return {"ok": True}

    def stop_toggle(self):
        if not self.ready:
            return {"ok": False, "error": "not ready"}
        if self.approvals and self.approvals["stopped"]:
            self._bg(self._m.client.resume)
        else:
            self._bg(self._m.client.stop)
            self.note("EMERGENCY STOP pressed: running commands killed, pending requests dropped, all actions refused until you press RESUME.", "bad")
            self._gesture_off()
        return {"ok": True}

    def audit(self):
        if not self.ready:
            return {"ok": False, "rows": [], "error": "not ready"}
        try:
            rows = self._m.client.audit(200)
            return {"ok": True, "rows": [self._m.panel_logic.fmt_audit(r) for r in reversed(rows)]}
        except Exception as e:
            return {"ok": False, "rows": [], "error": f"Cannot read the audit log: {e}"}

    def _ollama_watch(self):
        core = self._m.core
        while True:
            try:
                import requests
                names = [x["name"] for x in requests.get(core.OLLAMA_BASE + "/api/tags", timeout=4).json().get("models", [])]
                ok = core.MODEL in names or f"{core.MODEL}:latest" in names
                new = {"ok": ok, "text": "online" if ok else f"model {core.MODEL} missing"}
            except Exception:
                new = {"ok": False, "text": "offline - run: ollama serve"}
            if new != self.ollama:
                self.ollama = new
                self._bump()
            time.sleep(15)

    def _face(self):
        try:
            from team import vision
            return dict(vision.LAST)
        except Exception:
            return {"state": "idle", "name": "", "text": ""}

    # ------------------------------------------------------------------ what the panel polls
    def snapshot(self, since=0):
        """Only what changed since `since` (a seq the panel already applied): cheap to poll several times a second."""
        with self._lock:
            if since and since == self.seq:
                return {"seq": self.seq, "unchanged": True}
            rows = [r for r in self.console if r["v"] > since]
            return {"seq": self.seq, "ui": getattr(getattr(self._m, "core", None), "UI_COMMAND", None), "epoch": self.epoch, "first": self.console[0]["id"] if self.console else self._next, "console": rows,
                    "tail": self._tail, "ready": self.ready, "init_error": self.init_error, "version": self.version, "model": self.model,
                    "busy": self.busy, "forced": self.forced, "plan": self.plan_text, "missions": list(self.missions.values()), "tasks": self.tasks, "memory": self.memory,
                    "ollama": self.ollama, "approvals": self.approvals, "toggles": dict(self.toggles), "mic": self.mic, "speaking": self.speaking,
                    "prompts": list(self.prompts.values()), "voice_ask": self._voice_ask(), "prefill": self.prefill, "face": self._face(), "gate": self.gate,
                    "loaded": {"agents": self.ready, "speech": bool(self._m and getattr(self._m.core, "_whisper", None))}}
