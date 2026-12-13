#!/usr/bin/env bash
# Tests for scripts/receive.sh on a temp copy of this repository and a fake vault folder.
# Usage: tests/test_receive.sh
# Needs bash 3.2 or later, python3 3.9 or later and git. Works on Linux and macOS.
set -euo pipefail
# shellcheck source=tests/lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

W="$TMP/repo"   # B: copy of this repository
V="$TMP/vault"  # the vault folder, in A's layout
mkdir -p "$W"
copy_repo "$W"
export HOME="$TMP/home"
unset JERO_RELAY
mkdir -p "$HOME"
cd "$W"
R=(bash "$W/scripts/receive.sh" --from "$V" --repo "$W")
state() { git -C "$W" status --porcelain; }

# make_vault: A's copy of what B has, in A's layout, with DEPLOYED written.
make_vault() {
  rm -rf "$V"; mkdir -p "$V/skills" "$V/harness/claude" "$V/scripts/tools"
  cp -R "$W/skills/tdd" "$W/skills/unslop" "$V/skills/"
  rm "$V/skills/tdd/feature.toml" "$V/skills/unslop/feature.toml"
  cp -R "$W/skills/jverify/skills/jverify-basics" "$V/skills/"
  cp "$W/harness/core/AGENTS.md" "$V/harness/AGENTS.md"
  cp -R "$W/harness/core/hooks" "$W/harness/core/rules" "$V/harness/claude/"
  cp "$W/harness/core/files/statusline.conf" "$V/harness/claude/"
  cp "$W/harness/core/settings.json" "$V/harness/claude/settings.json"
  echo x > "$V/scripts/tools/build.py"
  printf 'commit: 0123456789abcdef0123\ntime: 2026-01-02T03:04:05+09:00\n' > "$V/scripts/DEPLOYED"
}

# --- nothing new --------------------------------------------------------------------------
make_vault
n="a vault that holds only what B has: nothing to add, B unchanged"
run "${R[@]}" --apply
if [ "$RC" -eq 0 ] && has "receive: nothing to add" && has "vault copy of commit 0123456789ab" \
  && ! has "add: " && ! has "differs: " && [ -z "$(state)" ]; then ok "$n"; else no "$n"; fi

n="settings.json and scripts/ are named as not received"
if has "not received: harness/claude/settings.json" && has "not received: scripts/"; then ok "$n"; else no "$n"; fi

n="a skill B keeps inside skills/jverify counts as there"
if ! has "jverify-basics"; then ok "$n"; else no "$n"; fi

# --- new items ----------------------------------------------------------------------------
mkdir -p "$V/skills/new-skill/scripts" "$V/skills/new-skill/__pycache__" "$V/skills/THIRD_PARTY"
# shellcheck disable=SC2016  # the backticks are text of the SKILL.md
printf -- '---\nname: new-skill\ndescription: Does a "new" thing alpha beta gamma delta alpha beta gamma delta alpha beta gamma delta alpha beta gamma delta alpha beta gamma delta alpha beta gamma delta. Use when asked.\n---\n# New\nLoad `tdd`, then `unslop`, never `not-there` or `jverify-basics`.\n' > "$V/skills/new-skill/SKILL.md"
printf '#!/bin/sh\necho hi\n' > "$V/skills/new-skill/scripts/run.sh"
echo junk > "$V/skills/new-skill/.DS_Store"; echo junk > "$V/skills/new-skill/__pycache__/x.pyc"
echo x > "$V/skills/THIRD_PARTY/LICENSE"; echo x > "$V/skills/README.md"
mkdir -p "$V/harness/claude/agents" "$V/harness/claude/flowx/bin"
echo agent > "$V/harness/claude/agents/flowx-chief.md"
echo agent > "$V/harness/claude/agents/helper.md"
echo hook > "$V/harness/claude/hooks/flowx_guard.py"
echo hook > "$V/harness/claude/hooks/new_guard.py"
echo tool > "$V/harness/claude/flowx/bin/flowx"
echo conf > "$V/harness/claude/extra.conf"

n="dry run: lists every new item and its place, changes nothing"
run "${R[@]}"
if [ "$RC" -eq 0 ] && has "add: skills/new-skill (2 files)" && has "add: harness/flowx/agents/flowx-chief.md" \
  && has "add: harness/core/agents/helper.md" && has "add: harness/flowx/hooks/flowx_guard.py" \
  && has "add: harness/core/hooks/new_guard.py" && has "add: harness/flowx/files/flowx (1 files)" \
  && has "add: harness/core/files/extra.conf" && has "add: harness/flowx/feature.toml (new feature)" \
  && has "dry run; nothing changed. --apply adds 7 item(s)" && [ -z "$(state)" ]; then ok "$n"; else no "$n"; fi

n="a folder without SKILL.md and a loose file in skills/ are left out and named"
if has "not received: skills/THIRD_PARTY" && has "not received: skills/README.md"; then ok "$n"; else no "$n"; fi

n="--apply writes the new items, a #! file executable, without junk, and commits nothing"
run "${R[@]}" --apply
if [ "$RC" -eq 0 ] && has "receive: added 7 item(s); nothing is committed" \
  && [ -x skills/new-skill/scripts/run.sh ] && [ ! -e skills/new-skill/.DS_Store ] && [ ! -e skills/new-skill/__pycache__ ] \
  && [ -f harness/flowx/files/flowx/bin/flowx ] && [ ! -x harness/flowx/files/flowx/bin/flowx ] \
  && [ -f harness/core/hooks/new_guard.py ] \
  && [ -z "$(git -C "$W" diff --cached --name-only)" ] && [ -z "$(git -C "$W" diff --name-only)" ]; then ok "$n"; else no "$n"; fi

n="a new feature gets a feature.toml that the tools read"
run python3 -c 'import sys; sys.path.insert(0, "tools"); import features
f = features.read_feature(".", "skills/new-skill"); d = f["description"]
print(d); print("cut at a word:", len(d) <= 120 and d.endswith(("alpha", "beta", "gamma", "delta")))
print(f["requires"]); print(features.read_feature(".", "harness/flowx"))'
if [ "$RC" -eq 0 ] && has "Does a new thing" && has "cut at a word: True" && has "TODO: describe harness/flowx" \
  && has "'requires': ['harness/core']" && has "['skills/tdd', 'skills/unslop']"; then ok "$n"; else no "$n"; fi

n="a second run adds nothing"
before="$(state)"
run "${R[@]}" --apply
if [ "$RC" -eq 0 ] && has "receive: nothing to add" && [ "$(state)" = "$before" ]; then ok "$n"; else no "$n"; fi

# --- what B has is kept -------------------------------------------------------------------
n="an item that differs is named and B's is kept"
echo "changed in A" >> "$V/skills/tdd/SKILL.md"; echo new > "$V/skills/tdd/extra.md"
echo "changed in A" >> "$V/harness/claude/hooks/secret_guard.py"
before="$(state)"
run "${R[@]}" --apply
if [ "$RC" -eq 0 ] && has "differs: skills/tdd (B is kept): SKILL.md, extra.md" \
  && has "differs: harness/core/hooks/secret_guard.py (B is kept)" && has "receive: nothing to add" \
  && [ "$(state)" = "$before" ] && [ ! -e skills/tdd/extra.md ]; then ok "$n"; else no "$n"; fi

# --- stops --------------------------------------------------------------------------------
stop_case() {  # name, text the stop must hold
  local before
  before="$(state)"
  run "${R[@]}" --apply
  if [ "$RC" -eq 1 ] && has "stop: " && has "$2" && has "receive: nothing changed" && [ "$(state)" = "$before" ]; then ok "$1"; else no "$1"; fi
}
mkdir -p "$V/skills/another"; printf -- '---\nname: another\ndescription: x\n---\n' > "$V/skills/another/SKILL.md"
mv "$V/scripts/DEPLOYED" "$TMP/DEPLOYED"
stop_case "stop: no scripts/DEPLOYED (vault not fully synced)" "no scripts/DEPLOYED"
mv "$TMP/DEPLOYED" "$V/scripts/DEPLOYED"
ln -s /etc/hosts "$V/skills/another/link"
stop_case "stop: a symlink in an item to add" "is a symlink"
rm "$V/skills/another/link"
printf 'token = "gh%s_%s"\n' "p" "A1b2C3d4A1b2C3d4A1b2C3d4A1b2C3d4A1b2C3d4" > "$V/skills/another/notes.md"
stop_case "stop: a secret in an item to add" "secret in"
if ! has "A1b2C3d4"; then ok "the secret is not printed"; else no "the secret is not printed"; fi
rm "$V/skills/another/notes.md"

n="a folder with neither skills/ nor harness/ stops"
mkdir -p "$TMP/empty"
run bash "$W/scripts/receive.sh" --from "$TMP/empty" --repo "$W"
if [ "$RC" -eq 1 ] && has "has neither skills/ nor harness/"; then ok "$n"; else no "$n"; fi

# --- usage --------------------------------------------------------------------------------
n="no --from and no JERO_RELAY is a usage error"
run bash "$W/scripts/receive.sh" --repo "$W"
if [ "$RC" -eq 2 ] && has "pass --from DIR or set JERO_RELAY"; then ok "$n"; else no "$n"; fi
n="an unknown option is a usage error"
run "${R[@]}" --take skills/tdd
if [ "$RC" -eq 2 ]; then ok "$n"; else no "$n"; fi

finish
