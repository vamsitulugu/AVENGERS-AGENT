"""find_files must search the folder the user named (a OneDrive Desktop too) and ignore the agent's own logs."""
import os, tempfile, unittest
from pathlib import Path
from unittest import mock

import avengers_core as core


class FindDesktopTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name).resolve()
        for d in ("OneDrive/Desktop/test1", "avengers/logs/test1", "Desktop", "Documents", "Downloads"):
            (self.home / d).mkdir(parents=True)
        self.patch = mock.patch.object(core, "HOME", self.home)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_onedrive_desktop_is_found(self):
        out = core.find_files("test1", "desktop")
        self.assertIn(str(self.home / "OneDrive" / "Desktop" / "test1"), out)
        self.assertNotIn("logs", out)

    def test_spoken_number_matches(self):
        self.assertIn("test1", core.find_files("test one", "desktop"))

    def test_named_folder_does_not_wander(self):
        out = core.find_files("test1", "downloads")
        self.assertTrue(out.startswith("No matches"))
        self.assertIn("Downloads", out)

    def test_agent_logs_skipped_in_home_search(self):
        self.assertNotIn("logs", core.find_files("test1", "~"))

    def test_voice_route_keeps_the_folder(self):
        r = core.fast_command("check if there is any folder named test1 on my desktop")
        self.assertEqual(r[0][2]["folder"], "desktop")


if __name__ == "__main__":
    unittest.main()


class FindExactTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name).resolve()
        for d in ("Desktop", "Documents", "Downloads", ".gradle/caches/ui-test/1.7.0", "Projects/ui-test-1.9"):
            (self.home / d).mkdir(parents=True)
        (self.home / ".gradle/caches/ui-test/1.7.0/ui-test-1.7.0.pom").write_text("x")
        (self.home / "Projects/ui-test-1.9/ui-test-1.9.2.module").write_text("x")
        self.patch = mock.patch.object(core, "HOME", self.home)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_version_numbers_are_not_test1(self):
        out = core.find_files("test1", "~")
        self.assertTrue(out.startswith("No matches"), out)

    def test_exact_in_desktop_stops_early(self):
        (self.home / "Desktop" / "test1").mkdir()
        (self.home / "Projects" / "test1-old").mkdir()
        out = core.find_files("test1", "~")
        self.assertEqual(out.strip(), str(self.home / "Desktop" / "test1"))

    def test_extension_ignored_for_exact(self):
        (self.home / "Desktop" / "Test 1.txt").write_text("x")
        self.assertIn("Test 1.txt", core.find_files("test1", "desktop"))
