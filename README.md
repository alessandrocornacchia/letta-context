# letta-context

Lets coding agents consult your Letta memory agent for context that isn't in the repo:

- **Automatically at task start**: a hook sends the first substantive prompt of a
  session to Letta and adds a short brief (decisions, preferences, gotchas, open
  questions) to the context.
- **On demand mid-task**: a skill tells the model when and how to ask Letta, through
  Letta's own MCP server (`send_agent_message`).
- **Never blocking**: 30 s limit, a 5-minute back-off after a failure, and the hook
  always exits cleanly.

No custom MCP server and no dependencies beyond Python 3.10's standard library.

## Install

You need Letta's MCP server connected in your harness (Claude Code:
`claude mcp add --transport http letta https://api.letta.com/mcp`, then `/mcp` to
sign in) and, for the automatic brief, a Letta API key in `LETTA_API_KEY` or the macOS
Keychain:

```sh
security add-generic-password -a "$USER" -s LETTA_API_KEY -w   # prompts for the key
```

### Claude Code (skill + hooks)

```
/plugin install letta-context --marketplace alessandrocornacchia/letta-context
```

or, on older versions:

```
/plugin marketplace add alessandrocornacchia/letta-context
/plugin install letta-context@letta-context
```

Claude Code then asks for the plugin settings:

| Setting | Meaning |
|---|---|
| **Letta agent** | Default agent, by name (`NIKA-dev`) or id (`agent-…`). |
| **Per-directory agents** | Optional `word=agent,…`: use another agent when the cwd contains `word`. |
| **Brief at task start** | Turn the automatic brief on or off. |
| **Keychain service** | Keychain entry holding the API key (default `LETTA_API_KEY`). |

Change them later from `/plugin`. Not sure which agents your key can see? Run
`python3 ~/.claude/plugins/cache/letta-context/letta-context/*/bin/letta-bridge setup --list`.

### Codex (skill)

```sh
codex plugin marketplace add alessandrocornacchia/letta-context
codex plugin add letta-context@letta-context
```

Codex plugins can't carry hooks, so the model briefs itself through the skill. Pick
the agent once with `letta-bridge setup` (writes `~/.config/letta-bridge/config.env`,
which the skill reads), or let the skill ask you the first time.

Optional automatic brief: add a `UserPromptSubmit` hook running
`python3 <repo>/bin/letta-bridge hook --format codex` (see `adapters/codex/`).

### Any other agent (skill)

```sh
npx skills add alessandrocornacchia/letta-context
```

Installs the skill into the agents `skills` supports (Cursor, Gemini CLI, …).
Connect Letta's MCP server there too. For Antigravity see `adapters/antigravity/`.

## How the agent is chosen

| Where you set it | Read by |
|---|---|
| Claude Code plugin settings | both hooks; the session-start hook tells the model |
| `~/.config/letta-bridge/config.env` (`letta-bridge setup`) | the hook outside the plugin, and the skill |
| neither | the skill lists your agents and asks you once |

Precedence: `LETTA_*` environment variables > plugin settings > `config.env`.

The hook uses your API key; the skill uses the MCP server's sign-in. They can see
different agents (an API key may be scoped to one project). Choose an agent both can
see: `letta-bridge setup --list` shows what the key sees.

## Layout

| Path | What |
|---|---|
| `.claude-plugin/plugin.json` | Claude Code plugin: skill, hooks, settings (`userConfig`). |
| `.claude-plugin/marketplace.json` | Marketplace (Claude Code and Codex both read it). |
| `.codex-plugin/plugin.json` | Codex plugin (skill only). |
| `skills/letta-context/SKILL.md` | The skill. |
| `hooks/hooks.json` | `SessionStart` (announce agent) + `UserPromptSubmit` (brief). |
| `bin/letta-bridge` | Runs the bridge from the plugin folder, no install. |
| `src/letta_bridge/` | Hook, REST client, config, `setup`. |
| `tests/` | `python3 -m unittest discover -s tests` |

## Behaviour

- The brief fires on the first prompt of a session that is ≥ 25 characters and isn't a
  `/`, `!` or `#` command. Each brief is a new Letta conversation: it shares the
  agent's memory but stays out of your main chat thread.
- Replies are capped at 2500 characters and fenced in `<letta-context>` as background
  that may be stale; your instructions and the code win.
- The hook sends your first prompt and cwd to Letta.
- `LETTA_BRIDGE_DEBUG=1` prints skip reasons to stderr; `letta-bridge status --ping`
  runs one real brief.
