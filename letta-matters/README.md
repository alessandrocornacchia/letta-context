# letta-matters

Lets a Letta agent keep a registry of **matters**: high-level requests (e.g. "Huawei
needs a static dataset from NIKA runs") that need implementation at some point, and the
coding attempts on them (Paseo sessions today). The registry lives in the agent's own
memory (`matters/`), so Letta reads, links and versions it natively.

This is the **Letta side** of [letta-context](../README.md): the plugin makes coding
agents consult Letta and report back; letta-matters teaches Letta how to relate those
consultations, and the work it sees in Paseo, to the matters it tracks.

**Matters come from you** ("chase this email", "track this") or from an external input
you set up. Letta never infers them from email or anything else. The scheduled review is
glue: it links coding work in Paseo (later other environments) to the matters that
already exist, and never creates or closes matters.

Three pieces, installed and removed with one script:

| Piece | Where it goes | What it does |
|---|---|---|
| `memory/system/matters.md` | agent memory: `system/matters.md` | A short pointer in Letta's always-loaded memory, so every conversation knows matters exist and reads the rulebook when it works on one (about 80 tokens per conversation). Same pattern Letta uses for your other rules. |
| `memory/reference/matters.md` | agent memory: `reference/matters.md` | The rulebook: what a matter is, who creates and closes them (you or an external input), file layout, matching sessions (branch + repo folder, archived sessions included), following up via Paseo. |
| `schedule/matters-review.prompt.md` | Letta schedule `matters-review` | Daily review: Paseo sessions since the last run (incl. archived) → attach attempts to existing matters; log one line in `matters/_reviews.md`. No email, no new matters, no status changes. |

## Install

Run the installer **on the computer where the review should run**, typically your Letta
VM. It needs the `letta` CLI (Letta Code) logged in to your Letta account, `git`,
`python3`, and the tools the review uses, i.e. `paseo` talking to the Paseo daemon
whose sessions you want linked.

```sh
git clone https://github.com/alessandrocornacchia/letta-context
cd letta-context/letta-matters

./letta-matters install  --agent agent-<id> --memory-dir ~/.letta/agents/agent-<id>/memory --dry-run   # preview
./letta-matters install  --agent agent-<id> --memory-dir ~/.letta/agents/agent-<id>/memory
./letta-matters run-once --agent agent-<id>      # supervised first review in ~1 minute
./letta-matters status   --agent agent-<id> --memory-dir ~/.letta/agents/agent-<id>/memory
```

Where things end up:

| What | Where it lives | Runs on |
|---|---|---|
| `reference/matters.md`, `system/matters.md` | the agent's memory, in your Letta account | read by the agent wherever it runs |
| schedule `matters-review` | your Letta account | the computer you installed from |
| your matters (`matters/`) | the agent's memory, in your Letta account | |

- **Memory.** `--memory-dir` writes into the agent's memory checkout that Letta Code keeps
  in sync on this computer, and commits and pushes with that checkout's own git setup.
  Without it, the installer clones the memory from the server with your API key
  (`LETTA_API_KEY`, or the macOS Keychain); Letta Cloud rate-limits those downloads, and
  on HTTP 429 the installer stops and prints when to retry.
- **Schedule.** `letta cron` stores it in your Letta account and runs it on the computer
  you install from (it must be registered with `letta server`). The installer says where
  the schedule landed; a local schedule only fires while Letta runs on that computer.
  If the computer is offline when the schedule fires, that review is skipped and the
  next one catches up.
- `--every 1d` sets the cadence (e.g. `12h`). Letta evaluates schedules in UTC.
- Self-hosted Letta server: `export LETTA_BASE_URL=https://<your-server>`.

## Uninstall

```sh
M=~/.letta/agents/agent-<id>/memory
./letta-matters uninstall --agent agent-<id> --memory-dir $M                # removes schedule, rulebook and pointer; keeps matters/
./letta-matters uninstall --agent agent-<id> --memory-dir $M --purge-data   # also removes matters/ (asks; git history keeps it)
```

## Update

Edit the files under `memory/` or `schedule/`, then run `install` again: it replaces the
rulebook and the pointer, and recreates the schedule. `status` says whether the installed rulebook matches
this package.

## Test

```sh
bash tests/test-install.sh
```

Runs install, reinstall, status, run-once, uninstall and purge against a throwaway git
repo and a fake `letta`. Nothing real is touched.

## To verify on the first real run

- The schedule shows up in your Letta account (web app) and fires on the VM.
- On the VM, `paseo ls -a -g --json` includes archived sessions with their repository
  and branch.
