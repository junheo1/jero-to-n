#!/usr/bin/env python3
"""Fix the change under review and make (or reopen) a jreview run folder with its packet.

Usage: start_run.py <stage> <base> [<run folder>]

<stage> is find or intent. Run it from inside the repository under review.

Without a run folder: merge base = git merge-base <base> HEAD, head = git rev-parse HEAD; adds
".jreview/" to info/exclude if missing; makes <repo>/.jreview/<UTC time>-<short head>/ with
packet/ and candidates/, and packet/meta.txt (base:, merge base:, head: lines).
With a run folder: takes base, merge base and head from its packet/meta.txt (the <base>
argument is not used); for stage intent, refuses a folder with report.md ("already verified:
start a new run") or with an intent-status.txt starting "intent: ok" ("intent already
checked").
In both cases, when missing: packet/diff.patch = git diff <merge base> <head>, and
packet/rules.md = git show <base>:REVIEW.md or, when that fails, the default rules below
(never the working tree's REVIEW.md).

Exit 0, printing "run: <folder, absolute>", "head: <sha>", and a "note: ..." line for
uncommitted changes (not reviewed) and for a checkout that is not the run's head.
Exit 1 and one line when it stops; nothing is written, except that an empty diff with a run
folder writes <run>/<stage>-status.txt as "<stage>: skipped: empty diff".
Exit 2 on a usage error.

The copies in jreview-find/bin and jreview-intent/bin are the same file (a unit test checks it).
Python 3.9, standard library only.
"""
import os
import subprocess
import sys
import time

DEFAULT_RULES = """\
Look for behaviour and security defects that this change adds: wrong results on a reachable
path, crashes, lost or corrupted data, broken error handling, races, injection, missing
authorization or validation, secrets leaked by run-time behaviour (logs, responses, errors).

Do not report: style and lint items (formatting, naming, comments, docstring wording, type
hints, imports); test strength (missing tests, weak assertions, coverage); problems that
existed before the change (a defect counts only if the change adds it or makes it
reachable); secrets committed as literals in the diff.

Never run build, lint or tests to look for defects.
"""


class Stop(Exception):
    pass


def git(repo, *args, check=True):
    proc = subprocess.run(["git", "-C", repo] + list(args), stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL)
    if check and proc.returncode != 0:
        raise Stop("git %s failed" % " ".join(args))
    return proc


def out(repo, *args):
    return git(repo, *args).stdout.decode().strip()


def read_meta(run):
    values = {}
    try:
        with open(os.path.join(run, "packet", "meta.txt")) as f:
            for line in f:
                key, sep, value = line.rstrip("\r\n").partition(": ")
                if sep and key in ("base", "merge base", "head"):
                    values[key] = value.strip()
    except OSError:
        pass
    if len(values) != 3 or not all(values.values()):
        raise Stop("run folder %s: no packet/meta.txt with base:, merge base:, head: lines" % run)
    return values["base"], values["merge base"], values["head"]


def write_new(path, data):
    if not os.path.exists(path):
        with open(path, "wb") as f:
            f.write(data)


def start(stage, base, run):
    proc = subprocess.run(["git", "rev-parse", "--show-toplevel"], stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL)
    if proc.returncode != 0:
        raise Stop("not inside a git repository")
    repo = proc.stdout.decode().strip()
    notes = []
    if run:
        run = os.path.abspath(run)
        base, mb, head = read_meta(run)
        if stage == "intent":
            if os.path.exists(os.path.join(run, "report.md")):
                raise Stop("already verified: start a new run")
            try:
                with open(os.path.join(run, "intent-status.txt")) as f:
                    if f.read().startswith("intent: ok"):
                        raise Stop("intent already checked")
            except OSError:
                pass
        if out(repo, "rev-parse", "HEAD") != head:
            notes.append("the run reviews %s, not the checkout" % head[:12])
    else:
        proc = git(repo, "merge-base", base, "HEAD", check=False)
        if proc.returncode != 0:
            raise Stop("no merge base of %s and HEAD" % base)
        mb = proc.stdout.decode().strip()
        head = out(repo, "rev-parse", "HEAD")
    short = out(repo, "rev-parse", "--short", head)
    if out(repo, "status", "--porcelain", "--", ".", ":!.jreview"):
        notes.append("uncommitted changes are not reviewed (only commits up to %s)" % short)
    if git(repo, "diff", "--quiet", mb, head, check=False).returncode == 0:
        if run:
            with open(os.path.join(run, "%s-status.txt" % stage), "w") as f:
                f.write("%s: skipped: empty diff\n" % stage)
        raise Stop("nothing to review: no committed change")
    if not run:
        exclude = os.path.join(repo, out(repo, "rev-parse", "--git-path", "info/exclude"))
        try:
            with open(exclude) as f:
                text = f.read()
        except OSError:
            text = ""
        if ".jreview/" not in text.splitlines():
            os.makedirs(os.path.dirname(exclude), exist_ok=True)
            with open(exclude, "a") as f:
                f.write(("\n" if text and not text.endswith("\n") else "") + ".jreview/\n")
        stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
        run = os.path.join(repo, ".jreview", "%s-%s" % (stamp, short))
        for sub in ("packet", "candidates"):
            os.makedirs(os.path.join(run, sub), exist_ok=True)
        with open(os.path.join(run, "packet", "meta.txt"), "w") as f:
            f.write("base: %s\nmerge base: %s\nhead: %s\n" % (base, mb, head))
    packet = os.path.join(run, "packet")
    write_new(os.path.join(packet, "diff.patch"),
              git(repo, "diff", "--no-color", mb, head).stdout)
    if not os.path.exists(os.path.join(packet, "rules.md")):
        proc = git(repo, "show", "%s:REVIEW.md" % base, check=False)
        write_new(os.path.join(packet, "rules.md"),
                  proc.stdout if proc.returncode == 0 else DEFAULT_RULES.encode())
    print("run: %s" % run)
    print("head: %s" % head)
    for note in notes:
        print("note: %s" % note)


def main(argv):
    if len(argv) not in (3, 4) or argv[1] not in ("find", "intent") or not argv[2]:
        print("usage: start_run.py find|intent <base> [<run folder>]")
        return 2
    try:
        start(argv[1], argv[2], argv[3] if len(argv) == 4 else None)
    except Stop as e:
        print(e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
