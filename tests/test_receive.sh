#!/usr/bin/env bash
# Tests for scripts/receive.sh on a temp copy of this repository and a fake vault folder C.
# Usage: tests/test_receive.sh
# Needs bash 3.2 or later, python3 3.9 or later and git. Works on Linux and macOS.
set -euo pipefail
# shellcheck source=tests/lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

W="$TMP/repo"   # B: copy of this repository
A="$TMP/a"      # A's version of the features (what A would put into C)
C="$TMP/c"      # the vault folder C
mkdir -p "$W" "$A"
copy_repo "$W"
export HOME="$TMP/home"
unset JERO_RELAY
mkdir -p "$HOME"
cd "$W"
R=(bash "$W/scripts/receive.sh" --from "$C" --repo "$W")
cp -R "$W/harness" "$W/skills" "$A/"

tree_b() { python3 "$W/tools/treehash.py" tree --repo "$W" "$1"; }
tree_a() { python3 "$W/tools/treehash.py" tree "$A/$1"; }
# make_c [--base F=H]... [--delete F=H]... F...: C holds A's folders of F, outbox.list, CHANGES.md
make_c() {
  local args=() feats=() f
  rm -rf "$C"; mkdir -p "$C"
  while [ $# -gt 0 ]; do
    case "$1" in
      --base|--delete) args+=("$1" "$2"); shift ;;
      *) feats+=("$1") ;;
    esac
    shift
  done
  for f in ${feats[@]+"${feats[@]}"}; do mkdir -p "$C/$(dirname "$f")"; cp -R "$A/$f" "$C/$f"; done
  python3 "$W/tools/treehash.py" --list --root "$A" ${args[@]+"${args[@]}"} ${feats[@]+"${feats[@]}"} > "$C/outbox.list"
  {
    echo "# Changes"
    for f in ${feats[@]+"${feats[@]}"}; do printf '\n## %s\nfrom: A\n## Change\nnote for %s\n' "$f" "$f"; done
  } > "$C/CHANGES.md"
}
redigest() {  # rewrite the digest line of C/outbox.list after an edit of its lines
  python3 - "$C/outbox.list" "$W/tools" <<'PYEOF'
import sys
sys.path.insert(0, sys.argv[2])
import outbox
p = sys.argv[1]
lines = open(p, encoding="utf-8").read().splitlines()[:-1]
open(p, "w", encoding="utf-8").write("\n".join(lines) + "\n" + outbox.digest_line(lines) + "\n")
PYEOF
}
state() { snap "$W"; git -C "$W" rev-parse HEAD; git -C "$W" status --porcelain --untracked-files=all; }
commit_all() { gitc "$W" add -A; gitc "$W" commit -q -m "${1:-step}"; }
bases_of() { grep "^$1  " "$W/upstream/BASES" | awk '{print $2}'; }

# --- usage -------------------------------------------------------------------------------
n="no --from and no JERO_RELAY: usage error (exit 2)"
run bash "$W/scripts/receive.sh" --repo "$W"
if [ "$RC" -eq 2 ]; then ok "$n"; else no "$n"; fi

# --- add, change, delete -----------------------------------------------------------------
TDD0="$(tree_b skills/tdd)" COR0="$(tree_b skills/correct)"
echo "A's change" >> "$A/skills/tdd/SKILL.md"
mkdir -p "$A/skills/newone/bin"
printf 'description = "new"\nrequires = []\n' > "$A/skills/newone/feature.toml"
printf -- '---\nname: newone\n---\n' > "$A/skills/newone/SKILL.md"
printf '#!/bin/sh\necho hi\n' > "$A/skills/newone/bin/tool.sh"
make_c --base "skills/tdd=$TDD0" --delete "skills/correct=$COR0" skills/tdd skills/newone

n="dry run lists add, change and delete and changes nothing"
before="$(state)"
run "${R[@]}"
if [ "$RC" -eq 0 ] && has "receive: add skills/newone" && has "receive: change skills/tdd" \
  && has "receive: delete skills/correct" && has "dry run; nothing changed" && [ "$(state)" = "$before" ]; then ok "$n"; else no "$n"; fi

n="--apply writes, commits nothing, makes #! files executable, writes BASES"
head0="$(git rev-parse HEAD)"
run "${R[@]}" --apply
if [ "$RC" -eq 0 ] && [ "$(git rev-parse HEAD)" = "$head0" ] && [ -x skills/newone/bin/tool.sh ] \
  && [ ! -x skills/newone/SKILL.md ] && grep -q "A's change" skills/tdd/SKILL.md && [ ! -e skills/correct ] \
  && [ "$(bases_of skills/tdd)" = "$(tree_a skills/tdd)" ] && [ "$(bases_of skills/correct)" = deleted ] \
  && [ "$(bases_of skills/newone)" = "$(tree_a skills/newone)" ] \
  && has "next: review git diff; scripts/install.sh --apply"; then ok "$n"; else no "$n"; fi

n="a second --apply says nothing to do"
before="$(state)"
run "${R[@]}" --apply
if [ "$RC" -eq 0 ] && has "receive: nothing to do" && [ "$(state)" = "$before" ]; then ok "$n"; else no "$n"; fi
commit_all received

n="an already received entry plus a local change in B: nothing to do, no conflict"
echo "B's own change" >> skills/tdd/SKILL.md
commit_all "B change"
run "${R[@]}" --apply
if [ "$RC" -eq 0 ] && has "receive: nothing to do" && ! has "stop:"; then ok "$n"; else no "$n"; fi

n="B deleted a feature it had received; C still holds that tree: not added again"
git rm -rq skills/newone
commit_all "B deletes newone"
run "${R[@]}" --apply
if [ "$RC" -eq 0 ] && has "receive: nothing to do" && [ ! -e skills/newone ]; then ok "$n"; else no "$n"; fi

n="B deleted a feature that A changed since: changed on both sides (stop)"
echo "more from A" >> "$A/skills/newone/SKILL.md"
make_c --base "skills/newone=$(bases_of skills/newone)" skills/newone
before="$(state)"
run "${R[@]}" --apply
if [ "$RC" -eq 1 ] && has "stop: skills/newone changed on both sides" && [ "$(state)" = "$before" ]; then ok "$n"; else no "$n"; fi
run "${R[@]}" --apply --keep skills/newone
commit_all "keep newone deleted"

# --- conflicts, --take, --keep -----------------------------------------------------------
n="changed on both sides: stop with the diff and the change note"
echo "A again" >> "$A/skills/tdd/SKILL.md"
echo "A changes unslop" >> "$A/skills/unslop/SKILL.md"
echo "B changes unslop" >> skills/unslop/SKILL.md
commit_all "B changes unslop"
make_c --base "skills/tdd=$TDD0" --base "skills/unslop=$(tree_a skills/correct)" skills/tdd skills/unslop
before="$(state)"
run "${R[@]}" --apply
if [ "$RC" -eq 1 ] && has "stop: skills/tdd changed on both sides" && has "stop: skills/unslop changed on both sides" \
  && has "next: compare below, then scripts/receive.sh --apply --take skills/tdd, or --keep skills/tdd" \
  && has "+A again" && has "-B's own change" && has "note for skills/tdd" && [ "$(state)" = "$before" ]; then ok "$n"; else no "$n"; fi

n="two conflicts: --take X works while Y still conflicts; then --keep Y; then --apply has nothing to do"
run "${R[@]}" --apply --take skills/tdd
t1=$RC o1=$OUT
run "${R[@]}" --apply --keep skills/unslop
t2=$RC o2=$OUT
run "${R[@]}" --apply
if [ "$t1" -eq 0 ] && [ "$t2" -eq 0 ] && [ "$RC" -eq 0 ] && has "receive: nothing to do" \
  && grep -q "A again" skills/tdd/SKILL.md && ! grep -q "B's own change" skills/tdd/SKILL.md \
  && grep -q "B changes unslop" skills/unslop/SKILL.md && [ "$(bases_of skills/unslop)" = "$(tree_a skills/unslop)" ]; then ok "$n"
else OUT="$o1
$o2
$OUT"; no "$n"; fi
commit_all "resolved"

n="a delete line for a feature B changed since its base: stop; --keep records it; the next run has nothing to do"
echo "B changes tdd" >> skills/tdd/SKILL.md
commit_all "B changes tdd"
make_c --delete "skills/tdd=$(tree_a skills/tdd)"
before="$(state)"
run "${R[@]}" --apply
d1=$RC
same=0; if [ "$(state)" = "$before" ]; then same=1; fi
run "${R[@]}" --apply --keep skills/tdd
d2=$RC
run "${R[@]}" --apply
if [ "$d1" -eq 1 ] && [ "$same" -eq 1 ] && [ "$d2" -eq 0 ] && [ "$RC" -eq 0 ] && has "receive: nothing to do" \
  && [ -f skills/tdd/SKILL.md ] && [ "$(bases_of skills/tdd)" = "seen-delete:$(tree_a skills/tdd)" ]; then ok "$n"; else no "$n"; fi
commit_all "keep tdd"

n="a delete removes tracked files only; ignored files stay and are named"
mkdir -p skills/spec-interview/.venv
echo "local" > skills/spec-interview/.venv/x
make_c --delete "skills/spec-interview=$(tree_b skills/spec-interview)"
run "${R[@]}" --apply
if [ "$RC" -eq 0 ] && [ ! -e skills/spec-interview/SKILL.md ] && [ -f skills/spec-interview/.venv/x ] \
  && has "ignored files kept in skills/spec-interview"; then ok "$n"; else no "$n"; fi
commit_all "spec-interview deleted"

n="the same delete again with only ignored files left: nothing to do, no conflict"
run "${R[@]}" --apply
if [ "$RC" -eq 0 ] && has "receive: nothing to do" && ! has "changed on both sides"; then ok "$n"; else no "$n"; fi

n="a conflict shows source files only: B's ignored files and junk in C stay out of the output"
mkdir -p skills/unslop/.venv "$A/skills/unslop/__pycache__"
echo "LOCAL-ONLY-VALUE" > skills/unslop/.venv/token
echo "junk" > "$A/skills/unslop/__pycache__/a.pyc"
echo "B changes unslop again" >> skills/unslop/SKILL.md
commit_all "B changes unslop again"
echo "A changes unslop again" >> "$A/skills/unslop/SKILL.md"
make_c --base "skills/unslop=$(bases_of skills/unslop)" skills/unslop
run "${R[@]}" --apply
if [ "$RC" -eq 1 ] && has "stop: skills/unslop changed on both sides" && has "+A changes unslop again" \
  && ! has "LOCAL-ONLY-VALUE" && ! has ".venv" && ! has "stray"; then ok "$n"; else no "$n"; fi
run "${R[@]}" --apply --keep skills/unslop
rm -rf skills/unslop/.venv "$A/skills/unslop/__pycache__"
commit_all "keep unslop"

# --- stops: exit 1, repo and git state unchanged -----------------------------------------
stop_case() {  # $1 = name, $2 = text the output must hold; C is set up
  local before
  before="$(state)"
  run "${R[@]}" --apply
  if [ "$RC" -eq 1 ] && has "stop: " && has "$2" && [ "$(state)" = "$before" ]; then ok "$1"; else no "$1"; fi
}
reset_a() { rm -rf "$A"; mkdir -p "$A"; cp -R "$W/harness" "$W/skills" "$A/"; }
reset_a
echo "A change" >> "$A/skills/unslop/SKILL.md"
B_UNSLOP="$(tree_b skills/unslop)"

make_c --base "skills/unslop=$B_UNSLOP" skills/unslop
rm "$C/skills/unslop/LICENSE"
stop_case "stop: a listed file is missing in C" "vault not fully synced"
make_c --base "skills/unslop=$B_UNSLOP" skills/unslop
echo "late" >> "$C/skills/unslop/README.md"
stop_case "stop: a listed file has another hash" "vault not fully synced"
make_c --base "skills/unslop=$B_UNSLOP" skills/unslop
echo x > "$C/skills/unslop/extra.md"
stop_case "stop: an unlisted file inside a listed feature" "not in outbox.list: skills/unslop/extra.md"
make_c --base "skills/unslop=$B_UNSLOP" skills/unslop
python3 - "$C/outbox.list" <<'PYEOF'
import sys
p = sys.argv[1]
t = open(p).read().replace("# digest sha256:", "# digest sha256:0")
open(p, "w").write(t)
PYEOF
stop_case "stop: a bad digest line" "digest does not match"
make_c --base "skills/unslop=$B_UNSLOP" skills/unslop
sed 's#  skills/unslop/README.md#  skills/unslop/../README.md#' "$C/outbox.list" > "$C/l" && mv "$C/l" "$C/outbox.list"; redigest
stop_case "stop: a .. path" "unsafe path"
make_c --base "skills/unslop=$B_UNSLOP" skills/unslop
sed 's#  skills/unslop/README.md#  /skills/unslop/README.md#' "$C/outbox.list" > "$C/l" && mv "$C/l" "$C/outbox.list"; redigest
stop_case "stop: an absolute path" "unsafe path"
make_c --base "skills/unslop=$B_UNSLOP" skills/unslop
grep 'skills/unslop/README.md' "$C/outbox.list" | sed 's#README.md#readme.md#' > "$C/extra"
python3 - "$C/outbox.list" "$C/extra" <<'PYEOF'
import sys
p, e = sys.argv[1], sys.argv[2]
lines = open(p).read().splitlines()
lines.insert(-1, open(e).read().strip())
open(p, "w").write("\n".join(lines) + "\n")
PYEOF
redigest
stop_case "stop: two paths equal case-folded" "differ only in case"
make_c --base "skills/unslop=$B_UNSLOP" skills/unslop
ln -s SKILL.md "$C/skills/unslop/link.md"
stop_case "stop: a symlink in C" "symlink"
make_c --base "skills/unslop=$B_UNSLOP" skills/unslop
nonascii="skills/unslop/caf$(printf '\303\251').md"
cp "$C/skills/unslop/README.md" "$C/$nonascii"
python3 - "$C/outbox.list" "$C/$nonascii" "$nonascii" <<'PYEOF'
import hashlib, sys
p, f, rel = sys.argv[1:]
lines = open(p, encoding="utf-8").read().splitlines()
lines.insert(-1, hashlib.sha256(open(f, "rb").read()).hexdigest() + "  " + rel)
open(p, "w", encoding="utf-8").write("\n".join(lines) + "\n")
PYEOF
redigest
stop_case "stop: a non-ASCII name" "printable ASCII"
mkdir -p "$TMP/elsewhere"
ln -s "$TMP/elsewhere" skills/unslop/ref
commit_all "B link"
mkdir -p "$A/skills/unslop/ref"; echo x > "$A/skills/unslop/ref/a.md"; rm -f "$A/skills/unslop/ref/.keep"
make_c --base "skills/unslop=$(tree_b skills/unslop 2>/dev/null || echo none)" skills/unslop
stop_case "stop: a written path whose parent in B is a symlink" "skills/unslop/ref is a symlink in B"
git rm -q skills/unslop/ref; commit_all "rm link"; rm -r "$A/skills/unslop/ref"
B_UNSLOP="$(tree_b skills/unslop)"
mkdir -p "$A/skills/unslop/.venv"; echo x > "$A/skills/unslop/.venv/a.txt"
make_c --base "skills/unslop=$B_UNSLOP" skills/unslop
stop_case "stop: a path that B's git ignores" "ignored by git"
rm -r "$A/skills/unslop/.venv"
printf 'key: %s\n' "xox""b-""1234567890-abcdefghij" >> "$A/skills/unslop/README.md"
make_c --base "skills/unslop=$B_UNSLOP" skills/unslop
stop_case "stop: a secret in C (the match is not printed)" "secret in"
if has "1234567890-abcdefghij"; then no "the secret itself is not printed"; else ok "the secret itself is not printed"; fi
reset_a
echo "A change" >> "$A/skills/unslop/SKILL.md"
make_c --base "skills/unslop=$B_UNSLOP" skills/unslop
echo "uncommitted" >> skills/unslop/README.md
stop_case "stop: an uncommitted change in a written feature" "uncommitted change in skills/unslop"
git checkout -q -- skills/unslop/README.md
echo "note" > skills/unslop/my-notes.txt
stop_case "stop: an untracked file in a written feature" "uncommitted change in skills/unslop"
rm skills/unslop/my-notes.txt

n="--apply with an uncommitted upstream/BASES still works (BASES is not a change in the way)"
echo "# local edit" >> upstream/BASES
run "${R[@]}" --apply
if [ "$RC" -eq 0 ] && grep -q "A change" skills/unslop/SKILL.md; then ok "$n"; else no "$n"; fi
commit_all "unslop"

n="warnings: a feature without a CHANGES.md section, a folder in C not in outbox.list"
echo "again" >> "$A/skills/unslop/SKILL.md"
make_c --base "skills/unslop=$(tree_b skills/unslop)" skills/unslop
echo "# Changes" > "$C/CHANGES.md"
mkdir -p "$C/skills/stray"; echo x > "$C/skills/stray/SKILL.md"
run "${R[@]}"
if [ "$RC" -eq 0 ] && has "warning: no section for skills/unslop in CHANGES.md" \
  && has "warning: $C/skills/stray is not in outbox.list"; then ok "$n"; else no "$n"; fi

finish
