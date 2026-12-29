#!/bin/sh
# Experienced selective setup: single modules on an existing repository without `init`.
# usage: sh tests/selective_walkthrough.sh SOURCE_CHECKOUT
set -eu
SRC=$(cd "${1:?source checkout}" && pwd)
WORK=$(mktemp -d); trap 'rm -rf "$WORK"' EXIT
AH="python3 $SRC/agentharbor.py --project $WORK/repo"
step() { echo "STEP $1"; }
mkdir "$WORK/repo" && cd "$WORK/repo" && git init -q -b main
git config user.name Ops && git config user.email ops@example.invalid
echo 'x = 1' > app.py && git add app.py && git commit -qm init
step secrets-only; $AH githooks install > /dev/null; $AH secrets scan --path . > /dev/null
printf 'TOKEN = "gh%s_%s"\n' p AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA > leak.py && git add leak.py
! git commit -qm leak 2> /dev/null; git reset -q leak.py; rm leak.py
step reports-only; $AH audit host > /dev/null; $AH updates > /dev/null; $AH agents > /dev/null; $AH doctor > /dev/null
step inventory-only; $AH inventory scan > /dev/null
step context-only; $AH context measure > /dev/null
step tasks-need-init; ! $AH tasks list > /dev/null
test ! -e .agentharbor
echo SELECTIVE_OK
