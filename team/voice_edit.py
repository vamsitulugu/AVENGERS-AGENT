"""Phase 63 - VOICE EDIT: type, select, replace, delete, read aloud and move around in ANY app, by voice.

    "dictate hello comma how are you question mark"   types:  Hello, how are you?
    "start dictation" ... "stop dictation"            everything you say is typed until you stop it
    "scratch that"                                    removes exactly what was last dictated
    "select the last line" / "select all" / "select the last 3 words"
    "replace colour with color"                       (Notepad, VS Code and other plain-text editors, or inside your selection)
    "delete that" / "delete the last 2 words" / "delete this line" / "undo" / "redo" / "copy that" / "paste"
    "go to the end of the document" / "move down 3 lines"
    "next tab" / "go to tab 3" / "new tab" / "reload the page" / "go back" / "scroll down"
    "click the Save button"                            (names of buttons/links, found by Windows UI Automation)
    "read this document aloud" / "read the selection aloud"

How it stays safe (the "never wrong" rules):
  * Keys only go to the app you are really working in. If the window in front is AVENGERS itself (you just tapped the mini hero),
    the nearest ordinary window behind it is brought forward and CHECKED before a single key is sent. Shells, admin tools and
    security prompts are never touched (same list as computer_service.policy).
  * Every selecting command reads the selection back and says what it selected. A delete only happens when something is selected.
  * "replace" works on a copy of the text and then CHECKS the result; it never guesses in rich editors, it asks you to select.
  * Risky buttons (delete, pay, send, buy, install, format ...) ask your approval first. Nothing here can run a command or a file.
  * Dictation never fires commands by accident: in dictation mode only edit commands and "stop dictation" are understood.

Turn off with AVENGERS_VOICE_EDIT=0.  Pure logic (parsing, dictation formatting, replace, key plans) is unit-tested in tests/test_voice_edit.py.
"""
import os
import re
import sys
import time
import uuid

WIN = sys.platform == "win32"
MAX_COUNT = 50
MAX_READ = 30000
MAX_DOC = 300000
DICTATION_IDLE = 180          # seconds without dictating and the mode switches itself off
PLAIN_TEXT_APPS = {"notepad", "notepad++", "code", "code - insiders", "sublime_text", "notepad2", "gedit", "idle", "pycharm64", "atom"}
RISKY_CLICK = re.compile(r"\b(delete|remove|erase|format|uninstall|pay|purchase|buy|order|checkout|place order|send|submit|"
                         r"confirm|transfer|install|reset|wipe|sign out|log ?out|shut ?down|restart)\b", re.I)

WORDNUM = {"a": 1, "an": 1, "one": 1, "two": 2, "to": 2, "too": 2, "three": 3, "four": 4, "for": 4, "five": 5, "six": 6, "seven": 7,
           "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20}


def to_int(s, default=1):
    s = str(s or "").strip().lower()
    if s.isdigit():
        return max(1, min(int(s), MAX_COUNT))
    return max(1, min(WORDNUM.get(s, default), MAX_COUNT))


def _norm(s):
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s'+#@%&$/.-]", " ", str(s or "").lower())).strip()


# ------------------------------------------------------------------ key plans (pure)
def plan_edit(action, count=1, unit="", direction=""):
    """-> list of key combos ('ctrl+shift+left', ...) for one edit action. Raises ValueError for anything unknown."""
    a, n = str(action or "").strip().lower().replace(" ", "_"), max(1, min(int(count or 1), MAX_COUNT))
    u, d = str(unit or "").lower().rstrip("s"), str(direction or "").lower()
    simple = {
        "select_all": ["ctrl+a"], "select_line": ["home", "shift+end"], "select_first_line": ["ctrl+home", "shift+end"],
        "select_word": ["ctrl+left", "ctrl+shift+right"],
        "go_line_start": ["home"], "go_line_end": ["end"], "go_doc_start": ["ctrl+home"], "go_doc_end": ["ctrl+end"],
        "undo": ["ctrl+z"] * min(n, 10), "redo": ["ctrl+y"] * min(n, 10),
        "copy": ["ctrl+c"], "cut": ["ctrl+x"], "paste": ["ctrl+v"], "save": ["ctrl+s"], "find": ["ctrl+f"],
        "new_line": ["enter"], "new_paragraph": ["enter", "enter"], "tab": ["tab"],
        "bold": ["ctrl+b"], "italic": ["ctrl+i"], "underline": ["ctrl+u"],
        "select_last_words": ["ctrl+shift+left"] * n, "select_next_words": ["ctrl+shift+right"] * n,
        "select_next_lines": ["home"] + ["shift+down"] * n, "select_previous_lines": ["end"] + ["shift+up"] * n,
        "delete_selection": ["delete"], "delete_last_words": ["ctrl+shift+left"] * n + ["backspace"],
        "delete_line": ["home", "shift+end", "delete", "delete"],
        "next_tab": ["ctrl+tab"], "previous_tab": ["ctrl+shift+tab"], "new_tab": ["ctrl+t"], "reopen_tab": ["ctrl+shift+t"],
        "reload": ["f5"], "back": ["alt+left"], "forward": ["alt+right"],
        "scroll_top": ["ctrl+home"], "scroll_bottom": ["ctrl+end"],
    }
    if a in simple:
        return list(simple[a])
    if a == "go_tab":
        if not 1 <= n <= 8:
            raise ValueError("tab number must be 1 to 8")
        return [f"ctrl+{n}"]
    if a == "move":
        if d not in ("up", "down", "left", "right"):
            raise ValueError("direction must be up, down, left or right")
        if u in ("word",):
            return [f"ctrl+{d}"] * n if d in ("left", "right") else [d] * n
        if u in ("", "line", "character", "char", "letter"):
            return [d] * n
        raise ValueError("unit must be lines, words or characters")
    if a in ("scroll_down", "scroll_up"):
        return ["pagedown" if a == "scroll_down" else "pageup"] * min(n, 10)
    raise ValueError(f"unknown edit action '{action}'")


def last_line_plan(skip, lines=1):
    """Keys that select the last `lines` lines when the document ends with `skip` empty trailing lines."""
    return ["ctrl+end"] + ["left"] * skip + ["shift+up"] * (lines - 1) + ["shift+home"]


# ------------------------------------------------------------------ replace (pure)
def replace_in_text(text, find, repl, which="all"):
    """Case-insensitive, whole-word when the target is made of words. -> (new_text, count). A capital letter is kept."""
    find = str(find or "").strip()
    if not find:
        raise ValueError("what should I replace?")
    pat = re.escape(find)
    if re.match(r"\w", find) and re.search(r"\w$", find):
        pat = r"(?<!\w)" + pat + r"(?!\w)"
    rx = re.compile(pat, re.I)
    found = list(rx.finditer(text))
    if which == "first":
        found = found[:1]
    elif which == "last":
        found = found[-1:]

    def fix(m):
        r = repl
        return r[:1].upper() + r[1:] if m.group(0)[:1].isupper() and r[:1].islower() else r
    out, pos = [], 0
    for m in found:
        out += [text[pos:m.start()], fix(m)]
        pos = m.end()
    out.append(text[pos:])
    return "".join(out), len(found)


# ------------------------------------------------------------------ dictation formatting (pure)
_PUNCT = [   # (spoken words, symbol, space-before?, space-after?)
    ("new paragraph", "\n\n", False, False), ("new line", "\n", False, False), ("full stop", ".", False, True),
    ("question mark", "?", False, True), ("exclamation mark", "!", False, True), ("exclamation point", "!", False, True),
    ("comma", ",", False, True), ("semicolon", ";", False, True), ("semi colon", ";", False, True), ("colon", ":", False, True),
    ("ellipsis", "...", False, True), ("open bracket", "(", True, False), ("close bracket", ")", False, True),
    ("open parenthesis", "(", True, False), ("close parenthesis", ")", False, True),
    ("open quote", '"', True, False), ("close quote", '"', False, True), ("end quote", '"', False, True),
    ("hyphen", "-", False, False), ("at sign", "@", False, False), ("ampersand", "&", True, True),
    ("percent sign", "%", False, True), ("dollar sign", "$", True, False), ("forward slash", "/", False, False),
    ("underscore", "_", False, False),
]
_PUNCT_RX = re.compile(r"(?<!\w)(" + "|".join(re.escape(p[0]) for p in _PUNCT) + r")(?!\w)[.,!?;:]*", re.I)
_BY_WORD = {p[0]: p for p in _PUNCT}
_END = ".?!"


def format_dictation(text, last_char="", punct=True):
    """Spoken text -> typed text. last_char = the last character already typed (decides the space and the capital). -> str"""
    raw = str(text or "").strip()
    if not raw:
        return ""
    toks = []   # ("w", word) | ("p", symbol, space_before, space_after)
    raw = re.sub(r"(?<!\w)(?:literally|literal)\s+(\S+)", lambda m: "qqlitqq" + m.group(1), raw, flags=re.I)   # \"literally comma\" types the word
    for i, seg in enumerate(_PUNCT_RX.split(raw) if punct else [raw]):
        if i % 2:
            p = _BY_WORD[seg.lower()]
            toks.append(("p", p[1], p[2], p[3]))
        else:
            toks += [("w", w) for w in seg.split()]
    out, last = [], last_char or ""
    cap = (not last) or last in "\n.?!"
    glue = (not last) or last in " \n\t([-/@_$"     # True = the next word follows with no space
    i = 0
    while i < len(toks):
        t = toks[i]
        if t[0] == "w":
            w = t[1]
            low = w.lower()
            if low.startswith("qqlitqq"):
                w = w[7:]
            elif low in ("capital", "caps") and i + 1 < len(toks) and toks[i + 1][0] == "w":
                i += 1
                w = toks[i][1][:1].upper() + toks[i][1][1:]
            elif low == "i" or re.fullmatch(r"i'(m|ll|ve|d)", low):
                w = "I" + w[1:]
            if cap and w[:1].isalpha():
                w = w[:1].upper() + w[1:]
            if not glue:
                out.append(" ")
            out.append(w)
            cap, glue = False, False
        else:
            _, sym, before, after = t
            if sym in ("\n", "\n\n"):
                out.append(sym)
                cap, glue = True, True
            else:
                if before and not glue and (out or last):
                    out.append(" ")
                out.append(sym)
                cap = sym in (".", "?", "!")
                glue = not after
        i += 1
    return "".join(out)


# ------------------------------------------------------------------ voice -> tool calls (pure)
_N = r"(\d{1,2}|a|an|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty)"
_PRE = re.compile(r"^(?:please|hey|ok|okay|can you|could you|will you)\s+|\s+(?:please|now|for me)$", re.I)


def _edit(action, **kw):
    return ("IRON_MAN", "edit_do", dict({"action": action}, **{k: str(v) for k, v in kw.items()}))


def parse_edit(text):
    """One spoken sentence -> (hero, tool, args) or None. Whole-sentence matches only, so normal talk is never hijacked."""
    t = _norm(_PRE.sub("", _PRE.sub("", str(text or "").strip().rstrip(".!? "))))
    if not t:
        return None
    m = re.match(rf"^select (?:the )?last (?:{_N} )?(lines?|words?)$", t)
    if m:
        n = to_int(m.group(1)) if m.group(1) else 1
        return _edit("select_last_lines" if m.group(2).startswith("line") else "select_last_words", count=n)
    m = re.match(rf"^select (?:the )?next (?:{_N} )?(lines?|words?)$", t)
    if m:
        return _edit("select_next_lines" if m.group(2).startswith("line") else "select_next_words", count=to_int(m.group(1)) if m.group(1) else 1)
    m = re.match(rf"^select (?:the )?previous (?:{_N} )?(lines?|words?)$", t)
    if m:
        return _edit("select_previous_lines" if m.group(2).startswith("line") else "select_last_words", count=to_int(m.group(1)) if m.group(1) else 1)
    fixed = {
        r"select (?:the )?first line": "select_first_line", r"select (?:this |the current )?line": "select_line",
        r"select (?:this |the )?word": "select_word", r"select (?:all|everything)(?: text)?": "select_all",
        r"go to (?:the )?(?:start|beginning) of (?:the |this )?line": "go_line_start", r"go to (?:the )?end of (?:the |this )?line": "go_line_end",
        r"go to (?:the )?(?:start|beginning|top) of (?:the |this )?(?:document|file|text|page)|go to (?:the )?(?:top|start)": "go_doc_start",
        r"go to (?:the )?(?:end|bottom) of (?:the |this )?(?:document|file|text|page)|go to (?:the )?(?:bottom|end)": "go_doc_end",
        r"delete (?:that|this|it|the selection|selected text|the selected text|selection)": "delete_selection",
        r"delete (?:this|the current|the) line": "delete_line",
        r"undo(?: that| it)?": "undo", r"redo(?: that| it)?": "redo",
        r"copy (?:that|this|it|the selection|selected text)": "copy", r"cut (?:that|this|it|the selection|selected text)": "cut",
        r"paste(?: it| that| here)?": "paste", r"new line|next line|press enter": "new_line", r"new paragraph": "new_paragraph",
        r"save (?:the |this )?(?:file|document|doc|it)|save this": "save",
        r"make (?:that|it|this|the selection) bold|bold that": "bold", r"make (?:that|it|this|the selection) italic|italic that": "italic",
        r"underline (?:that|this|it)|make (?:that|it|this|the selection) underlined?": "underline",
        r"next tab|switch to (?:the )?next tab": "next_tab", r"(?:previous|last) tab|switch to (?:the )?previous tab": "previous_tab",
        r"(?:open )?(?:a )?new tab": "new_tab", r"reopen (?:the )?(?:last )?(?:closed )?tab": "reopen_tab",
        r"reload(?: the| this)?(?: page| tab)?|refresh(?: the| this)?(?: page| tab)?": "reload",
        r"go back|back one page": "back", r"go forward|forward one page": "forward",
        r"scroll down|page down": "scroll_down", r"scroll up|page up": "scroll_up",
        r"scroll to (?:the )?top": "scroll_top", r"scroll to (?:the )?bottom": "scroll_bottom",
    }
    for rx, act in fixed.items():
        if re.fullmatch(rx, t):
            return _edit(act)
    m = re.match(rf"^delete (?:the )?last (?:{_N} )?words?$", t)
    if m:
        return _edit("delete_last_words", count=to_int(m.group(1)) if m.group(1) else 1)
    m = re.match(rf"^(?:go to|switch to|open) tab (\d|one|two|three|four|five|six|seven|eight)$", t)
    if m:
        return _edit("go_tab", count=to_int(m.group(1)))
    m = re.match(rf"^(?:move|go) (up|down|left|right)(?: {_N} (lines?|words?|characters?|letters?))?$", t)
    if m:
        return _edit("move", direction=m.group(1), count=to_int(m.group(2)) if m.group(2) else 1, unit=(m.group(3) or "line" if m.group(1) in ("up", "down") else m.group(3) or "character"))
    m = re.match(rf"^undo (?:the )?last {_N}$|^undo {_N} times?$", t)
    if m:
        return _edit("undo", count=to_int(m.group(1) or m.group(2)))
    # ---- dictation, scratch, replace, read, click
    if re.fullmatch(r"scratch that|scratch it|remove what you (?:just )?typed|undo (?:the )?(?:last )?dictation", t):
        return ("IRON_MAN", "scratch_that", {})
    if re.fullmatch(r"(?:start|begin|turn on|enable) (?:dictation|dictating)(?: mode)?|dictation mode(?: on)?|take dictation|let'?s dictate", t):
        return ("IRON_MAN", "dictation_mode", {"state": "on"})
    if re.fullmatch(r"(?:stop|end|finish|turn off|disable|exit) (?:dictation|dictating)(?: mode)?|dictation (?:mode )?off|done dictating|i'?m done dictating", t):
        return ("IRON_MAN", "dictation_mode", {"state": "off"})
    m = re.match(r"^dictate\s+(.+)$", str(text or "").strip().rstrip(" ").strip(), re.I | re.S)
    if m and not _PRE.match(m.group(1)):
        return ("IRON_MAN", "dictate", {"text": m.group(1).strip()})
    m = re.match(r"^replace (?:the )?(first|last)? ?(.+?) with (.+)$", t)
    if m and len(m.group(2)) <= 60 and len(m.group(3)) <= 120:
        which = m.group(1) or "all"
        return ("IRON_MAN", "replace_text", {"find": m.group(2).strip(), "replace": m.group(3).strip(), "which": which})
    m = re.match(r"^(?:change|correct) (.+?) to (.+?) (?:in|everywhere in) (?:this |the )(?:document|file|text|note)$", t)
    if m:
        return ("IRON_MAN", "replace_text", {"find": m.group(1), "replace": m.group(2), "which": "all"})
    m = re.match(r"^read (?:this |the |my )?(document|doc|file|page|text|note|paragraph|selection|selected text|everything)(?: out)? (?:aloud|out loud|to me)$|"
                 r"^read (?:this|it|that)(?: out)? (?:aloud|out loud)$|^read aloud$|^read (?:the )?(selection|selected text) (?:to me)?$|^read this document$", t)
    if m:
        what = next((g for g in m.groups() if g), "document")
        return ("IRON_MAN", "read_aloud", {"what": "selection" if "select" in what else "document"})
    if re.fullmatch(r"(?:stop|cancel) reading", t):
        return ("IRON_MAN", "read_aloud", {"what": "stop"})
    m = re.match(r"^click (?:on )?(?:the )?(.+?)(?: button| link| menu| checkbox| option)?$", t)
    if m and 1 <= len(m.group(1)) <= 40 and m.group(1) not in ("here", "it", "that", "this", "left", "right", "mouse"):
        return ("IRON_MAN", "click_control", {"name": m.group(1)})
    if re.fullmatch(r"what can i click|list (?:the )?buttons|what(?:'s| is) clickable", t):
        return ("IRON_MAN", "click_control", {"name": "?"})
    return None


# ------------------------------------------------------------------ dictation state
class Dictation:
    def __init__(self):
        self.active, self.last_char, self.stack, self.touched = False, "", [], 0.0

    def expired(self):
        return self.active and time.time() - self.touched > DICTATION_IDLE

    def note(self, title, typed):
        self.touched = time.time()
        self.stack = (self.stack + [(title, typed, self.last_char)])[-30:]
        self.last_char = typed[-1] if typed else self.last_char


STATE = Dictation()


def edit_fast(text):
    """For fast_command(): -> [(hero, tool, args)] or None. In dictation mode everything that is not an edit command is typed."""
    t = str(text or "").strip()
    if not t:
        return None
    if STATE.expired():
        STATE.active = False
    call = parse_edit(t)
    if call:
        return [call]
    if STATE.active:
        try:
            from team import interrupt
            if interrupt.is_stop(t) or interrupt._EMERGENCY.search(t):
                return None
        except Exception:
            pass
        return [("IRON_MAN", "dictate", {"text": t})]
    return None


# ------------------------------------------------------------------ the Windows side (replaced in tests)
class Env:
    sleep = staticmethod(time.sleep)

    def _ui(self):
        from computer_service import ui
        return ui

    def windows(self):
        from team import desk_hands
        return desk_hands.list_top_windows()

    def foreground(self):
        import ctypes
        u = ctypes.windll.user32
        h = int(u.GetForegroundWindow())
        n = u.GetWindowTextLengthW(h)
        buf = ctypes.create_unicode_buffer(n + 1)
        u.GetWindowTextW(h, buf, n + 1)
        proc = next((w["proc"] for w in self.windows() if w["hwnd"] == h), "")
        return {"hwnd": h, "title": buf.value, "proc": proc}

    def focus(self, hwnd):
        from team import system_hands
        return system_hands._front(hwnd)

    def hotkey(self, *keys):
        self._ui()._pag().hotkey(*keys)

    def press(self, key, n=1):
        self._ui()._pag().press(key, presses=n, interval=0.01)

    def type_text(self, text):
        return self._ui().ui_type(text)

    def clip_get(self):
        return self._ui()._Clipboard().get()

    def clip_set(self, text):
        self._ui()._Clipboard().set(text)

    def uia_text(self):
        """(selected text, whole text) of the focused control through UI Automation; '' when it does not offer text."""
        try:
            import uiautomation as auto
            c = auto.GetFocusedControl()
            sel = full = ""
            try:
                tp = c.GetTextPattern()
                full = tp.DocumentRange.GetText(MAX_DOC) or ""
                sel = "".join(r.GetText(MAX_DOC) or "" for r in (tp.GetSelection() or []))
            except Exception:
                try:
                    full = c.GetValuePattern().Value or ""
                except Exception:
                    pass
            return sel, full
        except Exception:
            return "", ""

    def controls(self, hwnd, name):
        """Controls in the window with this exact (case-insensitive) name, or all clickable names when name == '?'."""
        import uiautomation as auto
        root = auto.ControlFromHandle(hwnd)
        from computer_service import ui
        if name == "?":
            names = []
            for _, c in ui.walk_page(root, 8, 500):
                d = ui.describe_control(c)
                if d["name"] and d["type"] in ("Button", "Hyperlink", "MenuItem", "TabItem", "CheckBox", "ListItem") and d["name"] not in names:
                    names.append(d["name"])
            return names[:25]
        out = []
        for _, c in ui.walk_page(root, 8, 800):
            d = ui.describe_control(c)
            if d["name"].strip().lower() == name.strip().lower() and d["type"] in ("Button", "Hyperlink", "MenuItem", "TabItem", "CheckBox", "ListItem", "RadioButton", "SplitButton"):
                out.append(c)
        return out


# ------------------------------------------------------------------ the tools
def make_tools(core, env=None, say=None):
    from computer_service import policy
    env = env or Env()
    say = say or (lambda label, text: core.say(label, text))

    def ours(w):
        t, p = str(w.get("title", "")).lower(), str(w.get("proc", "")).lower()
        return "avengers" in t or p == "avengers"

    def usable(w):
        t = str(w.get("title", ""))
        return bool(t.strip()) and t != "Program Manager" and not ours(w) and not policy.window_blocked(t) and w.get("proc") not in ("searchhost", "shellexperiencehost", "textinputhost")

    def target(window=""):
        """The window the keys are for. -> (window dict, '') or (None, error)."""
        if not WIN and isinstance(env, Env):
            return None, "ERROR: this works on Windows only."
        want = str(window or "").strip().lower()
        fg = env.foreground()
        if want:
            w = next((x for x in env.windows() if want in str(x["title"]).lower() or want == str(x.get("proc", "")).lower()), None)
            if not w:
                return None, f"ERROR: I cannot see a window called '{window}'."
        elif usable(fg):
            return fg, ""
        else:
            if policy.window_blocked(fg.get("title", "")):
                return None, f"BLOCKED: '{fg['title'][:40]}' is a system tool, so I send no keys there."
            w = next((x for x in env.windows() if usable(x)), None)   # top-most ordinary window = the one you were just using
            if not w:
                return None, "ERROR: I do not see a normal window to work in. Click the app you want first."
        if ours(w) or policy.window_blocked(w["title"]):
            return None, "BLOCKED: that window is protected."
        env.focus(w["hwnd"])
        env.sleep(0.25)
        now = env.foreground()
        if now["hwnd"] != w["hwnd"]:
            return None, f"NOT CONFIRMED: Windows would not bring '{w['title'][:40]}' to the front, so I sent no keys. Click it once and say it again."
        return now, ""

    def keys(seq):
        for k in seq:
            norm = policy.normalise_keys(k)
            why = policy.key_never(norm)
            if why:
                raise ValueError(why)
            env.hotkey(*norm.split("+"))
            env.sleep(0.03)

    def selection():
        """Selected text via copy, clipboard restored. '' when nothing is selected."""
        if os.environ.get("AVENGERS_EDIT_CLIP", "1") == "0":
            return env.uia_text()[0]
        old, mark = env.clip_get(), "\u2063AV" + uuid.uuid4().hex
        env.clip_set(mark)
        try:
            env.hotkey("ctrl", "c")
            got = mark
            for _ in range(8):
                env.sleep(0.08)
                got = env.clip_get()
                if got != mark:
                    break
        finally:
            env.clip_set(old or "")
        return "" if got == mark else got

    def brief(s, n=60):
        s = re.sub(r"\s+", " ", s).strip()
        return s if len(s) <= n else s[:n - 3] + "..."

    # ---------------- edit_do
    def edit_do(action: str, count: str = "1", unit: str = "", direction: str = "", window: str = "") -> str:
        a = str(action or "").strip().lower().replace(" ", "_")
        try:
            n = to_int(count)
            w, err = target(window)
            if err:
                return err
            if a == "select_last_lines":
                got = ""
                for skip in range(4):   # a document often ends with empty lines: skip them until real text is selected
                    keys(last_line_plan(skip, n))
                    got = selection()
                    if got.strip():
                        break
                return (f"Selected the last {'line' if n == 1 else str(n) + ' lines'}: \"{brief(got)}\" in {w['title'][:40]}."
                        if got.strip() else "NOT CONFIRMED: I could not select any text there.")
            plan = plan_edit(a, n, unit, direction)
            if a == "delete_selection":
                if not selection().strip() and not env.uia_text()[0]:
                    return "ERROR: nothing is selected, so I deleted nothing. Select it first, for example: select the last line."
            if a == "delete_line":
                keys(plan[:2])
                gone = selection()
                keys(plan[2:])
                return f"Deleted the line: \"{brief(gone)}\"." if gone.strip() else "That line was already empty; removed it."
            keys(plan)
            if a.startswith("select") and a != "select_all":
                got = selection()
                return (f"Selected \"{brief(got)}\" in {w['title'][:40]}." if got.strip() else "NOT CONFIRMED: nothing ended up selected.")
            if a == "select_all":
                return f"Selected everything in {w['title'][:40]}."
            if a == "delete_last_words":
                return f"Deleted the last {n} word{'s' if n > 1 else ''}."
            return f"Done: {a.replace('_', ' ')}" + (f" x{n}" if n > 1 and a in ("undo", "redo", "move", "scroll_down", "scroll_up") else "") + f" in {w['title'][:40]}."
        except ValueError as e:
            return f"ERROR: {e}"

    # ---------------- dictation
    def dictate(text: str, window: str = "") -> str:
        spoken = str(text or "").strip()
        if not spoken:
            return "ERROR: nothing to type."
        w, err = target(window)
        if err:
            return err
        lc = STATE.last_char
        if STATE.stack and STATE.stack[-1][0] != w["title"]:
            lc = ""   # a different window: start fresh there
        typed = format_dictation(spoken, lc, os.environ.get("AVENGERS_DICTATE_PUNCT", "1") != "0")
        if not typed:
            return "ERROR: nothing to type."
        env.type_text(typed)
        STATE.last_char = typed[-1]
        STATE.note(w["title"], typed)
        return f"Typed {len(typed)} characters in {w['title'][:40]}."

    def dictation_mode(state: str = "on") -> str:
        if str(state).lower() in ("off", "stop", "false", "0"):
            STATE.active = False
            return "Dictation is off."
        STATE.active, STATE.touched = True, time.time()
        STATE.last_char = ""
        return ("Dictation is on. Say your words, say comma, full stop or new line for punctuation, scratch that to remove the last bit, "
                "and stop dictation when you are done. Click the app you want to type in first.")

    def scratch_that() -> str:
        if not STATE.stack:
            return "ERROR: I have not dictated anything to remove."
        w, err = target()
        if err:
            return err
        title, typed, before = STATE.stack[-1]
        if title != w["title"]:
            return f"ERROR: that was typed in '{title[:40]}', but you are in '{w['title'][:40]}'. Switch back and say it again."
        if len(typed) > 2000:
            return "ERROR: that was too long to remove safely. Say undo instead."
        env.press("backspace", len(typed))
        STATE.stack.pop()
        STATE.last_char = before
        return f"Removed the last {len(typed)} characters I typed."

    # ---------------- replace
    def replace_text(find: str, replace: str, which: str = "all") -> str:
        try:
            w, err = target()
            if err:
                return err
            plain = str(w.get("proc", "")).lower() in PLAIN_TEXT_APPS
            if plain:
                keys(["ctrl+a"])
                whole = selection()
                if not whole:
                    return "ERROR: I could not read the text of this window, so nothing was changed."
                if len(whole) > MAX_DOC:
                    return "ERROR: this document is too big to edit this way."
                crlf = "\r\n" in whole
                src = whole.replace("\r\n", "\n")
                new, n = replace_in_text(src, find, replace, which)
                if not n:
                    env.press("right")
                    return f"I could not find \"{find}\" in {w['title'][:40]}. Nothing was changed."
                out = new.replace("\n", "\r\n") if crlf else new
                old = env.clip_get()
                env.clip_set(out)
                try:
                    env.hotkey("ctrl", "v")
                    env.sleep(0.2)
                finally:
                    env.clip_set(old or "")
                keys(["ctrl+a"])
                back = selection().replace("\r\n", "\n")
                env.press("right")
                if back != new:
                    return "NOT CONFIRMED: I replaced the text but the check did not match. Say undo to go back."
                return f"Replaced {n} {'place' if n == 1 else 'places'}: \"{find}\" -> \"{replace}\" (checked). Say undo to go back."
            sel = selection()
            if not sel.strip():
                return ("ERROR: in this app I only replace inside your selection, so I do not guess. Select the text first "
                        "(select all, or select the last line) and say it again.")
            new, n = replace_in_text(sel, find, replace, which)
            if not n:
                return f"I could not find \"{find}\" in the selected text. Nothing was changed."
            old = env.clip_get()
            env.clip_set(new)
            try:
                env.hotkey("ctrl", "v")
                env.sleep(0.2)
            finally:
                env.clip_set(old or "")
            return f"Replaced {n} {'place' if n == 1 else 'places'} in the selection: \"{find}\" -> \"{replace}\". Say undo to go back."
        except ValueError as e:
            return f"ERROR: {e}"

    # ---------------- read aloud
    def read_aloud(what: str = "document") -> str:
        from team import interrupt
        if str(what).lower() == "stop":
            interrupt.CANCEL.set()
            return "Stopped reading."
        w, err = target()
        if err:
            return err
        sel, full = env.uia_text()
        text = sel if (what == "selection" or sel.strip()) and sel.strip() else full
        if not text.strip():
            if what == "selection":
                text = selection()
            else:
                keys(["ctrl+a"])
                text = selection()
                env.press("right")
        if not text.strip():
            return f"ERROR: I could not get any text from {w['title'][:40]} to read."
        text, cut = re.sub(r"[ \t]+", " ", text.replace("\r\n", "\n")).strip(), False
        if len(text) > MAX_READ:
            text, cut = text[:MAX_READ], True
        chunks = [c.strip() for c in re.findall(r"[^.!?\n]+[.!?]*|\n+", text) if c.strip()]
        merged, cur = [], ""
        for c in chunks:
            if len(cur) + len(c) < 220:
                cur = (cur + " " + c).strip()
            else:
                merged += [cur] if cur else []
                cur = c
        merged += [cur] if cur else []
        interrupt.CANCEL.clear()
        done = 0
        for ch in merged:
            if interrupt.cancelled():
                return f"Stopped reading after {done} of {len(merged)} parts."
            say("IRON_MAN", ch)
            done += 1
        return f"Finished reading {w['title'][:40]}" + (" (the first 30,000 characters)." if cut else ".")

    # ---------------- click by name
    def click_control(name: str, window: str = "") -> str:
        nm = str(name or "").strip()
        if not nm:
            return "ERROR: which button?"
        w, err = target(window)
        if err:
            return err
        found = env.controls(w["hwnd"], nm)
        if nm == "?":
            return ("Things I can click here: " + ", ".join(found)) if found else "I could not read any buttons in this window."
        if not found:
            return f"ERROR: I see no button, link or menu item called \"{nm}\" in {w['title'][:40]}. Say: what can I click."
        if len(found) > 1:
            return f"ERROR: {len(found)} things are called \"{nm}\". Click it yourself or give me a more exact name."
        if RISKY_CLICK.search(nm) and not core.confirm(f"Click \"{nm}\" in {w['title'][:50]}?"):
            return "DENIED: you did not approve, so I did not click it."
        c = found[0]
        try:
            c.GetInvokePattern().Invoke()
        except Exception:
            c.Click(simulateMove=False)
        return f"Clicked \"{nm}\" in {w['title'][:40]}."

    return edit_do, dictate, dictation_mode, scratch_that, replace_text, read_aloud, click_control


# ------------------------------------------------------------------ registration
S = {"type": "string"}
SPEC = {
    "edit_do": ("Edit text or move around in the app in front, by keys: select_last_lines, select_first_line, select_line, select_word, select_all, "
                "select_last_words, select_next_words, delete_selection, delete_last_words, delete_line, undo, redo, copy, cut, paste, new_line, "
                "new_paragraph, save, bold, italic, underline, go_line_start, go_line_end, go_doc_start, go_doc_end, move (direction up/down/left/right, "
                "unit lines/words/characters), next_tab, previous_tab, new_tab, reopen_tab, go_tab (count 1-8), reload, back, forward, scroll_down, scroll_up. "
                "count = how many. Reads the selection back to confirm.", {"action": S, "count": S, "unit": S, "direction": S, "window": S}, ["action"]),
    "dictate": ("Type spoken words into the app in front with automatic punctuation (say comma, full stop, question mark, new line) and capital letters.",
                {"text": S, "window": S}, ["text"]),
    "dictation_mode": ("Turn continuous dictation on or off. While on, everything the user says is typed. state = on or off.", {"state": S}, ["state"]),
    "scratch_that": ("Remove exactly what was last dictated.", {}, []),
    "replace_text": ("Replace one word or phrase with another in the app in front (plain-text editors) or inside the selection. which = all, first or last.",
                     {"find": S, "replace": S, "which": S}, ["find", "replace"]),
    "read_aloud": ("Read the document, page or selection in the app in front out loud. what = document, selection or stop.", {"what": S}, []),
    "click_control": ("Click a button, link or menu item by its visible name in the app in front. name = '?' lists what can be clicked.",
                      {"name": S, "window": S}, ["name"]),
}
ORDER = ("edit_do", "dictate", "dictation_mode", "scratch_that", "replace_text", "read_aloud", "click_control")


def install(core):
    funcs = dict(zip(ORDER, make_tools(core)))
    for name, (desc, props, req) in SPEC.items():
        core.TOOLS[name] = (funcs[name], core._tool(name, desc, props, req))
    for n in ORDER:
        if "IRON_MAN" in core.SPECIALISTS and n not in core.SPECIALISTS["IRON_MAN"]["tools"]:
            core.SPECIALISTS["IRON_MAN"]["tools"].append(n)
    core.SELF_EXPLAINING |= set(SPEC)
    core.DISPLAY_TOOLS |= {"edit_do", "replace_text", "read_aloud", "click_control", "dictation_mode", "scratch_that"}
    if hasattr(core, "QUIET_TOOLS"):
        core.QUIET_TOOLS |= {"dictate"}   # dictation types silently: no "on it", no spoken reply (the mic stays open)
    if hasattr(core, "BRAIN_GROUPS"):
        core.BRAIN_GROUPS["voice_edit"] = list(SPEC)
        core.BRAIN_KEYWORDS["voice_edit"] = r"\b(dictat\w*|select|replace|scratch|undo|redo|paste|read aloud|out loud|click|tab|scroll)\b"
