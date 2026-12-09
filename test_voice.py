"""Test one hero's cloned voice (replaces test_ironman_voice.py / test_ironman_telugu.py).

    python test_voice.py captain          English (XTTS-v2)
    python test_voice.py hulk --te        Telugu (IndicF5)
    python test_voice.py all              English, all heroes that have a sample
"""
import os
import sys
import time

import avengers_voice as v

LINES = {"iron_man": "Jarvis, run the numbers. Actually, never mind, I already did.",
         "captain": "Avengers, assemble. We move together, and we finish this.",
         "spider_man": "Hey boss! Your task is done, and I only made a little mess.",
         "hulk": "Hulk finished. Hulk good. What next, boss?",
         "black_widow": "Target located. Everything is under control, boss."}
TE_LINE = "\u0c28\u0c2e\u0c38\u0c4d\u0c24\u0c47 \u0c2c\u0c3e\u0c38\u0c4d! \u0c0f\u0c02 \u0c1a\u0c47\u0c2f\u0c2e\u0c02\u0c1f\u0c3e\u0c30\u0c41?"


def main():
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    te = "--te" in sys.argv
    if not a or (a[0] != "all" and a[0] not in LINES):
        print(__doc__)
        sys.exit(1)
    heroes = list(LINES) if a[0] == "all" else [a[0]]
    here = os.path.dirname(os.path.abspath(__file__))
    out_dir = os.path.join(here, "voice_tests")
    os.makedirs(out_dir, exist_ok=True)
    for h in heroes:
        ref = v.TE_CLONE_REFS[h][0] if te else v.CLONE_REFS[h]
        if not os.path.exists(ref):
            print(f"[{h}] no sample yet ({os.path.basename(ref)}): skipped")
            continue
        t = time.time()
        out = os.path.join(out_dir, f"{h}_{'te' if te else 'en'}_{int(t)}.wav")
        if te:
            v._te_clone_synth(TE_LINE, h, out)
        else:
            v._clone_synth(LINES[h], h, out)
        print(f"[{h}] done in {time.time() - t:.1f}s -> {out}")
        if len(heroes) == 1 and hasattr(os, "startfile"):
            os.startfile(out)


if __name__ == "__main__":
    main()
