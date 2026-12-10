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
                  "at": opt("--at"), "prompt": opt("--prompt")})
    json.dump(tasks, open(db, "w")); print("{}")
elif a[:2] == ["cron", "delete"]:
    json.dump([t for t in tasks if t["name"] != a[2]], open(db, "w")); print("{}")
elif a[:2] == ["cron", "get"]:
    print(json.dumps([{k: v for k, v in t.items() if k != "prompt"} for t in tasks if t["name"] == a[2]]))
EOF
chmod +x "$T/bin/letta"; export PATH="$T/bin:$PATH"
crons() { python3 -c 'import json,os,sys; p=os.environ["T"]+"/crons.json"; t=json.load(open(p)) if os.path.exists(p) else []; print(" ".join(sorted(x["name"] for x in t)))'; }

# Fake memory: an existing note, and an unrelated uncommitted edit that must stay untouched.
git -C "$T/mem" init -q -b main
mkdir -p "$T/mem/tasks" "$T/mem/reference" "$T/mem/system"
echo "x" > "$T/mem/tasks/old.md"; echo "other" > "$T/mem/reference/other.md"
echo "me" > "$T/mem/system/human.md"
g add -A; g commit -qm init
echo "unrelated edit" >> "$T/mem/tasks/old.md"
A=(--agent agent-test --memory-dir "$T/mem")

echo "== install --dry-run"
"$LM" install "${A[@]}" --paseo-host mac.local:6767 --dry-run
check "dry run creates no schedule" '[ -z "$(crons)" ]'
check "dry run writes no rulebook" '[ ! -e "$T/mem/reference/matters.md" ]'
check "dry run writes no pointer" '[ ! -e "$T/mem/system/matters.md" ]'

echo "== install"
"$LM" install "${A[@]}" --paseo-host mac.local:6767
check "rulebook installed and committed" 'g ls-files --error-unmatch reference/matters.md >/dev/null 2>&1'
check "system pointer installed and committed" 'g ls-files --error-unmatch system/matters.md >/dev/null 2>&1'
check "pointer links the rulebook" 'grep -q "\[\[reference/matters.md\]\]" "$T/mem/system/matters.md"'
check "pointer has no paseo host (only the rulebook does)" '! grep -q "mac.local" "$T/mem/system/matters.md"'
check "one commit for both files" '[ "$(g log --format=%s -1)" = "matters: install rulebook and system pointer (letta-matters)" ]'
check "unrelated edit left uncommitted" 'g status --short | grep -q "M tasks/old.md"'
check "schedule created" '[ "$(crons)" = "matters-review" ]'
check "prompt points paseo at the host" 'python3 -c "import json,os; t=json.load(open(os.environ[\"T\"]+\"/crons.json\")); assert \"paseo --host mac.local:6767 ls -a -g --json\" in t[0][\"prompt\"]"'
check "rulebook tells Letta where Paseo runs" 'grep -q "paseo --host mac.local:6767 ls" "$T/mem/reference/matters.md"'

echo "== install again"
before=$(g rev-list --count HEAD)
"$LM" install "${A[@]}" --paseo-host mac.local:6767
check "idempotent: no new commit" '[ "$(g rev-list --count HEAD)" = "$before" ]'
check "idempotent: still one schedule" '[ "$(crons)" = "matters-review" ]'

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
