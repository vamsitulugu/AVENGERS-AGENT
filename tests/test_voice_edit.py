"""Phase 63 tests: voice editing, dictation, read aloud. Runs anywhere: the keyboard, clipboard and windows are a small FAKE text editor.
Run:  python -m unittest tests.test_voice_edit -v"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["AVENGERS_DATA"] = tempfile.mkdtemp()
import avengers_core as core
from team import voice_edit as ve


class FakeEnv:
    """A fake desktop: a list of windows and ONE text editor (caret, selection, clipboard) that obeys the usual editing keys."""

    def __init__(self, text="", proc="notepad", title="Untitled - Notepad"):
        self.text, self.caret, self.anchor = text, len(text), len(text)
        self.clip, self.sleeps = "", 0
        self.wins = [{"hwnd": 1, "title": "AVENGERS MINI", "proc": "electron"},
                     {"hwnd": 2, "title": title, "proc": proc},
                     {"hwnd": 3, "title": "Windows PowerShell", "proc": "windowsterminal"}]
        self.fg = 1
        self.sent = []
        self.focus_works = True
        self.selection_text_for_uia = None

    # --- Env API
    sleep = staticmethod(lambda s: None)

    def windows(self):
        return list(self.wins)

    def foreground(self):
        return next(dict(w) for w in self.wins if w["hwnd"] == self.fg)

    def focus(self, hwnd):
        if self.focus_works:
            self.fg = hwnd
        return self.focus_works

    def clip_get(self):
        return self.clip

    def clip_set(self, t):
        self.clip = t

    def uia_text(self):
        return ("", "") if self.selection_text_for_uia is None else self.selection_text_for_uia

    def press(self, key, n=1):
        for _ in range(n):
            self.hotkey(key)

    def type_text(self, text):
        self.sent.append(("type", text))
        self._insert(text)

    def hotkey(self, *keys):
        k = "+".join(keys)
        self.sent.append(k)
        self._key(k)

    # --- the fake editor
    def _sel(self):
        return min(self.caret, self.anchor), max(self.caret, self.anchor)

    def _insert(self, s):
        a, b = self._sel()
        self.text = self.text[:a] + s + self.text[b:]
        self.caret = self.anchor = a + len(s)

    def _line_bounds(self, i):
        st = self.text.rfind("\n", 0, i) + 1
        en = self.text.find("\n", i)
        return st, (len(self.text) if en < 0 else en)

    def _word_left(self, i):
        while i > 0 and self.text[i - 1].isspace():
            i -= 1
        while i > 0 and not self.text[i - 1].isspace():
            i -= 1
        return i

    def _word_right(self, i):
        n = len(self.text)
        while i < n and not self.text[i].isspace():
            i += 1
        while i < n and self.text[i].isspace():
            i += 1
        return i

    def _key(self, k):
        shift = "shift+" in k
        base = k.replace("shift+", "")
        ctrl = base.startswith("ctrl+")
        base = base.replace("ctrl+", "")
        if ctrl and base == "a":
            self.anchor, self.caret = 0, len(self.text)
            return
        if ctrl and base == "c":
            a, b = self._sel()
            if a != b:
                self.clip = self.text[a:b]
            return
        if ctrl and base == "x":
            a, b = self._sel()
            if a != b:
                self.clip = self.text[a:b]
                self._insert("")
            return
        if ctrl and base == "v":
            self._insert(self.clip)
            return
        if base in ("delete", "backspace"):
            a, b = self._sel()
            if a != b:
                self._insert("")
            elif base == "delete" and self.caret < len(self.text):
                self.text = self.text[:self.caret] + self.text[self.caret + 1:]
            elif base == "backspace" and self.caret > 0:
                self.text = self.text[:self.caret - 1] + self.text[self.caret:]
                self.caret = self.anchor = self.caret - 1
            return
        if base == "enter":
            self._insert("\n")
            return
        c = self.caret
        if base == "left":
            if not shift and self.caret != self.anchor:
                c = min(self.caret, self.anchor)
            else:
                c = self._word_left(c) if ctrl else max(0, c - 1)
        elif base == "right":
            if not shift and self.caret != self.anchor:
                c = max(self.caret, self.anchor)
            else:
                c = self._word_right(c) if ctrl else min(len(self.text), c + 1)
        elif base == "home":
            c = 0 if ctrl else self._line_bounds(c)[0]
        elif base == "end":
            c = len(self.text) if ctrl else self._line_bounds(c)[1]
        elif base in ("up", "down"):
            st, en = self._line_bounds(c)
            col = c - st
            if base == "up" and st > 0:
                pst, pen = self._line_bounds(st - 1)
                c = min(pst + col, pen)
            elif base == "down" and en < len(self.text):
                nst, nen = self._line_bounds(en + 1)
                c = min(nst + col, nen)
        else:
            return
        self.caret = c
        if not shift:
            self.anchor = c


def tools(env, core_confirm=None, said=None):
    fake_core = type("C", (), {"confirm": staticmethod(core_confirm or (lambda m: True)), "say": staticmethod(lambda *a: None)})
    return dict(zip(ve.ORDER, ve.make_tools(fake_core, env=env, say=(lambda label, t: said.append(t)) if said is not None else (lambda *a: None))))


def setup_module_state():
    ve.STATE.__init__()
    ve.WIN = True


class Base(unittest.TestCase):
    def setUp(self):
        setup_module_state()
        self._win = ve.WIN
        self.env = FakeEnv("first line\nsecond line\nthird line")
        self.t = tools(self.env)


class TestParsing(unittest.TestCase):
    def test_commands(self):
        cases = {
            "select the last line": ("edit_do", {"action": "select_last_lines", "count": "1"}),
            "Select the last 3 words.": ("edit_do", {"action": "select_last_words", "count": "3"}),
            "select all": ("edit_do", {"action": "select_all"}),
            "please delete that": ("edit_do", {"action": "delete_selection"}),
            "delete the last two words": ("edit_do", {"action": "delete_last_words", "count": "2"}),
            "go to the end of the document": ("edit_do", {"action": "go_doc_end"}),
            "move down 3 lines": ("edit_do", {"action": "move", "direction": "down", "count": "3", "unit": "lines"}),
            "next tab": ("edit_do", {"action": "next_tab"}),
            "go to tab 3": ("edit_do", {"action": "go_tab", "count": "3"}),
            "scratch that": ("scratch_that", {}),
            "start dictation": ("dictation_mode", {"state": "on"}),
            "stop dictation": ("dictation_mode", {"state": "off"}),
            "replace colour with color": ("replace_text", {"find": "colour", "replace": "color", "which": "all"}),
            "replace the last teh with the": ("replace_text", {"find": "teh", "replace": "the", "which": "last"}),
            "read this document aloud": ("read_aloud", {"what": "document"}),
            "read the selection aloud": ("read_aloud", {"what": "selection"}),
            "stop reading": ("read_aloud", {"what": "stop"}),
            "click the Save button": ("click_control", {"name": "save"}),
            "what can I click": ("click_control", {"name": "?"}),
            "dictate Hello comma world": ("dictate", {"text": "Hello comma world"}),
        }
        for said, (tool, args) in cases.items():
            r = ve.parse_edit(said)
            self.assertIsNotNone(r, said)
            self.assertEqual(r[1], tool, said)
            for k, v in args.items():
                self.assertEqual(r[2].get(k), v, f"{said}: {k}")

    def test_normal_talk_is_not_hijacked(self):
        for said in ("open notepad", "what is the weather", "select a good movie for tonight", "click here", "read my screen",
                     "copy the file report to downloads", "delete the folder IOS", "write a poem about the sea", "play some music",
                     "replace my phone", "go to sleep", "paste the link in whatsapp and send it", "close the tab"):
            self.assertIsNone(ve.parse_edit(said), said)

    def test_plans_reject_nonsense(self):
        for bad in ("format_disk", "go_tab:9"):
            with self.assertRaises(ValueError):
                ve.plan_edit(bad.split(":")[0], int(bad.split(":")[1]) if ":" in bad else 1)
        with self.assertRaises(ValueError):
            ve.plan_edit("move", 1, "lines", "sideways")
        self.assertEqual(ve.plan_edit("delete_last_words", 2), ["ctrl+shift+left", "ctrl+shift+left", "backspace"])

    def test_every_key_in_every_plan_is_allowed_by_the_safety_policy(self):
        from computer_service import policy
        acts = ["select_all", "select_line", "select_first_line", "select_word", "go_line_start", "go_line_end", "go_doc_start", "go_doc_end",
                "undo", "redo", "copy", "cut", "paste", "save", "find", "new_line", "new_paragraph", "tab", "bold", "italic", "underline",
                "select_last_words", "select_next_words", "select_next_lines", "select_previous_lines", "delete_selection", "delete_last_words",
                "delete_line", "next_tab", "previous_tab", "new_tab", "reopen_tab", "reload", "back", "forward", "scroll_top", "scroll_bottom",
                "scroll_down", "scroll_up"]
        keys = sum((ve.plan_edit(a, 3) for a in acts), []) + sum((ve.plan_edit("move", 2, u, d) for u in ("lines", "words", "characters") for d in ("up", "down", "left", "right")), [])
        keys += sum((ve.plan_edit("go_tab", n) for n in range(1, 9)), []) + ve.last_line_plan(3, 4)
        for k in set(keys):
            norm = policy.normalise_keys(k)
            self.assertEqual(norm, k, k)
            self.assertEqual(policy.key_never(norm), "", k)


class TestDictationFormat(unittest.TestCase):
    def f(self, s, last=""):
        return ve.format_dictation(s, last)

    def test_punctuation_and_caps(self):
        self.assertEqual(self.f("hello comma how are you question mark"), "Hello, how are you?")
        self.assertEqual(self.f("this is done full stop new line next line here"), "This is done.\nNext line here")
        self.assertEqual(self.f("i think i'm right"), "I think I'm right")
        self.assertEqual(self.f("she said open quote yes close quote full stop"), 'She said "yes".')
        self.assertEqual(self.f("call me open bracket today close bracket please"), "Call me (today) please")
        self.assertEqual(self.f("my email is sam at sign gmail"), "My email is sam@gmail")

    def test_whisper_already_punctuated(self):
        self.assertEqual(self.f("Hello, world."), "Hello, world.")
        self.assertEqual(self.f("Okay comma. Let us go."), "Okay, Let us go.")

    def test_continues_across_utterances(self):
        self.assertEqual(self.f("and then we left", "."), " And then we left")
        self.assertEqual(self.f("and then we left", "e"), " and then we left")
        self.assertEqual(self.f("new words", "\n"), "New words")
        self.assertEqual(self.f("comma and more", "d"), ", and more")

    def test_literal_and_capital(self):
        self.assertEqual(self.f("the word literally comma is a symbol"), "The word comma is a symbol")
        self.assertEqual(self.f("meet capital sarah at noon"), "Meet Sarah at noon")

    def test_period_is_a_normal_word(self):
        self.assertEqual(self.f("it was a long period of time"), "It was a long period of time")


class TestReplacePure(unittest.TestCase):
    def test_whole_word_and_case(self):
        self.assertEqual(ve.replace_in_text("Colour is a colour, not colourful", "colour", "color"), ("Color is a color, not colourful", 2))
        self.assertEqual(ve.replace_in_text("a b a b a", "a", "x", "first")[0], "x b a b a")
        self.assertEqual(ve.replace_in_text("a b a b a", "a", "x", "last")[0], "a b a b x")
        self.assertEqual(ve.replace_in_text("price $5", "$5", "$6"), ("price $6", 1))
        with self.assertRaises(ValueError):
            ve.replace_in_text("abc", "  ", "x")


class TestEditing(Base):
    def run_edit(self, action, **kw):
        return self.t["edit_do"](action, **kw)

    def test_select_last_line_and_trailing_newlines(self):
        r = self.run_edit("select_last_lines")
        self.assertIn("third line", r)
        self.assertEqual(self.env.text[min(self.env.caret, self.env.anchor):max(self.env.caret, self.env.anchor)], "third line")
        self.env.text += "\n\n"
        self.env.caret = self.env.anchor = len(self.env.text)
        self.assertIn("third line", self.run_edit("select_last_lines"))

    def test_select_last_two_lines(self):
        r = self.run_edit("select_last_lines", count="2")
        self.assertIn("second line", r)
        a, b = self.env._sel()
        self.assertEqual(self.env.text[a:b], "second line\nthird line")

    def test_first_line_words_and_all(self):
        self.assertIn("first line", self.run_edit("select_first_line"))
        self.env.caret = self.env.anchor = len(self.env.text)
        self.assertIn("line", self.run_edit("select_last_words", count="2"))
        a, b = self.env._sel()
        self.assertEqual(self.env.text[a:b], "third line")
        self.assertIn("Selected everything", self.run_edit("select_all"))

    def test_delete_needs_a_selection(self):
        self.env.caret = self.env.anchor = 3
        r = self.run_edit("delete_selection")
        self.assertTrue(r.startswith("ERROR"), r)
        self.assertEqual(self.env.text, "first line\nsecond line\nthird line")
        self.run_edit("select_last_lines")
        self.run_edit("delete_selection")
        self.assertEqual(self.env.text, "first line\nsecond line\n")

    def test_delete_last_words_and_line(self):
        self.run_edit("delete_last_words", count="1")
        self.assertEqual(self.env.text, "first line\nsecond line\nthird ")
        self.env.text, self.env.caret, self.env.anchor = "a\nbb\nc", 3, 3
        self.assertIn("bb", self.run_edit("delete_line"))
        self.assertEqual(self.env.text, "a\nc")

    def test_clipboard_survives_selection_checks(self):
        self.env.clip = "my precious clipboard"
        self.run_edit("select_last_lines")
        self.assertEqual(self.env.clip, "my precious clipboard")

    def test_move_and_tabs(self):
        self.run_edit("go_doc_start")
        self.run_edit("move", direction="down", count="2", unit="lines")
        self.assertEqual(self.env._line_bounds(self.env.caret)[0], len("first line\nsecond line\n"))
        self.run_edit("go_tab", count="3")
        self.assertIn("ctrl+3", self.env.sent)

    def test_bad_arguments(self):
        self.assertTrue(self.run_edit("explode").startswith("ERROR"))
        self.assertTrue(self.run_edit("go_tab", count="12").startswith("ERROR") or "ctrl+" not in "".join(map(str, self.env.sent)))


class TestTargetSafety(Base):
    def test_avengers_window_in_front_is_skipped_and_checked(self):
        self.assertEqual(self.env.fg, 1)
        r = self.t["edit_do"]("select_all")
        self.assertIn("Notepad", r)
        self.assertEqual(self.env.fg, 2)

    def test_keys_never_sent_when_focus_fails(self):
        self.env.focus_works = False
        r = self.t["edit_do"]("select_all")
        self.assertTrue(r.startswith("NOT CONFIRMED"), r)
        self.assertEqual(self.env.sent, [])

    def test_terminal_is_never_touched(self):
        self.env.fg = 3
        r = self.t["dictate"]("rm -rf things")
        self.assertTrue(r.startswith("BLOCKED"), r)
        self.assertEqual(self.env.sent, [])

    def test_only_terminal_and_avengers_open(self):
        self.env.wins = [w for w in self.env.wins if w["hwnd"] != 2]
        r = self.t["edit_do"]("select_all")
        self.assertTrue(r.startswith(("ERROR", "BLOCKED")), r)
        self.assertEqual(self.env.sent, [])

    def test_blocked_key_combo_in_plan_is_refused(self):
        self.env.fg = 2
        self.assertEqual(ve.plan_edit("undo", 1), ["ctrl+z"])
        from computer_service import policy
        self.assertTrue(policy.key_never(policy.normalise_keys("ctrl+alt+delete")))


class TestDictation(Base):
    def test_types_with_punctuation_and_spacing(self):
        self.env.text = self.env.text[:0]
        self.env.caret = self.env.anchor = 0
        self.t["dictate"]("hello comma world")
        self.t["dictate"]("this is nice full stop")
        self.t["dictate"]("another sentence")
        self.assertEqual(self.env.text, "Hello, world this is nice. Another sentence")

    def test_scratch_that_removes_exactly_the_last_dictation(self):
        self.env.text = ""
        self.env.caret = self.env.anchor = 0
        self.t["dictate"]("first part full stop")
        self.t["dictate"]("second part")
        self.assertIn("Removed", self.t["scratch_that"]())
        self.assertEqual(self.env.text, "First part.")
        self.t["scratch_that"]()
        self.assertEqual(self.env.text, "")
        self.assertTrue(self.t["scratch_that"]().startswith("ERROR"))

    def test_scratch_in_another_window_is_refused(self):
        self.t["dictate"]("hello")
        self.env.wins.append({"hwnd": 9, "title": "Other - Word", "proc": "winword"})
        self.env.wins.insert(0, self.env.wins.pop())
        self.env.fg = 9
        r = self.t["scratch_that"]()
        self.assertTrue(r.startswith("ERROR"), r)

    def test_mode_interception(self):
        self.assertIsNone(ve.edit_fast("open chrome"))
        self.assertEqual(ve.edit_fast("start dictation")[0][1], "dictation_mode")
        ve.STATE.active, ve.STATE.touched = True, __import__("time").time()
        self.assertEqual(ve.edit_fast("open chrome")[0][1:], ("dictate", {"text": "open chrome"}))
        self.assertEqual(ve.edit_fast("select the last line")[0][1], "edit_do")
        self.assertEqual(ve.edit_fast("scratch that")[0][1], "scratch_that")
        self.assertEqual(ve.edit_fast("stop dictation")[0][2], {"state": "off"})
        self.assertIsNone(ve.edit_fast("emergency stop"))
        self.assertIsNone(ve.edit_fast("stop"))
        ve.STATE.touched -= ve.DICTATION_IDLE + 5
        self.assertIsNone(ve.edit_fast("open chrome"))
        self.assertFalse(ve.STATE.active)


class TestReplaceTool(Base):
    def test_plain_text_editor_whole_document_checked(self):
        self.env.text = "I like colour.\r\nThe colour red."
        self.env.caret = self.env.anchor = 5
        r = self.t["replace_text"]("colour", "color")
        self.assertIn("Replaced 2 places", r)
        self.assertIn("checked", r)
        self.assertEqual(self.env.text, "I like color.\r\nThe color red.")

    def test_not_found_changes_nothing(self):
        before = self.env.text
        r = self.t["replace_text"]("banana", "apple")
        self.assertIn("could not find", r)
        self.assertEqual(self.env.text, before)

    def test_rich_editor_without_selection_refuses_to_guess(self):
        env = FakeEnv("some colour text", proc="winword", title="Doc1 - Word")
        t = tools(env)
        env.caret = env.anchor = 3
        r = t["replace_text"]("colour", "color")
        self.assertTrue(r.startswith("ERROR"), r)
        self.assertEqual(env.text, "some colour text")

    def test_rich_editor_inside_selection(self):
        env = FakeEnv("keep colour here and colour there", proc="winword", title="Doc1 - Word")
        t = tools(env)
        env.anchor, env.caret = 0, 16
        r = t["replace_text"]("colour", "color")
        self.assertIn("Replaced 1 place", r)
        self.assertEqual(env.text, "keep color here and colour there")


class TestReadAloud(Base):
    def test_reads_in_chunks_and_stops(self):
        said = []
        t = tools(self.env, said=said)
        self.env.text = "One. Two. Three."
        self.env.caret = self.env.anchor = 0
        r = t["read_aloud"]("document")
        self.assertTrue(r.startswith("Finished"), r)
        self.assertEqual(" ".join(said), "One. Two. Three.")

    def test_selection_only(self):
        said = []
        t = tools(self.env, said=said)
        self.env.anchor, self.env.caret = 0, 10
        self.env.selection_text_for_uia = ("first line", "")
        t["read_aloud"]("selection")
        self.assertEqual(said, ["first line"])

    def test_stop_between_parts(self):
        from team import interrupt
        said = []

        def talk(label, text):
            said.append(text)
            interrupt.CANCEL.set()
        t = dict(zip(ve.ORDER, ve.make_tools(type("C", (), {"confirm": staticmethod(lambda m: True)}), env=self.env, say=talk)))
        self.env.text = "A" * 150 + ". " + "B" * 150 + ". " + "C" * 150 + "."
        r = t["read_aloud"]("document")
        interrupt.CANCEL.clear()
        self.assertIn("Stopped reading", r)
        self.assertEqual(len(said), 1)


class TestClick(Base):
    class Btn:
        def __init__(self, n):
            self.n, self.clicked = n, 0

        def GetInvokePattern(self):
            outer = self

            class P:
                def Invoke(self_inner):
                    outer.clicked += 1
            return P()

    def test_click_exact_name_and_risky_approval(self):
        save, dele = self.Btn("Save"), self.Btn("Delete")
        self.env.controls = lambda hwnd, name: ([save] if name.lower() == "save" else [dele] if name.lower() == "delete" else [] if name != "?" else ["Save", "Delete"])
        asked = []
        t = tools(self.env, core_confirm=lambda m: (asked.append(m), False)[1])
        self.assertIn("Clicked", t["click_control"]("save"))
        self.assertEqual(save.clicked, 1)
        self.assertTrue(t["click_control"]("delete").startswith("DENIED"))
        self.assertEqual((dele.clicked, len(asked)), (0, 1))
        self.assertTrue(t["click_control"]("nothing").startswith("ERROR"))
        self.assertIn("Save", t["click_control"]("?"))

    def test_ambiguous_name_is_not_guessed(self):
        a, b = self.Btn("OK"), self.Btn("OK")
        self.env.controls = lambda hwnd, name: [a, b]
        r = self.t["click_control"]("ok")
        self.assertTrue(r.startswith("ERROR"), r)
        self.assertEqual((a.clicked, b.clicked), (0, 0))


class TestWiring(unittest.TestCase):
    def test_installed_in_core_and_quiet(self):
        for n in ve.ORDER:
            self.assertIn(n, core.TOOLS)
            self.assertIn(n, core.SPECIALISTS["IRON_MAN"]["tools"])
        self.assertIn("dictate", core.QUIET_TOOLS)

    def test_fast_command_routes_and_keeps_old_rules(self):
        ve.STATE.__init__()
        self.assertEqual(core.fast_command("select the last line")[0][1], "edit_do")
        self.assertEqual(core.fast_command("replace colour with color")[0][1], "replace_text")
        self.assertEqual(core.fast_command("open notepad")[0][1], "open_app")
        ve.STATE.active, ve.STATE.touched = True, __import__("time").time()
        c = core.fast_command("Please send me the file")
        self.assertEqual(c[0][1:], ("dictate", {"text": "Please send me the file"}))
        ve.STATE.__init__()

    def test_off_switch(self):
        os.environ["AVENGERS_VOICE_EDIT"] = "0"
        try:
            c = core.fast_command("select all")
            self.assertTrue(not c or c[0][1] != "edit_do")
        finally:
            del os.environ["AVENGERS_VOICE_EDIT"]


if __name__ == "__main__":
    unittest.main()
