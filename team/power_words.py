"""The many ways of saying "close AVENGERS" or "wake up AVENGERS"."""
import re

NAME = r"\b(?:avengers?|avangers?|evengers|evangers|avenges)\b"
FILLER = r"\b(?:hey|hi|hello|ok|okay|yeah|so|please|boss|you|can|could|may|would|now|the|lab|app|agents?|and|just|all|to|its|time|thanks|thank)\b"


def _rest(text):
    """(was AVENGERS or the lab named?, the sentence without names and polite words)"""
    t = re.sub(r"[^a-z ]", " ", str(text).lower())
    named = bool(re.search(NAME + r"|\bthe lab\b", t))
    t = re.sub(FILLER, " ", re.sub(NAME, " ", t))
    return named, " ".join(t.split())


def close_intent(text):
    named, rest = _rest(text)
    word = r"(?:close|shut ?down|exit|quit|turn off|power off|go sleep|go offline|go rest|take rest|sleep)"
    return named and bool(re.fullmatch(rf"{word}(?: (?:{word}|go|down|completely|yourself|it))*", rest))


def wake_intent(text):
    named, rest = _rest(text)
    return named and rest in ("wake up", "wakeup", "awake", "awake up", "awakeup", "wake", "open", "start", "come online",
                              "are there", "are awake", "assemble wake up")
