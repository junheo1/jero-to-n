#!/bin/bash
# Download the Go vulnerability database for offline govulncheck runs
# (govulncheck -db file://<dir>).
#
#   update-vulndb.sh [--dir DIR]             show what would be done (default, changes nothing)
#   update-vulndb.sh [--dir DIR] --apply     download and replace DIR
#   update-vulndb.sh [--dir DIR] --check     verify DIR holds a database; print its date
#
# DIR defaults to $JVERIFY_VULNDB, else ~/.cache/jverify/vulndb (static.py reads the same).
# Only the public database is downloaded; nothing about the repository is sent.
# The previous database is kept as DIR.prev (one generation).
# Exit: 0 ok, 1 --check found no usable database, 2 usage, 3 download or unpack failed.
set -euo pipefail

URL="https://vuln.go.dev/vulndb.zip"
MODE="dry-run"
DIR="${JVERIFY_VULNDB:-$HOME/.cache/jverify/vulndb}"

usage() { sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'; }
die() { echo "update-vulndb: $1" >&2; exit "${2:-3}"; }

while [ $# -gt 0 ]; do
  case "$1" in
    --dir) [ $# -ge 2 ] || die "--dir needs a value" 2; DIR="$2"; shift 2 ;;
    --url) [ $# -ge 2 ] || die "--url needs a value" 2; URL="$2"; shift 2 ;;
    --apply) MODE="apply"; shift ;;
    --check) MODE="check"; shift ;;
    --dry-run) MODE="dry-run"; shift ;;
    -h|--help) usage; exit 0 ;;
    *) die "unknown argument: $1" 2 ;;
  esac
done

[ -n "$DIR" ] || { usage >&2; exit 2; }
case "$DIR" in
  /*) ;;
  *) die "--dir must be an absolute path" 2 ;;
esac
DIR="${DIR%/}"
[ -n "$DIR" ] && [ "$DIR" != "$HOME" ] || die "refusing to use $DIR/ as the database folder" 2
[ ! -L "$DIR" ] || die "$DIR is a symlink" 2

is_db() { [ -f "$1/index/db.json" ] && [ -f "$1/index/modules.json" ] && [ -d "$1/ID" ]; }
db_date() { tr -d '\n' < "$1/index/db.json"; }

if [ -e "$DIR" ] && ! is_db "$DIR"; then
  if [ -n "$(ls -A "$DIR" 2>/dev/null)" ] || [ ! -d "$DIR" ]; then
    die "$DIR exists and is not a vulnerability database; not touching it" 2
  fi
fi

if [ "$MODE" = "check" ]; then
  if is_db "$DIR"; then
    echo "ok: $DIR $(db_date "$DIR")"
    exit 0
  fi
  echo "missing: no database in $DIR (run with --apply)"
  exit 1
fi

if [ "$MODE" = "dry-run" ]; then
  echo "dry run; nothing is changed. With --apply this would:"
  echo "  download $URL"
  if is_db "$DIR"; then
    echo "  move the current database $(db_date "$DIR") to $DIR.prev"
    if [ -e "$DIR.prev" ]; then echo "  remove the older copy $DIR.prev"; fi
  fi
  echo "  unpack the download into $DIR"
  exit 0
fi

command -v curl >/dev/null || die "curl is not installed"
command -v unzip >/dev/null || die "unzip is not installed"

PARENT="$(dirname "$DIR")"
mkdir -p "$PARENT"
WORK="$(mktemp -d "$PARENT/.vulndb.XXXXXX")"
cleanup() { rm -rf -- "$WORK"; }
trap cleanup EXIT

curl -fsSL --retry 2 --max-time 600 -o "$WORK/vulndb.zip" "$URL" || die "download failed: $URL"
mkdir "$WORK/new"
unzip -q "$WORK/vulndb.zip" -d "$WORK/new" || die "the download is not a zip archive"
is_db "$WORK/new" || die "the download is not a vulnerability database (no index/db.json)"

if [ -e "$DIR.prev" ]; then
  if [ -L "$DIR.prev" ] || ! is_db "$DIR.prev"; then
    die "$DIR.prev exists and is not an old database; not touching it" 2
  fi
  echo "removing the older copy $DIR.prev"
  rm -rf -- "$DIR.prev"
fi
if is_db "$DIR"; then
  mv -- "$DIR" "$DIR.prev"
elif [ -d "$DIR" ]; then
  rmdir -- "$DIR"
fi
mv -- "$WORK/new" "$DIR"
echo "ok: $DIR $(db_date "$DIR")"
