#!/usr/bin/env python3
"""Check that a jreview run folder can be verified. Reads only; writes nothing.

Usage: check_run.py <run folder>

Exit 0 and five lines when it can:
    base: <base>
    merge base: <merge base>
    head: <head>
    candidates: <N>
    unfinished: yes | no
"unfinished: yes" means report.md is there with the first line "status: failed (not
finished)": an earlier verify stopped and its leftovers must be removed first.
Exit 1 and one line "run <folder>: <what is wrong>" when it cannot: not a folder; no
packet/meta.txt with base:, merge base: and head: lines; no packet/rules.md; a report.md with
another first line (already verified); no candidates.json (the line then ends with the
content of find-status.txt, if there); candidates.json not a JSON list, or a row that is not
an object or lacks candidate, path, line or claim.
Exit 2 on a usage error.

Python 3.9, standard library only.
"""
import json
import os
import sys

UNFINISHED = "status: failed (not finished)"


def first_line(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.readline().rstrip("\r\n")


def problem(run):
    """Return (what is wrong, None) or (None, output lines)."""
    if not os.path.isdir(run):
        return "not a folder", None
    values = {}
    try:
        with open(os.path.join(run, "packet", "meta.txt"), encoding="utf-8") as f:
            for line in f:
                key, sep, value = line.rstrip("\r\n").partition(": ")
                if sep and key in ("base", "merge base", "head") and value.strip():
                    values[key] = value.strip()
    except (OSError, UnicodeDecodeError):
        pass
    if len(values) != 3:
        return "no packet/meta.txt with base:, merge base: and head: lines", None
    if not os.path.isfile(os.path.join(run, "packet", "rules.md")):
        return "no packet/rules.md", None
    report = os.path.join(run, "report.md")
    unfinished = os.path.exists(report)
    if unfinished and first_line(report) != UNFINISHED:
        return "already verified (report.md is there)", None
    path = os.path.join(run, "candidates.json")
    if not os.path.isfile(path):
        status = os.path.join(run, "find-status.txt")
        tail = "; find-status.txt: " + first_line(status) if os.path.isfile(status) else ""
        return "no candidates.json" + tail, None
    try:
        with open(path, encoding="utf-8") as f:
            rows = json.load(f)
    except (OSError, ValueError) as e:
        return "candidates.json does not parse: %s" % e, None
    if not isinstance(rows, list):
        return "candidates.json is not a JSON list", None
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            return "candidates.json row %d is not an object" % (i + 1), None
        missing = [k for k in ("candidate", "path", "line", "claim") if k not in row]
        if missing:
            return "candidates.json row %d lacks %s" % (i + 1, ", ".join(missing)), None
    return None, ["base: " + values["base"], "merge base: " + values["merge base"],
                  "head: " + values["head"],
                  "candidates: %d" % len(rows), "unfinished: " + ("yes" if unfinished else "no")]


def main(argv):
    if len(argv) != 2 or not argv[1]:
        print("usage: check_run.py <run folder>")
        return 2
    run = os.path.abspath(argv[1])
    wrong, lines = problem(run)
    if wrong:
        print("run %s: %s" % (run, wrong))
        return 1
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
