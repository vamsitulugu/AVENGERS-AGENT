"""Hosted-model Brain + failed-rule handoff. Nothing here touches the internet or Ollama.
Run:  python -m unittest tests.test_cloud_brain -v"""
import unittest
from unittest import mock

import avengers_core as core
from team import cloud_brain


def call(name, **args):
    return {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": name, "arguments": args}}]}


class Convert(unittest.TestCase):
    def test_tool_calls_get_ids_and_json_arguments_and_results_match(self):
        msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}, call("find_files", pattern="x"),
                {"role": "tool", "tool_name": "find_files", "content": "C:\\a.txt"}]
        out = cloud_brain.to_openai(msgs)
        tc = out[2]["tool_calls"][0]
        self.assertEqual(tc["function"]["arguments"], '{"pattern": "x"}')
        self.assertEqual(out[3], {"role": "tool", "tool_call_id": tc["id"], "content": "C:\\a.txt"})

    def test_response_comes_back_in_the_local_shape(self):
        data = {"choices": [{"message": {"content": None, "tool_calls": [
            {"id": "z", "function": {"name": "run_python", "arguments": '{"code": "print(1)"}'}}]}}]}
        m = cloud_brain.from_openai(data)
        self.assertEqual(m["tool_calls"][0]["function"], {"name": "run_python", "arguments": {"code": "print(1)"}})

    def test_bad_argument_text_does_not_crash(self):
        data = {"choices": [{"message": {"content": "", "tool_calls": [{"function": {"name": "x", "arguments": "{oops"}}]}}]}
        self.assertEqual(cloud_brain.from_openai(data)["tool_calls"][0]["function"]["arguments"], {})


A = {"base": "a", "key": "k1", "model": "m1", "provider": "groq", "label": "groq/m1"}
B = {"base": "b", "key": "k2", "model": "m2", "provider": "gemini", "label": "gemini/m2"}


def resp(code, content="ok", headers=None):
    r = mock.Mock(status_code=code, headers=headers or {})
    r.json.return_value = {"choices": [{"message": {"content": content}}]}
    return r


class Config(unittest.TestCase):
    def test_no_key_means_off(self):
        with mock.patch.dict("os.environ", {}, clear=True), mock.patch("builtins.open", side_effect=OSError):
            self.assertEqual(cloud_brain.configs(), [])
            self.assertIsNone(cloud_brain.config())

    def test_example_placeholder_key_is_ignored(self):
        with mock.patch.dict("os.environ", {}, clear=True), mock.patch("builtins.open", mock.mock_open(
                read_data='{"provider": "groq", "api_key": "PASTE_YOUR_KEY_HERE"}')):
            self.assertEqual(cloud_brain.configs(), [])

    def test_list_keeps_order_and_allows_two_models_of_one_provider(self):
        data = ('{"providers": [{"provider": "groq", "api_key": "a"}, {"provider": "gemini", "api_key": "b"},'
                ' {"provider": "groq", "api_key": "a", "model": "llama-3.1-8b-instant"}, {"provider": "cerebras", "api_key": ""}]}')
        with mock.patch.dict("os.environ", {}, clear=True), mock.patch("builtins.open", mock.mock_open(read_data=data)):
            labels = [e["label"] for e in cloud_brain.configs()]
        self.assertEqual(labels, ["groq/llama-3.3-70b-versatile", "gemini/gemini-2.5-flash", "groq/llama-3.1-8b-instant"])

    def test_single_provider_file_still_works(self):
        with mock.patch.dict("os.environ", {}, clear=True), mock.patch("builtins.open", mock.mock_open(
                read_data='{"provider": "gemini", "api_key": "k"}')):
            self.assertIn("generativelanguage", cloud_brain.config()["base"])


class Chain(unittest.TestCase):
    def setUp(self):
        cloud_brain._state.update(cool={}, last_error="", used="")
        self.p = mock.patch.object(cloud_brain, "configs", lambda: [A, B])
        self.p.start()

    def tearDown(self):
        self.p.stop()

    def test_first_provider_answers(self):
        with mock.patch("requests.post", return_value=resp(200, "from A")) as post:
            m = cloud_brain.chat([{"role": "user", "content": "hi"}])
        self.assertEqual(m["content"], "from A")
        self.assertEqual(cloud_brain._state["used"], "groq/m1")
        self.assertEqual(post.call_count, 1)

    def test_limit_hit_moves_to_the_next_and_pauses_the_first(self):
        with mock.patch("requests.post", side_effect=[resp(429, headers={"retry-after": "3600"}), resp(200, "from B")]):
            m = cloud_brain.chat([{"role": "user", "content": "hi"}])
        self.assertEqual(m["content"], "from B")
        self.assertGreater(cloud_brain._state["cool"]["groq/m1"], __import__("time").time() + 3000)
        with mock.patch("requests.post", return_value=resp(200, "again B")) as post:   # A is paused: it is not even asked
            cloud_brain.chat([{"role": "user", "content": "hi"}])
        self.assertEqual(post.call_count, 1)
        self.assertEqual(post.call_args[0][0], "b/chat/completions")

    def test_all_out_returns_none_so_the_local_model_takes_over(self):
        with mock.patch("requests.post", return_value=resp(429)):
            self.assertIsNone(cloud_brain.chat([{"role": "user", "content": "hi"}]))
        self.assertFalse(cloud_brain.enabled())

    def test_bad_key_and_network_errors_also_move_on(self):
        import requests
        with mock.patch("requests.post", side_effect=[resp(401), requests.ConnectionError()]):
            self.assertIsNone(cloud_brain.chat([{"role": "user", "content": "hi"}]))

    def test_brain_uses_cloud_when_it_answers_else_local(self):
        local = mock.Mock(return_value={"role": "assistant", "content": "local"})
        with mock.patch.object(core, "call_model", local), mock.patch("requests.post", return_value=resp(200, "cloud")):
            self.assertEqual(core.brain_call([{"role": "user", "content": "x"}])["content"], "cloud")
        cloud_brain._state["cool"].clear()
        with mock.patch.object(core, "call_model", local), mock.patch("requests.post", return_value=resp(429)):
            self.assertEqual(core.brain_call([{"role": "user", "content": "x"}])["content"], "local")


class Rules(unittest.TestCase):
    def test_whats_up_in_my_browser_is_not_an_app_name(self):
        self.assertIsNone(core._clause("open what's up in my browser"))
        self.assertIsNone(core._clause("open youtube and play music"))
        self.assertIsNone(core._clause("open the report from last week"))

    def test_real_app_names_still_work(self):
        self.assertEqual(core._clause("open whatsapp")[1], "open_app")
        self.assertEqual(core._clause("open visual studio code")[1], "open_app")
        self.assertEqual(core._clause("open notepad")[1], "open_app")

    def test_a_failed_rule_goes_to_the_brain_not_to_the_user(self):
        brain = mock.Mock()
        with mock.patch.object(core, "execute_tool", lambda *a, **k: ("ERROR: not found", False)), \
                mock.patch.object(core, "respond_brain", brain), mock.patch.object(core, "present") as pres:
            core.run_fast([("HULK", "open_app", {"name": "zzz"})], "open zzz", [])
        brain.assert_called_once()
        pres.assert_not_called()

    def test_denied_stays_denied(self):
        brain = mock.Mock()
        with mock.patch.object(core, "execute_tool", lambda *a, **k: ("DENIED by user.", False)), \
                mock.patch.object(core, "respond_brain", brain), mock.patch.object(core, "present"):
            core.run_fast([("HULK", "close_app", {"name": "notepad"})], "close notepad", [])
        brain.assert_not_called()


class Stuck(unittest.TestCase):
    def test_a_specialist_that_refuses_hands_over_to_the_brain(self):
        brain = mock.Mock(return_value="x")
        with mock.patch.object(core, "run_specialist", lambda *a: ("I cannot open WhatsApp in a browser.", [])), \
                mock.patch.object(core, "respond_brain", brain), mock.patch.object(core, "present") as pres:
            core.respond("HULK", "rule", "open whatsapp in my browser", [])
        brain.assert_called_once()
        pres.assert_not_called()

    def test_a_specialist_that_worked_is_left_alone(self):
        brain = mock.Mock()
        with mock.patch.object(core, "run_specialist", lambda *a: ("Opened.", [("open_app", {}, True, "Opened notepad.")])), \
                mock.patch.object(core, "respond_brain", brain), mock.patch.object(core, "present") as pres:
            core.respond("HULK", "rule", "open notepad", [])
        brain.assert_not_called()
        pres.assert_called_once()

    def test_a_hero_you_clicked_is_not_overridden(self):
        brain = mock.Mock()
        with mock.patch.object(core, "run_specialist", lambda *a: ("I cannot.", [])), \
                mock.patch.object(core, "respond_brain", brain), mock.patch.object(core, "present"):
            core.respond("HULK", "forced", "x", [])
        brain.assert_not_called()


if __name__ == "__main__":
    unittest.main()
