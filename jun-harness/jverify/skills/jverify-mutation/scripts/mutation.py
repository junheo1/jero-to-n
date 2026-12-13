#!/usr/bin/env python3
"""jverify-mutation: can the tests of a change fail? (layer 4) Python 3.9 or newer.

usage: mutation.py [--repo DIR] [--base REF] [--head REF] [--min-kill RATIO]
                   [--timeout SECONDS] [--mutation-timeout SECONDS] [--out DIR]

Trees are written out of git (tree.py): the head; "head code + base tests" (the head with
each changed _test.go as the base has it); the base, which after M-0 gets the head's
changed _test.go files ("base code + head tests"). gremlins (mutants.py) mutates only the
changed lines. This runs the repository's tests as you: run it only on code you would run.
The acceptance file the change adds (accread.py): a test file its [[replaces]] names stays as
the head has it in "head code + base tests" (-> person); the tests of its [tests].acceptance
files all run on the base's code for new_tests, and their verdict is jverify-acceptance's (A-1).
Exit codes: 0 pass, 1 fail, 2 unknown, 3 usage or git error.

Checks:
  M-0  a test of the base fails on every run on the head's code and passes on the base,
       or the base's tests build on the base and not on the head's code          -> fail
  M-1  killed / (killed + lived) of the head's tests on the changed lines is below
       --min-kill (0.7)                                                           -> fail
       lived and not covered mutants, or no mutant at all                         -> person
  M-4  a mutant the base's tests kill on the head's code that the head's tests do not
                                                                                  -> fail
  M-2  a new test passes on the base's code, so it cannot catch the change        -> fail
       unless, run alone, it kills a mutant the base's tests did not             -> person
       it does not build or run on the base's code, or is a method               -> person
gremlins gives no report when a test fails before mutating: M-1 and M-4 are then unknown.
"""
import argparse
import json
import os
import shutil
import stat
import sys
import tempfile

import accread
import mutants
from gitread import Blobs, GitError, changed_files, git
from gotest import GoMissing, go_test, run_regex, top
from tree import Tree, TreeError, in_scope, owner

SKILL = "jverify-mutation"
MAX_RERUN = 20
MAX_NEW_TESTS = 30
MAX_ALONE = 5                                 # new tests mutated alone, for M-2
SHOWN = 30


def is_test(path):
    """A test file, or test data: a file under a testdata folder."""
    return path.endswith("_test.go") or "testdata" in path.split("/")[:-1]


def check(cid, status, why, evidence=()):
    return {"id": cid, "status": status, "why": why, "evidence": list(evidence)[:SHOWN]}


def person(rule, evidence, why):
    return {"rule": rule, "evidence": evidence, "why": why}


# --- running tests in a written tree ------------------------------------------------

def has_go(tree, folder):
    path = os.path.join(tree.root, *folder.split("/")) if folder != "." else tree.root
    return os.path.isdir(path) and any(n.endswith(".go") for n in os.listdir(path))


def go_run(tree, folders, log, opts, names=None, count=1):
    """{results, counts, build_failed, errors} of go test in each folder; names limits a
    folder to {folder: [Test]}. Test ids are `<folder>:<Test>[/sub]`."""
    out = {"results": {}, "counts": {}, "build_failed": set(), "errors": []}
    for folder in sorted(folders):
        if names is not None and not names.get(folder):
            continue
        target = tree.pattern(folder) if in_scope(folder) and has_go(tree, folder) else None
        if target is None:
            continue
        mod, pat = target
        run, code = go_test(os.path.join(tree.root, mod), [pat], log, tmpdir=tree.tmp, count=count,
                            run_regex=run_regex(names[folder]) if names else None, timeout_s=opts.timeout)
        if code is None:
            out["errors"].append(f"{folder}: go test ran past the time limit and was stopped")
        elif run.events == 0 and code != 0:
            out["errors"].append(f"{folder}: go test did not run (exit {code}): " + " | ".join(run.output[-3:]))

        def fold(tid):
            return f"{tree.folder_of(mod, tid.partition(':')[0])}:{tid.partition(':')[2]}"
        out["results"].update({fold(t): r for t, r in run.results.items()})
        out["counts"].update({fold(t): c for t, c in run.counts.items()})
        out["build_failed"] |= {tree.folder_of(mod, p) for p in run.build_failed}
    return out


def by_folder(test_ids):
    out = {}
    for tid in test_ids:
        out.setdefault(tid.partition(":")[0], []).append(tid.partition(":")[2])
    return out


# --- the checks ---------------------------------------------------------------------

def m0(mix, base, folders, log, opts, people, fresh):
    """M-0 on "head code + base tests"; base holds the base's code and tests. fresh() writes
    "head code + base tests" again, so files a run leaves behind do not change a rerun."""
    run = go_run(mix, folders, log, opts)
    if run["errors"]:
        return check("M-0", "unknown", "go test did not run on the head's code with the base's tests",
                     run["errors"])
    failing = sorted({top(t) for t, r in run["results"].items() if r == "fail"})
    if not failing and not run["build_failed"]:
        return check("M-0", "pass", "the base's tests pass on the head's code")
    on_base = go_run(base, folders, log, opts)
    found = []
    for folder in sorted(run["build_failed"]):
        if folder in on_base["build_failed"]:
            people.append(person("M-0", folder, "the base's tests do not build on the base either"))
        else:
            found.append(f"{folder}: the base's tests do not build on the head's code")
    again = [go_run(fresh(), folders, log, opts, by_folder(failing[:MAX_RERUN]))["counts"]
             for _ in range(2 if failing else 0)]        # each in a tree of its own
    for tid in failing:
        runs, failed = (sum(c.get(tid, (0, 0))[i] for c in again) for i in (0, 1))
        if on_base["results"].get(tid) == "fail":
            people.append(person("M-0", tid, "fails on the base too"))
        elif runs and failed < runs:
            people.append(person("M-0", tid, "unstable: passed on a rerun on the head's code"))
        else:
            found.append(tid)
    if found:
        return check("M-0", "fail", f"the base's tests fail on the head's code ({len(found)})", found)
    return check("M-0", "pass", "no failure that the base does not have too")


def mutate(tree, before, modules, log, opts, every, tests=None):
    """[mutant] of gremlins on the changed lines of tree, or None; tests: a -run pattern."""
    if not hasattr(tree, "sha"):
        tree.sha = mutants.make_repo(tree.root, before)
    found = []
    for mod in sorted(modules):
        kw = dict(tmpdir=tree.tmp, wall_s=opts.mutation_timeout, every=every,
                  prefix="" if mod == "." else mod, tests=tests)
        out = os.path.join(tree.tmp, "gremlins.json")
        got = mutants.run(os.path.join(tree.root, mod), tree.sha, out, log, **kw)
        if got is None:
            got = mutants.run(os.path.join(tree.root, mod), tree.sha, out, log, **kw)
        if got is None:
            return None
        found += got
    return found


def m1(head, opts, people):
    n = {s: sum(m["status"] == s for m in head) for s in ("killed", "timed-out", "lived", "not-covered")}
    caught, lived = n["killed"] + n["timed-out"], n["lived"]
    for m in head:
        if m["status"] in ("lived", "not-covered"):
            why = "no test catches this change of the code" if m["status"] == "lived" else "no test runs this line"
            people.append(person("M-1", mutants.key(m), why))
    if not caught + lived:          # none, or only mutants that do not build or no test runs
        people.append(person("M-1", "-", "no mutant a test can catch on the changed lines: whether "
                             "the tests can fail is not shown"))
        return check("M-1", "pass", f"no mutant a test reaches ({n['not-covered']} not covered, "
                     f"{sum(m['status'] == 'not-viable' for m in head)} do not build)"), n
    ratio = caught / (caught + lived)
    n["kill_ratio"] = round(ratio, 4)
    why = f"the tests catch {caught} of {caught + lived} mutants ({ratio:.0%}; minimum {opts.min_kill:.0%})"
    lived_keys = [mutants.key(m) for m in head if m["status"] == "lived"]
    return check("M-1", "fail" if ratio < opts.min_kill else "pass", why, lived_keys if ratio < opts.min_kill else []), n


def m2(found, rev, log, opts, alone, people, notes, acc):
    """alone(tid): whether tid, run alone, kills a mutant the base's tests do not (None: not known)."""
    mine = {t for t in found if found[t] in acc.tests}      # acceptance tests: all run, judged by A-1
    shown = sorted(mine) + sorted(set(found) - mine)[:MAX_NEW_TESTS]
    if len(found) > len(shown):
        notes.append(f"{len(found) - len(shown)} more new tests were not run on the base's code")
    names = by_folder(shown)
    run = go_run(rev, names, log, opts, names)
    if run["errors"]:
        return check("M-2", "unknown", "go test did not run on the base's code with the head's tests",
                     run["errors"]), []
    rows, bad = [], []
    for tid in shown:
        folder = tid.partition(":")[0]
        r = run["results"].get(tid)
        revert = "killed" if r == "fail" else "survived" if r == "pass" else "undecided"
        kills = alone(tid) if revert == "survived" and (tid not in mine or acc.type == "feature") else None
        counts = "fails-on-base" if revert == "killed" else "undecided" if revert == "undecided" or \
            kills is None else "bundle" if kills else "not-counted"
        rows.append({"test": tid, "file": found[tid], "revert": revert, "counts": counts,
                     "built": folder not in run["build_failed"], "acceptance": tid in mine})
        if counts == "not-counted" and tid not in mine:
            bad.append(tid)
        elif counts != "fails-on-base" and tid not in mine:
            why = "passes on the base's code; alone it kills new mutants" if counts == "bundle" else \
                "passes on the base's code; not mutated alone" if revert == "survived" else \
                "does not build or run on the base's code (a new name?)"
            people.append(person("M-2", tid, why))
    if bad:
        return check("M-2", "fail", f"new tests that pass on the base's code ({len(bad)})", bad), rows
    return check("M-2", "pass", f"{len(shown) - len(mine)} new tests checked on the base's code"
                 + (f"; {len(mine)} acceptance tests left to jverify-acceptance" if mine else "")), rows


# --- one run ------------------------------------------------------------------------

def run(repo, base_ref, head_ref, opts, folder):
    head = git(repo, "rev-parse", "--verify", f"{head_ref}^{{commit}}").strip()
    base_tip = git(repo, "rev-parse", "--verify", f"{base_ref}^{{commit}}").strip()
    base = git(repo, "merge-base", base_tip, head).strip()
    result = {"schema": 1, "skill": SKILL, "head": head, "base": base, "base_ref": base_ref,
              "base_tip": base_tip, "status": "pass", "checks": [], "needs_person": [], "notes": [],
              "mutants": {}, "new_tests": []}
    notes, people = result["notes"], result["needs_person"]
    if head_ref == "HEAD" and git(repo, "status", "--porcelain", "--untracked-files=normal").strip():
        notes.append("uncommitted or untracked files are not checked: commit them and run again")
    os.makedirs(folder, exist_ok=True)
    log = os.path.join(folder, "mutation.log")
    open(log, "w", encoding="utf-8").close()
    blobs, work = Blobs(repo), []

    def tree(sha):
        work.append(tempfile.mkdtemp(prefix="jverify-mutation-"))
        return Tree(repo, sha, os.path.join(work[-1], "tree"), blobs)
    try:
        changes = changed_files(repo, base, head, blobs)
        if not changes:
            return _unknown(result, "the change is empty: head is on the base branch; check --base")
        acc = accread.read(changes, notes)
        code = [f for f in changes if f.path.endswith(".go") and not is_test(f.path) and not f.submodule]
        tests = [f for f in changes if is_test(f.path) and not f.submodule]
        if not code and not tests:
            notes.append("no Go code or test changed; nothing to mutate")
            result["checks"] = [check("M-run", "pass", "nothing to check")]
            return result
        side = {"base": lambda f: None if f.status == "added" else blobs.data(f.old_blob),
                "head": lambda f: None if f.status == "deleted" else blobs.data(f.new_blob)}
        head_tree = tree(head)
        folders = {owner(f.path, head_tree) for f in code + tests} - {None}
        checks = result["checks"]
        mix = old = None
        if tests:
            old = tree(base)
            folders |= {owner(f.path, old) for f in code + tests} - {None}
            def with_base_tests():
                t = tree(head)
                for f in tests:
                    if f.path not in acc.replaced:        # a replaced file stays as the head has it
                        mutants.put(t.root, f.path, side["base"](f))
                return t
            mix = with_base_tests()
            people += [person("M-0", f.path, "not run as the base has it: " + accread.WHY)
                       for f in tests if f.path in acc.replaced]
            checks.append(m0(mix, old, folders, log, opts, people, with_base_tests))
        else:
            checks.append(check("M-0", "pass", "no test file changed: the head's tests are the base's"))
        found, methods = mutants.new_tests(tests, old.root) if old else ({}, [])
        for f in tests:                       # the base's code with the head's tests, for M-2
            mutants.put(old.root, f.path, side["head"](f))
        newly, before, modules, every = [], {}, set(), False
        if not code:
            checks.append(check("M-1", "pass", "no Go code changed; nothing to mutate"))
        elif checks[0]["status"] == "fail":
            checks.append(check("M-1", "unknown", "not run: M-0 failed"))
        elif not mutants.available():
            checks.append(check("M-1", "unknown", "gremlins is not installed", [mutants.INSTALL]))
        else:
            before = {f.path: side["base"](f) for f in code}
            modules = {head_tree.module_of(os.path.dirname(f.path) or ".") for f in code} - {None}
            got = mutate(head_tree, before, modules, log, opts, every)
            if got == []:                      # none with the default mutators: ask every one
                every = True
                got = mutate(head_tree, before, modules, log, opts, every)
            if got is None:
                checks.append(check("M-1", "unknown", "gremlins gave no report: a test fails before any "
                                    "mutant runs, or it ran past --mutation-timeout", ["mutation.log"]))
            else:
                c, result["mutants"]["head"] = m1(got, opts, people)
                checks.append(c)
                if mix is not None:
                    was = mutate(mix, before, modules, log, opts, every)
                    if was is None:
                        checks.append(check("M-4", "unknown", "gremlins gave no report with the base's tests"))
                    else:
                        lost = sorted(mutants.killed(was) - mutants.killed(got))
                        newly = sorted(mutants.killed(got) - mutants.killed(was))
                        result["mutants"].update(lost=lost, newly_killed=newly)
                        checks.append(check("M-4", "fail", f"mutants the base's tests kill and the head's "
                                            f"do not ({len(lost)})", lost) if lost else
                                      check("M-4", "pass", "every mutant the base's tests kill is still killed"))
        if not any(c["id"] == "M-4" for c in checks):
            checks.append(check("M-4", "pass", "no test file changed: the head's tests are the base's")
                          if not tests else check("M-4", "pass", "no Go code changed; nothing to mutate")
                          if not code else check("M-4", "unknown", "not run: see M-1"))
        people += [person("M-2", m, "a new test method: not run on the base's code") for m in methods]
        tried = []

        def alone(tid):                       # None: not known
            if "newly_killed" not in result["mutants"] or newly and len(tried) >= MAX_ALONE:
                return None
            if not newly:
                return False
            tried.append(tid)
            got = mutate(head_tree, before, modules, log, opts, every, run_regex([tid.partition(":")[2]]))
            return None if got is None else bool(mutants.killed(got) & set(newly))
        if not code:
            checks.append(check("M-2", "pass", "no Go code changed: a new test cannot fail on the base's code"))
        elif not found:
            checks.append(check("M-2", "pass", "no new test" + (" function" if methods else "")))
        else:
            c, result["new_tests"] = m2(found, old, log, opts, alone, people, notes, acc)
            checks.append(c)
        statuses = {c["status"] for c in checks}
        result["status"] = "fail" if "fail" in statuses else "unknown" if "unknown" in statuses else "pass"
        return result
    except GoMissing as e:
        return _unknown(result, str(e))
    except TreeError as e:
        return _unknown(result, f"cannot write the commit out: {e}")
    finally:
        blobs.close()
        for path in work:
            _remove(path)


def _unknown(result, *why):
    result.update(status="unknown", checks=[check("M-run", "unknown", why[0], why[1:])])
    return result


def _remove(path):
    """Remove a temporary folder this run made, also files the tests made read-only."""
    def retry(func, p, _exc):
        os.chmod(os.path.dirname(p), stat.S_IRWXU)
        if not os.path.islink(p):
            os.chmod(p, stat.S_IRWXU)
        func(p)
    if os.path.isdir(path) and os.path.basename(path).startswith("jverify-mutation-"):
        shutil.rmtree(path, onerror=retry)


# --- command line -------------------------------------------------------------------

def default_base(repo):
    ref = git(repo, "symbolic-ref", "-q", "refs/remotes/origin/HEAD", ok=(0, 1)).strip()
    return ref[len("refs/remotes/"):] if ref.startswith("refs/remotes/") else "main"


def out_dir(repo, head):
    common = git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    return os.path.join(common, "jverify", head, SKILL)


def summary(result, path):
    lines = [f"{SKILL}: {result['status']}  (head {result['head'][:12]}, base {result['base'][:12]} "
             f"from {result['base_ref']})"]
    for ch in result["checks"]:
        lines.append(f"  {ch['id']:5} {ch['status']:7}  {ch['why']}")
        lines += [f"        {e}" for e in ch["evidence"][:10]]
    lines += [f"  person {p['rule']}: {p['evidence']}  ({p['why']})" for p in result["needs_person"][:20]]
    lines += [f"  note: {n}" for n in result["notes"]]
    lines.append(f"  result: {path}")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="mutation.py", description=__doc__.split("\n", 1)[0])
    for name, default in (("--repo", "."), ("--base", None), ("--head", "HEAD"), ("--out", None)):
        ap.add_argument(name, default=default)
    ap.add_argument("--min-kill", type=float, default=0.7, help="M-1 minimum kill ratio (default 0.7)")
    ap.add_argument("--timeout", type=int, default=300, help="go test -timeout per package, in seconds")
    ap.add_argument("--mutation-timeout", type=int, default=1800, help="each gremlins run, in seconds")
    try:
        opts = ap.parse_args(argv)
    except SystemExit as e:
        return 3 if e.code else 0
    if not 0 <= opts.min_kill <= 1 or opts.timeout <= 0 or opts.mutation_timeout <= 0:
        return print(f"{SKILL}: --min-kill must be 0 to 1 and the timeouts more than 0", file=sys.stderr) or 3
    try:
        repo = git(opts.repo, "rev-parse", "--show-toplevel").strip()
        head = git(repo, "rev-parse", "--verify", f"{opts.head}^{{commit}}").strip()
        folder = opts.out or out_dir(repo, head)
        result = run(repo, opts.base or default_base(repo), opts.head, opts, folder)
        path = os.path.join(folder, "result.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2, ensure_ascii=False)
            f.write("\n")
    except GitError as e:
        return print(f"{SKILL}: {e}", file=sys.stderr) or 3
    except Exception as e:                    # never exit 1 ("fail") for a crash
        return print(f"{SKILL}: internal error: {type(e).__name__}: {e}", file=sys.stderr) or 3
    print(summary(result, path))
    return {"pass": 0, "fail": 1}.get(result["status"], 2)


if __name__ == "__main__":
    sys.exit(main())
