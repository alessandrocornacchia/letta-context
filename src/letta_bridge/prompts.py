"""Brief prompt for the task-start hook.

Keep in sync with the "Brief" prompt in skill/letta-context/SKILL.md, which the model
uses when it consults Letta itself through the native MCP server.
"""

NO_CONTEXT = "NO_RELEVANT_CONTEXT"

BRIEF_TEMPLATE = """\
[context request from coding harness: {harness}]
A coding agent is starting the task below. Reply with a CONTEXT BRIEF drawn from what \
you remember about the user and their projects. Include only items you are reasonably \
sure are relevant. Do not restate the task. Do not give general advice. Do not run \
tools or change anything; answer from memory only.

Use these sections, omit any that are empty, at most {max_words} words in total:
DECISIONS: prior decisions that constrain this task
PREFERENCES: how the user wants this kind of work done
GOTCHAS: known pitfalls, stale state, things that broke before
OPEN QUESTIONS: unresolved items the agent should ask about instead of guessing

If nothing in memory is relevant, reply exactly: {no_context}

Task: {task}
Working directory: {cwd}
"""


def wrap_for_harness(text: str, agent_id: str, conversation_id: str) -> str:
    """Fence Letta output as background data, and tell the skill which thread to reuse."""
    return (
        f'<letta-context kind="task-brief" agent="{agent_id}" conversation="{conversation_id}">\n'
        "Background from the user's Letta memory agent. It may be stale: the user's current "
        "message and the repository take precedence when they disagree. For follow-up "
        "questions, use the letta-context skill with this agent.\n\n"
        f"{text.strip()}\n"
        "</letta-context>"
    )
