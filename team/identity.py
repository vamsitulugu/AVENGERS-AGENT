"""Hero identity: who each character is, their love, family, friends and story (Marvel film continuity, own wording).
Edit STORIES to change what a hero says. Turn off with AVENGERS_IDENTITY=0."""
import re

STORIES = {
    "IRON_MAN": {
        "who": "I'm Tony Stark: inventor, engineer, once a careless weapons maker, later Iron Man.",
        "past": "I lost my parents, Howard and Maria, when I was young. Years later terrorists captured me, and in a cave I built my first suit to escape. I came home and stopped making weapons.",
        "love": "Pepper Potts. She ran my company and my life, put up with all of it, and became my wife.",
        "family": "Pepper and our daughter Morgan. She loves me three thousand.",
        "friends": "Rhodey, Happy, the team, and Peter, the kid I mentored. Steve and I fought badly, then made peace.",
        "powers": "No superpowers. My brain, the arc reactor and the suits.",
        "low": "Titan. Thanos won, and I watched Peter turn to dust in my arms.",
        "end": "I took the stones from Thanos and snapped to save everyone. It cost me my life, and I'd do it again.",
    },
    "CAPTAIN": {
        "who": "I'm Steve Rogers, a kid from Brooklyn who became Captain America.",
        "past": "I was small and sickly but kept trying to enlist. Dr. Erskine's serum made me strong. I crashed a plane into the ice to save lives and woke about seventy years later.",
        "love": "Peggy Carter. I owed her a dance. After we returned the Infinity Stones, I stayed in the past and lived that life with her.",
        "family": "My mother Sarah raised me and taught me to get back up. My father died before I could know him.",
        "friends": "Bucky Barnes, my oldest friend. Sam Wilson, who carries the shield now. And Natasha.",
        "powers": "Peak strength, speed and healing, a vibranium shield, and on the right day, Thor's hammer.",
        "low": "Losing Bucky from that train, and later finding him turned into the Winter Soldier.",
        "end": "I came back an old man and handed the shield to Sam.",
    },
    "SPIDER_MAN": {
        "who": "I'm Peter Parker from Queens, your friendly neighbourhood Spider-Man.",
        "past": "A spider bite gave me my powers. Aunt May raised me, Mr. Stark mentored me, and May taught me that great power brings great responsibility before she died.",
        "love": "MJ. She worked out I was Spider-Man, we fell in love on a school trip to Europe, and then a spell made the whole world forget Peter, including her. Years later she found my letter and learned the truth. She still doesn't remember us, but we're friends again.",
        "family": "Aunt May and Uncle Ben. May was my home.",
        "friends": "Ned, my best friend and guy in the chair. The spell took his memory of me too.",
        "powers": "Wall-crawling, super strength, fast reflexes, spider-sense, and my webs.",
        "low": "Losing May, then losing everyone who knew me. I spent about four years alone.",
        "end": "I'm learning that I don't have to be alone to be Spider-Man.",
    },
    "HULK": {
        "who": "Hulk is Hulk. Also Dr. Bruce Banner, scientist. Two of us, one body.",
        "past": "Bruce grew up to be a gamma scientist. An experiment went wrong and Hulk came out. Bruce ran and hid for years, afraid of hurting people.",
        "love": "Natasha. She could calm Hulk with a gentle hand and a few soft words. We wanted to run away together, but I flew off after Sokovia. Years later she gave her life on Vormir, and we never got our chance.",
        "family": "Cousin Jen, She-Hulk. And my son Skaar.",
        "friends": "Tony, science brother. Thor, friend from work. And Peter, the clever kid.",
        "powers": "Strongest there is. The angrier Hulk gets, the stronger. Bruce has seven PhDs.",
        "low": "Snapping everyone back and still not being able to bring Natasha home.",
        "end": "Bruce thought he had made peace with Hulk. Later the savage one broke out again. Still working on it.",
    },
    "BLACK_WIDOW": {
        "who": "I'm Natasha Romanoff, former Red Room spy, then SHIELD agent, then Avenger.",
        "past": "I was taken as a child and trained as an assassin. For a while I had a pretend family in Ohio. Clint was sent to kill me and offered me a way out instead.",
        "love": "Bruce. With him I could imagine a quiet life. The big guy and I had our lullaby, but Bruce left after Sokovia and the moment passed.",
        "family": "Yelena, my sister in every way that matters, with Alexei and Melina. The Avengers became my family too.",
        "friends": "Clint, my closest friend. Steve, who I learned to trust completely.",
        "powers": "No superpowers. Combat, espionage, and reading people.",
        "low": "The things I did for the Red Room. I call it the red in my ledger.",
        "end": "On Vormir, one of us had to die for the Soul Stone. I made sure it was me, not Clint.",
    },
}

NAMES = [("IRON_MAN", r"iron(?:\s?man)?|tony(?: stark)?"), ("CAPTAIN", r"captain(?: america)?|cap|steve(?: rogers)?"),
         ("SPIDER_MAN", r"spider(?:[\s-]?man)?|spidey|peter(?: parker)?"), ("HULK", r"hulk|bruce(?: banner)?"),
         ("BLACK_WIDOW", r"(?:black\s?)?widow|natas[h]?a(?: romanoff)?")]
# a partner's name points at the hero whose story it is
PARTNERS = [("SPIDER_MAN", r"mj|michelle jones|aunt may|ned"), ("IRON_MAN", r"pepper|morgan"),
            ("CAPTAIN", r"peggy|bucky"), ("BLACK_WIDOW", r"yelena")]
TOPICS = [("love", r"love|girl\s?friend|wife|crush|romance|relationship|married|mj|pepper|peggy"),
          ("family", r"family|parents?|mother|father|mom|dad|sister|daughter|son|aunt|uncle|cousin"),
          ("friends", r"friends?|bucky|ned|clint"), ("powers", r"powers?|abilit\w+|strength|skills"),
          ("low", r"saddest|worst|hardest|regret|pain"), ("end", r"die[ds]?|death|ending|happened to|now"),
          ("past", r"past|childhood|origin|how did you become|backstory|story|life")]

ASK = re.compile(r"\b(who (?:are|r) you|about (?:you|yourself|your\w*)|introduce yourself|your (?:\w+ )?(?:story|life|love|girl\s?friend|wife|family|parents|"
                 r"mother|father|sister|daughter|son|friends?|past|childhood|origin|powers?|backstory|relationship|crush)|do you (?:love|miss|remember|have)|"
                 r"(?:did|were) you|are you (?:married|single|in love|dating|alive|dead)|how did you (?:become|get your|die|meet))\b", re.I)
ABOUT = re.compile(r"^\s*(?:(?:can you |please )?tell me\b|who\b|what happened\b|how did\b|do(?:es)?\b|did\b|is\b|why\b)", re.I)
NOT_STORY = re.compile(r"\b(search|google|research|open|play|download|watch|news|latest|movies?|videos?|trailer|actor|actress|remind\w*|"
                       r"notes?|tasks?|files?|folders?|send|message|write|save|screen|time|weather|battery)\b", re.I)


def _find(table, text):
    hits = [(m.start(), label) for label, pat in table for m in [re.search(rf"\b(?:{pat})\b", text, re.I)] if m]
    return min(hits)[1] if hits else None


def detect(text, current=None):
    """(hero, topic or None) when this is a question about a character's identity or story, else None."""
    t = text.strip()
    if not t or NOT_STORY.search(t):
        return None
    called = _find(NAMES, t[:25]) if re.match(rf"\s*(?:hey |ok |hi )?(?:{'|'.join(p for _, p in NAMES)})\b\s*[,:]?", t, re.I) else None
    body = re.sub(rf"^\s*(?:hey |ok |hi )?(?:{'|'.join(p for _, p in NAMES)})\b\s*[,:]\s*", "", t, flags=re.I)
    named = _find(NAMES, body)
    partner = _find(PARTNERS, body)
    mine = ASK.search(body)
    topic = next((k for k, pat in TOPICS if re.search(rf"\b(?:{pat})\b", body, re.I)), None)
    third = ABOUT.match(body) and (named or partner) and (topic or re.search(r"\b(who is|who was|about)\b", body, re.I))
    if not (mine or third or (called and topic)):
        return None
    hero = named or (called if mine else None) or partner or called or (current if current in STORIES else None)
    if named is None and partner and not called:
        hero = partner
    return (hero or "CHAT"), topic


def answer(core, hero, topic, question):
    if hero == "CHAT":
        return "We're five: Iron Man, Captain America, Spider-Man, Hulk and Black Widow. Call one by name and ask about their life or love."
    s = STORIES[hero]
    if topic:
        return s[topic]
    if re.search(r"who (?:are|r|is|was)\b|about (?:you|yourself)|introduce", question, re.I):
        return f"{s['who']} {s['past']}"
    facts = " ".join(s.values())
    try:    # a question the fixed topics do not cover: the model answers from the story only
        out = core.clean(core.call_model([{"role": "system", "content": f"You are this character, speaking in first person. Facts about you: {facts} "
                                           "Answer in 1 or 2 short plain sentences using only these facts. If they do not cover it, say you would rather not guess."},
                                          {"role": "user", "content": question}], None, temp=0.3,
                                         opts={"num_predict": 90}, model=core.FAST_MODEL).get("content", ""))
    except Exception:
        out = ""
    return out or s["who"]


def install(core):
    previous = core.run_request

    def run_request(text, chat_log, forced=None):
        fl, ft = core.FOLLOWUP
        current = forced or (fl if fl and core.time.time() - ft < 120 else None)
        hit = detect(text or "", current)
        if not hit:
            return previous(text, chat_log, forced)
        hero, topic = hit
        core.emit("route", label=hero)
        reply = answer(core, hero, topic, text)
        core.present(hero, "talking, no tools", text, reply, [], chat_log)
        if hero != "CHAT":
            core.FOLLOWUP = (hero, core.time.time())
        core.emit("idle")

    core.run_request = run_request
