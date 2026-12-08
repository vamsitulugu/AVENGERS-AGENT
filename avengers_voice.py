"""
Per-character voices for AVENGERS AGENT (free, no API key): Microsoft Edge neural voices via `edge-tts`.

    pip install edge-tts

The text is whatever the agent really answered (so it is live, not a stored recording); this module only turns
it into speech with the voice of the character who answered. Falls back to the built-in Windows voice if
edge-tts is missing or you are offline.

Language:  set AVENGERS_VOICE_LANG=te  for Telugu voices (default: en).
           For Telugu speech the model must also WRITE Telugu - see the hint in the README of this patch.
"""
import asyncio
import os
import subprocess
import tempfile

LANG = os.environ.get("AVENGERS_VOICE_LANG", "en").lower()

# label -> (english voice, telugu voice, pitch, rate)   pitch/rate are edge-tts strings
# Big pitch shifts make the sound crackly, so each hero gets a different base voice and only a MILD shift.
PROFILES = {
    "IRON_MAN":    ("en-US-GuyNeural",         "te-IN-MohanNeural",  "+0Hz",   "+8%"),
    "CAPTAIN":     ("en-US-ChristopherNeural", "te-IN-MohanNeural",  "-4Hz",   "+0%"),
    "SPIDER_MAN":  ("en-US-AndrewNeural",      "te-IN-MohanNeural",  "+8Hz",   "+10%"),
    "HULK":        ("en-GB-RyanNeural",        "te-IN-MohanNeural",  "-18Hz",  "-10%"),
    "BLACK_WIDOW": ("en-US-AriaNeural",        "te-IN-ShrutiNeural", "-2Hz",   "+3%"),
    "CHAT":        ("en-IN-PrabhatNeural",     "te-IN-MohanNeural",  "+0Hz",   "+0%"),
}

import threading
_PLAY_LOCK = threading.Lock()   # one voice at a time, so an instant "on it" and the final answer never overlap


def _profile(label):
    en, te, pitch, rate = PROFILES.get(label, PROFILES["CHAT"])
    return (te if LANG.startswith("te") else en), pitch, rate


async def _synth(text, voice, pitch, rate, path):
    import edge_tts
    await edge_tts.Communicate(text, voice, pitch=pitch, rate=rate).save(path)


def _play_mp3(path):
    # Built into Windows, nothing to install. Blocks until the clip ends.
    script = ("Add-Type -AssemblyName presentationCore; $p=New-Object System.Windows.Media.MediaPlayer; "
              "$p.Open([Uri]$env:AV_MP3); while(-not $p.NaturalDuration.HasTimeSpan){Start-Sleep -Milliseconds 50}; "
              "$p.Play(); Start-Sleep -Milliseconds ([int]$p.NaturalDuration.TimeSpan.TotalMilliseconds + 150); $p.Close()")
    subprocess.run(["powershell", "-NoProfile", "-Command", script], env={**os.environ, "AV_MP3": path}, timeout=120)


def speak_as(label, text, fallback=None):
    """Speak `text` in `label`'s voice. `fallback(text)` is used when edge-tts cannot be used."""
    text = (text or "").strip()
    if not text:
        return
    path = None
    try:
        voice, pitch, rate = _profile(label)
        fd, path = tempfile.mkstemp(suffix=".mp3")
        os.close(fd)
        asyncio.run(asyncio.wait_for(_synth(text, voice, pitch, rate, path), timeout=15))
        with _PLAY_LOCK:
            _play_mp3(path)
    except Exception:
        if fallback:
            fallback(text)
    finally:
        if path:
            try:
                os.remove(path)
            except OSError:
                pass


# ------------------------------------------------------------------ live, in-character talking
NAMES = {"IRON_MAN": "Iron Man (Tony Stark): witty, confident, a little cocky",
         "CAPTAIN": "Captain America: calm, polite, a leader",
         "SPIDER_MAN": "Spider-Man: young, energetic, jokes",
         "HULK": "Hulk: strong, simple short words, friendly to the boss",
         "BLACK_WIDOW": "Black Widow: cool, precise, confident",
         "CHAT": "the AVENGERS core assistant: friendly"}
HELLO = {"IRON_MAN": "Hey boss!", "CAPTAIN": "Yes, boss.", "SPIDER_MAN": "Hey boss!",
         "HULK": "Hi boss!", "BLACK_WIDOW": "Boss.", "CHAT": "Hi boss."}
ASK = {"IRON_MAN": "Anything else you need?", "CAPTAIN": "What is the next task?",
       "SPIDER_MAN": "What are we doing next?", "HULK": "Hulk ready. What next?",
       "BLACK_WIDOW": "What is next?", "CHAT": "What next?"}


def ack_text(label, name, args):
    """Instant (no model) line spoken the moment a task starts."""
    h = HELLO.get(label, "Hi boss.")
    app = str((args or {}).get("name", "")).strip()
    if name == "open_app" and app:
        return f"{h} Opening {app}."
    if name == "type_text":
        return f"{h} Typing that now."
    return f"{h} On it."


def _ask_model(call_model, messages):
    box = {}

    def run():
        try:
            box["m"] = call_model(messages, temp=0.7, opts={"num_predict": 70})
        except Exception:
            pass
    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(12)   # a slow model must never freeze the conversation: fall back to the template
    try:
        return (box["m"].get("content") or "").strip()
    except Exception:
        return ""


def persona_line(label, user_text, result, ok, call_model, acked=False):
    """What the hero SAYS to you: made live by the model from what really happened, then a follow-up question."""
    fallback = (f"{HELLO.get(label, 'Hi boss.')} " if not acked else "") + (result if ok else "That did not work. " + result)
    fallback = fallback.strip() + " " + ASK.get(label, "What next?")
    sysmsg = (f"You are {NAMES.get(label, NAMES['CHAT'])}. You are talking OUT LOUD to your boss. Reply in 1 or 2 SHORT spoken sentences, "
              "in character, plain words, no emojis, no markdown, no lists. "
              + ("You already said hi and that you started, so do not greet again. " if acked else "Start with a quick hello to the boss. ")
              + "State ONLY what the result says really happened (never invent actions). "
              "Then ask ONE short helpful follow-up question (for example, if an app was opened, ask what to do in it).")
    msg = [{"role": "system", "content": sysmsg},
           {"role": "user", "content": f"Boss asked: {user_text}\nResult: {result}\nSucceeded: {ok}"}]
    out = _ask_model(call_model, msg)
    out = " ".join(out.replace("*", "").replace("#", "").split())
    if not out or len(out) > 300:
        return fallback
    return out
