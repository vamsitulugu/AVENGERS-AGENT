"""Phase 76: follow-ups stay on the web question, the search really finds pages, slow pages never hold the answer, one short spoken line."""
import base64
import time
import unittest
from urllib.parse import quote

from team import fast_web as fw


class Core:
    MODEL = FAST_MODEL = "m"

    def __init__(self):
        self.TOOLS, self.SPECIALISTS = {}, {"BLACK_WIDOW": {"tools": ["web_search"]}}


def page(text):
    return f"<html><body><main><p>{text}</p></main></body></html>"


PAGES = {f"https://h{i}.example/arc": page(f"Arc reactor build part {i}: an ESP32 board, a WS2812B LED ring and a 470 uF capacitor are needed for the arc reactor.") for i in range(1, 5)}


def rows(n=4):
    return [{"title": f"T{i}", "href": f"https://h{i}.example/arc", "body": "snippet text about the arc reactor"} for i in range(1, n + 1)]


def reset(q="", base="", age=0.0):
    fw._cache.clear()
    fw._last.update(q=q, a="old answer", t=time.time() - age, base=base)


class FollowUp(unittest.TestCase):
    def test_give_me_the_components_list_is_a_follow_up(self):   # the exact sentence that was refused in the live log
        reset("how to build an iron man arc reactor")
        got = fw.web_fast("give me the components list", None)
        self.assertEqual(got[0][1:], ("ask_web", {"question": "give me the components list"}))

    def test_other_short_follow_ups(self):
        reset("how to build an iron man arc reactor")
        for t in ("how much does it cost", "components list", "tell me more", "steps again", "what about the price", "where to buy the parts"):
            self.assertIsNotNone(fw.web_fast(t, None), t)

    def test_not_a_follow_up(self):
        reset("how to build an iron man arc reactor")
        for t in ("hello", "thanks", "yes", "no", "click pull requests", "open github", "give me my files list", "what is on my screen", "tell me a joke about cats",
                  "what can you do for me", "give me the list of the files in my folder"):
            self.assertIsNone(fw.web_fast(t, None), t)

    def test_old_or_missing_question_is_not_a_follow_up(self):
        reset("how to build an arc reactor", age=700)
        self.assertIsNone(fw.web_fast("give me the components list", None))
        reset("")
        self.assertIsNone(fw.web_fast("give me the components list", None))

    def test_other_rules_still_win(self):
        reset("how to build an arc reactor")
        self.assertIsNone(fw.web_fast("give me the list", [("HULK", "list_dir", {"path": "x"})]))

    def test_follow_up_joins_the_first_question_and_the_chain_does_not_grow(self):
        reset()
        seen = []
        t = fw.make_tools(Core(), get=lambda u: PAGES[u], search=lambda q: (seen.append(q) or rows(), ""), model=lambda m: "An ESP32 [1].")
        t("how to build an iron man arc reactor")
        t("give me the components list")
        t("how much does it cost")
        self.assertEqual(seen[1], "how to build an iron man arc reactor - give me the components list")
        self.assertEqual(seen[2], "how to build an iron man arc reactor - how much does it cost")


class Links(unittest.TestCase):
    def test_duckduckgo_redirect(self):
        u = "//duckduckgo.com/l/?uddg=" + quote("https://www.instructables.com/arc/", safe="") + "&rut=abc"
        self.assertEqual(fw.unwrap_href(u), "https://www.instructables.com/arc/")

    def test_bing_redirect(self):
        real = "https://www.instructables.com/arc/"
        u = "https://www.bing.com/ck/a?!&&p=1&u=a1" + base64.urlsafe_b64encode(real.encode()).decode().rstrip("=") + "&ntb=1"
        self.assertEqual(fw.unwrap_href(u), real)

    def test_internal_and_bad_links_are_empty(self):
        for u in ("/go/abc", "", None, "javascript:1", "(no direct link)"):
            self.assertEqual(fw.unwrap_href(u), "", u)
        self.assertEqual(fw.unwrap_href("https://a.example/x?y=1"), "https://a.example/x?y=1")

    def test_other_key_names(self):
        r = fw.norm_rows([{"title": "A", "url": "https://a.example/", "snippet": "text"}, {"title": "B", "link": "https://b.example/"}, "junk"])
        self.assertEqual([x["href"] for x in r], ["https://a.example/", "https://b.example/"])
        self.assertEqual(r[0]["body"], "text")

    def test_html_scrapers(self):
        ddg = '<div class="result"><a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fa.example%2Fp">Arc A</a><a class="result__snippet">About arcs</a></div>'
        r = fw.norm_rows(fw.parse_ddg_html(ddg))
        self.assertEqual((r[0]["href"], r[0]["title"], r[0]["body"]), ("https://a.example/p", "Arc A", "About arcs"))
        bing = '<ol><li class="b_algo"><h2><a href="https://b.example/q">Arc B</a></h2><div class="b_caption"><p>About b</p></div></li></ol>'
        r = fw.norm_rows(fw.parse_bing_html(bing))
        self.assertEqual((r[0]["href"], r[0]["body"]), ("https://b.example/q", "About b"))


class Pool(unittest.TestCase):
    def test_first_engine_with_real_links_wins_and_slow_ones_do_not_block(self):
        def slow(q):
            time.sleep(3)
            return rows()
        t0 = time.monotonic()
        got, err, engine = fw.pool_search("q", [("slow", slow), ("fast", lambda q: rows(4))], seconds=5)
        self.assertLess(time.monotonic() - t0, 1.5)
        self.assertEqual((err, engine, len(got)), ("", "fast", 4))

    def test_redirect_engine_is_fixed_by_unwrapping(self):
        bad = [{"title": "A", "href": "//duckduckgo.com/l/?uddg=" + quote(f"https://h{i}.example/arc", safe=""), "body": "b"} for i in range(1, 4)]
        got, err, engine = fw.pool_search("q", [("ddg", lambda q: bad)], seconds=2)
        self.assertEqual(got[0]["href"], "https://h1.example/arc")

    def test_snippets_only_when_no_engine_has_links(self):
        got, err, engine = fw.pool_search("q", [("x", lambda q: [{"title": "A", "href": "/go/1", "body": "arc text"}])], seconds=2)
        self.assertEqual((got[0]["href"], got[0]["body"]), ("", "arc text"))
        self.assertIn("snippets only", engine)

    def test_all_engines_fail(self):
        def boom(q):
            raise OSError("down")
        got, err, engine = fw.pool_search("q", [("a", boom), ("b", lambda q: [])], seconds=2)
        self.assertIsNone(got)
        self.assertTrue(err.startswith("ERROR"))
        self.assertIn("a: OSError", err)

    def test_the_deadline_is_kept(self):
        t0 = time.monotonic()
        got, err, engine = fw.pool_search("q", [("s", lambda q: time.sleep(3))], seconds=0.5)
        self.assertLess(time.monotonic() - t0, 1.5)
        self.assertIsNone(got)


class Reading(unittest.TestCase):
    def test_a_slow_page_does_not_hold_the_answer(self):
        reset()

        def get(url):
            if "h4" in url:
                time.sleep(2.5)
            return PAGES[url]
        t = fw.make_tools(Core(), get=get, search=lambda q: (rows(4), ""), model=lambda m: "An ESP32 [1].")
        t0 = time.monotonic()
        out = t("how to build an arc reactor")
        self.assertLess(time.monotonic() - t0, 2.0)
        self.assertIn("ESP32", out)

    def test_no_text_at_all_is_an_error_not_a_crash(self):
        reset()

        def bad(url):
            raise OSError("x")
        t = fw.make_tools(Core(), get=bad, search=lambda q: ([{"title": "A", "href": "", "body": ""}], ""), model=lambda m: "x")
        self.assertTrue(t("how to build an arc reactor").startswith("ERROR"))

    def test_snippet_only_answer_says_so_in_the_links(self):
        reset()
        t = fw.make_tools(Core(), get=lambda u: "", search=lambda q: ([{"title": "Arc guide", "href": "", "body": "An ESP32 and a ring are needed for the arc reactor build."}], ""),
                          model=lambda m: "An ESP32 [1].")
        out = t("how to build an arc reactor")
        self.assertIn("no direct link", out)


class Speech(unittest.TestCase):
    LIST = ("1. Download or design an Iron Man middle-piece STL and 3D-print it (or cut a matching plastic lid). [2][3]\n2. Cut a large central hole. [1]\n3. Wrap copper wire. [5]\n"
            "4. Place a NeoPixel ring. [4]\nSources: [1] https://a.example; [2] https://b.example")

    def test_a_list_is_one_short_line(self):
        self.assertEqual(fw.spoken_short(self.LIST), "I found 4 points. They are on your screen.")   # Phase 76.2: short by default
        s = fw.spoken_short(self.LIST, read_first=True)
        self.assertTrue(s.startswith("I found 4 points. First, download or design"), s)
        self.assertNotIn("[", s)
        self.assertNotIn("Sources", s)
        self.assertLess(len(s), 170)

    def test_plain_answer(self):
        s = fw.spoken_short("The Sun is about 150 million km away [1]. It is a long way.\nSources: [1] https://a")
        self.assertTrue(s.startswith("The Sun is about 150 million km away"), s)
        self.assertLess(len(s), 170)

    def test_install_replaces_the_speakable_text_only_for_web_answers(self):
        class C(Core):
            DISPLAY_TOOLS, SELF_EXPLAINING = set(), set()

            def __init__(self):
                super().__init__()
                self.fast_command = lambda text: None
                self.summarize_actions = lambda a: ""
                self._tool = lambda *a: {}
                self._speakable = lambda reply: "OLD:" + reply
        c = C()
        fw.install(c)
        self.assertTrue(c._speakable(self.LIST).startswith("I found 4 points"))
        self.assertEqual(c._speakable("hello there"), "OLD:hello there")


if __name__ == "__main__":
    unittest.main()
