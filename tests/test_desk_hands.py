"""Phase 46 tests: find/open/delete by name, close apps/websites/folders, and exact window reading. Runs anywhere (Windows parts are faked).
Run:  python -m unittest tests.test_desk_hands -v"""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import avengers_core as core
from team import desk_hands as dh
from team import screen_mind as sm


class DeskBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.home = self.tmp / "home"
        (self.home / "OneDrive" / "Desktop" / "IOS").mkdir(parents=True)
        (self.home / "OneDrive" / "Desktop" / "IOS" / "a.txt").write_text("hello")
        (self.home / "OneDrive" / "Desktop" / "IOS.txt").write_text("a file with the same name")
        (self.home / "OneDrive" / "Desktop" / "Resume Final.docx").write_text("x")
        (self.home / "Downloads").mkdir()
        (self.home / "Downloads" / "setup.exe").write_text("x")
        (self.home / "Downloads" / "notes.pdf").write_text("x")
        self._home, core.HOME = core.HOME, self.home.resolve()
        self.asked, self.answer = [], True
        self._hook = core.CONFIRM_HOOK
        core.CONFIRM_HOOK = lambda m: (self.asked.append(m), self.answer)[1]
        self.trashed, self.opened, self.closed = [], [], []
        self.windows = []

    def tearDown(self):
        core.HOME, core.CONFIRM_HOOK = self._home, self._hook
        shutil.rmtree(self.tmp, ignore_errors=True)

    def trash(self, p):                      # fake Recycle Bin: really removes, remembers
        self.trashed.append(str(p))
        shutil.rmtree(p) if Path(p).is_dir() else Path(p).unlink()

    def tools(self, **kw):
        base = dict(roots_fn=lambda place: dh.search_roots(self.home.resolve(), place), trasher=self.trash,
                    opener=lambda p: self.opened.append(p), windows_fn=lambda: list(self.windows),
                    closer=lambda h: (self.closed.append(h), self.windows[:] and [self.windows.remove(w) for w in list(self.windows) if w["hwnd"] == h]),
                    sleep=lambda s: None)
        base.update(kw)
        return dh.make_tools(core, **base)


class TestFindOpenDelete(DeskBase):
    def test_onedrive_desktop_is_searched(self):
        find, *_ = self.tools()
        self.assertIn("Resume Final.docx", find("resume final", "file"))

    def test_file_and_folder_with_same_name_asks_unless_kind_said(self):
        find, _o, delete, *_ = self.tools()
        self.assertIn("more than one", find("IOS"))
        self.assertIn("Found the folder IOS", find("IOS", "folder"))
        self.assertIn("Found the file IOS.txt", find("IOS", "file"))

    def test_delete_folder_not_file(self):
        _f, _o, delete, *_ = self.tools()
        r = delete("IOS", "folder", "desktop")
        self.assertTrue(r.startswith("Deleted the folder IOS"), r)
        self.assertIn("checked", r)
        self.assertEqual(len(self.trashed), 1)
        self.assertTrue((self.home / "OneDrive" / "Desktop" / "IOS.txt").exists())      # the FILE with the same name is untouched
        self.assertIn("FOLDER", self.asked[0])

    def test_delete_denied_and_ambiguous_do_nothing(self):
        _f, _o, delete, *_ = self.tools()
        self.answer = False
        self.assertEqual(delete("IOS", "folder"), "DENIED by user.")
        self.assertEqual(self.trashed, [])
        self.answer = True
        self.assertTrue(delete("IOS").startswith("ERROR: nothing deleted"))
        self.assertEqual(self.asked.__len__(), 1)       # the ambiguous one never even asked

    def test_not_found(self):
        _f, _o, delete, *_ = self.tools()
        self.assertIn("could not find", delete("zzzqqq"))

    def test_protected(self):
        self.assertTrue(dh.protected(self.home / "Downloads", self.home.resolve()))
        self.assertTrue(dh.protected(self.home / "OneDrive", self.home.resolve()))
        self.assertTrue(dh.protected(self.tmp, self.home.resolve()))                     # outside home
        self.assertFalse(dh.protected(self.home / "OneDrive" / "Desktop" / "IOS", self.home.resolve()))

    def test_open_folder_checks_window(self):
        _f, open_t, *_ = self.tools()
        self.assertIn("NOT CONFIRMED", open_t("IOS", "folder"))
        self.windows.append({"hwnd": 1, "title": "IOS - File Explorer", "proc": "explorer"})
        self.assertIn("checked", open_t("IOS", "folder"))
        self.assertTrue(self.opened[-1].endswith("IOS"))

    def test_risky_file_not_opened(self):
        core.RISKY_EXT = getattr(core, "RISKY_EXT", {".exe"}) | {".exe"}
        _f, open_t, *_ = self.tools()
        self.assertTrue(open_t("setup", "file", "downloads").startswith("BLOCKED"))

    def test_fuzzy_mishearing(self):
        f, *_ = self.tools()
        self.assertIn("notes.pdf", f("notess", "file"))


class TestRules(unittest.TestCase):
    def r(self, t):
        return dh.desk_fast(t)

    def test_delete(self):
        self.assertEqual(self.r("delete the folder IOS on my desktop"), ("IRON_MAN", "delete_target", {"name": "IOS", "kind": "folder", "where": "desktop"}))
        self.assertEqual(self.r("please delete resume file from downloads")[2], {"name": "resume", "kind": "file", "where": "downloads"})
        for t in ("delete task 3", "delete everything", "delete that", "remove the last message"):
            self.assertIsNone(self.r(t), t)

    def test_open(self):
        self.assertEqual(self.r("open the folder IOS")[1], "open_target")
        self.assertEqual(self.r("open downloads")[2]["kind"], "folder")
        self.assertEqual(self.r("open youtube"), ("HULK", "open_site", {"name": "youtube"}))
        self.assertEqual(self.r("open github.com"), ("HULK", "open_site", {"name": "github.com"}))
        self.assertEqual(self.r("open the youtube website")[1], "open_site")
        for t in ("open notepad", "open whatsapp", "open visual studio code"):
            self.assertIsNone(self.r(t), t)               # apps stay with the app rules

    def test_close(self):
        self.assertEqual(self.r("close chrome"), ("HULK", "close_target", {"name": "chrome", "kind": ""}))
        self.assertEqual(self.r("close the downloads folder")[2], {"name": "downloads", "kind": "folder"})
        self.assertEqual(self.r("close the youtube tab")[2], {"name": "youtube", "kind": "website"})
        self.assertIsNone(self.r("close everything"))
        self.assertIsNone(self.r("close the chat"))

    def test_site_url(self):
        self.assertEqual(dh.site_url("youtube"), "https://www.youtube.com")
        self.assertEqual(dh.site_url("github dot com"), "https://github.com")
        self.assertEqual(dh.site_url("the website example.org"), "https://example.org")
        self.assertIsNone(dh.site_url("notepad"))


class TestClose(DeskBase):
    def test_close_notepad_clean(self):
        self.windows[:] = [{"hwnd": 5, "title": "Untitled - Notepad", "proc": "notepad"}]
        *_, close_t, _s = self.tools()
        r = close_t("notepad")
        self.assertTrue(r.startswith("Closed notepad"), r)
        self.assertEqual(self.asked, [])                   # no unsaved marker: no question

    def test_unsaved_and_risky_ask(self):
        self.windows[:] = [{"hwnd": 5, "title": "*notes.txt - Notepad", "proc": "notepad"}]
        *_, close_t, _s = self.tools()
        self.answer = False
        self.assertEqual(close_t("notepad"), "DENIED by user.")
        self.assertEqual(self.closed, [])
        self.windows[:] = [{"hwnd": 6, "title": "Doc - Microsoft Word", "proc": "winword"}]
        self.answer = True
        self.assertTrue(close_t("word").startswith("Closed"))
        self.assertEqual(len(self.asked), 2)

    def test_protected_and_generic(self):
        self.windows[:] = [{"hwnd": 7, "title": "Program", "proc": "explorer"}, {"hwnd": 8, "title": "AVENGERS LAB", "proc": "electron"}]
        *_, close_t, _s = self.tools()
        self.assertTrue(close_t("explorer").startswith("BLOCKED"))
        self.assertTrue(close_t("avengers").startswith("BLOCKED"))
        self.assertTrue(close_t("window").startswith("ERROR"))

    def test_stuck_app_not_forced(self):
        self.windows[:] = [{"hwnd": 9, "title": "Calculator", "proc": "calculatorapp"}]
        *_, close_t, _s = self.tools(closer=lambda h: self.closed.append(h))      # window ignores the close
        r = close_t("calculator")
        self.assertIn("NOT CONFIRMED", r)

    def test_folder_window_and_tab(self):
        self.windows[:] = [{"hwnd": 10, "title": "Downloads - File Explorer", "proc": "explorer"},
                           {"hwnd": 11, "title": "YouTube - Google Chrome", "proc": "chrome"}]
        *_, close_t, _s = self.tools(tab_closer=lambda h, k="": self.windows[:] and [self.windows.pop(i) for i, w in enumerate(list(self.windows)) if w["hwnd"] == h])
        self.assertTrue(close_t("downloads", "folder").startswith("Closed"))
        self.assertTrue(close_t("youtube", "website").startswith("Closed"))


class TestTabFocus(DeskBase):
    def test_no_focus_means_no_keypress(self):
        self.windows[:] = [{"hwnd": 11, "title": "GitHub - Google Chrome", "proc": "chrome"}]
        def refuse(h, k=""):
            raise OSError("I could not bring that browser window to the front, so I pressed nothing")
        *_, close_t, _s = self.tools(tab_closer=refuse)
        r = close_t("github", "website")
        self.assertTrue(r.startswith("ERROR: nothing was closed"), r)
        self.assertEqual(len(self.windows), 1)


class TestScreenMind(unittest.TestCase):
    WINS = [{"hwnd": 1, "title": "AVENGERS LAB", "proc": "electron"},
            {"hwnd": 2, "title": "report.docx - Word", "proc": "winword"},
            {"hwnd": 3, "title": "Notepad", "proc": "notepad"}]

    def test_pick_window_skips_agent(self):
        self.assertEqual(sm.pick_window(self.WINS)["hwnd"], 2)
        self.assertEqual(sm.pick_window(self.WINS, minimized=lambda w: w["hwnd"] == 2)["hwnd"], 3)
        self.assertIsNone(sm.pick_window(self.WINS[:1]))

    def test_drop_unsupported(self):
        data = "APP: Word\nTITLE: report.docx\nTEXT:\nQuarterly sales were 4,250 units"
        out, n = sm.drop_unsupported('The file is "report.docx". Sales were 4,250 units. Profit was 9,999 dollars. It has a "Budget" tab.', data)
        self.assertEqual(n, 2)
        self.assertIn("4,250", out)
        self.assertNotIn("9,999", out)

    def _tools(self, answer, groups, **kw):
        def reader(question="", force_ocr=False):
            return sm.read_window(windows_fn=lambda: self.WINS, uia_fn=lambda h: groups, png_fn=lambda h: b"png",
                                  ocr_engines=[("fake", lambda png: "ocr words here")], vision_fn=lambda p, q: "a white page", question=question, **kw)
        return sm.make_tools(core, reader=reader, model_call=lambda msgs: answer)

    def test_window_look_uses_real_window_and_cites_source(self):
        look, read = self._tools("You have report.docx open in Word. It says sales were 4,250 units.",
                                 {"Text": ["Quarterly sales were 4,250 units " * 8], "Tabs": ["Home", "Insert"]})
        r = look("what's in my window")
        self.assertIn("report.docx", r)
        self.assertIn("window's own text", r)
        self.assertNotIn("OCR", r)                         # plenty of UI text: no OCR needed
        self.assertIn("TITLE: report.docx - Word", read())

    def test_ocr_when_no_ui_text_and_hallucination_removed(self):
        look, _ = self._tools("It is Word. It has 77 pages.", {})
        r = look("what's in my window")
        self.assertNotIn("77", r)
        self.assertIn("could not confirm", r)
        self.assertIn("OCR", r)

    def test_rules(self):
        for t in ("what's in my window", "what am I looking at", "which app is this", "summarize this page", "what is in this window"):
            self.assertEqual(sm.mind_fast(t)[1], "window_look", t)
        self.assertEqual(sm.mind_fast("read this window")[1], "window_read")
        self.assertIsNone(sm.mind_fast("open notepad"))
        self.assertIsNone(sm.mind_fast("look at my screen"))      # whole-screen phrases keep the old screen_look rule


class TestWhatsAppPhrases(unittest.TestCase):
    def test_phrases_from_the_real_session(self):
        from team import messaging as ms
        f = lambda t: ms.message_fast(t)
        self.assertEqual(f("In my WhatsApp send hi."), ("CAPTAIN", "whatsapp_send", {"to": "me", "message": "hi"}))
        self.assertEqual(f("send hi message in whatsapp for 7077745442(You) chat.")[2], {"to": "7077745442", "message": "hi"})
        self.assertEqual(f("send hi to amma on whatsapp")[2], {"to": "amma", "message": "hi"})
        self.assertEqual(f("send a hi message to 9876543210 in whatsapp")[2], {"to": "9876543210", "message": "hi"})
        self.assertEqual(f("whatsapp me buy milk")[2], {"to": "me", "message": "buy milk"})
        self.assertIsNone(f("open whatsapp"))

    def test_send_flow_checks_the_box(self):
        from team import messaging as ms
        asked, pressed, opened = [], [], []
        core.CONFIRM_HOOK = lambda m: (asked.append(m), True)[1]
        for left, word in ((False, "checked"), (None, "could not check")):
            wa = ms.make_tools(core, opener=opened.append, press_enter=lambda: pressed.append(1), foreground=lambda: "(5) WhatsApp - Google Chrome",
                               wait=lambda s: None, check_left=lambda m, left=left: left)[3]
            import os
            os.environ["AVENGERS_MY_NUMBER"] = "7077745442"
            self.addCleanup(os.environ.pop, "AVENGERS_MY_NUMBER", None)
            out = wa("me", "hi")
            self.assertIn(word, out); self.assertTrue(out.startswith("Sent"))
        self.assertIn("917077745442", opened[-1])
        wa = ms.make_tools(core, opener=opened.append, press_enter=lambda: pressed.append(1), foreground=lambda: "(5) WhatsApp",
                           wait=lambda s: None, check_left=lambda m: True)[3]
        self.assertIn("NOT CONFIRMED", wa("me", "hi"))


class TestCoreWiring(unittest.TestCase):
    def test_phase12_and_46_modules_really_load(self):
        for n in ("screen_read", "screen_ask", "window_look", "delete_target", "close_target", "open_site"):
            self.assertIn(n, core.TOOLS)
        self.assertIn("window_look", core.BRAIN_GROUPS["screen"])
        self.assertIn("window_look", core.brain_tools("what is in my window"))

    def test_old_rules_still_work(self):
        self.assertEqual(core.fast_command("open notepad"), [("HULK", "open_app", {"name": "notepad"})])


if __name__ == "__main__":
    unittest.main()
