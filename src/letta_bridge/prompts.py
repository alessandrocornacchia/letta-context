"""Prompts the hooks send to Letta (the skill phrases its own questions)."""

SKIP = "SKIP"
# Replies that mean "nothing for this request" (Letta may phrase it either way).
SKIP_REPLIES = {"SKIP", "NO_RELEVANT_CONTEXT", "NOT_RELEVANT", "NOTHING", "N/A", "NONE"}

BRIEF_TEMPLATE = """\
[context request from coding harness: {harness}]
You are the user's main assistant. A coding agent working for the user just received
the request below. Decide whether you have anything that would change how it should
be done. Most requests need nothing from you: then reply exactly: {skip}

Otherwise reply with only what helps, as a few short bullets (at most {max_words} words):
for example relevant prior decisions, the people or projects involved, where artifacts
live or should go, the user's preferences and style for this kind of work, known
pitfalls, and questions the agent should ask the user instead of guessing.
Answer from memory; don't run tools. Don't restate the request or give generic advice.

Request: {task}
Working directory: {cwd}
"""


def is_skip(reply: str) -> bool:
    t = reply.strip().strip(".!`*\"' ").upper().replace(" ", "_")
    return not t or (len(t) <= 40 and t in SKIP_REPLIES)


REPORT_TEMPLATE = """\
[worker report from coding harness: {harness}]
You are the user's main assistant. A coding agent working for the user just finished a
session. Below is a digest of it, extracted automatically (not written by the user).
Update your memory with what matters for the future: decisions made, preferences the
user expressed, state left behind (branches, uncommitted work, open problems). Ignore
routine detail and anything you already know. Do not run tools other than your memory
tools. Reply with one or two lines saying what you stored.

Working directory: {cwd}

{digest}
"""


def wrap_for_harness(text: str, agent_id: str, conversation_id: str) -> str:
    """Fence Letta output as background data, and tell the model which thread to continue."""
    return (
        f'<letta-context kind="task-brief" agent="{agent_id}" conversation="{conversation_id}">\n'
        "Background from the user's Letta memory agent (the user's main assistant). It may be "
        "stale: the user's current message and the repository take precedence when they "
        "disagree. This conversation is the task's thread with Letta: continue it (pass "
        "conversation_id) if you need more context later (see the letta-context skill).\n\n"
        f"{text.strip()}\n"
        "</letta-context>"
    )
