#!/usr/bin/env bash
# Link ~/.claude, ~/.codex and ~/.agents/skills to this repository, build the Codex hooks file and
# put the values of harness/codex.toml into the Codex config.
# Shows what it would do by default; --apply does it. Anything in the way is renamed to
# <name>.backup-<time>, never deleted.
set -euo pipefail

usage() { echo "usage: scripts/deploy.sh [--apply]"; }

apply=false
case "${1:-}" in
  "") ;;
  --apply) apply=true ;;
  -h|--help) usage; exit 0 ;;
  *) usage >&2; exit 2 ;;
esac
if [ $# -gt 1 ]; then usage >&2; exit 2; fi

repo=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)
stamp=$(date +%Y%m%d-%H%M%S)
command -v python3 >/dev/null || { echo "ERROR: python3 is required" >&2; exit 1; }

link() {
  local path=$1 target=$2 backup="$1.backup-$stamp"
  if [ -L "$path" ] && [ "$(readlink "$path")" = "$target" ]; then
    echo "ok      $path"
    return
  fi
  if [ -e "$path" ] || [ -L "$path" ]; then
    if [ -e "$backup" ] || [ -L "$backup" ]; then
      echo "ERROR: $backup already exists" >&2
      exit 1
    fi
    echo "backup  $path -> $backup"
    if $apply; then mv "$path" "$backup"; fi
  fi
  echo "link    $path -> $target"
  if $apply; then
    mkdir -p "$(dirname "$path")"
    ln -s "$target" "$path"
  fi
}

# Check first: a broken hook rule or a config that cannot be merged stops the run before anything
# changes.
python3 "$repo/scripts/build_hooks.py"
python3 "$repo/scripts/merge_codex_config.py" --out "$repo/codex/config.toml" --dry-run >/dev/null

link "$HOME/.claude" "$repo/claude"
link "$HOME/.codex" "$repo/codex"
link "$HOME/.agents/skills" "$repo/skills"

if $apply; then
  python3 "$repo/scripts/build_hooks.py" --out "$repo/codex/hooks.json"
  python3 "$repo/scripts/merge_codex_config.py" --out "$repo/codex/config.toml"
else
  echo "build   $repo/codex/hooks.json"
  python3 "$repo/scripts/merge_codex_config.py" --out "$repo/codex/config.toml" --dry-run
  echo
  echo "Preview only. Quit Claude Code and Codex, then run: scripts/deploy.sh --apply"
fi
