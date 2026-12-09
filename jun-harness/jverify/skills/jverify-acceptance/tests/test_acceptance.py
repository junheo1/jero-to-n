"""jverify-acceptance: the acceptance file format, lock.py and acceptance.py on the sessiond
fixture (git only; no go needed)."""
import contextlib
import copy
import io
import json
import shutil
import sys
import tomllib
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
TESTKIT = SKILL.parents[1] / "testkit"
sys.path.insert(0, str(SKILL / "scripts"))
sys.path.insert(0, str(TESTKIT))

import accfile
import acceptance
import items
import lock as lock_mod
import objection as objection_mod
import repo as repo_mod

ID = "CACHE-1"
FILE = f".jverify/acceptance/{ID}.toml"
TEST = "internal/cache/cache_acceptance_test.go"
CACHE = "internal/cache/cache.go"
GOOD = f'''schema = 1
[change]
id = "{ID}"
task = "T-1"
title = "Evict the oldest entry"
type = "bugfix"
[scope]
paths = ["internal/cache/**"]
[interfaces]
public = ["internal/cache: func New(n int) *Cache"]
[tests]
acceptance = ["{TEST}"]
[[items]]
n = 1
criterion = "Put on a full cache evicts the oldest entry."
kind = "behaviour"
checks = [{{ test = "internal/cache:TestAcceptance_EvictsOldest" }}]
[[items]]
n = 2
criterion = "The eviction rule reads well in the docs."
kind = "human"
reason = "Wording."
'''
REF = "internal/cache:TestAcceptance_EvictsOldest"
TEST_CODE = 'package cache\n\nimport "testing"\n\nfunc TestAcceptance_EvictsOldest(t *testing.T) {}\n'


def good():
    return tomllib.loads(GOOD)


class Format(unittest.TestCase):
    def bad(self, data, words, path=FILE):
        with self.assertRaises(accfile.AcceptanceError) as cm:
            accfile.validate(data, path)
        self.assertIn(words, str(cm.exception))

    def test_a_good_file_is_valid(self):
        self.assertEqual([i["n"] for i in accfile.parse(GOOD.encode(), FILE)["items"]], [1, 2])

    def test_what_is_refused(self):
        cases = []
        for edit, words in (
                (lambda d: d["items"][1].pop("reason"), "a human item needs a reason"),
                (lambda d: d["items"][0].update(checks=[{"script": "x"}]), "a check is exactly one of"),
                (lambda d: d["items"][0].update(checks=[{"test": "a:TestA", "suite": "s"}]), "exactly one of"),
                (lambda d: d["items"][0].update(checks=[{"cmd": "go vet"}]), "cmd needs expect_exit"),
                (lambda d: d["items"][0].update(checks=[{"test": "TestA"}]), "is not <package>:<Test>"),
                (lambda d: d["items"][1].update(n=1), "item 1 is there twice"),
                (lambda d: d["change"].update(type="hotfix"), "[change].type must be one of"),
                (lambda d: d["tests"].update(acceptance=["../x_test.go"]), "inside the repository"),
                (lambda d: d["tests"].update(acceptance=["a/./x_test.go"]), "inside the repository"),
                (lambda d: d["tests"].update(acceptance=[".jverify/acceptance/x.go"]), "is in .jverify"),
                (lambda d: d.update(replaces=[{"file": "a_test.go", "action": "move", "reason": "r"}]),
                 "action must be one of"),
                (lambda d: d.update(replaces=[{"file": "a_test.go", "action": "rewrite"}]), "reason is missing"),
                (lambda d: d.update(objections=[{"item": 1, "by": "implementer", "decision": "x", "date": 1}]),
                 "by must be one of"),
                (lambda d: d["tests"].update(acceptance=["a\nb_test.go"]), "inside the repository"),
                (lambda d: d.update(replaces=[{"file": "a\tb_test.go", "action": "delete", "reason": "r"}]),
                 "inside the repository"),
                (lambda d: d.pop("items"), "[[items]] is missing")):
            data = good()
            edit(data)
            cases.append((data, words))
        for data, words in cases:
            with self.subTest(words=words):
                self.bad(data, words)
        self.bad(good(), "differs from the file name", ".jverify/acceptance/OTHER.toml")
        with self.assertRaises(accfile.AcceptanceError):
            accfile.parse(b"schema = = 1", FILE)

    def test_replaces_may_name_only_a_file(self):
        data = good()
        data["replaces"] = [{"file": "a/old_test.go", "action": "delete", "reason": "the old rule"}]
        accfile.validate(data, FILE)
        self.assertEqual(accfile.lock_files(data, FILE), sorted([FILE, TEST, "a/old_test.go"]))

    def test_acceptance_file_paths(self):
        self.assertTrue(accfile.is_acceptance_file(".jverify/acceptance/A-1.toml"))
        self.assertFalse(accfile.is_acceptance_file(".jverify/acceptance/x/A-1.toml"))
        self.assertFalse(accfile.is_acceptance_file("docs/A-1.toml"))

    def test_differences(self):
        lock = {"id": "A", "history": [{"files": {"a": "1", "b": "2"}}]}
        self.assertEqual(accfile.differences(lock, {"a": "1", "b": "3", "c": "4"}),
                         [("b", "differs from the lock"), ("c", "an acceptance-kind file the lock does not cover")])
        self.assertEqual(accfile.differences(lock, {"a": "1", "b": None}),
                         [("b", "a locked file the head does not have")])
        self.assertEqual(accfile.differences({"id": "A", "history": [], "broken": "x"}, {})[0][0],
                         ".jverify/acceptance/A.toml")


class Real(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repo = repo_mod.Repo(repo_mod.ClassCleanup(cls))
        cls.locks = Path(cls.repo.path, ".git", "jverify", "locks")
        cls.objections = Path(cls.repo.path, ".git", "jverify", "objections")

    def setUp(self):
        shutil.rmtree(self.locks, True)
        shutil.rmtree(self.objections, True)
        for skill in (items.TESTS, items.MUTATION):
            shutil.rmtree(self.repo.out.parent / skill, True)

    def found(self, head_result=None, revert=None, base=None, skill_head=None):
        """Write the results jverify-tests and jverify-mutation would leave for the
        acceptance test REF at HEAD (None: that skill did not run)."""
        head = skill_head or self.repo.git("rev-parse", "HEAD")
        base = base or self.repo.git("merge-base", "origin/main", "HEAD")
        rows = {items.TESTS: head_result and {"results": {"head": {REF: head_result}}},
                items.MUTATION: revert and {"new_tests": [{"test": REF, "file": TEST, "revert": revert,
                                                           "counts": "x", "built": revert != "undecided"}]}}
        for skill, extra in rows.items():
            if extra is not None:
                folder = self.repo.out.parent / skill
                folder.mkdir(parents=True, exist_ok=True)
                (folder / "result.json").write_text(json.dumps(
                    {"schema": 1, "skill": skill, "head": head, "base": base, "status": "pass", **extra}))

    def locked_and_implemented(self, text=GOOD):
        self.accept(text)
        self.assertEqual(self.lock(ID)[0], 0)
        self.implement()

    def accept(self, text=GOOD, extra=None, parent=None):
        """The test side's commit: the acceptance file and its test."""
        return self.repo.change({FILE: text, TEST: TEST_CODE, **(extra or {})}, parent=parent)

    def implement(self, files=None, parent=None):
        cache = self.repo.read(CACHE)
        return self.repo.change(files or {CACHE: cache.replace("package cache", "package cache\n\n// Fixed.", 1)},
                                parent=parent or self.repo.git("rev-parse", "HEAD"))

    def lock(self, *args):
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = lock_mod.main(["--repo", self.repo.path, "--base", "origin/main", *args])
        return code, err.getvalue()

    def object(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = objection_mod.main(["--repo", self.repo.path, *args])
        return code, out.getvalue() + err.getvalue()

    def decide(self, text):
        """The test side's commit on top of HEAD: the acceptance file with a decision."""
        return self.repo.change({FILE: text}, parent=self.repo.git("rev-parse", "HEAD"))

    def check(self, base="origin/main"):
        with contextlib.redirect_stdout(io.StringIO()):
            code = acceptance.main(["--repo", self.repo.path, "--base", base, "--out", str(self.repo.out)])
        result = json.loads((self.repo.out / "result.json").read_text()) if code != 3 else None
        return code, result

    def status(self, result):
        return {c["id"]: c["status"] for c in result["checks"]}

    def test_tests_locked_before_the_implementation_pass(self):
        self.accept()
        self.assertEqual(self.lock(ID), (0, ""))
        self.implement()
        code, result = self.check()
        self.assertEqual((code, self.status(result)),
                         (0, {"A-0": "pass", "I-7": "pass", "H-1": "pass", "A-1": "pass"}))
        self.assertEqual((result["acceptance"]["lock"], result["acceptance"]["lock_count"]), ("matched", 1))
        # jverify-tests did not run here, and item 2 is a human item: both go to a person
        self.assertEqual([(p["rule"], p["evidence"]) for p in result["needs_person"]],
                         [("A-1", "item 1"), ("A-1", "item 2")])
        self.assertIn("jverify-tests-not-run", result["needs_person"][0]["why"])

    def test_no_acceptance_file_goes_to_a_person(self):
        self.repo.change({})
        self.implement()
        code, result = self.check()
        self.assertEqual((code, result["status"]), (0, "pass"))
        self.assertEqual([p["rule"] for p in result["needs_person"]], ["A-0"])

    def test_an_acceptance_file_without_a_lock_is_unknown(self):
        self.accept()
        code, result = self.check()
        self.assertEqual((code, self.status(result)["I-7"], result["acceptance"]["lock"]), (2, "unknown", "absent"))

    def test_two_or_an_invalid_acceptance_file_is_unknown(self):
        self.accept(extra={".jverify/acceptance/CACHE-2.toml": GOOD.replace(ID, "CACHE-2")})
        self.assertEqual(self.check()[1]["checks"][0]["status"], "unknown")
        self.accept(GOOD.replace('type = "bugfix"', 'type = "hotfix"'))
        code, result = self.check()
        self.assertEqual((code, self.status(result)), (2, {"A-0": "unknown", "I-7": "unknown", "H-1": "unknown",
                                                                "A-1": "unknown"}))

    def test_an_acceptance_test_changed_after_the_lock_fails(self):
        for alone in (False, True):          # with the implementation, or in its own commit
            with self.subTest(alone=alone):
                self.setUp()
                self.accept()
                self.lock(ID)
                weaker = TEST_CODE.replace("{}", "{ t.Log(1) }")
                if alone:
                    self.implement()
                    self.repo.change({TEST: weaker}, parent=self.repo.git("rev-parse", "HEAD"))
                else:
                    self.implement({TEST: weaker, CACHE: self.repo.read(CACHE) + "\n"})
                code, result = self.check()
                self.assertEqual((code, self.status(result)["I-7"]), (1, "fail"))
                self.assertIn(f"{TEST}: differs from the lock", self.check()[1]["checks"][1]["evidence"])

    def test_a_commit_mixing_acceptance_files_and_code_fails(self):
        self.accept(extra={CACHE: self.repo.read(CACHE) + "\n"})
        self.lock(ID)
        code, result = self.check()
        self.assertEqual((code, self.status(result)), (1, {"A-0": "pass", "I-7": "pass", "H-1": "fail", "A-1": "pass"}))
        self.assertTrue(result["checks"][2]["evidence"][0].endswith(f": {CACHE}"))

    def test_replaces_files_may_be_in_the_acceptance_commit_and_go_to_a_person(self):
        old = "internal/cache/cache_test.go"
        text = GOOD + f'[[replaces]]\nfile = "{old}"\naction = "rewrite"\nreason = "pins the old order"\n'
        self.accept(text, extra={old: self.repo.read(old) + "\n// rewritten\n"})
        self.lock(ID)
        self.implement()
        code, result = self.check()
        self.assertEqual((code, self.status(result)),
                         (0, {"A-0": "pass", "I-7": "pass", "H-1": "pass", "A-1": "pass"}))
        self.assertEqual([p["rule"] for p in result["needs_person"]], ["A-1", "A-1", "replaces"])
        self.implement({old: self.repo.read(old) + "\n// by the implementer\n"})
        self.assertEqual(self.status(self.check()[1])["I-7"], "fail")

    def test_an_acceptance_file_of_the_base_cannot_be_changed(self):
        base = self.accept()
        self.repo.change({FILE: GOOD.replace("Wording.", "Tone.")}, parent=base)
        code, result = self.check(base=base)
        self.assertEqual((code, self.status(result)["I-7"]), (1, "fail"))

    def test_a_locked_acceptance_file_left_out_fails(self):
        for how in ("branch",):
            with self.subTest(how=how):
                self.setUp()
                self.repo.git("checkout", "-q", "-B", "feat", self.repo.base)
                self.accept(parent="feat")
                self.repo.git("checkout", "-q", "-B", "feat")
                self.lock(ID)
                if how == "branch":            # the acceptance commit dropped from the branch
                    self.repo.git("checkout", "-q", "-B", "feat", self.repo.base)
                    self.implement(parent="feat")
                    self.repo.git("checkout", "-q", "-B", "feat")
                else:                          # a new acceptance file of the same task, on another branch
                    other = GOOD.replace(ID, "CACHE-9").replace(TEST, "internal/cache/other_acceptance_test.go")
                    self.repo.change({".jverify/acceptance/CACHE-9.toml": other,
                                      "internal/cache/other_acceptance_test.go": TEST_CODE.replace("Evicts", "Other")})
                code, result = self.check()
                self.assertEqual((code, self.status(result)["I-7"]), (1, "fail"))
                self.assertTrue(any(f"left out of the change (lock found by {how})" in e
                                    for e in result["checks"][1]["evidence"]), result["checks"])

    def test_a_locked_acceptance_file_merged_before_is_not_left_out(self):
        self.repo.git("checkout", "-q", "-B", "feat", self.repo.base)
        self.accept(parent="feat")
        self.repo.git("checkout", "-q", "-B", "feat")
        self.lock(ID)                                        # found by the branch feat later
        base = self.repo.git("rev-parse", "HEAD")            # then merged
        other = GOOD.replace(ID, "CACHE-2").replace(TEST, "internal/cache/other_acceptance_test.go") \
            .replace("Evicts", "Other")
        self.repo.change({".jverify/acceptance/CACHE-2.toml": other,
                          "internal/cache/other_acceptance_test.go": TEST_CODE.replace("Evicts", "Other")}, parent=base)
        self.repo.git("checkout", "-q", "-B", "feat")        # the next change on the same branch
        self.assertEqual(self.lock("--base", base, "CACHE-2")[0], 0)
        code, result = self.check(base=base)
        self.assertEqual((code, self.status(result)["I-7"]), (0, "pass"), result["checks"])

    def test_a_lock_that_lacks_an_acceptance_test_fails(self):
        self.accept()
        self.lock(ID)
        path = self.locks / f"{ID}.json"
        data = json.loads(path.read_text())
        del data["history"][-1]["files"][TEST]
        path.write_text(json.dumps(data))
        self.implement()
        code, result = self.check()
        self.assertEqual((code, self.status(result)["I-7"]), (1, "fail"))
        self.assertIn(f"{TEST}: an acceptance-kind file the lock does not cover", result["checks"][1]["evidence"])

    def test_an_acceptance_test_with_a_non_ascii_path_passes_the_lock(self):
        odd = "internal/café/x_acceptance_test.go"
        self.repo.change({FILE: GOOD.replace(TEST, odd), odd: TEST_CODE})
        self.lock(ID)
        self.implement()
        code, result = self.check()
        # the check still names internal/cache, where no acceptance test defines it
        self.assertEqual((code, self.status(result)), (2, {"A-0": "pass", "I-7": "pass", "H-1": "pass",
                                                           "A-1": "unknown"}), result["checks"])
        self.assertEqual(result["items"][0]["reason"], "not-an-acceptance-test")

    def test_a_merge_commit_of_the_change_into_the_base_passes(self):
        self.accept()
        self.lock(ID)
        feature = self.implement()
        self.repo.git("checkout", "-q", "-B", "ci", "origin/main")
        self.repo.git("merge", "-q", "--no-ff", "-m", "Merge", feature)
        code, result = self.check()
        self.assertEqual((code, self.status(result)), (0, {"A-0": "pass", "I-7": "pass", "H-1": "pass", "A-1": "pass"}),
                         result["checks"])

    def test_two_changes_of_one_task_in_parallel_pass(self):
        self.repo.git("checkout", "-q", "-B", "feat", self.repo.base)
        self.accept(parent="feat")
        self.repo.git("checkout", "-q", "-B", "feat")
        self.lock(ID)                                        # CACHE-1 of task T-1, not merged
        other = GOOD.replace(ID, "CACHE-2").replace(TEST, "internal/cache/other_acceptance_test.go") \
            .replace("Evicts", "Other")
        self.repo.change({".jverify/acceptance/CACHE-2.toml": other,
                          "internal/cache/other_acceptance_test.go": TEST_CODE.replace("Evicts", "Other")})
        self.lock("CACHE-2")
        self.implement()
        code, result = self.check()
        self.assertEqual((code, self.status(result)["I-7"]), (0, "pass"), result["checks"])

    def test_a_lock_of_another_id_that_cannot_be_read_is_unknown(self):
        self.accept()
        self.lock(ID)
        self.implement()
        (self.locks / "OTHER-1.json").write_text("{")
        code, result = self.check()
        self.assertEqual((code, self.status(result)["I-7"]), (2, "unknown"), result["checks"])

    def test_lock_refuses_what_it_cannot_lock(self):
        self.accept(GOOD.replace('type = "bugfix"', 'type = "hotfix"'))
        self.assertEqual(self.lock(ID)[0], 1)
        self.repo.change({FILE: GOOD})                     # the test file is missing
        self.assertIn("not at", self.lock(ID)[1])
        self.assertIn("is not an acceptance id", self.lock("../x")[1])
        self.assertEqual(self.lock("--commit", "nope", ID)[0], 1)
        on_base = self.accept()
        self.assertIn("already", self.lock("--base", on_base, ID)[1])
        self.assertFalse(self.locks.exists())

    def test_a_second_lock_keeps_the_first_and_a_broken_lock_is_never_written_over(self):
        self.accept()
        self.assertEqual(self.lock(ID)[0], 0)
        self.assertEqual(self.lock(ID)[0], 0)
        self.implement()
        code, result = self.check()
        self.assertEqual((code, result["acceptance"]["lock_count"]), (0, 2))
        self.assertTrue(any("written 2 times" in n for n in result["notes"]), result["notes"])
        (self.locks / f"{ID}.json").write_text("{")
        self.assertEqual(self.lock(ID)[0], 1)
        self.assertEqual((self.locks / f"{ID}.json").read_text(), "{")
        self.assertEqual(self.status(self.check()[1])["I-7"], "fail")


    def test_a_bug_fix_test_that_fails_on_the_base_verifies_its_item(self):
        self.locked_and_implemented()
        self.found("pass", "killed")
        code, result = self.check()
        self.assertEqual((code, self.status(result)["A-1"]), (0, "pass"), result["checks"])
        self.assertEqual([(i["n"], i["status"]) for i in result["items"]], [(1, "verified"), (2, "needs-human")])
        self.assertEqual([p["evidence"] for p in result["needs_person"]], ["item 2"])

    def test_a_bug_fix_test_that_passes_on_the_base_fails(self):
        self.locked_and_implemented()
        self.found("pass", "survived")
        code, result = self.check()
        self.assertEqual((code, self.status(result)["A-1"]), (1, "fail"))
        self.assertEqual(result["checks"][-1]["evidence"], ["item 1: failed (passes-on-base)"])

    def test_an_acceptance_test_failing_on_the_head_fails_its_item(self):
        self.locked_and_implemented()
        self.found("fail", "killed")
        self.assertEqual(self.check()[1]["items"][0]["reason"], "test-failed")

    def test_a_refactor_test_must_pass_on_the_base(self):
        self.locked_and_implemented(GOOD.replace('type = "bugfix"', 'type = "refactor"'))
        self.found("pass", "survived")
        self.assertEqual(self.status(self.check()[1])["A-1"], "pass")
        self.found("pass", "killed")
        self.assertEqual(self.check()[1]["items"][0]["reason"], "behaviour-changed")

    def test_results_of_another_base_or_head_are_not_used(self):
        self.locked_and_implemented()
        self.found("fail", "survived", base=self.repo.base[:7] + "0" * 33)
        code, result = self.check()
        self.assertEqual((code, result["items"][0]["reason"]), (0, "jverify-tests-not-run"), result["notes"])
        self.assertTrue(any("of another base" in n for n in result["notes"]))
        self.found("fail", "survived", skill_head="0" * 40)
        self.assertEqual(self.check()[1]["items"][0]["status"], "needs-human")

    def test_without_the_mutation_result_a_passing_test_goes_to_a_person(self):
        self.locked_and_implemented()
        self.found("pass")
        code, result = self.check()
        self.assertEqual((code, result["items"][0]["reason"]), (0, "jverify-mutation-not-run"))


    def test_an_open_objection_makes_its_item_disputed(self):
        self.locked_and_implemented()
        self.found("pass", "killed")
        self.assertEqual(self.object(ID, "1", "the  test expects\nthe newest entry")[0], 0)
        code, result = self.check()
        self.assertEqual((code, self.status(result)["A-1"]), (2, "unknown"), result["checks"])
        self.assertEqual((result["items"][0]["status"], result["items"][0]["reason"]),
                         ("disputed", "the test expects the newest entry"))
        self.assertIn(("item 1", "objection: the test expects the newest entry"),
                      [(p["evidence"], p["why"]) for p in result["needs_person"]])

    def test_an_objection_is_closed_only_by_a_locked_decision(self):
        self.locked_and_implemented()
        self.found("pass", "killed")
        self.assertEqual(self.object(ID, "1", "wrong")[0], 0)
        code, text = self.object("--close", ID, "1")
        self.assertEqual(code, 1)
        self.assertIn("records no decision", text)
        decision = '[[objections]]\nitem = 1\nby = "test-side"\ndecision = "The test is right."\ndate = 2026-12-10\n'
        self.decide(GOOD + decision)
        code, text = self.object("--close", ID, "1")
        self.assertEqual(code, 1)                         # the decision is not locked yet
        self.assertIn("does not match", text)
        self.assertEqual(self.lock(ID)[0], 0)
        code, text = self.object("--close", ID, "1")
        self.assertEqual(code, 0, text)
        self.assertIn("The test is right.", text)
        self.found("pass", "killed")
        code, result = self.check()
        self.assertEqual((code, result["items"][0]["status"]), (0, "verified"), result["checks"])
        self.assertIn("closed", self.object("--list", ID)[1])
        # a second objection to the same item needs a decision of its own
        self.assertEqual(self.object(ID, "1", "still wrong")[0], 0)
        self.assertEqual(self.object("--close", ID, "1")[0], 1)
        self.decide(GOOD + decision + decision.replace("is right", "was fixed"))
        self.lock(ID)
        code, text = self.object("--close", ID, "1")
        self.assertEqual(code, 0, text)
        self.assertIn("The test was fixed.", text)

    def test_objection_refuses_what_it_cannot_record(self):
        self.locked_and_implemented()
        for args in ((ID, "9", "no such item"), (ID, "1", "  "), ("NOPE-1", "1", "x"), ("../x", "1", "x")):
            self.assertEqual(self.object(*args)[0], 1, args)
        self.assertEqual(self.object(ID, "1", "x")[0], 0)
        self.assertEqual(self.object(ID, "1", "again")[0], 1)          # one open objection per item
        self.assertEqual(self.object("--close", ID, "2")[0], 1)        # none open for item 2
        for args in ((ID,), (ID, "1"), ("--close", ID, "1", "x"), ("--list", ID, "1"), (ID, "one", "x")):
            self.assertEqual(self.object(*args)[0], 3, args)

    def test_objections_that_cannot_be_read_are_unknown_and_never_written_over(self):
        self.locked_and_implemented()
        self.found("pass", "killed")
        self.objections.mkdir(parents=True)
        (self.objections / f"{ID}.json").write_text("{")
        code, result = self.check()
        self.assertEqual((code, self.status(result)["A-1"]), (2, "unknown"))
        self.assertEqual(self.object(ID, "1", "x")[0], 1)
        self.assertEqual((self.objections / f"{ID}.json").read_text(), "{")

    def test_an_objection_to_an_item_the_file_no_longer_has_is_unknown(self):
        self.locked_and_implemented()
        self.found("pass", "killed")
        self.assertEqual(self.object(ID, "2", "x")[0], 0)
        self.decide(GOOD.split("[[items]]\nn = 2")[0])     # the test side drops item 2
        self.lock(ID)
        self.found("pass", "killed")
        code, result = self.check()
        self.assertEqual((code, self.status(result)["A-1"]), (2, "unknown"), result["checks"])
        self.assertIn("item 2, which the acceptance file does not have", result["checks"][-1]["evidence"][0])


class Items(unittest.TestCase):
    """items.py without git: the state of one check and of an item."""

    def state(self, change_type, revert, counts="x", built=None, head="pass", ref=REF):
        row = {"test": ref, "revert": revert, "counts": counts,
               "built": (revert != "undecided") if built is None else built}
        facts = items.Facts({ref: head}, {ref: row}, [ref])
        return items.test_state(ref, facts, change_type)

    def test_the_base_result_by_change_type(self):
        want = {("bugfix", "killed"): "verified", ("bugfix", "survived"): "failed",
                ("bugfix", "undecided"): "needs-human", ("feature", "killed"): "verified",
                ("feature", "survived"): "unverified", ("feature", "undecided"): "verified",
                ("refactor", "killed"): "failed", ("refactor", "survived"): "verified",
                ("refactor", "undecided"): "needs-human", ("port", "survived"): "verified"}
        got = {k: self.state(*k)[0] for k in want}
        self.assertEqual(got, want)

    def test_a_feature_test_that_kills_new_mutants_alone_is_verified(self):
        self.assertEqual(self.state("feature", "survived", counts="bundle"), ("verified", "kills-new-mutants"))

    def test_a_test_that_built_on_the_base_without_a_result_goes_to_a_person(self):
        self.assertEqual(self.state("feature", "undecided", built=True), ("needs-human", "no-result-on-base"))

    def test_head_results(self):
        self.assertEqual(self.state("bugfix", "killed", head="skip"), ("unverified", "missing-or-skipped"))
        self.assertEqual(self.state("bugfix", "killed", head="unstable"), ("failed", "test-unstable"))
        fuzz = "internal/cache:FuzzAcceptance_Keys"
        self.assertEqual(self.state("bugfix", "killed", ref=fuzz), ("needs-human", "fuzzing-not-run"))
        facts = items.Facts({REF: "pass"}, {}, [])
        self.assertEqual(items.test_state(REF, facts, "bugfix"), ("unverified", "not-an-acceptance-test"))
        facts = items.Facts({REF: "pass"}, {}, [REF])
        self.assertEqual(items.test_state(REF, facts, "bugfix"), ("needs-human", "not-checked-on-base"))

    def test_an_open_objection_wins_over_the_checks_and_a_human_item(self):
        facts = items.Facts({REF: "fail"}, {}, [REF], disputed={1: "wrong test", 2: "not for a person"})
        got = items.states(good(), facts)
        self.assertEqual([(i["status"], i["reason"]) for i in got],
                         [("disputed", "wrong test"), ("disputed", "not for a person")])
        self.assertEqual(items.a1(got)[0], "unknown")

    def test_an_item_takes_its_worst_check(self):
        data = good()
        data["items"][0]["checks"].append({"cmd": "go run ./cmd/x", "expect_exit": 0})
        data["items"].append({"n": 3, "criterion": "c", "kind": "behaviour", "checks": []})
        facts = items.Facts({REF: "pass"}, {REF: {"test": REF, "revert": "killed"}}, [REF])
        got = items.states(data, facts)
        self.assertEqual([(i["status"], i["reason"]) for i in got],
                         [("needs-human", "cmd-not-run"), ("needs-human", "Wording."), ("unverified", "no-checks")])
        self.assertEqual(items.a1(got)[0], "unknown")
        self.assertEqual(items.a1([])[0], "pass")

    def test_test_ids_reads_test_and_fuzz_functions_only(self):
        code = ("package cache\n\nfunc TestA(t *testing.T) {}\nfunc FuzzB(f *testing.F) {}\n"
                "func helper() {}\nfunc (s *S) TestMethod() {}\n")
        self.assertEqual(items.test_ids({"a/x_test.go": code, "y_test.go": code, "a/x.go": code}),
                         {"a:TestA": "a/x_test.go", "a:FuzzB": "a/x_test.go",
                          ".:TestA": "y_test.go", ".:FuzzB": "y_test.go"})


class Parts(unittest.TestCase):
    def test_usage_errors_exit_3(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(acceptance.main(["--nope"]), 3)
            self.assertEqual(lock_mod.main([]), 3)

    def test_good_is_not_changed_by_the_tests(self):
        self.assertEqual(copy.deepcopy(good()), tomllib.loads(GOOD))


if __name__ == "__main__":
    unittest.main()
