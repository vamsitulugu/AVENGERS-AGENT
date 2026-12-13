import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np
import avengers_core as core
from team import vision as v


class TestVision(unittest.TestCase):
    def setUp(self):
        self._d = tempfile.TemporaryDirectory(); self._old = core.DATA_DIR; core.DATA_DIR = Path(self._d.name)
        self._conf = core.CONFIRM_HOOK; self.asked = []
        core.CONFIRM_HOOK = lambda m: (self.asked.append(m), True)[1]
        self._grab, self._capture = v.grab, v.capture
        v.STATE.update(user=None, when=0.0)
    def tearDown(self):
        v.grab, v.capture = self._grab, self._capture
        core.CONFIRM_HOOK = self._conf; core.DATA_DIR = self._old; self._d.cleanup()

    def tools(self):
        return v.make_tools(core)

    def test_match_rules(self):
        a, b = np.random.RandomState(1).randn(128), np.random.RandomState(2).randn(128)
        self.assertAlmostEqual(v.cosine(a, a), 1.0, places=5)
        self.assertEqual(v.best_match(a + 0.01, {"boss": [a.tolist()]})[0], "boss")
        self.assertIsNone(v.best_match(b, {"boss": [a.tolist()]})[0])
        self.assertIsNone(v.best_match(a, {})[0])

    def test_enroll_scan_forget(self):
        scan, enroll, forget, _ = self.tools()
        me, other = np.random.RandomState(3).randn(128), np.random.RandomState(4).randn(128)
        def cam(c, need, secs, phase, text, accept=lambda e: True, **kw):
            e = [self.face()] if self.face() is None else [self.face() for _ in range(need)]
            return [x for x in e if x is not None and accept(x)], sum(x is not None for x in e)
        v.capture = cam
        self.face = lambda: (me + np.random.randn(128) * 0.05).tolist()
        self.assertIn("do not know your face", scan(via_rule="1"))            # nothing enrolled yet
        self.assertIn("saved your face", enroll("boss")); self.assertEqual(len(self.asked), 1)
        self.assertEqual(scan(via_rule="1"), v.GREETING); self.assertEqual(v.STATE["user"], "boss")
        self.face = lambda: other.tolist()
        self.assertIn("do not recognise", scan(via_rule="1"))                  # a stranger is NOT greeted
        self.face = lambda: None
        self.assertIn("cannot see a face", scan(via_rule="1"))
        self.assertNotIn("photo", (core.DATA_DIR / "faces.json").read_text())   # numbers only
        self.assertIn("Deleted", forget()); self.assertEqual(v.load_faces(core), {})

    def test_permissions(self):
        scan, enroll, forget, look = self.tools()
        v.grab = v.capture = lambda *a, **k: (_ for _ in ()).throw(AssertionError("camera must not open"))
        core.CONFIRM_HOOK = lambda m: False
        self.assertTrue(enroll("boss").startswith("DENIED"))
        self.assertTrue(forget().startswith("DENIED"))
        self.assertTrue(scan().startswith("DENIED"))      # model-triggered (no via_rule) must ask first
        self.assertTrue(look().startswith("DENIED"))

    def test_camera_errors_are_clean(self):
        scan, enroll, _, look = self.tools()
        def boom(*a, **k): raise RuntimeError("I cannot open the camera.")
        v.grab = v.capture = boom
        self.assertTrue(enroll("boss").startswith("ERROR")); self.assertTrue(look(via_rule="1").startswith("ERROR"))

    def test_fast_rules(self):
        f = v.vision_fast
        self.assertEqual(f("scan my face")[0][:2], ("IRON_MAN", "face_scan"))
        self.assertEqual(f("who am I?")[0][1], "face_scan")
        self.assertEqual(f("enroll my face")[0][1], "face_enroll")
        self.assertEqual(f("forget my face")[0][1], "face_forget")
        self.assertEqual(f("what do you see")[0][1], "camera_look")
        self.assertEqual(f("what am I holding")[0][1], "camera_look")
        for t in ("open notepad", "look up the latest python version", "research face recognition", "what time is it",
                  "what is the capital of France", "remember my birthday"):
            self.assertIsNone(f(t), t)

    def test_installed_in_core(self):
        for t in ("face_scan", "face_enroll", "face_forget", "camera_look"):
            self.assertIn(t, core.TOOLS); self.assertIn(t, core.SPECIALISTS["IRON_MAN"]["tools"])
        self.assertEqual(core.fast_command("scan my face"), [("IRON_MAN", "face_scan", {"via_rule": "1"})])
        self.assertEqual(core.fast_command("open notepad"), [("HULK", "open_app", {"name": "notepad"})])
        self.assertTrue(callable(core.face_login))


if __name__ == "__main__":
    unittest.main()
