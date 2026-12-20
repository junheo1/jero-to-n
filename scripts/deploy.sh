#!/usr/bin/env bash
# Link ~/.claude, ~/.codex and ~/.agents/skills to this repository, build the Codex hooks file and
# the Codex profiles of the jflow role cards, and put the values of harness/codex.toml into the
# Codex config.
# Shows what it would do by default; --apply does it. Anything in the way is renamed to
# <name>.backup-<time>, never deleted. A gh older than the jflow cards need only gets a warning.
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

# The jflow cards use `gh pr checks --watch` (gh 2.5.1), `gh run rerun --failed` (2.6.0) and
# `gh pr view --json headRefOid` (2.18.0).
min_gh=2.18.0
check_gh() {
  local found oldest
  if ! command -v gh >/dev/null; then
    echo "WARNING: gh not found; the pull request steps of jflow need gh $min_gh or newer" >&2
    return
  fi
  # Without telemetry: asking the version must not write into the home folder.
  found=$(GH_TELEMETRY=false gh --version 2>/dev/null | sed -n '1s/^gh version \([0-9][0-9]*\.[0-9][0-9]*\.[0-9][0-9]*\).*/\1/p')
  if [ -z "$found" ]; then
    echo "WARNING: gh did not tell its version; the pull request steps of jflow need gh $min_gh or newer" >&2
    return
  fi
  oldest=$(printf '%s\n%s\n' "$min_gh" "$found" | sort -t. -k1,1n -k2,2n -k3,3n | head -n 1)
  if [ "$oldest" != "$min_gh" ]; then
    echo "WARNING: gh $found is older than $min_gh; the pull request steps of jflow (waiting for CI," \
      "rerunning failed checks, checking the pushed commit) will fail until gh is updated" >&2
  fi
}
check_gh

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
python3 "$repo/scripts/build_codex_agents.py" --check

link "$HOME/.claude" "$repo/claude"
link "$HOME/.codex" "$repo/codex"
link "$HOME/.agents/skills" "$repo/skills"

if $apply; then
  python3 "$repo/scripts/build_hooks.py" --out "$repo/codex/hooks.json"
  python3 "$repo/scripts/build_codex_agents.py" --out "$repo/codex"
  python3 "$repo/scripts/merge_codex_config.py" --out "$repo/codex/config.toml"
else
  echo "build   $repo/codex/hooks.json"
  echo "build   $repo/codex/jflow-{plan,test,work,review}.config.toml"
  python3 "$repo/scripts/merge_codex_config.py" --out "$repo/codex/config.toml" --dry-run
  echo
  echo "Preview only. Quit Claude Code and Codex, then run: scripts/deploy.sh --apply"
fi
