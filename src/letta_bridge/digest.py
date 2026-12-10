"""Build a compact, factual digest of a Claude Code session from its transcript (JSONL).

The digest is what the SessionEnd hook sends to Letta so the user's main assistant
stays in the loop. It is extracted, not summarized: user requests, files changed,
git actions, and the agent's last message. Letta does the summarizing.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

_EDIT_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
_GIT_RE = re.compile(r"\b(git\s+(commit|push|merge|rebase|checkout\s+-b|switch\s+-c|tag)|gh\s+(pr|repo|release)\s+\w+)")
_NOISE = ("<local-command", "<command-name>", "<command-message>", "<system-reminder>", "Caveat:")
FINAL_REPORT_MARK = "[task report"  # prefix the skill uses for the model's own end-of-task report


@dataclass
class Session:
    prompts: list[str] = field(default_factory=list)
    files: list[str] = field(default_factory=list)
    git: list[str] = field(default_factory=list)
    branch: str = ""
    last_text: str = ""
    reported: bool = False  # the model already sent its own final report to Letta
    letta_conversation: str = ""


def _text_blocks(content) -> list[str]:
    if isinstance(content, str):
        return [content]
    if isinstance(content, list):
        return [b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"]
    return []


def parse(path: Path) -> Session:
    s = Session()
    seen_files: set[str] = set()
    with path.open(errors="replace") as fh:
        for line in fh:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            kind = d.get("type")
            msg = d.get("message") or {}
            if d.get("gitBranch"):
                s.branch = d["gitBranch"]
            if kind == "user" and not d.get("isMeta"):
                for t in _text_blocks(msg.get("content")):
                    t = t.strip()
                    if t and not t.startswith(_NOISE):
                        s.prompts.append(t)
            elif kind == "assistant":
                content = msg.get("content")
                texts = [t for t in _text_blocks(content) if t.strip()]
                if texts:
                    s.last_text = texts[-1].strip()
                for b in content if isinstance(content, list) else []:
                    if not isinstance(b, dict) or b.get("type") != "tool_use":
                        continue
                    name, inp = b.get("name", ""), b.get("input") or {}
                    if name in _EDIT_TOOLS:
                        fp = inp.get("file_path") or inp.get("notebook_path")
                        if fp and fp not in seen_files:
                            seen_files.add(fp)
                            s.files.append(fp)
                    elif name == "Bash":
                        cmd = str(inp.get("command", ""))
                        if _GIT_RE.search(cmd):
                            s.git.append(cmd.strip().splitlines()[0][:200])
                    elif name.endswith("send_agent_message"):
                        if FINAL_REPORT_MARK in str(inp.get("message", "")):
                            s.reported = True
                        if inp.get("conversation_id"):
                            s.letta_conversation = inp["conversation_id"]
    return s


def _clip(text: str, n: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 1] + "…"


def _display_path(path: str, repo_root: str) -> str:
    """Repository-relative path; outside the repository, just the file name (local paths
    differ between machines, so absolute paths are never sent)."""
    if repo_root:
        try:
            rel = os.path.relpath(path, repo_root)
            if not rel.startswith(".."):
                return rel
        except ValueError:
            pass
    return os.path.basename(path) + " (outside the repository)"


def render(s: Session, max_chars: int = 6000, repo_root: str = "") -> str:
    out = []
    out.append("User requests:")
    out += [f"- {_clip(p, 400)}" for p in s.prompts[:15]]
    if len(s.prompts) > 15:
        out.append(f"- (+{len(s.prompts) - 15} more)")
    if s.files:
        out.append("Files changed:")
        out += [f"- {_display_path(f, repo_root)}" for f in s.files[:40]]
        if len(s.files) > 40:
            out.append(f"- (+{len(s.files) - 40} more)")
    if s.git:
        out.append("Git/GitHub actions:")
        out += [f"- {c}" for c in s.git[:15]]
    if s.last_text:
        out.append("Agent's last message:")
        out.append(_clip(s.last_text, 1500))
    text = "\n".join(out)
    return text if len(text) <= max_chars else text[: max_chars - 20] + "\n[...truncated]"


def worth_reporting(s: Session, min_prompt_chars: int) -> bool:
    """Skip trivial sessions and ones where the model already reported."""
    if s.reported:
        return False
    substantive = [p for p in s.prompts if len(p) >= min_prompt_chars]
    return bool(substantive) and bool(s.files or s.git or len(substantive) >= 2)
