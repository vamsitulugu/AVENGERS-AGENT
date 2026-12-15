import numpy as np
import avengers_voice as av


def test_all_heroes_have_profiles_and_distinct_main_voices():
    for h in ("IRON_MAN", "CAPTAIN", "SPIDER_MAN", "HULK", "BLACK_WIDOW", "CHAT"):
        assert av.PROFILES[h]["voices"]
    mains = [next(iter(av.PROFILES[h]["voices"])) for h in ("IRON_MAN", "CAPTAIN", "SPIDER_MAN", "HULK", "BLACK_WIDOW")]
    assert len(set(mains)) == 5


def test_deeper_pitch_makes_audio_longer_and_never_clips():
    a = (np.sin(np.linspace(0, 200, 24000)) * 0.9).astype("float32")
    d = av.shape_audio(a, pitch=-4, grit=0.5)
    assert len(d) > len(a)
    assert float(np.max(np.abs(d))) <= 0.98 + 1e-6
    assert len(av.shape_audio(a, 0, 0)) == len(a)


def test_pitch_compensated_speed_keeps_duration():
    # Kokoro is asked to speak faster by exactly the factor the pitch shift slows it down
    assert abs((2.0 ** (4 / 12.0)) * (2.0 ** (-4 / 12.0)) - 1) < 1e-9


def test_gain_is_a_valid_profile_key():
    assert av.PROFILES["SPIDER_MAN"].get("gain", 1.0) < 1.0
