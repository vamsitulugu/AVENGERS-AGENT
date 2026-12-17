"""Phase 7 tests: hands (apps, keys, media, screen) and autonomy sessions.
Windows-only parts (uiautomation, pyautogui, Start menu) are replaced by fakes, so this runs anywhere.
Run:  python -m unittest tests.test_hands_p7 -v"""
import re
import time
import unittest
from unittest import mock

from tests.test_computer_service import HAVE_API, TOKEN, fresh_env

if HAVE_API:
    from fastapi.testclient import TestClient

from computer_service import actions, apps, policy, screen, ui

APPS = [{"name": "WhatsApp", "id": "5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App"},
        {"name": "Spotify", "id": "SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify"},
        {"name": "Visual Studio Code", "id": "C:\\Code\\Code.exe"},
        {"name": "Visual Studio 2022", "id": "C:\\VS\\devenv.exe"},
        {"name": "Notepad++", "id": "C:\\Program Files\\Notepad++\\notepad++.exe"},
        {"name": "Windows PowerShell", "id": "{1AC1}\\WindowsPowerShell\\v1.0\\powershell.exe"},
        {"name": "Microsoft Word", "id": "C:\\Office\\WINWORD.EXE"},
        {"name": "Microsoft Excel", "id": "C:\\Office\\EXCEL.EXE"}]


class FakePag:
    def __init__(self):
        self.calls = []

    def write(self, t, interval=0): self.calls.append(("write", t))
    def hotkey(self, *k): self.calls.append(("hotkey", k))
    def press(self, k): self.calls.append(("press", k))
    def scroll(self, n): self.calls.append(("scroll", n))
    def moveTo(self, x, y): self.calls.append(("move", x, y))


class FakeClip:
    v = "before"
    def get(self): return FakeClip.v
    def set(self, t): FakeClip.v = t


class Keys(unittest.TestCase):
    def test_spoken_and_written_forms_normalise(self):
        cases = {"ctrl+s": "ctrl+s", "Control S": "ctrl+s", "control shift s": "ctrl+shift+s", "windows d": "win+d",
                 "escape": "esc", "Return": "enter", "page down": "pagedown", "up arrow": "up", "alt tab": "alt+tab",
                 "shift ctrl alt f5": "ctrl+alt+shift+f5", "F12": "f12", "ctrl plus c": "ctrl+c"}
        for said, want in cases.items():
            self.assertEqual(policy.normalise_keys(said), want, said)

    def test_garbage_is_not_a_combination(self):
        for bad in ("", "ctrl", "ctrl+alt", "s t", "the power button", "ctrl+s+d", "f13", "ctrl ctrl s", "a b c d e"):
            self.assertIsNone(policy.normalise_keys(bad), bad)

    def test_decide_blocks_run_dialog_and_friends_for_ever(self):
        for combo in ("win+r", "windows r", "win+x", "ctrl+alt+delete", "ctrl+shift+esc", "control shift escape"):
            self.assertEqual(policy.decide(policy.UI_INPUT, "ui_hotkey", {"keys": combo})[0], "never", combo)
        self.assertEqual(policy.decide(policy.UI_INPUT, "ui_hotkey", {"keys": "nonsense"})[0], "never")
        self.assertEqual(policy.decide(policy.UI_INPUT, "ui_hotkey", {"keys": "ctrl+s"})[0], "approval")
        self.assertEqual(policy.decide(policy.UI_INPUT, "ui_hotkey", {"keys": "win+d"})[0], "approval")

    def test_media_keys_run_at_once_and_unknown_ones_never(self):
        self.assertEqual(policy.decide(policy.MEDIA, "media_key", {"key": "volumeup"})[0], "auto")
        self.assertEqual(policy.decide(policy.MEDIA, "media_key", {"key": "launchapp1"})[0], "never")

    def test_risky_combos_carry_a_warning(self):
        self.assertTrue(policy.risk_tags("ui_hotkey", {"keys": "ctrl+w"}))
        self.assertTrue(policy.risk_tags("ui_hotkey", {"keys": "alt+f4"}))
        self.assertFalse(policy.risk_tags("ui_hotkey", {"keys": "ctrl+s"}))


class Windows(unittest.TestCase):
    def test_shell_and_admin_windows_are_blocked(self):
        for t in ("Windows PowerShell", "Administrator: Windows PowerShell", "PowerShell 7 (x64)", "Command Prompt",
                  "C:\\WINDOWS\\system32\\cmd.exe", "Windows Terminal", "Ubuntu", "Git Bash", "Registry Editor",
                  "Task Manager", "Run", "Services (Local)", "Services", "Windows Security"):
            self.assertTrue(policy.window_blocked(t), t)

    def test_normal_windows_are_not(self):
        for t in ("Spotify", "Untitled - Notepad", "Inbox - Gmail - Google Chrome", "Running shoes - Google Chrome",
                  "Customer services - Google Chrome", "WhatsApp", "Calculator", ""):
            self.assertFalse(policy.window_blocked(t), t)


class Apps(unittest.TestCase):
    def test_parse_start_apps_dedupes_and_sorts(self):
        raw = '[{"Name":"b app","AppID":"2"},{"Name":"A app","AppID":"1"},{"Name":"A app","AppID":"1"},{"Name":"","AppID":"3"}]'
        self.assertEqual([a["name"] for a in apps.parse_start_apps(raw)], ["A app", "b app"])
        self.assertEqual(apps.parse_start_apps("not json"), [])
        self.assertEqual(len(apps.parse_start_apps('{"Name":"Solo","AppID":"x"}')), 1)

    def test_exact_prefix_and_alias(self):
        self.assertEqual(apps.resolve("whatsapp", APPS)[0]["name"], "WhatsApp")
        self.assertEqual(apps.resolve("visual studio code", APPS)[0]["name"], "Visual Studio Code")
        self.assertEqual(apps.resolve("vs code", APPS)[0]["name"], "Visual Studio Code")
        self.assertEqual(apps.resolve("word", APPS)[0]["name"], "Microsoft Word")

    def test_a_tie_is_not_guessed(self):
        best, close = apps.resolve("visual studio", APPS)
        self.assertIsNone(best)
        self.assertIn("Visual Studio Code", close)

    def test_unknown_app(self):
        self.assertIsNone(apps.resolve("zzzzqq", APPS)[0])

    def test_system_tools_are_not_launched(self):
        started = []
        with self.assertRaises(ui.ActionError) as cm:
            apps.open_by_name("powershell", APPS, started.append)
        self.assertIn("system tool", str(cm.exception))
        self.assertEqual(started, [])

    def test_launch_happens_once_for_a_clear_match(self):
        started = []
        apps.open_by_name("spotify", APPS, started.append)
        self.assertEqual([a["name"] for a in started], ["Spotify"])


class Typing(unittest.TestCase):
    def setUp(self):
        self.title = mock.patch.object(ui, "foreground_title", lambda: "Untitled - Notepad")
        self.title.start()
        FakeClip.v = "before"

    def tearDown(self):
        self.title.stop()

    def test_ascii_is_typed_key_by_key(self):
        p = FakePag()
        r = ui.ui_type("hello", pag=p)
        self.assertEqual((r["how"], p.calls), ("typed", [("write", "hello")]))

    def test_telugu_is_pasted_and_clipboard_restored(self):
        p = FakePag()
        r = ui.ui_type("నమస్తే", pag=p, clip=FakeClip())
        self.assertEqual(r["how"], "pasted")
        self.assertEqual(p.calls, [("hotkey", ("ctrl", "v"))])
        self.assertEqual(FakeClip.v, "before")

    def test_nothing_or_too_much_is_refused(self):
        with self.assertRaises(ui.ActionError):
            ui.ui_type("   ", pag=FakePag())
        with self.assertRaises(ui.ActionError):
            ui.ui_type("x" * 2001, pag=FakePag())

    def test_nothing_is_typed_into_a_shell(self):
        with mock.patch.object(ui, "foreground_title", lambda: "Administrator: Windows PowerShell"):
            p = FakePag()
            with self.assertRaises(ui.ActionError):
                ui.ui_type("del everything", pag=p)
            with self.assertRaises(ui.ActionError):
                ui.ui_scroll("down", pag=p)
            self.assertEqual(p.calls, [])

    def test_scroll_and_media(self):
        p = FakePag()
        self.assertEqual(ui.ui_scroll("down", 3, pag=p)["notches"], 3)
        self.assertIn(("scroll", -360), p.calls)
        p = FakePag()
        ui.ui_scroll("top", pag=p)
        self.assertIn(("hotkey", ("ctrl", "home")), p.calls)
        with self.assertRaises(ui.ActionError):
            ui.ui_scroll("sideways", pag=FakePag())
        p = FakePag()
        ui.media_key("nexttrack", pag=p)
        self.assertEqual(p.calls, [("press", "nexttrack")])
        with self.assertRaises(ui.ActionError):
            ui.media_key("launchapp1", pag=FakePag())


class Screen(unittest.TestCase):
    class R:
        def __init__(self, code=200, text="A Notepad window is open."):
            self.status_code, self._t = code, text
        def json(self): return {"message": {"content": self._t}}

    def test_answer_comes_back_and_prompt_marks_screen_text_as_data(self):
        seen = {}
        def post(url, json=None, timeout=0):
            seen.update(json)
            return self.R()
        self.assertEqual(screen.ask_vision(b"png", "what is open?", post=post), "A Notepad window is open.")
        self.assertIn("DATA", seen["messages"][0]["content"])
        self.assertEqual(seen["stream"], False)
        self.assertTrue(seen["messages"][1]["images"])

    def test_missing_model_and_dead_ollama_give_clear_errors(self):
        with self.assertRaises(ui.ActionError) as cm:
            screen.ask_vision(b"x", post=lambda *a, **k: self.R(404))
        self.assertIn("ollama pull", str(cm.exception))
        def boom(*a, **k): raise ConnectionError()
        with self.assertRaises(ui.ActionError) as cm:
            screen.ask_vision(b"x", post=boom)
        self.assertIn("Is it running", str(cm.exception))
        with self.assertRaises(ui.ActionError):
            screen.ask_vision(b"x", post=lambda *a, **k: self.R(200, "  "))


@unittest.skipUnless(HAVE_API, "needs fastapi + httpx")
class Autonomy(unittest.TestCase):
    def setUp(self):
        fresh_env()
        from computer_service.engine import Engine
        self.e = Engine()
        self.title = mock.patch.object(ui, "foreground_title", lambda: "Untitled - Notepad")
        self.title.start()
        self.pag = FakePag()
        self.p = mock.patch.object(ui, "_pag", lambda: self.pag)
        self.p.start()

    def tearDown(self):
        self.title.stop()
        self.p.stop()

    def test_without_a_session_input_waits_for_approval(self):
        r = self.e.submit("ui_hotkey", {"keys": "ctrl+s"}, agent="HULK")
        self.assertEqual(r["status"], "approval_required")
        self.assertEqual(self.pag.calls, [])

    def test_session_lets_low_risk_input_run_and_audits_it(self):
        g = self.e.grant(["ui_hotkey", "ui_type"], 5, by="test")
        self.assertTrue(g["ok"])
        r = self.e.submit("ui_hotkey", {"keys": "ctrl+s"}, agent="HULK")
        self.assertEqual(r["status"], "completed")
        self.assertIn(("hotkey", ("ctrl", "s")), self.pag.calls)
        self.assertTrue(any(str(x.get("by", "")).startswith("session:") for x in self.e.audit_tail(20)))

    def test_session_never_covers_shell_files_or_the_never_list(self):
        self.e.grant(None, 5, by="test")
        self.assertEqual(self.e.submit("terminal_run", {"command": "echo hi"})["status"], "approval_required")
        self.assertEqual(self.e.submit("fs_write", {"path": "~/x.txt", "content": "a"})["status"], "approval_required")
        self.assertEqual(self.e.submit("ui_hotkey", {"keys": "win+r"})["status"], "blocked")
        self.assertEqual(self.e.submit("ui_hotkey", {"keys": "ctrl+alt+delete"})["status"], "blocked")

    def test_risky_keys_still_ask_inside_a_session(self):
        self.e.grant(None, 5)
        self.assertEqual(self.e.submit("ui_hotkey", {"keys": "ctrl+w"})["status"], "approval_required")

    def test_session_does_not_reach_a_blocked_window(self):
        self.e.grant(None, 5)
        with mock.patch.object(ui, "foreground_title", lambda: "Windows PowerShell"):
            r = self.e.submit("ui_type", {"text": "rm -rf"})
        self.assertEqual(r["status"], "failed")
        self.assertEqual(self.pag.calls, [])

    def test_expiry_revoke_and_emergency_stop_end_it(self):
        self.e.grant(["ui_hotkey"], 1)
        self.assertEqual(len(self.e.list_grants()), 1)
        for g in self.e.grants.values():
            g["until"] = time.time() - 1
        self.assertEqual(self.e.submit("ui_hotkey", {"keys": "ctrl+s"})["status"], "approval_required")
        self.e.grant(["ui_hotkey"], 5)
        self.e.revoke()
        self.assertEqual(self.e.list_grants(), [])
        self.e.grant(["ui_hotkey"], 5)
        self.e.stop()
        self.assertEqual(self.e.list_grants(), [])
        self.assertFalse(self.e.grant(["ui_hotkey"], 5)["ok"])   # no new session while stopped

    def test_length_is_capped_and_scope_is_checked(self):
        self.assertEqual(self.e.grant(["ui_hotkey"], 9999)["minutes"], 60)
        self.assertFalse(self.e.grant(["terminal_run"], 5)["ok"])

    def test_http_routes(self):
        from computer_service.server import create_app
        c = TestClient(create_app(token=TOKEN))
        h = {"X-Avengers-Token": TOKEN}
        self.assertEqual(c.get("/v1/grants").status_code, 401)
        r = c.post("/v1/grants", json={"minutes": 3, "scope": ["ui_hotkey"]}, headers=h).json()
        self.assertTrue(r["ok"])
        self.assertEqual(len(c.get("/v1/grants", headers=h).json()), 1)
        self.assertEqual(c.delete("/v1/grants", headers=h).json()["revoked"], 1)
        self.assertEqual(c.get("/v1/state", headers=h).json().keys(), {"stopped", "pending", "running"})


class WebFallback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import avengers_core as core
        cls.core = core

    def run_open(self, name, service_reply="ERROR: no installed app matches 'x'"):
        opened, svc = [], []
        with mock.patch("computer_service.core_tools.invoke", lambda c, n, a: svc.append((n, a)) or service_reply), \
                mock.patch.object(self.core, "open_url", lambda u: opened.append(u) or f"Opened {u} in the browser."):
            out = self.core.open_app(name)
        return out, opened, svc

    def test_not_installed_falls_back_to_the_website(self):
        out, opened, svc = self.run_open("whatsapp")
        self.assertEqual(opened, ["https://web.whatsapp.com"])
        self.assertIn("Opened Whatsapp in your browser", out)
        self.assertEqual(len(svc), 1)   # the real app is always tried first

    def test_installed_app_wins_over_the_website(self):
        out, opened, svc = self.run_open("whatsapp", service_reply="Opened WhatsApp.")
        self.assertEqual((out, opened), ("Opened WhatsApp.", []))

    def test_web_words_and_mishearing_open_the_site_directly(self):
        for said in ("whatsapp browser", "whatsapp web", "whatsappin browser"):
            out, opened, svc = self.run_open(said)
            self.assertEqual(opened, ["https://web.whatsapp.com"], said)
            self.assertEqual(svc, [], said)

    def test_plain_browser_opens_the_default_browser_not_a_guess(self):
        out, opened, svc = self.run_open("browser")
        self.assertEqual((len(opened), svc), (1, []))

    def test_ambiguous_apps_are_not_turned_into_websites(self):
        out, opened, svc = self.run_open("visual studio", service_reply="ERROR: more than one app matches: A, B. Say which one.")
        self.assertEqual(opened, [])
        self.assertIn("more than one", out)

    def test_cut_off_screen_text_loses_the_half_sentence(self):
        t = "The window shows a chat box with several messages on it. The system is online with an understanding status shown at th"
        self.assertEqual(screen._whole_sentences(t), "The window shows a chat box with several messages on it.")
        self.assertEqual(screen._whole_sentences("Short."), "Short.")


class Registry(unittest.TestCase):
    def test_new_actions_exist_with_the_right_class(self):
        for name, klass in (("app_open", policy.LAUNCH), ("app_list", policy.READ), ("ui_hotkey", policy.UI_INPUT),
                            ("ui_type", policy.UI_INPUT), ("media_key", policy.MEDIA), ("screen_look", policy.READ)):
            self.assertEqual(actions.REGISTRY[name].klass, klass, name)


class VoiceRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import avengers_core as core
        cls.core = core

    def rule(self, text):
        return self.core.fast_command(text)

    def test_hands_phrases(self):
        # Phase 63 (voice edit) now answers "save this", "new tab" and "scroll to the bottom" with edit_do, which checks the target window first
        cases = {"press control shift s": ("ui_hotkey", {"keys": "ctrl+shift+s"}),
                 "scroll down 8 times": ("ui_scroll", {"direction": "down", "amount": 8}),
                 "pause the music": ("media_key", {"key": "playpause", "times": 1}),
                 "volume up": ("media_key", {"key": "volumeup", "times": 5}),
                 "look at my screen": ("screen_look", {"question": ""}),
                 "take over for 20 minutes": ("autonomy_start", {"minutes": 20}), "stop autonomy": ("autonomy_stop", {})}
        for said, (tool, args) in cases.items():
            self.assertEqual(self.rule(said), [("HULK", tool, args)], said)
        for said, action in {"save this": "save", "new tab": "new_tab", "scroll to the bottom": "scroll_bottom"}.items():
            self.assertEqual(self.rule(said), [("IRON_MAN", "edit_do", {"action": action})], said)

    def test_any_installed_app_can_be_opened(self):
        self.assertEqual(self.rule("open whatsapp"), [("HULK", "open_app", {"name": "whatsapp"})])
        self.assertEqual(self.rule("launch visual studio code"), [("HULK", "open_app", {"name": "visual studio code"})])

    def test_files_folders_and_links_are_not_apps(self):
        for t in ("open my downloads folder", "open the file report.pdf", "open https://example.com", "open the link"):
            c = self.rule(t)
            self.assertFalse(c and c[0][1] == "open_app" and not re.search(r"notepad", t), t)

    def test_old_commands_still_work(self):
        self.assertEqual(self.rule("open notepad"), [("HULK", "open_app", {"name": "notepad"})])
        self.assertEqual(self.rule("what time is it"), [("SPIDER_MAN", "get_time", {})])

    def test_garbage_key_phrase_is_refused_not_guessed(self):
        # "... button" means the on-screen button with that name (Phase 70b): it is clicked by name, never turned into a key press
        self.assertEqual(self.rule("press the power button"), [("IRON_MAN", "click_named", {"name": "power", "kind": "button"})])

    def test_model_can_never_call_rule_only_tools(self):
        visible = {t for sp in self.core.SPECIALISTS.values() for t in sp["tools"]}
        self.assertFalse(visible & self.core.RULE_ONLY_TOOLS)
        out, ok = self.core.execute_tool("HULK", "ui_hotkey", {"keys": "ctrl+s"})
        self.assertFalse(ok)
        self.assertIn("not available", out)
        with mock.patch.dict(self.core.TOOLS, {"ui_hotkey": (lambda **k: "Pressed ctrl+s.", {})}):
            out, ok = self.core.execute_tool("HULK", "ui_hotkey", {"keys": "ctrl+s"}, rule=True)
        self.assertTrue(ok)


if __name__ == "__main__":
    unittest.main()
