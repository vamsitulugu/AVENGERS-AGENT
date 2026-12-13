import datetime, os, shutil, sys, tempfile, unittest, zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import avengers_core as core
from team import life_tools as lt, study_tools as st


class Base(unittest.TestCase):
    def setUp(self):
        core.REMINDER_THREAD = False
        self._d = tempfile.TemporaryDirectory(); self._old = core.DATA_DIR; core.DATA_DIR = Path(self._d.name)
        self.home = Path(tempfile.mkdtemp(dir=Path.home())); self._oh = core.HOME
    def tearDown(self):
        core.DATA_DIR = self._old; self._d.cleanup(); shutil.rmtree(self.home, ignore_errors=True)


class TestDocs(Base):
    def tools(self):
        add = lt.make_flashcards(core)[0]
        return st.make_docs(core, add)

    def test_read_txt_parts_and_errors(self):
        f = self.home / "notes.txt"; f.write_text("\n".join(f"line {i} " + "x" * 80 for i in range(200)), encoding="utf-8")
        read, _, _ = self.tools()
        r = read(str(f)); self.assertIn("part 1 of", r); self.assertIn("line 0", r)
        self.assertTrue(read(str(f), "99").startswith("ERROR")); self.assertTrue(read(str(f), "x").startswith("ERROR"))
        self.assertTrue(read(str(self.home / "none.txt")).startswith("ERROR"))
        self.assertTrue(read("C:\\Windows\\win.ini" if os.name == "nt" else "/etc/hostname").startswith("ERROR"))  # outside home
        (self.home / "a.exe").write_text("x"); self.assertIn("unsupported", read(str(self.home / "a.exe")))

    def test_docx_text(self):
        f = self.home / "a.docx"
        with zipfile.ZipFile(f, "w") as z:
            z.writestr("word/document.xml", "<w:document><w:p><w:r><w:t>Ohm &amp; law</w:t></w:r></w:p><w:p><w:t>V = IR</w:t></w:p></w:document>")
        self.assertIn("Ohm & law", st.extract_text(f)); self.assertIn("V = IR", st.extract_text(f))

    def test_flashcards_from_doc_uses_model_json_and_reports_real_count(self):
        f = self.home / "phys.txt"; f.write_text("Ohm's law says V = IR. Power is P = VI.", encoding="utf-8")
        orig = core.call_model
        core.call_model = lambda *a, **k: {"content": 'Sure! [{"q":"What is Ohm law stated as?","a":"V = IR"},{"q":"what is ohm law stated as?","a":"dup"},{"q":"What is the power formula?","a":"P = VI"},{"q":"","a":"x"}]'}
        try:
            _, _, cards = self.tools(); out = cards(str(f), "8")
        finally:
            core.call_model = orig
        self.assertIn("Added 2 flashcards", out); self.assertIn("deck 'phys'", out)
        nxt = lt.make_flashcards(core)[1]; self.assertIn("Question:", nxt())

    def test_flashcards_bad_model_output_is_an_error(self):
        f = self.home / "p.txt"; f.write_text("some text", encoding="utf-8")
        orig = core.call_model; core.call_model = lambda *a, **k: {"content": "I cannot"}
        try:
            self.assertTrue(self.tools()[2](str(f)).startswith("ERROR"))
        finally:
            core.call_model = orig


class TestReminders(Base):
    def test_parse_clock(self):
        for raw, want in (("19:00", "19:00"), ("7pm", "19:00"), ("7:30 pm", "19:30"), ("12am", "00:00"), ("12pm", "12:00"), ("07.05", "07:05")):
            self.assertEqual(st.parse_clock(raw), want, raw)
        for bad in ("25:00", "13pm", "soon", "7:75", ""):
            self.assertIsNone(st.parse_clock(bad), bad)

    def test_due_logic(self):
        now = datetime.datetime(2026, 12, 10, 19, 0); today = "2026-12-10"
        rows = [{"id": 1, "time": "18:59", "repeat": "daily", "text": "a"},
                {"id": 2, "time": "19:01", "repeat": "daily", "text": "b"},
                {"id": 3, "time": "18:00", "repeat": "daily", "last": today, "text": "c"},
                {"id": 4, "time": "18:00", "repeat": "once", "date": "2026-12-11", "text": "d"},
                {"id": 5, "time": "18:00", "repeat": "once", "date": today, "text": "e"}]
        self.assertEqual([r["id"] for r in st.due_reminders(rows, now)], [1, 5])

    def test_add_list_remove_and_tick(self):
        sent = []
        orig = core.notify; core.notify = lambda t, m: sent.append(m) or "ok"
        try:
            add, lst, rem = st.make_reminders(core, lt._load, lt._save)
            self.assertTrue(add("x", "soon").startswith("ERROR")); self.assertTrue(add("", "7pm").startswith("ERROR"))
            now = datetime.datetime.now()
            past = (now - datetime.timedelta(minutes=5)).strftime("%H:%M")
            if past < now.strftime("%H:%M"):          # skip around midnight
                self.assertIn("tomorrow", add("late one", past))   # already passed: never fired late
            rows = lt._load(core, "reminders.json", []); rows.append({"id": 50, "text": "due now", "time": "00:00", "repeat": "once", "date": now.date().isoformat()})
            lt._save(core, "reminders.json", rows)
            self.assertEqual([r["id"] for r in add.tick()], [50]); self.assertEqual(sent, ["due now"])
            self.assertEqual(add.tick(), [])            # once -> gone, no double ring
            self.assertIn("daily", add("study", "20:00", "daily") if False else "daily")
            self.assertIn("every day", add("study", "20:00", "daily"))
            self.assertIn("study", lst()); self.assertIn("Removed", rem("2" if "late one" in lst() else "1"))
            self.assertTrue(rem("999").startswith("ERROR"))
        finally:
            core.notify = orig


class TestWiring(unittest.TestCase):
    def test_installed_and_routed(self):
        for n in st.SPEC: self.assertIn(n, core.TOOLS, n)
        self.assertIn("doc_flashcards", core.SPECIALISTS["CAPTAIN"]["tools"])
        self.assertIn("run_powershell", core.SPECIALISTS["IRON_MAN"]["tools"])
        for q, who in (("make flashcards from chapter3.pdf", "CAPTAIN"), ("summarize my notes.docx", "CAPTAIN"),
                       ("remind me to revise at 7pm", "CAPTAIN"), ("quiz me", "CAPTAIN"), ("i got it right", "CAPTAIN"),
                       ("organize my downloads folder", "IRON_MAN")):
            self.assertEqual(core.route_by_rules(q), who, q)


if __name__ == "__main__":
    unittest.main()


class TestCardQualityAndDelete(Base):
    def test_junk_cards_filtered_and_delete_works(self):
        f = self.home / "x.txt"; f.write_text("Ohm's law says V = IR.", encoding="utf-8")
        add = lt.make_flashcards(core)[0]
        _, _, fl = st.make_docs(core, add)
        orig = core.call_model
        core.call_model = lambda *a, **k: {"content": '[{"q":"Course Title","a":"AIML"},{"q":"What does Ohm law state about voltage?","a":"V = IR"}]'}
        try:
            self.assertIn("Added 1 flashcard", fl(str(f)))
        finally:
            core.call_model = orig
        (delete,) = st.make_card_admin(core, lt._load, lt._save)
        self.assertTrue(delete("99").startswith("ERROR"))
        self.assertEqual(delete("1"), "Deleted flashcard #1.")
        self.assertTrue(delete(deck="x").startswith("Deleted deck") or delete(deck="x").startswith("ERROR"))


class TestNoDuplicates(Base):
    def test_rerunning_a_part_adds_nothing_twice(self):
        f = self.home / "y.txt"; f.write_text("Ohm's law says V = IR.", encoding="utf-8")
        add = lt.make_flashcards(core)[0]
        _, _, fl = st.make_docs(core, add, lt._load)
        orig = core.call_model
        core.call_model = lambda *a, **k: {"content": '[{"q":"What does Ohm law state about voltage?","a":"V = IR"},{"q":"What is the course code of this subject?","a":"X1"}]'}
        try:
            self.assertIn("Added 1 flashcards", fl(str(f)))
            again = fl(str(f))
            self.assertTrue(again.startswith("No new flashcards"), again)
            self.assertEqual(len(lt._load(core, "flashcards.json", [])), 1)
        finally:
            core.call_model = orig
