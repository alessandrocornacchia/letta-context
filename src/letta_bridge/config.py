"""Configuration. Precedence: LETTA_* env > Claude Code plugin settings > config.env > defaults.

Keeping the key in ~/.config/letta-bridge/config.env (chmod 600) means no harness
settings file has to hold it.
"""

from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_ENV_FILE = Path.home() / ".config" / "letta-bridge" / "config.env"


def _load_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    try:
        text = path.read_text()
    except OSError:
        return values
    for raw in text.splitlines():
        line = raw.split(" #", 1)[0].strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key = key.strip().removeprefix("export ").strip()
        values[key] = val.strip().strip('"').strip("'")
    return values


def _parse_routes(spec: str) -> list[tuple[str, str]]:
    """'nika=NIKA-dev,other=agent-2' -> [('nika','NIKA-dev'), ...]; matched against cwd. Values: name or id."""
    routes = []
    for item in spec.split(","):
        needle, _, agent = item.partition("=")
        if needle.strip() and agent.strip():
            routes.append((needle.strip().lower(), agent.strip()))
    return routes


@dataclass(frozen=True)
class Config:
    base_url: str
    api_key: str | None
    agent_id: str | None  # default agent: id (agent-...) or name
    routes: list[tuple[str, str]] = field(default_factory=list)
    harness: str = "unknown"
    auto_brief: bool = True
    report: bool = True  # send an end-of-session digest to Letta
    timeout: float = 120.0  # seconds, whole consult; Letta may use tools (email, Slack) to answer
    max_chars: int = 2500  # hard cap on injected text
    max_words: int = 250  # length requested from the agent
    min_prompt_chars: int = 25  # shorter prompts never trigger a brief
    cooldown_s: int = 300  # circuit-breaker window after a failure
    state_dir: Path = Path.home() / ".cache" / "letta-bridge"
    keychain_service: str = "LETTA_API_KEY"  # macOS Keychain generic-password service

    def resolve_api_key(self) -> tuple[str | None, str]:
        """Key from env/config.env, else the macOS Keychain. Returns (key, source)."""
        if self.api_key:
            return self.api_key, "env/config.env"
        if sys.platform != "darwin" or not self.keychain_service:
            return None, "missing"
        try:
            out = subprocess.run(
                ["/usr/bin/security", "find-generic-password",
                 "-a", os.environ.get("USER", ""), "-s", self.keychain_service, "-w"],
                capture_output=True, text=True, timeout=3,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None, "keychain error"
        key = out.stdout.strip()
        return (key, "keychain") if out.returncode == 0 and key else (None, "missing")

    def agent_for(self, cwd: str) -> str | None:
        low = cwd.lower()
        for needle, agent in self.routes:
            if needle in low:
                return agent
        return self.agent_id

    @classmethod
    def load(cls) -> "Config":
        env_file = Path(os.environ.get("LETTA_BRIDGE_ENV_FILE", DEFAULT_ENV_FILE))
        file_vals = _load_env_file(env_file)

        def get(key: str, default: str = "", option: str = "") -> str:
            # explicit LETTA_* env > Claude Code plugin setting > config.env > default
            plugin_val = os.environ.get(f"CLAUDE_PLUGIN_OPTION_{option}") if option else None
            return os.environ.get(key) or plugin_val or file_vals.get(key) or default

        in_plugin = bool(os.environ.get("CLAUDE_PLUGIN_ROOT"))

        return cls(
            base_url=get("LETTA_BASE_URL", "https://api.letta.com").rstrip("/"),
            api_key=get("LETTA_API_KEY") or None,
            agent_id=get("LETTA_AGENT_ID", option="AGENT") or None,
            routes=_parse_routes(get("LETTA_AGENT_ROUTES", option="ROUTES")),
            harness=get("LETTA_HARNESS", "claude-code" if in_plugin else "unknown"),
            report=get("LETTA_REPORT", "true", option="REPORT").lower() not in {"0", "false", "no", "off"},
            auto_brief=get("LETTA_AUTO_BRIEF", "true", option="AUTO_BRIEF").lower() not in {"0", "false", "no", "off"},
            timeout=float(get("LETTA_TIMEOUT", "120")),
            max_chars=int(get("LETTA_MAX_CHARS", "2500")),
            max_words=int(get("LETTA_MAX_WORDS", "250")),
            min_prompt_chars=int(get("LETTA_MIN_PROMPT_CHARS", "25")),
            cooldown_s=int(get("LETTA_COOLDOWN_S", "300")),
            state_dir=Path(get("LETTA_BRIDGE_STATE_DIR", str(Path.home() / ".cache" / "letta-bridge"))),
            keychain_service=get("LETTA_KEYCHAIN_SERVICE", "LETTA_API_KEY", option="KEYCHAIN_SERVICE"),
        )
