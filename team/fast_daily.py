"""Strict, model-free rules for the daily-life tools (routines, lists, water, sleep, medicine, briefing)."""
import re

_TIME = r"(?:\d{1,2}[:.]\d{2}\s*(?:[ap]\.?m\.?)?|\d{1,2}\s*[ap]\.?m\.?)"
_NUM = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8}
_NOT_LISTS = {"task", "tasks", "to-do", "todo", "to do", "reminder", "reminders", "flashcard", "flashcards", "memory", "memories",
              "window", "windows", "file", "files", "open tasks", "my", "the", "all", "wish", "playlist"}
_NOT_ITEMS = ("task", "reminder", "flashcard", "card", "deck", "#")


def _c(tool, **args):
    return ("CAPTAIN", tool, args)


def daily_one(t, low):
    if re.match(r"^(?:good morning|morning briefing|daily briefing|briefing|brief me|my briefing|(?:give me |show me )?(?:my )?(?:daily |morning )?(?:briefing|summary)(?: for today)?|"
                r"today'?s summary|what'?s my day|what is my day|what'?s on today|how is my day|my day)$", low):
        return [_c("daily_briefing")]

    # ---- money (the model used to invent amounts here)
    m = re.match(r"^(?:i\s+)?(?:spent|paid)\s+(?:rs\.?\s*|rupees\s+|₹\s*|\$\s*)?(\d[\d,]*(?:\.\d+)?)\s*(?:rupees|rs\.?|₹|dollars)?\s*(?:on|for)\s+(.+)$", low)
    if m:
        return [_c("expense_add", amount=m.group(1).replace(",", ""), category=m.group(2).strip())]
    m = re.match(r"^(?:show|list|what(?:'s| is| are))?\s*(?:me\s+)?(?:my\s+)?(?:expenses|spending)(?:\s+(?:for\s+)?(today|this week|this month|week|month))?$", low)
    if m:
        per = (m.group(1) or "month").replace("this ", "")
        return [_c("expense_summary", period=per)]

    # ---- routines
    m = re.match(r"^(?:set|create|make|save|update)\s+(?:my\s+)?(\w+)\s+routine\s*(?:to|as|:|-)\s*(.+)$", t, re.I) \
        or re.match(r"^(?:my\s+)?(\w+)\s+routine\s+(?:is|:)\s*(.+)$", t, re.I)
    if m:
        return [_c("routine_set", routine=m.group(1).lower(), items=m.group(2).strip())]
    m = re.match(r"^(?:delete|remove)\s+(?:my\s+)?(\w+)\s+routine$", low)
    if m:
        return [_c("routine_remove", routine=m.group(1))]
    m = re.match(r"^(?:(?:show|list|check|what(?:'s| is| are))\s+)?(?:me\s+)?(?:my\s+|the\s+)?(?:(\w+)\s+)?routines?(?:\s+(?:today|status|list))?$", low)
    if m:
        name = (m.group(1) or "")
        return [_c("routine_show", routine="" if name in ("my", "the", "all", "today", "me", "show", "list") else name)]
    m = re.match(r"^(?:done(?:\s+with)?|tick(?: off)?|check off|completed?|finished|i (?:did|finished|completed|have done|just did)|mark)\s+(?:my\s+)?(.+?)"
                 r"(?:\s+(?:in|from|for|on)\s+(?:my\s+)?(\w+)\s+routine)?(?:\s+(?:as\s+)?done)?$", low)
    if m:
        item = m.group(1).strip()
        if len(item) >= 2 and item not in ("it", "that", "this", "done", "all") and not item.startswith(_NOT_ITEMS):
            return [_c("routine_tick", item=item, routine=m.group(2) or "")]

    # ---- named lists
    m = re.match(r"^add\s+(.+?)\s+to\s+(?:my\s+|the\s+)?(.+?)\s+list$", t, re.I) or \
        re.match(r"^put\s+(.+?)\s+on\s+(?:my\s+|the\s+)?(.+?)\s+list$", t, re.I)
    if m and m.group(2).lower() not in _NOT_LISTS:
        return [_c("list_add", list_name=m.group(2).lower(), items=m.group(1).strip())]
    m = re.match(r"^add\s+to\s+(?:my\s+|the\s+)?(.+?)\s+list\s*[:,-]?\s*(.+)$", t, re.I)
    if m and m.group(1).lower() not in _NOT_LISTS:
        return [_c("list_add", list_name=m.group(1).lower(), items=m.group(2).strip())]
    m = re.match(r"^(?:remove|delete|take off|cross off|cross)\s+(.+?)\s+(?:from|off)\s+(?:my\s+|the\s+)?(.+?)\s+list$", t, re.I)
    if m and m.group(2).lower() not in _NOT_LISTS:
        return [_c("list_remove", list_name=m.group(2).lower(), item=m.group(1).strip())]
    m = re.match(r"^(?:clear|empty|delete)\s+(?:my\s+|the\s+)?(.+?)\s+list$", low)
    if m and m.group(1) not in _NOT_LISTS:
        return [_c("list_clear", list_name=m.group(1))]
    if re.match(r"^(?:show|list|what are)\s+(?:me\s+)?(?:all\s+)?(?:my\s+)?lists$|^my lists$", low):
        return [_c("list_show")]
    m = re.match(r"^(?:(?:show|list|read|open)\s+(?:me\s+)?|what(?:'s| is)\s+on\s+)(?:my\s+|the\s+)?(.+?)\s+list$", low)
    if m and m.group(1) not in _NOT_LISTS:
        return [_c("list_show", list_name=m.group(1))]

    # ---- water
    m = re.match(r"^(?:i\s+)?(?:just\s+)?(?:drank|had|log(?:ged)?|add(?:ed)?|finished)\s+(?:(\d+|a|an|one|two|three|four|five|six|seven|eight)\s+)?(?:more\s+)?"
                 r"(?:glass(?:es)?(?:\s+of)?\s+)?water(?:\s+(\d+))?$", low)
    if m:
        n = m.group(1) or m.group(2) or "1"
        return [_c("water_log", glasses=str(_NUM.get(n, n)))]
    if re.match(r"^(?:how much water(?:\s+(?:have i had|did i drink|do i have))?(?:\s+today)?|water(?:\s+(?:today|status|count))?)$", low):
        return [_c("water_today")]
    m = re.match(r"^set\s+(?:my\s+)?water\s+goal\s+(?:to\s+)?(\d+)(?:\s+glasses)?$", low)
    if m:
        return [_c("water_goal", glasses=m.group(1))]

    # ---- sleep
    m = re.match(r"^(?:i\s+)?(?:slept|log sleep|sleep log(?:ged)?|sleep)\s*(?:for\s+)?(\d+(?:\.\d+)?)\s*(?:hours?|hrs?|h)?(?:\s+(?:last night|today))?$", low)
    if m:
        return [_c("sleep_log", hours=m.group(1))]
    if re.match(r"^(?:show\s+)?(?:my\s+)?sleep(?:\s+(?:summary|log|history|stats))?$|^how did i sleep(?:\s+this week)?$", low):
        return [_c("sleep_summary")]

    # ---- medicine (only what the user types; no advice)
    m = re.match(rf"^add\s+(?:a\s+)?(?:medicine|medication|pill|tablet)\s+(.+?)\s+(?:every\s*day\s+|daily\s+)?at\s+({_TIME})(?:\s+(?:every\s*day|daily))?$", t, re.I)
    if m:
        return [_c("med_add", name=m.group(1).strip(), time=re.sub(r"\s+", "", m.group(2)))]
    if re.match(r"^(?:show|list)?\s*(?:my\s+)?(?:medicines?|medications?)(?:\s+today)?$", low):
        return [_c("med_today")]
    m = re.match(r"^(?:remove|delete)\s+(?:medicine|medication)\s+(.+)$", low)
    if m:
        return [_c("med_remove", name=m.group(1))]
    m = re.match(r"^(?:i\s+)?(?:just\s+)?(?:took|have taken|taken)\s+(?:my\s+)?(.+?)(?:\s+(?:medicine|tablet|pill))?$", low) \
        or re.match(r"^mark\s+(.+?)\s+(?:as\s+)?taken$", low)
    if m and not re.match(r"^(?:a|an|the|some|it|this|that|one|two)\b", m.group(1)):
        return [_c("med_taken", name=m.group(1).strip())]
    return None
