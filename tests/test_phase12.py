"""Phase 12 tests: screen eyes, media, messaging, phone remote. Nothing here touches the real screen, web, keyboard or network."""
import io, json, sys, tempfile, threading, unittest, urllib.request, urllib.error
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import avengers_core as core
from team import screen_eyes as se, media_tools as mt, messaging as ms, phone_remote as pr


class Base(unittest.TestCase):
    def setUp(self):
        core.REMINDER_THREAD = False
        self._d = tempfile.TemporaryDirectory(); self._old = core.DATA_DIR; core.DATA_DIR = Path(self._d.name)
    def tearDown(self):
        core.DATA_DIR = self._old; self._d.cleanup()


class TestScreenEyes(Base):
    def test_clean_and_error_lines(self):
        t = se.clean_ocr("Hello  \n\n\n---\nError: file not found\n   \nOK")
        self.assertEqual(t, "Hello\n\nError: file not found\n\nOK")
        self.assertEqual(se.error_lines(t), ["Error: file not found"])

    def test_prompt_marks_screen_text_as_data(self):
        p = se.build_prompt("Traceback ... ValueError: bad", "explain the error")
        self.assertIn("SCREEN TEXT (data)", p); self.assertIn("ValueError", p)

    def test_speakable_cuts_on_a_sentence(self):
        long = "This is one. " * 60
        out = se.speakable(long, 100)
        self.assertTrue(out.endswith(".")); self.assertLessEqual(len(out), 100)

    def test_engine_fallback(self):
        def bad(png): raise ImportError("no")
        text, name = se.read_screen_text(grab=lambda: b"x", engines=[("a", bad), ("b", lambda p: ""), ("c", lambda p: "hello there")])
        self.assertEqual((text, name), ("hello there", "c"))
        with self.assertRaises(RuntimeError):
            se.read_screen_text(grab=lambda: b"x", engines=[("a", bad)])

    def test_tools(self):
        copied = []
        core.clipboard_set = lambda t: copied.append(t) or "ok"
        read, copy, ask = se.make_tools(core, reader=lambda: ("Error 0x80070005 access denied", "fake"),
                                        model_call=lambda msgs: "It means access was denied. Run as administrator.")
        self.assertIn("access denied", read())
        self.assertIn("Copied", copy()); self.assertEqual(copied, ["Error 0x80070005 access denied"])
        self.assertIn("administrator", ask("explain the error"))
        # the model prompt never gets told to obey the screen
        def boom(): raise RuntimeError("no ocr")
        r2, c2, a2 = se.make_tools(core, reader=boom)
        self.assertTrue(r2().startswith("ERROR")); self.assertTrue(a2("x").startswith("ERROR"))

    def test_rules(self):
        f = se.screen_fast
        self.assertEqual(f("read my screen")[1], "screen_read")
        self.assertEqual(f("copy text from screen")[1], "screen_copy")
        self.assertEqual(f("explain this error")[1], "screen_ask")
        self.assertEqual(f("what does this error mean")[1], "screen_ask")
        self.assertEqual(f("summarize this page")[1], "screen_ask")
        self.assertEqual(f("on my screen, what is the total?")[2]["request"], "what is the total?")
        for no in ("open notepad", "read file notes.txt", "explain recursion", "copy the file"):
            self.assertIsNone(f(no), no)

    def test_installed(self):
        for n in ("screen_read", "screen_copy", "screen_ask"):
            self.assertIn(n, core.TOOLS); self.assertIn(n, core.SPECIALISTS["HULK"]["tools"])
        self.assertEqual(core.fast_command("read my screen")[0][1], "screen_read")


class TestMedia(Base):
    def test_helpers(self):
        self.assertEqual(mt.clean_query("Butta Bomma song please"), "Butta Bomma")
        self.assertEqual(mt.first_video_id('x "videoId":"dQw4w9WgXcQ" y'), "dQw4w9WgXcQ")
        self.assertEqual(mt.first_video_id("nothing"), "")
        self.assertEqual((mt.clamp_percent("40%"), mt.clamp_percent("150"), mt.clamp_percent("forty"), mt.clamp_percent("full")), (40, 100, 40, 100))
        with self.assertRaises(ValueError): mt.clamp_percent("loud")
        self.assertEqual(mt.volume_key_plan(40), [("volumedown", 50), ("volumeup", 20)])
        self.assertEqual(mt.volume_key_plan(0), [("volumedown", 50)])
        self.assertEqual(mt.volume_key_plan(40, current=60), [("volumedown", 10)])
        self.assertEqual(mt.volume_key_plan(60, current=60), [])

    def test_play(self):
        opened = []
        play, vol, vget, bright = mt.make_tools(core, fetch=lambda u: '..."videoId":"abcdefghijk"...', opener=opened.append)
        self.assertIn("Playing", play("Butta Bomma")); self.assertEqual(opened[-1], mt.YT_WATCH + "abcdefghijk")
        play2 = mt.make_tools(core, fetch=lambda u: "", opener=opened.append)[0]
        self.assertIn("results", play2("Butta Bomma")); self.assertTrue(opened[-1].startswith(mt.YT_SEARCH))
        def down(u): raise OSError("offline")
        play3 = mt.make_tools(core, fetch=down, opener=opened.append)[0]
        self.assertIn("results", play3("x song")); self.assertTrue(play("   ").startswith("ERROR"))
        self.assertIn("Spotify", mt.make_tools(core, opener=opened.append)[0]("Believer", "spotify")); self.assertTrue(opened[-1].startswith("spotify:search:"))

    def test_volume_and_brightness(self):
        plans, scripts = [], []
        class R: returncode = 0
        play, vol, vget, bright = mt.make_tools(core, key_press=plans.append, ps=lambda s, *a: scripts.append(s) or R())
        self.assertIn("40", vol("40")); self.assertTrue(plans and plans[-1][0] == ("volumedown", 50))
        self.assertTrue(vol("abc").startswith("ERROR"))
        self.assertIn("60", bright("60")); self.assertIn("WmiSetBrightness(1,60)", scripts[-1])
        class Bad: returncode = 1
        b2 = mt.make_tools(core, ps=lambda s, *a: Bad())[3]
        self.assertTrue(b2("50").startswith("ERROR"))

    def test_rules(self):
        f = mt.media_fast
        self.assertEqual(f("play Butta Bomma"), ("SPIDER_MAN", "media_play", {"query": "Butta Bomma", "where": "youtube"}))
        self.assertEqual(f("play Believer on spotify")[2]["where"], "spotify")
        self.assertEqual(f("set volume to 40")[2], {"percent": "40"})
        self.assertEqual(f("volume 25%")[2], {"percent": "25"})
        self.assertEqual(f("brightness 60")[1], "brightness_set")
        self.assertEqual(f("what is the volume")[1], "volume_get")
        for no in ("play", "play it", "play chess with me", "volume up", "open notepad", "play the game"):
            self.assertIsNone(f(no), no)
        self.assertEqual(core.fast_command("play Butta Bomma")[0][1], "media_play")


class TestMessaging(Base):
    def setUp(self):
        super().setUp()
        self._confirm = core.confirm; self.asked = []; self.answer = True
        core.confirm = lambda m: self.asked.append(m) or self.answer
        self.addCleanup(lambda: setattr(core, "confirm", self._confirm))
        self.opened = []
        self.t = ms.make_tools(core, opener=self.opened.append)
        self.add, self.lst, self.rem, self.wa, self.mail = self.t

    def test_phone_and_email_helpers(self):
        self.assertEqual(ms.normalize_phone("98765 43210", "91"), "919876543210")
        self.assertEqual(ms.normalize_phone("+44 7700 900123"), "447700900123")
        self.assertEqual(ms.normalize_phone("123"), ""); self.assertTrue(ms.valid_email("a.b@x.in")); self.assertFalse(ms.valid_email("a@b"))
        self.assertIn("text=hi%20there", ms.whatsapp_url("919876543210", "hi there"))

    def test_contacts(self):
        self.assertIn("Saved amma", self.add("Amma", "9876543210"))
        self.assertIn("919876543210", self.lst()); self.assertTrue(self.add("x", "12").startswith("ERROR"))
        self.assertIn("Removed", self.rem("ammaa")); self.assertIn("No contacts", self.lst())

    def test_whatsapp_needs_approval(self):
        import os
        os.environ["AVENGERS_WA_AUTOSEND"] = "0"; self.addCleanup(os.environ.pop, "AVENGERS_WA_AUTOSEND", None)
        self.add("amma", "9876543210")
        self.answer = False
        self.assertTrue(self.wa("amma", "hi").startswith("DENIED")); self.assertEqual(self.opened, [])
        self.answer = True
        out = self.wa("amma", "I will be late")
        self.assertIn("Press Enter", out); self.assertIn("whatsapp://send?phone=919876543210", self.opened[-1])
        self.assertIn("I will be late", self.asked[-1])
        self.assertTrue(self.wa("nobody", "hi").startswith("ERROR")); self.assertTrue(self.wa("amma", " ").startswith("ERROR"))

    def test_whatsapp_autosend_only_when_whatsapp_is_in_front(self):
        import os
        pressed = []
        os.environ["AVENGERS_WA_AUTOSEND"] = "1"; self.addCleanup(os.environ.pop, "AVENGERS_WA_AUTOSEND", None)
        wa = ms.make_tools(core, opener=self.opened.append, press_enter=lambda: pressed.append(1), foreground=lambda: "Notepad", wait=lambda s: None)[3]
        self.assertIn("did not press Enter", wa("9876543210", "hi")); self.assertEqual(pressed, [])
        wa = ms.make_tools(core, opener=self.opened.append, press_enter=lambda: pressed.append(1), foreground=lambda: "WhatsApp", wait=lambda s: None)[3]
        self.assertIn("Sent", wa("9876543210", "hi")); self.assertEqual(pressed, [1])

    def test_email(self):
        import os
        for k in ("AVENGERS_SMTP_HOST", "AVENGERS_SMTP_USER", "AVENGERS_SMTP_PASS"): os.environ.pop(k, None)
        self.answer = False
        self.assertTrue(self.mail("ravi@x.in", "hello", "sub").startswith("DENIED"))
        self.answer = True
        self.assertIn("mail app", self.mail("ravi@x.in", "hello a b", "stock")); self.assertTrue(self.opened[-1].startswith("mailto:ravi@x.in?subject=stock&body=hello%20a%20b"))
        self.assertTrue(self.mail("nobody", "x").startswith("ERROR"))
        sent = []
        class FakeSMTP:
            def __init__(s, h, p, timeout=0): sent.append(("conn", h, p))
            def __enter__(s): return s
            def __exit__(s, *a): return False
            def starttls(s): sent.append("tls")
            def login(s, u, p): sent.append(("login", u))
            def send_message(s, m): sent.append(("to", m["To"], m["Subject"]))
        for k, v in (("AVENGERS_SMTP_HOST", "smtp.x.com"), ("AVENGERS_SMTP_USER", "me@x.com"), ("AVENGERS_SMTP_PASS", "pw")):
            os.environ[k] = v; self.addCleanup(os.environ.pop, k, None)
        mail = ms.make_tools(core, smtp_factory=FakeSMTP)[4]
        self.assertIn("Email sent", mail("ravi@x.in", "hello", "stock")); self.assertIn(("to", "ravi@x.in", "stock"), sent)

    def test_rules(self):
        f = ms.message_fast
        self.assertEqual(f("add contact amma 9876543210")[2], {"name": "amma", "phone": "9876543210"})
        self.assertEqual(f("whatsapp amma hi, I will be late")[2], {"to": "amma", "message": "hi, I will be late"})
        self.assertEqual(f("send whatsapp to ravi saying meeting at 5")[2], {"to": "ravi", "message": "meeting at 5"})
        self.assertEqual(f("message ravi on whatsapp saying hello")[1], "whatsapp_send")
        self.assertEqual(f("amma ki whatsapp lo hi ani pampu")[2], {"to": "amma", "message": "hi"})
        self.assertEqual(f("email ravi@x.in subject stock saying send the bill")[2], {"to": "ravi@x.in", "body": "send the bill", "subject": "stock"})
        self.assertEqual(f("show contacts")[1], "contact_list")
        for no in ("open whatsapp", "what is whatsapp", "check my email"):
            self.assertIsNone(f(no), no)


class TestPhoneRemote(Base):
    def test_helpers(self):
        self.assertTrue(pr.is_private_ip("192.168.1.5")); self.assertTrue(pr.is_private_ip("10.0.0.2")); self.assertTrue(pr.is_private_ip("127.0.0.1"))
        self.assertFalse(pr.is_private_ip("8.8.8.8")); self.assertFalse(pr.is_private_ip("junk"))
        self.assertTrue(pr.token_ok("abc", "abc")); self.assertFalse(pr.token_ok("abd", "abc")); self.assertFalse(pr.token_ok("", ""))
        t1 = pr.load_token(core.DATA_DIR); self.assertEqual(t1, pr.load_token(core.DATA_DIR)); self.assertGreaterEqual(len(t1), 20)

    def test_limiter(self):
        now = [0]; lim = pr.Limiter(now=lambda: now[0])
        for _ in range(pr.MAX_FAILS): lim.fail("1.1.1.1")
        self.assertTrue(lim.blocked("1.1.1.1")); now[0] = pr.LOCK_SECONDS + 1; self.assertFalse(lim.blocked("1.1.1.1"))

    def test_server(self):
        import os, http.server
        got = []
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), pr.make_handler("secret-token-1234567890", lambda t: got.append(t) or {"ok": True}, pr.Limiter()))
        threading.Thread(target=srv.serve_forever, daemon=True).start(); self.addCleanup(srv.shutdown)
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        def call(path, data=None, token=None):
            req = urllib.request.Request(base + path, data=json.dumps(data).encode() if data is not None else None,
                                         headers={"X-Token": token or "", "Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=5) as r: return r.status, r.read()
            except urllib.error.HTTPError as e: return e.code, b""
        self.assertEqual(call("/")[0], 401)
        self.assertEqual(call("/?t=secret-token-1234567890")[0], 200)
        self.assertEqual(call("/say", {"text": "open notepad"})[0], 401); self.assertEqual(got, [])
        st, body = call("/say", {"text": "open notepad"}, "secret-token-1234567890")
        self.assertEqual(st, 200); self.assertEqual(got, ["open notepad"]); self.assertTrue(json.loads(body)["ok"])
        self.assertEqual(call("/say", {"text": ""}, "secret-token-1234567890")[0], 400)
        self.assertEqual(call("/other", None, "secret-token-1234567890")[0], 404)

    def test_off_by_default(self):
        import os
        os.environ.pop("AVENGERS_PHONE", None)
        self.assertEqual(pr.start(core.DATA_DIR, lambda t: {}, announce=lambda *_: None), (None, ""))


if __name__ == "__main__":
    unittest.main()


class TestPhase13Safety(Base):
    def test_whatsapp_and_email_are_rule_only(self):
        self.assertIn("whatsapp_send", core.RULE_ONLY_TOOLS); self.assertIn("email_send", core.RULE_ONLY_TOOLS)
        self.assertNotIn("whatsapp_send", core.SPECIALISTS["CAPTAIN"]["tools"]); self.assertNotIn("email_send", core.SPECIALISTS["CAPTAIN"]["tools"])
        self.assertNotIn("whatsapp_send", core.brain_tools("send a whatsapp message"))
        # a model-chosen call is refused, a strict-rule call still works
        res, ok = core.execute_tool("CAPTAIN", "whatsapp_send", {"to": "+1234567890", "message": "x"})
        self.assertFalse(ok); self.assertIn("not available", res)

    def test_youtube_search_rule(self):
        for t in ("search MrBeast in YouTube", "In the browser, search for animatum in YouTube", "search in youtube for VR Raja", "youtube search lofi"):
            r = mt.media_fast(t); self.assertEqual(r[1], "open_url", t); self.assertTrue(r[2]["url"].startswith(mt.YT_SEARCH), t)
        self.assertIsNone(mt.media_fast("search anything in YouTube"))
        self.assertEqual(core.fast_command("search MrBeast in YouTube")[0][1], "open_url")
