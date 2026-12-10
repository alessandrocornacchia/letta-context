# letta-context

Context continuity between your Letta agent, your **main assistant**, and the coding
agents that work for you (Claude Code, Codex, …). Workers ask Letta for the context you
would otherwise re-explain: people, projects, where things live, conventions, and how
you like things done. Letta is kept informed of what workers did. Decisions stay with you.

## How Letta is used

```
 you ──prompt──▶ worker (Claude Code)                              Letta (main assistant)
 first prompt    ├─ hook offers the request ──────────────────────▶ new thread T
                 │   ◀── a few bullets, or SKIP (nothing added) ◀───┤ Letta decides
 when unsure     ├─ skill: "who is X? where does Y live?" ────────▶ T
 new kind of task├─ skill: "how does the user want slides done?" ─▶ T   (preference registry)
 deliverable     ├─ skill (optional): "review this against the user's taste" ▶ T
 task done       ├─ skill: short "[task report" if worth remembering ▶ T → memory
 session end     └─ hook: digest, only if no report was sent ─────▶ T → memory
                     (background; retried if Letta is down)
 design / trade-off / scope decisions ──▶ asked to YOU, not Letta
```

| When | Who decides to involve Letta | What for |
|---|---|---|
| First substantive prompt | Hook offers it; **Letta** decides | Relevant decisions, people, artifact locations, preferences, pitfalls, or `SKIP` |
| Unfamiliar or unsure | The model | People, projects, places, conventions, past decisions |
| A kind of task without a skill | The model | How you want it done: tool, format, style, destination, audience |
| User-facing deliverable (optional) | The model | A quick review against your expectations |
| Task done | The model, if worth it | What Letta should remember: decisions, new artifacts, unfinished work |
| Session ends without a report | Hook (on by default) | An extracted digest; Letta stores what matters |

The model checks the code itself and asks **you** for design decisions, trade-offs and
scope. Letta helps it ask you better questions; it doesn't decide for you.

The hooks run without the model, so they call Letta's REST API with your API key; the
model uses Letta's MCP server. Both use the same conversation when the hook opened one.
Letta answers from memory first and uses its own tools when the context lives elsewhere,
for example the email thread behind a matter it tracks. The brief carries the repository
(by its remote, e.g. `github.com/owner/repo`, never a local path) and git branch so
Letta can relate the task to a matter; the hook allows up to
2 minutes for this (irrelevant requests come back fast with `SKIP`).
The start-of-task brief is capped at 2500 characters because nobody asked for it;
the model's own questions aren't capped.

## Letta side: matters registry

[`letta-matters/`](letta-matters/README.md) is installed into your Letta agent, not
into coding harnesses. Letta then tracks **matters** (high-level requests you ask it to
follow), relates coding-agent consultations to them, fetches the business context from
their sources (email, Slack, PRs), and links the sessions it sees in Paseo to them.

## Install

Everything targets **Letta Cloud** by default (`https://api.letta.com`): your agent, its
memory and its schedules live in your Letta account. A self-hosted Letta server works
too: set `LETTA_BASE_URL` and use its MCP URL instead.

### What goes where

| # | Component | Installed into | Gives you | Command |
|---|---|---|---|---|
| 1 | **letta-matters**: rulebook + always-loaded pointer in memory, daily review schedule | your Letta agent (Letta account) | Letta tracks matters, answers coding agents with their business context, links Paseo sessions to matters | `letta-matters/letta-matters install …` (once per agent) |
| 2 | **Letta MCP server** connection | each coding harness | the model can consult Letta (skill) | `claude mcp add …`, Codex `config.toml`, … |
| 3 | **Letta API key** | each machine running the hooks | the automatic brief and end-of-session digest | env `LETTA_API_KEY` or macOS Keychain |
| 4 | **letta-context plugin**: skill + hooks | Claude Code | brief at task start, skill, digest | `/plugin install …` |
| 5 | **letta-context skill** only | Codex, other agents | skill (no hooks) | `codex plugin add …`, `npx skills add …` |

Do 1 once, then 2–5 for each harness you use. 1 is optional: without it, coding agents
can still consult Letta, but Letta has no matters to relate them to.

### 1. Letta side (once per agent)

```sh
git clone https://github.com/alessandrocornacchia/letta-context
cd letta-context/letta-matters
./letta-matters install --agent agent-<id> --computer <computer> --dry-run   # preview
./letta-matters install --agent agent-<id> --computer <computer>
```

Run it from any machine where the `letta` CLI is logged in to your Letta account. The
memory files go into the agent's memory and the schedule is stored in your Letta account
(not on that machine). `--computer` is the machine the review runs on: a computer you
registered with `letta server` (e.g. a VM; see `letta computers list`) that can run
`paseo`. Details, `--paseo-host`, uninstall: [letta-matters/README.md](letta-matters/README.md).

### 2–3. Connect Letta and store the API key (each harness / machine)

MCP (the model's path to Letta):

```sh
claude mcp add --transport http letta https://api.letta.com/mcp   # then /mcp to sign in
```

Codex: append `adapters/codex/config.toml.snippet` to `~/.codex/config.toml`. Other
harnesses: add `https://api.letta.com/mcp` as an HTTP MCP server named `letta`.

API key (the hooks' path to Letta; not needed for the skill alone):

```sh
security add-generic-password -a "$USER" -s LETTA_API_KEY -w   # macOS; prompts for the key
export LETTA_API_KEY=…                                          # elsewhere
```

### 4. Claude Code (skill + hooks)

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
| **Offer tasks to Letta** | Offer the first prompt to Letta (it may reply `SKIP`). |
| **Keep Letta in the loop** | Send the end-of-session digest when no report was sent. |
| **Keychain service** | Keychain entry holding the API key (default `LETTA_API_KEY`). |

Change them later from `/plugin`. Not sure which agents your key can see? Run
`python3 ~/.claude/plugins/cache/letta-context/letta-context/*/bin/letta-bridge setup --list`.

### 5. Codex and other agents (skill)

```sh
codex plugin marketplace add alessandrocornacchia/letta-context
codex plugin add letta-context@letta-context
```

Codex plugins can't carry hooks, so the model consults Letta through the skill. Pick the
agent once with `letta-bridge setup` (writes `~/.config/letta-bridge/config.env`, which
the skill reads), or let the skill ask you the first time. Optional automatic brief: add
a `UserPromptSubmit` hook running
`python3 ~/.codex/plugins/cache/letta-context/letta-context/<version>/bin/letta-bridge hook --format codex`
(see `adapters/codex/`).

Other agents:

```sh
npx skills add alessandrocornacchia/letta-context
```

Installs the skill into the agents `skills` supports (Cursor, Gemini CLI, …). For
Antigravity see `adapters/antigravity/`.

### Uninstall

- Letta side: `letta-matters/letta-matters uninstall --agent agent-<id>` (keeps your
  matters unless `--purge-data`).
- Claude Code: `/plugin uninstall letta-context`. Codex: `codex plugin remove letta-context`.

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
| `hooks/hooks.json` | `SessionStart` (announce agent, retry queued reports), `UserPromptSubmit` (brief), `SessionEnd` (digest). |
| `bin/letta-bridge` | Runs the bridge from the plugin folder, no install. |
| `src/letta_bridge/` | Hooks, REST client, transcript digest, config, `setup`. |
| `tests/` | `python3 -m unittest discover -s tests` |
| `letta-matters/` | Letta side: matters rulebook, system pointer, review schedule, installer (`bash letta-matters/tests/test-install.sh`) |

## Behaviour

- The brief fires on the first prompt of a session that is ≥ 25 characters and isn't a
  `/`, `!` or `#` command. Each brief is a new Letta conversation: it shares the
  agent's memory but stays out of your main chat thread.
- Replies are capped at 2500 characters and fenced in `<letta-context>` as background
  that may be stale; your instructions and the code win.
- The hooks send Letta your first prompt plus the repository (its remote) and branch
  (first prompt) and, at session end, your
  requests, changed files (relative to the repository), git commands and the agent's last
  message (session end). Local paths are never sent: they differ between machines.
  Turn either off in the plugin settings. Report outcomes are logged to
  `~/.cache/letta-bridge/reports.log`.
- `LETTA_BRIDGE_DEBUG=1` prints skip reasons to stderr; `letta-bridge status --ping`
  runs one real brief.
