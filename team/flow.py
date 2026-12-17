"""Phase 70: instant workflow.  ADDED; nothing replaced.  Turn off with AVENGERS_FLOW=0.

One sentence or a string of short sentences, each understood by strict rules (no model), each run the moment the last one is done:
    "open github"  ->  "go to that tab"  ->  "click that button"  ->  "go back to the home page"  ->  "copy that"
    ->  "open chrome and paste it"  ->  "click the run button"
Words like that / it / there / here are resolved from what really just happened, never guessed by a model:
    * "go to that tab" / "go to it"     = the app or site you opened or switched to last.
    * "click that" / "click that button" = the control under your MOUSE POINTER (point, then say it).
    * "copy that"                       = Ctrl+C in the window in front.   "paste it" = Ctrl+V.
    * "go back to the home page"        = the home page of the site in the browser tab in front (not Chrome's own home page).
    * "copy the link"                   = the address of the tab in front.
A sentence is only handled here when EVERY part of it is understood; otherwise it goes on exactly as before.

Safety is unchanged and enforced by code: bank / payment windows are never touched, passwords and OTP boxes are never clicked or filled,
send / post / delete / pay / buy / submit style buttons ask your approval first, and nothing runs in dictation mode (dictation types your words).
"""
import os
import re
import sys
import time

WIN = sys.platform == "win32"
STATE = {"target": ""}          # the app or site opened / switched to last, e.g. "github"
BROWSER_TITLE = re.compile(r"(google chrome|microsoft.? edge|mozilla firefox|brave|opera|vivaldi)\s*$", re.I)
DICTATION_WORDS = re.compile(r"\b(type|write|dictate|dictation|saying|that says|message is|with the message|tell|say)\b", re.I)
VERBS = (r"open|launch|start|close|go|come|switch|jump|click|press|tap|copy|paste|select|new|scroll|refresh|reload|minimi[sz]e|maximi[sz]e|"
         r"play|pause|search|undo|redo|save|next|previous|back|take|show|read|find")
SPLIT = re.compile(r"(?:\s*[,.;]\s*|\s+)(?:(?:and\s+)?(?:then|after that|next)|and)\s+(?=(?:" + VERBS + r")\b)|\s*[,;]\s*(?=(?:" + VERBS + r")\b)", re.I)
POLITE = re.compile(r"^(?:(?:please|hey|ok|okay|yeah|so|now|just|alright|then|and|can you|could you|would you)\s+)+", re.I)
THAT = r"(?:that|this|it|there|here|the same)"
RESERVED = {"button", "link", "icon", "menu", "option", "item", "checkbox", "next", "previous", "last", "new", "first", "home", "main", "start", "back", "forward", "same", "current", "a", "the", "all", "enter", "escape", "esc", "tab", "space", "delete", "backspace"}


def norm(text):
    t = re.sub(r"\s+", " ", str(text or "").strip())
    t = POLITE.sub("", t)
    return re.sub(r"\s+(?:please|now|for me)$", "", t, flags=re.I).strip(" .,!?").lower()


def clause_flow(clause, state=None):
    """_clause_flow, minus the edit_do answers when voice edit is switched off (AVENGERS_VOICE_EDIT=0)."""
    r = _clause_flow(clause, state)
    if r and r[1] == "edit_do" and os.environ.get("AVENGERS_VOICE_EDIT", "1") == "0":
        return None
    return r


def _clause_flow(clause, state=None):
    """One short clause -> (hero, tool, args) for the phrases that need 'that / it / there', else None."""
    state = STATE if state is None else state
    t = norm(clause)
    if re.fullmatch(r"(?:go|switch|jump|come)(?: back)? to (?:that|this|the same|the) (?:tab|window|page|site|app)|(?:go|switch|jump|come)(?: back)? to (?:it|there)", t):
        tgt = state.get("target")
        return ("HULK", "window_do", {"action": "focus", "target": tgt}) if tgt else None
    if re.fullmatch(r"(?:click|tap|press|hit)(?: on)? " + THAT + r"(?: (?:button|link|icon|option|thing|one|item))?", t) or \
            re.fullmatch(r"(?:click|tap|press|hit)(?: on)? (?:the|this|that) (?:button|link|icon|option|thing|one|item) (?:here|there|under (?:my )?(?:mouse|pointer|cursor))", t):
        return ("IRON_MAN", "click_here", {})
    if re.fullmatch(r"(?:go|come|take me)(?: back)?(?: to)?(?: the)? (?:home ?page|home|main page|start page)(?: of (?:this|the) (?:site|website|page))?", t):
        return ("IRON_MAN", "go_home", {})
    if re.fullmatch(r"copy (?:the |this |that |current )?(?:url|link|address|web address|page address)(?: (?:to|into|in) (?:my |the )?clipboard)?", t):
        return ("IRON_MAN", "copy_url", {})
    if re.fullmatch(r"copy(?: (?:that|this|it|the text|the selection|the selected text|selected text|selection))?(?: (?:to|into|in) (?:my |the )?clipboard)?", t):
        return ("IRON_MAN", "edit_do", {"action": "copy"})
    if re.fullmatch(r"paste(?: (?:that|this|it|the text|the copied text|what i copied))?(?: (?:here|there|in it|inside|again))?", t):
        return ("IRON_MAN", "edit_do", {"action": "paste"})
    if re.fullmatch(r"(?:open |make |create )?(?:a )?new tab", t):
        return ("IRON_MAN", "edit_do", {"action": "new_tab"})
    if re.fullmatch(r"(?:go|switch|move|jump)(?: to)?(?: the)? next tab|next tab", t):
        return ("IRON_MAN", "edit_do", {"action": "next_tab"})
    if re.fullmatch(r"(?:go|switch|move|jump)(?: to)?(?: the)? (?:previous|last) tab|previous tab", t):
        return ("IRON_MAN", "edit_do", {"action": "previous_tab"})
    if re.fullmatch(r"select all(?: (?:the )?text)?", t):
        return ("IRON_MAN", "edit_do", {"action": "select_all"})
    # ---- Phase 70b: the NAME you say (go to github tab / click run button / copy the code)
    m = re.fullmatch(r"(?:go|switch|jump|come|move)(?: back)?(?: to)? (?:the |my )?(.+?) (?:tab|window)|open (?:the |my )?(.+?) tab", t)
    if m:
        name = (m.group(1) or m.group(2)).strip()
        if name not in RESERVED and name not in ("that", "this", "it", "there"):
            return ("IRON_MAN", "goto_tab", {"name": name})
    m = re.fullmatch(r"(?:click|tap|hit|select|choose|press)(?: on)? (?:the |on |my )?(.+?)(?: (button|link|tab|icon|menu|option|item|checkbox))?", t)
    if m:
        name, kind = m.group(1).strip(), (m.group(2) or "")
        said = t.split()[0]
        if name not in RESERVED and not re.fullmatch(THAT, name) and len(name.split()) <= 5 and (kind or said in ("click", "tap")):
            return ("IRON_MAN", "click_named", {"name": name, "kind": kind})
    m = re.fullmatch(r"copy (?:the |this |my )?(.+?)(?: (?:to|into|in) (?:my |the )?clipboard)?", t)
    if m:
        name = m.group(1).strip()
        if name not in RESERVED and not re.fullmatch(THAT, name) and len(name.split()) <= 3 and \
                not re.search(r"\b(file|files|folder|folders|document|everything|all|from|into|to|paste|selection|selected|text)\b", name):
            return ("IRON_MAN", "copy_named", {"name": name})
    return None


def split_clauses(text):
    t = str(text or "").strip()
    return [c for c in SPLIT.split(t) if c and c.strip(" .,!?")]


def flow_fast(text, base, state=None, dictating=False):
    """The whole sentence -> [(hero, tool, args), ...] when every part is understood by instant rules, else None.
    base(clause) is the normal rule set for a clause that does not need 'that / it / there'."""
    if dictating or not str(text or "").strip() or DICTATION_WORDS.search(text):
        return None
    clauses = split_clauses(text)
    if not clauses or len(clauses) > 6:
        return None
    if len(clauses) == 1 and not clause_flow(clauses[0], state):
        return None   # one ordinary clause: the normal rules handle it exactly as before
    out, used_flow = [], False
    for c in clauses:
        call = clause_flow(c, state)
        if call:
            used_flow = True
            out.append(call)
            continue
        got = base(c)
        if not got or any(x[0] in ("CLARIFY", "SAY") for x in got):
            return None
        out.extend(got)
    # a single clause or a string of clauses the normal rules already handle well is left to them
    return out if (used_flow or len(clauses) > 1) else None


# ------------------------------------------------------------------ remembering what "that" and "it" mean
def note(name, args, ok):
    """Called after every tool: remember the app / site you opened or switched to last."""
    if not ok or not isinstance(args, dict):
        return
    if name in ("open_site", "open_app"):
        STATE["target"] = re.sub(r"^https?://(?:www\.)?|/.*$", "", str(args.get("name", "")).strip().lower())
    elif name == "window_do" and str(args.get("action", "")) == "focus" and args.get("target"):
        STATE["target"] = re.sub(r"\s+(?:tab|window)$", "", str(args["target"]).strip().lower())


def fg_title():
    if not WIN:
        return ""
    try:
        from computer_service import ui
        return ui.foreground_title()
    except Exception:
        return ""


def settle(before, timeout=1.6, sleep=time.sleep, title=None):
    """After opening an app or site, wait only until the window in front changes (usually 0.2 to 0.6 s), not a fixed second."""
    title = title or fg_title
    if not WIN and title is fg_title:
        sleep(0.15)
        return 0.15
    waited, step = 0.0, 0.1
    sleep(0.15)
    waited += 0.15
    while waited < timeout:
        if title() != before:
            sleep(0.12)   # let the page draw its first frame
            return waited + 0.12
        sleep(step)
        waited += step
    return waited


# ------------------------------------------------------------------ the Windows side (replaced in tests)
class Env:
    sleep = staticmethod(time.sleep)

    def foreground(self):
        return fg_title()

    def hotkey(self, *keys):
        from computer_service import ui
        ui._pag().hotkey(*keys)

    def press(self, key):
        from computer_service import ui
        ui._pag().press(key)

    def clip_get(self):
        from computer_service import ui
        return ui._Clipboard().get()

    def clip_set(self, text):
        from computer_service import ui
        ui._Clipboard().set(text)

    def pointer(self):
        import ctypes

        class P(ctypes.Structure):
            _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]
        p = P()
        ctypes.windll.user32.GetCursorPos(ctypes.byref(p))
        return p.x, p.y

    def under(self, x, y):
        """(name, kind) of the control under the pointer, or ('', '') when it cannot be read."""
        try:
            from pywinauto import Desktop
            e = Desktop(backend="uia").from_point(x, y)
            return str(e.window_text() or e.element_info.name or "").strip(), str(e.element_info.control_type or "")
        except Exception:
            return "", ""

    def click_at(self, x, y):
        from computer_service import ui
        ui._pag().click(x, y)

    def controls(self):
        """[(name, kind, control)] for the window in front (buttons, links, tabs, menus, boxes and text)."""
        import ctypes
        import uiautomation as auto
        from computer_service import ui
        root = auto.ControlFromHandle(int(ctypes.windll.user32.GetForegroundWindow()))
        out = []
        for _, c in ui.walk_page(root, 9, 900):
            d = ui.describe_control(c)
            if d["name"].strip():
                out.append((d["name"].strip(), d["type"], c))
        return out

    def click_control(self, c):
        try:
            c.GetInvokePattern().Invoke()
        except Exception:
            try:
                c.GetSelectionItemPattern().Select()
            except Exception:
                c.Click(simulateMove=False)

    def text_of(self, c):
        try:
            v = c.GetValuePattern().Value
            if v:
                return str(v)
        except Exception:
            pass
        return str(c.Name or "")


def origin_of(url):
    m = re.match(r"^\s*(https?://[^/\s?#]+)", str(url or ""), re.I)
    return (m.group(1) + "/") if m else None


def make_tools(core, env=None, sleep=time.sleep):
    from team.agent_loop import RISKY, SECRET_FIELD, is_bank
    from computer_service import policy
    env = env or Env()

    def guard():
        """The window in front, or an error text. Bank, payment, system and AVENGERS windows are never touched."""
        title = env.foreground()
        if not WIN and isinstance(env, Env):
            return None, "ERROR: this works on Windows only."
        if not title:
            return None, "ERROR: I cannot tell which window is in front."
        if is_bank(title):
            return None, f"BLOCKED: '{title[:40]}' looks like a bank or payment window, so I do not touch it."
        if policy.window_blocked(title):
            return None, f"BLOCKED: '{title[:40]}' is a system tool, so I do not send keys or clicks there."
        return title, ""

    KINDS = {"button": ("Button", "SplitButton"), "link": ("Hyperlink",), "tab": ("TabItem",), "menu": ("MenuItem",), "icon": ("Button", "ListItem", "Image"),
             "checkbox": ("CheckBox",), "option": ("MenuItem", "ListItem", "RadioButton", "CheckBox"), "item": ("ListItem", "MenuItem", "DataItem")}
    CLICKABLE_KINDS = ("Button", "SplitButton", "Hyperlink", "TabItem", "MenuItem", "CheckBox", "RadioButton", "ListItem", "DataItem")

    def find(name, kind="", anything=False):
        """Controls named like what you said, best match first: exact name, then starts with it, then contains it as whole words.
        -> (list of (name, type, control), tier) with only the best tier that has any hit."""
        want = re.sub(r"\s+", " ", str(name).lower()).strip()
        types = KINDS.get(kind) or (None if anything else CLICKABLE_KINDS)
        pool = [(n, k, c) for n, k, c in env.controls() if types is None or k in types]
        tiers = (lambda n: n.lower() == want, lambda n: n.lower().startswith(want),
                 lambda n: re.search(r"(?<![a-z0-9])" + re.escape(want) + r"(?![a-z0-9])", n.lower()) is not None)
        for fn in tiers:
            hit = [x for x in pool if fn(x[0])]
            if hit:
                return hit, fn
        return [], None

    def goto_tab(name: str) -> str:
        title, err = guard()
        if err:
            return err
        hits = find(name, "tab")[0] if BROWSER_TITLE.search(title) else []
        distinct = sorted({h[0] for h in hits})
        if len(distinct) == 1:
            env.click_control(hits[0][2])
            STATE["target"] = str(name).lower()
            return f"Switched to the {distinct[0][:50]} tab."
        if len(distinct) > 1:
            return f"ERROR: {len(distinct)} tabs match \"{name}\" ({'; '.join(d[:25] for d in distinct[:3])}). Say a more exact name."
        tool = core.TOOLS.get("window_do")   # not a tab in this window: maybe another window
        if not tool:
            return f"ERROR: I see no tab called \"{name}\"."
        out = str(tool[0](action="focus", target=name))
        if not out.startswith(("ERROR", "BLOCKED", "DENIED")):
            STATE["target"] = str(name).lower()
        return out

    def click_named(name: str, kind: str = "") -> str:
        title, err = guard()
        if err:
            return err
        nm = re.sub(r"\s+", " ", str(name)).strip()
        if SECRET_FIELD.search(nm):
            return f"BLOCKED: '{nm[:40]}' is for a secret. I never click or fill those: do it yourself."
        hits, _ = find(nm, kind)
        names = sorted({h[0] for h in hits})
        if not hits:
            return f"ERROR: I see no {kind or 'button, link or menu item'} called \"{nm}\" in {title[:40]}. Say: what can I click."
        if len(names) > 1:
            return f"ERROR: {len(names)} things match \"{nm}\" ({'; '.join(n[:25] for n in names[:3])}). Say the exact name."
        label = names[0]
        if (RISKY.search(label) or RISKY.search(nm)) and not core.confirm(f"Click \"{label[:60]}\" in {title[:50]}?"):
            return "DENIED: you did not approve, so I did not click it."
        env.click_control(hits[0][2])
        return f"Clicked \"{label[:60]}\" in {title[:40]}."

    def copy_named(name: str) -> str:
        title, err = guard()
        if err:
            return err
        hits, _ = find(name, "", anything=True)
        names = sorted({h[0] for h in hits})
        if not hits:
            return f"ERROR: I see nothing called \"{name}\" in {title[:40]} to copy."
        if len(names) > 1:
            return f"ERROR: {len(names)} things match \"{name}\" ({'; '.join(n[:25] for n in names[:3])}). Say the exact name."
        text = env.text_of(hits[0][2])
        if SECRET_FIELD.search(hits[0][0]):
            return "BLOCKED: that is a secret box, so I do not copy it."
        if not text.strip():
            return f"ERROR: \"{names[0][:40]}\" has no text I can copy."
        env.clip_set(text)
        return f"Copied \"{text.strip()[:60]}\" to the clipboard."

    def click_here() -> str:
        title, err = guard()
        if err:
            return err
        if "avengers" in title.lower():
            return "ERROR: the AVENGERS window is in front. Point at the button in the other app, click it once so it is in front, then say it again."
        x, y = env.pointer()
        name, kind = env.under(x, y)
        label = name or kind or "what is under the pointer"
        if SECRET_FIELD.search(name):
            return f"BLOCKED: '{name[:40]}' is for a secret. I never click or fill those: do it yourself."
        if RISKY.search(name) and not core.confirm(f"Click \"{name[:60]}\" in {title[:50]}?"):
            return "DENIED: you did not approve, so I did not click it."
        env.click_at(x, y)
        return f"Clicked \"{label[:60]}\" in {title[:40]}."

    def _address():
        env.hotkey("ctrl", "l")
        sleep(0.08)
        env.hotkey("ctrl", "c")
        sleep(0.08)

    def copy_url() -> str:
        title, err = guard()
        if err:
            return err
        if not BROWSER_TITLE.search(title):
            return f"ERROR: '{title[:40]}' is not a browser, so there is no link to copy."
        marker = "\u2063avengers-marker"
        env.clip_set(marker)
        _address()
        got = env.clip_get() or ""
        env.press("esc")
        if got == marker or not got.strip():
            return "ERROR: I could not read the address of this tab."
        return f"Copied the link to the clipboard: {got.strip()[:90]}"

    def go_home() -> str:
        title, err = guard()
        if err:
            return err
        if "avengers" in title.lower():
            tool = core.TOOLS.get("lab_screen")
            return str(tool[0](screen="Home", action="open")) if tool else "ERROR: I cannot open the AVENGERS home screen."
        if not BROWSER_TITLE.search(title):
            return f"ERROR: '{title[:40]}' is not a browser, so I do not know its home page."
        old = env.clip_get()
        marker = "\u2063avengers-marker"
        try:
            env.clip_set(marker)
            _address()
            url = env.clip_get() or ""
            home = origin_of(url)
            if url == marker or not home:
                env.press("esc")
                return "ERROR: I could not read the address of this tab, so I did not move."
            if is_bank(home):
                env.press("esc")
                return "BLOCKED: that looks like a bank or payment site, so I do not move it."
            env.clip_set(home)
            env.hotkey("ctrl", "l")
            sleep(0.05)
            env.hotkey("ctrl", "v")
            sleep(0.05)
            env.press("enter")
        finally:
            env.clip_set(old or "")
        return f"Went to the home page: {home}"

    return click_here, go_home, copy_url, goto_tab, click_named, copy_named


S = {"type": "string"}
SPEC = {
    "click_here": ("Click the control under the mouse pointer in the app in front (the user points, then says 'click that'). Asks approval for send, post, delete or pay.", {}, []),
    "go_home": ("Go to the home page of the website in the browser tab in front (or the AVENGERS Home screen if AVENGERS is in front).", {}, []),
    "copy_url": ("Copy the address of the browser tab in front to the clipboard.", {}, []),
    "goto_tab": ("Switch to the browser tab (or window) with this name. name = words from the tab title.", {"name": S}, ["name"]),
    "click_named": ("Click a button, link, tab or menu item by the name on it (partial names work). kind = button, link, tab, menu or empty. Asks approval for send, post, delete or pay.", {"name": S, "kind": S}, ["name"]),
    "copy_named": ("Copy the text of a named item on screen to the clipboard.", {"name": S}, ["name"]),
}
ORDER = ("click_here", "go_home", "copy_url", "goto_tab", "click_named", "copy_named")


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
    original = core.fast_command

    def fast_command(text):
        try:
            dictating = False
            try:
                from team import voice_edit
                dictating = bool(voice_edit.STATE.active)
            except Exception:
                pass
            text = re.sub(r"^\s*(?:and then|then|and|next|after that)\s+", "", str(text or ""), flags=re.I)   # "then click the run button"
            calls = flow_fast(text, original, dictating=dictating)
            if calls and all(c[1] in core.TOOLS for c in calls):
                return calls
        except Exception as e:
            print(f"  [flow rules skipped: {e}]")
        return original(text)

    core.fast_command = fast_command
