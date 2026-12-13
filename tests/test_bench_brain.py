"""The benchmark harness itself (no Ollama needed). Run:  python -m unittest tests.test_bench_brain -v"""
import unittest

import bench_brain as b


def tc(tool, **args):
    return {"tool_calls": [{"function": {"name": tool, "arguments": args}}]}


class Bench(unittest.TestCase):
    def test_scoring(self):
        self.assertEqual(b.score("open_app", "whatsapp", tc("open_app", name="WhatsApp")), "pass")
        self.assertIn("wanted open_app", b.score("open_app", "", tc("close_app", name="x")))
        self.assertIn("wrong arguments", b.score("open_app", "whatsapp", tc("open_app", name="spotify")))
        self.assertEqual(b.score("open_app", "", {"content": "sure"}), "no tool called")
        self.assertEqual(b.score(None, "", {"content": "4"}), "pass")
        self.assertIn("should only talk", b.score(None, "", tc("get_time")))
        self.assertEqual(b.score("add_task", "x", {"tool_calls": [{"function": {"name": "add_task", "arguments": '{"text": "x"}'}}]}), "pass")

    def test_run_compares_models_and_survives_errors(self):
        def fake(messages, tools, model=None):
            if model == "bad":
                raise RuntimeError("down")
            text = messages[-1]["content"]
            want = {c[1]: c[2] for c in b.CASES}[text]
            return tc(want, q=text) if want else {"content": "hi"}
        import avengers_core as core
        r = b.run(["good", "bad"], call=fake, core=core)
        self.assertEqual(r["good"]["passed"], len(b.CASES))
        self.assertGreater(r["good"]["passed"], r["bad"]["passed"])
        self.assertEqual(r["bad"]["passed"], 0)
        self.assertTrue(all(v.startswith("error") for _, v, _ in r["bad"]["rows"]))

    def test_brain_suite_scoring_and_tools_exist(self):
        import avengers_core as core
        self.assertEqual(b.score_any(["find_files"], "tax", tc("find_files", q="taxes")), "pass")
        self.assertEqual(b.score_any([None], "", {"content": "ha"}), "pass")
        self.assertEqual(b.score_any(["add_task", "more_tools"], "bank", tc("more_tools", group="notes")), "pass")
        self.assertIn("first step was", b.score_any(["calc"], "", tc("get_time")))
        for text, accepted, rx in b.BRAIN_CASES:
            for t in accepted:
                self.assertTrue(t in (None, "more_tools") or t in core.TOOLS, f"{t} unknown for {text!r}")
        self.assertGreaterEqual(len(b.BRAIN_CASES), 45)

    def test_brain_suite_runs_with_a_fake_model(self):
        import avengers_core as core
        def fake(messages, tools, model=None):
            text = messages[-1]["content"]
            acc = {c[0]: c[1] for c in b.BRAIN_CASES}[text]
            t = acc[0]
            return tc(t, q=text) if t else {"content": "ok"}
        r = b.run_brain_suite(["m"], call=fake, core=core)
        self.assertEqual(r["m"]["passed"], len(b.BRAIN_CASES))

    def test_every_expected_tool_exists_for_its_hero(self):
        import avengers_core as core
        for hero, text, tool, rx in b.CASES:
            if tool:
                self.assertIn(tool, core.SPECIALISTS[hero]["tools"], f"{hero} lacks {tool} for {text!r}")


if __name__ == "__main__":
    unittest.main()
