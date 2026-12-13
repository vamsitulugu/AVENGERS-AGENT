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


class Gemini(unittest.TestCase):
    def test_gemini_calls_carry_a_thought_signature_and_real_ones_are_kept(self):
        msgs = [call("find_files", pattern="x")]
        out = cloud_brain.to_openai(msgs, "gemini")
        self.assertEqual(out[0]["tool_calls"][0]["extra_content"]["google"]["thought_signature"], "skip_thought_signature_validator")
        self.assertNotIn("extra_content", cloud_brain.to_openai(msgs, "groq")[0]["tool_calls"][0])
        data = {"choices": [{"message": {"content": "", "tool_calls": [{"function": {"name": "a", "arguments": "{}"},
                                                                          "extra_content": {"google": {"thought_signature": "REAL"}}}]}}]}
        got = cloud_brain.from_openai(data)
        back = cloud_brain.to_openai([got], "gemini")[0]["tool_calls"][0]["extra_content"]
        self.assertEqual(back["google"]["thought_signature"], "REAL")


class Waits(unittest.TestCase):
    def setUp(self):
        cloud_brain._state.update(cool={}, last_error="", used="", errors={})
        self.p = mock.patch.object(cloud_brain, "configs", lambda: [A, B])
        self.p.start()

    def tearDown(self):
        self.p.stop()

    def test_short_limit_wait_is_honest_and_soonest_wait_reports_it(self):
        with mock.patch("requests.post", side_effect=[resp(429, headers={"retry-after": "8"}), resp(429, headers={"retry-after": "15"})]):
            self.assertIsNone(cloud_brain.chat([{"role": "user", "content": "x"}]))
        w = cloud_brain.soonest_wait()
        self.assertTrue(5 < w <= 8.5)

    def test_unparseable_tool_call_is_a_short_pause_not_ten_minutes(self):
        bad = resp(400)
        bad.json.return_value = {"error": {"message": "Parsing failed. The model generated output that could not be parsed."}}
        with mock.patch("requests.post", side_effect=[bad, resp(200, "from B")]):
            m = cloud_brain.chat([{"role": "user", "content": "x"}])
        self.assertEqual(m["content"], "from B")
        self.assertLessEqual(cloud_brain._state["cool"]["groq/m1"] - __import__("time").time(), 21)

    def test_brain_waits_for_a_short_limit_then_uses_the_hosted_model(self):
        calls = []

        def fake_chat(m, t=None):
            calls.append(1)
            return None if len(calls) == 1 else {"role": "assistant", "content": "cloud"}
        local = mock.Mock(return_value={"role": "assistant", "content": "local"})
        with mock.patch.object(core, "call_model", local), mock.patch.object(cloud_brain, "chat", fake_chat), \
                mock.patch.object(cloud_brain, "enabled", lambda: True), mock.patch.object(cloud_brain, "soonest_wait", lambda: 2.0), \
                mock.patch.object(core.time, "sleep") as sl:
            self.assertEqual(core.brain_call([{"role": "user", "content": "x"}])["content"], "cloud")
        sl.assert_called_once()
        local.assert_not_called()


class Launcher(unittest.TestCase):
    def test_an_old_service_without_the_new_actions_is_stale(self):
        from computer_service import launcher
        import io
        import json as j

        def opener(names):
            m = mock.MagicMock()
            m.__enter__.return_value.read.return_value = j.dumps({"ok": True, "names": names}).encode()
            return m
        with mock.patch("urllib.request.urlopen", return_value=opener(["fs_read"])):
            self.assertTrue(launcher._stale(8766))
        with mock.patch("urllib.request.urlopen", return_value=opener(["py_run", "download_file", "fs_read"])):
            self.assertFalse(launcher._stale(8766))
        with mock.patch("urllib.request.urlopen", return_value=opener([])):   # an old build had no "names" at all
            self.assertTrue(launcher._stale(8766))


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
                ' {"provider": "groq", "api_key": "a", "model": "openai/gpt-oss-20b"}, {"provider": "cerebras", "api_key": ""}]}')
        with mock.patch.dict("os.environ", {}, clear=True), mock.patch("builtins.open", mock.mock_open(read_data=data)):
            labels = [e["label"] for e in cloud_brain.configs()]
        self.assertEqual(labels, ["groq/openai/gpt-oss-120b", "gemini/gemini-2.5-flash", "groq/openai/gpt-oss-20b"])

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

    def test_a_retired_model_is_replaced_by_one_the_provider_lists(self):
        cloud_brain._state["pick"].clear()
        gone = resp(404)
        gone.json.return_value = {"error": {"message": "The model `llama-3.3-70b-versatile` does not exist"}}
        models = mock.Mock(status_code=200)
        models.json.return_value = {"data": [{"id": "whisper-large-v3"}, {"id": "openai/gpt-oss-20b"}, {"id": "openai/gpt-oss-120b"}]}
        e = dict(A, asked="llama-3.3-70b-versatile", model="llama-3.3-70b-versatile", label="groq/llama-3.3-70b-versatile")
        with mock.patch.object(cloud_brain, "configs", lambda: [e]), \
                mock.patch("requests.post", side_effect=[gone, resp(200, "hi")]) as post, mock.patch("requests.get", return_value=models):
            m = cloud_brain.chat([{"role": "user", "content": "x"}])
        self.assertEqual(m["content"], "hi")
        self.assertEqual(post.call_args[1]["json"]["model"], "openai/gpt-oss-120b")   # best match, no whisper
        self.assertIn(("groq", "k1"[-8:], "llama-3.3-70b-versatile"), cloud_brain._state["pick"])
        cloud_brain._state["pick"].clear()

    def test_no_model_list_means_the_provider_is_paused_with_a_readable_reason(self):
        gone = resp(404)
        gone.json.return_value = {"error": {"message": "no such model"}}
        bad = mock.Mock(status_code=500)
        e = dict(A, asked="old")
        with mock.patch.object(cloud_brain, "configs", lambda: [e]), mock.patch("requests.post", return_value=gone), \
                mock.patch("requests.get", return_value=bad):
            self.assertIsNone(cloud_brain.chat([{"role": "user", "content": "x"}]))
        self.assertIn("no such model", cloud_brain.problems())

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
