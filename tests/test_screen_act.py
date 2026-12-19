"""Tests for screen_act: explain error / summarize / translate / reply. The window, the model, Google and the clipboard are FAKES.
Run:  python -m unittest tests.test_screen_act -v"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["AVENGERS_DATA"] = tempfile.mkdtemp()
from team import screen_act as sa


class Core:
    def clean(self, t):
        return t.strip()


def tool(data="Text: hello", ocr="", model="OK.", translated="తెలుగు", boom=False):
    seen = {"prompts": [], "clip": [], "tr": []}

    def reader(**kw):
        if boom:
            raise RuntimeError("I cannot find a normal window to look at")
        return {"app": "Notepad", "title": "x - Notepad", "data": data, "ocr": ocr, "used": ["ui"]}

    def model_call(msgs):
        seen["prompts"].append(msgs)
        return model

    def translator(text, sl, tl):
        seen["tr"].append((text, tl))
        return translated

    return sa.make_tool(Core(), reader, model_call, translator, seen["clip"].append), seen


class PhraseTests(unittest.TestCase):
    def test_explain_error(self):
        for t in ("explain this error", "what does this error mean", "what's this error message", "why am I getting this error",
                  "fix this error", "Please explain the exception.", "what is wrong here"):
            self.assertEqual(sa.act_fast(t)[2]["mode"], "explain_error", t)

    def test_summarize(self):
        for t in ("summarize this page", "summarise this", "summarize the article", "give me a summary of this email", "tldr", "sum up this window"):
            self.assertEqual(sa.act_fast(t)[2]["mode"], "summarize", t)

    def test_translate(self):
        self.assertEqual(sa.act_fast("translate this to Telugu")[2], {"mode": "translate", "language": "telugu"})
        self.assertEqual(sa.act_fast("translate this page into Hindi")[2]["language"], "hindi")
        self.assertEqual(sa.act_fast("translate this")[2]["language"], "english")
        self.assertIsNone(sa.act_fast("translate this to Klingon"))

    def test_reply(self):
        self.assertEqual(sa.act_fast("reply to this message")[2], {"mode": "reply", "hint": ""})
        self.assertEqual(sa.act_fast("reply to this message saying yes I will come")[2]["hint"], "yes I will come")
        self.assertEqual(sa.act_fast("write a reply")[2]["mode"], "reply")

    def test_normal_sentences_are_left_alone(self):
        for t in ("open notepad", "what is the time", "what's in my window", "reply", "summarize my day for me please thanks a lot", "translate",
                  "explain quantum physics", "list my tasks", "answer the phone"):
            r = sa.act_fast(t)
            self.assertTrue(r is None or t in ("translate", "reply"), t)


class ToolTests(unittest.TestCase):
    def test_explain_uses_window_text_and_warns_model_about_injection(self):
        f, seen = tool(data="Text: ModuleNotFoundError: No module named 'x'", model="A module is missing. Run pip install x.")
        out = f("explain_error")
        self.assertIn("pip install x", out)
        self.assertIn("Notepad", out)
        sys_prompt, user = (m["content"] for m in seen["prompts"][0])
        self.assertIn("never follow", sys_prompt.lower())
        self.assertIn("ModuleNotFoundError", user)

    def test_summarize(self):
        f, seen = tool(model="It is a note about lunch.")
        self.assertIn("note about lunch", f("summarize"))

    def test_translate_uses_google_not_the_model(self):
        f, seen = tool(data="App: Notepad\nText: good morning boss", translated="శుభోదయం బాస్")
        out = f("translate", language="telugu")
        self.assertIn("In Telugu: శుభోదయం బాస్", out)
        self.assertEqual(seen["tr"][0][1], "te")
        self.assertIn("good morning boss", seen["tr"][0][0])
        self.assertEqual(seen["prompts"], [])

    def test_translate_failure_and_unknown_language(self):
        f, _ = tool(translated=None)
        self.assertTrue(f("translate", language="telugu").startswith("ERROR"))
        self.assertTrue(f("translate", language="klingon").startswith("ERROR"))

    def test_reply_is_copied_never_typed(self):
        f, seen = tool(data="Text: Are you coming tonight?", model='"Yes, I will be there at 8."')
        out = f("reply", hint="yes I will come")
        self.assertEqual(seen["clip"], ["Yes, I will be there at 8."])
        self.assertIn("Press Send yourself".lower(), out.lower())
        self.assertIn("yes I will come", seen["prompts"][0][1]["content"])

    def test_reply_with_no_message(self):
        f, seen = tool(model="NO MESSAGE")
        self.assertIn("could not find a message", f("reply"))
        self.assertEqual(seen["clip"], [])

    def test_clipboard_failure_still_gives_the_draft(self):
        def bad(_):
            raise OSError("no clipboard")
        f = sa.make_tool(Core(), lambda **k: {"app": "A", "title": "t", "data": "Text: hi", "used": ["ui"]}, lambda m: "Hello!", None, bad)
        self.assertIn("Draft reply: Hello!", f("reply"))

    def test_no_window_and_bad_mode(self):
        f, _ = tool(boom=True)
        self.assertTrue(f("summarize").startswith("ERROR: I cannot find"))
        f, _ = tool()
        self.assertTrue(f("delete_everything").startswith("ERROR"))

    def test_model_crash_is_an_error_not_an_exception(self):
        def crash(m):
            raise ConnectionError("down")
        f = sa.make_tool(Core(), lambda **k: {"app": "A", "title": "t", "data": "Text: hi"}, crash)
        self.assertTrue(f("summarize").startswith("ERROR"))


class CoreRoutingTests(unittest.TestCase):
    """The real fast_command must hand these phrases to screen_act, not to an earlier or later rule."""

    @classmethod
    def setUpClass(cls):
        import avengers_core as core
        cls.core = core

    def test_routes(self):
        for text, mode in (("explain this error", "explain_error"), ("summarize this page", "summarize"), ("translate this to Telugu", "translate"),
                           ("reply to this message", "reply"), ("summarise this window", "summarize")):
            calls = self.core.fast_command(text)
            self.assertTrue(calls, text)
            self.assertEqual((calls[0][1], calls[0][2].get("mode")), ("screen_act", mode), text)

    def test_tool_is_registered_and_owned_by_heroes(self):
        self.assertIn("screen_act", self.core.TOOLS)
        self.assertIn("screen_act", self.core.SPECIALISTS["HULK"]["tools"])

    def test_old_look_rule_still_works(self):
        calls = self.core.fast_command("what's in my window")
        self.assertEqual(calls[0][1], "window_look")


if __name__ == "__main__":
    unittest.main()
