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

## Install (on the machine running the Letta agent, e.g. the VM)

Needs: the `letta` CLI (Letta Code) logged in to that server, `git`, `python3`, and
`paseo` able to reach your Paseo daemon.

```sh
git clone https://github.com/alessandrocornacchia/letta-context
cd letta-context/letta-matters

export LETTA_BASE_URL=https://<your-letta-server>   # default: https://api.letta.com
export LETTA_API_KEY=...                            # on macOS the Keychain item LETTA_API_KEY also works

./letta-matters install --agent agent-<id> --paseo-host <mac-host>:<port> --dry-run   # preview
./letta-matters install --agent agent-<id> --paseo-host <mac-host>:<port>
./letta-matters run-once --agent agent-<id> --paseo-host <mac-host>:<port>             # supervised first run
./letta-matters status  --agent agent-<id>
```

- `--paseo-host` makes the review call `paseo --host <host> …`. Omit it if Paseo runs on
  the same machine as the agent.
- `--every 1d` sets the cadence (e.g. `12h`).
- Memory is updated through the server's memory git repo
  (`$LETTA_BASE_URL/v1/git/<agent>/state.git`), using a fresh temporary clone. If your
  server doesn't serve memory over git, point at the agent's memory checkout instead:
  `--memory-dir ~/.letta/agents/<id>/memory`. Only `reference/matters.md` is committed;
  anything else in that folder is left as it is.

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

- The server serves memory over git, or use `--memory-dir`. Letta Cloud does, but
  refused the download with HTTP 429 while the account was out of credits.
- `letta cron` on the VM accepts these options (written against Letta Code 0.34.98).
- From the VM, `paseo --host … ls -a -g --json` includes archived sessions with their
  branch and folder.
