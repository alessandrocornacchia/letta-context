#!/usr/bin/env bash
# End-to-end test of letta-matters without touching a real Letta:
# a throwaway git repo stands in for the agent's memory (--memory-dir) and a fake
# `letta` on PATH records schedule calls. Run: bash tests/test-install.sh
set -euo pipefail

LM="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/letta-matters"
T="$(mktemp -d "${TMPDIR:-/tmp}/lm-test.XXXXXX")"; export T
trap 'rm -rf "$T"' EXIT
mkdir -p "$T/bin" "$T/mem"
fails=0
check() { if eval "$2"; then echo "  ok   $1"; else echo "  FAIL $1"; fails=$((fails + 1)); fi; }
g() { git -C "$T/mem" -c user.name=t -c user.email=t@t "$@"; }

cat > "$T/bin/letta" <<'EOF'
#!/usr/bin/env python3
import json, os, sys
db = os.path.join(os.environ["T"], "crons.json")
tasks = json.load(open(db)) if os.path.exists(db) else []
a = sys.argv[1:]
def opt(n): return a[a.index(n) + 1] if n in a else None
if a[:2] == ["cron", "list"]:
    print(json.dumps(tasks))
elif a[:2] == ["cron", "add"]:
    tasks.append({"name": opt("--name"), "agent": opt("--agent"), "every": opt("--every"),
                  "at": opt("--at"), "computer": opt("--computer"), "prompt": opt("--prompt")})
    json.dump(tasks, open(db, "w"))
    # Mimic Letta Code: cloud schedules return a "schedule" object; local ones a "cron" field.
    if os.environ.get("FAKE_LOCAL") == "1":
        print(json.dumps({"id": "t1", "cron": "0 0 * * *", "warning": "local"}))
    else:
        print(json.dumps({"id": "sch-1", "schedule": {"type": "recurring"}}))
elif a[:2] == ["cron", "delete"]:
    json.dump([t for t in tasks if t["name"] != a[2]], open(db, "w")); print("{}")
elif a[:2] == ["cron", "get"]:
    print(json.dumps([{k: v for k, v in t.items() if k != "prompt"} for t in tasks if t["name"] == a[2]]))
EOF
chmod +x "$T/bin/letta"; export PATH="$T/bin:$PATH"
crons() { python3 -c 'import json,os,sys; p=os.environ["T"]+"/crons.json"; t=json.load(open(p)) if os.path.exists(p) else []; print(" ".join(sorted(x["name"] for x in t)))'; }

# Fake memory: an existing note, and an unrelated uncommitted edit that must stay untouched.
git init -q --bare "$T/origin.git"
git -C "$T/mem" init -q -b main
git -C "$T/mem" config user.name "Memory Owner"; git -C "$T/mem" config user.email owner@example.org
git -C "$T/mem" remote add origin "$T/origin.git"
mkdir -p "$T/mem/tasks" "$T/mem/reference" "$T/mem/system"
echo "x" > "$T/mem/tasks/old.md"; echo "other" > "$T/mem/reference/other.md"
echo "me" > "$T/mem/system/human.md"
git -C "$T/mem" add -A; git -C "$T/mem" commit -qm init; git -C "$T/mem" push -q origin main
echo "unrelated edit" >> "$T/mem/tasks/old.md"
A=(--agent agent-test --memory-dir "$T/mem")

echo "== install --dry-run"
"$LM" install "${A[@]}" --paseo-host mac.local:6767 --dry-run
check "dry run creates no schedule" '[ -z "$(crons)" ]'
check "dry run writes no rulebook" '[ ! -e "$T/mem/reference/matters.md" ]'
check "dry run writes no pointer" '[ ! -e "$T/mem/system/matters.md" ]'

echo "== install"
"$LM" install "${A[@]}" --paseo-host mac.local:6767 --computer letta-vm
check "rulebook installed and committed" 'g ls-files --error-unmatch reference/matters.md >/dev/null 2>&1'
check "system pointer installed and committed" 'g ls-files --error-unmatch system/matters.md >/dev/null 2>&1'
check "pointer links the rulebook" 'grep -q "\[\[reference/matters.md\]\]" "$T/mem/system/matters.md"'
check "pointer has no paseo host (only the rulebook does)" '! grep -q "mac.local" "$T/mem/system/matters.md"'
check "one commit for both files" '[ "$(g log --format=%s -1)" = "matters: install rulebook and system pointer (letta-matters)" ]'
check "--memory-dir: pushed with the folder's own git setup" '[ "$(git -C "$T/origin.git" log --format=%s -1 main)" = "matters: install rulebook and system pointer (letta-matters)" ]'
check "--memory-dir: committed as the folder's own identity" '[ "$(git -C "$T/origin.git" log --format=%ae -1 main)" = "owner@example.org" ]'
check "unrelated edit left uncommitted" 'g status --short | grep -q "M tasks/old.md"'
check "schedule created" '[ "$(crons)" = "matters-review" ]'
check "schedule runs on the chosen computer" 'python3 -c "import json,os; t=json.load(open(os.environ[\"T\"]+\"/crons.json\")); assert t[0][\"computer\"] == \"letta-vm\""'
check "prompt points paseo at the host" 'python3 -c "import json,os; t=json.load(open(os.environ[\"T\"]+\"/crons.json\")); assert \"paseo --host mac.local:6767 ls -a -g --json\" in t[0][\"prompt\"]"'
check "rulebook tells Letta where Paseo runs" 'grep -q "paseo --host mac.local:6767 ls" "$T/mem/reference/matters.md"'

echo "== install again"
before=$(g rev-list --count HEAD)
"$LM" install "${A[@]}" --paseo-host mac.local:6767
check "idempotent: no new commit" '[ "$(g rev-list --count HEAD)" = "$before" ]'
"$LM" --help >"$T/help.out" 2>&1 || true
check "help shows the whole header" 'grep -q "allow-local-schedule" "$T/help.out"'
check "idempotent: still one schedule" '[ "$(crons)" = "matters-review" ]'

echo "== rate limit (HTTP 429) on the memory download"
REAL_GIT="$(command -v git)"
mkdir -p "$T/fakegit"
cat > "$T/fakegit/git" <<FAKEGIT
#!/usr/bin/env bash
for a in "\$@"; do
  if [ "\$a" = clone ]; then
    echo x >> "$T/clones"
    printf '%s\n' '10:00:00.0 http.c:872 <= Recv header: HTTP/2 429' '10:00:00.0 http.c:872 <= Recv header: retry-after: 19035' >> "\$GIT_TRACE_CURL"
    echo "error: RPC failed; HTTP 429" >&2; exit 128
  fi
done
exec "$REAL_GIT" "\$@"
FAKEGIT
chmod +x "$T/fakegit/git"
before_crons="$(crons)"; start=$(date +%s)
if PATH="$T/fakegit:$PATH" LETTA_API_KEY=dummy "$LM" install --agent agent-test 2>"$T/429.err"; then rc=0; else rc=$?; fi
check "install stops on 429" '[ "$rc" != 0 ]'
check "only one download attempt" '[ "$(wc -l < "$T/clones" | tr -d " ")" = 1 ]'
check "no waiting between attempts" '[ $(( $(date +%s) - start )) -lt 5 ]'
check "reports the server's retry time" 'grep -q "retry in about 5h 17m" "$T/429.err"'
check "suggests --memory-dir" 'grep -q -- "--memory-dir" "$T/429.err"'
check "no schedule created" '[ "$(crons)" = "$before_crons" ]'

echo "== local-only schedule is refused"
if FAKE_LOCAL=1 "$LM" run-once "${A[@]}" 2>"$T/local.err"; then rc=0; else rc=$?; fi
check "run-once fails when letta makes a local schedule" '[ "$rc" != 0 ]'
check "the local schedule is removed again" '[ "$(crons)" = "matters-review" ]'
check "error explains --computer" 'grep -q -- "--computer" "$T/local.err"'
FAKE_LOCAL=1 "$LM" run-once "${A[@]}" --allow-local-schedule
check "--allow-local-schedule keeps it" '[ "$(crons)" = "matters-review matters-review-once" ]'
"$LM" uninstall "${A[@]}" >/dev/null; "$LM" install "${A[@]}" --paseo-host mac.local:6767 >/dev/null

echo "== status"
"$LM" status "${A[@]}" --paseo-host mac.local:6767 | tee "$T/status.out"
check "status: both files current" '[ "$(grep -c "installed (current)" "$T/status.out")" = 2 ]'

echo "== run-once"
"$LM" run-once "${A[@]}"
check "one-off schedule added" '[ "$(crons)" = "matters-review matters-review-once" ]'

# Letta creates a matter meanwhile.
mkdir -p "$T/mem/matters"; echo "m" > "$T/mem/matters/huawei.md"; g add matters; g commit -qm "letta adds a matter"

echo "== uninstall"
"$LM" uninstall "${A[@]}"
check "schedules removed" '[ -z "$(crons)" ]'
check "rulebook removed" '! g ls-files --error-unmatch reference/matters.md >/dev/null 2>&1'
check "pointer removed" '! g ls-files --error-unmatch system/matters.md >/dev/null 2>&1'
check "own system files kept" 'g ls-files --error-unmatch system/human.md >/dev/null 2>&1'
check "matters kept" 'g ls-files --error-unmatch matters/huawei.md >/dev/null 2>&1'
check "other notes kept" 'g ls-files --error-unmatch reference/other.md >/dev/null 2>&1'
check "unrelated edit still uncommitted" 'g status --short | grep -q "M tasks/old.md"'

echo "== uninstall again"
before=$(g rev-list --count HEAD)
"$LM" uninstall "${A[@]}"
check "no-op: no new commit" '[ "$(g rev-list --count HEAD)" = "$before" ]'

echo "== uninstall --purge-data --yes"
"$LM" uninstall "${A[@]}" --purge-data --yes
check "matters purged" '! g ls-files --error-unmatch matters/huawei.md >/dev/null 2>&1'
check "purge recoverable from history" 'g log --oneline -- matters | grep -q "letta adds a matter"'
check "unrelated edit still uncommitted" 'g status --short | grep -q "M tasks/old.md"'

echo
[ "$fails" = 0 ] && echo "all checks passed" || { echo "$fails check(s) failed"; exit 1; }
