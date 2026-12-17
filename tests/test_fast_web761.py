"""Phase 76.1: an engine with unrelated results must not win; a bad answer is never remembered."""
import time
import unittest

from team import fast_web as fw
from tests.test_fast_web76 import Core, PAGES, reset, rows

WORDS = fw.keywords("how to build an iron man arc reactor")


def junk(n=4):
    return [{"title": "CowAgent", "href": f"https://github.com/x/CowAgent{i}", "body": "An AI agent framework for chat bots"} for i in range(n)]


class Relevance(unittest.TestCase):
    def test_unrelated_rows_are_dropped(self):
        self.assertEqual(fw.relevant_rows(fw.norm_rows(junk()), WORDS), [])
        self.assertEqual(len(fw.relevant_rows(fw.norm_rows(rows()), WORDS)), 4)

    def test_fast_junk_engine_loses_to_a_slower_relevant_one(self):
        def slow_good(q):
            time.sleep(0.4)
            return rows(4)
        got, err, engine = fw.pool_search("q", [("junk", lambda q: junk()), ("good", slow_good)], seconds=3, judge=lambda r: fw.relevant_rows(r, WORDS))
        self.assertEqual((engine, len(got)), ("good", 4))
        self.assertIn("junk:0/4 relevant", fw._notes["engines"])

    def test_page_that_never_mentions_the_question_is_not_a_source(self):
        reset()
        pages = dict(PAGES)
        pages["https://h1.example/arc"] = "<html><body><main><p>This repository is an AI agent framework for building chat bots and tools for teams.</p></main></body></html>"
        seen = []
        t = fw.make_tools(Core(), get=lambda u: pages[u], search=lambda q: (rows(4), ""), model=lambda m: (seen.append(m) or "An ESP32 [1]."))
        t("how to build an iron man arc reactor")
        self.assertNotIn("AI agent framework", seen[0][-1]["content"])


class NoBadCache(unittest.TestCase):
    def test_not_found_answer_is_not_cached(self):
        reset()
        calls = {"search": 0}

        def search(q):
            calls["search"] += 1
            return rows(4), ""
        t = fw.make_tools(Core(), get=lambda u: PAGES[u], search=search, model=lambda m: "The provided sources do not contain information on this.")
        t("how to build an iron man arc reactor")
        t("how to build an iron man arc reactor")
        self.assertEqual(calls["search"], 2)

    def test_good_answer_is_cached(self):
        reset()
        calls = {"search": 0}

        def search(q):
            calls["search"] += 1
            return rows(4), ""
        t = fw.make_tools(Core(), get=lambda u: PAGES[u], search=search, model=lambda m: "An ESP32 [1].")
        t("how to build an iron man arc reactor")
        t("how to build an iron man arc reactor")
        self.assertEqual(calls["search"], 1)


if __name__ == "__main__":
    unittest.main()
