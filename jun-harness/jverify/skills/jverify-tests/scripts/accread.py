"""The acceptance file a change adds, for the skills that relax a check on its word.
Python 3.9 or newer; before 3.11 there is no tomllib, so nothing is read and nothing relaxed.

Only a file the change adds as .jverify/acceptance/<id>.toml counts, and only when it is the
one such file. Read from it: [change].type, [tests].acceptance and [[replaces]]. Its format is
checked by jverify-acceptance (A-0), whose I-7 checks these files against the lock the test
side wrote. So a skill that relaxes a check here only moves the finding to needs_person, with
WHY: the change passes only if jverify-acceptance passes too."""
import os
import re

try:
    import tomllib
except ModuleNotFoundError:
    tomllib = None

DIR = ".jverify/acceptance/"
TYPES = ("bugfix", "feature", "refactor", "port")
WHY = "named in [[replaces]] of the acceptance file; jverify-acceptance I-7 checks it against the lock"
TEST = re.compile(r"^func\s+((?:Test|Fuzz|Example)\w*)\s*\(", re.M)


class Acceptance:
    """What the acceptance file of a change says; empty when there is none to use."""

    def __init__(self):
        self.path = self.type = self.note = None
        self.tests = set()          # the paths of [tests].acceptance
        self.replaced = set()       # the paths [[replaces]] names
        self.deleted = set()        # `<folder>:<Test>` of the tests [[replaces]] deletes
        self.rewritten = set()      # and of those it rewrites

    def excuses(self, test_id):
        """Whether a test that no longer runs is one [[replaces]] deletes, or a subtest of
        one it rewrites."""
        folder, _, name = test_id.partition(":")
        first = f"{folder}:{name.split('/')[0]}"
        return first in self.deleted or (first != test_id and first in self.rewritten)


def _strings(value):
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def _fill(acc, data, before):
    """Fills acc from the parsed file; ValueError when a part read here has the wrong shape."""
    change, tests = data.get("change"), data.get("tests", {})
    if not isinstance(change, dict) or change.get("type") not in TYPES:
        raise ValueError("[change].type")
    if not isinstance(tests, dict) or not _strings(tests.get("acceptance", [])):
        raise ValueError("[tests].acceptance")
    replaces = data.get("replaces", [])
    if not isinstance(replaces, list):
        raise ValueError("[[replaces]]")
    replaced, deleted, rewritten = set(), set(), set()
    for entry in replaces:
        if not isinstance(entry, dict) or not isinstance(entry.get("file"), str) \
                or entry.get("action") not in ("rewrite", "delete") \
                or not isinstance(entry.get("test", ""), str):
            raise ValueError("[[replaces]]")
        folder = os.path.dirname(entry["file"]) or "."
        if "test" in entry:
            if entry["test"].partition(":")[0] != folder:
                raise ValueError(f"[[replaces]]: {entry['test']} is not in the folder of {entry['file']}")
            ids = {entry["test"]}
        else:                       # every test function the base's file has
            ids = {f"{folder}:{name}" for name in TEST.findall(before.get(entry["file"]) or "")}
        replaced.add(entry["file"])
        (deleted if entry["action"] == "delete" else rewritten).update(ids)
    acc.type, acc.tests = change["type"], set(tests.get("acceptance", []))
    acc.replaced, acc.deleted, acc.rewritten = replaced, deleted, rewritten


def read(changes, notes):
    """The Acceptance of a change, from its FileChange list (gitread.changed_files). When
    the file cannot be used, .note says why (also added to notes) and nothing is relaxed."""
    acc = Acceptance()
    added = [f for f in changes if f.status == "added" and f.path.startswith(DIR)
             and f.path.endswith(".toml") and "/" not in f.path[len(DIR):]]
    if not added:
        return acc
    unused = "; [[replaces]] is not used and no check is relaxed"
    if len(added) > 1:
        acc.note = "the change adds more than one acceptance file" + unused
    elif tomllib is None:
        acc.note = f"{added[0].path} is not read: this Python has no tomllib (3.11 or newer has)" + unused
    else:
        try:
            _fill(acc, tomllib.loads(added[0].after or ""), {f.path: f.before for f in changes})
            acc.path = added[0].path
        except (tomllib.TOMLDecodeError, ValueError) as e:
            acc.note = f"{added[0].path} cannot be read ({e})" + unused
    notes += [acc.note] if acc.note else []
    return acc
