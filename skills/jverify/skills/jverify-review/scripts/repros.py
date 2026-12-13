#!/usr/bin/env python3
"""jverify-review repros: the step that has a repro test written for each jreview finding.
Python 3.9 or newer.

usage: repros.py [--repo DIR] list  RUN
       repros.py [--repo DIR] start RUN ID
       repros.py [--repo DIR] save  RUN ID
       repros.py [--repo DIR] clean RUN

The tests are written by a subagent that did not write the change; this script never
writes test code. `start` checks the finding has no repro yet, adds a git worktree of the
run's head under <repo>/.jreview/worktrees/, and prints the subagent's whole prompt.
The subagent writes its reply to <run>/repro-writers/<id>.json. `save` checks that reply
and writes <run>/repros/<id>.json once (never over one that is there), then removes the
worktree. A finding gets one writer and one save: `start` and `save` refuse a second
time. `clean` removes every worktree `start` left. review.py runs the repros.

Exit codes: 0 done (list, start, clean; save: a repro was saved), 1 nothing saved or not
started (the finding has a repro or was started before, the reply is missing, not valid
or says there is none), 3 usage, git or run folder error.
"""
import argparse
import json
import os
import re
import sys

from gitread import GitError, git
from review import ID_RE, Invalid, check_repro, findings, load_json, read_meta

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROLE = "repro-writer"
SHA_RE = re.compile(r"^[0-9a-f]{40}([0-9a-f]{24})?$")


class Refused(Exception):
    """Nothing saved or started; exit 1."""


class RunError(Exception):
    """The run folder or the repository cannot be used; exit 3."""


class Run:
    def __init__(self, repo, path):
        self.repo, self.path = repo, os.path.abspath(path)
        self.name = os.path.basename(self.path.rstrip(os.sep))
        if not os.path.isdir(self.path) or os.path.islink(self.path):
            raise RunError(f"not a run folder: {self.path}")
        meta = read_meta(self.path)
        if meta is None:
            raise RunError(f"{self.path}: packet/meta.txt has no head or merge base")
        self.head, self.base = meta["head"], meta["merge base"]
        for sha in (self.head, self.base):
            if not SHA_RE.match(sha) or git(repo, "cat-file", "-t", sha, ok=(0, 1, 128)).strip() != "commit":
                raise RunError(f"{sha[:12]} of packet/meta.txt is not a commit of {repo}")
        try:
            self.findings = {f["id"]: f for f in findings(self.path)}
        except FileNotFoundError:
            raise RunError(f"{self.path} has no findings.json") from None
        except (Invalid, OSError) as e:
            raise RunError(f"findings.json is not valid: {e}") from None

    def finding(self, fid):
        if not ID_RE.match(fid) or fid not in self.findings:
            raise RunError(f"no finding {fid!r} in {self.path}/findings.json")
        return self.findings[fid]

    def saved(self, fid):
        return os.path.join(self.path, "repros", fid + ".json")

    def reply(self, fid):
        return os.path.join(self.path, "repro-writers", fid + ".json")

    def started(self, fid):
        return os.path.join(self.path, "repro-writers", fid + ".started")

    def worktree(self, fid):
        return os.path.join(self.repo, ".jreview", "worktrees", f"{self.name}-repro-{fid}")

    def has_repro(self, fid):
        return self.findings[fid]["repro"] is not None or os.path.lexists(self.saved(fid))


# --- the steps ------------------------------------------------------------------------

def do_list(run):
    for fid, f in run.findings.items():
        state = ("has-repro" if run.has_repro(fid) else
                 "started" if os.path.lexists(run.started(fid)) else "todo")
        print(f"{fid} {state} {f['severity']} {f['path']}:{f['line']} {f['claim']}")
    if not run.findings:
        print("no findings")


def do_start(run, fid):
    f = run.finding(fid)
    if run.has_repro(fid):
        raise Refused(f"{fid} already has a repro; a repro is written once")
    reply = run.reply(fid)
    os.makedirs(os.path.dirname(reply), exist_ok=True)
    try:                                       # one writer per finding: never asked again
        open(run.started(fid), "x").close()    # taken first, so two starts cannot clash
    except FileExistsError:
        raise Refused(f"a repro writer was started for {fid} already; it is not asked again") from None
    tree = run.worktree(fid)
    try:
        remove_worktree(run.repo, tree)
        os.makedirs(os.path.dirname(tree), exist_ok=True)
        git(run.repo, "worktree", "add", "--detach", tree, run.head)
    except BaseException:
        os.unlink(run.started(fid))            # no writer was asked: it may be started again
        raise
    print(f"Read the file {os.path.join(SKILL_DIR, 'repro.md')} from its first line to its last and follow it.")
    print(f"claim: {f['path']}:{f['line']}: {f['claim']}")
    print(f"repository: {tree}")
    print(f"base: {run.base}")
    print(f"reply: {reply}")


def do_save(run, fid):
    run.finding(fid)
    try:
        if not os.path.lexists(run.started(fid)):
            raise Refused(f"no repro writer was started for {fid}: run start first")
        try:                                   # one save per writer: a refusal is final
            open(run.started(fid)[:-len(".started")] + ".done", "x").close()
        except FileExistsError:
            raise Refused(f"the reply for {fid} was saved or refused already") from None
        repro = read_reply(run, fid)          # start refused a finding with a repro;
        write_once(run.saved(fid), repro)      # write_once refuses one saved since
        print(f"saved: {run.saved(fid)}  ({repro['test']})")
    finally:
        try:
            remove_worktree(run.repo, run.worktree(fid))
        except (RunError, GitError, OSError) as e:   # never changes what save did
            print(f"repros: warning: {e}; run clean", file=sys.stderr)


def read_reply(run, fid):
    path = run.reply(fid)
    if not os.path.isfile(path) or os.path.islink(path):
        raise Refused(f"no reply at {path}: the subagent wrote none")
    try:
        reply = load_json(path)
    except (Invalid, OSError) as e:
        raise Refused(f"the reply is not valid JSON: {e}") from None
    if not isinstance(reply, dict) or reply.get("role") != ROLE:
        raise Refused(f'the reply has no "role": "{ROLE}": the subagent did not follow repro.md')
    if "none" in reply:
        why = reply["none"] if isinstance(reply["none"], str) else "(no reason given)"
        raise Refused(f"no repro for {fid}: {why}")
    repro = {k: reply.get(k) for k in ("kind", "file", "test", "code")}
    checked, why = check_repro(repro)
    if why:
        raise Refused(f"the repro is not valid: {why}")
    if reply.get("expect", "fail") != "fail":
        raise Refused('the repro is not valid: "expect" must be "fail"')
    if not os.path.basename(checked["file"]).startswith("repro_"):
        raise Refused("the repro is not valid: its file name must start with repro_")
    if not re.search(rf"^func {checked['name']}\(\s*\w+\s+\*testing\.T\s*\)", checked["code"], re.M):
        raise Refused(f"the repro is not valid: its code has no func {checked['name']}(t *testing.T)")
    for side, rev in (("head", run.head), ("base", run.base)):
        if git(run.repo, "cat-file", "-t", f"{rev}:{checked['file']}", ok=(0, 1, 128)).strip():
            raise Refused(f"the repro is not valid: {checked['file']} is already in the {side}")
    prefix = "" if checked["folder"] == "." else checked["folder"] + "/"
    listed = git(run.repo, "ls-tree", "--name-only", run.head, prefix or ".", ok=(0, 128)).splitlines()
    if not any(n.endswith(".go") for n in listed):
        raise Refused(f"the repro is not valid: the head has no Go package in {checked['folder']}")
    repro["expect"] = "fail"
    return repro


def write_once(path, repro):
    """Write path whole, and only if nothing is there (never over a saved repro)."""
    folder = os.path.dirname(path)
    if os.path.islink(folder) or (os.path.exists(folder) and not os.path.isdir(folder)):
        raise RunError(f"{folder} is not a folder")
    os.makedirs(folder, exist_ok=True)
    tmp = path + f".{os.getpid()}.tmp"
    with open(tmp, "x", encoding="utf-8") as f:
        json.dump(repro, f, indent=2, ensure_ascii=False)
        f.write("\n")
    try:
        os.link(tmp, path)                     # fails if a repro is there already
    except FileExistsError:
        raise Refused(f"{path} is there already; a repro is written once") from None
    finally:
        os.unlink(tmp)


def do_clean(run):
    root = os.path.dirname(run.worktree("x"))
    names = sorted(os.listdir(root)) if os.path.isdir(root) else []
    gone = [n for n in names if n.startswith(f"{run.name}-repro-")]
    for name in gone:
        remove_worktree(run.repo, os.path.join(root, name))
    print(f"removed {len(gone)} worktree(s)")


def remove_worktree(repo, tree):
    if os.path.lexists(tree):
        git(repo, "worktree", "remove", "--force", tree, ok=(0, 128))
    git(repo, "worktree", "prune")
    if os.path.lexists(tree):
        raise RunError(f"cannot remove the worktree {tree}")


# --- command line -------------------------------------------------------------------

def main(argv=None):
    ap = argparse.ArgumentParser(prog="repros.py", description=__doc__.split("\n", 1)[0])
    ap.add_argument("--repo", default=".")
    sub = ap.add_subparsers(dest="step", required=True)
    for step in ("list", "start", "save", "clean"):
        p = sub.add_parser(step)
        p.add_argument("run")
        if step in ("start", "save"):
            p.add_argument("id")
    try:
        opts = ap.parse_args(argv)
    except SystemExit as e:
        return 3 if e.code else 0
    try:
        repo = git(opts.repo, "rev-parse", "--show-toplevel").strip()
        run = Run(repo, opts.run)
        if opts.step in ("start", "save"):
            {"start": do_start, "save": do_save}[opts.step](run, opts.id)
        else:
            {"list": do_list, "clean": do_clean}[opts.step](run)
    except Refused as e:
        print(f"repros: {e}", file=sys.stderr)
        return 1
    except (RunError, GitError, OSError) as e:
        print(f"repros: {e}", file=sys.stderr)
        return 3
    except Exception as e:                     # never a traceback for a crash
        print(f"repros: internal error: {type(e).__name__}: {e}", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
