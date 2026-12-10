"""Stdlib-only Letta REST client for the hook: timeout, circuit breaker, output cap.

Each brief runs in a new conversation (POST /v1/conversations/?agent_id=...), the same
model the native MCP's send_agent_message uses: it shares the agent's memory but stays
out of the user's main chat thread. Never raises.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from . import prompts
from .config import Config


@dataclass
class Result:
    ok: bool
    text: str = ""  # empty when ok and Letta had nothing relevant
    reason: str = ""  # set when not ok
    agent_id: str = ""
    conversation_id: str = ""


class _Breaker:
    """After a failure, skip calls for `cooldown_s`: a dead Letta costs one timeout, not one per prompt."""

    def __init__(self, cfg: Config):
        self.path: Path = cfg.state_dir / "breaker.json"
        self.cooldown = cfg.cooldown_s

    def open_reason(self) -> str | None:
        try:
            data = json.loads(self.path.read_text())
        except (OSError, ValueError):
            return None
        if time.time() < data.get("until", 0):
            return f"cooling down after error: {data.get('reason', '?')}"
        return None

    def trip(self, reason: str) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps({"until": time.time() + self.cooldown, "reason": reason[:200]}))
        except OSError:
            pass

    def reset(self) -> None:
        try:
            self.path.unlink()
        except OSError:
            pass


class _Error(Exception):
    pass


def _post(cfg: Config, key: str, path: str, body: dict, timeout: float) -> dict:
    headers = {"Content-Type": "application/json", "User-Agent": "letta-context-bridge/0.3"}
    headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(
        cfg.base_url + path, data=json.dumps(body).encode(), headers=headers, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=max(timeout, 0.5)) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as e:
        raise _Error(f"HTTP {e.code} on {path.split('?')[0]}") from e
    except Exception as e:  # URLError, timeouts, IncompleteRead, bad JSON: all mean "unavailable"
        raise _Error(f"{type(e).__name__}: {e}") from e


def _get(cfg: Config, key: str, path: str, timeout: float) -> object:
    req = urllib.request.Request(
        cfg.base_url + path,
        headers={"Authorization": f"Bearer {key}", "User-Agent": "letta-context-bridge/0.3"},
    )
    try:
        with urllib.request.urlopen(req, timeout=max(timeout, 0.5)) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as e:
        raise _Error(f"HTTP {e.code} on {path.split('?')[0]}") from e
    except Exception as e:  # URLError, timeouts, IncompleteRead, bad JSON: all mean "unavailable"
        raise _Error(f"{type(e).__name__}: {e}") from e


def list_agents(cfg: Config, key: str, name: str = "", timeout: float = 30) -> list[dict]:
    q = {"limit": "100"}
    if name:
        q["name"] = name
    data = _get(cfg, key, "/v1/agents/?" + urllib.parse.urlencode(q), timeout)
    items = data if isinstance(data, list) else (data or {}).get("agents", [])
    return [a for a in items if isinstance(a, dict) and "id" in a]


def resolve_agent(cfg: Config, key: str, ref: str, timeout: float) -> str:
    """Agent name or id -> id. Names are looked up once and cached in the state dir."""
    if ref.startswith("agent-"):
        return ref
    cache = cfg.state_dir / "agent-names.json"
    try:
        known = json.loads(cache.read_text())
    except (OSError, ValueError):
        known = {}
    if ref in known:
        return known[ref]
    matches = [a for a in list_agents(cfg, key, ref, timeout) if a.get("name") == ref]
    if len(matches) != 1:
        raise _Error(f"agent name '{ref}' matched {len(matches)} agents visible to the API key")
    known[ref] = matches[0]["id"]
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(known))
    except OSError:
        pass
    return known[ref]


def _assistant_text(data: dict) -> str:
    parts: list[str] = []
    for msg in data.get("messages", []):
        if msg.get("message_type") != "assistant_message":
            continue
        content = msg.get("content")
        if isinstance(content, str):
            parts.append(content)
        elif isinstance(content, list):
            parts.extend(p.get("text", "") for p in content if isinstance(p, dict))
    return "\n".join(p for p in parts if p).strip()


def _cap(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 20].rstrip() + "\n[...truncated]"


def _prepare(cfg: Config, cwd: str) -> tuple[str, str] | Result:
    """Return (agent_ref, key), or a failed Result explaining why we can't call Letta."""
    agent_ref = cfg.agent_for(cwd)
    if not agent_ref:
        return Result(False, reason="no agent configured (plugin setting 'agent' or LETTA_AGENT_ID)")
    if reason := _Breaker(cfg).open_reason():
        return Result(False, reason=reason)
    key, _ = cfg.resolve_api_key()  # after the breaker check: no Keychain call while cooling down
    if not key:
        return Result(False, reason="no API key (env, config.env or Keychain)")
    return agent_ref, key


def _converse(cfg: Config, key: str, agent: str, conv_id: str, text: str,
              description: str, deadline: float) -> tuple[str, dict]:
    """Send `text` into conv_id, or into a new conversation if conv_id is empty/unknown."""
    if conv_id:
        try:
            reply = _post(cfg, key, f"/v1/conversations/{urllib.parse.quote(conv_id)}/messages",
                          {"input": text, "streaming": False}, deadline - time.monotonic())
            return conv_id, reply
        except _Error as e:
            if "HTTP 404" not in str(e):
                raise
    conv = _post(cfg, key, "/v1/conversations/?" + urllib.parse.urlencode({"agent_id": agent}),
                 {"description": description}, deadline - time.monotonic())
    conv_id = conv.get("id", "")
    if not conv_id:
        raise _Error("conversation create returned no id")
    reply = _post(cfg, key, f"/v1/conversations/{urllib.parse.quote(conv_id)}/messages",
                  {"input": text, "streaming": False}, deadline - time.monotonic())
    return conv_id, reply


def _call(cfg: Config, cwd: str, text: str, description: str, timeout: float,
          conv_id: str = "", agent_id: str = "") -> Result:
    prep = _prepare(cfg, cwd)
    if isinstance(prep, Result):
        return prep
    agent_ref, key = prep
    breaker = _Breaker(cfg)
    deadline = time.monotonic() + timeout
    agent = agent_id or agent_ref
    try:
        agent = resolve_agent(cfg, key, agent, deadline - time.monotonic())
        conv_id, reply = _converse(cfg, key, agent, conv_id, text, description, deadline)
    except _Error as e:
        breaker.trip(str(e))
        return Result(False, reason=str(e), agent_id=agent)
    breaker.reset()
    return Result(True, text=_assistant_text(reply), agent_id=agent, conversation_id=conv_id)


def _git(cwd: str, *args: str) -> str:
    try:
        out = subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, timeout=2)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return out.stdout.strip() if out.returncode == 0 else ""


def normalize_remote(url: str) -> str:
    """git@github.com:o/r.git, https://user:tok@github.com/o/r.git -> github.com/o/r"""
    u = url.strip()
    if not u:
        return ""
    if "://" in u:
        u = u.split("://", 1)[1]
        u = u.split("@", 1)[1] if "@" in u.split("/", 1)[0] else u  # drop credentials
    elif "@" in u and ":" in u:  # scp-like: git@host:owner/repo
        host, path = u.split("@", 1)[1].split(":", 1)
        u = f"{host}/{path}"
    u = u.rstrip("/")
    return u[:-4] if u.endswith(".git") else u


def repo_identity(cwd: str) -> tuple[str, str]:
    """(path-independent repository id, local repo root) for cwd.

    The id is what Letta sees: the origin remote (github.com/owner/repo), or the
    repository's name when it has no remote. Local paths differ between machines
    (the user's Mac, a VM), so they are never sent. ("", "") outside a repository.
    """
    if not cwd:
        return "", ""
    root = _git(cwd, "rev-parse", "--show-toplevel")
    if not root:
        return "", ""
    remote = normalize_remote(_git(cwd, "remote", "get-url", "origin"))
    return (remote or f"{os.path.basename(root)} (local repository, no remote)"), root


def git_branch(cwd: str) -> str:
    """Current branch of the repository at cwd, or "" (not a repo, detached, git missing)."""
    if not cwd:
        return ""
    return _git(cwd, "symbolic-ref", "--quiet", "--short", "HEAD")


def brief(cfg: Config, task: str, cwd: str = "") -> Result:
    """Offer the request to Letta; it replies SKIP or a short brief. Opens the task's thread."""
    msg = prompts.BRIEF_TEMPLATE.format(
        harness=cfg.harness, max_words=cfg.max_words, skip=prompts.SKIP,
        task=task.strip()[:4000], repo=repo_identity(cwd)[0] or "(not in a git repository)",
        branch=git_branch(cwd) or "(none)",
    )
    res = _call(cfg, cwd, msg, f"letta-context task ({cfg.harness})", cfg.timeout)
    if res.ok:
        # Letta decides relevance: SKIP (or similar) means inject nothing.
        res.text = "" if prompts.is_skip(res.text) else _cap(res.text, cfg.max_chars)
    return res


def report(cfg: Config, digest: str, cwd: str = "", conv_id: str = "", agent_id: str = "",
           repo: str = "", branch: str = "") -> Result:
    """Send an end-of-session digest so the main assistant stays in the loop.

    Goes into the task's conversation when known, else a new one. Not latency-sensitive:
    it runs in a detached process after the session ends.
    """
    msg = prompts.REPORT_TEMPLATE.format(harness=cfg.harness, repo=repo or "(not in a git repository)",
                                         branch=branch or "(none)", digest=digest)
    return _call(cfg, cwd, msg, f"letta-context report ({cfg.harness})", max(cfg.timeout, 90),
                 conv_id=conv_id, agent_id=agent_id)
