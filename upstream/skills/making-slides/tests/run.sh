#!/usr/bin/env bash
# Tests of skills/making-slides: pytest with the python the skill is configured to use.
# Usage: skills/making-slides/tests/run.sh
# The tests in KNOWN below fail on the skill's own text and are listed, not skipped: pytest
# runs them on their own, each must still fail, and each prints a "known failure:" line
# (scripts/test.sh shows those lines in its summary). One that passes again fails this run,
# so the list is kept up to date.
# Exit codes: 0 pass, 77 skipped (no python configured: cfg.py python fails), other: fail.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && env pwd -P)"
export PYTHONDONTWRITEBYTECODE=1
# One entry per line: <pytest node id, relative to the skill folder>|<why it fails>
KNOWN='tests/test_skill_meta.py::test_frontmatter[making-slides]|pre-existing: the description says "Use to", the test wants "Use when/whenever/after/at"; the skill text comes from the company repo and stays unchanged'

if ! PY="$(python3 "$HERE/scripts/cfg.py" python 2>/dev/null)" || [ -z "$PY" ]; then
  echo "skip: no python configured for making-slides (python3 $HERE/scripts/cfg.py --check python)"
  exit 77
fi
if ! "$PY" -c 'import pytest' 2>/dev/null; then
  echo "skip: $PY has no pytest"
  exit 77
fi
cd "$HERE"
pytest_q() { "$PY" -m pytest -q -p no:cacheprovider --rootdir "$HERE" "$@"; }

deselect=()
while IFS='|' read -r id _; do
  [ -n "$id" ] && deselect+=(--deselect "$id")
done <<EOF
$KNOWN
EOF
rc=0
pytest_q ${deselect[@]+"${deselect[@]}"} tests || rc=$?

while IFS='|' read -r id why; do
  [ -n "$id" ] || continue
  krc=0
  pytest_q "$id" > /dev/null 2>&1 || krc=$?
  case "$krc" in
    1) echo "known failure: skills/making-slides/$id ($why)" ;;
    0) echo "FAIL known failure now passes: $id; remove it from KNOWN in $HERE/tests/run.sh"; rc=1 ;;
    *) echo "FAIL known failure did not run (pytest exit $krc): $id"; rc=1 ;;
  esac
done <<EOF
$KNOWN
EOF
exit "$rc"
