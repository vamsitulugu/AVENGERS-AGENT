"""Phase 50 tests: voice control of the whole laptop (system_hands), 'this number' / 'high' fixes, refusal rescue. Windows parts are faked.
Run:  python -m unittest tests.test_system_hands -v"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import avengers_core as core
from computer_service import policy
from team import messaging as msg
from team import system_hands as sh

WINS = [   # front to back, like EnumWindows
    {"hwnd": 1, "title": "AVENGERS LAB", "proc": "chrome"},
    {"hwnd": 2, "title": "Search", "proc": "searchhost"},
    {"hwnd": 3, "title": "Good evening, vamsitulugu! - GitHub - Google Chrome", "proc": "chrome"},
    {"hwnd": 4, "title": "notes.txt - Notepad", "proc": "notepad"},
]


class Base(unittest.TestCase):
    def setUp(self):
        self.asked, self.answer = [], True
        self._hook = core.CONFIRM_HOOK
        core.CONFIRM_HOOK = lambda m: (self.asked.append(m), self.answer)[1]
        self.cmds, self.started, self.shown, self.moved, self.ps = [], [], [], [], []
        self.states = {}
        self.stop = False

    def tearDown(self):
        core.CONFIRM_HOOK = self._hook

    def tools(self, **kw):
        base = dict(runner=lambda s, *a, **k: (self.ps.append(s), kw.pop("ps_out", ""))[1] if False else (self.ps.append(s), self.ps_out)[1],
                    cmd=lambda a, *x, **k: (self.cmds.append(a), self.cmd_out)[1],
                    starter=lambda t, h: self.started.append((t, h)), windows_fn=lambda: list(WINS),
                    show=lambda h, c: (self.shown.append((h, c)), self.states.__setitem__(h, {3: "max", 6: "min", 9: "normal"}[c])),
                    state=lambda h: self.states.get(h, "normal"), workarea=lambda: (0, 0, 1920, 1040),
                    mover=lambda *a: self.moved.append(a), front=lambda h: self.front_ok, sleep=lambda s: None, stopped=lambda: self.stop)
        base.update(kw)
        self.ps_out, self.cmd_out, self.front_ok = getattr(self, "ps_out", ""), getattr(self, "cmd_out", ""), True
        return dict(zip(sh.SPEC, sh.make_tools(core, **base)))


class Rules(unittest.TestCase):
    def test_phrases(self):
        cases = {
            "lock my laptop": ("pc_do", {"action": "lock"}),
            "please lock the screen": ("pc_do", {"action": "lock"}),
            "turn off wifi": ("pc_do", {"action": "radio", "value": "wifi off"}),
            "turn on the Wi-Fi": ("pc_do", {"action": "radio", "value": "wifi on"}),
            "disable bluetooth": ("pc_do", {"action": "radio", "value": "bluetooth off"}),
            "bluetooth on": ("pc_do", {"action": "radio", "value": "bluetooth on"}),
            "switch to dark mode": ("pc_do", {"action": "theme", "value": "dark"}),
            "light mode": ("pc_do", {"action": "theme", "value": "light"}),
            "take a screenshot": ("pc_do", {"action": "screenshot"}),
            "open wifi settings": ("pc_do", {"action": "settings", "value": "wifi"}),
            "open display settings": ("pc_do", {"action": "settings", "value": "display"}),
            "open settings": ("pc_do", {"action": "settings", "value": ""}),
            "open task manager": ("pc_do", {"action": "launch", "value": "task manager"}),
            "open control panel": ("pc_do", {"action": "launch", "value": "control panel"}),
            "snip the screen": ("pc_do", {"action": "key", "value": "snip"}),
            "open clipboard history": ("pc_do", {"action": "key", "value": "clipboard history"}),
            "new virtual desktop": ("pc_do", {"action": "key", "value": "new desktop"}),
            "next desktop": ("pc_do", {"action": "key", "value": "next desktop"}),
            "minimize chrome": ("window_do", {"action": "minimize", "target": "chrome"}),
            "maximize this window": ("window_do", {"action": "maximize", "target": "window"}),
            "restore notepad": ("window_do", {"action": "restore", "target": "notepad"}),
            "snap chrome to the left": ("window_do", {"action": "snap_left", "target": "chrome"}),
            "snap window right": ("window_do", {"action": "snap_right", "target": ""}),
            "switch to chrome": ("window_do", {"action": "focus", "target": "chrome"}),
            "shut down the laptop": ("power_do", {"action": "shutdown"}),
            "restart the computer": ("power_do", {"action": "restart"}),
            "put the laptop to sleep": ("power_do", {"action": "sleep"}),
            "sign out": ("power_do", {"action": "signout"}),
            "cancel the shutdown": ("power_do", {"action": "cancel"}),
            "kill notepad": ("process_kill", {"name": "notepad"}),
            "connect to wifi Home Net": ("pc_do", {"action": "wifi_connect", "value": "home net"}),
            "empty the recycle bin": ("pc_do", {"action": "empty_recycle_bin"}),
            "double click": ("pc_do", {"action": "double_click"}),
            "what is my ip address": ("pc_info", {"what": "ip"}),
            "which wifi am I connected to": ("pc_info", {"what": "wifi"}),
            "how much disk space is left": ("pc_info", {"what": "disk"}),
            "what's using my ram": ("pc_info", {"what": "top_memory"}),
            "what apps are open": ("pc_info", {"what": "open_apps"}),
        }
        for text, (tool, args) in cases.items():
            r = sh.system_fast(text)
            self.assertIsNotNone(r, text)
            self.assertEqual((r[1], r[2]), (tool, args), text)

    def test_chatter_and_existing_rules_are_not_taken(self):
        for text in ["minimize all windows", "show the desktop", "I need to lock down the requirements for the project",
                     "what is dark mode", "switch to the next tab", "switch to dark", "open youtube", "open github.com", "close chrome",
                     "go to sleep", "hello there", "tell me about bluetooth", "restart the lab", "kill the lights", "what is a wifi router"]:
            r = sh.system_fast(text)
            self.assertTrue(r is None or r[1] not in ("power_do",) or text == "go to sleep", (text, r))
        for text in ["minimize all windows", "I need to lock down the requirements for the project", "what is dark mode", "open youtube", "open github.com",
                     "close chrome", "hello there", "tell me about bluetooth", "what is a wifi router", "switch to the next tab"]:
            self.assertIsNone(sh.system_fast(text), text)

    def test_keys_are_all_allowed_by_policy_and_run_stays_blocked(self):
        for name, combo in sh.KEYS.items():
            norm = policy.normalise_keys(combo)
            self.assertEqual(policy.key_never(norm), "", f"{name} {combo} -> {norm}")
        for bad in ("win+r", "win+x", "win+i", "win+s", "win+l", "ctrl+shift+esc"):
            self.assertNotEqual(policy.key_never(policy.normalise_keys(bad)), "", bad)

    def test_settings_pages(self):
        self.assertEqual(sh.settings_uri("wifi"), "ms-settings:network-wifi")
        self.assertEqual(sh.settings_uri("the display settings"), "ms-settings:display")
        self.assertIsNone(sh.settings_uri("nonsense"))


class Tools(Base):
    def test_lock_and_settings_and_launch(self):
        t = self.tools()
        self.assertIn("Locked", t["pc_do"]("lock"))
        self.assertEqual(self.cmds[-1][0], "rundll32.exe")
        t["pc_do"]("settings", "bluetooth")
        t["pc_do"]("launch", "task manager")
        self.assertEqual(self.started, [("ms-settings:bluetooth", "uri"), ("taskmgr", "exe")])
        self.assertTrue(t["pc_do"]("settings", "zzz").startswith("ERROR"))
        self.assertTrue(t["pc_do"]("launch", "regedit").startswith("ERROR"))

    def test_radio_is_checked(self):
        t = self.tools()
        self.ps_out = "Off"
        self.assertIn("checked", t["pc_do"]("radio", "wifi off"))
        self.assertIn("WiFi", self.ps[-1])
        self.ps_out = "On"
        self.assertTrue(t["pc_do"]("radio", "bluetooth off").startswith("NOT CONFIRMED"))
        self.ps_out = "NORADIO"
        self.assertTrue(t["pc_do"]("radio", "bluetooth on").startswith("ERROR"))

    def test_theme_registry(self):
        class Reg:
            HKEY_CURRENT_USER, KEY_SET_VALUE, KEY_READ, REG_DWORD = 1, 2, 4, 5
            store = {}

            class _K:
                def __enter__(s): return s
                def __exit__(s, *a): return False

            def OpenKey(self, *a): return self._K()
            def SetValueEx(self, k, n, r, t, v): self.store[n] = v
            def QueryValueEx(self, k, n): return (self.store[n], 4)
        r = Reg()
        t = self.tools(registry=r)
        self.assertIn("dark mode", t["pc_do"]("theme", "dark"))
        self.assertEqual(r.store["AppsUseLightTheme"], 0)
        self.assertIn("light mode", t["pc_do"]("theme", "light"))
        self.assertEqual(r.store["SystemUsesLightTheme"], 1)

    def test_screenshot_checked(self):
        saved = []
        old = core.HOME
        core.HOME = Path(tempfile.mkdtemp())
        try:
            t = self.tools(grab=lambda f: (saved.append(f), f.write_bytes(b"png" * 400))[0])
            out = t["pc_do"]("screenshot")
            self.assertIn("checked", out)
            self.assertTrue(saved[0].is_file())
            t = self.tools(grab=lambda f: None)
            self.assertTrue(t["pc_do"]("screenshot").startswith("NOT CONFIRMED"))
        finally:
            core.HOME = old

    def test_window_this_skips_avengers_and_shell(self):
        t = self.tools()
        out = t["window_do"]("minimize", "")
        self.assertEqual(self.shown, [(3, 6)])          # the GitHub/Chrome window, not AVENGERS (1) and not Search (2)
        self.assertIn("checked", out)

    def test_window_named_and_protected(self):
        t = self.tools()
        self.assertIn("checked", t["window_do"]("maximize", "notepad"))
        self.assertEqual(self.shown[-1], (4, 3))
        self.assertTrue(t["window_do"]("minimize", "avengers").startswith("BLOCKED"))
        self.assertTrue(t["window_do"]("minimize", "spotify").startswith("ERROR"))
        self.assertEqual([s for s in self.shown if s[0] == 1], [])

    def test_window_not_confirmed_when_state_does_not_change(self):
        t = self.tools(state=lambda h: "normal")
        self.assertTrue(t["window_do"]("minimize", "notepad").startswith("NOT CONFIRMED"))

    def test_snap_and_focus(self):
        t = self.tools()
        t["window_do"]("snap_right", "notepad")
        self.assertEqual(self.moved[-1], (4, 960, 0, 960, 1040))
        t["window_do"]("snap_left", "notepad")
        self.assertEqual(self.moved[-1], (4, 0, 0, 960, 1040))
        self.assertIn("checked", t["window_do"]("focus", "notepad"))
        t = self.tools(front=lambda h: False)
        out = t["window_do"]("focus", "notepad")
        self.assertTrue(out.startswith("NOT CONFIRMED") and "pressed nothing" in out)

    def test_power_always_asks_and_obeys_stop(self):
        t = self.tools()
        self.answer = False
        self.assertTrue(t["power_do"]("shutdown").startswith("DENIED"))
        self.assertEqual(self.cmds, [])
        self.answer = True
        self.assertIn("30 seconds", t["power_do"]("shutdown"))
        self.assertEqual(self.cmds[-1], ["shutdown", "/s", "/t", "30"])
        self.stop = True
        self.cmds.clear()
        self.assertTrue(t["power_do"]("restart").startswith("BLOCKED"))
        self.assertEqual(self.cmds, [])
        self.stop = False
        self.assertIn("Cancelled", t["power_do"]("cancel"))
        self.assertEqual(self.cmds[-1], ["shutdown", "/a"])
        self.assertTrue(t["power_do"]("format").startswith("ERROR"))

    def test_kill_protects_and_asks(self):
        t = self.tools()
        for n in ("explorer", "python", "ollama", "svchost.exe"):
            self.assertTrue(t["process_kill"](n).startswith("BLOCKED"), n)
        self.assertIn("close chrome", t["process_kill"]("chrome"))
        self.assertTrue(t["process_kill"]("calc; del x").startswith("ERROR"))
        self.assertEqual(self.cmds, [])
        self.answer = False
        self.assertTrue(t["process_kill"]("notepad").startswith("DENIED"))
        self.answer = True
        t = self.tools(cmd=lambda a, *x, **k: (self.cmds.append(a), "SUCCESS: The process notepad.exe was terminated." if a[0] == "taskkill" else "INFO: No tasks are running which match the specified criteria.")[1])
        self.assertIn("Ended notepad", t["process_kill"]("notepad"))
        t = self.tools(cmd=lambda a, *x, **k: (self.cmds.append(a), "SUCCESS" if a[0] == "taskkill" else "notepad.exe 4242 Console")[1])
        self.assertTrue(t["process_kill"]("notepad").startswith("NOT CONFIRMED"))

    def test_empty_recycle_bin_asks(self):
        t = self.tools()
        self.answer = False
        self.assertTrue(t["pc_do"]("empty_recycle_bin").startswith("DENIED"))
        self.assertEqual(self.ps, [])

    def test_info(self):
        t = self.tools()
        self.ps_out = "192.168.1.5"
        self.assertIn("192.168.1.5", t["pc_info"]("ip"))
        self.cmd_out = "    SSID                   : HomeNet\n    BSSID : aa"
        self.assertIn("HomeNet", t["pc_info"]("wifi"))
        self.assertEqual(t["pc_info"]("open_apps"), "Open windows: Good evening, vamsitulugu! - GitHub - Go; notes.txt - Notepad")

    def test_installed(self):
        for n in sh.SPEC:
            self.assertIn(n, core.TOOLS)
        self.assertIn("pc", core.BRAIN_GROUPS)
        self.assertIn("pc_do", core.SPECIALISTS["HULK"]["tools"])
        self.assertTrue(core.fast_command("lock my laptop"))
        self.assertEqual(core.fast_command("turn off bluetooth")[0][1], "pc_do")
        self.assertEqual(core.fast_command("minimize all windows")[0][1], "ui_hotkey")   # the older rule still owns this one


class Messaging(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self._d, core.DATA_DIR = core.DATA_DIR, self.tmp
        self._hook = core.CONFIRM_HOOK
        core.CONFIRM_HOOK = lambda m: True
        self.opened = []
        msg.LAST["phone"] = ""
        f = msg.make_tools(core, opener=lambda u: self.opened.append(u), press_enter=lambda: None, foreground=lambda: "WhatsApp - Google Chrome",
                           wait=lambda s: None, check_left=lambda m: False)
        self.contact_add, self.send = f[0], f[3]

    def tearDown(self):
        core.DATA_DIR, core.CONFIRM_HOOK = self._d, self._hook

    def test_phrases_from_the_screenshots(self):
        self.assertEqual(msg.message_fast("In WhatsApp send hi for this number.")[2], {"to": "this number", "message": "hi"})
        self.assertEqual(msg.message_fast("Send high messages for this number.")[2], {"to": "this", "message": "hi"})
        self.assertEqual(msg.message_fast("in whatsapp send high")[2]["message"], "hi")
        self.assertEqual(msg.message_fast("send hello to 7077745442")[2], {"to": "7077745442", "message": "hello"})

    def test_this_number_means_the_last_one(self):
        self.assertIn("Which number", self.send("this number", "hi"))
        self.contact_add("me", "7077745442")
        self.assertIn("Sent your WhatsApp message", self.send("this number", "high"))
        self.assertIn("text=hi", self.opened[-1])
        self.assertIn("917077745442", self.opened[-1])
        self.send("the same number", "hello again")
        self.assertIn("917077745442", self.opened[-1])

    def test_real_sentences_are_not_changed(self):
        self.assertEqual(msg.fix_greeting("are you high"), "are you high")
        self.assertEqual(msg.fix_greeting("buy milk"), "buy milk")
        self.assertEqual(msg.fix_greeting("hi"), "hi")


class Refusal(unittest.TestCase):
    def test_place_first_sentences_are_jobs(self):
        for t in ("In WhatsApp send hi for this number", "on youtube play believer", "using chrome open github", "send hi to amma"):
            self.assertTrue(core.wants_action(t), t)
        for t in ("in what such sense", "in my opinion python is great", "what is the capital of france", "hello"):
            self.assertFalse(core.wants_action(t), t)


if __name__ == "__main__":
    unittest.main()
