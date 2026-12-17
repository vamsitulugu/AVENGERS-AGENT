"""Phase 8g: repair words the speech model usually mishears, and refuse to let the AI model guess an unclear action."""
import re

_GYM = r"(?:jim|gim|gem|jym|jem|gin)"
_ALARM_WORD = r"(?:alarm|alarum|alarem|alarom|timing|timings|reminder|remainder)"


def fix_misheard(text):
    """'add Jim alarum at 5' -> 'add gym alarm at 5'; 'remove remainder 1' -> 'remove reminder 1';
    'complete task2 wheel' -> 'complete task 12'. Only words that are almost never meant literally here."""
    t = re.sub(r"\b(?:[A-Za-z]\s){3,}[A-Za-z]\b", lambda m: re.sub(r"\s", "", m.group(0)), text)   # "C O D E T A N T R A" -> CODETANTRA
    t = re.sub(r"\s*,?\s+or\s+(?:not|no)\s*([?.!]*)\s*$", r"\1", t, flags=re.I)   # "is there a folder X or not?" = "is there a folder X?"
    t = re.sub(r"\b(?:alarum|alarem|alarom|alaram)\b", "alarm", t, flags=re.I)
    t = re.sub(r"\b(?:remainder|re-?minder|remind her|remind them)s?\b",
               lambda m: "reminders" if m.group(0).lower().endswith("s") and not m.group(0).lower().endswith("her") else "reminder",
               t, flags=re.I)
    t = re.sub(r"\b" + _GYM + r"(?=\s+" + _ALARM_WORD + r"\b)", "gym", t, flags=re.I)
    t = re.sub(r"\b(add|set|put|create)\s+" + _GYM + r"(?=\s+(?:at|for|timing|alarm|reminder)\b)", r"\1 gym", t, flags=re.I)
    t = re.sub(r"\b(task|reminder|alarm|card)(\d+)\b", r"\1 \2", t, flags=re.I)                 # task2 -> task 2
    t = re.sub(r"\b(task|reminder|alarm|card)\s+2\s+(?:wheel|welve|twelf|twelve)\b", r"\1 12", t, flags=re.I)   # "2 wheel" = twelve
    t = re.sub(r"\b((?:remove|delete|cancel|complete|finish|done with)\s+(?:task|reminder|alarm)(?:\s+number)?)\s+(to|too|for|fore|tree|free)\b",
               lambda m: f"{m.group(1)} " + {"to": "2", "too": "2", "for": "4", "fore": "4", "tree": "3", "free": "3"}[m.group(2).lower()],
               t, flags=re.I)
    # Phase 68: names the speech model gets wrong after open / close ("Open Instagram and Macroom" = Chrome)
    t = re.sub(r"\b(open|close|launch|start|quit|switch to|and|then)\s+(?:google\s+)?(?:macroom|macrome|macrom|crome|chrom|chroom|krome|kroom|chrome\s+browser)\b",
               r"\1 chrome", t, flags=re.I)
    t = re.sub(r"\b(open|go to|message)\s+((?!(?:sales|pie|bar|flow|gantt|org|wiki|line|birth|star|seating|size|stock|price|size|gold|food|bar)\b)\w+)\s+chart\s*[.!?]*$",
               r"\1 \2 chat", t, flags=re.I)   # "open Licki chart" = "open Licki chat"
    return t


_REQ_START = (r"(?:is|are|was|do|does|did|can|could|will|would|should|what|what's|whats|where|when|who|why|how|which|"
              r"please|open|close|find|search|show|tell|check|create|make|add|list|read|write|play|start|run|launch|send|set|"
              r"remind|copy|move|rename|look|get|give|take|turn|explain|summari[sz]e|translate|delete|remove|organi[sz]e|"
              r"type|save|click|press|scroll|switch|download|change|edit|paste|select|print|increase|decrease|"
              r"i need|i want|i would like|i'd like|i wanna|i have to|i am trying|i'm trying|help|let's|lets|tell me|hey|hi|hello|good morning|"
              r"is there|there is|there are|go|stop|wait|continue|again|repeat|try|use|show me|listen)")


def looks_like_request(text):
    """True for a sentence that is clearly a question or an instruction (3+ words, starts with a question or action
    word, or ends with '?'). Used in hands-free mode while the agent is awake, so a follow-up the strict rules do not
    know word-for-word is still answered instead of being dropped. Room chatter does not match this."""
    t = (text or "").strip()
    t = re.sub(r"^\W*(?:(?:and|then|also|so|now|okay|ok|um|uh|can you|could you|please|i (?:want|need) you to)\b[\s,]*)+", "", t, flags=re.I)
    # a short follow-up that starts with a clear action: "close it", "save that", "scroll down"
    if len(t.split()) >= 2 and re.match(r"\W*(?:open|close|type|write|save|delete|click|press|scroll|minimi[sz]e|maximi[sz]e|pause|resume|mute|unmute)\b", t, re.I):
        return True
    if len(t.split()) < 3:
        return False
    return bool(re.match(r"\W*" + _REQ_START + r"\b", t, re.I) or t.endswith("?"))


def unclear(text):
    """If the sentence is clearly an alarm / reminder / task action that the strict rules could not read,
    return a short question to ask instead of sending it to the AI model (which invents tools and file paths)."""
    low = re.sub(r"[,.!?]", " ", text.lower())
    low = " ".join(low.split())
    if re.search(r"\b(?:add|set|put|create|schedule)\b.*\b(?:alarm|reminder|timing)\b", low) \
            or re.search(r"\b(?:alarm|reminder)\b.*\bat\b", low):
        return "I did not catch that, boss. Say it like this: add gym alarm at 6 in the evening."
    if re.match(r"^(?:complete|finish|tick off|mark|done with)\b.*\b(?:task|reminder)\b", low):
        return "I did not catch the number, boss. Say it like this: complete task 12."
    if re.match(r"^(?:remove|delete|cancel)\b.*\b(?:task|reminder|alarm)\b", low):
        return "I did not catch the number, boss. Say it like this: remove reminder 1."
    return None


def is_command(text):
    """True if the strict rules understand this sentence. Used in hands-free mode: if nobody called a hero by name,
    only real commands are acted on, so room noise and the agent's own voice never reach the AI model."""
    import avengers_core as core
    from team import voice_rules
    t = core.spoken_numbers(core._file_numbers(fix_misheard(text)))
    return bool(core.fast_command(t) or voice_rules._alarm_request(t) or unclear(t)
                or re.match(r"\W*(?:delete|remove)\s+(?:the\s+)?(?:folder|file)\b", t, re.I))
