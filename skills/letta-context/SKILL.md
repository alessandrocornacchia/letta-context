---
name: letta-context
description: Use the user's Letta agent (their main assistant and long-term memory) for context continuity. Consult it when you're missing context the repo and conversation can't give you — people, projects, where artifacts live or should go, conventions, and how the user likes this kind of work done (style, format, communication) — especially before a kind of task you have no skill for (slides, documents, emails). Optionally ask it to review a user-facing deliverable. Keep it informed of notable outcomes. Not for design or implementation decisions (ask the user) and not for every message.
---

# Letta context

Letta is the user's **main assistant**. It remembers their projects, people, places,
conventions and preferences across sessions and tools. You are a worker on one task.
Use Letta for **context continuity**: the things the user would otherwise have to
re-explain. Reach it through the **Letta MCP server** (`letta`), tool
`send_agent_message` (Claude Code: `mcp__letta__send_agent_message`).

## Who answers what

| Question is about… | Ask |
|---|---|
| The code, the repo, the docs, the current state | **Check yourself** |
| People, projects, past decisions, where artifacts live or should go, conventions | **Letta** |
| How the user wants this done: style, format, tone, audience, tools, destinations | **Letta** |
| Choices that are the user's to make: design, trade-offs, scope, priorities, anything irreversible | **The user** |
| Implementation choices with a sensible default | **Decide**, and mention it |

Letta can help you ask the user a better question ("they usually want X; confirm?"),
but it doesn't decide for them.

## When to consult

Use judgment. Good moments:

- **The hook's brief.** At the first prompt the plugin offers the request to Letta. If a
  `<letta-context kind="task-brief">` block appears, use it; if nothing appears, Letta
  had nothing to add. Don't brief again yourself unless the task changes.
- **Unfamiliar or unsure.** A name, project, path, branch or convention you don't
  recognise, or a point where you'd otherwise guess about the user's context.
- **Before a kind of task you have no skill for.** Treat Letta as a registry of how the
  user does things. "I need to make slides for X: what format (Google Slides,
  Beamer…), what style, where should the file go, who is the audience?" One question
  up front beats redoing the deliverable.
- **Review (optional).** For user-facing deliverables (slides, documents, emails, PR
  descriptions) where the user's taste matters: a quick check against what Letta
  knows of their expectations, like asking a supervisor. Skip it for routine code.

Don't consult for routine steps, for things you can check, or every message.

## How to talk to Letta

Write naturally: say who you are, what you're doing, what you need, what you already
know. Short is fine. Name the **repository and git branch**: the repository by its
remote (`github.com/owner/repo`, from `git remote get-url origin`), never by a local path,
since paths differ between the user's machines. Letta uses them to relate your task to a
matter it tracks (a request the user asked it to follow). Outside a repository, just say
what the task is.

Letta looks in its memory first and uses its own tools when the answer lives elsewhere:
the email thread behind a request, Slack, PRs, earlier sessions. So you can ask for the
business context of your task, not just facts it remembers. Some shapes that work:

> I'm a coding agent in {github.com/owner/repo} on branch {branch}, working on {task}. What is the
> request behind this: who asked, what do they need, what's been agreed? Check the
> sources if you need to.

> I'm a coding agent working on {task} in {github.com/owner/repo}. Who is {name} and how do they relate to
> this project? Say how you know, and if you're unsure, say so.

> I'm about to prepare slides on {topic} for {occasion}. I have no skill for this. How
> does the user like slides done: tool, template or style, length, where to save
> them, anything to avoid?

> Review request: I made {deliverable} for {purpose}. {key content or excerpt, since you
> can't see files}. Does this match what the user expects? Only flag what they'd care
> about.

Follow up when an answer is vague or matters to what you'll do ("does that still hold
after the migration?"). If the hook's brief or an answer names a matter, ask Letta for
the details you need: it can read the sources. Stop when you have enough or Letta
doesn't know.

**Thread.** Keep one Letta conversation per task, so Letta sees the whole exchange:
- If the hook's block has `conversation="conv-..."`, continue it: pass
  `conversation_id` and no `agent_id`.
- Otherwise pass `agent_id`, then reuse the returned `conversation_id`.
- On "Conversation not found", start a new one with a one-line recap.

Use `wait: true`, `timeout_seconds: 110`, and a fresh `client_message_id`
(`lc-<short-random>`). Letta may take a few minutes when it reads email or Slack: if the
call returns before the reply, don't resend; wait for the same reply with `get_reply`
(`conversation_id`, `client_message_id`, `wait: true`), up to two more times.

## Which agent

Look in this order: an `agent="..."` or "default Letta agent is …" line already in
context (added by the plugin; apply any directory route); else
`grep -E '^LETTA_AGENT_(ID|ROUTES)=' ~/.config/letta-bridge/config.env` (only those
lines); else `list_agents` and ask the user once. Resolve names with `list_agents`.

## Keeping Letta informed

Letta should know what workers did. When a task ends with something worth
remembering (a decision the user made, a new artifact and where it lives, a changed
convention, unfinished work), tell Letta in the task's thread in a few lines, starting
with `[task report` so the plugin doesn't send its automatic digest too. Skip it for
trivial work; the plugin's end-of-session digest covers what you don't report.

## Using the answers

- Letta's memory can be stale or wrong. Verify what you'll act on; the user's current
  instructions and the code win. Mention a conflict when you see one.
- "Don't know" is a fine answer: move on, or ask the user.
- Use what's relevant; don't relay Letta's replies wholesale.

## If Letta is unreachable

Continue without it, don't retry for the rest of the task, and mention it once.
