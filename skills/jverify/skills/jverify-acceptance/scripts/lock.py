#!/usr/bin/env python3
"""jverify-acceptance lock: record the hashes of an acceptance file and its acceptance tests
at one commit, so that acceptance.py can tell when they change. Run by the test side or a
person, never by the implementer. Python 3.11 or newer.

usage: lock.py [--repo DIR] [--base REF] [--commit REV] ID

Reads .jverify/acceptance/<ID>.toml at the commit (default HEAD); it must be valid, not on
the base branch yet, and every acceptance-kind file it names must be there. Appends an
entry (commit, task, branches at the commit, file hashes, time, user) to
<git common dir>/jverify/locks/<ID>.json; earlier entries stay as history.
Exit codes: 0 locked, 1 refused (the line says why), 3 usage or git error.
"""
import argparse
import datetime
import getpass
import os
import sys

REEXEC = "JVERIFY_REEXEC"
PYTHONS = ("python3.13", "python3.12", "python3.11")

try:
    import tomllib
    os.environ.pop(REEXEC, None)
except ModuleNotFoundError:           # Python older than 3.11: rerun under a newer one once
    import shutil
    import subprocess
    if REEXEC not in os.environ:
        os.environ[REEXEC] = sys.executable
        for _name in PYTHONS:
            _exe = shutil.which(_name)
            try:
                if _exe and subprocess.run([_exe, "-c", "import tomllib"], stdin=subprocess.DEVNULL,
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                           timeout=60).returncode == 0:
                    os.execv(_exe, [_exe, os.path.abspath(__file__), *sys.argv[1:]])
            except (OSError, subprocess.TimeoutExpired):
                continue
    print("jverify-acceptance: needs Python 3.11 or newer; none of " + ", ".join(PYTHONS)
          + " on PATH runs it", file=sys.stderr)
    sys.exit(3)

import accfile
from gitread import Blobs, GitError, git


class Refused(Exception):
    pass


def lock(repo, acc_id, commit_rev, base_ref, now=None):
    """Write a lock entry; returns (lock file, number of entries)."""
    if not accfile.ID_RE.match(acc_id):
        raise Refused(f"{acc_id!r} is not an acceptance id")
    sha = git(repo, "rev-parse", "--verify", "-q", f"{commit_rev}^{{commit}}", ok=(0, 1)).strip()
    if not sha:
        raise Refused(f"{commit_rev!r} is not a commit")
    base_tip = git(repo, "rev-parse", "--verify", "-q", f"{base_ref}^{{commit}}", ok=(0, 1)).strip()
    if not base_tip:
        raise Refused(f"the base branch {base_ref!r} is not there")
    path = accfile.file_of(acc_id)
    blobs = Blobs(repo)
    try:
        try:
            data = accfile.parse(blobs.data(f"{sha}:{path}"), path)
        except accfile.AcceptanceError as e:
            raise Refused(f"{path} at {sha[:12]}: {e}") from None
        if blobs.data(f"{base_tip}:{path}") is not None:
            raise Refused(f"{path} is on {base_ref} already: a merged acceptance file is not locked again")
        files = accfile.hashes(blobs, sha, accfile.lock_files(data, path))
    finally:
        blobs.close()
    missing = [p for p in accfile.kind_files(data, path) if files.get(p) is None]
    if missing:
        raise Refused(f"not at {sha[:12]}: {', '.join(missing)}")
    entry = {"commit": sha, "task": data["change"].get("task"), "branches": accfile.branches_at(repo, sha),
             "files": files,
             "locked_at": (now or datetime.datetime.now(datetime.timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ"),
             "by": getpass.getuser()}
    try:
        return accfile.append_lock(accfile.locks_dir(repo), acc_id, entry)
    except accfile.AcceptanceError as e:
        raise Refused(str(e)) from None


def default_base(repo):
    ref = git(repo, "symbolic-ref", "-q", "refs/remotes/origin/HEAD", ok=(0, 1)).strip()
    return ref.removeprefix("refs/remotes/") if ref else "main"


def main(argv=None):
    ap = argparse.ArgumentParser(prog="lock.py", description=__doc__.split("\n", 1)[0])
    ap.add_argument("--repo", default=".")
    ap.add_argument("--base")
    ap.add_argument("--commit", default="HEAD")
    ap.add_argument("id")
    try:
        args = ap.parse_args(argv)
    except SystemExit as e:
        return 3 if e.code else 0
    try:
        repo = git(args.repo, "rev-parse", "--show-toplevel").strip()
        target, count = lock(repo, args.id, args.commit, args.base or default_base(repo))
    except Refused as e:
        print(f"lock: refused: {e}", file=sys.stderr)
        return 1
    except GitError as e:
        print(f"lock: {e}", file=sys.stderr)
        return 3
    except Exception as e:
        print(f"lock: internal error: {type(e).__name__}: {e}", file=sys.stderr)
        return 3
    print(f"locked {args.id}: {target} (entry {count})")
    if count >= 2:
        print(f"note: this lock was written {count} times; acceptance.py notes it")
    return 0


if __name__ == "__main__":
    sys.exit(main())
