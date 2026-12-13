#!/usr/bin/env bash
# Add to this repository (B) what the vault folder has and B does not.
# Usage: scripts/receive.sh [--apply] [--from DIR] [--repo DIR]
#   (no option)   dry run: list what would be added, what differs and what is left out.
#   --apply       copy the missing items into the work tree; nothing is committed.
#   --from DIR    the vault folder (default $JERO_RELAY): skills/, harness/ and
#                 scripts/ as A publishes them.
#   --repo DIR    the repository to write (default: the one holding this script).
# An item is a skill folder, an agent, hook or rule file, a file or a folder of the Claude
# config folder. One that B already has is never written, also when it differs: the run
# names it and B's is kept. settings.json and scripts/ are never received. Where each
# item goes: tools/receiver.py.
# Stops before writing anything on: no scripts/DEPLOYED (vault not fully synced), a
# symlink or a secret in what it would add.
# Exit codes: 0 done or nothing to do, 1 stop (nothing changed), 2 usage.
# Needs bash 3.2 or later, git and python3 3.9 or later ($PYTHON names another interpreter).
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && env pwd -P)"
TOOLS="$REPO/tools"
export PYTHONDONTWRITEBYTECODE=1
usage() { sed -n '3p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//' >&2; exit 2; }
APPLY=0 FROM="${JERO_RELAY:-}" TARGET="$REPO"
while [ $# -gt 0 ]; do
  case "$1" in
    --apply) APPLY=1 ;;
    --from|--repo)
      [ $# -ge 2 ] && [ -n "$2" ] || usage
      case "$1" in --from) FROM="$2" ;; *) TARGET="$2" ;; esac
      shift ;;
    -h|--help) sed -n '2,/^set -euo/p' "${BASH_SOURCE[0]}" | sed '$d; s/^# \{0,1\}//'; exit 0 ;;
    *) echo "receive: unknown argument $1" >&2; usage ;;
  esac
  shift
done
if [ -z "$FROM" ]; then echo "receive: no vault folder: pass --from DIR or set JERO_RELAY" >&2; usage; fi
[ -d "$TARGET" ] || { echo "receive: $TARGET is not a folder" >&2; exit 2; }
TARGET="$(cd "$TARGET" && env pwd -P)"
top="$(git -C "$TARGET" rev-parse --show-toplevel 2>/dev/null || true)"
if [ -z "$top" ] || [ "$(cd "$top" && env pwd -P)" != "$TARGET" ]; then
  echo "receive: $TARGET is not the top of a git work tree" >&2; exit 2
fi

PY="${PYTHON:-python3}"
command -v "$PY" >/dev/null 2>&1 || { echo "receive: $PY not found" >&2; exit 1; }
"$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' \
  || { echo "receive: $PY is older than Python 3.9" >&2; exit 1; }

args=(--repo "$TARGET" --from "$FROM")
if [ "$APPLY" -eq 1 ]; then args+=(--apply); fi
exec "$PY" "$TOOLS/receiver.py" "${args[@]}"
