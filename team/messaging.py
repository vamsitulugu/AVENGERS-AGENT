"""Phase 12 - MESSAGING: send a WhatsApp message or an email by voice, with your permission every time.

  "add contact amma 9876543210"               -> saved in ~/avengers_data/contacts.json (name, phone, email)
  "whatsapp amma hi, I will be late"          -> asks permission, then opens the WhatsApp chat with the text already typed
  "send whatsapp to ravi saying meeting at 5"
  "amma ki whatsapp lo hi ani pampu"          -> Tenglish works too
  "email ravi subject stock saying please send the bill"   -> asks permission, then sends (or opens your mail app, see below)
  "show contacts" / "remove contact amma"

SAFETY (on purpose):
  * Nothing is ever sent without your approval: the Lab shows the full message and an Approve button (voice yes/no is NOT accepted).
  * WhatsApp opens with the text typed in. By default YOU press Enter. AVENGERS_WA_AUTOSEND=1 lets the agent press Enter,
    but only if the window in front really is WhatsApp.
  * Email: if you set AVENGERS_SMTP_HOST / AVENGERS_SMTP_USER / AVENGERS_SMTP_PASS (use an app password, never your real one) it is sent
    directly; otherwise your mail app opens with the mail ready and you press Send. The password is only read from the environment.
  * Phone numbers without a country code get AVENGERS_COUNTRY_CODE (default 91).
AVENGERS_MESSAGING=0 turns this module off.
"""
import difflib
import json
import os
import re
import smtplib
import time
import urllib.parse
from email.message import EmailMessage

COUNTRY = os.environ.get("AVENGERS_COUNTRY_CODE", "91")
ME_WORDS = {"me", "myself", "my self", "self", "my number", "my own number", "my chat", "you"}
# Phase 50: "this number", "same number", "the last contact" mean the person you messaged or saved most recently.
LAST_WORDS = {"this", "that", "same", "the same", "this one", "that one", "him", "her", "them", "last", "the last", "previous", "the previous"}
LAST = {"phone": ""}
_GREET_FIX = {"high": "hi", "hii": "hi", "hiii": "hi", "hai": "hi", "hay": "hi", "hye": "hi", "i": "hi", "hi there": "hi there"}


def fix_greeting(msg):
    """The speech model hears 'hi' as 'high' / 'hai'. 'high message' = a 'hi' message. Real sentences are left alone."""
    m = re.sub(r"\s+", " ", str(msg or "").strip(" .,!?\"'")).lower()
    m = re.sub(r"\s+(?:messages?|texts?)$", "", m)
    return _GREET_FIX.get(m, str(msg or "").strip()) if m in _GREET_FIX and m != "i" else str(msg or "").strip()


# ------------------------------------------------------------------ pure helpers (unit-tested)
def normalize_phone(raw, country=None):
    """'98765 43210' -> '919876543210'; '+44 7700 900123' stays 44...; too short/long -> ''."""
    s = str(raw or "").strip()
    digits = re.sub(r"\D", "", s)
    cc = re.sub(r"\D", "", country or COUNTRY)
    if s.startswith("+"):
        pass
    elif digits.startswith("00"):
        digits = digits[2:]
    elif len(digits) == 10:
        digits = cc + digits
    elif len(digits) == 11 and digits.startswith("0"):
        digits = cc + digits[1:]
    return digits if 10 <= len(digits) <= 15 else ""


def valid_email(addr):
    return bool(re.fullmatch(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", str(addr or "").strip()))


def find_contact(book, name):
    """Exact name first, then a close spelling ('amma' ~ 'ammaa'). -> (key, entry) or (None, None)."""
    n = re.sub(r"\s+", " ", str(name or "").strip().lower())
    if not n:
        return None, None
    if n in book:
        return n, book[n]
    close = difflib.get_close_matches(n, list(book), n=1, cutoff=0.78)
    return (close[0], book[close[0]]) if close else (None, None)


def whatsapp_url(phone, text):
    return f"whatsapp://send?phone={phone}&text={urllib.parse.quote(text)}"


def whatsapp_web_url(phone, text):
    return f"https://wa.me/{phone}?text={urllib.parse.quote(text)}"


def mailto_url(to, subject, body):
    return f"mailto:{to}?subject={urllib.parse.quote(subject)}&body={urllib.parse.quote(body)}"


def preview(kind, to, text, subject=""):
    body = text if len(text) <= 300 else text[:300] + "..."
    if kind == "email":
        return f"Send this EMAIL to {to}?\nSubject: {subject or '(none)'}\n\n{body}"
    return f"Send this WHATSAPP message to {to}?\n\n{body}"


# ------------------------------------------------------------------ tools
def _foreground_title():
    try:
        import ctypes
        u = ctypes.windll.user32
        h = u.GetForegroundWindow()
        buf = ctypes.create_unicode_buffer(256)
        u.GetWindowTextW(h, buf, 256)
        return buf.value
    except Exception:
        return ""


def _startfile(target):
    os.startfile(target)   # Windows only


def make_tools(core, opener=None, smtp_factory=None, press_enter=None, foreground=None, wait=None, check_left=None):
    """Everything that touches the outside world is injectable, so the tests send nothing."""
    def _book_path():
        return core.DATA_DIR / "contacts.json"

    def _load():
        try:
            return json.loads(_book_path().read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _save(book):
        core.DATA_DIR.mkdir(parents=True, exist_ok=True)
        _book_path().write_text(json.dumps(book, ensure_ascii=False, indent=1), encoding="utf-8")

    def contact_add(name: str, phone: str = "", email: str = "") -> str:
        key = re.sub(r"\s+", " ", str(name or "").strip().lower())
        if not key:
            return "ERROR: whose contact is it?"
        ph = normalize_phone(phone) if phone else ""
        if phone and not ph:
            return "ERROR: that phone number does not look right. Say it with all 10 digits."
        if email and not valid_email(email):
            return "ERROR: that email address does not look right."
        if not ph and not email:
            return "ERROR: give me a phone number or an email."
        book = _load()
        entry = book.get(key, {})
        if ph:
            entry["phone"] = ph
        if email:
            entry["email"] = email.strip()
        book[key] = entry
        _save(book)
        if ph:
            LAST["phone"] = ph
        return f"Saved {key}" + (f" with number {ph}" if ph else "") + (f" and email {email.strip()}" if email else "") + "."

    def contact_list() -> str:
        book = _load()
        if not book:
            return "No contacts yet. Say: add contact amma 9876543210."
        return "Contacts: " + "; ".join(f"{k} ({v.get('phone', 'no phone')})" for k, v in sorted(book.items()))

    def contact_remove(name: str) -> str:
        book = _load()
        key, _ = find_contact(book, name)
        if not key:
            return f"I do not have a contact called {name}."
        del book[key]
        _save(book)
        return f"Removed {key} from your contacts."

    def _resolve(to, field):
        """-> (display name, value) or raises ValueError with a sentence to say."""
        t = str(to or "").strip()
        if field == "phone" and re.sub(r"\s+(?:number|contact|person|chat)$", "", t.lower()) in LAST_WORDS:
            if not LAST["phone"]:
                raise ValueError("Which number, boss? I have not messaged or saved anyone yet this session. Say the 10 digits or a contact name.")
            return LAST["phone"], LAST["phone"]
        if field == "phone" and t.lower() in ME_WORDS:
            _k, entry = find_contact(_load(), "me")
            mine = (entry or {}).get("phone") or normalize_phone(os.environ.get("AVENGERS_MY_NUMBER", ""))
            if not mine:
                raise ValueError("I do not know your own number yet. Say: add contact me <your number>.")
            LAST["phone"] = mine
            return "you", mine
        if field == "phone":
            direct = normalize_phone(t) if re.search(r"\d{8,}", t) else ""
            if direct:
                LAST["phone"] = direct
                return direct, direct
        else:
            if valid_email(t):
                return t, t
        key, entry = find_contact(_load(), t)
        if not key:
            raise ValueError(f"I do not have a contact called {t}. Say: add contact {t or 'name'} <number>.")
        if not entry.get(field):
            raise ValueError(f"{key} has no {field} saved. Say: add contact {key} <{field}>.")
        if field == "phone":
            LAST["phone"] = entry[field]
        return key, entry[field]

    def whatsapp_send(to: str, message: str) -> str:
        msg = fix_greeting(message)
        if not msg:
            return "ERROR: what should the message say?"
        try:
            name, phone = _resolve(to, "phone")
        except ValueError as e:
            return f"ERROR: {e}"
        if not core.confirm(preview("whatsapp", f"{name} ({phone})" if name != phone else phone, msg)):
            return "DENIED: you did not approve, so nothing was sent."
        try:
            if opener:
                opener(whatsapp_url(phone, msg))
            elif os.environ.get("AVENGERS_WA_DESKTOP") == "1":
                _startfile(whatsapp_url(phone, msg))
            else:   # straight into your logged-in WhatsApp Web chat with the text typed in
                import webbrowser
                webbrowser.open(f"https://web.whatsapp.com/send?phone={phone}&text={urllib.parse.quote(msg)}")
        except Exception as e:
            return f"ERROR: could not open WhatsApp ({type(e).__name__})."
        if os.environ.get("AVENGERS_WA_AUTOSEND", "1") != "0":
            sleep = wait or time.sleep
            for _ in range(20):   # the browser tab needs a moment
                sleep(1)
                if "whatsapp" in (foreground or _foreground_title)().lower():
                    break
            else:
                return f"WhatsApp is open for {name} with your message typed in, but I did not press Enter because WhatsApp was not in front. Press Enter to send."
            sleep(5)   # the chat itself needs a few seconds to load and put the cursor in the message box
            for attempt in range(2):
                if "whatsapp" not in (foreground or _foreground_title)().lower():
                    return f"WhatsApp is open for {name} with your message typed in, but I did not press Enter because WhatsApp was not in front. Press Enter to send."
                (press_enter or _enter)()
                sleep(2)
                left = (check_left or _message_still_typed)(msg)
                if left is False:
                    return f"Sent your WhatsApp message to {name} (checked: the message box is empty again)."
                if left is None:
                    return f"Sent your WhatsApp message to {name} (I pressed Enter; I could not check the box, so look at the chat to be sure)."
                sleep(3)   # still in the box: the chat was not ready, try once more
            return f"NOT CONFIRMED: the message is still in the WhatsApp box for {name}. Press Enter yourself."
        return f"WhatsApp is open for {name} with your message typed in. Press Enter to send it."

    def email_send(to: str, body: str, subject: str = "") -> str:
        text = str(body or "").strip()
        if not text:
            return "ERROR: what should the email say?"
        try:
            name, addr = _resolve(to, "email")
        except ValueError as e:
            return f"ERROR: {e}"
        if not core.confirm(preview("email", f"{name} <{addr}>" if name != addr else addr, text, subject)):
            return "DENIED: you did not approve, so nothing was sent."
        host, user, pw = (os.environ.get(k, "") for k in ("AVENGERS_SMTP_HOST", "AVENGERS_SMTP_USER", "AVENGERS_SMTP_PASS"))
        if host and user and pw:
            m = EmailMessage()
            m["From"], m["To"], m["Subject"] = user, addr, subject or "(no subject)"
            m.set_content(text)
            try:
                port = int(os.environ.get("AVENGERS_SMTP_PORT", "587"))
                with (smtp_factory or smtplib.SMTP)(host, port, timeout=20) as s:
                    s.starttls()
                    s.login(user, pw)
                    s.send_message(m)
            except Exception as e:
                return f"ERROR: the email was not sent ({type(e).__name__}). Check the SMTP settings."
            return f"Email sent to {name}."
        try:
            (opener or _startfile)(mailto_url(addr, subject, text))
        except Exception as e:
            return f"ERROR: could not open your mail app ({type(e).__name__})."
        return f"Your mail app is open with the email to {name} ready. Press Send."

    return contact_add, contact_list, contact_remove, whatsapp_send, email_send


def _enter():
    import ctypes
    u = ctypes.windll.user32
    u.keybd_event(0x0D, 0, 0, 0)
    time.sleep(0.05)
    u.keybd_event(0x0D, 0, 2, 0)


def _message_still_typed(msg):
    """True = the text is still in the message box (not sent), False = box no longer holds it, None = cannot tell."""
    try:
        import ctypes
        from team import screen_mind
        hwnd = ctypes.windll.user32.GetForegroundWindow()
        groups = screen_mind.uia_groups(hwnd, seconds=2.5)
        boxes = groups.get("Fields", [])
        if not groups:
            return None
        return any(msg.strip().lower() == str(b).strip().lower() for b in boxes)
    except Exception:
        return None


S = {"type": "string"}
SPEC = {
    "contact_add": ("Save a contact: name plus phone and/or email.", {"name": S, "phone": S, "email": S}, ["name"]),
    "contact_list": ("List the saved contacts.", {}, []),
    "contact_remove": ("Remove a saved contact.", {"name": S}, ["name"]),
    "whatsapp_send": ("Send a WhatsApp message to a saved contact or a phone number. Always asks the user first. Never invent the message.", {"to": S, "message": S}, ["to", "message"]),
    "email_send": ("Send an email to a saved contact or an address. Always asks the user first. Never invent the text.", {"to": S, "body": S, "subject": S}, ["to", "body"]),
}
# whatsapp_send / email_send are RULE-ONLY: only a clear sentence ("whatsapp amma hi") can start them, never the model, because a model once
# invented a phone number and a message on its own. The two contact tools the model may still use are harmless.
RULE_ONLY = ("whatsapp_send", "email_send")
HEROES = {"CAPTAIN": [n for n in SPEC if n not in RULE_ONLY]}
ROUTE_RULES = [
    ("CAPTAIN", r"\b(whats ?app|e-?mail|contacts?)\b"),
]

# ------------------------------------------------------------------ strict rules
_NAME = r"([A-Za-z][A-Za-z .'-]{0,30}?)"
_PHONE = r"(\+?[\d][\d \-]{7,16}\d)"
_ADD = re.compile(rf"^(?:add|save|new|create)\s+(?:a\s+)?contact\s+{_NAME}\s*(?:,|number|phone|is|:|-)?\s*{_PHONE}(?:\s*(?:,|and|email|mail)?\s*([\w.+-]+@[\w.-]+\.\w+))?$", re.I)
_ADD_MAIL = re.compile(rf"^(?:add|save|new|create)\s+(?:a\s+)?contact\s+{_NAME}\s*(?:,|email|mail|is|:|-)?\s*([\w.+-]+@[\w.-]+\.\w+)$", re.I)
_LIST = re.compile(r"^(?:show|list|what are|read)\s+(?:me\s+)?(?:my\s+)?contacts?$|^my contacts$", re.I)
_REMOVE = re.compile(rf"^(?:remove|delete|forget)\s+(?:the\s+)?contact\s+{_NAME}$", re.I)
_WA_1 = re.compile(rf"^(?:send\s+(?:a\s+)?)?(?:whats ?app)(?:\s+message)?\s+(?:to\s+)?{_NAME}\s*(?::|saying|that says|say)\s+(.+)$", re.I)
_WA_PLAIN = re.compile(r"^(?:send\s+(?:a\s+)?)?(?:whats ?app)(?:\s+message)?\s+(?:to\s+)?(\w+)\s*,?\s+(.+)$", re.I)
_WA_2 = re.compile(rf"^(?:message|text|msg)\s+{_NAME}\s+on\s+whats ?app\s*(?::|saying|that|say)?\s+(.+)$", re.I)
_WA_3 = re.compile(rf"^(?:send|write)\s+(?:a\s+)?(?:message|text)\s+to\s+{_NAME}\s+on\s+whats ?app\s*(?::|saying|that|say)?\s+(.+)$", re.I)
_WA_TE = re.compile(rf"^{_NAME}\s+ki\s+(?:whats ?app\s+(?:lo\s+)?)?(.+?)\s+ani\s+(?:pamp\w*|pett\w*|cheppu|chepp\w*)(?:\s+(?:in\s+)?whats ?app)?$", re.I)
_MAIL = re.compile(rf"^(?:send\s+(?:an?\s+)?)?e-?mail\s+(?:to\s+)?([\w.+-]+@[\w.-]+\.\w+|[A-Za-z][A-Za-z .'-]{{0,30}}?)(?:\s+(?:with\s+)?subject\s+(.+?))?\s*(?:,|:|saying|that says|say|message|body)\s*(.+)$", re.I)


_NUM_ANY = re.compile(r"\+?\d[\d \-]{8,15}\d")
_WA_FREE = [
    re.compile(r"^(?:in|on|via|using)\s+(?:my\s+)?whats ?app\s*,?\s*(?:please\s+)?(?:send|text|message)\s+(?:a\s+|an\s+)?(.+?)(?:\s+(?:message|text))?(?:\s+(?:to|for)\s+(.+))?$", re.I),
    re.compile(r"^(?:send|text)\s+(?:a\s+|an\s+)?(.+?)(?:\s+(?:message|text))?\s+(?:to|for)\s+(.+?)\s+(?:in|on|via|through|using)\s+(?:my\s+)?whats ?app$", re.I),
    re.compile(r"^(?:send|text)\s+(?:a\s+|an\s+)?(.+?)(?:\s+(?:message|text))?\s+(?:in|on|via|through|using)\s+(?:my\s+)?whats ?app(?:\s+(?:to|for)\s+(.+))?$", re.I),
    re.compile(r"^whats ?app\s+(?:message\s+)?(?:to\s+)?(me|myself)\s*,?\s+(.+)$", re.I),
]


# no app named, but the target is a phone number or "this number": WhatsApp is the only thing a bare number can mean here
_WA_NUMBER = re.compile(r"^(?:send|text)\s+(?:a\s+|an\s+)?(.+?)(?:\s+(?:messages?|texts?))?\s+(?:to|for)\s+((?:this|that|the same|same|last|previous)\s+number|\+?\d[\d \-]{8,15}\d)$", re.I)


def wa_free(t):
    """Free phrasing -> (target, message) or None. target = a phone number, a contact name, or 'me'."""
    for i, rx in enumerate(_WA_FREE):
        m = rx.match(t)
        if not m:
            continue
        msg, tgt = (m.group(2), m.group(1)) if i == 3 else (m.group(1), m.group(2) if m.lastindex and m.lastindex >= 2 else "")
        msg = (msg or "").strip(" \"'")
        tgt = re.sub(r"\(\s*you\s*\)|\bchat\b|'s\b", " ", tgt or "", flags=re.I)
        if not re.match(r"^(?:this|that|same|the same|last|previous)\b", tgt.strip(), re.I):
            tgt = re.sub(r"\bnumber\b|\bcontact\b", " ", tgt, flags=re.I)
        tgt = re.sub(r"\s+", " ", tgt).strip(" ,.")
        num = _NUM_ANY.search(tgt)
        if num:
            tgt = num.group(0).strip()
        elif tgt.lower() in ME_WORDS or not tgt:
            tgt = "me"
        if msg:
            return tgt, fix_greeting(msg)
    m = _WA_NUMBER.match(t)
    if m:
        tgt = m.group(2).strip()
        num = _NUM_ANY.search(tgt)
        return (num.group(0).strip() if num else "this"), fix_greeting(m.group(1))
    return None


def message_fast(text):
    t = text.strip().rstrip(".!")
    m = _ADD.match(t)
    if m:
        args = {"name": m.group(1).strip(), "phone": m.group(2).strip()}
        if m.group(3):
            args["email"] = m.group(3)
        return ("CAPTAIN", "contact_add", args)
    m = _ADD_MAIL.match(t)
    if m:
        return ("CAPTAIN", "contact_add", {"name": m.group(1).strip(), "email": m.group(2)})
    if _LIST.match(t):
        return ("CAPTAIN", "contact_list", {})
    m = _REMOVE.match(t)
    if m:
        return ("CAPTAIN", "contact_remove", {"name": m.group(1).strip()})
    for rx in (_WA_1, _WA_2, _WA_3, _WA_TE, _WA_PLAIN):
        m = rx.match(t)
        if m and m.group(2).strip():
            return ("CAPTAIN", "whatsapp_send", {"to": m.group(1).strip(), "message": m.group(2).strip()})
    wf = wa_free(t)
    if wf:
        return ("CAPTAIN", "whatsapp_send", {"to": wf[0], "message": wf[1]})
    m = _MAIL.match(t)
    if m:
        args = {"to": m.group(1).strip(), "body": m.group(3).strip()}
        if m.group(2):
            args["subject"] = m.group(2).strip()
        return ("CAPTAIN", "email_send", args)
    return None


def install(core):
    funcs = dict(zip(("contact_add", "contact_list", "contact_remove", "whatsapp_send", "email_send"), make_tools(core)))
    for name, (desc, props, req) in SPEC.items():
        core.TOOLS[name] = (funcs[name], core._tool(name, desc, props, req))
    for hero, names in HEROES.items():
        for n in names:
            if hero in core.SPECIALISTS and n not in core.SPECIALISTS[hero]["tools"]:
                core.SPECIALISTS[hero]["tools"].append(n)
    core.SELF_EXPLAINING |= set(SPEC)
    core.DISPLAY_TOOLS |= set(SPEC)
    for i, rule in enumerate(ROUTE_RULES):
        core.ROUTE_RULES.insert(1 + i, rule)
    core.RULE_ONLY_TOOLS |= set(RULE_ONLY)
    core.BRAIN_GROUPS["messages"] = [n for n in SPEC if n not in RULE_ONLY]
    core.BRAIN_KEYWORDS["messages"] = r"\b(whats ?app|e-?mail|mail|contacts?|message|text him|text her)\b"
