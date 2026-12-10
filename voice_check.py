"""Voice check: finds exactly which part of the hero voices is silent on this PC.

    .\\.venv\\Scripts\\python.exe voice_check.py

Plays 5 short sounds, one at a time, and asks after each one if you heard it. Close AVENGERS first.
Everything is also written to voice_check.log, so a screenshot of the end is enough."""
import os
import sys
import tempfile
import time
import traceback

LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "voice_check.log")
RESULTS = []


def log(msg):
    print(msg)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(msg + "\n")


def heard(question):
    try:
        ans = input(f"   >>> {question} Did you hear it? (y/n): ").strip().lower()
    except EOFError:
        ans = "?"
    log(f"   answer: {ans}")
    return ans.startswith("y")


def step(name, fn):
    log(f"\n== {name}")
    t0 = time.time()
    try:
        ok = fn()
        log(f"   finished in {time.time() - t0:.1f}s")
    except Exception as e:
        log(f"   FAILED after {time.time() - t0:.1f}s: {type(e).__name__}: {e}")
        with open(LOG, "a", encoding="utf-8") as f:   # details for me, kept off the screen
            f.write("   " + traceback.format_exc().strip().replace("\n", "\n   ") + "\n")
        ok = False
    RESULTS.append((name, ok))
    return ok


def devices():
    import sounddevice as sd
    log(f"   sounddevice {sd.__version__}")
    out = sd.query_devices(kind="output")
    log(f"   default speaker: {out['name']}  (channels {out['max_output_channels']}, {out['default_samplerate']:.0f} Hz)")
    for i, d in enumerate(sd.query_devices()):
        if d["max_output_channels"] > 0:
            log(f"     speaker #{i}: {d['name']}")
    return True


def beep():
    import numpy as np
    import sounddevice as sd
    t = np.arange(int(24000 * 0.8)) / 24000
    sd.play((0.3 * np.sin(2 * np.pi * 440 * t)).astype("float32"), 24000)
    sd.wait()
    return heard("A beep from Python (sounddevice).")


def windows_voice():
    import avengers_voice as v
    v._sapi_speak("IRON_MAN", "Hello boss, this is Iron Man. English voice check.")
    return heard("Iron Man in ENGLISH (built-in Windows voice).")


TE_FILE = {}


def telugu_make():
    import avengers_voice as v
    path = v._synth_file("హా బాస్, నేను ఐరన్ మ్యాన్ ని. తెలుగు వాయిస్ చెక్.", "IRON_MAN", telugu=True)
    TE_FILE["path"] = path
    size = os.path.getsize(path)
    audio = v._decode(path)
    log(f"   online Telugu voice made {size} bytes, {len(audio) / v.PLAY_RATE:.1f}s of sound, loudest {float(abs(audio).max()):.2f}")
    return size > 1000 and len(audio) > 0


def telugu_direct():
    import avengers_voice as v
    v._STOP.clear()
    v._play_direct(TE_FILE["path"])
    return heard("Iron Man in TELUGU, played by Python.")


def telugu_powershell():
    import avengers_voice as v
    v._play_audio_powershell(TE_FILE["path"])
    return heard("The same TELUGU line, played by PowerShell.")


def main():
    open(LOG, "w", encoding="utf-8").close()
    log(f"AVENGERS voice check  {time.strftime('%Y-%m-%d %H:%M:%S')}  Python {sys.version.split()[0]}  {sys.platform}")
    step("1. Speakers", devices)
    step("2. Beep", beep)
    step("3. English Windows voice", windows_voice)
    if step("4. Make the Telugu voice (needs internet)", telugu_make):
        step("5. Play Telugu with Python", telugu_direct)
        step("6. Play Telugu with PowerShell", telugu_powershell)
        try:
            os.remove(TE_FILE["path"])
        except OSError:
            pass
    log("\n== RESULT")
    for name, ok in RESULTS:
        log(f"   {'OK  ' if ok else 'NO  '} {name}")
    log(f"\nSaved to {LOG}. Send a screenshot of this RESULT block.")


if __name__ == "__main__":
    main()
