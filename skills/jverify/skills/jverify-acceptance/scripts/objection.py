#!/usr/bin/env python3
"""jverify-acceptance objection: the implementer's objection to an acceptance item, and
its closing once the test side or a person has decided. Python 3.11 or newer.

usage: objection.py [--repo DIR] [--commit REV] ID ITEM "REASON"     open an objection
       objection.py [--repo DIR] [--commit REV] --close ID ITEM      close it
       objection.py [--repo DIR] --list ID                           show them

The implementer may not edit an acceptance file or its tests, so an objection is kept
outside the work tree: <git common dir>/jverify/objections/<ID>.json. While one is open
its item is `disputed` and acceptance.py is unknown. To close it, the test side or a
person records the decision under [[objections]] of the acceptance file, fixes the tests
if the decision says so, commits and locks again (lock.py); --close then needs, at the
commit (default HEAD), a [[objections]] entry of that item not used by an earlier closing,
and a lock that matches. Closed objections stay as history.
Exit codes: 0 done, 1 refused (the line says why), 3 usage or git error.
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

MAX_REASON = 2000


class Refused(Exception):
    pass


def _now(now=None):
    return (now or datetime.datetime.now(datetime.timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read(repo, acc_id, commit_rev):
    """(commit, acceptance data, {path: hash} of what a lock covers) at the commit."""
    if not accfile.ID_RE.match(acc_id):
        raise Refused(f"{acc_id!r} is not an acceptance id")
    sha = git(repo, "rev-parse", "--verify", "-q", f"{commit_rev}^{{commit}}", ok=(0, 1)).strip()
    if not sha:
        raise Refused(f"{commit_rev!r} is not a commit")
    path = accfile.file_of(acc_id)
    blobs = Blobs(repo)
    try:
        data = accfile.parse(blobs.data(f"{sha}:{path}"), path)
        return sha, data, accfile.hashes(blobs, sha, accfile.lock_files(data, path))
    except accfile.AcceptanceError as e:
        raise Refused(f"{path} at {sha[:12]}: {e}") from None
    finally:
        blobs.close()


def _change(repo, acc_id, change):
    try:
        return accfile.change_objections(accfile.objections_dir(repo), acc_id, change)
    except accfile.AcceptanceError as e:
        raise Refused(str(e)) from None


def open_(repo, acc_id, item, reason, commit_rev="HEAD", now=None):
    """Record an open objection to item; returns the file."""
    reason = " ".join(reason.split())
    if not reason or len(reason) > MAX_REASON:
        raise Refused(f"the reason must be 1 to {MAX_REASON} characters")
    sha, data, _files = _read(repo, acc_id, commit_rev)
    if item not in {i["n"] for i in data["items"]}:
        raise Refused(f"{accfile.file_of(acc_id)} at {sha[:12]} has no item {item}")

    def change(entries):
        if any(e["item"] == item and not e.get("closed_at") for e in entries):
            raise Refused(f"item {item} has an open objection already")
        entries.append({"item": item, "reason": reason, "opened_at": _now(now), "by": getpass.getuser(),
                        "head": sha, "closed_at": None, "decision": None})
    return _change(repo, acc_id, change)


def close(repo, acc_id, item, commit_rev="HEAD", now=None):
    """Close the open objection to item; returns (file, the decision)."""
    sha, data, files = _read(repo, acc_id, commit_rev)
    decided = [o for o in data.get("objections", []) if o["item"] == item]
    lock = accfile.load_lock(os.path.join(accfile.locks_dir(repo), f"{acc_id}.json"))
    if lock is None or accfile.differences(lock, files):
        raise Refused(f"the lock of {acc_id} does not match {sha[:12]}: the test side locks the decision first")
    out = {}

    def change(entries):
        mine = [e for e in entries if e["item"] == item]
        still = [e for e in mine if not e.get("closed_at")]
        if not still:
            raise Refused(f"item {item} has no open objection")
        if len(decided) < len(mine):              # each closing uses one [[objections]] entry
            raise Refused(f"{accfile.file_of(acc_id)} at {sha[:12]} records no decision on this objection "
                          f"to item {item} under [[objections]]")
        out["decision"] = decided[len(mine) - 1]["decision"]
        still[0].update(closed_at=_now(now), decision=out["decision"], closed_head=sha)
    return _change(repo, acc_id, change), out["decision"]


def main(argv=None):
    ap = argparse.ArgumentParser(prog="objection.py", description=__doc__.split("\n", 1)[0])
    ap.add_argument("--repo", default=".")
    ap.add_argument("--commit", default="HEAD")
    ap.add_argument("--close", action="store_true")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("id")
    ap.add_argument("item", nargs="?", type=int)
    ap.add_argument("reason", nargs="?")
    try:
        args = ap.parse_args(argv)
    except SystemExit as e:
        return 3 if e.code else 0
    wrong = (args.close and args.list) or (args.list and args.item is not None) or \
        (not args.list and args.item is None) or (args.close and args.reason is not None) or \
        (not args.close and not args.list and args.reason is None)
    if wrong:
        print("objection: usage: ID ITEM \"REASON\" | --close ID ITEM | --list ID", file=sys.stderr)
        return 3
    try:
        repo = git(args.repo, "rev-parse", "--show-toplevel").strip()
        if args.list:
            if not accfile.ID_RE.match(args.id):
                raise Refused(f"{args.id!r} is not an acceptance id")
            data = accfile.load_objections(os.path.join(accfile.objections_dir(repo), f"{args.id}.json"))
            if data and data.get("broken"):
                raise Refused(f"the objections of {args.id} cannot be read: {data['broken']}")
            for e in (data or {}).get("entries", []):
                state = f"closed {e['closed_at']}: {e.get('decision')}" if e.get("closed_at") else "open"
                print(f"item {e['item']}  {state}  ({e.get('opened_at')}) {e['reason']}")
            return 0
        if args.close:
            target, decision = close(repo, args.id, args.item, args.commit)
            print(f"closed the objection to item {args.item} of {args.id}: {decision}  ({target})")
        else:
            target = open_(repo, args.id, args.item, args.reason, args.commit)
            print(f"objection to item {args.item} of {args.id} is open: {target}")
    except Refused as e:
        print(f"objection: refused: {e}", file=sys.stderr)
        return 1
    except GitError as e:
        print(f"objection: {e}", file=sys.stderr)
        return 3
    except Exception as e:
        print(f"objection: internal error: {type(e).__name__}: {e}", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
