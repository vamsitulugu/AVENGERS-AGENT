"""Run once:  python test_ironman_telugu.py
Needs IRONMAN_TE_REF.wav and IRONMAN_TE_REF.txt next to this file (a recording of YOUR OWN voice + its exact words)."""
import os, time, avengers_voice as v

t = time.time()
print("Loading IndicF5 (first run downloads the model)...")
v._load_indicf5()
print(f"Loaded in {time.time() - t:.0f}s. Making a Telugu line in your recorded voice...")
t = time.time()
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), f"ironman_te_test_{int(time.time())}.wav")
v._te_clone_synth("\u0c28\u0c2e\u0c38\u0c4d\u0c24\u0c47 \u0c2c\u0c3e\u0c38\u0c4d! \u0c0f\u0c02 \u0c1a\u0c47\u0c2f\u0c2e\u0c02\u0c1f\u0c3e\u0c30\u0c41?", "iron_man", out)
print(f"Done in {time.time() - t:.1f}s -> {out}")
os.startfile(out)
