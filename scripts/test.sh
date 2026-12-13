#!/usr/bin/env bash
# Run every test of this repository: the script tests, then each feature's tests/run.sh.
# Usage: scripts/test.sh [--os mac|ubuntu] [--only scripts|features|<kind>/<name>]
#   --os      the system name passed to the tests as JERO_OS (detected: Darwin is mac, any
#             Linux is ubuntu); tests marked for the other system are skipped.
#   --only    scripts: static checks, the secret scan, the unit and script tests;
#             features: every harness/*/tests/run.sh and skills/*/tests/run.sh;
#             <kind>/<name>: that feature's tests/run.sh only.
# Script part, in order: "shellcheck -x -S style" on scripts/*.sh and tests/*.sh (skipped
# when it is not installed), a compile check of tools/*.py and pyflakes when installed, a
# secret scan over harness/ skills/ upstream/, tests/test_tools.py, tests/test_install.sh,
# test_receive.sh, test_offer.sh.
# A feature test exits 0 (pass), 77 (skipped, with a reason) or anything else (fail). A
# test that passes may print "known failure: <test> (<why>)" lines for tests it lists as
# failing on purpose (pre-existing, not fixed here); they are printed and counted in the
# summary, never dropped.
# Exit codes: 0 nothing failed, 1 something failed, 2 usage.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && env pwd -P)"
export PYTHONDONTWRITEBYTECODE=1
usage() { sed -n '3p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//' >&2; exit 2; }
OS="" ONLY=""
while [ $# -gt 0 ]; do
  case "$1" in
    --os|--only)
      [ $# -ge 2 ] && [ -n "$2" ] || usage
      if [ "$1" = --os ]; then OS="$2"; else ONLY="$2"; fi
      shift ;;
    -h|--help) sed -n '2,/^set -euo/p' "${BASH_SOURCE[0]}" | sed '$d; s/^# \{0,1\}//'; exit 0 ;;
    *) echo "test: unknown argument $1" >&2; usage ;;
  esac
  shift
done
case "$OS" in
  mac|ubuntu) ;;
  "") case "$(uname -s)" in Darwin) OS=mac ;; *) OS=ubuntu ;; esac ;;
  *) usage ;;
esac
case "$ONLY" in
  ""|scripts|features) ;;
  harness/*|skills/*) [ -f "$REPO/$ONLY/feature.toml" ] || { echo "test: $ONLY is no feature" >&2; exit 2; } ;;
  *) usage ;;
esac
export JERO_OS="$OS"
cd "$REPO"

passed=0 failed=0 skipped=0 known=0 FAILED=() KNOWN=()
LOG="$(mktemp -d)"  # on its own line: a failure stops the script here
if [ -z "$LOG" ] || [ ! -d "$LOG" ]; then echo "mktemp gave no folder" >&2; exit 1; fi
trap 'rm -rf -- "$LOG"' EXIT
step() {  # $1 = name; the rest is the command. Its output is shown only when it fails.
  local name="$1" rc=0
  shift
  "$@" > "$LOG/out" 2>&1 || rc=$?
  if [ "$rc" -eq 0 ]; then
    passed=$((passed + 1)); echo "test: ok   $name"
    while IFS= read -r line; do
      case "$line" in
        "known failure: "*)
          known=$((known + 1)); KNOWN+=("${line#known failure: }")
          echo "test:      $line" ;;
      esac
    done < "$LOG/out"
  elif [ "$rc" -eq 77 ]; then
    skipped=$((skipped + 1)); echo "test: skip $name ($(tail -1 "$LOG/out"))"
  else
    failed=$((failed + 1)); FAILED+=("$name"); echo "test: FAIL $name (exit $rc)"
    sed 's/^/      /' "$LOG/out" | tail -40
  fi
}
skip() { skipped=$((skipped + 1)); echo "test: skip $1"; }

compile_tools() {
  python3 -c 'import sys
for f in sys.argv[1:]:
    compile(open(f, "rb").read(), f, "exec")' tools/*.py
}

if [ "$ONLY" = "" ] || [ "$ONLY" = scripts ]; then
  if command -v shellcheck >/dev/null 2>&1; then
    step "shellcheck -x -S style scripts/*.sh tests/*.sh" shellcheck -x -S style scripts/*.sh tests/*.sh
  else
    skip "shellcheck (not installed)"
  fi
  step "compile tools/*.py" compile_tools
  if command -v pyflakes >/dev/null 2>&1; then step "pyflakes tools tests" pyflakes tools tests
  else skip "pyflakes (not installed)"; fi
  step "secret scan of harness/ skills/ upstream/" python3 tools/secretscan.py harness skills upstream
  step "tests/test_tools.py" python3 -m unittest tests/test_tools.py
  for t in test_install test_receive test_offer; do
    step "tests/$t.sh" bash "tests/$t.sh"
  done
fi
if [ "$ONLY" != scripts ]; then
  for f in harness/*/ skills/*/; do
    f="${f%/}"
    if [ -n "$ONLY" ] && [ "$ONLY" != features ] && [ "$ONLY" != "$f" ]; then continue; fi
    [ -f "$f/tests/run.sh" ] || continue
    step "$f/tests/run.sh" bash "$f/tests/run.sh"
  done
fi

echo "test: $passed passed, $failed failed, $skipped skipped, $known known failure(s) (system $OS)"
for f in ${KNOWN[@]+"${KNOWN[@]}"}; do echo "test: known failure: $f"; done
for f in ${FAILED[@]+"${FAILED[@]}"}; do echo "test: failed: $f"; done
[ "$failed" -eq 0 ]
