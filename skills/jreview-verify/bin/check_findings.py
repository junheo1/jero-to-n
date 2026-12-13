#!/usr/bin/env python3
"""Check a jreview findings.json against the layer-7 format (verification design, 7.8).

Usage: check_findings.py <findings.json>

Exit 0 and "ok: N findings" when the file is valid.
Exit 1 and one line per problem ("<json path>: <what is wrong>") when it is not.
Exit 2 on a usage error or an unreadable file.

Python 3.9, standard library only.
"""
import json
import re
import sys

SEVERITIES = ("high", "medium", "low")
MAX_LOW = 3
TOP_KEYS = ("schema", "reviewer", "findings")
REVIEWER_KEYS = ("label",)
FINDING_KEYS = ("id", "path", "line", "severity", "claim", "repro")
CMD_KEYS = ("kind", "cmd", "expect_exit")
TEST_KEYS = ("kind", "file", "test", "expect", "code")


def is_int(value):
    """True for a JSON integer; bool and float are not integers here."""
    return isinstance(value, int) and not isinstance(value, bool)


def is_text(value):
    """True for a string that is not empty or blank."""
    return isinstance(value, str) and value.strip() != ""


DRIVE = re.compile(r"^[A-Za-z]:")


def path_problem(value):
    """Return what is wrong with a repository-relative file path, or None."""
    if not is_text(value):
        return "must be a non-empty string"
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        return "must not contain control characters"
    if value != value.strip():
        return "must not start or end with whitespace"
    if value.startswith(("/", "\\", "~")) or DRIVE.match(value):
        return "must be a relative path"
    if value.endswith(("/", "\\")):
        return "must name a file, not a folder"
    parts = value.replace("\\", "/").split("/")
    if ".." in parts:
        return "must not contain '..'"
    if all(part in (".", "") for part in parts):
        return "must name a file, not a folder"
    return None


def key_text(key):
    """A key as it appears in a problem line: plain when it is printable ASCII, else quoted
    with JSON escapes, so one problem stays one line and printing cannot fail."""
    if key.isascii() and key.isprintable():
        return key
    return json.dumps(key, ensure_ascii=True)


class KeyedObject(dict):
    """A JSON object that remembers keys that appeared more than once."""

    def __init__(self, pairs):
        super().__init__()
        self.repeated = []
        for key, value in pairs:
            if key in self and key not in self.repeated:
                self.repeated.append(key)
            self[key] = value


def repeated_keys(value, where, problems):
    """Report every key repeated inside one object, anywhere in the document."""
    stack = [(value, where)]
    while stack:
        item, path = stack.pop()
        if isinstance(item, KeyedObject):
            for key in item.repeated:
                problems.append("%s.%s: duplicate key" % (path, key_text(key)))
            for key, child in item.items():
                stack.append((child, "%s.%s" % (path, key_text(key))))
        elif isinstance(item, list):
            for index, child in enumerate(item):
                stack.append((child, "%s[%d]" % (path, index)))


def unknown_keys(obj, allowed, where, problems):
    for key in obj:
        if key not in allowed:
            problems.append("%s.%s: unknown key" % (where, key_text(key)))


def check_repro(repro, where, problems):
    if repro is None:
        return
    if not isinstance(repro, dict):
        problems.append("%s: must be null or an object" % where)
        return
    kind = repro.get("kind")
    if "kind" not in repro:
        problems.append("%s.kind: missing" % where)
        return
    if kind == "cmd":
        unknown_keys(repro, CMD_KEYS, where, problems)
        if "cmd" not in repro:
            problems.append("%s.cmd: missing" % where)
        elif not is_text(repro["cmd"]):
            problems.append("%s.cmd: must be a non-empty string" % where)
        if "expect_exit" not in repro:
            problems.append("%s.expect_exit: missing" % where)
        elif not is_int(repro["expect_exit"]):
            problems.append("%s.expect_exit: must be an integer" % where)
    elif kind == "test":
        unknown_keys(repro, TEST_KEYS, where, problems)
        for key in ("file", "test", "code"):
            if key not in repro:
                problems.append("%s.%s: missing" % (where, key))
            elif not is_text(repro[key]):
                problems.append("%s.%s: must be a non-empty string" % (where, key))
        if "file" in repro and is_text(repro["file"]):
            problem = path_problem(repro["file"])
            if problem:
                problems.append("%s.file: %s" % (where, problem))
        if "expect" not in repro:
            problems.append("%s.expect: missing" % where)
        elif repro["expect"] != "fail":
            problems.append('%s.expect: must be "fail"' % where)
    else:
        problems.append('%s.kind: must be "cmd" or "test"' % where)


def check_finding(item, where, seen_ids, problems):
    if not isinstance(item, dict):
        problems.append("%s: must be an object" % where)
        return None
    unknown_keys(item, FINDING_KEYS, where, problems)
    for key in FINDING_KEYS:
        if key not in item:
            problems.append("%s.%s: missing" % (where, key))

    if "id" in item:
        if not is_text(item["id"]):
            problems.append("%s.id: must be a non-empty string" % where)
        elif item["id"] in seen_ids:
            problems.append("%s.id: duplicate id %r" % (where, item["id"]))
        else:
            seen_ids.add(item["id"])
    if "path" in item:
        problem = path_problem(item["path"])
        if problem:
            problems.append("%s.path: %s" % (where, problem))
    if "line" in item and not (is_int(item["line"]) and item["line"] >= 1):
        problems.append("%s.line: must be an integer >= 1" % where)
    severity = item.get("severity")
    if "severity" in item and severity not in SEVERITIES:
        problems.append("%s.severity: must be one of high, medium, low" % where)
    if "claim" in item and not is_text(item["claim"]):
        problems.append("%s.claim: must be a non-empty string" % where)
    if "repro" in item:
        check_repro(item["repro"], where + ".repro", problems)
    return severity


def check(doc):
    """Return (problems, number of findings)."""
    problems = []
    if not isinstance(doc, dict):
        return ["$: top level must be an object"], 0
    unknown_keys(doc, TOP_KEYS, "$", problems)

    if "schema" not in doc:
        problems.append("$.schema: missing")
    elif not (is_int(doc["schema"]) and doc["schema"] == 1):
        problems.append("$.schema: must be the integer 1")

    reviewer = doc.get("reviewer")
    if "reviewer" not in doc:
        problems.append("$.reviewer: missing")
    elif not isinstance(reviewer, dict):
        problems.append("$.reviewer: must be an object")
    else:
        unknown_keys(reviewer, REVIEWER_KEYS, "$.reviewer", problems)
        if not is_text(reviewer.get("label")):
            problems.append("$.reviewer.label: must be a non-empty string")

    findings = doc.get("findings")
    if "findings" not in doc:
        problems.append("$.findings: missing")
        return problems, 0
    if not isinstance(findings, list):
        problems.append("$.findings: must be a list")
        return problems, 0

    seen_ids = set()
    lows = 0
    for index, item in enumerate(findings):
        severity = check_finding(item, "$.findings[%d]" % index, seen_ids, problems)
        if severity == "low":
            lows += 1
    if lows > MAX_LOW:
        problems.append("$.findings: %d low findings, at most %d allowed" % (lows, MAX_LOW))
    return problems, len(findings)


def main(argv):
    if len(argv) != 2 or argv[1] in ("-h", "--help"):
        sys.stderr.write("usage: check_findings.py <findings.json>\n")
        return 2
    path = argv[1]
    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
    except (OSError, UnicodeDecodeError) as exc:
        sys.stderr.write("cannot read %s: %s\n" % (path, exc))
        return 2
    try:
        doc = json.loads(text, object_pairs_hook=KeyedObject)
    except RecursionError:
        print("$: nested too deeply")
        return 1
    except ValueError as exc:
        print("$: not valid JSON: %s" % exc)
        return 1
    problems = []
    repeated_keys(doc, "$", problems)
    more, count = check(doc)
    problems.extend(more)
    if problems:
        for problem in problems:
            print(problem)
        return 1
    print("ok: %d findings" % count)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
