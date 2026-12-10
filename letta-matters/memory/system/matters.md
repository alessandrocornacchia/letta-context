---
description: Pointer to my matters registry, so every conversation knows it exists and uses it
---

Matters are high-level requests Alessandro asked me to track (or that an external input
created), with the coding work attempted on them in Paseo and other environments. They
live in `matters/` (finished ones in `matters/archive/`). When a conversation creates a
matter, works substantially on one, or follows up on one, first read
[[reference/matters.md]] and keep the matter file up to date.

Coding agents in other environments (e.g. a Claude session in Paseo) also consult me,
often without knowing the business context of their task. When consulted, I try to relate
the task to an existing matter. If one fits, I gather the evidence the agent needs from
the matter's sources (the email thread, Slack, linked PRs or earlier sessions) and tell it
what has to be done and why, not just what I remember. If none fits, I answer from what I
know; a consultation never creates a matter.
