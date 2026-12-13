#!/usr/bin/env python3
"""jverify-acceptance: the acceptance file of a change and its lock. Reads git and the
locks only; runs no code of the repository.

usage: acceptance.py [--repo DIR] [--base REF] [--head REF] [--out DIR]

Compares HEAD (or --head) with its merge-base with the base branch (--base, default the
remote's default branch, else main). The change's acceptance file is the one
.jverify/acceptance/<id>.toml it adds. Writes result.json and prints a summary. The item
states come from the results jverify-tests and jverify-mutation wrote for the same head
and base, next to this skill's out folder (items.py); run them first.
Exit codes: 0 pass, 1 fail, 2 unknown, 3 usage or git error.

Checks (`person`: passes, listed in needs_person for a person to look at):
  A-0  the change adds one valid acceptance file: none -> person; two or more, or one
       that is not valid                                                     -> unknown
  I-7  an acceptance file of the base modified or deleted; the head's acceptance-kind
       files (the file, its acceptance tests, the files of [[replaces]]) differ from the
       lock, or its lock cannot be read; a locked acceptance file (found by id, or by a
       branch at head) left out                                                -> fail
       an acceptance file without a lock; another lock that cannot be read     -> unknown
  H-1  a commit (merges aside) that touches acceptance-kind files touches other files
       too, but those of [[replaces]]                                          -> fail
  A-1  the state of each item (items.py): one failed                         -> fail
       one unverified, or disputed (an open objection, objection.py); objections
       that cannot be read or name no item of the file                       -> unknown
       each needs-human or disputed item                                     -> person
  [[replaces]] not empty: existing tests are rewritten or deleted               -> person
"""
import argparse
import json
import os
import sys

REEXEC = "JVERIFY_REEXEC"           # set while a rerun under a newer Python starts
PYTHONS = ("python3.13", "python3.12", "python3.11")

try:
    import tomllib
    os.environ.pop(REEXEC, None)      # not passed on to what this run starts
except ModuleNotFoundError:           # Python older than 3.11: rerun under a newer one once
    import shutil
    import subprocess
    if REEXEC not in os.environ:
        os.environ[REEXEC] = sys.executable
        for _name in PYTHONS:
            _exe = shutil.which(_name)
            try:                      # a shim of an unselected version or an old Python: next
                if _exe and subprocess.run([_exe, "-c", "import tomllib"], stdin=subprocess.DEVNULL,
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                           timeout=60).returncode == 0:
                    os.execv(_exe, [_exe, os.path.abspath(__file__), *sys.argv[1:]])
            except (OSError, subprocess.TimeoutExpired):
                continue
    print("jverify-acceptance: needs Python 3.11 or newer; none of " + ", ".join(PYTHONS)
          + " on PATH runs it", file=sys.stderr)
    sys.exit(3)                       # an error, never "fail"

import accfile
import items as items_mod
from gitread import Blobs, GitError, changed_files, git

SKILL = "jverify-acceptance"


def check(cid, status, why, evidence=()):
    return {"id": cid, "status": status, "why": why, "evidence": list(evidence)}


def commits(repo, base, head):
    """[(sha, {paths})] of the commits of merge-base..head but merges: a merge only joins
    commits that are listed themselves, and I-7 checks what it leaves in the files."""
    found = []
    for sha in git(repo, "rev-list", "--no-merges", f"{base}..{head}").split():
        out = git(repo, "diff-tree", "-z", "-r", "--name-only", "--no-renames", "--root", sha)
        found.append((sha, {p for p in out.split("\0")[1:] if p}))
    return found


def the_file(blobs, head, added):
    """(path, data, error) of the change's acceptance file."""
    if not added:
        return None, None, None
    path = added[0]
    try:
        return path, accfile.parse(blobs.data(f"{head}:{path}"), path), None
    except accfile.AcceptanceError as e:
        return path, None, str(e)


def run(repo, base_ref, head_ref, root):
    """root: the folder of the other skills' results for this head."""
    head = git(repo, "rev-parse", "--verify", f"{head_ref}^{{commit}}").strip()
    base_tip = git(repo, "rev-parse", "--verify", f"{base_ref}^{{commit}}").strip()
    base = git(repo, "merge-base", base_tip, head).strip()
    result = {"schema": 1, "skill": SKILL, "head": head, "base": base, "base_ref": base_ref,
              "base_tip": base_tip, "status": "pass", "checks": [], "needs_person": [], "notes": [],
              "acceptance": {"given": False, "path": None, "id": None, "lock": None,
                             "lock_commit": None, "lock_count": 0}, "items": []}
    acc, checks, person = result["acceptance"], result["checks"], result["needs_person"]
    blobs = Blobs(repo)
    try:
        files = changed_files(repo, base, head, blobs)
        added = sorted(f.path for f in files if f.status == "added" and accfile.is_acceptance_file(f.path))
        path, data, error = the_file(blobs, head, added)
        acc.update(given=path is not None, path=path)

        # A-0: the acceptance file
        if not added:
            checks.append(check("A-0", "pass", "the change adds no acceptance file"))
            person.append({"rule": "A-0", "evidence": accfile.DIR,
                           "why": "no acceptance file: nothing says what the change must do"})
        elif len(added) > 1:
            checks.append(check("A-0", "unknown", "more than one acceptance file: split the change", added))
        elif error:
            checks.append(check("A-0", "unknown", f"not a valid acceptance file: {error}", [path]))
        else:
            acc["id"] = data["change"]["id"]
            checks.append(check("A-0", "pass", f"{path}: {len(data['items'])} items"))

        # I-7: the base's acceptance files, the locks
        fails, unknown = [], []
        for f in files:
            if accfile.is_acceptance_file(f.path) and f.status != "added":
                fails.append(f"{f.path}: an acceptance file of the base {f.status}")
        own_id = acc["id"] or (os.path.splitext(os.path.basename(path))[0] if path else None)
        own = None
        folder = accfile.locks_dir(repo)
        for lock, how in accfile.find(folder, own_id, accfile.branches_at(repo, head)):
            if lock["id"] == own_id:
                own = lock
                continue
            if how == "broken":
                unknown.append(f"{folder}/{lock['id']}.json cannot be read ({lock['broken']}): "
                               "it may be the lock of a file left out")
                continue
            locked = accfile.file_of(lock["id"])
            if locked in added or blobs.data(f"{base_tip}:{locked}") is not None:
                continue              # in this change, or merged with an earlier one
            fails.append(f"{locked}: a locked acceptance file left out of the change (lock found by {how})")
        if path and own is None:
            acc["lock"] = "absent"
            unknown.append(f"{path}: no lock in {folder}: the test side runs lock.py")
        elif own is not None:
            cur = accfile.current(own)
            paths = set(cur["files"]) | (set(accfile.lock_files(data, path)) if data else set())
            diffs = accfile.differences(own, accfile.hashes(blobs, head, paths))
            fails += [f"{p}: {why}" for p, why in diffs]
            acc.update(lock="differs" if diffs else "matched", lock_commit=cur.get("commit"),
                       lock_count=len(own["history"]))
        status = "fail" if fails else "unknown" if unknown else "pass"
        checks.append(check("I-7", status, "the acceptance files and their lock" if status != "pass" else
                            ("the head matches the lock" if own else "no acceptance file of the base touched"),
                            fails + unknown))
        valid = data is not None and len(added) == 1
        if valid:
            tests = data.get("tests", {}).get("acceptance", [])
            defined = items_mod.test_ids({p: blobs.text(f"{head}:{p}") for p in tests})
    finally:
        blobs.close()

    # H-1: acceptance-kind commits touch nothing else
    kind = set(accfile.kind_files(data, path)) if data else set()
    kind |= {f.path for f in files if accfile.is_acceptance_file(f.path)}
    allowed = kind | {r["file"] for r in (data or {}).get("replaces", [])}
    mixed = [f"{sha[:12]}: {p}" for sha, paths in commits(repo, base, head) if paths & kind
             for p in sorted(paths - allowed)]
    if mixed and path and (data is None or len(added) > 1):
        checks.append(check("H-1", "unknown", "the acceptance tests are not known: the acceptance file is "
                            "not valid or not the only one", mixed))
    else:
        checks.append(check("H-1", "fail" if mixed else "pass",
                            "a commit mixes acceptance-kind files with other files" if mixed else
                            "no commit mixes acceptance-kind files with other files", mixed))

    # A-1: the state of each item
    if valid:
        facts = items_mod.facts(root, head, base, defined)
        file = os.path.join(accfile.objections_dir(repo), f"{acc['id']}.json")
        objections = accfile.load_objections(file) or {}
        facts.disputed = accfile.open_objections(objections)
        result["items"] = items_mod.states(data, facts)
        result["notes"] += facts.notes
        status, why, evidence = items_mod.a1(result["items"])
        stray = sorted(set(facts.disputed) - {i["n"] for i in result["items"]})
        odd = [f"{file} cannot be read: {objections['broken']}"] if objections.get("broken") else \
            [f"an open objection to item {n}, which the acceptance file does not have" for n in stray]
        checks.append(check("A-1", "unknown" if odd and status == "pass" else status, why, evidence + odd))
        person += [{"rule": "A-1", "evidence": f"item {i['n']}", "why": f"{i['reason']}: {i['criterion']}"}
                   for i in result["items"] if i["status"] == "needs-human"]
        person += [{"rule": "A-1", "evidence": f"item {i['n']}", "why": f"objection: {i['reason']}"}
                   for i in result["items"] if i["status"] == "disputed"]
    else:
        checks.append(check("A-1", "unknown" if added else "pass", "the items are not known: the acceptance "
                            "file is not valid or not the only one" if added else "no acceptance file"))

    for r in (data or {}).get("replaces", []):
        person.append({"rule": "replaces", "evidence": r.get("test") or r["file"],
                       "why": f"{r['action']}: {r['reason']}"})
    if acc["lock_count"] >= 2:
        result["notes"].append(f"the lock of {acc['id']} was written {acc['lock_count']} times")
    if head_ref == "HEAD" and git(repo, "status", "--porcelain", "--untracked-files=normal").strip():
        result["notes"].append("uncommitted or untracked files are not checked: commit them and run again")
    statuses = {c["status"] for c in checks}
    result["status"] = "fail" if "fail" in statuses else "unknown" if "unknown" in statuses else "pass"
    return result


# --- command line -------------------------------------------------------------------

def default_base(repo):
    ref = git(repo, "symbolic-ref", "-q", "refs/remotes/origin/HEAD", ok=(0, 1)).strip()
    return ref.removeprefix("refs/remotes/") if ref else "main"


def out_dir(repo, head):
    common = git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    return os.path.join(common, "jverify", head, SKILL)


def summary(result, path):
    acc = result["acceptance"]
    lines = [f"{SKILL}: {result['status']}  (head {result['head'][:12]}, base {result['base'][:12]} "
             f"from {result['base_ref']}; acceptance {acc['path'] or 'none'}, lock {acc['lock'] or '-'})"]
    for c in result["checks"]:
        lines.append(f"  {c['id']:5} {c['status']:7}  {c['why']}")
        lines += [f"          {e}" for e in c["evidence"][:10]]
    lines += [f"  person {p['rule']}: {p['why']}  ({p['evidence']})" for p in result["needs_person"]]
    lines += [f"  note: {n}" for n in result["notes"]]
    lines.append(f"  result: {path}")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="acceptance.py", description=__doc__.split("\n", 1)[0])
    ap.add_argument("--repo", default=".")
    ap.add_argument("--base")
    ap.add_argument("--head", default="HEAD")
    ap.add_argument("--out")
    try:
        args = ap.parse_args(argv)
    except SystemExit as e:
        return 3 if e.code else 0
    try:
        repo = git(args.repo, "rev-parse", "--show-toplevel").strip()
        head = git(repo, "rev-parse", "--verify", f"{args.head}^{{commit}}").strip()
        folder = os.path.abspath(args.out or out_dir(repo, head))
        result = run(repo, args.base or default_base(repo), args.head, os.path.dirname(folder))
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, "result.json")
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2, ensure_ascii=False)
            f.write("\n")
        os.replace(path + ".tmp", path)
    except GitError as e:
        print(f"{SKILL}: {e}", file=sys.stderr)
        return 3
    except Exception as e:                    # never exit 1 ("fail") for a crash
        print(f"{SKILL}: internal error: {type(e).__name__}: {e}", file=sys.stderr)
        return 3
    print(summary(result, path))
    return {"pass": 0, "fail": 1}.get(result["status"], 2)


if __name__ == "__main__":
    sys.exit(main())
