#!/bin/sh
# Beginner walkthrough: disposable prefix, installed runtime, new/existing project and core flow.
# usage: sh tests/beginner_walkthrough.sh SOURCE_CHECKOUT
set -eu
SRC=$(cd "${1:?source checkout}" && pwd)
step() { echo "STEP $1"; }
WALK_ROOT=$(mktemp -d); trap 'rm -rf "$WALK_ROOT"' EXIT
mkdir -p "$WALK_ROOT/.local/share"
cd "$WALK_ROOT"
step python; python3 --version
step install
python3 "$SRC"/install.py preview --prefix "$WALK_ROOT/.local/share/agentharbor" > plan.json
REVIEW=$(python3 -c 'import json;print(json.load(open("plan.json"))["review"])')
python3 "$SRC"/install.py apply --prefix "$WALK_ROOT/.local/share/agentharbor" --review "$REVIEW" > /dev/null
AH="$WALK_ROOT/.local/share/agentharbor/bin/agentharbor"
"$AH" --version
step new-project
mkdir app && cd app && git init -q -b main && git config user.name Novice && git config user.email n@example.invalid
echo 'print("hi")' > app.py && git add app.py && git commit -qm init
"$AH" --project "$PWD" init > /dev/null
"$AH" --project "$PWD" doctor > /dev/null
"$AH" --project "$PWD" docs check > /dev/null
step existing-project-onboarding
mkdir ../legacy && cd ../legacy && git init -q -b main && printf 'Owner rules\n' > AGENTS.md
TOKEN=$("$AH" --project "$PWD" onboard preview | python3 -c 'import json,sys;print(json.load(sys.stdin)["review"])')
"$AH" --project "$PWD" onboard apply --review "$TOKEN" > /dev/null
test "$(cat AGENTS.md)" = "Owner rules"
cd ../app
step tasks
A=$("$AH" --project "$PWD" tasks add --title 'Add greeting' --why 'Users see output' --success 'prints hello' | python3 -c 'import json,sys;print(json.load(sys.stdin)["id"])')
B=$("$AH" --project "$PWD" tasks add --title 'Docs' --depends "$A" | python3 -c 'import json,sys;print(json.load(sys.stdin)["id"])')
! "$AH" --project "$PWD" tasks claim "$B" --owner agent-2 > /dev/null
"$AH" --project "$PWD" tasks claim "$A" --owner agent-1 > /dev/null
step workspace
"$AH" --project "$PWD" workspace create --purpose 'Verify the beginner isolated edit and retention workflow' --path "$WALK_ROOT/wt-1" --owner agent-1 --base main --task "$A" > /dev/null
"$AH" --project "$PWD" workspace preflight --path "$WALK_ROOT/wt-1" --owner agent-1 --base-ref refs/heads/main --target app.py > /dev/null
echo 'print("hello")' > "$WALK_ROOT/wt-1/app.py"
step review-done
test "$(python3 "$WALK_ROOT/wt-1/app.py")" = hello
git -C "$WALK_ROOT/wt-1" add app.py
git -C "$WALK_ROOT/wt-1" commit -qm 'Documented greeting change'
git branch accepted-greeting "$(git -C "$WALK_ROOT/wt-1" rev-parse HEAD)"
REVIEW_ON=$(python3 -c 'import datetime;print((datetime.date.today()+datetime.timedelta(days=7)).isoformat())')
"$AH" --project "$PWD" workspace retain --path "$WALK_ROOT/wt-1" --owner agent-1 --completed --retain-ref refs/heads/accepted-greeting --reason 'Greeting verified and committed' --dependency 'Project integration review' --release-when 'Owner accepts integration and preserved evidence' --review-on "$REVIEW_ON" > /dev/null
"$AH" --project "$PWD" workspace finish-check --path "$WALK_ROOT/wt-1" --owner agent-1 > /dev/null
"$AH" --project "$PWD" cycle review "$A" --owner agent-1 --checks 'manual run prints hello' --summary 'greeting' > /dev/null
"$AH" --project "$PWD" tasks done "$A" --owner agent-1 > /dev/null
"$AH" --project "$PWD" tasks claim "$B" --owner agent-2 > /dev/null
step handoff
"$AH" --project "$PWD" handoff write --owner agent-2 --summary 'started docs' --next 'write README' > /dev/null
step guards
"$AH" --project "$PWD" githooks install > /dev/null
printf 'KEY = "AKIA%s"\n' ABCDEFGHIJKLMNOP > leak.py && git add leak.py
! git commit -qm leak 2> /dev/null
git reset -q leak.py && rm leak.py
"$AH" --project "$PWD" secrets scan --path . > /dev/null
step mcp
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18"}}' \
  '{"jsonrpc":"2.0","method":"notifications/initialized"}' '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' \
  | "$AH" --project "$PWD" mcp serve | python3 -c 'import json,sys;r=[json.loads(l) for l in sys.stdin];assert len(r[1]["result"]["tools"])>20'
step reports
"$AH" --project "$PWD" agents > /dev/null
"$AH" --project "$PWD" audit host > /dev/null
"$AH" --project "$PWD" context measure > /dev/null
"$AH" --project "$PWD" update check --source "$SRC" > /dev/null
step uninstall-preview
python3 "$SRC"/install.py preview --operation uninstall --prefix "$WALK_ROOT/.local/share/agentharbor" > /dev/null
echo WALKTHROUGH_OK
