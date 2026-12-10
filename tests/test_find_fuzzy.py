"""Phase 11e: multi-word names ('kod tantra') reach find_files, and misspelled names find the real one (CodeTantra)."""
import tempfile, unittest
from pathlib import Path
from unittest import mock

import avengers_core as core
from team.mishear import fix_misheard, is_command


class FuzzyFindTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name).resolve()
        for d in ("Desktop", "Documents", "Downloads"):
            (self.home / d).mkdir()
        (self.home / "Desktop" / "CodeTantra.lnk").write_text("x")
        (self.home / "Desktop" / "Blender 5.3.lnk").write_text("x")
        (self.home / "Desktop" / "OS").mkdir()
        p = mock.patch.object(core, "HOME", self.home)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_two_word_name_is_a_command(self):
        for said in ("check if there is any file named kod tantra on my desktop",
                     "check if there is any file named kodi tantra on my desktop",
                     "find code tantra on my desktop"):
            r = core.fast_command(said)
            self.assertIsNotNone(r, said)
            self.assertEqual(r[0][2]["folder"], "desktop")
        self.assertIn("tantra", core.fast_command("check if there is any file named kod tantra on my desktop")[0][2]["pattern"])
        self.assertTrue(is_command("check if there is any file named kod tantra on my desktop"))

    def test_single_word_still_works(self):
        r = core.fast_command("check if there is any folder named test1 on my desktop")
        self.assertEqual(r[0][2], {"pattern": "test1", "folder": "desktop"})

    def test_chatter_is_still_ignored(self):
        self.assertIsNone(core.fast_command("is there any hope for me"))

    def test_misheard_spelling_finds_codetantra(self):
        for heard in ("kod tantra", "kodi tantra", "Code Tantra", "kodtantra"):
            out = core.find_files(heard, "desktop")
            self.assertIn("CodeTantra.lnk", out, heard)
            self.assertNotIn("Blender", out)

    def test_exact_beats_fuzzy_and_unrelated_not_matched(self):
        self.assertTrue(core.find_files("blender 5.3", "desktop").splitlines()[0].endswith("Blender 5.3.lnk"))
        self.assertTrue(core.find_files("photoshop", "desktop").startswith("No matches"))

    def test_spaced_letters_joined(self):
        self.assertIn("CODETANTRA", fix_misheard("find C O D E T A N T R A on my desktop"))

    def test_short_name_oes_finds_OS(self):
        out = core.find_files("oes", "desktop")
        self.assertTrue(out.splitlines()[-1].endswith("OS"), out)
        self.assertNotIn("Blender", out)

    def test_telugu_distap_meeda_oes(self):
        from team import tenglish
        said = "na distap meeda oes ane phail emaina unda unte cheppu"
        cmd = tenglish.understand(said)
        self.assertEqual(cmd, "check if there is any file named oes on my desktop")
        r = core.fast_command(cmd)
        self.assertEqual(r[0][2], {"pattern": "oes", "folder": "desktop"})


if __name__ == "__main__":
    unittest.main()
