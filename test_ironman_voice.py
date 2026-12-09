"""Run this ONCE in a terminal (not from the app):  python test_ironman_voice.py
It downloads the XTTS-v2 model (~2 GB), asks you to accept its license (type y), and makes ironman_test.wav."""
import os, time, avengers_voice as v

t = time.time()
print("Loading XTTS (first run downloads the model)...")
v._load_xtts()
print(f"Loaded in {time.time()-t:.0f}s. Making a line in the cloned voice...")
t = time.time()
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), f"ironman_test_{int(time.time())}.wav")
v._clone_synth("Jarvis, run the numbers. Actually, never mind, I already did.", "iron_man", out)
print(f"Done in {time.time()-t:.1f}s -> {out}")
os.startfile(out)

