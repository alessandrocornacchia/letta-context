"""letta-bridge CLI.

  hook           UserPromptSubmit hook: brief on the first substantive prompt
  session-start  SessionStart hook: tell the model which agent is configured
  session-end    SessionEnd hook: send a digest of the session to Letta (detached)
  setup          list agents your key can see; write config.env for non-plugin harnesses
  brief          print a brief for a task (wrappers / harnesses without hooks)
  status         show the effective config; --ping runs one real brief
"""

from __future__ import annotations

import argparse
import os
import sys

from . import client
from .config import Config


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="letta-bridge")
    sub = p.add_subparsers(dest="cmd", required=True)

    h = sub.add_parser("hook", help="UserPromptSubmit hook (stdin hook JSON, brief on stdout)")
    h.add_argument("--format", choices=["claude", "codex", "plain"], default="claude")
    h.add_argument("--event", default=None, help="override hookEventName in the output")

    sub.add_parser("session-start", help="SessionStart hook: announce the configured agent")
    sub.add_parser("session-end", help="SessionEnd hook: report a session digest to Letta (detached)")
    sub.add_parser("send-reports", help="send queued end-of-session reports now")

    st = sub.add_parser("setup", help="list agents; write ~/.config/letta-bridge/config.env")
    st.add_argument("--agent", help="default agent: name or id (omit for interactive)")
    st.add_argument("--route", action="append", default=[], metavar="WORD=AGENT",
                    help="use AGENT when the cwd contains WORD; repeatable")
    st.add_argument("--list", action="store_true", help="only list agents, write nothing")

    b = sub.add_parser("brief", help="print a brief for a task")
    b.add_argument("task")
    b.add_argument("--cwd", default=os.getcwd())

    s = sub.add_parser("status", help="show the effective config; --ping runs one real brief")
    s.add_argument("--ping", action="store_true")

    args = p.parse_args(argv)

    if args.cmd == "hook":
        from .hook import run

        return run(args.format, args.event)
    if args.cmd == "session-start":
        from .hook import session_start

        return session_start()
    if args.cmd == "session-end":
        from .hook import session_end

        return session_end()
    if args.cmd == "send-reports":
        from .hook import send_reports

        return send_reports()
    if args.cmd == "setup":
        from .setup import run

        return run(args.agent, args.route, args.list)

    cfg = Config.load()
    if args.cmd == "status":
        print(f"base_url   : {cfg.base_url}")
        print(f"api_key    : {cfg.resolve_api_key()[1]}")
        print(f"agent      : {cfg.agent_id or '(not set)'}")
        for needle, agent in cfg.routes:
            print(f"route      : cwd contains '{needle}' -> {agent}")
        print(f"auto_brief : {cfg.auto_brief}   report: {cfg.report}   harness: {cfg.harness}   timeout: {cfg.timeout}s")
        if not args.ping:
            return 0
        res = client.brief(cfg, "Health check from letta-bridge status; nothing to do.", os.getcwd())
    else:
        res = client.brief(cfg, args.task, args.cwd)

    if not res.ok:
        print(f"letta unavailable: {res.reason}", file=sys.stderr)
        return 1
    print(f"[agent {res.agent_id}, conversation {res.conversation_id}]", file=sys.stderr)
    print(res.text or "(no relevant context)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
