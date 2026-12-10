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

    def test_brief_sends_branch_and_allows_tools(self):
        import subprocess
        repo = os.path.join(self.tmp, "repo")
        os.makedirs(repo)
        subprocess.run(["git", "init", "-q", "-b", "feat/static-dataset", repo], check=True)
        calls = []
        with mock.patch("urllib.request.urlopen", side_effect=fake_letta("SKIP", calls)):
            client.brief(Config.load(), "export the dataset for Huawei", repo)
        sent = [c[1]["input"] for c in calls if "/messages" in c[0]][0]
        self.assertIn("Git branch: feat/static-dataset", sent)
        self.assertIn("Repository: repo (local repository, no remote)", sent)
        self.assertNotIn(self.tmp, sent)  # no local paths are sent
        self.assertIn("use your tools to get it", sent)
        self.assertNotIn("don't run tools", sent)
        self.assertEqual(client.git_branch(self.tmp), "")  # not a repo
        self.assertEqual(Config.load().timeout, 2.0)  # env override in setUp still wins

    def test_repository_id_is_path_independent(self):
        import subprocess
        repo = os.path.join(self.tmp, "nika")
        subprocess.run(["git", "init", "-q", "-b", "dev", repo], check=True)
        subprocess.run(["git", "-C", repo, "remote", "add", "origin",
                        "https://someone:ghp_secret@github.com/acme/nika.git"], check=True)
        calls = []
        with mock.patch("urllib.request.urlopen", side_effect=fake_letta("SKIP", calls)):
            client.brief(Config.load(), "export the dataset for Huawei", os.path.join(repo))
        sent = [c[1]["input"] for c in calls if "/messages" in c[0]][0]
        self.assertIn("Repository: github.com/acme/nika", sent)
        self.assertNotIn("ghp_secret", sent)
        self.assertNotIn(self.tmp, sent)
        self.assertEqual(client.repo_identity(self.tmp), ("", ""))
        for url, want in [("git@github.com:acme/nika.git", "github.com/acme/nika"),
                          ("https://github.com/acme/nika", "github.com/acme/nika"),
                          ("ssh://git@gitlab.com/g/sub/repo.git", "gitlab.com/g/sub/repo"),
                          ("https://tok@github.com/acme/nika.git/", "github.com/acme/nika")]:
            self.assertEqual(client.normalize_remote(url), want, url)

    def test_default_timeout_allows_lookups(self):
        with mock.patch.dict(os.environ, {"LETTA_TIMEOUT": ""}):
            self.assertEqual(Config.load().timeout, 120.0)

    def test_route_by_cwd(self):
        calls = []
        with mock.patch("urllib.request.urlopen", side_effect=fake_letta("PREFERENCES: y", calls)):
            res = client.brief(Config.load(), "fix eval", "/Users/u/NIKA/code")
        self.assertEqual(res.agent_id, "agent-nika")
        self.assertIn("agent_id=agent-nika", calls[0][0])

    def test_skip_replies_and_short_prompts(self):
        for reply in ("SKIP", "skip.", "NO_RELEVANT_CONTEXT", "Not relevant", "`SKIP`"):
            with mock.patch("urllib.request.urlopen", side_effect=fake_letta(reply)):
                self.assertEqual(self._hook({"prompt": "a long enough prompt for a brief", "session_id": "s3" + reply}),
                                 (0, ""), reply)
        from letta_bridge import prompts
        self.assertFalse(prompts.is_skip("Skip the staging branch: it is stale."))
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

    def test_truncated_response_is_unavailable_not_crash(self):
        import http.client

        class Broken(_Resp):
            def read(self, *a):
                raise http.client.IncompleteRead(b"{")

        with mock.patch("urllib.request.urlopen", return_value=Broken(b"")):
            res = client.brief(Config.load(), "task long enough", "/r")
        self.assertFalse(res.ok)
        self.assertIn("IncompleteRead", res.reason)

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

    def _transcript(self, entries):
        path = os.path.join(self.tmp, "t.jsonl")
        with open(path, "w") as fh:
            for e in entries:
                fh.write(json.dumps(e) + "\n")
        return path

    def _work_session(self, report_sent=False):
        tool_uses = [
            {"type": "tool_use", "name": "Edit", "input": {"file_path": "/r/gen.py"}},
            {"type": "tool_use", "name": "Bash", "input": {"command": "git commit -m 'add incident'"}},
            {"type": "tool_use", "name": "Bash", "input": {"command": "ls -la"}},
        ]
        if report_sent:
            tool_uses.append({"type": "tool_use", "name": "mcp__letta__send_agent_message",
                              "input": {"conversation_id": "conv-x", "message": "[task report from coding harness: x]"}})
        return [
            {"type": "user", "gitBranch": "feat/incident", "message": {"role": "user", "content": "Add a link-flap incident to the NIKA generator"}},
            {"type": "user", "message": {"role": "user", "content": "<local-command-caveat>noise</local-command-caveat>"}},
            {"type": "assistant", "message": {"content": [{"type": "text", "text": "Working on it."}] + tool_uses}},
            {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "content": "ok"}]}},
            {"type": "assistant", "message": {"content": [{"type": "text", "text": "Done: incident added and committed."}]}},
        ]

    def test_digest_extracts_work(self):
        from letta_bridge import digest
        s = digest.parse(__import__("pathlib").Path(self._transcript(self._work_session())))
        self.assertEqual(s.prompts, ["Add a link-flap incident to the NIKA generator"])
        self.assertEqual(s.files, ["/r/gen.py"])
        self.assertEqual(s.git, ["git commit -m 'add incident'"])
        self.assertEqual((s.branch, s.last_text, s.reported), ("feat/incident", "Done: incident added and committed.", False))
        self.assertTrue(digest.worth_reporting(s, 25))
        text = digest.render(s, repo_root="/r")
        self.assertIn("Files changed:\n- gen.py\n", text)  # repository-relative
        self.assertNotIn("/r/", text)
        self.assertIn("- gen.py (outside the repository)", digest.render(s))
        self.assertNotIn("ls -la", text)

    def test_digest_skips_trivial_and_already_reported(self):
        from letta_bridge import digest
        P = __import__("pathlib").Path
        reported = digest.parse(P(self._transcript(self._work_session(report_sent=True))))
        self.assertTrue(reported.reported)
        self.assertEqual(reported.letta_conversation, "conv-x")
        self.assertFalse(digest.worth_reporting(reported, 25))
        chat = digest.parse(P(self._transcript([{"type": "user", "message": {"content": "hi"}}])))
        self.assertFalse(digest.worth_reporting(chat, 25))

    def test_session_end_hands_off_to_detached_worker(self):
        path = self._transcript(self._work_session())
        marker = os.path.join(self.tmp, "sessions", "s10")
        os.makedirs(os.path.dirname(marker), exist_ok=True)
        with open(marker, "w") as fh:
            json.dump({"agent": "agent-default", "conversation": "conv-task"}, fh)
        payload = {"session_id": "s10", "transcript_path": path, "cwd": "/r", "reason": "exit"}
        with mock.patch("sys.stdin", io.StringIO(json.dumps(payload))), \
             mock.patch.object(client, "repo_identity", return_value=("github.com/acme/nika", "/r")), \
             mock.patch.object(client, "git_branch", return_value="feat/incident"), \
             mock.patch("subprocess.Popen") as popen:
            self.assertEqual(hook.session_end(), 0)
        args, kwargs = popen.call_args
        self.assertEqual(args[0][-1], "send-reports")
        self.assertTrue(kwargs["start_new_session"])
        queued = hook.pending_reports(Config.load())
        self.assertEqual(len(queued), 1)
        with open(queued[0]) as fh:
            job = json.load(fh)
        self.assertEqual((job["conversation"], job["agent"]), ("conv-task", "agent-default"))
        self.assertEqual((job["repo"], job["branch"]), ("github.com/acme/nika", "feat/incident"))
        self.assertIn("- gen.py", job["digest"])
        self.assertNotIn("/r/", job["digest"])
        # Reporting off -> nothing spawned.
        with mock.patch.dict(os.environ, {"LETTA_REPORT": "false"}), \
             mock.patch("sys.stdin", io.StringIO(json.dumps(payload))), mock.patch("subprocess.Popen") as popen:
            hook.session_end()
            popen.assert_not_called()

    def test_report_joins_task_thread_or_falls_back(self):
        import urllib.error
        calls = []
        with mock.patch("urllib.request.urlopen", side_effect=fake_letta("stored", calls)):
            res = client.report(Config.load(), "digest", "/r", conv_id="conv-task")
        self.assertTrue(res.ok)
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0][0].endswith("/v1/conversations/conv-task/messages"))
        self.assertIn("[worker report", calls[0][1]["input"])
        self.assertIn("Repository: (not in a git repository)", calls[0][1]["input"])
        self.assertNotIn("/r", calls[0][1]["input"].split("Git branch")[0].split("Repository")[1])

        calls.clear()
        inner = fake_letta("stored", calls)

        def gone_then_ok(req, timeout=None):
            if "conv-gone" in req.full_url:
                raise urllib.error.HTTPError(req.full_url, 404, "nf", {}, None)
            return inner(req, timeout)

        with mock.patch("urllib.request.urlopen", side_effect=gone_then_ok):
            res = client.report(Config.load(), "digest", "/r", conv_id="conv-gone")
        self.assertTrue(res.ok)
        self.assertEqual(res.conversation_id, "conv-123")  # new thread created

    def test_failed_report_stays_queued_then_flushes(self):
        q = os.path.join(self.tmp, "reports")
        os.makedirs(q)
        for n in (1, 2):
            with open(os.path.join(q, f"report-{n}-x.json"), "w") as fh:
                json.dump({"digest": f"d{n}", "cwd": "/r", "conversation": "", "agent": ""}, fh)
        with mock.patch("urllib.request.urlopen", side_effect=OSError("down")):
            self.assertEqual(hook.send_reports(), 1)
        self.assertEqual(len(hook.pending_reports(Config.load())), 2)  # nothing lost
        os.unlink(os.path.join(self.tmp, "breaker.json"))  # cooldown over
        calls = []
        with mock.patch("urllib.request.urlopen", side_effect=fake_letta("stored", calls)):
            self.assertEqual(hook.send_reports(), 0)
        self.assertEqual(hook.pending_reports(Config.load()), [])
        sent = [c[1]["input"] for c in calls if "/messages" in c[0]]
        self.assertTrue("d1" in sent[0] and "d2" in sent[1])  # oldest first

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
