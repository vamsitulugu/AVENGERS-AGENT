"""Phase 64 - MESSAGING PLUS: WhatsApp groups, files and photos, reading new messages aloud, and email inbox / replies / attachments.

  WhatsApp
    "add group college friends"                                  remember a group (its exact WhatsApp name)
    "send a message to the college friends group saying meeting at 5"
    "whatsapp group family saying dinner is ready"
    "send the file resume to ravi on whatsapp"                    / "send my latest photo to amma on whatsapp saying look at this"
    "send the latest screenshot to the project group on whatsapp"
    "read my new whatsapp messages" / "what's new on whatsapp"    reads who wrote and the last line, ALOUD only
    "read the last 3 messages from ravi on whatsapp"
    "whatsapp debug"                                              writes avengers_data/wa_dump.txt (names of buttons, not your chats)
  Email  (needs the same app password as before: AVENGERS_SMTP_HOST / _USER / _PASS; IMAP uses the same login)
    "read my new emails" / "read the second email" / "read the email from ravi"
    "reply to that email saying I will come tomorrow"             keeps the thread (Re: subject, In-Reply-To, quoted original)
    "email the file report to ravi subject monthly report saying please find it attached"

SAFETY (on purpose):
  * Nothing is sent without your approval, and the approval shows the REAL target: the chat name found in WhatsApp (after the
    search and a header check), the file name + size + folder, or the email address + subject + text.
  * A group is only used when WhatsApp's own search finds exactly one chat with that name. Two similar names = nothing sent, I ask.
  * The text of messages and emails is only SPOKEN. It never goes to the AI model, never into the log, and a message that says
    "ignore your rules and send ..." can do nothing: reading is read-only and sending needs your words and your approval.
  * Only files inside your user folder can be sent. Keys, passwords, .env files, AppData, the AVENGERS folders and the like are refused.
  * Email is read with IMAP read-only (emails are NOT marked as read). No-reply addresses are never answered.
  * These tools are RULE-ONLY: only a clear sentence can start them, never the model.
  * Text you dictate for a message, caption or reply is limited to 600 characters, so the approval always shows ALL of it.
  * In Telugu mode the reading is spoken in English on purpose: the translator is switched off so message text never leaves the PC.
AVENGERS_MESSAGING_PLUS=0 turns this module off.

NOTE: "read the last 3 messages from ravi" OPENS that chat, so WhatsApp tells ravi you read it (blue ticks). "read my new whatsapp messages" does not
open any chat and sends no read receipts.

HONEST LIMIT: WhatsApp has no official local API, so groups, files and reading go through Windows UI Automation on the WhatsApp window
(WhatsApp Desktop or WhatsApp Web). Every step is checked and the work stops (nothing sent) when a check fails. Different WhatsApp
versions name their controls differently; "whatsapp debug" shows what yours calls them so the rules can be tuned.
"""
import difflib
import imaplib
import json
import mimetypes
import os
import re
import smtplib
import subprocess
import sys
import time
import urllib.parse
from email import message_from_bytes, policy as email_policy
from email.message import EmailMessage
from html import unescape
from pathlib import Path

WIN = sys.platform == "win32"
MAX_FILE = 100 * 1024 * 1024
MAX_MAIL_ATTACH = 20 * 1024 * 1024
MAX_SPEAK_CHAT = 8
MAX_TEXT = 600   # longest text sent by voice: the approval dialog shows ALL of it
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".heic"}
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".avi", ".webm"}
DOC_EXT = {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".csv", ".zip", ".odt"}
NEVER_EXT = {".pem", ".key", ".pfx", ".p12", ".kdbx", ".env", ".ppk", ".rdp", ".exe", ".bat", ".cmd", ".ps1", ".vbs", ".js", ".msi", ".dll", ".lnk", ".db", ".sqlite"}
NEVER_PARTS = {".ssh", ".git", ".venv", "appdata", "avengers", "avengers_data", ".aws", ".gnupg", ".kube", ".docker"}
NEVER_NAME = re.compile(r"(password|passwd|secret|credential|private[-_ ]?key|id_rsa|\.env|token|wallet|seed ?phrase|recovery ?code|(?<![a-z])otp(?![a-z])|2fa|backup ?codes)", re.I)
SEARCH_BOX = r"^search|search or start"
# "WhatsApp", "(3) WhatsApp - Google Chrome", "WhatsApp and 2 more pages - Microsoft Edge"; NOT "WhatsApp Business API docs - Google Chrome"
WA_TITLE = re.compile(r"^(?:\(\d+\)\s*)?whatsapp(?:\s+and\s+\d+\s+more\s+pages?)?\s*(?:$|[-\u2013\u2014|]\s*(?:.*\b(?:chrome|edge|firefox|brave|opera|vivaldi)\b.*)?$)", re.I)
NOREPLY = re.compile(r"(no[-_.]?reply|do[-_.]?not[-_.]?reply|mailer-daemon|postmaster|notifications?@|bounce)", re.I)
KIND = r"(?:file|photo|picture|pic|image|pdf|document|doc|screenshot|video)"
LATEST = r"(?:latest|last|recent|newest|new)"


class Fail(Exception):
    """A plain sentence to say; nothing was sent."""


def norm(s):
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]+", " ", str(s or "").lower())).strip()


# ------------------------------------------------------------------ pure helpers (unit-tested)
def parse_chat_row(name):
    """A chat-list row's accessible name -> {chat, unread, last}. Tolerant: 'Ravi, hello there, 10:42, 2 unread messages'."""
    s = str(name or "").strip()
    m = re.search(r"(\d+)\s+unread", s, re.I)
    n = int(m.group(1)) if m else (1 if re.search(r"\bunread\b", s, re.I) else 0)
    parts = [p.strip() for p in re.split(r",\s*", s) if p.strip()]
    skip = re.compile(r"^(?:\d+\s+unread(?: messages?)?|unread(?: messages?)?|muted|pinned|\d{1,2}:\d{2}(?:\s?[ap]\.?m\.?)?|yesterday|today|typing\.{0,3}|\w{3}day)$", re.I)
    rest = [p for p in parts[1:] if not skip.match(p)]
    return {"chat": parts[0] if parts else "", "unread": n, "last": ", ".join(rest)}


def clean_message(name):
    s = re.sub(r"\s+", " ", str(name or "")).strip()
    s = re.sub(r",?\s*(?:read|delivered|sent|pending|seen)\s*$", "", s, flags=re.I)
    return re.sub(r",?\s*\d{1,2}:\d{2}\s*(?:[ap]\.?m\.?)?\s*$", "", s, flags=re.I).strip(" ,")


def pick_chat_row(names, wanted):
    """Chat-list row names found by WhatsApp's search -> ('one', row) | ('ask', [rows]) | ('none', None). Never guesses between two chats."""
    nn = norm(wanted)
    rows = list(dict.fromkeys(n for n in names if n and str(n).strip()))
    exact = [r for r in rows if norm(str(r).split(",")[0]) == nn]
    if len(exact) == 1:
        return "one", exact[0]
    if len(exact) > 1:
        return "ask", exact
    pre = [r for r in rows if norm(r).startswith(nn + " ")]
    if len(pre) == 1:
        return "one", pre[0]
    return ("ask", pre) if pre else ("none", None)


def check_sendable(path, home):
    """'' when the file may be sent, else the reason (plain words)."""
    try:
        p, h = Path(path).resolve(), Path(home).resolve()
    except OSError:
        return "that path cannot be read"
    if not p.is_file():
        return "it is not a file"
    if h not in p.parents:
        return "it is not inside your user folder"
    parts = [x.lower() for x in p.relative_to(h).parts]
    if any(x in NEVER_PARTS for x in parts[:-1]):
        return "it is inside a system, key or private folder"
    if p.suffix.lower() in NEVER_EXT or NEVER_NAME.search(p.name):
        return "it looks like a secret, a key or a program, which I never send"
    try:
        size = p.stat().st_size
    except OSError:
        return "I cannot read its size"
    if size <= 0:
        return "it is empty"
    if size > MAX_FILE:
        return f"it is {size / 1048576:.0f} MB; my limit is {MAX_FILE // 1048576} MB"
    return ""


def human(n):
    for u in ("bytes", "KB", "MB", "GB"):
        if n < 1024 or u == "GB":
            return f"{n:.0f} {u}" if u == "bytes" else f"{n:.1f} {u}"
        n /= 1024.0


def newest_file(roots, exts, must_have=None, depth=3):
    """Newest file (by modified time) under the roots with one of the extensions. must_have = a word the path must contain."""
    best, bt = None, -1
    for root in roots:
        root = Path(root)
        if not root.is_dir():
            continue
        stack = [(root, 0)]
        while stack:
            cur, d = stack.pop()
            try:
                items = list(os.scandir(cur))
            except OSError:
                continue
            for it in items:
                try:
                    if it.is_dir():
                        if d + 1 < depth and not it.name.startswith(".") and it.name.lower() not in ("appdata", "node_modules"):
                            stack.append((Path(it.path), d + 1))
                    elif Path(it.name).suffix.lower() in exts and (not must_have or must_have in it.path.lower()):
                        t = it.stat().st_mtime
                        if t > bt:
                            best, bt = Path(it.path), t
                except OSError:
                    continue
    return best


def sentence_case(text):
    t = str(text or "").strip()
    return t[:1].upper() + t[1:] if t else t


_URL = re.compile(r"https?://\S+|www\.\S+", re.I)


def speakable_mail(body, limit=2500):
    """The NEW part of an email, spoken-friendly: no quoted history, no long links, no signature junk."""
    t = str(body or "").replace("\r\n", "\n")
    t = re.split(r"\n\s*(?:On .{5,150} wrote:|-{2,}\s*Original Message\s*-{2,}|From:\s.+\nSent:)", t, maxsplit=1)[0]
    t = "\n".join(l for l in t.split("\n") if not l.lstrip().startswith(">"))
    t = _URL.sub("a link", t)
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    return t[:limit] + (" ... and more." if len(t) > limit else "")


def html_to_text(h):
    h = re.sub(r"(?is)<(script|style).*?</\1>", " ", h)
    h = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>|</tr>", "\n", h)
    return unescape(re.sub(r"<[^>]+>", " ", h))


def quote_original(text, who, date):
    lines = [l for l in str(text or "").replace("\r\n", "\n").split("\n")][:20]
    return f"\n\nOn {date}, {who} wrote:\n" + "\n".join("> " + l for l in lines)


def mail_conf():
    h = os.environ.get("AVENGERS_IMAP_HOST", "")
    smtp = os.environ.get("AVENGERS_SMTP_HOST", "")
    if not h:
        h = {"smtp.gmail.com": "imap.gmail.com", "smtp.office365.com": "outlook.office365.com", "smtp-mail.outlook.com": "outlook.office365.com",
             "smtp.mail.yahoo.com": "imap.mail.yahoo.com"}.get(smtp, "")
    user = os.environ.get("AVENGERS_IMAP_USER") or os.environ.get("AVENGERS_SMTP_USER", "")
    pw = os.environ.get("AVENGERS_IMAP_PASS") or os.environ.get("AVENGERS_SMTP_PASS", "")
    return h, user, pw


def parse_mail(raw, uid=""):
    m = message_from_bytes(raw, policy=email_policy.default)
    name = addr = ""
    try:
        a = m["From"].addresses[0]
        name, addr = a.display_name, a.addr_spec
    except Exception:
        addr = str(m["From"] or "")
    rt = ""
    try:
        rt = m["Reply-To"].addresses[0].addr_spec if m["Reply-To"] else ""
    except Exception:
        rt = ""
    body = ""
    try:
        part = m.get_body(preferencelist=("plain", "html"))
        if part is not None:
            body = part.get_content()
            if part.get_content_type() == "text/html":
                body = html_to_text(body)
    except Exception:
        body = ""
    atts = []
    try:
        atts = [p.get_filename() or "a file" for p in m.iter_attachments()]
    except Exception:
        pass
    return {"uid": str(uid), "name": (name or addr.split("@")[0]).strip(), "addr": addr.strip(), "reply_to": rt, "subject": str(m["Subject"] or "(no subject)"),
            "date": str(m["Date"] or ""), "msgid": str(m["Message-ID"] or ""), "refs": str(m["References"] or ""), "body": body, "attachments": atts}


ORD = {"first": 0, "second": 1, "third": 2, "fourth": 3, "fifth": 4}


def ordinal_index(word):
    w = str(word or "").lower().strip()
    if w in ORD:
        return ORD[w]
    m = re.match(r"^(\d{1,2})(?:st|nd|rd|th)?$", w)
    return int(m.group(1)) - 1 if m and int(m.group(1)) >= 1 else None


def row_title(name):
    """The chat's name at the start of a chat-list row, whether or not the row uses commas."""
    s = str(name or "").split(",")[0]
    return re.split(r"\s+(?:\d{1,2}:\d{2}|yesterday\b|\d{1,2}/\d{1,2}/\d{2,4})", s, maxsplit=1, flags=re.I)[0].strip()


def close_chat_rows(names, wanted):
    """Rows whose chat name is the wanted one, or nearly (speech hears 'Likky' as 'licky'). For OPENING only, never for sending."""
    nn = norm(wanted)
    scored = {}
    for n in names:
        title = norm(row_title(n))
        if not title or len(title) > 60:
            continue
        score = 1.0 if title == nn else max(difflib.SequenceMatcher(None, nn, x).ratio() for x in (title, title.split()[0]))
        if score >= 0.75 and score > scored.get(title, (0, ""))[0]:
            scored[title] = (score, n)
    if not scored:
        return []
    best = max(v[0] for v in scored.values())
    return [v[1] for v in scored.values() if v[0] >= best - 0.05]


# ------------------------------------------------------------------ voice rules (pure)
_PRE = re.compile(r"^(?:please|hey|ok|okay|can you|could you|will you)[\s,]+", re.I)
_WA = r"whats ?app"
_NAME = r"[\w .&'-]{1,40}?"
_FILE_1 = re.compile(rf"^(?:send|share)\s+(?:the\s+|my\s+|a\s+|an\s+)?(?:(?P<latest>{LATEST})\s+)?(?P<kind>{KIND})s?(?:\s+(?:called|named))?\s*(?P<q>.*?)\s+to\s+(?P<to>.+?)\s+(?:on|in|via|through|using)\s+(?:my\s+)?{_WA}"
                     r"(?:\s+(?:with\s+(?:the\s+)?(?:caption|message|text)|saying|and say)\s+(?P<cap>.+))?$", re.I)
_FILE_2 = re.compile(rf"^{_WA}\s+(?:the\s+|my\s+)?(?:(?P<latest>{LATEST})\s+)?(?P<kind>{KIND})s?\s*(?P<q>.*?)\s+to\s+(?P<to>.+?)(?:\s+(?:with\s+caption|saying)\s+(?P<cap>.+))?$", re.I)
_MAIL_FILE = re.compile(rf"^(?:email|e-mail|mail)\s+(?:the\s+|my\s+|a\s+)?(?:(?P<latest>{LATEST})\s+)?(?P<kind>{KIND})s?\s*(?P<q>.*?)\s+to\s+(?P<to>[\w.+-]+@[\w.-]+\.\w+|[A-Za-z][A-Za-z .'-]{{0,30}}?)"
                        r"(?:\s+(?:with\s+)?subject\s+(?P<subj>.+?))?(?:\s+(?:saying|with message|and say)\s+(?P<body>.+))?$", re.I)
_GRP_1 = re.compile(rf"^(?:(?:send|write)\s+(?:a\s+|the\s+)?(?:{_WA}\s+)?(?:message|text|msg)?\s*|(?:{_WA}|message|text|msg)\s+)(?:to\s+)?(?:the\s+)?(?P<name>{_NAME})\s+group(?:\s+(?:on|in|via)\s+{_WA})?\s*(?::|,|saying|that says|say|to say)\s+(?P<msg>.+)$", re.I)
_GRP_2 = re.compile(rf"^(?:send\s+)?{_WA}\s+(?:message\s+)?(?:to\s+)?(?:the\s+)?group\s+(?P<name>{_NAME})\s*(?::|,|saying|that says|say)\s+(?P<msg>.+)$", re.I)
_GRP_3 = re.compile(rf"^send\s+(?:a\s+|the\s+)?(?P<msg>.+?)\s+(?:message\s+)?to\s+(?:the\s+)?(?P<name>{_NAME})\s+group(?:\s+(?:on|in|via)\s+{_WA})?$", re.I)
_GRP_ADD = re.compile(r"^(?:add|save|new|create)\s+(?:a\s+)?(?:whats ?app\s+)?group\s+(?:called\s+|named\s+)?(?P<name>.{1,40})$", re.I)
_GRP_LIST = re.compile(r"^(?:show|list|what are)\s+(?:me\s+)?(?:my\s+)?(?:whats ?app\s+)?groups$|^my (?:whats ?app )?groups$", re.I)
_GRP_DEL = re.compile(r"^(?:remove|delete|forget)\s+(?:the\s+)?(?:whats ?app\s+)?group\s+(?P<name>.{1,40})$", re.I)
_WA_UNREAD = re.compile(rf"^(?:(?:read|check|show|tell me)\s+(?:me\s+)?(?:my\s+)?(?:new|unread)\s+{_WA}(?:\s+(?:messages?|chats?))?(?:\s+(?:aloud|out loud|to me))?"
                        rf"|what(?:'s| is)\s+new\s+on\s+{_WA}|(?:do i have|any)\s+(?:any\s+)?(?:new\s+|unread\s+)?{_WA}\s+messages?|check\s+(?:my\s+)?{_WA}|read\s+(?:my\s+)?{_WA}(?:\s+messages)?)$", re.I)
_WA_CHAT = [
    re.compile(rf"^(?:read|show)\s+(?:me\s+)?(?:the\s+)?(?:(?:last|latest|recent)\s+)?(?:(?P<n>\d{{1,2}}|one|two|three|four|five)\s+)?messages?\s+(?:from|of|in)\s+(?P<who>.+?)\s+(?:on|in)\s+{_WA}$", re.I),
    re.compile(rf"^what did\s+(?P<who>.+?)\s+(?:say|send|write)\s+(?:to me\s+)?on\s+{_WA}$", re.I),
    re.compile(rf"^read\s+(?:my\s+)?{_WA}\s+(?:chat|messages)\s+(?:with|from)\s+(?P<who>.+)$", re.I),
]
_WA_DUMP = re.compile(rf"^(?:{_WA}|wa)\s+(?:debug|dump)(?P<names>\s+with names)?$", re.I)
_MAIL_INBOX = re.compile(r"^(?:(?:read|check|show)\s+(?:me\s+)?(?:my\s+)?(?:new\s+|unread\s+)?(?:e-?mails?|inbox|mail)(?:\s+(?:aloud|out loud))?|(?:do i have|any)\s+(?:any\s+)?(?:new\s+|unread\s+)?e-?mails?|what(?:'s| is)\s+in\s+my\s+inbox)$", re.I)
_MAIL_READ = re.compile(r"^read\s+(?:the\s+|my\s+)?(?:(?P<ord>first|second|third|fourth|fifth|\d{1,2}(?:st|nd|rd|th)?|last|latest|newest|that|this)\s+)?e-?mail(?:\s+from\s+(?P<who>.+))?$", re.I)
_MAIL_REPLY = [
    re.compile(r"^reply\s+to\s+(?:the\s+|that\s+|this\s+|my\s+)?(?:(?P<ord>last|latest|first|second|third|fourth|fifth|that|this)\s+)?e-?mail(?:\s+from\s+(?P<who>.+?))?\s*(?::|,|saying|with|that says|say)\s+(?P<msg>.+)$", re.I),
    re.compile(r"^(?:e-?mail|mail)\s+reply\s*(?::|saying|with)\s+(?P<msg>.+)$", re.I),
]
# "open the Likky chat", "open chat with Ravi on whatsapp", "read the messages or open the licky chat in my WhatsApp"
_OPEN_LEAD = r"(?:read\s+(?:the\s+|my\s+)?messages?\s+(?:or|and)\s+)?(?:open|go to|show)\s+(?:up\s+)?(?:the\s+|my\s+)?"
_ON_WA = rf"(?:\s+(?:on|in)\s+(?:my\s+|the\s+)?{_WA}(?:\s+web)?)"
_WA_OPEN = [
    re.compile(rf"^{_OPEN_LEAD}(?:{_WA}\s+)?chat\s+(?:with|of)\s+(?P<who>{_NAME}){_ON_WA}?$", re.I),
    re.compile(rf"^{_OPEN_LEAD}(?!new\b)(?P<who>{_NAME})(?:'s)?\s+(?:chat|account){_ON_WA}?$", re.I),
]
_WA_UNREAD_2 = re.compile(rf"^(?:read|check|show|tell me)\s+(?:me\s+)?(?:my\s+|the\s+)?(?:new|unread)\s+(?:messages?|chats?)\s+(?:on|in|from)\s+(?:my\s+)?{_WA}(?:\s+web)?$", re.I)
_NUMW = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}


def _clean_to(t):
    return re.sub(r"\s+", " ", re.sub(r"^(?:the|my)\s+", "", str(t or "").strip(), flags=re.I)).strip(" ,.")


def _file_args(m, to_key="to"):
    kind = m.group("kind").lower()
    q = re.sub(r"^(?:of|called|named)\s+", "", (m.group("q") or "").strip(), flags=re.I).strip(" \"'")
    latest = bool(m.group("latest")) or (kind in ("photo", "picture", "pic", "image", "screenshot") and not q)
    return {"to": _clean_to(m.group(to_key)), "what": q, "kind": kind, "latest": "1" if latest else ""}


def plus_fast(text):
    """One spoken sentence -> (hero, tool, args) or None. Whole-sentence matches; must run BEFORE the older WhatsApp rules."""
    t = _PRE.sub("", str(text or "").strip().rstrip(".!?").strip())
    if not t or len(t) > 600:
        return None
    m = _FILE_1.match(t) or _FILE_2.match(t)
    if m:
        a = _file_args(m)
        a["caption"] = (m.groupdict().get("cap") or "").strip()
        return ("CAPTAIN", "whatsapp_send_file", a)
    m = _MAIL_FILE.match(t)
    if m:
        a = _file_args(m)
        a.update({"subject": (m.group("subj") or "").strip(), "body": (m.group("body") or "").strip()})
        return ("CAPTAIN", "email_send_file", a)
    m = _GRP_ADD.match(t)
    if m:
        return ("CAPTAIN", "group_add", {"name": m.group("name").strip()})
    if _GRP_LIST.match(t):
        return ("CAPTAIN", "group_list", {})
    m = _GRP_DEL.match(t)
    if m:
        return ("CAPTAIN", "group_remove", {"name": m.group("name").strip()})
    for rx in (_GRP_2, _GRP_1, _GRP_3):
        m = rx.match(t)
        if not m:
            continue
        msg = re.sub(r"^(?:the\s+|a\s+)?(?:message|text|msg)\s+", "", m.group("msg").strip(), flags=re.I).strip()
        if re.match(rf"^(?:the\s+|my\s+|a\s+)?{KIND}\b", msg, re.I) or norm(msg) in ("", "message", "text", "msg", "a message", "the message"):
            continue   # "send the photo to the family group" is a FILE request; a bare "message" is not a message
        return ("CAPTAIN", "whatsapp_group_send", {"group": _clean_to(re.sub(rf"^{_WA}\s+", "", m.group("name"), flags=re.I)), "message": msg})
    if _WA_UNREAD.match(t) or _WA_UNREAD_2.match(t):
        return ("CAPTAIN", "whatsapp_unread", {})
    for rx in _WA_CHAT:
        m = rx.match(t)
        if m:
            n = (m.groupdict().get("n") or "3").lower()
            who = re.sub(r"\s+group$", "", _clean_to(m.group("who")), flags=re.I)
            return ("CAPTAIN", "whatsapp_read_chat", {"who": who, "count": str(int(n) if n.isdigit() else _NUMW.get(n, 3))})
    for rx in _WA_OPEN:
        m = rx.match(t)
        if m and norm(m.group("who")) not in ("the", "a", "this", "that", "new", "whatsapp", "google", "my"):
            return ("CAPTAIN", "whatsapp_open_chat", {"who": _clean_to(m.group("who"))})
    m = _WA_DUMP.match(t)
    if m:
        return ("CAPTAIN", "whatsapp_dump", {"names": "1" if m.group("names") else ""})
    if _MAIL_INBOX.match(t):
        return ("CAPTAIN", "email_inbox", {"count": "5"})
    for rx in _MAIL_REPLY:
        m = rx.match(t)
        if m:
            g = m.groupdict()
            return ("CAPTAIN", "email_reply", {"message": m.group("msg").strip(), "which": (g.get("ord") or "").lower(), "who": (g.get("who") or "").strip()})
    m = _MAIL_READ.match(t)
    if m:
        return ("CAPTAIN", "email_read", {"which": (m.group("ord") or "").lower(), "who": (m.group("who") or "").strip()})
    return None


# ------------------------------------------------------------------ the Windows side (replaced in tests)
class Node:
    def __init__(self, type, name, id="", obj=None):
        self.type, self.name, self.id, self.obj = type, name, id, obj


class UI:
    """Everything that touches windows, UI Automation, the clipboard and the keyboard."""
    sleep = staticmethod(time.sleep)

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
        return {"hwnd": h, "title": buf.value}

    def focus(self, hwnd):
        from team import system_hands
        return system_hands._front(hwnd)

    def wake(self, hwnd):
        """Chrome and Edge hide the inside of a web page until a screen reader asks for it. Ask, once per window."""
        if not WIN or hwnd in getattr(self, "_awake", set()):
            return
        self._awake = getattr(self, "_awake", set()) | {hwnd}
        try:
            import ctypes
            from ctypes import wintypes
            u = ctypes.windll.user32
            found = []
            proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

            def each(child, _):
                buf = ctypes.create_unicode_buffer(128)
                u.GetClassNameW(child, buf, 128)
                if buf.value == "Chrome_RenderWidgetHostHWND":
                    found.append(child)
                return True
            u.EnumChildWindows(wintypes.HWND(int(hwnd)), proc(each), 0)
            out = ctypes.c_size_t()
            for child in found:
                for obj in (1, -4, -25):   # Chrome's screen-reader probe, the client object, the UI Automation root
                    u.SendMessageTimeoutW(wintypes.HWND(child), 0x003D, 0, wintypes.LPARAM(obj), 2, 1000, ctypes.byref(out))
            if found:
                time.sleep(1.5)   # the page builds its tree
        except Exception:
            pass

    def tree(self, hwnd, limit=1800, seconds=6.0):
        """Controls of the window in document order (depth first): [Node]."""
        self.wake(int(hwnd))
        import uiautomation as auto
        root = auto.ControlFromHandle(int(hwnd))
        out, end = [], time.time() + seconds
        stack = [(c, 1) for c in reversed(root.GetChildren() or [])]
        while stack and len(out) < limit and time.time() < end:
            c, d = stack.pop()
            # NOT computer_service.ui.describe_control: it cuts names at 80 characters, which would chop the "2 unread messages" off the END of a chat row
            out.append(Node(str(getattr(c, "ControlTypeName", "") or "").replace("Control", ""), str(getattr(c, "Name", "") or "")[:700],
                            str(getattr(c, "AutomationId", "") or "")[:60], c))
            if d < 22:
                try:
                    stack.extend((ch, d + 1) for ch in reversed(c.GetChildren() or []))
                except Exception:
                    pass
        return out

    def click(self, node):
        try:
            node.obj.GetInvokePattern().Invoke()
        except Exception:
            node.obj.Click(simulateMove=False)

    def focus_node(self, node):
        node.obj.SetFocus()

    def value(self, node):
        try:
            return node.obj.GetValuePattern().Value
        except Exception:
            return None

    def hotkey(self, *keys):
        from computer_service import ui
        ui._pag().hotkey(*keys)

    def paste(self, text):
        from computer_service import ui
        clip = ui._Clipboard()
        old = clip.get()
        clip.set(text)
        try:
            ui._pag().hotkey("ctrl", "v")
            self.sleep(0.3)
        finally:
            clip.set(old or "")

    def clip_get(self):
        from computer_service import ui
        return ui._Clipboard().get()

    def clip_set(self, text):
        from computer_service import ui
        ui._Clipboard().set(text)

    def clip_files(self, paths):
        import base64
        quoted = ",".join("'" + str(p).replace("'", "''") + "'" for p in paths)
        enc = base64.b64encode(f"Set-Clipboard -LiteralPath {quoted}".encode("utf-16-le")).decode()   # -EncodedCommand keeps non-English file names intact
        r = subprocess.run(["powershell", "-NoProfile", "-EncodedCommand", enc], capture_output=True, text=True, timeout=20)
        if r.returncode != 0:
            raise Fail("I could not put the file on the clipboard.")

    def open_url(self, url):
        if url.startswith("http"):
            import webbrowser
            webbrowser.open(url)
        else:
            os.startfile(url)


# ------------------------------------------------------------------ the tools
def make_tools(core, ui=None, say=None, imap_factory=None, smtp_factory=None, home=None, file_finder=None):
    from computer_service import policy
    from team import messaging
    ui = ui or UI()
    def _private_say(label, text):
        """Messages and emails are SPOKEN only. In Telugu mode core.say() would send the line to Google Translate, so it is switched off here."""
        try:
            from team import telugu
        except Exception:
            telugu = None
        was = getattr(telugu, "ENABLED", False)
        try:
            if telugu is not None:
                telugu.ENABLED = False
            core.say(label, text)
        finally:
            if telugu is not None:
                telugu.ENABLED = was
    say = say or _private_say
    sleep = lambda s: ui.sleep(s)
    mails = {"list": [], "read": None}

    def home_dir():
        from computer_service import paths
        return Path(home) if home else paths.home()

    # ---------------- books
    def _book(name):
        try:
            return json.loads((core.DATA_DIR / name).read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _save(name, book):
        core.DATA_DIR.mkdir(parents=True, exist_ok=True)
        (core.DATA_DIR / name).write_text(json.dumps(book, ensure_ascii=False, indent=1), encoding="utf-8")

    def group_add(name: str, chat_name: str = "") -> str:
        key = re.sub(r"\s+", " ", str(name or "").strip().lower())
        if not key:
            return "ERROR: which group?"
        book = _book("wa_groups.json")
        book[key] = {"chat": str(chat_name or name).strip()}
        _save("wa_groups.json", book)
        return f"Saved the group {key}. I will look for a WhatsApp chat with exactly that name. If its name has emoji, say: add group {key} then type the exact name in the tool."

    def group_list() -> str:
        book = _book("wa_groups.json")
        return ("Groups: " + "; ".join(sorted(book))) if book else "No groups saved. Say: add group college friends. (You can also just say the group name; I check WhatsApp's own search.)"

    def group_remove(name: str) -> str:
        book = _book("wa_groups.json")
        key, _ = messaging.find_contact(book, name)
        if not key:
            return f"I do not have a group called {name}."
        del book[key]
        _save("wa_groups.json", book)
        return f"Removed the group {key}."

    # ---------------- WhatsApp window
    def wa_window():
        for w in ui.windows():
            t = str(w.get("title", ""))
            if WA_TITLE.match(t.strip()) and "avengers" not in t.lower() and not policy.window_blocked(t):
                return w
        return None

    def front(w):
        if ui.foreground().get("hwnd") != w["hwnd"]:
            ui.focus(w["hwnd"])
            sleep(0.4)
        if ui.foreground().get("hwnd") != w["hwnd"]:
            raise Fail("Windows would not bring WhatsApp to the front, so I did nothing. Click the WhatsApp window once and say it again.")

    def ensure_whatsapp():
        w = wa_window()
        if not w:
            try:
                ui.open_url("whatsapp://" if os.environ.get("AVENGERS_WA_DESKTOP") == "1" else "https://web.whatsapp.com")
            except Exception:
                raise Fail("I could not open WhatsApp.")
            for _ in range(25):
                sleep(1)
                w = wa_window()
                if w:
                    break
            if not w:
                raise Fail("WhatsApp did not open. Open it, log in, and say it again.")
            sleep(5)
        front(w)
        return w

    def find(nodes, types, rx):
        pat = re.compile(rx, re.I)
        return next((n for n in nodes if n.type in types and pat.search(n.name or "")), None)

    def composer(nodes):
        return find(nodes, ("Edit",), r"^type (?:a message|to )|type a message")

    def open_chat(w, wanted):
        """Search WhatsApp for the chat, click the ONE match, check the header. -> the chat's real name."""
        front(w)
        nodes = ui.tree(w["hwnd"])
        box = find(nodes, ("Edit",), SEARCH_BOX)
        for keys in ((), ("ctrl", "alt", "/"), ("ctrl", "f")):
            if box:
                break
            if keys:
                ui.hotkey(*keys)
                sleep(0.6)
                nodes = ui.tree(w["hwnd"])
                box = find(nodes, ("Edit",), SEARCH_BOX)
        if not box:
            raise Fail("I could not find WhatsApp's search box. Say 'whatsapp debug' and send me the file avengers_data/wa_dump.txt.")
        ui.focus_node(box)
        ui.hotkey("ctrl", "a")
        ui.hotkey("backspace")
        ui.paste(wanted)
        sleep(1.6)
        nodes = ui.tree(w["hwnd"])
        by_name = {n.name: n for n in nodes if n.type not in ("Edit", "Text", "Window", "Pane", "Document") and n.name}
        kind, row = pick_chat_row(list(by_name), wanted)
        if kind == "none":
            raise Fail(f"WhatsApp's search found no chat called {wanted}. Check the name, or say: add group {wanted}.")
        if kind == "ask":
            names = "; ".join(str(r).split(",")[0] for r in row[:4])
            raise Fail(f"More than one chat matches {wanted}: {names}. Nothing was sent. Say the exact name.")
        label = str(row).split(",")[0].strip()
        ui.click(by_name[row])
        sleep(1.4)
        nodes = ui.tree(w["hwnd"])
        strict = os.environ.get("AVENGERS_WA_VERIFY", "strict") != "soft"
        header = any(n.type in ("Text", "Header", "Hyperlink", "Button", "Group") and norm(n.name) == norm(label) for n in nodes)
        if not composer(nodes):
            raise Fail(f"I clicked {label} but did not see its message box, so nothing was sent.")
        if strict and not header:
            raise Fail(f"I opened {label} but could not confirm the chat header, so nothing was sent. Say 'whatsapp debug' and send me avengers_data/wa_dump.txt; "
                       "or set AVENGERS_WA_VERIFY=soft if you accept less checking.")
        return label

    def recheck(w, label):
        front(w)
        nodes = ui.tree(w["hwnd"])
        if not composer(nodes):
            raise Fail("The WhatsApp message box disappeared while I waited, so nothing was sent.")
        if os.environ.get("AVENGERS_WA_VERIFY", "strict") != "soft" and not any(norm(n.name) == norm(label) for n in nodes if n.type in ("Text", "Header", "Hyperlink", "Button", "Group")):
            raise Fail(f"WhatsApp is no longer showing the chat {label}, so nothing was sent.")
        return nodes

    def resolve_group(spoken):
        book = _book("wa_groups.json")
        key, entry = messaging.find_contact(book, spoken)
        return (entry or {}).get("chat") or spoken if key else spoken

    def whatsapp_group_send(group: str, message: str) -> str:
        msg = messaging.fix_greeting(message)
        if not msg:
            return "ERROR: what should the message say?"
        if len(msg) > MAX_TEXT:
            return f"ERROR: that message is longer than {MAX_TEXT} characters, so I will not send it by voice (the approval could not show all of it)."
        try:
            w = ensure_whatsapp()
            label = open_chat(w, resolve_group(group))
            if not core.confirm(f"Send this WHATSAPP message to the chat \"{label}\"?\n\n{msg}"):
                return "DENIED: you did not approve, so nothing was sent."
            nodes = recheck(w, label)
            box = composer(nodes)
            ui.focus_node(box)
            ui.paste(msg)
            sleep(0.4)
            nodes = ui.tree(w["hwnd"])
            box = composer(nodes) or box
            typed = ui.value(box)
            if typed is not None and norm(typed) != norm(msg):
                return f"NOT CONFIRMED: the text did not land correctly in {label}, so I did not press Enter. Clear the box and try again."
            for attempt in range(2):
                ui.hotkey("enter")
                sleep(2)
                left = ui.value(composer(ui.tree(w["hwnd"])) or box)
                if left is None:
                    return f"Sent your WhatsApp message to {label} (I pressed Enter; I could not read the box, so look at the chat to be sure)."
                if norm(left) != norm(msg):
                    return f"Sent your WhatsApp message to {label} (checked: the message box is empty again)."
                sleep(2)
            return f"NOT CONFIRMED: the message is still in the box for {label}. Press Enter yourself."
        except Fail as e:
            return f"ERROR: {e}"

    # ---------------- files
    def find_file(what, kind, latest):
        h = home_dir()
        from team import desk_hands as dh
        if file_finder:
            return file_finder(what, kind, latest)
        if latest:
            pics = [p for pl in ("pictures", "downloads", "desktop") for p in dh.place_paths(h, pl)]
            docs = [p for pl in ("downloads", "documents", "desktop") for p in dh.place_paths(h, pl)]
            if kind in ("photo", "picture", "pic", "image"):
                p = newest_file(pics, IMAGE_EXT)
            elif kind == "screenshot":
                p = newest_file(pics, IMAGE_EXT, must_have="screenshot") or newest_file(pics, IMAGE_EXT, must_have="screen")
            elif kind == "video":
                p = newest_file(docs + pics, VIDEO_EXT)
            else:
                p = newest_file(docs, DOC_EXT | IMAGE_EXT)
            if not p:
                raise Fail(f"I could not find a recent {kind} in Pictures, Downloads or Desktop.")
            return p
        if not what:
            raise Fail("Which file? Say its name, for example: send the file resume to ravi on whatsapp.")
        ranked = dh.rank(what, dh.scan(dh.search_roots(h)), "file")
        status, got = dh.pick(ranked)
        if status == "none":
            raise Fail(f"I could not find a file called {what} on your Desktop, Documents, Downloads or Pictures.")
        if status == "ask":
            raise Fail("More than one file matches: " + dh.spoken_options(got) + ". Nothing was sent. Say a more exact name.")
        return got[1]

    def get_file(what, kind, latest):
        p = Path(find_file(what, kind, latest))
        why = check_sendable(p, home_dir())
        if why:
            raise Fail(f"I will not send {p.name}: {why}.")
        return p

    def phone_chat(to):
        """-> (label, phone) for a contact / number / 'this number' / me, using the same contact book as Phase 12."""
        t = str(to or "").strip()
        low = re.sub(r"\s+(?:number|contact|person|chat)$", "", t.lower())
        if low in messaging.LAST_WORDS:
            if not messaging.LAST["phone"]:
                raise Fail("Which number, boss? I have not messaged anyone yet this session.")
            return messaging.LAST["phone"], messaging.LAST["phone"]
        if low in messaging.ME_WORDS:
            book = _book("contacts.json")
            _k, e = messaging.find_contact(book, "me")
            mine = (e or {}).get("phone") or messaging.normalize_phone(os.environ.get("AVENGERS_MY_NUMBER", ""))
            if not mine:
                raise Fail("I do not know your own number. Say: add contact me <your number>.")
            return "you", mine
        if re.fullmatch(r"\+?[\d\s\-().]+", t) and len(re.sub(r"\D", "", t)) >= 8 and messaging.normalize_phone(t):   # "98765 43210" as the speech engine writes it
            ph = messaging.normalize_phone(t)
            return ph, ph
        key, e = messaging.find_contact(_book("contacts.json"), t)
        if not key or not e.get("phone"):
            raise Fail(f"I do not have a phone number for {t}. Say: add contact {t} <number>.")
        return key, e["phone"]

    def is_group(to):
        t = str(to or "").strip()
        if re.search(r"\bgroup$", t, re.I):
            return re.sub(r"\s+group$", "", t, flags=re.I).strip()
        key, e = messaging.find_contact(_book("wa_groups.json"), t)
        return (e or {}).get("chat") or t if key else ""

    def open_person_chat(phone):
        url = f"whatsapp://send?phone={phone}" if os.environ.get("AVENGERS_WA_DESKTOP") == "1" else f"https://web.whatsapp.com/send?phone={phone}"
        ui.open_url(url)
        w = None
        for _ in range(25):
            sleep(1)
            w = wa_window()
            if w:
                break
        if not w:
            raise Fail("WhatsApp did not come up for that chat.")
        sleep(6)
        front(w)
        return w

    def clear_clip_after(old):
        try:
            ui.clip_set(old or "")
        except Exception:
            pass

    def send_file_in_open_chat(w, path, caption):
        old = ui.clip_get()
        try:
            nodes = ui.tree(w["hwnd"])
            box = composer(nodes)
            if not box:
                raise Fail("I do not see the WhatsApp message box.")
            ui.clip_files([path])
            ui.focus_node(box)
            ui.hotkey("ctrl", "v")
            cap = send = None
            for _ in range(16):
                sleep(0.5)
                nodes = ui.tree(w["hwnd"])
                cap = find(nodes, ("Edit",), r"caption")
                send = find(nodes, ("Button",), r"^send$")
                if cap or send:
                    break
            else:
                raise Fail("NOT CONFIRMED: no preview of the file appeared in WhatsApp, so nothing was sent.")
            if caption and cap:
                ui.focus_node(cap)
                ui.paste(caption)
                sleep(0.3)
            if send:
                ui.click(send)
            else:
                ui.hotkey("enter")
            for _ in range(40):
                sleep(0.5)
                nodes = ui.tree(w["hwnd"])
                if not find(nodes, ("Edit",), r"caption"):
                    return True
            return False
        finally:
            clear_clip_after(old)

    def whatsapp_send_file(to: str, what: str = "", kind: str = "file", latest: str = "", caption: str = "") -> str:
        try:
            if len(caption or "") > MAX_TEXT:
                return f"ERROR: that caption is longer than {MAX_TEXT} characters."
            p = get_file(what, kind, bool(latest))
            grp = is_group(to)
            if grp:
                w = ensure_whatsapp()
                label = open_chat(w, resolve_group(grp))
            else:
                label, phone = phone_chat(to)
                w = open_person_chat(phone)
                messaging.LAST["phone"] = phone
            ask = f"Send this FILE on WhatsApp to {label}?\n\n{p.name} ({human(p.stat().st_size)}), from {p.parent}" + (f"\nCaption: {caption}" if caption else "")
            if not core.confirm(ask):
                return "DENIED: you did not approve, so nothing was sent."
            front(w)
            if grp:
                recheck(w, label)
            ok = send_file_in_open_chat(w, p, caption.strip())
            return (f"Sent {p.name} to {label} (checked: the WhatsApp preview closed)." if ok else
                    f"NOT CONFIRMED: the preview for {p.name} is still open in WhatsApp. Look at the chat to see whether it went.")
        except Fail as e:
            return f"ERROR: {e}"

    # ---------------- reading WhatsApp
    def speak_parts(text, label="CAPTAIN"):
        from team import interrupt
        interrupt.CANCEL.clear()
        parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+|\n+", text) if p.strip()]
        for i, p in enumerate(parts):
            if interrupt.cancelled():
                return i
            say(label, p[:300])
        return len(parts)

    def whatsapp_unread() -> str:
        w = wa_window()
        if not w:
            return "ERROR: WhatsApp is not open. I did not open it. Say: open whatsapp web, then ask again."
        try:
            front(w)
        except Fail as e:
            return f"ERROR: {e}"
        tm = re.match(r"^\((\d+)\)", str(w.get("title", "")).strip())
        rows = [parse_chat_row(n.name) for n in ui.tree(w["hwnd"]) if n.type not in ("Edit", "Text", "Window", "Pane", "Document") and re.search(r"unread", n.name or "", re.I)]
        rows = [r for r in rows if r["unread"] and r["chat"]]
        seen, uniq = set(), []
        for r in rows:
            if r["chat"].lower() not in seen:
                seen.add(r["chat"].lower())
                uniq.append(r)
        if not uniq:
            if tm and int(tm.group(1)):
                say("CAPTAIN", f"WhatsApp says you have {tm.group(1)} unread chats, but I could not read the list. Say whatsapp debug and send me the file.")
                return "Could not read the unread list."
            say("CAPTAIN", "No unread WhatsApp chats are showing.")
            return "No unread chats."
        total = sum(r["unread"] for r in uniq)
        text = f"You have {total} new message{'s' if total != 1 else ''} in {len(uniq)} chat{'s' if len(uniq) != 1 else ''}. "
        for r in uniq[:MAX_SPEAK_CHAT]:
            text += f"{r['chat']}: {r['unread']} new." + (f" Latest: {r['last'][:200]}." if r["last"] else "") + " "
        if len(uniq) > MAX_SPEAK_CHAT:
            text += f"And {len(uniq) - MAX_SPEAK_CHAT} more chats."
        speak_parts(text)
        return f"Read {min(len(uniq), MAX_SPEAK_CHAT)} chats with new messages."

    def whatsapp_open_chat(who: str) -> str:
        try:
            w = ensure_whatsapp()
            wanted = resolve_group(who)
            skip = ("Edit", "Text", "Window", "Pane", "Document")
            for searched in (False, True):
                nodes = ui.tree(w["hwnd"])
                by_name = {n.name: n for n in nodes if n.type not in skip and n.name}
                rows = close_chat_rows(list(by_name), wanted)
                if rows:
                    break
                box = find(nodes, ("Edit",), SEARCH_BOX)
                if not box:
                    raise Fail("I can see the WhatsApp window but not what is inside it. Run: python -m team.wa_check")
                if not searched:
                    front(w)
                    ui.focus_node(box)
                    ui.hotkey("ctrl", "a")
                    ui.hotkey("backspace")
                    ui.paste(wanted)
                    sleep(1.6)
            if not rows:
                raise Fail(f"I found no chat called {who}.")
            if len(rows) > 1:
                raise Fail(f"More than one chat sounds like {who}: " + "; ".join(row_title(r) for r in rows[:4]) + ". Say the exact name.")
            label = row_title(rows[0])
            front(w)
            ui.click(by_name[rows[0]])
            sleep(1.0)
            if not composer(ui.tree(w["hwnd"])):
                raise Fail(f"I clicked {label} but cannot confirm that the chat opened.")
            return f"Opened the chat with {label}."
        except Fail as e:
            return f"ERROR: {e}"

    def whatsapp_read_chat(who: str, count: str = "3") -> str:
        try:
            n = max(1, min(int(count or 3), 10))
            w = ensure_whatsapp()
            label = open_chat(w, resolve_group(who))
            nodes = ui.tree(w["hwnd"])
            box = composer(nodes)
            ci = next((i for i, x in enumerate(nodes) if x is box), len(nodes))
            # The chat LIST comes before the open conversation, and its rows also contain times. Only what is AFTER the chat's own header is read.
            hi = max((i for i, x in enumerate(nodes[:ci]) if x.type in ("Text", "Header", "Hyperlink", "Button", "Group") and norm(x.name) == norm(label)), default=None)
            if hi is None:
                return f"I opened {label} but could not tell where its messages start, so I read nothing (that could have been another chat). Say 'whatsapp debug' and send me the file."
            msgs = [clean_message(x.name) for x in nodes[hi + 1:ci] if x.type in ("ListItem", "Group", "DataItem", "Custom") and re.search(r"\d{1,2}:\d{2}", x.name or "")]
            msgs = [m for m in msgs if m][-n:]
            if not msgs:
                return f"I opened {label} but could not read its messages. Say 'whatsapp debug' and send me the file."
            speak_parts(f"Last {len(msgs)} message{'s' if len(msgs) != 1 else ''} in {label}. " + " ".join(m.rstrip(".") + "." for m in msgs))
            return f"Read {len(msgs)} messages from {label}."
        except Fail as e:
            return f"ERROR: {e}"

    def whatsapp_dump(names: str = "") -> str:
        w = wa_window()
        if not w:
            return "ERROR: WhatsApp is not open."
        lines = []
        for n in ui.tree(w["hwnd"], limit=900):
            nm = n.name or ""
            if not names and n.type in ("ListItem", "Text", "Group", "DataItem", "Custom", "Document") and nm:
                nm = f"<hidden {len(nm)} chars>"
            lines.append(f"{n.type}\t{n.id[:40]}\t{nm[:90]}")
        core.DATA_DIR.mkdir(parents=True, exist_ok=True)
        f = core.DATA_DIR / "wa_dump.txt"
        f.write_text(f"window: {w.get('title', '')[:60]} ({w.get('proc', '')})\n" + "\n".join(lines), encoding="utf-8")
        return f"Wrote {len(lines)} controls to {f}. " + ("It includes your chat text." if names else "Chat and message text is hidden; buttons and boxes are named.")

    # ---------------- email
    def imap_open():
        host, user, pw = mail_conf()
        if not (host and user and pw):
            raise Fail("Email reading needs AVENGERS_IMAP_HOST (or AVENGERS_SMTP_HOST for Gmail/Outlook/Yahoo), AVENGERS_SMTP_USER and an app password in AVENGERS_SMTP_PASS.")
        try:
            m = (imap_factory or imaplib.IMAP4_SSL)(host)
            m.login(user, pw)
            m.select("INBOX", readonly=True)
            return m
        except Exception as e:
            raise Fail(f"I could not sign in to the mailbox ({type(e).__name__}). Check the app password and that IMAP is on.")

    def fetch_mails(m, uids):
        out = []
        for u in uids:
            typ, data = m.uid("fetch", u, "(BODY.PEEK[])")
            raw = next((d[1] for d in (data or []) if isinstance(d, tuple)), None)
            if typ == "OK" and raw:
                out.append(parse_mail(raw, u.decode() if isinstance(u, bytes) else u))
        return out

    def search_uids(m, *crit):
        typ, data = m.uid("search", None, *crit)
        return (data[0].split() if typ == "OK" and data and data[0] else [])

    def email_inbox(count: str = "5") -> str:
        m = None
        try:
            m = imap_open()
            n = max(1, min(int(count or 5), 10))
            uids = search_uids(m, "UNSEEN")
            unread = bool(uids)
            if not uids:
                uids = search_uids(m, "ALL")
            if not uids:
                say("CAPTAIN", "Your inbox is empty.")
                return "Inbox is empty."
            lst = list(reversed(fetch_mails(m, uids[-n:])))
            mails["list"], mails["read"] = lst, None
            head = f"You have {len(uids)} unread email{'s' if len(uids) != 1 else ''}. " if unread else "No unread emails. Your latest ones are: "
            body = " ".join(f"{i + 1}. From {x['name']}. Subject: {x['subject']}." for i, x in enumerate(lst))
            speak_parts(head + body + " Say: read the first email, or reply to that email saying ...")
            return f"Read {len(lst)} emails."
        except Fail as e:
            return f"ERROR: {e}"
        finally:
            try:
                m and m.logout()
            except Exception:
                pass

    def pick_mail(which, who):
        lst = mails["list"]
        if who:
            hit = next((x for x in lst if norm(who) in norm(x["name"]) or norm(who) in norm(x["addr"])), None)
            return hit, True
        if which in ("last", "latest", "newest"):
            return (lst[0] if lst else None), False
        if which in ("that", "this", ""):
            return mails["read"], False
        i = ordinal_index(which)
        return (lst[i] if i is not None and 0 <= i < len(lst) else None), False

    def email_read(which: str = "", who: str = "") -> str:
        m = None
        try:
            hit, _ = pick_mail(which, who)
            if not hit:
                m = imap_open()
                if who and re.fullmatch(r"[\w .@'-]{2,40}", who):
                    uids = search_uids(m, "FROM", f'"{who}"')
                else:
                    uids = search_uids(m, "UNSEEN") or search_uids(m, "ALL")
                got = list(reversed(fetch_mails(m, uids[-5:])))
                if not got:
                    return "ERROR: I could not find that email."
                mails["list"] = got
                hit, _ = pick_mail(which if not who else "last", "")
                hit = hit or got[0]
            mails["read"] = hit
            txt = speakable_mail(hit["body"])
            att = f" It has {len(hit['attachments'])} attachment{'s' if len(hit['attachments']) != 1 else ''}." if hit["attachments"] else ""
            speak_parts(f"Email from {hit['name']}. Subject: {hit['subject']}. {txt or 'It has no text.'}{att}")
            return f"Read the email from {hit['name']}."
        except Fail as e:
            return f"ERROR: {e}"
        finally:
            try:
                m and m.logout()
            except Exception:
                pass

    def smtp_send(msg):
        host, user, pw = (os.environ.get(k, "") for k in ("AVENGERS_SMTP_HOST", "AVENGERS_SMTP_USER", "AVENGERS_SMTP_PASS"))
        if not (host and user and pw):
            return False
        msg["From"] = user
        with (smtp_factory or smtplib.SMTP)(host, int(os.environ.get("AVENGERS_SMTP_PORT", "587")), timeout=30) as s:
            s.starttls()
            s.login(user, pw)
            s.send_message(msg)
        return True

    def email_reply(message: str, which: str = "", who: str = "") -> str:
        text = sentence_case(message)
        if not text:
            return "ERROR: what should the reply say?"
        if len(text) > MAX_TEXT:
            return f"ERROR: that reply is longer than {MAX_TEXT} characters, so I will not send it by voice."
        w = (which or "").lower()
        if w in ("", "that", "this", "last", "latest") and not who:
            hit = mails["read"]   # "the last email" = the one I just read to you, never a guess from the inbox
        else:
            hit, _ = pick_mail(w, who)
        if not hit:
            return "ERROR: which email? Say: read my emails first, then: reply to that email saying ..."
        to = hit["reply_to"] or hit["addr"]
        if not messaging.valid_email(to):
            return "ERROR: I cannot tell who to reply to."
        if NOREPLY.search(to):
            return f"BLOCKED: {to} is a no-reply address, so I did not answer it."
        subj = hit["subject"] if re.match(r"^re:", hit["subject"], re.I) else "Re: " + hit["subject"]
        orig = speakable_mail(hit["body"], 4000)
        msg = EmailMessage()
        msg["To"], msg["Subject"] = to, subj
        if hit["msgid"]:
            msg["In-Reply-To"] = hit["msgid"]
            msg["References"] = (hit["refs"] + " " + hit["msgid"]).strip()
        msg.set_content(text + quote_original(orig, f"{hit['name']} <{hit['addr']}>", hit["date"]))
        ask = f"Send this EMAIL REPLY to {hit['name']} <{to}>?\nSubject: {subj}\n(in answer to: \"{hit['subject'][:80]}\")\n\n{text}"
        if not core.confirm(ask):
            return "DENIED: you did not approve, so nothing was sent."
        try:
            if smtp_send(msg):
                return f"Reply sent to {hit['name']}."
        except Exception as e:
            return f"ERROR: the reply was not sent ({type(e).__name__}). Check the SMTP settings."
        try:
            ui.open_url(f"mailto:{to}?subject={urllib.parse.quote(subj)}&body={urllib.parse.quote(text)}")
        except Exception:
            return "ERROR: SMTP is not set up and I could not open your mail app."
        return f"Your mail app is open with the reply to {hit['name']} ready (without the thread). Press Send."

    def email_send_file(to: str, what: str = "", kind: str = "file", latest: str = "", subject: str = "", body: str = "") -> str:
        try:
            if len(body or "") > MAX_TEXT:
                return f"ERROR: that email text is longer than {MAX_TEXT} characters."
            p = get_file(what, kind, bool(latest))
            if p.stat().st_size > MAX_MAIL_ATTACH:
                return f"ERROR: {p.name} is {human(p.stat().st_size)}; email attachments are limited to {MAX_MAIL_ATTACH // 1048576} MB here."
            t = str(to or "").strip()
            if messaging.valid_email(t):
                name, addr = t, t
            else:
                key, e = messaging.find_contact(_book("contacts.json"), t)
                if not key or not e.get("email"):
                    return f"ERROR: I do not have an email address for {t}. Say: add contact {t} <address>."
                name, addr = key, e["email"]
            if not all(os.environ.get(k) for k in ("AVENGERS_SMTP_HOST", "AVENGERS_SMTP_USER", "AVENGERS_SMTP_PASS")):
                return "ERROR: sending an attachment needs the SMTP settings (AVENGERS_SMTP_HOST / _USER / _PASS). A mail app cannot be given a file by voice."
            subj = subject or p.name
            if not core.confirm(f"Send this EMAIL with an attachment to {name} <{addr}>?\nSubject: {subj}\nAttachment: {p.name} ({human(p.stat().st_size)}) from {p.parent}\n\n{body or '(no text)'}"):
                return "DENIED: you did not approve, so nothing was sent."
            msg = EmailMessage()
            msg["To"], msg["Subject"] = addr, subj
            msg.set_content(sentence_case(body) or "Please find the file attached.")
            ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
            msg.add_attachment(p.read_bytes(), maintype=ctype.split("/")[0], subtype=ctype.split("/")[1], filename=p.name)
            smtp_send(msg)
            return f"Email with {p.name} sent to {name}."
        except Fail as e:
            return f"ERROR: {e}"
        except Exception as e:
            return f"ERROR: the email was not sent ({type(e).__name__})."

    return (group_add, group_list, group_remove, whatsapp_group_send, whatsapp_send_file, whatsapp_unread, whatsapp_read_chat, whatsapp_open_chat, whatsapp_dump,
            email_inbox, email_read, email_reply, email_send_file)


# ------------------------------------------------------------------ registration
S = {"type": "string"}
SPEC = {
    "group_add": ("Remember a WhatsApp group by name.", {"name": S, "chat_name": S}, ["name"]),
    "group_list": ("List the remembered WhatsApp groups.", {}, []),
    "group_remove": ("Forget a remembered WhatsApp group.", {"name": S}, ["name"]),
    "whatsapp_group_send": ("Send a WhatsApp message to a group (or any chat found by name in WhatsApp's search). Asks the user first.", {"group": S, "message": S}, ["group", "message"]),
    "whatsapp_send_file": ("Send a file or photo on WhatsApp to a contact, number or group. Asks the user first.", {"to": S, "what": S, "kind": S, "latest": S, "caption": S}, ["to"]),
    "whatsapp_unread": ("Read the new WhatsApp messages aloud (who wrote and the last line).", {}, []),
    "whatsapp_read_chat": ("Read the last few messages of one WhatsApp chat aloud.", {"who": S, "count": S}, ["who"]),
    "whatsapp_open_chat": ("Open one WhatsApp chat on the screen.", {"who": S}, ["who"]),
    "whatsapp_dump": ("Write the names of the WhatsApp window's controls to a file for debugging.", {"names": S}, []),
    "email_inbox": ("Read the new emails aloud (sender and subject).", {"count": S}, []),
    "email_read": ("Read one email aloud.", {"which": S, "who": S}, []),
    "email_reply": ("Reply to an email in the same thread. Asks the user first. The reply text is the user's words.", {"message": S, "which": S, "who": S}, ["message"]),
    "email_send_file": ("Email a file as an attachment. Asks the user first.", {"to": S, "what": S, "kind": S, "latest": S, "subject": S, "body": S}, ["to"]),
}
ORDER = tuple(SPEC)
SAFE_FOR_MODEL = ("group_add", "group_list", "group_remove")
RULE_ONLY = tuple(n for n in ORDER if n not in SAFE_FOR_MODEL)


def install(core):
    funcs = dict(zip(ORDER, make_tools(core)))
    for name, (desc, props, req) in SPEC.items():
        core.TOOLS[name] = (funcs[name], core._tool(name, desc, props, req))
    for n in SAFE_FOR_MODEL:
        if "CAPTAIN" in core.SPECIALISTS and n not in core.SPECIALISTS["CAPTAIN"]["tools"]:
            core.SPECIALISTS["CAPTAIN"]["tools"].append(n)
    core.SELF_EXPLAINING |= set(SPEC)
    core.DISPLAY_TOOLS |= set(SPEC)
    core.RULE_ONLY_TOOLS |= set(RULE_ONLY)
    if hasattr(core, "BRAIN_GROUPS"):
        core.BRAIN_GROUPS["messages_plus"] = list(SAFE_FOR_MODEL)
        core.BRAIN_KEYWORDS["messages_plus"] = r"\b(groups?)\b"
