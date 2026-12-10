import io
import json
import os
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from letta_bridge import client, hook  # noqa: E402
from letta_bridge.config import Config  # noqa: E402


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def fake_letta(reply_text, calls=None):
    """Mimic POST /v1/conversations/ then POST /v1/conversations/{id}/messages."""

    def urlopen(req, timeout=None):
        if calls is not None:
            calls.append((req.full_url, json.loads(req.data)))
        if "/messages" in req.full_url:
            body = {"messages": [
                {"message_type": "reasoning_message", "reasoning": "x"},
                {"message_type": "assistant_message", "content": reply_text},
            ]}
        else:
            body = {"id": "conv-123"}
        return _Resp(json.dumps(body).encode())

    return urlopen


class BridgeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.env = mock.patch.dict(os.environ, {
            "LETTA_BRIDGE_ENV_FILE": os.path.join(self.tmp, "none.env"),
            "LETTA_BRIDGE_STATE_DIR": self.tmp,
            "LETTA_AGENT_ID": "agent-default",
            "LETTA_AGENT_ROUTES": "nika=agent-nika",
            "LETTA_API_KEY": "k",
            "LETTA_BASE_URL": "http://127.0.0.1:9",  # nothing listens here
            "LETTA_TIMEOUT": "2",
        })
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def _hook(self, payload):
        out = io.StringIO()
        with mock.patch("sys.stdin", io.StringIO(json.dumps(payload))), redirect_stdout(out):
            rc = hook.run("claude")
        return rc, out.getvalue()

    def test_unreachable_is_silent_and_trips_breaker(self):
        t0 = time.time()
        rc, out = self._hook({"prompt": "refactor the telemetry exporter please", "session_id": "s1"})
        self.assertEqual((rc, out), (0, ""))
        self.assertLess(time.time() - t0, 3)
        with mock.patch("urllib.request.urlopen") as uo:
            res = client.brief(Config.load(), "anything")
            uo.assert_not_called()
        self.assertFalse(res.ok)
        self.assertIn("cooling down", res.reason)

    def test_brief_uses_new_conversation_and_injects_once(self):
        calls = []
        payload = {"prompt": "refactor the telemetry exporter please", "session_id": "s2",
                   "cwd": "/home/u/proj", "hook_event_name": "UserPromptSubmit"}
        with mock.patch("urllib.request.urlopen", side_effect=fake_letta("GOTCHAS: x", calls)):
            rc, out = self._hook(payload)
            self.assertEqual(rc, 0)
            ctx = json.loads(out)["hookSpecificOutput"]["additionalContext"]
            self.assertIn("GOTCHAS: x", ctx)
            self.assertIn('conversation="conv-123"', ctx)
            self.assertIn('agent="agent-default"', ctx)
            self.assertEqual(self._hook(payload), (0, ""))  # already briefed this session
        self.assertEqual(len(calls), 2)
        self.assertIn("/v1/conversations/?agent_id=agent-default", calls[0][0])
        self.assertTrue(calls[1][0].endswith("/v1/conversations/conv-123/messages"))
        self.assertEqual(calls[1][1]["streaming"], False)

    def test_route_by_cwd(self):
        calls = []
        with mock.patch("urllib.request.urlopen", side_effect=fake_letta("PREFERENCES: y", calls)):
            res = client.brief(Config.load(), "fix eval", "/Users/u/NIKA/code")
        self.assertEqual(res.agent_id, "agent-nika")
        self.assertIn("agent_id=agent-nika", calls[0][0])

    def test_no_context_sentinel_and_short_prompts(self):
        with mock.patch("urllib.request.urlopen", side_effect=fake_letta("NO_RELEVANT_CONTEXT")):
            self.assertEqual(self._hook({"prompt": "a long enough prompt for a brief", "session_id": "s3"}), (0, ""))
        with mock.patch("urllib.request.urlopen") as uo:
            self.assertEqual(self._hook({"prompt": "ok", "session_id": "s4"}), (0, ""))
            self.assertEqual(self._hook({"prompt": "/compact and then something long", "session_id": "s5"}), (0, ""))
            uo.assert_not_called()

    def test_cap(self):
        with mock.patch.dict(os.environ, {"LETTA_MAX_CHARS": "100"}), \
             mock.patch("urllib.request.urlopen", side_effect=fake_letta("y" * 500)):
            res = client.brief(Config.load(), "who is bob?")
        self.assertTrue(res.ok)
        self.assertLessEqual(len(res.text), 100)

    def test_garbage_stdin(self):
        out = io.StringIO()
        with mock.patch("sys.stdin", io.StringIO("not json")), redirect_stdout(out):
            self.assertEqual(hook.run("claude"), 0)
        self.assertEqual(out.getvalue(), "")

    def test_keychain_fallback(self):
        calls = []
        done = mock.Mock(returncode=0, stdout="kc-secret\n")
        with mock.patch.dict(os.environ, {"LETTA_API_KEY": ""}), \
             mock.patch("sys.platform", "darwin"), \
             mock.patch("subprocess.run", return_value=done) as run, \
             mock.patch("urllib.request.urlopen",
                        side_effect=lambda req, timeout=None: calls.append(req) or fake_letta("x")(req)):
            res = client.brief(Config.load(), "task long enough")
        self.assertTrue(res.ok)
        self.assertEqual(run.call_args[0][0][-3:], ["-s", "LETTA_API_KEY", "-w"])
        self.assertEqual(calls[0].get_header("Authorization"), "Bearer kc-secret")

    def test_plugin_option_precedence_and_name_resolution(self):
        calls = []

        def urlopen(req, timeout=None):
            calls.append(req.full_url)
            if "/v1/agents/" in req.full_url:
                return _Resp(json.dumps([{"id": "agent-nika-id", "name": "NIKA-dev"}]).encode())
            return fake_letta("ok")(req)

        env = {"LETTA_AGENT_ID": "", "LETTA_AGENT_ROUTES": "", "CLAUDE_PLUGIN_ROOT": "/x",
               "CLAUDE_PLUGIN_OPTION_AGENT": "NIKA-dev", "CLAUDE_PLUGIN_OPTION_AUTO_BRIEF": "true"}
        with mock.patch.dict(os.environ, env), mock.patch("urllib.request.urlopen", side_effect=urlopen):
            cfg = Config.load()
            self.assertEqual((cfg.agent_id, cfg.harness, cfg.auto_brief), ("NIKA-dev", "claude-code", True))
            res = client.brief(cfg, "task long enough")
            self.assertEqual(res.agent_id, "agent-nika-id")
            client.brief(cfg, "again, should use the cached id")
        self.assertEqual(sum("/v1/agents/" in u for u in calls), 1)  # name looked up once
        self.assertIn("agent_id=agent-nika-id", calls[1])
        # An explicit LETTA_AGENT_ID beats the plugin setting.
        with mock.patch.dict(os.environ, {**env, "LETTA_AGENT_ID": "agent-explicit"}):
            self.assertEqual(Config.load().agent_id, "agent-explicit")

    def test_auto_brief_off(self):
        with mock.patch.dict(os.environ, {"CLAUDE_PLUGIN_OPTION_AUTO_BRIEF": "false"}), \
             mock.patch("urllib.request.urlopen") as uo:
            self.assertEqual(self._hook({"prompt": "a long enough prompt for a brief", "session_id": "s9"}), (0, ""))
            uo.assert_not_called()

    def test_session_start_announces_agent(self):
        out = io.StringIO()
        with mock.patch("sys.stdin", io.StringIO("{}")), redirect_stdout(out):
            self.assertEqual(hook.session_start(), 0)
        ctx = json.loads(out.getvalue())["hookSpecificOutput"]
        self.assertEqual(ctx["hookEventName"], "SessionStart")
        self.assertIn("default Letta agent is agent-default", ctx["additionalContext"])
        self.assertIn("contains 'nika', use agent-nika", ctx["additionalContext"])

    def test_env_file_inline_comments(self):
        f = os.path.join(self.tmp, "c.env")
        with open(f, "w") as fh:
            fh.write("LETTA_BASE_URL=https://api.letta.com      # cloud\nLETTA_TIMEOUT=7\n")
        env = {k: v for k, v in os.environ.items() if k not in ("LETTA_BASE_URL", "LETTA_TIMEOUT")}
        env["LETTA_BRIDGE_ENV_FILE"] = f
        with mock.patch.dict(os.environ, env, clear=True):
            cfg = Config.load()
        self.assertEqual(cfg.base_url, "https://api.letta.com")
        self.assertEqual(cfg.timeout, 7.0)


if __name__ == "__main__":
    unittest.main()
