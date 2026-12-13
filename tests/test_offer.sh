#!/usr/bin/env bash
# Tests for scripts/offer.sh on a temp copy of this repository.
# Usage: tests/test_offer.sh
# Needs bash 3.2 or later, python3 3.9 or later and git. Works on Linux and macOS.
set -euo pipefail
# shellcheck source=tests/lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

W="$TMP/repo"
mkdir -p "$W"
copy_repo "$W"
export HOME="$TMP/home"
mkdir -p "$HOME"
cd "$W"
O=(bash "$W/scripts/offer.sh" --repo "$W")
state() { snap "$W"; git -C "$W" status --porcelain --untracked-files=all; }
commit_all() { gitc "$W" add -A; gitc "$W" commit -q -m "${1:-step}"; }
tree_b() { python3 "$W/tools/treehash.py" tree --repo "$W" "$1"; }
field() { sed -n "s/^$2: //p" "$W/upstream/$1.md"; }
bases_of() { grep "^$1  " "$W/upstream/BASES" | awk '{print $2}'; }
# Offers already in this repository's upstream/ are copied too; the counts below add to them.
pre="$(find "$W/upstream/harness" "$W/upstream/skills" -maxdepth 1 -name '*.md' 2>/dev/null | wc -l | tr -d ' ')"

n="usage: no feature is a usage error (exit 2)"
run "${O[@]}"
if [ "$RC" -eq 2 ]; then ok "$n"; else no "$n"; fi

n="--dry-run changes nothing"
before="$(state)"
run "${O[@]}" --dry-run skills/tdd
if [ "$RC" -eq 0 ] && has "dry run; nothing changed" && [ "$(state)" = "$before" ]; then ok "$n"; else no "$n"; fi

n="offer skills/tdd makes the copy and a note with base none and a TODO body"
run "${O[@]}" skills/tdd
if [ "$RC" -eq 0 ] && cmp -s skills/tdd/SKILL.md upstream/skills/tdd/SKILL.md && [ -f upstream/skills/tdd/LICENSE ] \
  && [ "$(field skills/tdd base)" = none ] && [ "$(field skills/tdd tree)" = "$(tree_b skills/tdd)" ] \
  && [ "$(field skills/tdd from)" = B ] && [ "$(field skills/tdd source)" = "$(git rev-parse --short HEAD)" ] \
  && grep -q '^TODO: describe the change$' upstream/skills/tdd.md && grep -q '^# skills/tdd$' upstream/skills/tdd.md; then ok "$n"; else no "$n"; fi

n="--check fails while the note says TODO"
run "${O[@]}" --check
if [ "$RC" -eq 1 ] && has "skills/tdd: the note still says TODO"; then ok "$n"; else no "$n"; fi

n="a second offer keeps the note body and updates the fields"
printf '## Change\nBetter wording.\n## Check\nRead it.\n' > "$TMP/body"
python3 - upstream/skills/tdd.md "$TMP/body" <<'PYEOF'
import sys
p, b = sys.argv[1], sys.argv[2]
head = open(p).read().split("## Change")[0]
open(p, "w").write(head + open(b).read())
PYEOF
commit_all "offer tdd"
echo "more" >> skills/tdd/SKILL.md
run "${O[@]}" skills/tdd
if [ "$RC" -eq 0 ] && grep -q '^Better wording.$' upstream/skills/tdd.md && ! grep -q TODO upstream/skills/tdd.md \
  && [ "$(field skills/tdd source)" = "$(git rev-parse --short HEAD)-dirty" ] \
  && [ "$(field skills/tdd tree)" = "$(tree_b skills/tdd)" ] && cmp -s skills/tdd/SKILL.md upstream/skills/tdd/SKILL.md; then ok "$n"; else no "$n"; fi
commit_all "tdd change"

n="--check passes with a written note"
run "${O[@]}" --check
if [ "$RC" -eq 0 ] && has "ok ($((pre + 1)) offered)"; then ok "$n"; else no "$n"; fi

n="--check fails after the source changes"
echo "later" >> skills/tdd/SKILL.md
run "${O[@]}" --check
if [ "$RC" -eq 1 ] && has "skills/tdd: the source changed since the offer"; then ok "$n"; else no "$n"; fi
git checkout -q -- skills/tdd/SKILL.md

n="--note FILE replaces the body"
printf '## Change\nFrom a file.\n## Check\nx\n' > "$TMP/note"
run "${O[@]}" skills/unslop --note "$TMP/note"
if [ "$RC" -eq 0 ] && grep -q '^From a file.$' upstream/skills/unslop.md; then ok "$n"; else no "$n"; fi
commit_all "offer unslop"

n="a secret in the feature: exit 1, nothing written"
printf 'key: %s\n' "xox""b-""1234567890-abcdefghij" >> skills/correct/SKILL.md
commit_all "secret"
before="$(state)"
run "${O[@]}" skills/correct
if [ "$RC" -eq 1 ] && has "secret in" && ! has "1234567890-abcdefghij" && [ "$(state)" = "$before" ]; then ok "$n"; else no "$n"; fi
gitc "$W" revert --no-edit HEAD >/dev/null

n="a secret in the --note file: exit 1, nothing written"
printf '## Change\n%s\n' "xox""b-""1234567890-abcdefghij" > "$TMP/badnote"
before="$(state)"
run "${O[@]}" skills/correct --note "$TMP/badnote"
if [ "$RC" -eq 1 ] && has "secret in $TMP/badnote" && [ "$(state)" = "$before" ]; then ok "$n"; else no "$n"; fi

n="an untracked file in the feature: exit 1, named"
echo "draft" > skills/correct/draft.md
before="$(state)"
run "${O[@]}" skills/correct
if [ "$RC" -eq 1 ] && has "untracked file in skills/correct: skills/correct/draft.md" && [ "$(state)" = "$before" ]; then ok "$n"; else no "$n"; fi
rm skills/correct/draft.md

n="--clear of a feature that is not offered: exit 1"
before="$(state)"
run "${O[@]}" --clear skills/correct
if [ "$RC" -eq 1 ] && [ "$(state)" = "$before" ]; then ok "$n"; else no "$n"; fi

n="--clear --dry-run changes nothing"
run "${O[@]}" --dry-run --clear skills/tdd
if [ "$RC" -eq 0 ] && [ "$(state)" = "$before" ]; then ok "$n"; else no "$n"; fi

n="--clear skills/tdd removes its copy and note only and sets its BASES line to the offered tree"
offered="$(field skills/tdd tree)"
rest_before="$(snap "$W/upstream/skills/unslop" "$W/upstream/skills/unslop.md" "$W/upstream/README.md" "$W/skills")"
run "${O[@]}" --clear skills/tdd
if [ "$RC" -eq 0 ] && [ ! -e upstream/skills/tdd ] && [ ! -e upstream/skills/tdd.md ] && [ "$(bases_of skills/tdd)" = "$offered" ] \
  && [ "$(snap "$W/upstream/skills/unslop" "$W/upstream/skills/unslop.md" "$W/upstream/README.md" "$W/skills")" = "$rest_before" ] \
  && [ -z "$(bases_of skills/unslop)" ]; then ok "$n"; else no "$n"; fi
commit_all "clear tdd"

# --- offer, then A takes and changes it, then B receives, then --clear (review N-M6) ------
n="offer -> A changes it -> receive -> --clear keeps BASES -> B changes it -> receive: nothing to do"
C="$TMP/c" A="$TMP/a"
offered="$(field skills/unslop tree)"
mkdir -p "$A/skills"; cp -R upstream/skills/unslop "$A/skills/unslop"
echo "A improves it" >> "$A/skills/unslop/SKILL.md"
mkdir -p "$C/skills"; cp -R "$A/skills/unslop" "$C/skills/unslop"
python3 "$W/tools/treehash.py" --list --root "$A" --base "skills/unslop=$offered" skills/unslop > "$C/outbox.list"
printf '## skills/unslop\nA took it and improved it\n' > "$C/CHANGES.md"
R=(bash "$W/scripts/receive.sh" --repo "$W" --from "$C")
run "${R[@]}" --apply
r1=$RC
commit_all "received unslop"
hA="$(bases_of skills/unslop)"
run "${O[@]}" --clear skills/unslop
c1=$RC
commit_all "clear unslop"
echo "B changes it again" >> skills/unslop/SKILL.md
commit_all "B unslop"
run "${R[@]}" --apply
if [ "$r1" -eq 0 ] && [ "$c1" -eq 0 ] && [ "$hA" = "$(python3 "$W/tools/treehash.py" tree "$A/skills/unslop")" ] \
  && [ "$(bases_of skills/unslop)" = "$hA" ] && [ "$RC" -eq 0 ] && has "receive: nothing to do"; then ok "$n"; else no "$n"; fi

finish
