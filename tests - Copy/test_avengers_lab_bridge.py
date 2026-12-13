"""Tests for the AVENGERS lab live link. Run from the repo root:  python -m unittest tests.test_avengers_lab_bridge"""
import json
import os
import socketserver
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["AVENGERS_LAB_PORT"] = "18765"

import avengers_lab  # noqa: E402
import lab_bridge  # noqa: E402


class StateTests(unittest.TestCase):
    def test_flow(self):
        s = lab_bridge.LabState()
        s.apply("request")
        self.assertEqual((s.snapshot()["active"], s.snapshot()["status"]), ("CHAT", "thinking"))
        s.apply("route", {"label": "HULK"})
        s.apply("tool", {"label": "HULK", "name": "list_dir"})
        snap = s.snapshot()
        self.assertEqual(snap["active"], "HULK")
        self.assertEqual(snap["agents"]["HULK"]["detail"], "using list_dir")
        self.assertEqual(snap["agents"]["CHAT"]["status"], "idle")
        s.apply("plan", {"steps": ["a", "b"]})
        s.apply("step", {"label": "IRON_MAN", "index": 1, "total": 2, "task": "a"})
        self.assertEqual(s.snapshot()["plan"]["state"], "running")
        s.apply("plan_done", {"ok": True, "done": 2, "total": 2})
        snap = s.snapshot()
        self.assertEqual((snap["plan"]["state"], snap["status"], snap["active"]), ("done", "idle", None))

    def test_bad_input_is_ignored(self):
        s = lab_bridge.LabState()
        s.apply("nonsense", {"label": "X"})
        s.apply("tool", {"label": "NOT_AN_AGENT", "name": "x" * 500})
        s.apply("route", None)
        self.assertIsNone(s.snapshot()["active"])
        self.assertLessEqual(len(s.snapshot()["log"]), lab_bridge.LOG_LEN)


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        socketserver.TCPServer.allow_reuse_address = True
        cls.srv = socketserver.ThreadingTCPServer(("127.0.0.1", avengers_lab.PORT), avengers_lab.Handler)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{avengers_lab.PORT}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def get(self, path):
        return urllib.request.urlopen(self.base + path, timeout=2)

    def test_page_and_state(self):
        self.assertIn(b"AVENGERS LAB", self.get("/").read())
        self.assertEqual(json.loads(self.get("/api/state").read())["status"], "idle")

    def test_sender_reaches_server(self):
        lab_bridge.send("route", {"label": "CAPTAIN"})
        for _ in range(40):
            if json.loads(self.get("/api/state").read())["active"] == "CAPTAIN":
                break
            time.sleep(0.05)
        self.assertEqual(json.loads(self.get("/api/state").read())["active"], "CAPTAIN")

    def test_browser_origin_and_bad_host_rejected(self):
        body = json.dumps({"kind": "route", "info": {"label": "HULK"}}).encode()
        for headers in ({"Origin": "https://evil.example"}, {"Host": "evil.example"}):
            req = urllib.request.Request(self.base + "/api/event", data=body, method="POST", headers=headers)
            with self.assertRaises(urllib.error.HTTPError) as cm:
                urllib.request.urlopen(req, timeout=2)
            self.assertEqual(cm.exception.code, 403)

    def test_sender_is_silent_when_lab_is_down(self):
        old = lab_bridge.PORT
        lab_bridge.PORT = 1
        try:
            lab_bridge.send("idle", {})  # must not raise or block
        finally:
            lab_bridge.PORT = old


if __name__ == "__main__":
    unittest.main()
