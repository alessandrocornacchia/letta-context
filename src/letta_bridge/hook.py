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
import sys
import time

from . import client, prompts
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
            m.parent.mkdir(parents=True, exist_ok=True)
            m.touch()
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
    except Exception as e:  # never break the harness
        if os.environ.get("LETTA_BRIDGE_DEBUG"):
            sys.stderr.write(f"letta-bridge: session-start error {e!r}\n")
    return 0
