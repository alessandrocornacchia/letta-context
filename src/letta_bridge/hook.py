"""Task-start hook, shared by every harness that has prompt hooks.

Reads the harness's hook JSON on stdin, sends the first substantive prompt of a
session to Letta, and prints the brief in the harness's output format. It always
exits 0 and prints nothing on failure, so the harness proceeds normally.

Input fields accepted (harnesses differ): prompt | user_prompt | input,
session_id | sessionId | conversation_id, cwd, hook_event_name.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from . import client, digest, prompts
from .config import Config

_SESSION_TTL_S = 7 * 24 * 3600


def _first(payload: dict, *keys: str) -> str:
    for k in keys:
        v = payload.get(k)
        if isinstance(v, str) and v:
            return v
    return ""


def _marker(cfg: Config, session: str):
    safe = "".join(c for c in session if c.isalnum() or c in "-_")[:128]
    return cfg.state_dir / "sessions" / safe if safe else None


def _prune(cfg: Config) -> None:
    d = cfg.state_dir / "sessions"
    now = time.time()
    try:
        for f in d.iterdir():
            if now - f.stat().st_mtime > _SESSION_TTL_S:
                f.unlink(missing_ok=True)
    except OSError:
        pass


def should_brief(cfg: Config, prompt: str, session: str) -> bool:
    p = prompt.strip()
    if len(p) < cfg.min_prompt_chars:
        return False
    if p[0] in "/!#":  # slash commands, shell passthrough, memory shortcuts
        return False
    m = _marker(cfg, session)
    return not (m and m.exists())


def emit(text: str, fmt: str, event: str) -> None:
    if fmt == "plain":
        sys.stdout.write(text + "\n")
        return
    # Claude Code and Codex both accept this shape for UserPromptSubmit / SessionStart.
    json.dump({"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}, sys.stdout)


def run(fmt: str = "claude", event: str | None = None) -> int:
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
        if not isinstance(payload, dict):
            payload = {}
    except (ValueError, OSError):
        payload = {}

    try:
        cfg = Config.load()
        prompt = _first(payload, "prompt", "user_prompt", "input")
        session = _first(payload, "session_id", "sessionId", "conversation_id")
        cwd = _first(payload, "cwd") or os.getcwd()
        event = event or _first(payload, "hook_event_name") or "UserPromptSubmit"

        if not cfg.auto_brief or not should_brief(cfg, prompt, session):
            return 0

        res = client.brief(cfg, prompt, cwd)
        if not res.ok:
            # Don't mark the session: the breaker spaces out retries on later prompts.
            if os.environ.get("LETTA_BRIDGE_DEBUG"):
                sys.stderr.write(f"letta-bridge: skipped ({res.reason})\n")
            return 0

        if (m := _marker(cfg, session)) is not None:
            # Remember the task's Letta thread so the end-of-session report joins it.
            m.parent.mkdir(parents=True, exist_ok=True)
            m.write_text(json.dumps({"agent": res.agent_id, "conversation": res.conversation_id}))
            _prune(cfg)

        if res.text:
            emit(prompts.wrap_for_harness(res.text, res.agent_id, res.conversation_id), fmt, event)
    except Exception as e:  # never break the harness
        if os.environ.get("LETTA_BRIDGE_DEBUG"):
            sys.stderr.write(f"letta-bridge: hook error {e!r}\n")
    return 0


def session_start() -> int:
    """Tell the model which Letta agent(s) are configured. No network, no key; always exits 0."""
    try:
        sys.stdin.read()
        cfg = Config.load()
        try:
            known = json.loads((cfg.state_dir / "agent-names.json").read_text())
        except (OSError, ValueError):
            known = {}

        def show(ref: str) -> str:
            rid = known.get(ref, ref if ref.startswith("agent-") else "")
            return f"{ref} ({rid})" if rid and rid != ref else ref

        if cfg.agent_id:
            lines = [f"letta-context: default Letta agent is {show(cfg.agent_id)}."]
            lines += [f"letta-context: when the working directory contains '{n}', use {show(a)}."
                      for n, a in cfg.routes]
            lines.append("If only a name is shown, get its id with the Letta MCP list_agents tool (name=...).")
        else:
            lines = ["letta-context: no Letta agent configured. If Letta would help, tell the user to "
                     "set the 'agent' option of the letta-context plugin (/plugin)."]
        emit("\n".join(lines), "claude", "SessionStart")
        if cfg.report and pending_reports(cfg):
            _spawn_flush()
    except Exception as e:  # never break the harness
        if os.environ.get("LETTA_BRIDGE_DEBUG"):
            sys.stderr.write(f"letta-bridge: session-start error {e!r}\n")
    return 0


def session_end() -> int:
    """SessionEnd hook: send a digest of the session to Letta, in a detached process.

    Skipped when reporting is off, the session was trivial, or the model already sent
    its own final report. Never blocks the harness; always exits 0.
    """
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
        cfg = Config.load()
        transcript = payload.get("transcript_path") or ""
        if not cfg.report or not transcript or not Path(transcript).is_file():
            return 0
        sess = digest.parse(Path(transcript))
        if not digest.worth_reporting(sess, cfg.min_prompt_chars):
            return 0
        thread = {}
        m = _marker(cfg, _first(payload, "session_id", "sessionId"))
        if m and m.exists():
            try:
                thread = json.loads(m.read_text() or "{}")
            except ValueError:
                thread = {}
        cwd = _first(payload, "cwd") or os.getcwd()
        repo, root = client.repo_identity(cwd)
        job = {
            "digest": digest.render(sess, repo_root=root),
            "cwd": cwd,  # local only: used to pick the agent, never sent to Letta
            "repo": repo,
            "branch": client.git_branch(cwd) or sess.branch,
            "conversation": sess.letta_conversation or thread.get("conversation", ""),
            "agent": thread.get("agent", ""),
        }
        jobs = _queue(cfg)
        jobs.mkdir(parents=True, exist_ok=True)
        fd, job_path = tempfile.mkstemp(prefix=f"report-{int(time.time())}-", suffix=".json", dir=jobs)
        with os.fdopen(fd, "w") as fh:
            json.dump(job, fh)
        _spawn_flush()
    except Exception as e:  # never break the harness
        if os.environ.get("LETTA_BRIDGE_DEBUG"):
            sys.stderr.write(f"letta-bridge: session-end error {e!r}\n")
    return 0


_QUEUE_TTL_S = 7 * 24 * 3600


def _queue(cfg: Config) -> Path:
    return cfg.state_dir / "reports"


def _spawn_flush() -> None:
    """Send queued reports in a detached process, so the harness never waits on Letta."""
    bin_path = Path(__file__).resolve().parents[2] / "bin" / "letta-bridge"
    subprocess.Popen(
        [sys.executable, str(bin_path), "send-reports"],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True, env=os.environ.copy(),
    )


def pending_reports(cfg: Config) -> list[Path]:
    try:
        return sorted(_queue(cfg).glob("report-*.json"))  # name starts with a timestamp: oldest first
    except OSError:
        return []


def send_reports() -> int:
    """Detached worker: send every queued report, oldest first; stop at the first failure.

    A lock keeps two workers from sending the same report. Failed reports stay queued
    and are retried by the next session start/end; reports older than 7 days are dropped.
    """
    import fcntl

    cfg = Config.load()
    q = _queue(cfg)
    q.mkdir(parents=True, exist_ok=True)
    with open(q / ".lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return 0  # another worker is already flushing
        for path in pending_reports(cfg):
            if time.time() - path.stat().st_mtime > _QUEUE_TTL_S:
                path.unlink(missing_ok=True)
                continue
            try:
                job = json.loads(path.read_text())
            except (OSError, ValueError):
                path.unlink(missing_ok=True)
                continue
            res = client.report(cfg, job.get("digest", ""), job.get("cwd", ""),
                                job.get("conversation", ""), job.get("agent", ""),
                                repo=job.get("repo", ""), branch=job.get("branch", ""))
            line = {"t": int(time.time()), "job": path.name, "ok": res.ok, "agent": res.agent_id,
                    "conversation": res.conversation_id, "reason": res.reason, "reply": res.text[:300]}
            try:
                with (cfg.state_dir / "reports.log").open("a") as fh:
                    fh.write(json.dumps(line) + "\n")
            except OSError:
                pass
            if not res.ok:
                return 1  # breaker is now open; the rest waits for the next flush
            path.unlink(missing_ok=True)
    return 0
