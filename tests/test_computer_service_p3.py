"""Phase 3 tests: approval lifecycle (wait / cancel / expire / stop), gate, legacy tools behind the policy,
panel logic, launcher, and a Tk-free smoke test of the Approvals panel.  Run:  python -m unittest tests.test_computer_service_p3 -v"""
import importlib
import os
import sys
import threading
import time
import unittest
from unittest import mock

from tests.test_computer_service import HAVE_API, TOKEN, fresh_env

if HAVE_API:
    from fastapi.testclient import TestClient


@unittest.skipUnless(HAVE_API, "needs fastapi + httpx")
class Lifecycle(unittest.TestCase):
    def setUp(self):
        self.home = fresh_env()
        from computer_service.server import create_app
        self.app = create_app(token=TOKEN)
        self.eng = self.app.state.engine
        self.c = TestClient(self.app)
        self.h = {"X-Avengers-Token": TOKEN}

    def act(self, name, args=None):
        return self.c.post("/v1/action", json={"action": name, "args": args or {}, "agent": "HULK"}, headers=self.h).json()

    def test_approve_without_waiting_then_wait_for_result(self):
        r = self.act("terminal_run", {"command": "echo hi"})
        out = self.c.post(f"/v1/approvals/{r['id']}/approve?by=user:gui&wait=false", headers=self.h).json()
        self.assertEqual(out["status"], "running")
        fin = self.c.get(f"/v1/actions/{r['id']}/wait?timeout=10", headers=self.h).json()
        self.assertEqual((fin["status"], fin["result"]["exit_code"]), ("completed", 0))

    def test_wait_on_pending_returns_pending_then_result_after_decision(self):
        r = self.act("fs_write", {"path": "a.txt", "content": "x"})
        self.assertEqual(self.c.get(f"/v1/actions/{r['id']}/wait?timeout=0.2", headers=self.h).json()["status"], "pending")
        got = {}
        t = threading.Thread(target=lambda: got.update(self.eng.wait(r["id"], 10)))
        t.start()
        time.sleep(0.3)
        self.eng.approve(r["id"], by="user:gui", wait=False)
        t.join(10)
        self.assertEqual(got["status"], "completed")
        self.assertTrue((self.home / "a.txt").exists())

    def test_cancel_pending_runs_nothing(self):
        r = self.act("fs_write", {"path": "a.txt", "content": "x"})
        out = self.c.post(f"/v1/actions/{r['id']}/cancel?by=user:gui", headers=self.h).json()
        self.assertEqual(out["status"], "cancelled")
        self.assertFalse((self.home / "a.txt").exists())
        self.assertEqual(self.eng.list_pending(), [])

    def test_cancel_running_kills_the_command(self):
        r = self.act("terminal_run", {"command": "sleep 30", "timeout": 60})
        self.eng.approve(r["id"], wait=False)
        for _ in range(50):
            if self.eng.list_running():
                break
            time.sleep(0.1)
        self.assertEqual(len(self.eng.list_running()), 1)
        t0 = time.time()
        out = self.c.post(f"/v1/actions/{r['id']}/cancel", headers=self.h).json()
        self.assertEqual(out["status"], "cancelled")
        self.assertLess(time.time() - t0, 10)
        self.assertEqual(self.eng.list_running(), [])

    def test_cancel_before_process_registered_still_kills_it(self):
        import subprocess, sys
        import computer_service.engine as engmod
        ctx = engmod._Ctx(self.eng)
        ctx.cancel()                                   # cancel arrives first (slow process start)
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"],
                             start_new_session=(sys.platform != "win32"))   # like the real runner
        ctx.track(p)
        try:
            self.assertIsNotNone(p.wait(10))           # it was killed, not left running
        finally:
            if p.poll() is None:
                p.kill()

    def test_emergency_stop_releases_waiting_agents(self):
        r = self.act("fs_write", {"path": "a.txt", "content": "x"})
        got = {}
        t = threading.Thread(target=lambda: got.update(self.eng.wait(r["id"], 20)))
        t.start()
        time.sleep(0.3)
        self.eng.stop()
        t.join(5)
        self.assertFalse(t.is_alive())
        self.assertEqual(got["status"], "stopped")
        self.assertFalse((self.home / "a.txt").exists())

    def test_expired_requests_cannot_be_approved(self):
        import computer_service.engine as engmod
        with mock.patch.object(engmod, "APPROVAL_TTL", 0):
            r = self.act("fs_write", {"path": "a.txt", "content": "x"})
            time.sleep(0.05)
            self.assertEqual(self.eng.wait(r["id"], 0.1)["status"], "expired")
            self.assertEqual(self.eng.approve(r["id"])["status"], "failed")
        self.assertFalse((self.home / "a.txt").exists())

    def test_gate_runs_nothing_but_needs_a_decision(self):
        r = self.act("approval_gate", {"title": "Organise Downloads", "details": "move 12 files", "affected": ["~/Downloads"]})
        self.assertEqual(r["status"], "approval_required")
        self.assertIn("Organise Downloads", r["description"])
        self.assertEqual(self.eng.approve(r["id"], by="user:gui")["status"], "completed")
        r = self.act("approval_gate", {"title": "x"})
        self.assertEqual(self.eng.reject(r["id"], by="user:gui")["status"], "rejected")

    def test_audit_records_who_decided_and_what(self):
        r = self.act("fs_write", {"path": "a.txt", "content": "secret"})
        self.eng.approve(r["id"], by="user:gui")
        r2 = self.act("fs_write", {"path": "b.txt", "content": "secret"})
        self.eng.reject(r2["id"], by="user:gui")
        rows = self.c.get("/v1/audit?limit=50", headers=self.h).json()
        st = [(x["status"], x.get("by", "")) for x in rows if x["id"] in (r["id"], r2["id"])]
        self.assertIn(("approved", "user:gui"), st)
        self.assertIn(("rejected", "user:gui"), st)
        asked = [x for x in rows if x["status"] == "approval_required"][0]
        self.assertIn("a.txt", asked["description"])
        self.assertNotIn("secret", (self.home / "data" / "service_audit.jsonl").read_text())

    def test_new_endpoints_need_token(self):
        for method, path in (("get", "/v1/state"), ("get", "/v1/running"), ("get", "/v1/actions/x/wait"), ("post", "/v1/actions/x/cancel")):
            self.assertEqual(getattr(self.c, method)(path).status_code, 401, path)
        st = self.c.get("/v1/state", headers=self.h).json()
        self.assertEqual(set(st), {"stopped", "pending", "running"})


class FakeCore:
    """Just enough of avengers_core for core_tools."""
    def __init__(self, panel=False, answer=True):
        self.APPROVAL_PANEL, self.CURRENT_AGENT, self.asked = panel, "HULK", []
        self._answer = answer
        self.TOOLS = {"run_powershell": (lambda command: "old", {"schema": 1}), "write_file": (lambda path, content: "old", {"schema": 2})}
        self.DISPLAY_TOOLS = set()

    def confirm(self, msg):
        self.asked.append(msg)
        return self._answer


class LegacyAndGate(unittest.TestCase):
    def setUp(self):
        fresh_env()
        import computer_service.client as cl
        import computer_service.core_tools as ct
        self.cl, self.ct = cl, ct
        self.saved = {k: getattr(cl, k) for k in ("call", "approve", "reject", "wait", "cancel")}

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(self.cl, k, v)
        os.environ.pop("AVENGERS_LEGACY_LOCAL", None)

    def test_legacy_tools_now_run_in_the_service(self):
        core = FakeCore()
        calls = []
        self.cl.call = lambda a, args=None, agent="", mission_id="": (calls.append((a, args, agent)),
                       {"status": "completed", "result": {"exit_code": 0, "output": "hello"}})[1]
        self.ct._migrate_legacy(core)
        self.assertIn("hello", core.run_powershell("echo hello"))
        self.assertEqual(calls[0], ("terminal_run", {"command": "echo hello"}, "HULK"))
        self.assertIs(core.TOOLS["run_powershell"][0], core.run_powershell)
        self.assertEqual(core.TOOLS["write_file"][1], {"schema": 2})      # schema untouched

    def test_legacy_tools_fail_closed_when_service_is_down(self):
        core = FakeCore()
        def down(*a, **k):
            raise self.cl.ServiceDown("service is not running")
        self.cl.call = down
        self.ct._migrate_legacy(core)
        r = core.write_file("a.txt", "x")
        self.assertTrue(r.startswith("ERROR: computer service unavailable"))

    def test_legacy_local_switch_keeps_old_tools(self):
        os.environ["AVENGERS_LEGACY_LOCAL"] = "1"
        core = FakeCore()
        self.ct._migrate_legacy(core)
        self.assertEqual(core.TOOLS["run_powershell"][0]("x"), "old")

    def test_blocked_and_denied_texts_keep_the_old_prefixes(self):
        core = FakeCore()
        for status, prefix in (("blocked", "BLOCKED"), ("rejected", "DENIED"), ("stopped", "DENIED"), ("expired", "DENIED")):
            self.cl.call = lambda *a, _s=status, **k: {"status": _s, "error": "why"}
            self.assertTrue(self.ct.invoke(core, "terminal_run", {"command": "x"}).startswith(prefix), status)

    def test_text_mode_asks_locally_then_tells_the_service(self):
        core = FakeCore(panel=False, answer=False)
        core._confirm_local = core.confirm
        seen = []
        self.cl.call = lambda *a, **k: {"status": "approval_required", "id": "r1", "description": "Run X", "tags": ["installs software"], "affected": ["~"]}
        self.cl.reject = lambda rid, by="": (seen.append(("reject", rid, by)), {"status": "rejected"})[1]
        self.cl.approve = lambda rid, by="", wait=True: (seen.append(("approve", rid, by)), {"status": "completed", "result": {}})[1]
        self.assertEqual(self.ct.invoke(core, "terminal_run", {"command": "x"}), "DENIED by user.")
        self.assertIn("installs software", core.asked[0])
        core._answer = True
        self.ct.invoke(core, "terminal_run", {"command": "x"})
        self.assertEqual([s[:2] for s in seen], [("reject", "r1"), ("approve", "r1")])

    def test_panel_mode_waits_for_the_window_and_never_asks_locally(self):
        core = FakeCore(panel=True)
        answers = iter([{"status": "pending"}, {"status": "pending"}, {"status": "completed", "result": {"exit_code": 0, "output": "ok"}}])
        self.cl.call = lambda *a, **k: {"status": "approval_required", "id": "r1", "description": "Run X", "tags": [], "affected": []}
        self.cl.wait = lambda rid, timeout=25: next(answers)
        out = self.ct.invoke(core, "terminal_run", {"command": "x"})
        self.assertIn("exit code 0", out)
        self.assertEqual(core.asked, [])

    def test_gate_confirm_goes_through_service_and_falls_back_when_down(self):
        core = FakeCore(panel=True)
        self.ct._install_gate(core)
        self.cl.call = lambda a, args=None, agent="", mission_id="": {"status": "approval_required", "id": "g1", "description": args["title"], "tags": [], "affected": []}
        self.cl.wait = lambda rid, timeout=25: {"status": "completed"}
        self.assertTrue(core.confirm("Close ALL windows of notepad?"))
        self.cl.wait = lambda rid, timeout=25: {"status": "rejected"}
        self.assertFalse(core.confirm("Close ALL windows of notepad?"))
        def down(*a, **k):
            raise self.cl.ServiceDown("x")
        self.cl.call = down
        self.assertTrue(core.confirm("again"))             # old local prompt (FakeCore answers True)
        self.assertEqual(core._confirm_local.__self__, core)


class PanelLogic(unittest.TestCase):
    def test_formatting_and_new_detection(self):
        from computer_service import panel_logic as pl
        p = {"id": "a", "description": "Run command", "tags": ["installs software"], "affected": ["~"], "agent": "HULK", "age": 3}
        txt = pl.fmt_pending(p)
        for part in ("Run command", "WARNING: installs software", "Affects: ~", "HULK"):
            self.assertIn(part, txt)
        snap = {"pending": [p, dict(p, id="b")]}
        self.assertEqual([x["id"] for x in pl.new_pending({"a"}, snap)], ["b"])
        row = {"ts": "2026-12-10 13:00:01", "status": "approved", "action": "terminal_run", "agent": "HULK", "by": "user:gui", "description": "Run echo"}
        self.assertIn("approved", pl.fmt_audit(row))
        self.assertIn("by user:gui", pl.fmt_audit(row))

    def test_watcher_reports_changes_and_offline(self):
        from computer_service import panel_logic as pl
        got, states = [], iter([{"stopped": False, "pending": [], "running": []}, {"stopped": False, "pending": [], "running": []}, "boom"])

        def fetch():
            s = next(states)
            if s == "boom":
                raise RuntimeError("down")
            return s
        w = pl.Watcher(got.append, fetch=fetch)
        for _ in range(3):
            w.poll_once()
        self.assertEqual([g["online"] for g in got], [True, False])          # unchanged idle snapshot is not re-sent


class Launcher(unittest.TestCase):
    def test_starts_the_service_and_stops_it(self):
        import socket
        fresh_env()
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        from computer_service import launcher
        ok, proc = launcher.ensure_running(port=port, wait=20)
        try:
            self.assertTrue(ok and proc is not None)
            again, p2 = launcher.ensure_running(port=port, wait=1)
            self.assertEqual((again, p2), (True, None))                       # already running: do not start a second one
        finally:
            launcher.stop(proc)
        time.sleep(0.5)
        self.assertFalse(launcher._healthy(port))


class PanelSmoke(unittest.TestCase):
    """Tkinter is replaced by a mock: proves the panel's code paths run and wire the buttons to the right API calls."""
    def setUp(self):
        self.patch = mock.patch.dict(sys.modules, {"tkinter": mock.MagicMock()})
        self.patch.start()
        sys.modules.pop("computer_service.gui_panel", None)
        self.gp = importlib.import_module("computer_service.gui_panel")

    def tearDown(self):
        sys.modules.pop("computer_service.gui_panel", None)
        self.patch.stop()

    def test_popup_card_and_buttons(self):
        gp = self.gp
        newly = []
        panel = gp.ApprovalPanel(mock.MagicMock(), mock.MagicMock(), on_new=newly.append)
        snap = {"online": True, "stopped": False, "running": [{"id": "r1", "action": "terminal_run", "agent": "HULK", "seconds": 4}],
                "pending": [{"id": "p1", "description": "Run echo", "tags": [], "affected": ["~"], "agent": "HULK", "age": 1}]}
        panel.update(snap)
        self.assertEqual([p["id"] for p in newly], ["p1"])
        self.assertIn("p1", panel.popups)
        panel.update(snap)
        self.assertEqual(len(newly), 1)                                       # announced once only
        calls = []
        with mock.patch.object(gp.client, "approve", lambda *a, **k: calls.append(("approve", a))), \
             mock.patch.object(gp.client, "reject", lambda *a, **k: calls.append(("reject", a))), \
             mock.patch.object(gp.client, "stop", lambda *a, **k: calls.append(("stop", a))), \
             mock.patch.object(gp.client, "resume", lambda *a, **k: calls.append(("resume", a))):
            panel._decide("p1", True)
            panel._decide("p2", False)
            panel._toggle_stop()
            panel.stopped = True
            panel._toggle_stop()
            time.sleep(0.3)
        self.assertEqual(sorted(c[0] for c in calls), ["approve", "reject", "resume", "stop"])
        approve = [c for c in calls if c[0] == "approve"][0][1]
        self.assertEqual(approve, ("p1", "user:gui", False))
        panel.update({"online": False, "stopped": True, "pending": [], "running": []})
        self.assertNotIn("p1", panel.popups)                                  # pop-up closes once resolved


if __name__ == "__main__":
    unittest.main()
