"""Phase 45: faster answers. Instant small talk, the speech cache, no extra model call before speaking, and the timing lines."""
import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

import avengers_core as core
import avengers_voice as av


class QuickReplyTests(unittest.TestCase):
    def test_greetings_answer_at_once(self):
        for text in ("hi", "Hello.", "hey there", "Hi boss!", "yo"):
            self.assertIn("What do you need?", core.quick_reply("IRON_MAN", text) or "", text)
        self.assertTrue(core.quick_reply("IRON_MAN", "hi").startswith("Hi boss, Iron Man here"))
        self.assertTrue(core.quick_reply("CHAT", "hi").startswith("Hi boss, I am listening"))

    def test_thanks_and_how_are_you(self):
        self.assertEqual(core.quick_reply("HULK", "thank you"), "Anytime, boss.")
        self.assertIn("ready", core.quick_reply("HULK", "how are you"))

    def test_real_requests_still_go_to_the_model(self):
        for text in ("hi can you open notepad", "hello what is the weather", "open notepad", "how are you feeling about the report"):
            self.assertIsNone(core.quick_reply("IRON_MAN", text), text)

    def test_can_be_turned_off(self):
        with mock.patch.dict(os.environ, {"AVENGERS_QUICK_REPLIES": "0"}):
            self.assertIsNone(core.quick_reply("IRON_MAN", "hi"))

    def test_chat_as_makes_no_model_call_for_hi(self):
        with mock.patch.object(core, "call_model", side_effect=AssertionError("the model must not be called")), redirect_stdout(io.StringIO()):
            core.VOICE_ON = False
            log = []
            self.assertIn("Iron Man here", core.chat_as("IRON_MAN", "hi", log))


class SpeakAiTests(unittest.TestCase):
    def test_default_is_off_without_a_fast_model(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("AVENGERS_SPEAK_AI", None)
            os.environ.pop("AVENGERS_FAST_MODEL", None)
            self.assertFalse(av._speak_ai_on())
            os.environ["AVENGERS_FAST_MODEL"] = "qwen2.5:3b"
            self.assertTrue(av._speak_ai_on())

    def test_explicit_switch_wins(self):
        with mock.patch.dict(os.environ, {"AVENGERS_SPEAK_AI": "1"}):
            os.environ.pop("AVENGERS_FAST_MODEL", None)
            self.assertTrue(av._speak_ai_on())
        with mock.patch.dict(os.environ, {"AVENGERS_SPEAK_AI": "0", "AVENGERS_FAST_MODEL": "x"}):
            self.assertFalse(av._speak_ai_on())

    def test_persona_line_without_the_ai_calls_no_model(self):
        def boom(*a, **k):
            raise AssertionError("no model call expected")
        with mock.patch.dict(os.environ, {"AVENGERS_SPEAK_AI": "0"}):
            out = av.persona_line("HULK", "open notepad", "Opened notepad.", True, boom, acked=False, tools=["open_app"])
        self.assertIn("Opened notepad", out)

    def test_persona_line_with_the_ai_still_uses_the_model(self):
        calls = []
        with mock.patch.dict(os.environ, {"AVENGERS_SPEAK_AI": "1"}):
            av.persona_line("HULK", "open notepad", "Opened notepad.", True, lambda m, **k: calls.append(m) or {"content": "Hulk opened notepad. What next?"}, tools=["open_app"])
        self.assertTrue(calls)


class SpeechCacheTests(unittest.TestCase):
    def test_second_time_comes_from_the_cache(self):
        made = []

        def fake_synth(text, label, telugu=False):
            fd, path = tempfile.mkstemp(suffix=".wav")
            os.write(fd, b"RIFFfakeaudio")
            os.close(fd)
            made.append(text)
            return path

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(tempfile, "gettempdir", return_value=tmp), mock.patch.object(av, "_synth_file", fake_synth):
            a = av._synth_cached("Iron Man here. What do you need?", "IRON_MAN")
            b = av._synth_cached("Iron Man here. What do you need?", "IRON_MAN")
            self.assertEqual(len(made), 1, "made once, copied the second time")
            self.assertNotEqual(a, b, "each play gets its own file (the player deletes it)")
            self.assertEqual(open(b, "rb").read(), b"RIFFfakeaudio")
            av._synth_cached("Iron Man here. What do you need?", "HULK")   # another voice = another cache entry
            self.assertEqual(len(made), 2)

    def test_long_text_and_telugu_are_not_cached(self):
        made = []
        with mock.patch.object(av, "_synth_file", lambda t, l, telugu=False: made.append(t) or "x.wav"):
            av._synth_cached("word " * 40, "HULK")
            av._synth_cached("word " * 40, "HULK")
            av._synth_cached("short", "HULK", telugu=True)
            av._synth_cached("short", "HULK", telugu=True)
        self.assertEqual(len(made), 4)


class TimingTests(unittest.TestCase):
    def test_timing_line_shows_tokens_and_speed(self):
        buf = io.StringIO()
        with redirect_stdout(buf), mock.patch.object(core, "TIMING", True):
            core._note_timing({"prompt_eval_count": 2310, "eval_count": 40, "eval_duration": 4_000_000_000, "load_duration": 12_000_000_000}, 17.5)
        out = buf.getvalue()
        self.assertIn("17.5s", out)
        self.assertIn("prompt 2310 tokens", out)
        self.assertIn("10 tokens/s", out)
        self.assertIn("loading the model took 12.0s", out)

    def test_timing_can_be_hidden(self):
        buf = io.StringIO()
        with redirect_stdout(buf), mock.patch.object(core, "TIMING", False):
            core._note_timing({"eval_count": 1}, 1.0)
        self.assertEqual(buf.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
