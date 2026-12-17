"""Phase 76.2: page failures are named, search snippets back up few pages, busy hosted models are not waited for, the voice is timed."""
import unittest

from team import fast_web as fw
from tests.test_fast_web76 import Core, PAGES, reset, rows


class Pages(unittest.TestCase):
    def test_failure_reasons_are_reported(self):
        reset()

        def get(url):
            if "h1" in url:
                raise RuntimeError("HTTP 403")
            if "h2" in url:
                return ""
            if "h3" in url:
                return "<html><body><main><p>This repository is an AI agent framework for building chat bots and tools for teams everywhere.</p></main></body></html>"
            return PAGES[url]
        t = fw.make_tools(Core(), get=get, search=lambda q: (rows(4), ""), model=lambda m: "An ESP32 [1].")
        t("how to build an iron man arc reactor")
        self.assertEqual(fw._notes["pages"], "h1.example:HTTP 403, h2.example:empty, h3.example:off-topic, h4.example:ok")

    def test_snippets_back_up_a_single_page(self):
        reset()
        seen = []
        res = [{"title": f"T{i}", "href": f"https://h{i}.example/arc", "body": f"Snippet {i}: the arc reactor needs a resistor, copper wire and a ring of LEDs."} for i in range(1, 5)]

        def get(url):
            if "h1" not in url:
                raise RuntimeError("HTTP 403")
            return PAGES[url]
        t = fw.make_tools(Core(), get=get, search=lambda q: (res, ""), model=lambda m: (seen.append(m) or "A resistor [2]."))
        out = t("give me the components list")
        body = seen[0][-1]["content"]
        self.assertIn("Snippet 2", body)
        self.assertIn("Snippet 4", body)
        self.assertIn("https://h2.example/arc", out)

    def test_enough_pages_need_no_snippets(self):
        reset()
        seen = []
        res = [dict(r, body="Snippet text about the arc reactor that is long enough to count here.") for r in rows(4)]
        t = fw.make_tools(Core(), get=lambda u: PAGES[u], search=lambda q: (res, ""), model=lambda m: (seen.append(m) or "ok [1]"))
        t("how to build an arc reactor")
        self.assertNotIn("Snippet text", seen[0][-1]["content"])

    def test_browser_headers(self):
        self.assertIn("Chrome", fw.BROWSER_HEADERS["User-Agent"])
        self.assertNotIn("AVENGERS", fw.BROWSER_HEADERS["User-Agent"])


class Model(unittest.TestCase):
    def test_busy_hosted_models_fall_back_to_the_local_fast_model_without_waiting(self):
        import sys
        import types
        calls = {"chat": 0, "local": 0}
        cb = types.ModuleType("team.cloud_brain")
        cb.configs = lambda: [1]
        cb.enabled = lambda: True

        def chat(msgs, schema, timeout=60):
            calls["chat"] += 1
            return None
        cb.chat = chat
        import team
        old = sys.modules.get("team.cloud_brain")
        sys.modules["team.cloud_brain"] = cb
        team.cloud_brain = cb
        try:
            class C(Core):
                def brain_call(self, *a):
                    raise AssertionError("brain_call waits for busy models: must not be used")

                def call_model(self, msgs, schema, temp=0, opts=None, model=None):
                    calls["local"] += 1
                    return {"content": "local answer [1]"}
            reset()
            t = fw.make_tools(C(), get=lambda u: PAGES[u], search=lambda q: (rows(4), ""))
            self.assertIn("local answer", t("how to build an arc reactor"))
            self.assertEqual((calls["chat"], calls["local"]), (1, 1))
        finally:
            if old is not None:
                sys.modules["team.cloud_brain"] = old
                team.cloud_brain = old
            else:
                sys.modules.pop("team.cloud_brain", None)
                del team.cloud_brain


class Voice(unittest.TestCase):
    def test_say_is_timed_once(self):
        class C(Core):
            DISPLAY_TOOLS, SELF_EXPLAINING = set(), set()

            def __init__(self):
                super().__init__()
                self.fast_command = lambda t: None
                self.summarize_actions = lambda a: ""
                self._tool = lambda *a: {}
                self.said = []
                self.say = lambda label, text: self.said.append(text)
        c = C()
        fw.install(c)
        fw.install(c)
        c.say("BLACK_WIDOW", "hello")
        self.assertEqual(c.said, ["hello"])
        self.assertTrue(c.say._timed)


if __name__ == "__main__":
    unittest.main()
