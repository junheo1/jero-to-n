# shellcheck shell=bash disable=SC2034
# (SC2034: OUT, RC and the counters are read by the test scripts that source this file.)
# Shared helpers of tests/test_*.sh. Source it after "set -euo pipefail".
# Every test works in one new temp folder ($TMP, removed at exit) with a copy of the
# repository and a test home; the real home is never a target.

LIB_REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && env pwd -P)"
export PYTHONDONTWRITEBYTECODE=1
TMP="$(mktemp -d)"  # on its own line: a failure stops the script here
if [ -z "$TMP" ] || [ ! -d "$TMP" ]; then echo "mktemp gave no folder" >&2; exit 1; fi
TMP="$(cd "$TMP" && env pwd -P)"
trap 'rm -rf -- "$TMP"' EXIT

pass=0 fail=0 skip=0 OUT="" RC=0
ok() { pass=$((pass + 1)); echo "ok   $1"; }
no() {
  fail=$((fail + 1)); echo "FAIL $1"
  printf '%s\n' "$OUT" | sed 's/^/       /'
}
skipped() { skip=$((skip + 1)); echo "skip $1"; }
run() { set +e; OUT="$("$@" 2>&1)"; RC=$?; set -e; }
has() { case "$OUT" in *"$1"*) return 0 ;; *) return 1 ;; esac; }
# The system the tests run on: --os of scripts/test.sh (JERO_OS), else detected.
test_os() {
  if [ -n "${JERO_OS:-}" ]; then printf '%s\n' "$JERO_OS"; return; fi
  case "$(uname -s)" in Darwin) echo mac ;; *) echo ubuntu ;; esac
}
skip_on() { [ "$(test_os)" = "$1" ]; }  # usage: if skip_on ubuntu; then skipped "..."; else ...; fi
finish() {
  echo "tests: $pass passed, $fail failed, $skip skipped"
  [ "$fail" -eq 0 ]
}

# copy_repo DST: a git work tree at DST with the new layout's folders of this repository
# (the files git would commit), committed once. Copied with Python, not rsync.
copy_repo() {
  python3 - "$LIB_REPO" "$1" <<'PYEOF'
import os, shutil, sys
sys.path.insert(0, os.path.join(sys.argv[1], "tools"))
import srcfiles
src, dst = sys.argv[1], sys.argv[2]
names = ["harness", "skills", "upstream", "scripts", "tools", "tests", ".gitignore"]
for rel in srcfiles.list_files(src, [n for n in names if os.path.lexists(os.path.join(src, n))]):
    parts = rel.split("/")
    if "__pycache__" in parts or rel.endswith(".pyc") or parts[-1] == ".DS_Store":
        continue
    s, d = os.path.join(src, rel), os.path.join(dst, rel)
    os.makedirs(os.path.dirname(d), exist_ok=True)
    if os.path.islink(s):
        os.symlink(os.readlink(s), d)
    else:
        shutil.copy2(s, d)
PYEOF
  git -C "$1" init -q
  git -C "$1" add -A
  git -C "$1" -c user.name=t -c user.email=t@t commit -q -m init
}
gitc() { git -C "$1" -c user.name=t -c user.email=t@t "${@:2}"; }
snap() { python3 "$LIB_REPO/tools/snapshot.py" "$@"; }
