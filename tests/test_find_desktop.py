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
