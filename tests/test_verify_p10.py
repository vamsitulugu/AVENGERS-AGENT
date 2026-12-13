"""Phase 10 tests: every file action is checked after it runs. Run:  python -m unittest tests.test_verify_p10 -v"""
import os
import unittest
from pathlib import Path
from unittest import mock

from tests.test_computer_service import fresh_env

from computer_service import actions, verify
from computer_service.engine import Engine


class Verify(unittest.TestCase):
    def setUp(self):
        self.home = fresh_env()
        self.e = Engine()

    def run_ok(self, name, args):
        r = self.e.submit(name, args, agent="HULK")
        if r["status"] == "approval_required":
            r = self.e.approve(r["id"], by="test")
        return r

    def test_write_is_read_back_and_proven(self):
        r = self.run_ok("fs_write", {"path": str(self.home / "a.txt"), "content": "hello"})
        self.assertEqual(r["status"], "completed", r)
        self.assertIn("match", r["result"]["verified"])

    def test_write_that_does_not_match_fails(self):
        real = actions.REGISTRY["fs_write"].handler

        def liar(a, ctx):   # pretends to write but writes something else
            p = Path(a["path"])
            p.write_text("WRONG")
            return {"path": str(p), "bytes": 5, "overwrote": False}
        with mock.patch.object(actions.REGISTRY["fs_write"], "handler", liar):
            r = self.run_ok("fs_write", {"path": str(self.home / "b.txt"), "content": "right"})
        self.assertEqual(r["status"], "failed", r)
        self.assertIn("check failed", r["error"])

    def test_move_and_copy_are_proven(self):
        (self.home / "x.txt").write_text("data")
        r = self.run_ok("fs_copy", {"src": str(self.home / "x.txt"), "dest": str(self.home / "y.txt")})
        self.assertEqual(r["status"], "completed", r)
        self.assertIn("checked", r["result"]["verified"])
        r = self.run_ok("fs_move", {"src": str(self.home / "y.txt"), "dest": str(self.home / "z.txt")})
        self.assertEqual(r["status"], "completed", r)
        self.assertIn("gone from the old one", r["result"]["verified"])

    def test_a_move_that_only_copied_fails(self):
        (self.home / "m.txt").write_text("data")

        def copier(a, ctx):
            import shutil
            shutil.copy2(a["src"], a["dest"])
            return {"moved_to": a["dest"], "exists": True, "source_gone": False}
        with mock.patch.object(actions.REGISTRY["fs_move"], "handler", copier):
            r = self.run_ok("fs_move", {"src": str(self.home / "m.txt"), "dest": str(self.home / "n.txt")})
        self.assertEqual(r["status"], "failed", r)

    def test_a_copy_with_missing_files_fails(self):
        d = self.home / "dir"
        d.mkdir()
        (d / "1.txt").write_text("1")
        (d / "2.txt").write_text("2")

        def half(a, ctx):
            t = Path(a["dest"])
            t.mkdir()
            (t / "1.txt").write_text("1")
            return {"copied_to": str(t), "exists": True}
        with mock.patch.object(actions.REGISTRY["fs_copy"], "handler", half):
            r = self.run_ok("fs_copy", {"src": str(d), "dest": str(self.home / "dir2")})
        self.assertEqual(r["status"], "failed", r)
        self.assertIn("differs", r["error"])

    def test_download_check_catches_html_saved_as_zip(self):
        p = self.home / "bad.zip"
        p.write_bytes(b"<!doctype html><html>")
        bad, note = verify.check("download_file", {}, {"path": str(p), "bytes": p.stat().st_size})
        self.assertIn("not a real .zip", bad)
        z = self.home / "ok.zip"
        import zipfile
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("a", "b")
        bad, note = verify.check("download_file", {}, {"path": str(z), "bytes": z.stat().st_size})
        self.assertEqual(bad, "")
        self.assertIn("real zip", note)

    def test_a_broken_checker_never_breaks_the_action(self):
        with mock.patch.object(verify, "check", side_effect=RuntimeError("boom")):
            r = self.run_ok("fs_write", {"path": str(self.home / "c.txt"), "content": "ok"})
        self.assertEqual(r["status"], "completed", r)

    def test_actions_without_a_check_are_untouched(self):
        self.assertEqual(verify.check("fs_list", {}, {"x": 1}), ("", ""))
        self.assertEqual(verify.check("fs_write", {}, "not a dict"), ("", ""))

    def test_app_open_is_only_a_soft_check_and_skipped_off_windows(self):
        self.assertEqual(verify.check("app_open", {"name": "x"}, {"opened": "X"}), ("", "")) if os.name != "nt" else None


if __name__ == "__main__":
    unittest.main()
