"""Turn YOUR OWN recording into a voice sample for one hero.

    python prepare_voice.py captain  my_captain_take.mp3            -> CAPTAIN_VOICE_final.wav      (English, XTTS)
    python prepare_voice.py hulk     my_hulk_take.wav  --te         -> HULK_TE_REF.wav              (Telugu, IndicF5)
                                                                       then create HULK_TE_REF.txt with the exact words said

Hero names: iron_man  captain  spider_man  hulk  black_widow
It makes the clip mono, removes long pauses, evens the volume and cuts it to a safe length.
Works with mp3, wav and m4a (even an .m4a renamed to .mp3; that case needs ffmpeg).
"""
import os
import shutil
import subprocess
import sys
import tempfile

import librosa
import numpy as np
import soundfile

def load_audio(src, sr):
    """librosa first; if it cannot read the file (e.g. an .m4a renamed to .mp3), decode it with ffmpeg."""
    try:
        return librosa.load(src, sr=sr, mono=True)[0]
    except Exception:
        ff = shutil.which("ffmpeg")
        if not ff:
            try:
                import imageio_ffmpeg
                ff = imageio_ffmpeg.get_ffmpeg_exe()
            except Exception:
                ff = None
        if not ff:
            print("Cannot read this file. Install ffmpeg (Windows: winget install Gyan.FFmpeg) and run again,\n"
                  "or re-export the recording as a normal .wav.")
            sys.exit(1)
        tmp = tempfile.mktemp(suffix=".wav")
        subprocess.run([ff, "-v", "error", "-y", "-i", src, "-ac", "1", "-ar", str(sr), tmp], check=True)
        try:
            return librosa.load(tmp, sr=sr, mono=True)[0]
        finally:
            os.remove(tmp)


PREFIX = {"iron_man": "IRONMAN", "captain": "CAPTAIN", "spider_man": "SPIDERMAN", "hulk": "HULK", "black_widow": "BLACKWIDOW"}


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    te = "--te" in sys.argv
    if len(args) != 2 or args[0] not in PREFIX:
        print(__doc__)
        sys.exit(1)
    hero, src = args
    here = os.path.dirname(os.path.abspath(__file__))
    sr, max_s = (24000, 10.0) if te else (22050, 20.0)
    y = load_audio(src, sr)
    # keep only the speech: cut long pauses down to a short gap, so the clip is dense with voice
    parts = [y[a:b] for a, b in librosa.effects.split(y, top_db=30)]
    if not parts:
        print("The recording is silent.")
        sys.exit(1)
    gap = np.zeros(int(0.15 * sr), dtype=y.dtype)
    y = np.concatenate([x for p in parts for x in (p, gap)][:-1])
    y = y[: int(max_s * sr)]
    peak = float(np.max(np.abs(y))) if len(y) else 0.0
    if peak == 0:
        print("The recording is silent.")
        sys.exit(1)
    y = y / peak * 0.9
    secs = len(y) / sr
    out = os.path.join(here, f"{PREFIX[hero]}_TE_REF.wav" if te else f"{PREFIX[hero]}_VOICE_final.wav")
    soundfile.write(out, y, sr)
    print(f"Saved {out}  ({secs:.1f} s)")
    if secs < 6:
        print("Warning: under 6 seconds. Use 10-20 s of clear speech for a better clone.")
    if te:
        txt = out.replace("_TE_REF.wav", "_TE_REF.txt")
        print(f"Now create {txt} (UTF-8) containing EXACTLY the words spoken in the clip."
              + ("" if os.path.exists(txt) else "  <- missing"))


if __name__ == "__main__":
    main()
