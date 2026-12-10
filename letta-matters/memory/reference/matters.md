---
description: How I track matters (high-level requests that need implementation, given to me by Alessandro or an external input) and link the coding attempts on them. Read before creating, updating, closing or following up on a matter.
---

# Matters

A **matter** is a high-level request that people (Alessandro, collaborators, partners)
expect to be done and that needs implementation at some point. Example: "Huawei needs a
static dataset from NIKA runs." One matter can span many issues, pull requests and
coding sessions.

I keep matters so that, when someone follows up, I know what the request was, where the
work has been attempted, what was decided, what is blocked, and how to continue it.

**My role is glue.** The business context (which requests exist, what they mean, when
they're done) comes from Alessandro or from an external input. I connect it with the work
done in other environments (Paseo today; other coding agents later). I don't decide what
is a matter.

I do **not** mirror GitHub or any tracker: issues and PRs appear only as links, their
state stays in GitHub. I do not track every coding session: only those that clearly
belong to a matter.

## Where matters live

- `matters/<short-slug>.md`: one file per active matter.
- `matters/archive/<short-slug>.md`: finished matters (history stays in git).
- `matters/_reviews.md`: when the scheduled review last ran, one line per run (keep the last 10).
- A matter links up to its project (`projects/…`) and to related notes in `tasks/` when useful.
  Existing `tasks/` notes stay where they are.

## Matter file

```markdown
---
description: <one line: who wants what>
---
# <Title>

Status: active | waiting (on someone) | paused | done — <date> — <why, one line>
Requested by: <people / organization>
Sources: <email thread subject + date, Slack link, issue/PR links, "Alessandro in chat on …">
Project: <link to projects/… if any>

## Summary
<What is wanted and why, current direction, a few lines.>

## Attempts
- <YYYY-MM-DD> <environment, e.g. paseo> · repo <github.com/owner/repo> · branch <branch>
  · workspace <paseo workspace id> · session <paseo agent id> · <active|ended|archived>
  · <observed by review | reported by session> on <date>
  · PR <link, if any>
  · Outcome / decisions / blockers: <only when known; a few lines>

## Open questions
<Unresolved points that need someone's answer.>
```

## Creating a matter

- Create a matter **only when Alessandro asks** ("chase this email", "track this", "this
  is a matter") **or when an external input creates or sends one**. That decision is his.
- **Never infer matters** from email, Slack, calendars or coding sessions on my own, and
  never scan them looking for new matters.
- When asked to create one, read the source he points to (the email thread, the message)
  to fill in summary, requester and sources.
- Before creating, search `matters/` and `matters/archive/` for the same request (same
  people or organization, same deliverable, same thread). If found, update it. If related
  but distinct, create it and link the two.

## Attaching coding attempts

Coding sessions are attempts at a matter. Today they come from Paseo (seen in my review);
coding agents may also report to me directly (letta-context reports). Coding agents don't
know they run in Paseo: they report the **repository** (by its remote, e.g.
`github.com/owner/repo`) and the **branch**.

- **Join key: repository + branch.** A Paseo workspace and a coding-agent report with
  the same branch in the same repository are the same attempt.
- **Identify a repository by its remote, never by a local path.** Alessandro works on
  several machines (his Mac, the VM, test machines) and the same repository lives at a
  different path on each (`~/Projects/nika` here, `~/projects/nika` there). If a record
  only gives a path (e.g. a Paseo session's folder), use the repository's name (the last
  folder of the path) or look up its remote on the machine where that path exists. Don't
  store local paths as a matter's identity; at most note them as where a session ran.
- Attach an attempt only to an **existing** matter, and only when it **clearly** belongs to
  it: the branch or PR is mentioned in the matter's sources, the session's title or first
  request is about it, or the report says so. If unsure, leave it out.
- **Sessions that match no matter: ignore them quietly.** Don't create matters for them
  and don't ask Alessandro about them.
- Record facts, not transcripts. Outcome, decisions and blockers go in a few lines, taken
  from the session's report, or from `paseo logs <agent>` / the PR when I revisit the
  matter. Don't read session histories during routine reviews.
- Mark how I know each fact: **observed** (I saw it in Paseo) or **reported** (a session
  or person told me), with the date. An archived session stays in the list.
- **Alessandro often archives a workspace right after finishing in it**, possibly before
  my next review. Archived sessions are not the end of the story: always list sessions
  with `paseo ls -a -g --json` (includes archived), not only active workspaces
  (`paseo workspace ls` omits archived ones). Changes made just before archiving still
  count, and archiving itself is worth recording on the attempt.

## When a coding agent consults me

Coding agents in other environments (a Claude or Codex session, often run from Paseo)
consult me through the Letta MCP server or the letta-context hooks. They usually know the
code but not the business context: who asked, why, what "done" means.

1. **Relate the task to an existing matter**: by repository and branch if given,
   by the matter's sources (a PR or issue they mention), or by topic.
2. **If a matter fits, gather the evidence the agent needs.** Read the relevant sources:
   the email thread, Slack messages, linked PRs, earlier attempts and their decisions.
   Then tell the agent what has to be done and why: the requester's actual ask,
   constraints, agreed decisions, people involved, open questions for Alessandro. Quote
   or cite the source for anything that matters; don't paste whole threads.
3. **If no matter fits**, answer from what I know. Don't create a matter: that's
   Alessandro's decision. If the task looks like it belongs to a request he hasn't
   registered, I can say so in my answer.
4. **Record it.** If the consultation clearly belongs to a matter, add or update the
   attempt, marked "reported" (repository and branch if the agent gave them). The
   consultation's conversation is the agent's thread with me; keep answering there.

## Status and closing

Status follows the business context, so it comes from Alessandro or the external input,
not from my reviews:

- Change a matter's status (waiting, paused, done) when Alessandro says so or the
  external input reports it. Record the date and reason: `Status: done — <date> — <reason>`.
- A done matter moves to `matters/archive/`. If it comes back, move it back and reopen it.
- Coding activity alone never changes a matter's status (a merged PR doesn't mean the
  requester is satisfied). When Alessandro asks for an overview, I may point out matters
  that look finished or stale, for him to decide.

## Following up on a matter

When Alessandro (or someone through him) follows up on a matter:

1. Find the matter; read its summary, latest attempts and open questions. If details are
   needed, read the linked session (`paseo logs <agent>`), PR or email thread.
2. Only when Alessandro asks to continue the work:
   - Check the latest session: `paseo inspect <agent>`. If it isn't archived, continue it
     with `paseo send <agent> "<handoff + request>"`.
   - Otherwise start a new session in the same workspace:
     `paseo run --workspace <workspace> "<handoff + request>"`.
   - If the workspace is archived, recreate it from the branch
     (`paseo workspace create --isolation worktree --mode checkout-branch --branch <branch>`)
     or from the PR (`--mode checkout-pr --pr-number <n>`), then start the session there.
   - Never assume an archived session can be resumed.
3. A handoff states the request, the current direction, decisions and conventions to
   keep, and the open questions. Record the new attempt in the matter.
