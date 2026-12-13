#!/usr/bin/env bash
# Install jverify skills where Claude Code reads skills, without copying them.
#
# usage: install.sh [--dry-run | --apply | --check | --remove] [--skills-dir DIR]
#                   [--only NAME]...
#
#   --dry-run   (default) show what --apply would do; change nothing
#   --apply     for each skill, create DIR/<skill>/ as a real folder holding one symlink
#               per entry of skills/<skill>/ (all but tests/ and dot files) plus a marker
#   --check     change nothing; exit 0 when every chosen skill is installed and matches
#               this source, 1 if not
#   --remove    remove what --apply created (the links, the marker, then the empty folder)
#   --skills-dir DIR   skills folder to install into (default: ~/.claude/skills)
#   --only NAME        act on this skill only; repeat for more (default: every skill)
#
# The source of truth stays this folder: an edit here is live at once. The script refuses
# rather than guesses: it never touches a DIR/<skill> it did not create, nor anything in it
# that is not one of its own links, and it checks every chosen skill before changing any.
set -euo pipefail

MARKER=.jverify-install

usage() { awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0" >&2; exit 2; }
refuse() { echo "install: refused: $*" >&2; exit 1; }

# in_list WORD LIST...: exact membership.
in_list() {
  local w="$1" x
  shift
  for x in "$@"; do [ "$x" = "$w" ] && return 0; done
  return 1
}

MODE=dry-run
SKILLS_DIR="${HOME}/.claude/skills"
ONLY=()
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) MODE=dry-run ;;
    --apply) MODE=apply ;;
    --check) MODE=check ;;
    --remove) MODE=remove ;;
    --skills-dir) [ $# -ge 2 ] || usage; SKILLS_DIR="$2"; shift ;;
    --only) [ $# -ge 2 ] || usage; ONLY+=("$2"); shift ;;
    *) usage ;;
  esac
  shift
done

ROOT="$(cd "$(dirname "$0")" && pwd -P)"

case "$SKILLS_DIR" in
  /*) ;;
  *) refuse "skills folder must be an absolute path: $SKILLS_DIR" ;;
esac
[ -d "$SKILLS_DIR" ] || refuse "skills folder does not exist: $SKILLS_DIR"
[ ! -L "$SKILLS_DIR" ] || refuse "skills folder is a symlink: $SKILLS_DIR"
SKILLS_DIR="$(cd "$SKILLS_DIR" && pwd -P)"
case "$SKILLS_DIR" in
  / | "$HOME") refuse "not a skills folder: $SKILLS_DIR" ;;
esac

ALL=()
while IFS= read -r -d '' d; do
  ALL+=("${d##*/}")
done < <(find "$ROOT/skills" -mindepth 1 -maxdepth 1 -type d -name 'jverify-*' -print0 | sort -z)
[ "${#ALL[@]}" -gt 0 ] || refuse "no skills under $ROOT/skills"
if [ "${#ONLY[@]}" -eq 0 ]; then
  SKILLS=("${ALL[@]}")
else
  for s in "${ONLY[@]}"; do
    in_list "$s" "${ALL[@]}" || refuse "unknown skill: $s (known: ${ALL[*]})"
  done
  SKILLS=("${ONLY[@]}")
fi

# Per skill: SRC (its source folder), TARGET, ENTRIES (what gets a link).
setup() {
  SRC="$ROOT/skills/$1"
  TARGET="$SKILLS_DIR/$1"
  [ -f "$SRC/SKILL.md" ] || refuse "no SKILL.md in $SRC"
  ENTRIES=()
  local e
  while IFS= read -r -d '' e; do
    e="${e##*/}"
    case "$e" in
      tests | .* | __pycache__) ;;
      *) ENTRIES+=("$e") ;;
    esac
  done < <(find "$SRC" -mindepth 1 -maxdepth 1 -print0 | sort -z)
}

# State of the target: absent, ours (marker names this source), or foreign.
state() {
  if [ ! -e "$TARGET" ] && [ ! -L "$TARGET" ]; then echo absent; return; fi
  if [ -L "$TARGET" ] || [ ! -d "$TARGET" ]; then echo foreign; return; fi
  if [ -f "$TARGET/$MARKER" ] && [ ! -L "$TARGET/$MARKER" ] &&
    [ "$(cat "$TARGET/$MARKER")" = "$SRC" ]; then
    echo ours
  else
    echo foreign
  fi
}

# One line per item of an installed target: "<kind> <name>", kind one of
#   ok       a link to its own entry of the source
#   fix      a link of ours to fix: into the source but to another path or a gone entry
#   missing  an entry with no item
#   foreign  anything else: a file, a folder, a link pointing outside the source
# The marker and .DS_Store are left out.
items() {
  local e item name to
  for e in "${ENTRIES[@]}"; do
    [ -e "$TARGET/$e" ] || [ -L "$TARGET/$e" ] || echo "missing $e"
  done
  while IFS= read -r -d '' item; do
    name="${item##*/}"
    [ "$name" = "$MARKER" ] || [ "$name" = .DS_Store ] && continue
    if [ ! -L "$item" ]; then echo "foreign $name"; continue; fi
    to="$(readlink "$item")"
    case "$to" in
      "$SRC"/*) ;;
      *) echo "foreign $name"; continue ;;
    esac
    if in_list "$name" "${ENTRIES[@]}" && [ "$to" = "$SRC/$name" ]; then
      echo "ok $name"
    else
      echo "fix $name"
    fi
  done < <(find "$TARGET" -mindepth 1 -maxdepth 1 -print0)
}

# Check every chosen skill first: nothing changes unless all of them can be handled.
FAILED=0
for skill in "${SKILLS[@]}"; do
  setup "$skill"
  STATE="$(state)"
  if [ "$STATE" = foreign ]; then
    msg="$TARGET exists and was not created by this script from $SRC"
    if [ "$MODE" = check ]; then echo "$msg"; FAILED=1; continue; fi
    refuse "$msg; nothing changed"
  fi
  [ "$STATE" = ours ] || continue
  bad="$(items | sed -n 's/^foreign //p')"
  if [ -n "$bad" ]; then
    msg="$TARGET holds items this script did not create:"$'\n'"$bad"
    if [ "$MODE" = check ]; then echo "$msg"; FAILED=1; continue; fi
    refuse "$msg"$'\n'"nothing changed"
  fi
done

for skill in "${SKILLS[@]}"; do
  setup "$skill"
  STATE="$(state)"
  case "$MODE" in
    check)
      [ "$STATE" != foreign ] || continue
      if [ "$STATE" = absent ]; then echo "not installed: $TARGET"; FAILED=1; continue; fi
      out="$(items | grep -v '^ok ' || true)"
      [ -z "$(printf '%s' "$out" | grep '^foreign ' || true)" ] || continue
      if [ -n "$out" ]; then
        while IFS= read -r line; do
          case "$line" in
            missing\ *) echo "missing link: $TARGET/${line#* }" ;;
            *) echo "link to fix: $TARGET/${line#* }" ;;
          esac
        done <<<"$out"
        FAILED=1
        continue
      fi
      echo "ok: $TARGET -> $SRC"
      ;;
    dry-run | apply)
      FIX=()
      if [ "$STATE" = ours ]; then
        while IFS= read -r line; do
          case "$line" in fix\ *) FIX+=("${line#fix }") ;; esac
        done < <(items)
      else
        echo "create folder: $TARGET"
      fi
      for f in ${FIX[@]+"${FIX[@]}"}; do echo "remove link: $TARGET/$f"; done
      for e in "${ENTRIES[@]}"; do
        [ -L "$TARGET/$e" ] && [ "$(readlink "$TARGET/$e")" = "$SRC/$e" ] && continue
        echo "link: $TARGET/$e -> $SRC/$e"
      done
      [ "$MODE" = apply ] || continue
      if [ "$STATE" = absent ]; then
        mkdir "$TARGET"
        printf '%s\n' "$SRC" > "$TARGET/$MARKER"
      fi
      for f in ${FIX[@]+"${FIX[@]}"}; do rm -- "$TARGET/$f"; done
      for e in "${ENTRIES[@]}"; do
        [ -L "$TARGET/$e" ] || ln -s "$SRC/$e" "$TARGET/$e"
      done
      out="$(items | grep -v '^ok ' || true)"
      [ -z "$out" ] || { echo "$out" >&2; exit 1; }
      echo "installed: $TARGET -> $SRC"
      ;;
    remove)
      if [ "$STATE" = absent ]; then echo "not installed: $TARGET"; continue; fi
      while IFS= read -r line; do
        case "$line" in
          ok\ * | fix\ *)
            echo "remove link: $TARGET/${line#* }"
            rm -- "$TARGET/${line#* }"
            ;;
        esac
      done < <(items)
      if [ -e "$TARGET/.DS_Store" ]; then rm -- "$TARGET/.DS_Store"; fi
      rm -- "$TARGET/$MARKER"
      rmdir -- "$TARGET"
      echo "removed: $TARGET"
      ;;
  esac
done
[ "$MODE" != dry-run ] || echo "dry run: nothing changed (use --apply)"
exit "$FAILED"
