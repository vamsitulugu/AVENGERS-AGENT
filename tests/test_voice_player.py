import os
import tempfile
import time
import types
import unittest
import wave
from unittest import mock

import numpy as np

import avengers_voice as v


def _wav(seconds=0.5):
    fd, path = tempfile.mkstemp(suffix=".wav")
    os.close(fd)
    t = np.arange(int(16000 * seconds)) / 16000
    pcm = (0.3 * np.sin(2 * np.pi * 440 * t) * 32767).astype("<i2")
    with wave.open(path, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
        w.writeframes(pcm.tobytes())
    return path


class FakeSD(types.SimpleNamespace):
    def __init__(self, play_seconds):
        super().__init__(played=[], stopped=0)
        self.until = 0
        self.play_seconds = play_seconds

    def play(self, audio, rate, device=None):
        self.played.append((len(audio), rate))
        self.until = time.time() + self.play_seconds

    def get_stream(self):
        return types.SimpleNamespace(active=time.time() < self.until)

    def stop(self):
        self.stopped += 1


class DirectPlayer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # the first decode imports faster-whisper, which takes seconds on Windows: do it here so it is not timed as playback
        path = _wav(0.1)
        try:
            v._decode(path)
        finally:
            os.remove(path)

    def setUp(self):
        self.path = _wav(0.5)
        v._STOP.clear()
        v._DIRECT_OK[0] = True

    def tearDown(self):
        os.remove(self.path)
        v._STOP.clear()

    def test_decodes_to_the_player_rate(self):
        audio = v._decode(self.path)
        self.assertAlmostEqual(len(audio) / v.PLAY_RATE, 0.5, delta=0.05)

    def test_plays_until_the_clip_ends(self):
        sd = FakeSD(0.3)
        with mock.patch.dict("sys.modules", {"sounddevice": sd}):
            t0 = time.time()
            v._play_audio(self.path)
        self.assertEqual(sd.played[0][1], v.PLAY_RATE)
        self.assertGreaterEqual(time.time() - t0, 0.28)
        self.assertEqual(sd.stopped, 1)

    def test_barge_in_stops_at_once(self):
        sd = FakeSD(30)
        v._STOP.set()
        with mock.patch.dict("sys.modules", {"sounddevice": sd}):
            t0 = time.time()
            v._play_audio(self.path)
        self.assertLess(time.time() - t0, 1)
        self.assertEqual(sd.stopped, 1)

    def test_falls_back_to_powershell_if_direct_fails(self):
        with mock.patch.object(v, "_play_direct", side_effect=OSError("no speakers")), \
                mock.patch.object(v, "_play_audio_powershell") as ps, mock.patch.object(v.sys, "platform", "linux"):
            v._play_audio(self.path)
        ps.assert_called_once_with(self.path)
        self.assertFalse(v._DIRECT_OK[0])


if __name__ == "__main__":
    unittest.main()
