"""`letta-bridge setup`: list the agents your API key can see, and (for harnesses
without plugin settings, e.g. Codex) record the choice in config.env.

In Claude Code you don't need this: set the agent in the plugin's settings.
The API key is never written: it stays in env or the macOS Keychain.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from . import client
from .config import DEFAULT_ENV_FILE, Config

_MANAGED = ("LETTA_AGENT_ID", "LETTA_AGENT_ROUTES")


def _pick(agents: list[dict], answer: str) -> dict | None:
    answer = answer.strip()
    if answer.isdigit() and 1 <= int(answer) <= len(agents):
        return agents[int(answer) - 1]
    return next((a for a in agents if answer in (a["id"], a.get("name"))), None)


def write_env(path: Path, default_id: str, routes: list[tuple[str, str]]) -> None:
    """Replace only the agent lines; keep everything else in the file."""
    lines = path.read_text().splitlines() if path.exists() else [
        "# letta-context config for harnesses without plugin settings.",
        "# The API key is read from env LETTA_API_KEY or the macOS Keychain (service LETTA_API_KEY).",
    ]
    lines = [l for l in lines if not re.match(rf"\s*(export\s+)?({'|'.join(_MANAGED)})\s*=", l)]
    lines.append(f"LETTA_AGENT_ID={default_id}")
    if routes:
        lines.append("LETTA_AGENT_ROUTES=" + ",".join(f"{n}={a}" for n, a in routes))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n")
    os.chmod(path, 0o600)


def run(agent: str | None, route_args: list[str], list_only: bool = False) -> int:
    cfg = Config.load()
    key, source = cfg.resolve_api_key()
    if not key:
        print(f"No Letta API key: set LETTA_API_KEY or add it to the Keychain "
              f"(security add-generic-password -a \"$USER\" -s {cfg.keychain_service} -w).")
        return 1
    try:
        agents = client.list_agents(cfg, key)
    except client._Error as e:
        print(f"Could not list agents: {e}")
        return 1
    if not agents:
        print("This API key can't see any agents. Check its project/permissions in Letta.")
        return 1

    print(f"Agents visible to the API key (from {source}):")
    for i, a in enumerate(agents, 1):
        print(f"  {i}. {a.get('name', ''):<20} {a['id']}  {(a.get('description') or '').strip()[:60]}")
    if list_only:
        return 0
    print("\nIn Claude Code, set the agent in the plugin's settings instead (/plugin).")
    print("This writes ~/.config/letta-bridge/config.env for other harnesses.\n")

    interactive = agent is None
    default = _pick(agents, agent if agent else input("Default agent (number, name or id): "))
    if not default:
        print("Not one of the listed agents.")
        return 1
    pairs = list(route_args)
    if interactive:
        while (line := input("Route <word>=<agent>, empty to finish: ").strip()):
            pairs.append(line)
    routes = []
    for pair in pairs:
        word, _, who = pair.partition("=")
        target = _pick(agents, who)
        if not word.strip() or not target:
            print(f"Skipping route '{pair}': expected <word>=<listed agent>.")
            continue
        routes.append((word.strip().lower(), target["id"]))

    env_path = Path(os.environ.get("LETTA_BRIDGE_ENV_FILE", DEFAULT_ENV_FILE))
    write_env(env_path, default["id"], routes)
    print(f"Wrote {env_path}: default {default.get('name')}"
          + "".join(f"; '{n}' -> {a}" for n, a in routes))
    return 0
