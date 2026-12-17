"""Phase 67: the general action loop ("do this on my screen: ...").  ADDED; nothing replaced.  Turn off with AVENGERS_LOOP=0.

One loop for ANY app or website, instead of one command per task:
    1. READ   the real buttons, boxes and links of the window in front (UI Automation, numbered).
    2. CHOOSE the Brain picks ONE action: click N, type into N, press keys, scroll, open a site, ask you, or done.
    3. CHECK  the code (not the model) runs it on that exact control, then reads the screen again to see if anything changed.
    Repeat until done, stuck, or MAX_STEPS.  The final report is written by code from what really happened.

Instant commands that never wait for a model:  "next reel", "previous reel".
Start the loop:  "do this on my screen: open my messages"  /  "on my screen, scroll to the comments"  /  "control my laptop to ..."

Safety (all enforced by code, so the model cannot talk its way past them):
  * Sending, posting, commenting, replying, deleting, paying, buying, submitting, following, signing out ask YOUR approval first,
    and the approval shows the real window, the real control and the text.  Pressing Enter right after typing in a message or
    comment box counts as sending.
  * Passwords, PINs, OTPs and card numbers are never typed.  The loop stops and asks you to use Chrome's own password fill.
  * Banking, wallet and payment windows are never read or touched, and their text is never sent to any model.
  * Before every action the window must still be the one it started in.  If Windows moved focus, nothing is typed or clicked.
  * Text typed by the loop is limited to MAX_TEXT characters.  Shells, admin tools and the AVENGERS window are protected.
  * It stops after MAX_STEPS steps, or when two actions in a row change nothing on screen.
Privacy: the control names and page text of the window go to the Brain.  If a hosted model is set up, that text goes to that
provider.  Set AVENGERS_LOOP_LOCAL=1 to use only the local model (free, unlimited, nothing leaves your laptop).
"""
import hashlib
import json
import os
import re
import sys
import time

WIN = sys.platform == "win32"
MAX_STEPS = max(1, min(int(os.environ.get("AVENGERS_LOOP_STEPS", "12") or 12), 25))
MAX_CONTROLS = 70
MAX_TEXT = 600
STEP_PAUSE = float(os.environ.get("AVENGERS_LOOP_PAUSE", "0.3"))   # Phase 72: was 0.6 s after every step
SEND_WORDS = re.compile(r"\b(send|post|reply|comment|share|publish|tweet|submit)\b", re.I)
FINISH_AFTER_SEND = os.environ.get("AVENGERS_LOOP_FINISH_AFTER_SEND", "1") != "0"
NAME_CHARS = 70
CLICKABLE = {"Button", "Hyperlink", "MenuItem", "TabItem", "CheckBox", "RadioButton", "ListItem", "ComboBox", "SplitButton", "DataItem"}
FIELDS = {"Edit", "ComboBox"}

BANK_WINDOW = re.compile(r"\b(bank|net ?banking|upi|paytm|phonepe|google pay|gpay|bhim|wallet|credit card|debit card|"
                         r"payment|checkout|sbi|hdfc|icici|axis|kotak|paypal|razorpay)\b", re.I)
SECRET_FIELD = re.compile(r"\b(password|passcode|passwd|pin|otp|one[- ]time|cvv|cvc|card number|security code|secret)\b", re.I)
RISKY = re.compile(r"\b(send|post|comment|reply|share|publish|tweet|submit|delete|remove|erase|pay|purchase|buy|order|checkout|"
                   r"confirm|transfer|install|follow|unfollow|block|report|sign out|log ?out|upload|place order)\b", re.I)
MESSAGE_BOX = re.compile(r"\b(message|comment|reply|chat|compose|post|write|caption|add a comment)\b", re.I)
KEYS_OK = re.compile(r"^[a-z0-9+ ]{1,30}$")

PROMPT = (
    "You control a Windows laptop for the user, ONE action at a time. You are given the user's goal, the window in front, "
    "numbered controls you can use (only the first %d are shown), some page text, and what you already did.\n"
    "Reply with ONLY one JSON object, nothing else:\n"
    '{"do":"click","n":12}                  click control number 12\n'
    '{"do":"type","n":5,"text":"hello"}     type into edit box 5 (it does NOT press Enter)\n'
    '{"do":"press","keys":"enter"}          press a key or combination (down, up, enter, ctrl+f, ...)\n'
    '{"do":"scroll","dir":"down"}           scroll the page (down or up) to reveal more controls\n'
    '{"do":"open_site","name":"instagram"}  open a website by name or address\n'
    '{"do":"ask","say":"..."}               you need the user: a login, a choice, or something unclear\n'
    '{"do":"done","say":"..."}              the goal is visibly finished ON SCREEN\n'
    "Rules: use only control numbers that are listed. Never type passwords, OTPs or card numbers; if a login is needed, use ask. "
    "Do not invent the user's message text: if the user did not give the words, use ask. Say done ONLY when the screen shows the goal is "
    "achieved, not when you merely clicked. If the last action changed nothing, try a different control or scroll. Be brief." % MAX_CONTROLS)


# ------------------------------------------------------------------ pure logic (unit-tested)
def norm(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


def is_bank(title):
    return bool(BANK_WINDOW.search(str(title or "")))


def observe(nodes):
    """Windows nodes -> (lines for the model, {number: node}, page text). Only real, named controls get a number."""
    idx, lines, texts, seen = {}, [], [], set()
    for node in nodes:
        name = norm(getattr(node, "name", ""))[:NAME_CHARS]
        kind = str(getattr(node, "type", ""))
        if kind in CLICKABLE or kind in FIELDS:
            if not name and kind not in FIELDS:
                continue
            key = (kind, name)
            if key in seen and kind != "Edit":
                continue
            seen.add(key)
            if len(idx) >= MAX_CONTROLS:
                continue
            n = len(idx) + 1
            idx[n] = node
            lines.append(f"{n}. {kind}: {name or '(unnamed box)'}")
        elif kind == "Text" and len(name) > 2 and len(texts) < 14:
            texts.append(name[:90])
    return lines, idx, " | ".join(texts)[:900]


def signature(title, lines, text):
    return hashlib.sha1(("\n".join([str(title)] + lines) + text).encode("utf-8", "ignore")).hexdigest()


def parse_action(raw, count, keys_fn=None):
    """Model text -> a clean action dict, or None. Out-of-range numbers, unknown verbs and loose key text are dropped."""
    text = str(raw or "")
    found = re.search(r"\{.*\}", text, re.S)
    if not found:
        return None
    try:
        data = json.loads(found.group(0))
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    do = str(data.get("do", "")).strip().lower()
    if do in ("click", "type"):
        try:
            n = int(data.get("n"))
        except (TypeError, ValueError):
            return None
        if not 1 <= n <= count:
            return None
        if do == "click":
            return {"do": "click", "n": n}
        t = str(data.get("text", ""))
        return {"do": "type", "n": n, "text": t} if t.strip() else None
    if do == "press":
        k = str(data.get("keys", "")).lower().strip()
        if not KEYS_OK.match(k):
            return None
        if keys_fn:
            k = keys_fn(k)
        return {"do": "press", "keys": k} if k else None
    if do == "scroll":
        d = str(data.get("dir", "down")).lower()
        return {"do": "scroll", "dir": d if d in ("down", "up") else "down"}
    if do == "open_site":
        name = norm(data.get("name"))
        return {"do": "open_site", "name": name} if 0 < len(name) <= 60 else None
    if do in ("ask", "done"):
        return {"do": do, "say": norm(data.get("say"))[:300]}
    return None


# The speech model often hears "reel" as wheel / real / rill / reals. These words are only read this way inside the short
# next/previous commands below, never in normal talk.
_REEL = r"(?:reels?|wheels?|reals?|rills?|reel's|shorts?|videos?|posts?)"
_MOVE = r"(?:(?:go back|scroll|swipe|go|move|skip|play|show|give me|take me|switch)(?: down| up| on)?(?: to| onto)?\s+)?"
_NEXT = re.compile(r"^" + _MOVE + r"(?:the |this |a )?(?:next|new|another)(?: one)?\s*" + _REEL + r"?$")
_PREV = re.compile(r"^" + _MOVE + r"(?:the |this |a )?(?:previous|last|prior|back)(?: one)?\s*" + _REEL + r"?$")
_PLAIN_REEL_WORD = re.compile(r"\b" + _REEL + r"\b")


def reel_direction(low):
    """'scroll next reel' / 'next wheel' / 'swipe up' / 'previous video' -> 'next' | 'previous' | None.
    A bare 'next' or 'back' is NOT enough: it needs a reel word or a scroll/swipe verb, so normal talk is never hijacked."""
    low = re.sub(r"\s+", " ", str(low or "").strip().lower()).rstrip(".!? ")
    if low in ("swipe up", "swipe up to next", "scroll next one", "scroll to next one"):
        return "next"
    if low in ("swipe down", "scroll previous one", "scroll to previous one"):
        return "previous"
    if re.fullmatch(r"(?:skip|pass)(?: the| this| that)? " + _REEL, low):
        return "next"
    has_word = bool(_PLAIN_REEL_WORD.search(low)) or bool(re.match(r"^(?:scroll|swipe)\b", low))
    if not has_word:
        return None
    if _PREV.match(low):
        return "previous"
    if _NEXT.match(low):
        return "next"
    return None


def loop_fast(text):
    """Strict phrases -> (HERO, tool, args) or None. Only clear words, so normal talk is never hijacked."""
    t = re.sub(r"\s+", " ", str(text or "").strip()).rstrip(".!? ")
    t = re.sub(r"^(?:please|hey|ok|okay|can you|could you|will you)\s+", "", t, flags=re.I)
    t = re.sub(r"\s+(?:please|now|for me)$", "", t, flags=re.I)
    low = t.lower()
    kind = reel_direction(low)
    if kind == "next":
        return ("IRON_MAN", "quick_key", {"keys": "down", "what": "next reel"})
    if kind == "previous":
        return ("IRON_MAN", "quick_key", {"keys": "up", "what": "previous reel"})
    m = re.match(r"^(?:do|try) (?:this|it) on (?:my |the )?(?:screen|laptop|computer|pc)\s*[:,\-]?\s*(.+)$", t, re.I) or \
        re.match(r"^(?:on|using) (?:my |the )?(?:screen|laptop|computer|pc)\s*[:,\-]?\s*(.+)$", t, re.I) or \
        re.match(r"^(?:control|use) (?:my |the )?(?:laptop|computer|pc|screen)(?: and| to)?\s*[:,\-]?\s*(.+)$", t, re.I) or \
        re.match(r"^(?:agent|loop|autopilot) mode\s*[:,\-]?\s*(.+)$", t, re.I)
    if m and 3 <= len(m.group(1).strip()) <= 300:
        return ("IRON_MAN", "do_task", {"goal": m.group(1).strip()})
    return None


# ------------------------------------------------------------------ the Windows side (replaced in tests)
class LiveUI:
    """Windows, UI Automation, keys and scrolling. Reuses the Phase 64 reader that already works on your WhatsApp Web."""

    def __init__(self):
        from team import messaging_plus as mp
        self._ui = mp.UI()
        self.sleep = time.sleep

    def windows(self): return self._ui.windows()
    def foreground(self): return self._ui.foreground()
    def focus(self, hwnd): return self._ui.focus(hwnd)
    def tree(self, hwnd): return self._ui.tree(hwnd, limit=700, seconds=4.0)
    def click(self, node): return self._ui.click(node)
    def focus_node(self, node): return self._ui.focus_node(node)
    def paste(self, text): return self._ui.paste(text)
    def value(self, node): return self._ui.value(node)

    def hotkey(self, keys):
        self._ui.hotkey(*keys.split("+"))

    def scroll(self, direction):
        from computer_service import ui as cui
        cui.ui_scroll(direction, 5)


# ------------------------------------------------------------------ tools
def make_tools(core, ui=None, decide=None, sleep=time.sleep):
    from computer_service import policy
    ui = ui or LiveUI()

    def ask_brain(goal, title, lines, text, hist):
        shown = "\n".join(lines) or "(no controls could be read)"
        done = "\n".join(f"- {h}" for h in hist[-6:]) or "(nothing yet)"
        user = f"Goal: {goal}\nWindow: {title}\nPage text: {text or '(none)'}\nControls:\n{shown}\nAlready done:\n{done}\nNext action?"
        msgs = [{"role": "system", "content": PROMPT}, {"role": "user", "content": user}]
        if os.environ.get("AVENGERS_LOOP_LOCAL", "0") == "1":
            msg = core.call_model(msgs, None, opts={"num_predict": 160}, model=getattr(core, "BRAIN_MODEL", None))   # the action is one short line
        else:
            msg = core.brain_call(msgs, None)
        return (msg or {}).get("content", "") if isinstance(msg, dict) else str(msg or "")

    decide = decide or ask_brain

    def ours(w):
        t, p = str(w.get("title", "")).lower(), str(w.get("proc", "")).lower()
        return "avengers" in t or p == "avengers"

    def usable(w):
        t = str(w.get("title", ""))
        return (bool(t.strip()) and t != "Program Manager" and not ours(w) and not policy.window_blocked(t)
                and w.get("proc") not in ("searchhost", "shellexperiencehost", "textinputhost"))

    def target():
        """The window the loop works in -> (window, '') or (None, error)."""
        if not WIN and isinstance(ui, LiveUI):
            return None, "ERROR: this works on Windows only."
        fg = ui.foreground()
        w = fg if usable(fg) else next((x for x in ui.windows() if usable(x)), None)
        if not w:
            return None, "ERROR: I do not see a normal window to work in. Click the app you want first."
        if is_bank(w.get("title")):
            return None, f"BLOCKED: '{str(w['title'])[:40]}' looks like a bank or payment window, so I do not read or touch it."
        ui.focus(w["hwnd"])
        sleep(0.25)
        now = ui.foreground()
        if now["hwnd"] != w["hwnd"]:
            return None, f"NOT CONFIRMED: Windows would not bring '{str(w['title'])[:40]}' to the front, so I did nothing. Click it once and say it again."
        return now, ""

    def still_there(w):
        now = ui.foreground()
        return now.get("hwnd") == w["hwnd"] and not is_bank(now.get("title")) and not policy.window_blocked(now.get("title", "")) and not ours(now)

    def stop_asked():
        try:
            from team import interrupt
            return bool(interrupt.cancelled())   # "stop" said or typed while the loop runs
        except Exception:
            return False

    def say_deny(what):
        return f"DENIED: you did not approve, so I did not {what}."

    def quick_key(keys: str, what: str = "") -> str:
        k = policy.normalise_keys(keys)
        if not k:
            return "ERROR: I do not know that key."
        w, err = target()
        if err:
            return err
        verdict = policy.decide(policy.UI_INPUT, "ui_hotkey", {"keys": k})[0]
        if verdict == "never":
            return f"BLOCKED: I never press {k}."
        try:
            ui.hotkey(k)
        except Exception as e:   # say the real reason, so a failure can be fixed from one screenshot
            return f"ERROR: I could not press {k} in {str(w['title'])[:40]}: {type(e).__name__}: {str(e)[:120]}"
        return f"Pressed {k}" + (f" ({what})" if what else "") + f" in {str(w['title'])[:40]}. I cannot see the result, so tell me if it did not move."

    def do_task(goal: str) -> str:
        goal = norm(goal)
        if not goal:
            return "ERROR: what should I do on the screen?"
        w, err = target()
        if err:
            return err
        hist, report, bad, stuck, prev = [], [], 0, 0, None
        last_typed = None   # (control name, text) typed since the last click/key: Enter on it would SEND it
        for step in range(1, MAX_STEPS + 1):
            if stop_asked():
                return "STOPPED: you told me to stop. " + "; ".join(report[-3:])
            if not still_there(w):
                return f"NOT CONFIRMED: the window changed, so I stopped before touching anything else. Done so far: {'; '.join(report) or 'nothing'}."
            title = norm(ui.foreground().get("title"))
            nodes = ui.tree(w["hwnd"])
            lines, idx, text = observe(nodes)
            sig = signature(title, lines, text)
            if prev and sig == prev[0] and prev[1] in ("click", "press", "scroll"):
                stuck += 1
                if stuck >= 2:
                    return f"NOT CONFIRMED: the screen did not change after {prev[2]}, twice. I stopped. Done so far: {'; '.join(report) or 'nothing'}."
            else:
                stuck = 0
            act = parse_action(decide(goal, title, lines, text, hist), len(idx), policy.normalise_keys)
            if not act:
                bad += 1
                if bad >= 2:
                    return "ERROR: the Brain did not give me a usable action twice, so I stopped. Try again or say it more simply."
                continue
            bad = 0
            kind = act["do"]
            if kind == "done":
                return (f"Done: {act['say'] or goal}. What I did: {'; '.join(report) or 'nothing (it was already on screen)'}. "
                        f"The screen was last read as '{title[:50]}'. Check the screen: I trust only what I can read.")
            if kind == "ask":
                return f"I need you: {act['say'] or 'something is unclear'}. Done so far: {'; '.join(report) or 'nothing'}."
            if not still_there(w):   # the Brain may have taken seconds: re-check the window right before touching anything
                return f"NOT CONFIRMED: the window changed while I was thinking, so I did nothing. Done so far: {'; '.join(report) or 'nothing'}."
            node = idx.get(act.get("n"))
            name = norm(getattr(node, "name", "")) if node else ""
            sent = False   # an approved send / post this step: the job is finished, no need to ask the Brain again
            if kind == "click":
                if SECRET_FIELD.search(name):
                    return f"BLOCKED: '{name[:40]}' is for a secret. I never fill those: use Chrome's password fill or type it yourself, then say your goal again."
                if RISKY.search(name) or (last_typed and MESSAGE_BOX.search(last_typed[0]) and re.search(r"\b(send|post|reply|comment)\b", name, re.I)):
                    shown = f" with the text \"{last_typed[1]}\"" if last_typed else ""
                    if not core.confirm(f"Click \"{name}\" in {title[:50]}{shown}?"):
                        return say_deny(f"click \"{name}\"")
                    sent = bool(SEND_WORDS.search(name))
                ui.click(node)
                last_typed, label = None, f"clicked \"{name or 'control ' + str(act['n'])}\""
            elif kind == "type":
                box = name or str(getattr(node, "id", ""))
                if SECRET_FIELD.search(box) or SECRET_FIELD.search(str(getattr(node, "id", ""))):
                    return f"BLOCKED: '{box[:40]}' is for a secret. I never type passwords, OTPs or card numbers: let Chrome fill it, or type it yourself."
                if getattr(node, "type", "") not in FIELDS:
                    return f"ERROR: control {act['n']} is not a box I can type into."
                if len(act["text"]) > MAX_TEXT:
                    return f"ERROR: that text is longer than {MAX_TEXT} characters, so I will not type it by voice."
                ui.focus_node(node)
                sleep(0.2)
                if not still_there(w):
                    return "NOT CONFIRMED: focus moved before I typed, so I typed nothing."
                ui.paste(act["text"])
                sleep(0.3)
                seen = ui.value(node)
                ok = "" if seen is None else (" (checked)" if act["text"].strip()[:30] in str(seen) else " (NOT found in the box afterwards)")
                last_typed, label = (box, act["text"]), f"typed {len(act['text'])} characters into \"{box[:30] or 'a box'}\"{ok}"
            elif kind == "press":
                k = act["keys"]
                verdict = policy.decide(policy.UI_INPUT, "ui_hotkey", {"keys": k})[0]
                if verdict == "never":
                    return f"BLOCKED: I never press {k}."
                if k == "enter" and last_typed and MESSAGE_BOX.search(last_typed[0]):
                    if not core.confirm(f"Press Enter in \"{last_typed[0][:40]}\" ({title[:40]}) to send: \"{last_typed[1]}\"?"):
                        return say_deny("press Enter")
                    sent = True
                elif verdict == "approval" and not core.confirm(f"Press {k} in {title[:50]}?"):
                    return say_deny(f"press {k}")
                ui.hotkey(k)
                last_typed, label = (None if k == "enter" else last_typed), f"pressed {k}"
            elif kind == "scroll":
                ui.scroll(act["dir"])
                label = f"scrolled {act['dir']}"
            else:   # open_site
                opener = core.TOOLS.get("open_site")
                if not opener:
                    return "ERROR: I cannot open websites on this setup."
                result = str(opener[0](act["name"]))
                if result.startswith(("ERROR", "DENIED", "BLOCKED")):
                    return result
                sleep(2.5)
                w, err = target()
                if err:
                    return err
                last_typed, label = None, f"opened {act['name']}"
            report.append(label)
            hist.append(f"step {step}: {label}")
            prev = (sig, kind, label)
            if sent and FINISH_AFTER_SEND:
                return f"Done: {goal}. What I did: {'; '.join(report)}. I cannot see the result, so check the screen."
            sleep(STEP_PAUSE)   # let the page react before it is read again
        return f"NOT CONFIRMED: I used all {MAX_STEPS} steps and the goal is not finished. Done: {'; '.join(report[-6:])}. Say continue, or give a smaller goal."

    return do_task, quick_key


# ------------------------------------------------------------------ registration
S = {"type": "string"}
SPEC = {
    "do_task": ("Do ANY job on the laptop screen, one checked step at a time: read the controls of the app or website in front, click, type, scroll, open sites. "
                "goal = what the user wants in plain words. Asks approval before send, post, comment, delete or pay. Never types passwords.", {"goal": S}, ["goal"]),
    "quick_key": ("Press one key in the app in front (down = next reel, up = previous reel).", {"keys": S, "what": S}, ["keys"]),
}
ORDER = ("do_task", "quick_key")


def install(core):
    funcs = dict(zip(ORDER, make_tools(core)))
    for name, (desc, props, req) in SPEC.items():
        core.TOOLS[name] = (funcs[name], core._tool(name, desc, props, req))
    for hero in ("IRON_MAN", "HULK"):
        if hero in core.SPECIALISTS:
            for n in ORDER:
                if n not in core.SPECIALISTS[hero]["tools"]:
                    core.SPECIALISTS[hero]["tools"].append(n)
    core.SELF_EXPLAINING |= set(SPEC)
    core.DISPLAY_TOOLS |= set(SPEC)
    if hasattr(core, "BRAIN_GROUPS"):
        core.BRAIN_GROUPS["screen_loop"] = list(SPEC)
        core.BRAIN_KEYWORDS["screen_loop"] = r"\b(on (?:my )?screen|reels?|instagram|gmail|inbox|scroll|comment|post)\b"
    original = core.fast_command

    def fast_command(text):
        try:
            call = loop_fast(text)
            if call and call[1] in core.TOOLS:
                return [call]
        except Exception as e:
            print(f"  [action loop rules skipped: {e}]")
        return original(text)

    core.fast_command = fast_command
