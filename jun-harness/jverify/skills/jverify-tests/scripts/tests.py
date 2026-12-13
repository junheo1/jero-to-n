#!/usr/bin/env python3
"""jverify-tests: runs the Go tests of the changed packages on the merge-base and on the
head, and reports only what the change made worse (layer 3). Python 3.9 or newer.

usage: tests.py [--repo DIR] [--base REF] [--head REF] [--all] [--reruns N]
                [--timeout SECONDS] [--race] [--out DIR]

Each commit is written out of git objects into its own temporary folder (tree.py). The
base runs first and its folder is removed before the head's code runs, so the head's
tests cannot change the base's results. Uncommitted files are not tested. This runs the
repository's tests as you: run it only on code you would run anyway.
Exit codes: 0 pass, 1 fail, 2 unknown, 3 usage or git error.

Checks (fail unless said otherwise):
  T-build    a package's tests build on the base but not on the head, or go test runs on
             the base and cannot run on the head
  T-fail     a test fails on every run on the head and not on the base (new failing
             subtests count too); a package fails with no failing test (TestMain, init,
             a panic) when it did not on the base
  T-set      a test or subtest that passed on the base is skipped on the head, or runs
             under that name in no package of the head (one that [[replaces]] of the
             acceptance file the change adds deletes or rewrites: accread.py -> person)
  T-flaky    a failing test passes on a rerun, or a new test fails on one of its runs or
             cannot be rerun -> unknown, and listed in needs_person
Failures and instability the base has too are listed in needs_person, not failed.
"""
import argparse
import json
import os
import shutil
import stat
import sys
import tempfile

import accread
from gitread import Blobs, GitError, changed_files, git
from gotest import GoMissing, go_test, run_regex, top
from tree import Tree, TreeError, in_scope, owner

SKILL = "jverify-tests"
MAX_RERUN = 20
SHOWN = 30
WHOLE_WORKSPACE = ("go.work", "go.work.sum")


# --- what to run --------------------------------------------------------------------

def plan(changes, trees, all_packages):
    """(package folders, module folders to run whole) for the change, from both trees."""
    folders, whole = set(), set()
    for f in changes:
        name, folder = os.path.basename(f.path), os.path.dirname(f.path) or "."
        if all_packages or name in WHOLE_WORKSPACE:
            for t in trees:
                whole |= set(t.modules)
            continue
        if name in ("go.mod", "go.sum"):
            whole.add(folder)
            continue
        if "vendor" in folder.split("/"):         # vendored code: the whole module
            for t in trees:
                mod = t.module_of(folder)
                if mod is not None:
                    whole.add(mod)
        for t in trees:
            pkg = owner(f.path, t)
            if pkg is not None:
                folders.add(pkg)
    return folders, whole


class Side:
    """The test results of one commit; test ids are `<package folder>:<Test>[/sub]`."""
    def __init__(self):
        self.results, self.packages, self.counts = {}, {}, {}   # alone: failed in a rerun, no failing test
        self.build_failed, self.errors, self.stopped, self.alone = set(), [], False, set()


def _rel_folder(mod, pattern):
    rel = pattern[2:] if pattern.startswith("./") else ""
    return mod if not rel else rel if mod == "." else f"{mod}/{rel}"


def run_side(tree, folders, whole, log, opts):
    side, patterns = Side(), {}
    for folder in sorted(folders):
        target = tree.pattern(folder) if folder in tree.go_dirs and in_scope(folder) else None
        if target:
            patterns.setdefault(target[0], set()).add(target[1])
    for mod in whole:
        if mod in tree.modules:
            patterns[mod] = {"./..."}
    for mod, pats in sorted(patterns.items()):
        run, code = go_test(os.path.join(tree.root, mod), sorted(pats), log, tmpdir=tree.tmp,
                            timeout_s=opts.timeout, race=opts.race)
        where = f"{mod} ({' '.join(sorted(pats))})"
        if code is None:
            side.stopped = True
            side.errors.append(f"{where}: go test ran past the time limit and was stopped")
        elif run.events == 0 and code != 0:
            side.errors.append(f"{where}: go test did not run (exit {code}): " + " | ".join(run.output[-3:]))

        def fold(tid, mod=mod):
            return f"{tree.folder_of(mod, tid.partition(':')[0])}:{tid.partition(':')[2]}"
        side.results.update({fold(t): r for t, r in run.results.items()})
        side.counts.update({fold(t): c for t, c in run.counts.items()})
        side.packages.update({tree.folder_of(mod, p): r for p, r in run.packages.items()})
        side.build_failed |= {tree.folder_of(mod, p) for p in run.build_failed}
        for pat in pats - {"./..."}:
            if run.events and _rel_folder(mod, pat) not in side.packages:
                side.errors.append(f"{_rel_folder(mod, pat)}: go test reported nothing for this package")
    return side


def rerun(tree, test_ids, count, log, opts, alone=None):
    """{top-level id: (runs, failed)} of `count` more runs; tests that did not run again
    are left out. Packages that fail in a rerun with no failing test go into `alone`."""
    by_folder = {}
    for tid in test_ids:
        by_folder.setdefault(tid.partition(":")[0], []).append(tid.partition(":")[2])
    out = {}
    for folder, names in sorted(by_folder.items()):
        target = tree.pattern(folder)
        if target is None:
            continue
        mod, pat = target
        run, _code = go_test(os.path.join(tree.root, mod), [pat], log, tmpdir=tree.tmp, count=count,
                             run_regex=run_regex(names), timeout_s=opts.timeout, race=opts.race)
        out.update({f"{tree.folder_of(mod, t.partition(':')[0])}:{t.partition(':')[2]}": c
                    for t, c in run.counts.items()})
        if alone is not None:
            for pkg, r in run.packages.items():
                if r == "fail" and pkg not in run.build_failed and \
                        not any(t.startswith(pkg + ":") and v == "fail" for t, v in run.results.items()):
                    alone.add(tree.folder_of(mod, pkg))
    return out


def settle(side, tree, log, opts):
    """({top-level id: fail | flaky | unrun} of the side's failing tests, the reruns).
    Packages that fail in a rerun with no failing test go into side.alone."""
    failing = sorted({top(t) for t, r in side.results.items() if r == "fail"})
    reruns = rerun(tree, failing[:MAX_RERUN], opts.reruns, log, opts, side.alone) \
        if opts.reruns and failing else {}
    state = {}
    for tid in failing:
        runs, failed = reruns.get(tid, (0, 0))
        state[tid] = "unrun" if not runs else "flaky" if failed < runs else "fail"
    return state, reruns


# --- comparing ----------------------------------------------------------------------

def head_results(head, head_state, new, new_reruns):
    """{top-level id: pass | fail | skip | unstable} of the head, for other skills to read."""
    out = {t: r for t, r in head.results.items() if t == top(t)}
    out.update({t: "unstable" for t, s in head_state.items() if s == "flaky" and t in out})
    out.update({t: "unstable" for t in new if new_reruns.get(t, (0, 1))[1]})
    return dict(sorted(out.items()))


def check(cid, items, why, status="fail"):
    if items:
        return {"id": cid, "status": status, "why": f"{why} ({len(items)})", "evidence": items[:SHOWN]}
    return {"id": cid, "status": "pass", "why": "nothing found", "evidence": []}


def _failures(head, base, head_state, base_state, reruns):
    """(new failures, unstable on the head only, the base's own failures)"""
    new_fail, flaky, old = [], [], []
    for tid, hs in sorted(head_state.items()):
        runs, failed = reruns.get(tid, (0, 0))
        bs = base_state.get(tid)
        if hs == "flaky":
            text = f"{tid}: failed, then passed {runs - failed} of {runs} reruns"
            if bs:
                old.append(text + "; unstable or failing on the base too")
            else:
                flaky.append(text)
        elif bs == "fail":
            subs = sorted(t for t, r in head.results.items() if r == "fail" and t != tid
                          and top(t) == tid and base.results.get(t) != "fail")
            new_fail += [f"{t}: a subtest that fails on the head and not on the base" for t in subs]
            if not subs:
                old.append(f"{tid}: fails on every run on the base too")
        else:
            new_fail.append(tid + ("" if runs else " (not rerun)"))
    for pkg, r in sorted(head.packages.items()):
        if r != "fail" or pkg in head.build_failed:
            continue
        mine = [t for t in head_state if t.startswith(pkg + ":")]
        if mine and pkg not in head.alone:
            continue                          # explained by its failing tests
        if (base.packages.get(pkg) == "fail" and not mine) or pkg in base.alone:
            old.append(f"{pkg}: the package fails on the base too")
        else:
            new_fail.append(f"{pkg}: the package failed with no failing test (TestMain, init or a panic)")
    return new_fail, flaky, old


def _set_changes(head, base, base_state, acc):
    """(tests that passed on the base and are skipped or gone on the head, the gone ones [[replaces]] names)"""
    missing, skipped, replaced = [], [], []
    head_names = {t.partition(":")[2] for t in head.results}
    for tid, r in sorted(base.results.items()):
        folder, _, name = tid.partition(":")
        if not (r == "pass" or base_state.get(top(tid)) == "flaky") or folder in head.build_failed:
            continue
        if head.results.get(tid) == "skip":
            skipped.append(f"{tid}: passed on the base, skipped on the head")
        elif tid not in head.results and name not in head_names \
                and (tid == top(tid) or top(tid) in head.results):
            (replaced if acc.excuses(tid) else missing).append(
                f"{tid}: passed on the base, did not run on the head")
    return missing + skipped, replaced


def compare(head, base, head_state, base_state, reruns, new_reruns, new, notes, acc):
    """(checks, needs_person)"""
    gone, replaced = _set_changes(head, base, base_state, acc)
    build = sorted(p for p in head.build_failed if p not in base.build_failed)
    both = sorted(p for p in head.build_failed if p in base.build_failed)
    if head.errors and not base.errors and not head.stopped:
        build += head.errors
    new_fail, flaky, old = _failures(head, base, head_state, base_state, reruns)
    for tid in new:
        if tid not in new_reruns:
            flaky.append(f"{tid}: a new test that could not be run again")
        elif new_reruns[tid][1]:
            flaky.append(f"{tid}: a new test that failed {new_reruns[tid][1]} of {new_reruns[tid][0]} reruns")
    checks = [check("T-build", build, "tests no longer build or run"),
              check("T-fail", new_fail, "tests fail on the head and not on the base"),
              check("T-set", gone, "tests that ran on the base do not run on the head"),
              check("T-flaky", flaky, "tests whose result changes from run to run", status="unknown")]
    if both and not build:
        checks[0] = {"id": "T-build", "status": "unknown", "why": "tests do not build on the base either",
                     "evidence": both[:SHOWN]}
    if base.errors and checks[2]["status"] == "pass":
        checks[2] = {"id": "T-set", "status": "unknown", "why": "the base's tests could not all run",
                     "evidence": base.errors[:3]}
    if (head.stopped or (head.errors and base.errors)) and checks[1]["status"] == "pass":
        checks[1] = {"id": "T-fail", "status": "unknown", "why": "the head's tests did not all run",
                     "evidence": head.errors[:3]}
    if len(head_state) > MAX_RERUN:
        notes.append(f"{len(head_state)} failing tests; only the first {MAX_RERUN} were rerun")
    person = [{"rule": "T-flaky", "evidence": e, "why": "an unstable test hides real failures"} for e in flaky]
    person += [{"rule": "T-fail", "evidence": e, "why": "the base has this too; not caused by this change"}
               for e in old]
    return checks, person + [{"rule": "T-set", "evidence": e, "why": accread.WHY} for e in replaced]


# --- a run --------------------------------------------------------------------------

def run(repo, base_ref, head_ref, opts, folder):
    head = git(repo, "rev-parse", "--verify", f"{head_ref}^{{commit}}").strip()
    base_tip = git(repo, "rev-parse", "--verify", f"{base_ref}^{{commit}}").strip()
    base = git(repo, "merge-base", base_tip, head).strip()
    result = {"schema": 1, "skill": SKILL, "head": head, "base": base, "base_ref": base_ref,
              "base_tip": base_tip, "status": "pass", "checks": [], "needs_person": [], "notes": [],
              "packages": [], "counts": {}, "results": {"head": {}}}
    notes = result["notes"]
    if head_ref == "HEAD" and git(repo, "status", "--porcelain", "--untracked-files=normal").strip():
        notes.append("uncommitted or untracked files are not tested: commit them and run again")
    os.makedirs(folder, exist_ok=True)
    log = os.path.join(folder, "test.log")
    open(log, "w", encoding="utf-8").close()
    blobs, work = Blobs(repo), []
    try:
        changes = changed_files(repo, base, head, blobs)
        if not changes:
            return _unknown(result, "the change is empty: head is on the base branch; check --base")
        acc = accread.read(changes, notes)
        work.append(tempfile.mkdtemp(prefix="jverify-tests-"))
        base_tree = Tree(repo, base, os.path.join(work[-1], "tree"), blobs)
        work.append(tempfile.mkdtemp(prefix="jverify-tests-"))
        head_tree = Tree(repo, head, os.path.join(work[-1], "tree"), blobs)
        blobs = blobs.close()                 # None: closed
        folders, whole = plan(changes, (base_tree, head_tree), opts.all)
        result["packages"] = sorted(folders) + [f"{m}/..." for m in sorted(whole)]
        if not folders and not whole:
            if any(f.path.endswith(".go") for f in changes):
                return _unknown(result, "Go files changed, but no package with a go.mod above it was found")
            notes.append("no Go package is touched by the change; no test was run")
            result["checks"] = [{"id": "T-run", "status": "pass", "why": "nothing to run", "evidence": []}]
            return result
        # The base first; its folder goes before the head's code runs.
        base_side = run_side(base_tree, folders, whole, log, opts)
        base_state = settle(base_side, base_tree, log, opts)[0]
        _remove(work[0])
        head_side = run_side(head_tree, folders, whole, log, opts)
        head_state, reruns = settle(head_side, head_tree, log, opts)
        new = sorted(t for t in head_side.counts if t not in base_side.counts
                     and head_side.results.get(t) == "pass")[:MAX_RERUN]
        if not (opts.reruns and not base_side.errors):
            new = []
        new_reruns = rerun(head_tree, new, opts.reruns, log, opts) if new else {}
        checks, person = compare(head_side, base_side, head_state, base_state, reruns, new_reruns, new, notes, acc)
        notes += [f"base: {e}" for e in base_side.errors]
        notes += [f"not written out (submodules and the like): {head_tree.skipped[:5]}"] * bool(head_tree.skipped)
        result.update(checks=checks, needs_person=person, counts={
            "head_tests": sum(r != "skip" for r in head_side.results.values()),
            "head_failed": len(head_state),
            "head_skipped": sum(r == "skip" for r in head_side.results.values()),
            "base_tests": sum(r != "skip" for r in base_side.results.values()), "new_tests": len(new)},
            results={"head": head_results(head_side, head_state, new, new_reruns)})
        statuses = {c["status"] for c in checks}
        result["status"] = "fail" if "fail" in statuses else "unknown" if "unknown" in statuses else "pass"
        if result["counts"]["head_tests"] == 0 and result["status"] == "pass":
            result["status"] = "unknown"
            notes.append("no test ran in the changed packages")
        return result
    except GoMissing as e:
        return _unknown(result, str(e))
    except TreeError as e:
        return _unknown(result, f"cannot write the commit out: {e}")
    finally:
        if blobs is not None:
            blobs.close()
        for path in work:
            _remove(path)


def _unknown(result, *why):
    result.update(status="unknown", checks=[{"id": "T-run", "status": "unknown", "why": why[0],
                                             "evidence": list(why[1:])}])
    return result


def _remove(path):
    """Remove a temporary folder this run made, also files the tests made read-only."""
    def retry(func, p, _exc):
        os.chmod(os.path.dirname(p), stat.S_IRWXU)
        if not os.path.islink(p):
            os.chmod(p, stat.S_IRWXU)
        func(p)
    if os.path.isdir(path) and os.path.basename(path).startswith("jverify-tests-"):
        shutil.rmtree(path, onerror=retry)


# --- command line -------------------------------------------------------------------

def default_base(repo):
    ref = git(repo, "symbolic-ref", "-q", "refs/remotes/origin/HEAD", ok=(0, 1)).strip()
    return ref[len("refs/remotes/"):] if ref.startswith("refs/remotes/") else "main"


def out_dir(repo, head):
    common = git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    return os.path.join(common, "jverify", head, SKILL)


def summary(result, path):
    c = result["counts"]
    lines = [f"{SKILL}: {result['status']}  (head {result['head'][:12]}, base {result['base'][:12]} "
             f"from {result['base_ref']})"]
    if c:
        lines.append(f"  head: {c['head_tests']} tests ran, {c['head_failed']} failed, {c['head_skipped']} "
                     f"skipped; base: {c['base_tests']} ran; new tests: {c['new_tests']}")
    for ch in result["checks"]:
        lines.append(f"  {ch['id']:8} {ch['status']:7}  {ch['why']}")
        lines += [f"           {e}" for e in ch["evidence"][:10]]
    lines += [f"  person {p['rule']}: {p['evidence']}  ({p['why']})" for p in result["needs_person"]]
    lines += [f"  note: {n}" for n in result["notes"]]
    lines.append(f"  result: {path}")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="tests.py", description=__doc__.split("\n", 1)[0])
    for name, default in (("--repo", "."), ("--base", None), ("--head", "HEAD"), ("--out", None)):
        ap.add_argument(name, default=default)
    ap.add_argument("--all", action="store_true", help="run every package, not only the changed ones")
    ap.add_argument("--reruns", type=int, default=3, help="runs of a failing or new test (default 3)")
    ap.add_argument("--timeout", type=int, default=300, help="go test -timeout per package, in seconds")
    ap.add_argument("--race", action="store_true", help="run with the race detector")
    try:
        opts = ap.parse_args(argv)
    except SystemExit as e:
        return 3 if e.code else 0
    if opts.reruns < 0 or opts.timeout <= 0:
        return print(f"{SKILL}: --reruns must be 0 or more and --timeout more than 0", file=sys.stderr) or 3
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
