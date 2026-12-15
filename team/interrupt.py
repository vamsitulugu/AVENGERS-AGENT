"""Phase 11: talking to the agent WHILE it works (the "Jarvis" part).

Pure logic, no microphone and no model, so all of it is unit-tested.

  classify(text, busy, speaking, pending_voice_ok)  ->  (kind, payload)
      "approve" / "deny"  answer a LOW-RISK permission popup by voice
      "emergency"         "emergency stop": engage the computer service kill switch (resume stays a button)
      "stop"              stop the current job + stop talking + forget the queue
      "correct"           "no, I meant ..." : stop the current job and run the new sentence right away
      None                nothing special: the normal Talk-mode rules decide

  is_echo(heard, recent_lines)   True when the phrase is just a hero's own voice coming back into the mic
  CANCEL                         the flag the Brain / specialist / plan loops check between steps
"""
import os
import re
import threading
import time
from difflib import SequenceMatcher

# ---------------------------------------------------------------- cancel flag (checked between steps)
CANCEL = threading.Event()


def cancelled():
    return CANCEL.is_set()


# ---------------------------------------------------------------- phrases
_YES = re.compile(r"^\W*(?:yes|yeah|yep|yup|sure|ok|okay|approve|approved|allow|confirm|go ahead|do it)"
                  r"(?:\W+(?:please|go ahead|do it|approve it|allow it|approve|it))?\W*$", re.I)
_NO = re.compile(r"^\W*(?:no|nope|nah|stop|cancel|deny|denied|reject|don'?t|do not|never mind)"
                 r"(?:\W+(?:please|do it|that|deny it|reject it|it|approve(?:\W+it)?|allow(?:\W+it)?))?\W*$", re.I)
# a RISKY request needs the explicit word: "approve", "yes approve", "yes, I approve it", "confirm". A bare "yes" / "ok" is not enough.
_APPROVE = re.compile(r"^\W*(?:(?:yes|yeah|yep|yup|sure|ok|okay|please)\W+)*(?:i\s+)?(?:approve|approved|confirm|confirmed|allow)"
                      r"(?:\W+(?:it|this|that|please|request|now))*\W*$", re.I)
# Phase 42: by default a risky request can ALSO be approved with natural short phrases: "yes", "yes remove it", "yes delete", "yes do it", "do it",
# "go ahead", "remove it". The whole sentence must be just that. AVENGERS_VOICE_APPROVE_STRICT=1 brings back the rule that only "approve" counts.
STRICT = os.environ.get("AVENGERS_VOICE_APPROVE_STRICT", "0") == "1"
_YES_LOOSE = re.compile(r"^\W*(?:(?:yes|yeah|yep|yup|sure|ok|okay|please|boss)\W+)*(?:yes|yeah|yep|yup|sure|ok|okay|go ahead|do it|do that|proceed|continue|approve|approved|allow|confirm|remove|delete|run)"
                        r"(?:\W+(?:it|that|this|please|now|boss|go ahead|do it|the (?:folder|file|command)|folder|file|command|approve|yes))*\W*$", re.I)
_EMERGENCY = re.compile(r"\b(emergency stop|stop everything|kill switch|kill everything|freeze everything|panic)\b", re.I)
_STOP_WORDS = (r"(?:stop(?: (?:that|it|this|talking|speaking|working|typing|writing|the (?:task|job)|doing (?:that|this|it)|what you(?:'?re| are) doing))?|"
               r"cancel(?: (?:that|it|this|the (?:task|job)))?|abort|wait|hold on|hang on|never ?mind|enough|quiet|that'?s wrong|not that|wrong)")
_STOP = re.compile(r"^\W*" + _STOP_WORDS + r"(?:\W+(?:" + _STOP_WORDS + r"|please|now|right now|jarvis|boss))*\W*$", re.I)
# words people (and the speech model) put in front of "stop": "And stop it.", "Okay, can you stop?"
_LEAD = re.compile(r"^\W*(?:(?:and|so|um+|uh+|oh|well|ok(?:ay)?|hey|no|please|just|now|then|can you|could you|will you|you can)\b[\s,.!?-]*)+", re.I)


def is_stop(text):
    """True for a short "stop" sentence, however it starts."""
    return bool(_STOP.match(_LEAD.sub("", (text or "").strip())))


_CORRECT = re.compile(r"^\W*(?:(?:no|nope|wait|hold on|hang on|actually|sorry|not that|wrong|stop|i meant|i said|i mean|"
                      r"change (?:it|that) to|make it|instead|rather|correction)\b[\s,.:;-]*)+(?P<rest>.+)$", re.I | re.S)
_CORRECT_LEAD = re.compile(r"^\W*(?:no|nope|wait|hold on|hang on|actually|sorry|not that|wrong|stop|i meant|i said|i mean|"
                           r"change (?:it|that) to|make it|instead|rather|correction)\b", re.I)
_LISTEN_STOP = re.compile(r"\b(stop (?:the )?listening|stop voice|exit voice|go to sleep|goodbye|good bye|that'?s all|that is all)\b", re.I)

_WORD = re.compile(r"[a-z0-9\u0c00-\u0c7f']+")


def _words(text):
    return _WORD.findall((text or "").lower())


def classify(text, busy=False, speaking=False, pending_voice_ok=0, pending=0, pending_strong=0):
    """What does this sentence mean for the job that is running right now? See the module doc.
    pending_voice_ok: a single LOW-RISK permission question is waiting (yes AND no work).  pending: a single permission question
    of any risk is waiting (NO always works: refusing is always safe).  pending_strong: the question waiting is RISKY, but approving risky
    ones by voice is on, so it needs the explicit word "approve" (a bare "yes" is not enough)."""
    text = (text or "").strip()
    if not text:
        return None, None
    if _LISTEN_STOP.search(text) and len(_words(text)) <= 8:
        return None, None                      # "stop listening" has its own, older rule
    if pending_voice_ok or pending_strong or pending:   # a permission question is waiting
        if pending_voice_ok and _YES.match(text):
            return "approve", None
        if pending_strong and (_APPROVE.match(text) or (not STRICT and _YES_LOOSE.match(text))):
            return "approve", None
        if _NO.match(text):
            return "deny", None
    if _EMERGENCY.search(text) and len(_words(text)) <= 6:
        return "emergency", None
    if not (busy or speaking):
        return None, None
    if is_stop(text):
        return "stop", None
    m = _CORRECT.match(text)
    if m and _CORRECT_LEAD.match(text):
        rest = m.group("rest").strip(" ,.:;-")
        if len(_words(rest)) >= 2:
            return "correct", rest
    return None, None


# ---------------------------------------------------------------- the hero's own voice coming back into the mic
def is_echo(heard, recent, now=None, window=30.0, threshold=0.62):
    """recent: [(time, text), ...] of what the heroes said. A phrase of 3+ words that mostly matches a recent line is echo."""
    now = time.time() if now is None else now
    hw = _words(heard)
    if len(hw) < 3:
        return False                           # one or two words ("yes", "stop") are judged by the caller, not by text
    hs = " ".join(hw)
    for t, line in recent or ():
        if now - t > window:
            continue
        lw = _words(line)
        if not lw:
            continue
        ls = " ".join(lw)
        if hs in ls:
            return True
        overlap = sum(1 for w in set(hw) if w in set(lw)) / len(set(hw))
        if overlap >= threshold and SequenceMatcher(None, hs, ls[:max(len(hs) * 3, 60)]).ratio() >= 0.45:
            return True
        # the mic often catches only a fragment of a long line: slide a window of the same length over it
        n = len(hw)
        for i in range(0, max(1, len(lw) - n + 1)):
            if SequenceMatcher(None, hw, lw[i:i + n]).ratio() >= threshold + 0.15:
                return True
    return False
