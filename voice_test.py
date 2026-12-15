"""Hear the hero voices.   python voice_test.py            -> every hero says a line
                          python voice_test.py HULK       -> one hero
Try your own mix without editing anything:
   python voice_test.py HULK --voices bm_george:0.6,bm_lewis:0.4 --pitch -5 --speed 0.8 --grit 0.4
When you like it, put the same values in avengers_voices.json:
   {"HULK": {"voices": {"bm_george": 0.6, "bm_lewis": 0.4}, "pitch": -5, "speed": 0.8, "grit": 0.4}}"""
import argparse
import sys

import avengers_voice as av

LINES = {
    "IRON_MAN": "Hi boss, this is Iron Man. I already ran the numbers, and yes, it is as good as it sounds.",
    "CAPTAIN": "Hello boss, Captain America here. Stay calm, we have a plan, and the team is ready.",
    "SPIDER_MAN": "Hi boss, this is Spider-Man! Okay, that was fast, I am already on it!",
    "HULK": "Hi boss, this is Hulk. Hulk finish task. Hulk smash that bug.",
    "BLACK_WIDOW": "Hello boss, Black Widow here. Quiet and clean. The job is done.",
    "CHAT": "Hello boss, I am the Core. What can we do for you?",
}


def play(samples):
    import sounddevice as sd
    sd.play(samples, av.SAMPLE_RATE)
    sd.wait()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("hero", nargs="?", help="IRON_MAN CAPTAIN SPIDER_MAN HULK BLACK_WIDOW CHAT (default: all)")
    ap.add_argument("--voices", help="name:weight,name:weight   e.g. am_michael:0.7,am_eric:0.3")
    ap.add_argument("--speed", type=float)
    ap.add_argument("--pitch", type=float, help="semitones, negative = deeper")
    ap.add_argument("--grit", type=float, help="0..1")
    ap.add_argument("--gain", type=float, help="volume, 1.0 = normal, 0.7 = quieter")
    ap.add_argument("--text")
    a = ap.parse_args()
    heroes = [a.hero.upper()] if a.hero else list(LINES)
    for h in heroes:
        if h not in av.PROFILES:
            sys.exit(f"Unknown hero {h}. Choose from: {', '.join(av.PROFILES)}")
        pr = dict(av.PROFILES[h])
        if a.voices:
            pr["voices"] = {n: float(w or 1) for n, _, w in (x.partition(":") for x in a.voices.split(","))}
        for k in ("speed", "pitch", "grit", "gain"):
            if getattr(a, k) is not None:
                pr[k] = getattr(a, k)
        print(f"{h}: {pr}")
        play(av.kokoro_audio(a.text or LINES[h], pr))


if __name__ == "__main__":
    main()
