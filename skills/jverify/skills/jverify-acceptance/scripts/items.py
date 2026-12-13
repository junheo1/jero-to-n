"""Item states of an acceptance file (check A-1), from what other jverify skills found on
the same head and base: jverify-tests (`results.head`, each top-level test of the head)
and jverify-mutation (`new_tests`, each new test run on the base's code). Reads files
only; runs no code.

An item's state is the worst of its checks' states, in the order of ORDER; an item with
an open objection (objection.py) is disputed whatever its checks say."""
import json
import os
import re

ORDER = ("disputed", "failed", "unverified", "needs-human", "verified")
TEST_FUNC = re.compile(r"^func\s+((?:Test|Fuzz)[A-Za-z0-9_]*)\s*\(", re.M)
TESTS, MUTATION = "jverify-tests", "jverify-mutation"

# What a passing acceptance test's run on the base's code means, by [change].type:
# killed (fails there), survived (passes there), undecided (does not build there).
# A bug fix must not pass on the base; a refactor or port must keep the behaviour, so
# it must pass there; a feature's test may not even build there (a new interface).
BY_TYPE = {
    "bugfix": {"killed": ("verified", None), "survived": ("failed", "passes-on-base"),
               "undecided": ("needs-human", "does-not-build-on-base")},
    "feature": {"killed": ("verified", None), "survived": ("unverified", "passes-on-base"),
                "undecided": ("verified", "does-not-build-on-base")},
    "refactor": {"killed": ("failed", "behaviour-changed"), "survived": ("verified", None),
                 "undecided": ("needs-human", "does-not-build-on-base")},
}
BY_TYPE["port"] = BY_TYPE["refactor"]


class Facts:
    """tests: {test id: pass|fail|skip|unstable} or None (not known); base: {test id:
    jverify-mutation's new_tests row} or None; defined: the test ids the acceptance
    tests define; notes: why a skill's result was not used; disputed: {item n: reason}
    of the open objections."""

    def __init__(self, tests=None, base=None, defined=(), notes=(), disputed=None):
        self.tests, self.base, self.defined, self.notes = tests, base, set(defined), list(notes)
        self.disputed = dict(disputed or {})


def load(root, skill, head, base):
    """(result of skill, None) or (None, why it cannot be used)."""
    path = os.path.join(root, skill, "result.json")
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return None, f"{skill} did not run on this head ({path} is not there)"
    except (OSError, ValueError) as e:
        return None, f"{path} cannot be read: {e}"
    if not isinstance(data, dict) or data.get("skill") != skill:
        return None, f"{path} is not a result of {skill}"
    if (data.get("head"), data.get("base")) != (head, base):
        return None, f"{path} is of another base ({str(data.get('base'))[:12]}): run {skill} again"
    return data, None


def facts(root, head, base, defined):
    """The Facts of one run from the results under root (.git/jverify/<head>/)."""
    notes, tests, rows = [], None, None
    data, why = load(root, TESTS, head, base)
    if data is not None:
        found = (data.get("results") or {}).get("head")
        if isinstance(found, dict):
            tests = found
        else:
            why = f"{TESTS} gave no results.head (an older version?)"
    notes += [why] if why else []
    data, why = load(root, MUTATION, head, base)
    if data is not None:
        if isinstance(data.get("new_tests"), list):
            rows = {r["test"]: r for r in data["new_tests"] if isinstance(r, dict) and "test" in r}
        else:
            why = f"{MUTATION} gave no new_tests"
    notes += [why] if why else []
    return Facts(tests, rows, defined, notes)


def test_ids(files):
    """{test id: file} of the Test and Fuzz functions in {path: text} of Go test files."""
    out = {}
    for path, text in sorted(files.items()):
        if path.endswith("_test.go") and text is not None:
            folder = os.path.dirname(path) or "."
            out.update({f"{folder}:{name}": path for name in TEST_FUNC.findall(text)})
    return out


def test_state(ref, facts, change_type):
    """(state, reason) of one `test` check."""
    if ref not in facts.defined:
        return "unverified", "not-an-acceptance-test"
    if facts.tests is None:
        return "needs-human", f"{TESTS}-not-run"
    result = facts.tests.get(ref)
    if result in (None, "skip"):
        return "unverified", "missing-or-skipped"
    if result != "pass":
        return "failed", "test-unstable" if result == "unstable" else "test-failed"
    if ref.partition(":")[2].startswith("Fuzz"):
        return "needs-human", "fuzzing-not-run"      # the seed inputs pass; no fuzzing ran
    if facts.base is None:
        return "needs-human", f"{MUTATION}-not-run"
    row = facts.base.get(ref)
    if row is None:
        return "needs-human", "not-checked-on-base"
    revert = row.get("revert")
    if revert == "undecided" and row.get("built") is not False:
        return "needs-human", "no-result-on-base"
    if revert not in ("killed", "survived", "undecided"):
        return "needs-human", "no-result-on-base"
    if change_type == "feature" and revert == "survived" and row.get("counts") == "bundle":
        return "verified", "kills-new-mutants"
    return BY_TYPE[change_type][revert]


def states(data, facts):
    """[{n, kind, criterion, status, reason, checks: [{ref, status, reason}]}]"""
    out = []
    for item in data["items"]:
        rec = {"n": item["n"], "kind": item["kind"], "criterion": item["criterion"],
               "status": "verified", "reason": None, "checks": []}
        for check in item.get("checks", []):
            if "test" in check:
                ref = check["test"]
                state, why = test_state(ref, facts, data["change"]["type"])
            else:
                kind = next(k for k in ("cmd", "suite", "differential") if k in check)
                ref, state, why = f"{kind}:{check[kind]}", "needs-human", f"{kind}-not-run"
            rec["checks"].append({"ref": ref, "status": state, "reason": why})
        if item["n"] in facts.disputed:
            rec.update(status="disputed", reason=facts.disputed[item["n"]])
        elif item["kind"] == "human":
            rec.update(status="needs-human", reason=item["reason"])
        elif not rec["checks"]:
            rec.update(status="unverified", reason="no-checks")
        else:
            worst = min(rec["checks"], key=lambda c: ORDER.index(c["status"]))
            rec.update(status=worst["status"], reason=worst["reason"])
        out.append(rec)
    return out


def a1(items):
    """(status, why, evidence) of check A-1."""
    if not items:
        return "pass", "no acceptance items", []
    bad = [f"item {i['n']}: {i['status']} ({i['reason']})" for i in items
           if i["status"] in ("failed", "unverified", "disputed")]
    counts = {s: sum(i["status"] == s for i in items) for s in ORDER}
    why = ", ".join(f"{n} {s}" for s, n in counts.items() if n)
    if any(i["status"] == "failed" for i in items):
        return "fail", why, bad
    return ("unknown" if bad else "pass"), why, bad
