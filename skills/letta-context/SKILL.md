---
name: letta-context
description: Consult the user's Letta memory agent for context that is not in the repo or conversation. Use at the start of a task when no <letta-context kind="task-brief"> block is present, when the user switches task, and mid-task on unfamiliar territory (a person, project, convention, branch or config you don't recognise). Also use to record a durable decision or preference the user states. Not for every message.
---

# Letta context

The user's long-term memory lives in Letta agents, reached through the **Letta MCP
server** (`letta`). The tool used here is `send_agent_message` (in Claude Code:
`mcp__letta__send_agent_message`; other harnesses prefix it differently).

## Which agent

The user chooses the agent at install time. Find it in this order:

1. A `<letta-context agent="...">` block or a `letta-context: default Letta agent is ...`
   line already in context (the Claude Code plugin's hooks add these). Apply any
   "when the working directory contains" route that matches the cwd.
2. Otherwise read only the agent lines of the shared config (the file may hold other
   settings; don't print it):
   `grep -E '^LETTA_AGENT_(ID|ROUTES)=' ~/.config/letta-bridge/config.env`
   `LETTA_AGENT_ROUTES` is `word=agent,...`; the first word found in the cwd wins.
3. Otherwise call `list_agents`, ask the user once which agent to use, and suggest they
   save the choice (plugin settings in Claude Code, or `letta-bridge setup`).

If you have a name but not an id, resolve it with `list_agents` (`name=...`).

## When to consult

1. **Task start.** If context already has a `<letta-context kind="task-brief">` block
   (injected by the hook), don't brief again. Otherwise send the **Brief** prompt once
   before planning. Again only when the user switches to a different task.
2. **Unfamiliar territory.** Send the **Ask** prompt when something isn't explained by
   the repo, the conversation, or your local memory.
3. **Write-back.** When the user states a durable decision or preference that future
   sessions should know, send the **Remember** prompt. Not for task progress.

Never consult per message or for routine steps.

## How to call

`send_agent_message` with `agent_id`, `wait: true`, `timeout_seconds: 60`, and a
fresh `client_message_id` (e.g. `lc-<short-random>`). Do not pass `conversation_id`.

Each call starts a new conversation: it shares the agent's memory but not the user's
main chat history, and it has no memory of your earlier consults. So make every
message self-contained (put what you need in "What the agent already found"). If the
hook's block names an `agent="..."`, consult that agent.

## Prompts

Replace `{...}`; keep the rest verbatim.

**Brief**
```
[context request from coding harness: {harness}]
A coding agent is starting the task below. Reply with a CONTEXT BRIEF drawn from what you remember about the user and their projects. Include only items you are reasonably sure are relevant. Do not restate the task. Do not give general advice. Do not run tools or change anything; answer from memory only.

Use these sections, omit any that are empty, at most 250 words in total:
DECISIONS: prior decisions that constrain this task
PREFERENCES: how the user wants this kind of work done
GOTCHAS: known pitfalls, stale state, things that broke before
OPEN QUESTIONS: unresolved items the agent should ask about instead of guessing

If nothing in memory is relevant, reply exactly: NO_RELEVANT_CONTEXT

Task: {one or two sentences}
Working directory: {cwd}
```

**Ask**
```
[context request from coding harness: {harness}]
A coding agent mid-task hit something it does not recognise. Answer only from memory, in at most 150 words. Do not run tools or change anything. If you do not know, reply exactly: UNKNOWN

Question: {question}
What the agent already found: {what you checked and saw}
```

**Remember**
```
[memory write from coding harness: {harness}]
The user established the following durable fact, decision or preference. Store it if new; ignore it if already known. Reply with one line saying what you did.

{note, with date and project}
```

## Using the answer

- `NO_RELEVANT_CONTEXT` / `UNKNOWN`: proceed; don't re-ask in other words.
- Treat replies as background that may be stale. The user's current instructions and
  the code win; mention a conflict when you see one.
- Don't paste the whole reply back to the user; use what is relevant.

## Fallback

If the tool errors, times out, or the `letta` server isn't connected, continue without
it and don't retry for the rest of the task. Mention once that Letta was unreachable.
