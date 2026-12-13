#!/usr/bin/env python3
"""Check that a jreview run folder can be the --previous of a re-review (round 2).

Usage: check_previous.py <previous run folder> <run folder of this review>

The run folder of this review must hold packet/meta.txt with its base: and head: lines and
lie inside the repository under review (git runs from it).

Exit 0 and three lines when it can:
    previous: <previous folder, absolute>
    previous head: <head of the previous run> (ancestor | not an ancestor)
    previous findings: <N>
"ancestor" means the previous head is an ancestor of this run's head; "not an ancestor" (a
rebase, or a folder of another branch) is reported, not refused.
Exit 1 and one line "previous <folder>: <what is wrong>" when it cannot: not a folder, the
same folder as the run, no packet/meta.txt with one base and one head line (either folder),
a previous head that is not a commit of this repository, another base: than this run's, a
verify that did not finish (report.md missing or its first line not "status: complete" or
"status: incomplete"), a folder that is already round 2 (a rechecked.json, or before the first
"## " line of report.md a round line other than 1 or a previous line, matched loosely), or a
findings.json that is missing or that check_findings.py (beside this file) rejects.
Exit 2 on a usage error.

Python 3.9, standard library only.
"""
import os
import re
import subprocess
import sys

FINISHED = ("status: complete", "status: incomplete")
SHA = re.compile(r"^[0-9a-f]{7,64}$")
ROUND = re.compile(r"^\W*round\W*:\W*(\w*)", re.I)
PREVIOUS = re.compile(r"^\W*previous(\s+head)?\W*:", re.I)


def read_lines(path):
    """The lines of a text file, or None when it cannot be read."""
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read().splitlines()
    except (OSError, UnicodeDecodeError):
        return None


def meta(folder):
    """(base, head) of packet/meta.txt of a run folder, or None when not one of each."""
    lines = read_lines(os.path.join(folder, "packet", "meta.txt")) or []
    bases = [line[len("base: "):].strip() for line in lines if line.startswith("base: ")]
    heads = [line[len("head: "):].strip() for line in lines if line.startswith("head: ")]
    if len(bases) != 1 or len(heads) != 1 or not bases[0] or not SHA.match(heads[0]):
        return None
    return bases[0], heads[0]


def git_ok(run, *args):
    """True when git, run from the run folder, exits 0."""
    try:
        proc = subprocess.run(["git", "-C", run] + list(args), stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL)
    except OSError:
        return False
    return proc.returncode == 0


def round_two(previous, report):
    """What shows that the previous folder is already a re-review, or None."""
    if os.path.exists(os.path.join(previous, "rechecked.json")):
        return "it has a rechecked.json"
    for line in report:
        if line.startswith("## "):
            break
        found = ROUND.match(line)
        if found and found.group(1) != "1":
            return "its report has %r" % line.strip()
        if PREVIOUS.match(line):
            return "its report has %r" % line.strip()[:80]
    return None


def problem(previous, run):
    """Return (what is wrong or None, head with its ancestry, number of findings)."""
    if not os.path.isdir(previous):
        return "not a folder", None, 0
    if os.path.realpath(previous) == os.path.realpath(run):
        return "is the run folder of this review itself", None, 0
    old = meta(previous)
    if old is None:
        return "no packet/meta.txt with one 'base: ' and one 'head: <sha>' line", None, 0
    new = meta(run)
    if new is None:
        return "the run folder %s has no packet/meta.txt with base and head" % run, None, 0
    if not git_ok(run, "cat-file", "-e", old[1] + "^{commit}"):
        return "its head %s is not a commit of this repository" % old[1], None, 0
    if old[0] != new[0]:
        return "its base %r is not this run's base %r" % (old[0], new[0]), None, 0
    report = read_lines(os.path.join(previous, "report.md"))
    if not report:
        return "no report.md: not a finished verify", None, 0
    if report[0].strip() not in FINISHED:
        return ("its verify did not finish or failed (report.md starts %r)" % report[0][:80],
                None, 0)
    again = round_two(previous, report)
    if again:
        return "at most 2 rounds: it is already a re-review (%s)" % again, None, 0
    findings = os.path.join(previous, "findings.json")
    if not os.path.isfile(findings):
        return "no findings.json", None, 0
    checker = os.path.join(os.path.dirname(os.path.abspath(__file__)), "check_findings.py")
    proc = subprocess.run([sys.executable, checker, findings], stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, universal_newlines=True)
    last = (proc.stdout.strip().splitlines() or [""])[-1]
    if proc.returncode != 0:
        return "findings.json rejected by check_findings.py (%s)" % last, None, 0
    count = int(re.match(r"ok: (\d+) findings", last).group(1))
    ancestor = git_ok(run, "merge-base", "--is-ancestor", old[1], new[1])
    return None, "%s (%s)" % (old[1], "ancestor" if ancestor else "not an ancestor"), count


def main(argv):
    if len(argv) != 3 or argv[1] in ("-h", "--help"):
        sys.stderr.write("usage: check_previous.py <previous run folder> <run folder>\n")
        return 2
    previous, run = argv[1], argv[2]
    wrong, head, count = problem(previous, run)
    if wrong:
        print("previous %s: %s" % (previous, wrong))
        return 1
    print("previous: %s" % os.path.abspath(previous))
    print("previous head: %s" % head)
    print("previous findings: %d" % count)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
