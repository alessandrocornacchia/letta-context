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

Where things end up (Letta Cloud, the default):

| What | Where it lives | Runs on |
|---|---|---|
| `reference/matters.md`, `system/matters.md` | the agent's memory, in your Letta account | (read by the agent in every environment) |
| schedule `matters-review` | your Letta account (Letta's schedules) | the computer you pick with `--computer` |
| your matters (`matters/`) | the agent's memory, in your Letta account | |

**Where to run the installer:** any machine where the `letta` CLI (Letta Code) is logged
in to your Letta account, with `git` and `python3`. Nothing is installed on that machine.

**Where the review runs:** a computer registered with `letta server` (for example your
VM), chosen with `--computer` (`letta computers list` shows the names). It must be able
to run `paseo`: add `--paseo-host <host>:<port>` if the Paseo daemon is on another
machine (e.g. your Mac). If that computer is offline when the schedule fires, that day's
review is skipped and the next one catches up.

```sh
git clone https://github.com/alessandrocornacchia/letta-context
cd letta-context/letta-matters
export LETTA_API_KEY=...        # on macOS the Keychain item LETTA_API_KEY also works

./letta-matters install  --agent agent-<id> --computer <vm> --paseo-host <mac>:<port> --dry-run   # preview
./letta-matters install  --agent agent-<id> --computer <vm> --paseo-host <mac>:<port>
./letta-matters run-once --agent agent-<id> --computer <vm> --paseo-host <mac>:<port>             # supervised first run
./letta-matters status   --agent agent-<id> --paseo-host <mac>:<port>
```

- `--every 1d` sets the cadence (e.g. `12h`). Letta evaluates schedules in UTC.
- The schedule is always created in your Letta account. If the CLI would create a
  local-only schedule instead (stored on this machine, firing only while a Letta session
  runs here), the installer removes it and stops; pass `--allow-local-schedule` only if
  that's really what you want (e.g. a local-backend agent).
- Memory is updated through the server's memory git repo
  (`$LETTA_BASE_URL/v1/git/<agent>/state.git`) with a fresh temporary clone, so no
  local memory folder is touched. Letta Cloud rate-limits these downloads per agent; on
  HTTP 429 the installer stops after one attempt and prints when to retry (the limit
  can last hours; retrying sooner doesn't help).
- `--memory-dir ~/.letta/agents/<id>/memory` uses a memory checkout that Letta Code
  keeps in sync on that machine (e.g. the VM) instead: no download, and commits and
  pushes use that checkout's own git identity and credentials. Only this package's
  files are committed. Also the way to go for an agent on a local backend.
- Self-hosted Letta server: `export LETTA_BASE_URL=https://<your-server>`.

## Uninstall

```sh
./letta-matters uninstall --agent agent-<id>                       # removes schedule, rulebook and pointer; keeps matters/
./letta-matters uninstall --agent agent-<id> --purge-data          # also removes matters/ (asks; git history keeps it)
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

- The memory git download works (Letta Cloud answered HTTP 429, retry after ~5 h, during
  testing), or `--memory-dir` on the VM.
- The schedule shows up in your Letta account (web app) and fires on `--computer`
  (written against Letta Code 0.34.98, whose `letta cron add` stores schedules in Letta
  Cloud when run from a computer registered with `letta server` or given `--computer`).
- On that computer, `paseo --host … ls -a -g --json` includes archived sessions with
  their branch and folder.
