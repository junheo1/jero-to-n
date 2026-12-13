#!/usr/bin/env bash
# Tests of harness/core: the guard hooks on sample input.
# Usage: harness/core/tests/run.sh      (HOOKS=DIR tests the hooks in DIR, for example an
#                                        installed ~/.claude/hooks; default: this feature's)
# Exit codes: 0 pass, 1 fail. Writes nothing.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && env pwd -P)"
HOOKS="${HOOKS:-$HERE/hooks}"
export PYTHONDONTWRITEBYTECODE=1
fail=0
check() {  # $1 = name, $2 = expected exit code, $3 = hook file, $4 = hook JSON input
  local rc=0 err
  err="$(printf '%s' "$4" | python3 "$HOOKS/$3" 2>&1 >/dev/null)" || rc=$?
  if [ "$rc" -eq "$2" ]; then echo "ok   $1"; else echo "FAIL $1 (exit $rc, want $2)"; fail=1; fi
  LAST_ERR="$err"
}
# The sample secret is joined at run time, so that no file holds one.
sample="gh""p_""$(printf 'A1b2C3d4%.0s' 1 2 3 4 5)"
check "secret_guard blocks a token in Write content" 2 secret_guard.py \
  "{\"tool_name\": \"Write\", \"tool_input\": {\"file_path\": \"/tmp/x\", \"content\": \"t = $sample\"}}"
case "$LAST_ERR" in
  *"$sample"*) echo "FAIL secret_guard prints the secret"; fail=1 ;;
  *"GitHub token"*) echo "ok   secret_guard names the kind, not the value" ;;
  *) echo "FAIL secret_guard message: $LAST_ERR"; fail=1 ;;
esac
check "secret_guard lets clean content through" 0 secret_guard.py \
  '{"tool_name": "Write", "tool_input": {"file_path": "/tmp/x", "content": "hello"}}'
check "git_push_guard blocks a remote branch deletion by colon refspec" 2 git_push_guard.py \
  '{"tool_name": "Bash", "tool_input": {"command": "git push origin :main"}}'
check "git_push_guard lets a normal push through" 0 git_push_guard.py \
  '{"tool_name": "Bash", "tool_input": {"command": "git push origin main"}}'
check "rm_guard refuses a delete of the root folder" 2 rm_guard.py \
  '{"tool_name": "Bash", "cwd": "/tmp", "tool_input": {"command": "rm -rf /"}}'
check "rm_guard refuses a delete of everything in the home folder" 2 rm_guard.py \
  '{"tool_name": "Bash", "cwd": "/tmp", "tool_input": {"command": "rm -rf ~/*"}}'
check "rm_guard lets a delete of a project folder through" 0 rm_guard.py \
  '{"tool_name": "Bash", "cwd": "/tmp/project", "tool_input": {"command": "rm -rf build/out"}}'
exit "$fail"
