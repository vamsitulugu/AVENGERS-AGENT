"""Phase 12 - MEDIA: play songs and videos, set the volume to an exact number, change the brightness.

  "play Butta Bomma"                  -> finds the first YouTube result and opens it (it starts playing)
  "play Butta Bomma on youtube" / "play Believer on spotify"
  "set volume to 40" / "volume 40" / "volume ni 40 cheyyi"
  "brightness 60" / "set brightness to 60"
  "what volume is it"                 -> reads the real level (needs pycaw; otherwise says it cannot read it)

Pause / next / previous / mute / volume up and down already work (media_key). This adds the missing pieces.
YouTube lookup uses one plain web request for the search page (no key, no account); if it fails, the search page is opened instead.
Spotify opens its desktop app's search (the song may need one click). AVENGERS_MEDIA=0 turns this module off.
"""
import re
import subprocess
import urllib.parse

YT_SEARCH = "https://www.youtube.com/results?search_query="
YT_WATCH = "https://www.youtube.com/watch?v="
_VIDEO_ID = re.compile(r'"videoId":"([A-Za-z0-9_-]{11})"')
_JUNK = re.compile(r"\b(song|songs|music|video|track|please|for me|on my (?:laptop|pc|computer))\b", re.I)


# ------------------------------------------------------------------ pure helpers (unit-tested)
def clean_query(q):
    q = _JUNK.sub(" ", str(q or ""))
    return re.sub(r"\s+", " ", q).strip(" .,!?'\"")[:120]


def first_video_id(html):
    m = _VIDEO_ID.search(html or "")
    return m.group(1) if m else ""


def clamp_percent(value):
    """'40' / '40%' / 'forty' -> 0..100 int. Raises ValueError for anything that is not a number."""
    s = ("" if value is None else str(value)).strip().lower().rstrip("%").strip()
    words = {"zero": 0, "ten": 10, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
             "eighty": 80, "ninety": 90, "hundred": 100, "full": 100, "max": 100, "half": 50}
    if s in words:
        return words[s]
    return max(0, min(100, int(float(s))))


def volume_key_plan(target, current=None):
    """Windows has no 'set volume' key, only up/down (2% each). -> list of ('volumedown'|'volumeup', count).
    With no known current level: go to 0 first (50 presses down), then up."""
    t = clamp_percent(target)
    if current is None:
        plan = [("volumedown", 50)]
        if t > 0:
            plan.append(("volumeup", round(t / 2)))
        return plan
    diff = round((t - clamp_percent(current)) / 2)
    return [("volumeup", diff)] if diff > 0 else [("volumedown", -diff)] if diff < 0 else []


# ------------------------------------------------------------------ tools
def _ps(script, timeout=15):
    # a short wait is fine: the volume keys are sent one after the other
    return subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, text=True, timeout=timeout)


def make_tools(core, fetch=None, opener=None, key_press=None, ps=None):
    """fetch / opener / key_press / ps are injectable so the tests never touch the web or the keyboard."""
    def _fetch(url):
        if fetch:
            return fetch(url)
        import requests
        r = requests.get(url, timeout=8, headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en-US,en;q=0.8"})
        return r.text if r.status_code == 200 else ""

    def _open(url):
        (opener or core.open_url)(url)

    def _keys(plan):
        if key_press:
            return key_press(plan)
        # one PowerShell call presses the volume keys (174 = down, 175 = up): fast, and harmless
        code = {"volumedown": 174, "volumeup": 175}
        script = "$w=New-Object -ComObject WScript.Shell; " + " ".join(f"1..{n} | ForEach-Object {{ $w.SendKeys([char]{code[k]}) }};" for k, n in plan if n > 0)
        if any(n > 0 for _, n in plan):
            (ps or _ps)(script, 30)

    def media_play(query: str, where: str = "youtube") -> str:
        q = clean_query(query)
        if not q:
            return "ERROR: what should I play?"
        where = (where or "youtube").strip().lower()
        if where.startswith("spot"):
            try:
                (opener or _startfile)("spotify:search:" + urllib.parse.quote(q))
                return f"Opened Spotify for '{q}'. Press play on the first result if it does not start."
            except Exception:
                _open("https://open.spotify.com/search/" + urllib.parse.quote(q))
                return f"Opened Spotify on the web for '{q}'."
        url = YT_SEARCH + urllib.parse.quote_plus(q)
        try:
            vid = first_video_id(_fetch(url))
        except Exception:
            vid = ""
        if vid:
            _open(YT_WATCH + vid)
            return f"Playing '{q}' on YouTube."
        _open(url)
        return f"I opened the YouTube results for '{q}' (could not pick the first video by myself)."

    def volume_set(percent: str) -> str:
        try:
            t = clamp_percent(percent)
        except ValueError:
            return "ERROR: say a number from 0 to 100, for example: set volume to 40."
        cur = _read_volume(ps)
        _keys(volume_key_plan(t, cur))
        return f"Volume set to about {t} percent."

    def volume_get() -> str:
        cur = _read_volume(ps)
        return f"The volume is {cur} percent." if cur is not None else "I cannot read the exact volume. Say 'set volume to 40' and I will set it."

    def brightness_set(percent: str) -> str:
        try:
            t = clamp_percent(percent)
        except ValueError:
            return "ERROR: say a number from 0 to 100, for example: brightness 60."
        script = f"(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods).WmiSetBrightness(1,{t})"
        try:
            r = (ps or _ps)(script)
        except Exception as e:
            return f"ERROR: could not change the brightness ({type(e).__name__})."
        if getattr(r, "returncode", 0) != 0:
            return "ERROR: this screen does not allow brightness control from here (common on desktop monitors)."
        return f"Brightness set to {t} percent."

    return media_play, volume_set, volume_get, brightness_set


def _startfile(target):
    import os
    os.startfile(target)   # Windows only


def _read_volume(ps=None):
    """Real master volume 0-100 through pycaw if it is installed, else None."""
    try:
        from ctypes import POINTER, cast
        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
        dev = AudioUtilities.GetSpeakers()
        iface = dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        return round(cast(iface, POINTER(IAudioEndpointVolume)).GetMasterVolumeLevelScalar() * 100)
    except Exception:
        return None


S = {"type": "string"}
SPEC = {
    "media_play": ("Play a song or video. query = the song/artist/video name. where = youtube (default) or spotify.", {"query": S, "where": S}, ["query"]),
    "volume_set": ("Set the speaker volume to an exact percent (0-100).", {"percent": S}, ["percent"]),
    "volume_get": ("Say what the speaker volume is now.", {}, []),
    "brightness_set": ("Set the screen brightness to an exact percent (0-100) on a laptop screen.", {"percent": S}, ["percent"]),
}
HEROES = {"SPIDER_MAN": ["media_play", "volume_set", "volume_get", "brightness_set"], "HULK": ["media_play", "volume_set", "brightness_set"]}
ROUTE_RULES = [
    ("SPIDER_MAN", r"^\W*(?:please\s+)?(?:play|put on)\s+\S|\b(?:set\s+)?(?:volume|brightness)\s+(?:to\s+)?\d"),
]

_PLAY = re.compile(r"^(?:play|put on|start playing|stream)\s+(.+?)(?:\s+(?:on|in|using)\s+(youtube|spotify|yt))?$", re.I)
_VOL = re.compile(r"^(?:set\s+)?(?:the\s+)?(?:volume|sound)\s*(?:to|at|=)?\s*(\d{1,3}|zero|ten|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|full|max|half)\s*(?:%|percent)?$|"
                  r"^(?:make|turn)\s+(?:the\s+)?(?:volume|sound)\s+(?:to\s+)?(\d{1,3})\s*(?:%|percent)?$", re.I)
_VOL_GET = re.compile(r"^what(?:'s| is)\s+(?:the\s+)?(?:current\s+)?(?:volume|sound)(?:\s+(?:level|now|right now))?$|^how loud is it$", re.I)
_BRIGHT = re.compile(r"^(?:set\s+)?(?:the\s+)?(?:screen\s+)?brightness\s*(?:to|at|=)?\s*(\d{1,3}|zero|ten|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|full|max|half)\s*(?:%|percent)?$", re.I)
_NOT_PLAY = re.compile(r"^(?:the\s+)?(?:game|games|chess|cricket|football|video game|role|with)\b", re.I)


_YT_FIND = re.compile(r"^(?:in\s+(?:the\s+|my\s+)?(?:browser|chrome|edge)[, ]+)?(?:open\s+youtube\s+and\s+)?(?:search|find|look\s*up)\s+(?:for\s+)?(.+?)\s+(?:in|on)\s+(?:you\s*tube|yt)$|"
                      r"^(?:in\s+(?:the\s+|my\s+)?(?:browser|chrome|edge)[, ]+)?(?:search|find)\s+(?:in|on)\s+you\s*tube\s+(?:for\s+)?(.+)$|^you\s*tube\s+search\s+(?:for\s+)?(.+)$", re.I)


def media_fast(text):
    t = text.strip().rstrip(".!")
    m = _YT_FIND.match(t)
    if m:
        q = clean_query(m.group(1) or m.group(2) or m.group(3))
        if q and q.lower() not in ("anything", "something", "it", "that"):
            return ("HULK", "open_url", {"url": YT_SEARCH + urllib.parse.quote_plus(q)})
    m = _VOL.match(t)
    if m:
        return ("SPIDER_MAN", "volume_set", {"percent": m.group(1) or m.group(2)})
    if _VOL_GET.match(t):
        return ("SPIDER_MAN", "volume_get", {})
    m = _BRIGHT.match(t)
    if m:
        return ("SPIDER_MAN", "brightness_set", {"percent": m.group(1)})
    m = _PLAY.match(t)
    if m and not _NOT_PLAY.match(m.group(1)) and clean_query(m.group(1)) and \
            m.group(1).lower() not in ("it", "that", "this", "music", "a song", "some music", "the music"):
        where = "spotify" if (m.group(2) or "").lower().startswith("spot") else "youtube"
        return ("SPIDER_MAN", "media_play", {"query": m.group(1), "where": where})
    return None


def install(core):
    funcs = dict(zip(("media_play", "volume_set", "volume_get", "brightness_set"), make_tools(core)))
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
    core.BRAIN_GROUPS["media"] = ["media_play", "volume_set", "volume_get", "brightness_set", "media_key"]
    core.BRAIN_KEYWORDS["media"] = r"\b(play|song|songs|music|video|youtube|spotify|volume|brightness|louder|quieter)\b"
