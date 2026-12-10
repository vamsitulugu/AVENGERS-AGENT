"""
AVENGERS Desktop Window (Phase 10: always-open ears, Tenglish)  -  run:  python avengers_gui.py

A window on top of avengers_core.py (same brain, same safety rules):
  * five agent cards that light up live while an agent thinks or uses a tool
  * chat box with colour-coded output, plan progress bar
  * permission questions (write file, run PowerShell, organise...) appear as Yes/No dialogs
  * mic button: push-to-talk, shows the text so you can check it before it runs
  * side panels for your open tasks and long-term memories
  * click an agent card to force that specialist, click again for automatic routing
Free and local: tkinter ships with Python, nothing extra to install.
"""
import os
import queue
from team import telugu
from team import tenglish
from team import voice_rules
import voice_engine
import re
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox

import requests

import avengers_core as core
import computer_service.launcher as svc_launcher
from computer_service.gui_panel import ApprovalPanel
from computer_service.panel_logic import Watcher
import lab_bridge  # forwards agent events to the 3D lab (best effort, never blocks)

core.USE_COLOR = False  # the window does its own colours

BG, PANEL, CARD, FG, MUTED, LINE = "#0d1117", "#161b22", "#1c2330", "#e6edf3", "#8b949e", "#30363d"
AGENT_COLORS = {"IRON_MAN": "#f85149", "CAPTAIN": "#58a6ff", "SPIDER_MAN": "#ff7bd5",
                "HULK": "#3fb950", "BLACK_WIDOW": "#e3b341", "CHAT": "#c9d1d9"}
AWAKE_SECONDS = float(os.environ.get("AVENGERS_AWAKE", "60"))   # after an answer you can keep talking without saying "Hey Avengers"
ANSI = re.compile(r"\x1b\[[0-9;]*m")


class QueueWriter:
    """Replaces print() output so the agent's text shows in the window."""

    def __init__(self, q):
        self.q = q

    def write(self, s):
        if s:
            self.q.put(("out", ANSI.sub("", s)))
        return len(s)

    def flush(self):
        pass

    def isatty(self):
        return False


class App:
    def __init__(self, root):
        self.root = root
        self.q = queue.Queue()
        self.jobs = queue.Queue()
        threading.Thread(target=self._preload_speech, daemon=True).start()
        voice_rules.ON_ASK = lambda p: self.q.put(("delask", p))
        voice_rules.ON_DONE = lambda: self.q.put(("deldone",))
        self.chat_log = []
        self.forced = None
        self.busy = False
        self.history, self.hist_pos = [], 0
        self.ears = None          # the always-open microphone (talk mode)
        self.waiting_heard = []   # phrases you said while a hero was still busy: run next, never lost
        self.cards = {}
        root.title(f"AVENGERS v{core.VERSION}")
        root.geometry("1180x720")
        root.minsize(900, 560)
        root.configure(bg=BG)
        self._build()
        sys.stdout = QueueWriter(self.q)
        sys.stderr = QueueWriter(self.q)
        core.EVENT_HOOK = self._hook
        core.CONFIRM_HOOK = self._confirm_from_worker
        threading.Thread(target=self._worker, daemon=True).start()
        threading.Thread(target=self._ollama_watch, daemon=True).start()
        threading.Thread(target=self._start_service, daemon=True).start()
        self.root.after(50, self._poll)
        print(f"AVENGERS Core v{core.VERSION}  |  model: {core.MODEL}  |  type /help for commands")
        print("Ask in plain words, or use the mic button. Click an agent card to force that agent.")
        self._submit_job(("panels",))
        if telugu.saved_on() or os.environ.get("AVENGERS_TELUGU") == "1":
            self.te_var.set(True)
            self._toggle_telugu()
        if os.environ.get("AVENGERS_AUTOTALK", "1") != "0":   # start hands-free: just say "Hey Avengers"
            self.root.after(2500, self._auto_talk)

    def _auto_talk(self):
        if not self.talk_var.get():
            self.talk_var.set(True)
            self._toggle_talk()

    # ------------------------------------------------------------ layout
    def _build(self):
        left = tk.Frame(self.root, bg=PANEL, width=230)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        tk.Label(left, text="AVENGERS", bg=PANEL, fg=FG, font=("Segoe UI", 16, "bold")).pack(pady=(14, 0))
        tk.Label(left, text=f"Core v{core.VERSION}", bg=PANEL, fg=MUTED, font=("Segoe UI", 9)).pack(pady=(0, 10))
        for label in ("IRON_MAN", "CAPTAIN", "SPIDER_MAN", "HULK", "BLACK_WIDOW", "CHAT"):
            self._card(left, label)
        self.ollama_lbl = tk.Label(left, text="Ollama: checking...", bg=PANEL, fg=MUTED, font=("Segoe UI", 9))
        self.ollama_lbl.pack(side="bottom", pady=8)
        self.voice_var = tk.BooleanVar(value=False)
        tk.Checkbutton(left, text="Speak replies", variable=self.voice_var, command=self._toggle_voice,
                       bg=PANEL, fg=FG, selectcolor=CARD, activebackground=PANEL, activeforeground=FG
                       ).pack(side="bottom", anchor="w", padx=14)
        self.te_var = tk.BooleanVar(value=False)
        tk.Checkbutton(left, text="Telugu mode (talk + replies)", variable=self.te_var, command=self._toggle_telugu,
                       bg=PANEL, fg=FG, selectcolor=CARD, activebackground=PANEL, activeforeground=FG
                       ).pack(side="bottom", anchor="w", padx=14)
        self.talk_var = tk.BooleanVar(value=False)
        tk.Checkbutton(left, text="Talk mode (hands-free)", variable=self.talk_var, command=self._toggle_talk,
                       bg=PANEL, fg=FG, selectcolor=CARD, activebackground=PANEL, activeforeground=FG
                       ).pack(side="bottom", anchor="w", padx=14)
        self.autorun_var = tk.BooleanVar(value=False)
        tk.Checkbutton(left, text="Run mic text without checking", variable=self.autorun_var,
                       bg=PANEL, fg=MUTED, selectcolor=CARD, activebackground=PANEL, activeforeground=FG,
                       font=("Segoe UI", 8)).pack(side="bottom", anchor="w", padx=14)

        right = tk.Frame(self.root, bg=PANEL, width=270)
        right.pack(side="right", fill="y")
        right.pack_propagate(False)
        self.approvals = ApprovalPanel(right, self.root, on_new=self._on_new_approval, on_message=lambda m: self.q.put(("out", f"\n{m}\n")))
        self.tasks_box = self._side_box(right, "Open tasks")
        self.mem_box = self._side_box(right, "Memory")

        mid = tk.Frame(self.root, bg=BG)
        mid.pack(side="left", fill="both", expand=True)
        self.plan_lbl = tk.Label(mid, text="", bg=BG, fg="#e3b341", anchor="w", font=("Segoe UI", 10, "bold"))
        self.plan_lbl.pack(fill="x", padx=12, pady=(8, 0))
        wrap = tk.Frame(mid, bg=BG)
        wrap.pack(fill="both", expand=True, padx=10, pady=6)
        self.text = tk.Text(wrap, bg=BG, fg=FG, insertbackground=FG, font=("Consolas", 10), wrap="word",
                            relief="flat", state="disabled", padx=8, pady=6)
        sb = tk.Scrollbar(wrap, command=self.text.yview)
        self.text.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)
        for name, color in (("ok", "#3fb950"), ("bad", "#f85149"), ("plan", "#e3b341"), ("you", "#ffffff"),
                            ("perm", "#ff9f43"), ("dim", MUTED), ("reply", "#79c0ff")):
            self.text.tag_configure(name, foreground=color)
        self.text.tag_configure("you", font=("Consolas", 10, "bold"))
        for label, color in AGENT_COLORS.items():
            self.text.tag_configure(label, foreground=color)

        bar = tk.Frame(mid, bg=BG)
        bar.pack(fill="x", padx=10, pady=(0, 10))
        self.mic_btn = tk.Button(bar, text="\U0001F3A4 Mic", command=self._mic, bg=CARD, fg=FG, relief="flat",
                                 activebackground=LINE, activeforeground=FG, padx=10, font=("Segoe UI", 10))
        self.mic_btn.pack(side="left", padx=(0, 6))
        self.entry = tk.Entry(bar, bg=CARD, fg=FG, insertbackground=FG, relief="flat", font=("Segoe UI", 11))
        self.entry.pack(side="left", fill="x", expand=True, ipady=7)
        self.entry.bind("<Return>", lambda e: self._send())
        self.entry.bind("<Up>", lambda e: self._history(-1))
        self.entry.bind("<Down>", lambda e: self._history(1))
        self.send_btn = tk.Button(bar, text="Send", command=self._send, bg="#238636", fg="white", relief="flat",
                                  activebackground="#2ea043", activeforeground="white", padx=16,
                                  font=("Segoe UI", 10, "bold"))
        self.send_btn.pack(side="left", padx=(6, 0))
        tk.Button(bar, text="3D Lab", command=self._open_lab, bg=CARD, fg=FG, relief="flat", activebackground=LINE,
                  activeforeground=FG, padx=10, font=("Segoe UI", 10)).pack(side="left", padx=(6, 0))
        self.entry.focus_set()

    def _hook(self, kind, info):
        self.q.put(("event", kind, info))
        lab_bridge.send(kind, info)

    def _open_lab(self):
        import subprocess
        subprocess.Popen([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "avengers_lab.py")])

    def _card(self, parent, label):
        spec = core.SPECIALISTS[label]
        color = AGENT_COLORS[label]
        f = tk.Frame(parent, bg=CARD, highlightthickness=2, highlightbackground=CARD, cursor="hand2")
        f.pack(fill="x", padx=12, pady=4)
        dot = tk.Canvas(f, width=16, height=16, bg=CARD, highlightthickness=0)
        dot.pack(side="left", padx=(8, 4), pady=8)
        oval = dot.create_oval(3, 3, 13, 13, fill=MUTED, outline="")
        box = tk.Frame(f, bg=CARD)
        box.pack(side="left", fill="x", expand=True)
        name = tk.Label(box, text=spec["title"] if label != "CHAT" else "Core (chat)", bg=CARD, fg=color,
                        font=("Segoe UI", 10, "bold"), anchor="w")
        name.pack(fill="x")
        status = tk.Label(box, text="idle", bg=CARD, fg=MUTED, font=("Segoe UI", 8), anchor="w")
        status.pack(fill="x")
        for w in (f, dot, box, name, status):
            w.bind("<Button-1>", lambda e, lb=label: self._force(lb))
        self.cards[label] = {"frame": f, "dot": dot, "oval": oval, "status": status, "color": color}

    def _side_box(self, parent, title):
        tk.Label(parent, text=title, bg=PANEL, fg=FG, font=("Segoe UI", 11, "bold"), anchor="w"
                 ).pack(fill="x", padx=12, pady=(12, 2))
        box = tk.Text(parent, bg=CARD, fg=FG, font=("Segoe UI", 9), wrap="word", relief="flat", height=10,
                      state="disabled", padx=8, pady=6)
        box.pack(fill="both", expand=True, padx=12, pady=(0, 4))
        return box

    # ------------------------------------------------------------ helpers
    def _set_card(self, label, state, detail=""):
        card = self.cards.get(label)
        if not card:
            return
        colors = {"idle": MUTED, "thinking": "#e3b341", "working": "#3fb950", "picked": card["color"]}
        card["dot"].itemconfig(card["oval"], fill=colors.get(state, MUTED))
        card["status"].config(text=(detail or state)[:30])

    def _all_idle(self):
        for label in self.cards:
            self._set_card(label, "idle")

    def _force(self, label):
        self.forced = None if self.forced == label else label
        for lb, card in self.cards.items():
            card["frame"].config(highlightbackground=card["color"] if lb == self.forced else CARD)
        if self.forced:
            self._write(f"Forced specialist: {core.SPECIALISTS[self.forced]['title']} (click the card again for automatic routing)\n", "dim")
        else:
            self._write("Automatic routing on.\n", "dim")

    def _toggle_voice(self):
        core.VOICE_ON = self.voice_var.get()

    def _toggle_telugu(self):
        import avengers_voice
        on = self.te_var.get()
        avengers_voice.set_language("te" if on else "en")
        telugu.ENABLED = on
        telugu.save(on)
        if on:
            core.VOICE_ON = True
            self.voice_var.set(True)
            self._write("Telugu mode on. Talk in Telugu or Telugu+English. Replies show in Roman Telugu "
                        "(the yellow Telugu> lines) and are spoken in Telugu. Needs internet.\n", "dim")
        else:
            self._write("English mode on.\n", "dim")

    def _toggle_talk(self):
        if self.talk_var.get():
            self.voice_var.set(True)
            core.VOICE_ON = True
            self._write("Talk mode on: say 'Hey Avengers' or a hero's name first. Say 'stop listening' to end.\n", "dim")
            self._start_ears()
        else:
            self._stop_ears()
            self._write("Talk mode off.\n", "dim")

    # ------------------------------------------------------------ always-open ears (talk mode)
    _EAR_TEXT = {"listening": "listening - speak now", "hearing": "hearing you...", "muted": "hero speaking...",
                 "mic lost": "mic problem - retrying"}

    def _start_ears(self):
        if self.ears:
            return
        import avengers_voice
        self.ears = voice_engine.Ears(self._on_utterance,
                                      on_state=lambda st: self.q.put(("status", "mic", self._EAR_TEXT.get(st, st))),
                                      on_barge=avengers_voice.stop_speaking)
        core.SPEAK_HOOK = (self.ears.mute, self.ears.unmute)
        self.ears.start()

    def _stop_ears(self):
        ears, self.ears = self.ears, None
        core.SPEAK_HOOK = None
        if ears:
            ears.stop()
        self.q.put(("status", "mic", ""))

    def _on_utterance(self, audio):
        """Runs on the ears' own thread for every finished phrase, while the heroes may still be busy."""
        voice_rules.ON_SLEEP = lambda: setattr(self, "awake_until", 0)
        self.q.put(("status", "mic", "understanding..."))
        try:
            heard, shown, took = self._understand(audio)
            cmd = self._accept(heard, talk=True)
            if cmd:
                self.q.put(("out", f"  (speech to text took {took:.1f}s)\n"))
                if shown:
                    self.q.put(("out", f"  You said: {shown}\n"))
                self.q.put(("heard", cmd))
        finally:
            if self.ears:
                self.q.put(("status", "mic", self._EAR_TEXT.get(self.ears.state, "listening - speak now")))

    def _understand(self, audio):
        """audio -> (English command, what you said in Roman letters or '', seconds).
        Telugu mode: Google Telugu first, offline Whisper (Telugu or English per phrase) if it fails.
        Tenglish ('test1 file remove cheyyu') is turned into the English command by strict rules here."""
        t0 = time.time()
        shown = ""
        if telugu.ENABLED:
            orig = telugu.hear(audio)
        else:
            orig = core.transcribe(audio)
        heard = orig
        if orig and tenglish.is_tenglish(orig):
            shown = telugu.romanize(orig) if telugu.has_telugu(orig) else orig
            heard = core.understand_tenglish(orig)
        return heard, shown, time.time() - t0

    def _accept(self, heard, talk):
        """The command to run, or None (noise, chatter, or nobody was called in hands-free mode)."""
        if not heard or heard.lower().strip(" .!?,") in voice_engine.NOISE_TEXT:
            return None
        cmd = core.parse_wake(heard)
        if talk and re.fullmatch(r"\W*(?:beep\W*)+|\W*(?:you|thank you|thanks for watching|hmm|uh|um)\W*", heard, re.I):
            return None   # background noise
        if talk:   # hands-free: only act when called, or shortly after you were just talking to us
            called = cmd is not None or core.parse_address(heard) or core.STOP_ANY.search(heard)
            from team.mishear import is_command, looks_like_request
            if not (called or voice_rules.waiting() or time.time() < getattr(self, "awake_until", 0)):
                if is_command(heard):   # a real command that was not dropped silently: say why
                    self.q.put(("out", f"  (not called yet: say 'Hey Avengers' or a hero's name first. Heard: {heard[:60]})\n"))
                return None
            if not (called or voice_rules.waiting() or is_command(heard) or looks_like_request(heard)
                    or re.match(r"\W*(?:gather|assemble|yes|no|in the (?:morning|evening)|at night)\b", heard, re.I)):
                self.q.put(("out", f"  (ignored, not a command: {heard[:60]})\n"))   # chatter never reaches the AI model
                return None
            self.awake_until = time.time() + AWAKE_SECONDS
        return cmd or heard

    def _set_busy(self, busy):
        self.busy = busy
        self.send_btn.config(state="disabled" if busy else "normal")
        self.mic_btn.config(state="disabled" if busy else "normal")

    def _write(self, text, tag=None):
        self.text.config(state="normal")
        if tag is None:
            tag = self._tag_for(text)
        self._to_lab(text, tag)
        self.text.insert("end", text, tag) if tag else self.text.insert("end", text)
        self.text.see("end")
        self.text.config(state="disabled")

    @staticmethod
    def _label_for_title(title):
        for lb, spec in core.SPECIALISTS.items():
            if spec["title"] == title:
                return lb
        return None

    def _to_lab(self, text, tag):
        """Mirror this character's lines to its hologram screen in the 3D lab (best effort)."""
        try:
            t = text.strip()
            if not t or tag == "you":
                return
            m = re.match(r"AVENGERS \[([^\]]+)\]>\s*(.*)", t, re.S)
            if m:
                lb = self._label_for_title(m.group(1))
                if lb:
                    lab_bridge.send("chat", {"label": lb, "k": "bot", "text": m.group(2).strip()})
                return
            m = re.match(r"\[([^\]]+)\]", t)
            lb = self._label_for_title(m.group(1)) if m else None
            if lb:
                lab_bridge.send("chat", {"label": lb, "k": "sys", "text": t})
        except Exception:
            pass

    @staticmethod
    def _tag_for(text):
        t = text.strip()
        if "[OK]" in t:
            return "ok"
        if "[FAILED]" in t or t.startswith(("ERROR", "[PLAN] Stopped")) or "[FAIL]" in t:
            return "bad"
        if t.startswith("[PLAN]") or t.startswith("--- Step"):
            return "plan"
        if "[PASS]" in t:
            return "ok"
        if t.startswith("AVENGERS ["):
            m = re.match(r"AVENGERS \[([^\]]+)\]", t)
            if m:
                for lb, spec in core.SPECIALISTS.items():
                    if spec["title"] == m.group(1):
                        return lb
            return "reply"
        m = re.match(r"\[([^\]]+)\]", t)
        if m:
            for lb, spec in core.SPECIALISTS.items():
                if spec["title"] == m.group(1):
                    return lb
        return None

    # ------------------------------------------------------------ input
    def _history(self, step):
        if not self.history:
            return
        self.hist_pos = max(0, min(len(self.history), self.hist_pos + step))
        self.entry.delete(0, "end")
        if self.hist_pos < len(self.history):
            self.entry.insert(0, self.history[self.hist_pos])

    def _send(self):
        if self.busy:
            return
        text = self.entry.get().strip()
        if not text:
            return
        self.entry.delete(0, "end")
        self.history.append(text)
        self.hist_pos = len(self.history)
        self._write(f"\nYou> {text}\n", "you")
        lab_bridge.send("you", {"text": text})
        self._handle(text)

    def _handle(self, text):
        low = text.lower()
        if low in ("exit", "quit"):
            self.root.destroy()
            return
        if low == "/help":
            self._write(core.HELP.replace("  /talk ", "  (/talk and /listen are for the terminal; use the Mic button here)\n  /talk ", 1) + "\n", "dim")
        elif low == "/tools":
            for s in core.SPECIALISTS.values():
                self._write(f"  {s['title']}: " + (", ".join(s["tools"]) or "(no tools, talk only)") + "\n", "dim")
        elif low.startswith("/agent"):
            lb = core.pick_agent(text[6:])
            if lb:
                self.forced = None
                self._force(lb)
            else:
                self._write("  Unknown specialist. Try: iron, captain, spider, hulk, widow, chat\n", "bad")
        elif low == "/auto":
            if self.forced:
                self._force(self.forced)
        elif low.startswith("/voice"):
            self.voice_var.set(low.endswith("on"))
            self._toggle_voice()
            self._write(f"  Voice replies: {'on' if core.VOICE_ON else 'off'}\n", "dim")
        elif low == "/reset":
            self.chat_log.clear()
            lab_bridge.send("clear_chat", {})
            self._write("  Conversation memory cleared.\n", "dim")
        elif low in ("/talk", "/listen", "/mictest"):
            self._write("  Use the Mic button here. (/talk, /listen and /mictest run in the terminal version.)\n", "dim")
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
                self._write("  Usage: /team make a 5 day study plan for physics, then add a note about it\n", "dim")
        elif low.startswith("/plan"):
            goal = text[5:].strip()
            if goal:
                self._submit_job(("plan", goal))
            else:
                self._write("  Usage: /plan research the latest python version, then add a note about it\n", "dim")
        elif low.startswith("/"):
            self._write("  Unknown command. Type /help.\n", "dim")
        elif core.looks_like_shell(text):
            self._write("  That looks like a terminal command, not a request for me. Run it in PowerShell.\n", "bad")
        else:
            self._submit_job(("req", text))

    # ------------------------------------------------------------ mic
    def _mic(self):
        if self.ears:
            self._write("  The mic is already open in Talk mode. Just speak.\n", "dim")
            return
        if self.busy or getattr(self, "_mic_job", False):
            return   # one listener at a time: two queued mic jobs made it hear its own voice
        self._mic_job = True
        self._submit_job(("mic",))

    def _preload_speech(self):
        try:
            core._load_whisper()
        except Exception:
            pass   # the mic button reports the problem

    def _delete_popup(self, p):
        self._close_delete_popup()
        w = self.del_popup = tk.Toplevel(self.root)
        w.title("AVENGERS needs your permission")
        w.attributes("-topmost", True)
        tk.Label(w, text=f"Move this to the Recycle Bin?\n\n{p['path']}", wraplength=460, padx=16, pady=12).pack()
        for label, yes in (("Yes, remove", True), ("No, keep it", False)):
            tk.Button(w, text=label, width=14, command=lambda y=yes: self._submit_job(
                ("fn", lambda: print("  " + voice_rules.decide(p["id"], y))))).pack(side="left", expand=True, pady=(0, 12))

    def _close_delete_popup(self):
        if getattr(self, "del_popup", None):
            self.del_popup.destroy()
            self.del_popup = None

    def _do_mic(self):
        voice_rules.ON_ASK = lambda p: self.q.put(("delask", p))
        voice_rules.ON_DONE = lambda: self.q.put(("deldone",))
        voice_rules.ON_SLEEP = lambda: setattr(self, "awake_until", 0)
        talk = self.talk_var.get()
        stream = None
        try:
            stream, read_block = core._open_mic()
            core._flush(stream)   # drop audio from while the agent was speaking
            self.q.put(("status", "mic", "loading speech model..."))
            core._load_whisper()
            if getattr(self, "noise", None) is None:
                self.noise = min(core._calibrate(read_block), 0.015)
            noise = self.noise
            try:
                import winsound
                if not talk:
                    winsound.Beep(900, 120)
            except Exception:
                pass
            self.q.put(("status", "mic", "listening - speak now"))
            audio = core.record_utterance(read_block, wait_seconds=8, noise_level=noise)
            if audio is None:
                if not talk:
                    self.q.put(("out", "  Heard nothing. Try again, closer and a little louder.\n"))
                return
            heard, shown, took = self._understand(audio)
            heard = self._accept(heard, talk)
            if not heard:
                self.q.put(("out", "  Heard nothing clear. Try again.\n"))
                return
            self.q.put(("out", f"  (speech to text took {took:.1f}s)\n"))
            if shown:
                self.q.put(("out", f"  You said: {shown}\n"))
            self.q.put(("heard", heard))
        except Exception as e:
            self.q.put(("out", f"ERROR: {type(e).__name__}: {e}\n"))
            if talk:
                self.q.put(("talkoff",))
        finally:
            self._mic_job = False
            if stream is not None:
                try:
                    stream.stop(); stream.close()
                except Exception:
                    pass
            self.q.put(("status", "mic", ""))

    # ------------------------------------------------------------ worker thread
    def _submit_job(self, job):
        self.jobs.put(job)
        if job[0] != "panels":
            self._set_busy(True)

    def _worker(self):
        while True:
            job = self.jobs.get()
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
                if self.talk_var.get():   # the awake window starts when the heroes finish talking, not when you called them
                    self.awake_until = time.time() + AWAKE_SECONDS
                try:
                    tasks, mem = core.list_tasks(), core.recall()
                except Exception:
                    tasks, mem = "", ""
                self.q.put(("panels", tasks, mem))
                self.q.put(("done",))

    def _confirm_from_worker(self, message):
        if core.VOICE_ON:
            try:
                core.say("CHAT", "I need your permission. Please check the screen.")
            except Exception:
                pass
        box, ev = {}, threading.Event()
        self.q.put(("confirm", message, box, ev))
        ev.wait()
        return box.get("ok", False)

    def _start_service(self):
        """Start the computer service (if it is not already running) and switch permission questions to the Approvals panel."""
        ok, _ = svc_launcher.ensure_running()
        if ok:
            core.APPROVAL_PANEL = True
            Watcher(lambda snap: self.q.put(("approvals", snap))).start()
            self.q.put(("out", "  Computer service ready. Permission requests appear in the Approvals panel (right side).\n"))
        else:
            self.q.put(("out", "  Computer service could not start. Run start_computer_service.bat to see why. "
                               "Commands and file writes are refused without it.\n"))

    def _on_new_approval(self, p):
        self._write(f"\n[PERMISSION] {p.get('description', '')}\n", "perm")
        if core.VOICE_ON:
            threading.Thread(target=lambda: core.say("CHAT", "I need your permission. Please check the screen."), daemon=True).start()

    def _ollama_watch(self):
        while True:
            try:
                names = [m["name"] for m in requests.get(core.OLLAMA_BASE + "/api/tags", timeout=4).json().get("models", [])]
                ok = core.MODEL in names or f"{core.MODEL}:latest" in names
                self.q.put(("ollama", ok, "online" if ok else f"model {core.MODEL} missing"))
            except Exception:
                self.q.put(("ollama", False, "offline - run: ollama serve"))
            time.sleep(15)

    # ------------------------------------------------------------ main-thread event pump
    def _poll(self):
        try:
            while True:
                item = self.q.get_nowait()
                kind = item[0]
                if kind == "out":
                    self._write(item[1])
                elif kind == "event":
                    self._on_event(item[1], item[2])
                elif kind == "confirm":
                    self._write(f"\n[PERMISSION] {item[1]}\n", "perm")
                    item[2]["ok"] = messagebox.askyesno("AVENGERS needs your permission", item[1] + "\n\nAllow?", parent=self.root)
                    self._write("  -> allowed\n" if item[2]["ok"] else "  -> denied\n", "ok" if item[2]["ok"] else "bad")
                    item[3].set()
                elif kind == "talkoff":
                    self.talk_var.set(False)
                    self._stop_ears()
                    self._write("  Talk mode switched off because the mic failed.\n", "dim")
                elif kind == "delask":
                    self._delete_popup(item[1])
                elif kind == "deldone":
                    self._close_delete_popup()
                elif kind == "approvals":
                    self.approvals.update(item[1])
                    self._approvals_to_lab(item[1])
                elif kind == "panels":
                    self._fill(self.tasks_box, item[1])
                    self._fill(self.mem_box, item[2])
                    lab_bridge.send("panels", {"tasks": (item[1] or "").strip(), "memory": (item[2] or "").strip()})
                elif kind == "heard":
                    if self.talk_var.get() and core.STOP_ANY.search(item[1]) and len(item[1].split()) <= 8:
                        self.talk_var.set(False)
                        self._stop_ears()
                        self._write("  Talk mode off (you said the stop phrase).\n", "dim")
                        continue
                    if self.busy and self.ears:   # a hero is still working: this phrase runs right after him
                        self.waiting_heard.append(item[1])
                        self._write(f"  Heard (next in line): {item[1]}\n", "dim")
                        continue
                    self.entry.delete(0, "end")
                    self.entry.insert(0, item[1])
                    self._write(f"  Heard: {item[1]}\n", "dim")
                    if self.autorun_var.get() or self.talk_var.get():
                        self.root.after(50, self._send_after_mic)
                    else:
                        self._write("  Check the text, then press Enter to run it (or edit it first).\n", "dim")
                elif kind == "status":
                    self.mic_btn.config(text=f"\U0001F3A4 {item[2]}" if item[2] else "\U0001F3A4 Mic")
                elif kind == "ollama":
                    self.ollama_lbl.config(text=f"Ollama: {item[2]}", fg="#3fb950" if item[1] else "#f85149")
                elif kind == "done":
                    if self.jobs.empty():
                        self._set_busy(False)
                        self.entry.focus_set()
                        if self.waiting_heard:   # something you said while he was busy: run it now
                            self.q.put(("heard", self.waiting_heard.pop(0)))
                        elif self.talk_var.get() and not self.ears:   # old one-phrase mic: listen again after the answer
                            self.root.after(900, lambda: self.talk_var.get() and not self.busy and self._mic())
        except queue.Empty:
            pass
        self.root.after(50, self._poll)

    @staticmethod
    def _approvals_to_lab(snap):
        try:
            from computer_service.panel_logic import fmt_pending, fmt_running
            pend = [" - ".join(x.strip() for x in fmt_pending(p).split("\n")[:1]) + "  (" + str(p.get("agent") or "agent") + ")" for p in snap.get("pending", [])]
            run = [fmt_running(r) for r in snap.get("running", [])]
            lab_bridge.send("approvals", {"online": snap.get("online", False), "stopped": snap.get("stopped", False), "pending": pend, "running": run})
        except Exception:
            pass

    def _send_after_mic(self):
        self._set_busy(False)
        self._send()

    def _fill(self, box, text):
        box.config(state="normal")
        box.delete("1.0", "end")
        box.insert("end", (text or "").strip() or "(nothing yet)")
        box.config(state="disabled")

    def _on_event(self, kind, info):
        label = info.get("label")
        if kind == "request":
            self._all_idle()
            self._set_card("CHAT", "thinking", "routing...")
        elif kind == "route":
            self._all_idle()
            self._set_card(label, "picked", "picked")
        elif kind == "thinking":
            self._all_idle()
            self._set_card(label, "thinking", "thinking...")
        elif kind == "tool":
            self._all_idle()
            self._set_card(label, "working", f"using {info.get('name', '')}")
        elif kind == "plan":
            self.plan_lbl.config(text=f"Plan: {len(info['steps'])} steps")
        elif kind == "step":
            self._all_idle()
            self._set_card(label, "picked", f"step {info['index']}/{info['total']}")
            self.plan_lbl.config(text=f"Plan: step {info['index']} of {info['total']} - {info['task'][:60]}")
        elif kind == "plan_done":
            self.plan_lbl.config(text="Plan finished" if info.get("ok") else "Plan stopped: a step failed")
            self.root.after(6000, lambda: self.plan_lbl.config(text=""))
        elif kind == "idle":
            self._all_idle()


CRASH_LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "avengers_crash.log")


def _log_error(kind, exc_type, exc, tb):
    """The window takes over print(), so an error that closes it would vanish. Write it to a file and the console too."""
    import traceback
    text = f"\n[{time.strftime('%Y-%m-%d %H:%M:%S')}] {kind}\n" + "".join(traceback.format_exception(exc_type, exc, tb))
    try:
        with open(CRASH_LOG, "a", encoding="utf-8") as f:
            f.write(text)
    except Exception:
        pass
    try:
        sys.__stderr__.write(text)
    except Exception:
        pass


def main():
    import faulthandler
    try:   # even a hard crash inside a sound or speech library leaves its trace in avengers_crash.log
        faulthandler.enable(open(CRASH_LOG, "a", encoding="utf-8"))
    except Exception:
        pass
    sys.excepthook = lambda t, e, tb: _log_error("crash", t, e, tb)
    threading.excepthook = lambda a: _log_error(f"error in thread {a.thread.name if a.thread else ''}",
                                                a.exc_type, a.exc_value, a.exc_traceback)
    root = tk.Tk()
    root.report_callback_exception = lambda t, e, tb: _log_error("window error", t, e, tb)
    try:
        App(root)
        root.mainloop()
    except BaseException:
        _log_error("crash", *sys.exc_info())
        raise
    finally:
        sys.stdout, sys.stderr = sys.__stdout__, sys.__stderr__
        print("AVENGERS window closed.")


if __name__ == "__main__":
    main()
