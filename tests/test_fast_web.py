"""Phase 75: fast web answers."""
import unittest

from team import fast_web as fw


class Core:
    MODEL = FAST_MODEL = "m"

    def __init__(self):
        self.TOOLS, self.SPECIALISTS = {}, {"BLACK_WIDOW": {"tools": ["web_search"]}}


HTML = {
    "https://a.example/arc": "<html><body><nav>menu menu menu</nav><article><h1>Arc reactor build</h1>"
                             "<p>You need an ESP32 microcontroller, a WS2812B 24 LED ring and a 470 uF capacitor for the arc reactor build.</p>"
                             "<p>Our newsletter is sent every Friday to all of the people who sign up here today.</p></article></body></html>",
    "https://b.example/parts": "<html><body><main><p>The arc reactor parts list: a 330 ohm resistor on the data line, 26 AWG wire and a 3D printed shell.</p></main></body></html>",
}


class Pure(unittest.TestCase):
    def test_keywords_drop_filler(self):
        self.assertEqual(fw.keywords("how do I build an iron man arc reactor"), ["iron", "man", "arc", "reactor"])

    def test_best_passages_prefers_matching_text(self):
        text = "Our newsletter is sent every Friday to all of the people who sign up here today.\nYou need an ESP32 and a WS2812B ring to build the arc reactor properly."
        got = fw.best_passages(text, ["arc", "reactor", "esp32"], limit=100)
        self.assertIn("ESP32", got)
        self.assertNotIn("newsletter", got)

    def test_html_to_text_skips_menus(self):
        t = fw.html_to_text(HTML["https://a.example/arc"])
        self.assertIn("ESP32", t)
        self.assertNotIn("menu menu", t)

    def test_private_and_video_links_are_never_fetched(self):
        for u in ("http://127.0.0.1:8766/x", "http://192.168.1.5/", "http://localhost/a", "https://www.youtube.com/watch?v=1", "file:///c:/a.txt", "http://172.20.0.1/"):
            self.assertFalse(fw.url_ok(u), u)
        self.assertTrue(fw.url_ok("https://www.instructables.com/Make-an-Arc-Reactor/"))

    def test_clean_query(self):
        self.assertEqual(fw.clean_query("please search for iron man arc reactor parts"), "iron man arc reactor parts")
        self.assertEqual(fw.clean_query("how do I build an arc reactor?"), "how do I build an arc reactor")

    def test_spoken_version_is_short_and_has_no_numbers_in_brackets(self):
        s = fw.spoken_version("You need an ESP32 and a ring [1]. Then wire them with a resistor [2]. And more details follow here for you.\nSources: [1] https://a")
        self.assertNotIn("[1]", s)
        self.assertNotIn("Sources", s)
        self.assertLess(len(s), 220)


class Routing(unittest.TestCase):
    def test_explicit_search_is_taken(self):
        self.assertEqual(fw.web_fast("search iron man arc reactor parts", None)[0][1:], ("ask_web", {"question": "iron man arc reactor parts"}))

    def test_old_web_search_rule_is_upgraded(self):
        old = [("BLACK_WIDOW", "web_search", {"query": "arc reactor"})]
        self.assertEqual(fw.web_fast("search arc reactor", old)[0][1], "ask_web")

    def test_other_rules_are_left_alone(self):
        self.assertIsNone(fw.web_fast("open github", [("HULK", "open_site", {"name": "github"})]))

    def test_questions_about_the_world_are_taken(self):
        self.assertEqual(fw.web_fast("how to build an iron man arc reactor", None)[0][1], "ask_web")
        self.assertEqual(fw.web_fast("what is the best laptop under sixty thousand", None)[0][1], "ask_web")

    def test_computer_and_chat_words_are_not_taken(self):
        for t in ("what is on my screen", "how are you doing today boss", "open github", "click that button", "what can you do for me", "who are you really", "hello", "what is the time now on this page", "tell me a joke about cats", "is there any hope for me", "research the best laptop bags", "why is the sky blue"):
            self.assertIsNone(fw.web_fast(t, None), t)

    def test_files_are_not_web(self):
        self.assertIsNone(fw.web_fast("search files named invoice", None))


class Answer(unittest.TestCase):
    def setUp(self):
        fw._cache.clear()
        fw._last.update(q="", a="", t=0.0)
        self.calls = {"search": 0, "model": 0, "get": []}

        def search(q):
            self.calls["search"] += 1
            return [{"title": "Arc A", "href": "https://a.example/arc", "body": "x"}, {"title": "Arc B", "href": "https://b.example/parts", "body": "y"},
                    {"title": "Local", "href": "http://127.0.0.1/secret", "body": "z"}], ""

        def get(url):
            self.calls["get"].append(url)
            return HTML[url]

        def model(msgs):
            self.calls["model"] += 1
            self.msgs = msgs
            return "You need an ESP32 [1], a 24 LED ring [1] and a resistor [2]."
        self.tool = fw.make_tools(Core(), get=get, search=search, model=model)

    def test_answer_has_sources_and_uses_one_model_call(self):
        out = self.tool("how to build an arc reactor")
        self.assertIn("ESP32", out)
        self.assertIn("Sources: [1] https://a.example/arc", out)
        self.assertEqual(self.calls["model"], 1)
        self.assertEqual(self.calls["search"], 1)
        self.assertNotIn("http://127.0.0.1/secret", self.calls["get"])
        self.assertIn("ESP32", self.msgs[-1]["content"])
        self.assertNotIn("newsletter", self.msgs[-1]["content"])

    def test_same_question_again_is_instant(self):
        self.tool("how to build an arc reactor")
        self.tool("how to build an arc reactor")
        self.assertEqual((self.calls["search"], self.calls["model"]), (1, 1))

    def test_follow_up_joins_the_question_before(self):
        self.tool("how to build an arc reactor")
        self.tool("give me the components list")
        self.assertEqual(self.calls["search"], 2)
        self.assertIn("arc reactor", self.msgs[-1]["content"])

    def test_model_down_still_gives_the_pages(self):
        t = fw.make_tools(Core(), get=lambda u: HTML[u], search=lambda q: ([{"title": "A", "href": "https://a.example/arc", "body": ""}], ""),
                          model=lambda m: (_ for _ in ()).throw(RuntimeError("down")))
        out = t("how to build an arc reactor")
        self.assertIn("ESP32", out)
        self.assertIn("https://a.example/arc", out)

    def test_search_error_is_returned(self):
        t = fw.make_tools(Core(), search=lambda q: (None, "ERROR: offline"))
        self.assertEqual(t("arc reactor parts"), "ERROR: offline")

    def test_pages_that_fail_fall_back_to_search_snippets(self):
        def bad(url):
            raise OSError("timeout")
        t = fw.make_tools(Core(), get=bad, search=lambda q: ([{"title": "A", "href": "https://a.example/arc", "body": "ESP32 and ring list for arc reactor"}], ""),
                          model=lambda m: "Use an ESP32 [1].")
        self.assertIn("ESP32", t("arc reactor parts list"))


if __name__ == "__main__":
    unittest.main()
