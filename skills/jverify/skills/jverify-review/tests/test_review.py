"""jverify-review on the sessiond fixture with the real go, and a jreview run folder written
by the test (the script reads one; it never reviews). Needs go on PATH: without it the real
runs fail, never skip."""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import sys
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
TESTKIT = SKILL.parents[1] / "testkit"
sys.path.insert(0, str(SKILL / "scripts"))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


review = load("review", SKILL / "scripts" / "review.py")
repo_mod = load("repo", TESTKIT / "repo.py")
CACHE = "internal/cache/cache.go"
# Evicts the newest entry instead of the oldest.
NEWEST = ("oldest := c.order[0]\n\t\t\tc.order = c.order[1:]",
          "oldest := c.order[len(c.order)-1]\n\t\t\tc.order = c.order[:len(c.order)-1]")


def test_code(body, name="TestRepro", package="cache"):
    return f'package {package}\n\nimport "testing"\n\nfunc {name}(t *testing.T) {{\n{body}}}\n'


EVICTS_OLDEST = test_code('\tc := New(2)\n\tc.Put("a", "1")\n\tc.Put("b", "2")\n\tc.Put("c", "3")\n'
                          '\tif _, ok := c.Get("a"); ok {\n\t\tt.Fatal("the oldest entry was kept")\n\t}\n')


def repro(code=EVICTS_OLDEST, file="internal/cache/repro_test.go", test="internal/cache:TestRepro"):
    return {"kind": "test", "file": file, "test": test, "expect": "fail", "code": code}


def finding(fid, rep=None, **kw):
    return {"id": fid, "path": CACHE, "line": 19, "severity": "high", "claim": f"claim of {fid}",
            "repro": rep, **kw}


class Real(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if shutil.which("go") is None:
            raise AssertionError("go is not on PATH")
        cls.repo = repo_mod.Repo(repo_mod.ClassCleanup(cls))

    def change(self, files=None):
        cache = self.repo.read(CACHE)
        sha = self.repo.change(files or {CACHE: cache.replace(*NEWEST)})
        self.head = sha
        self.base = self.repo.git("merge-base", "origin/main", sha)

    def jreview(self, found, status="complete", name="20261207T000000Z-x", head=None, extra=None):
        """A jreview run folder in <repo>/.jreview/ as jreview-verify leaves it."""
        run = Path(self.repo.path, ".jreview", name)
        (run / "packet").mkdir(parents=True)
        self.addCleanup(shutil.rmtree, run, True)
        (run / "packet" / "meta.txt").write_text(f"base: origin/main\nmerge base: {self.base}\nhead: {head or self.head}\n")
        (run / "report.md").write_text(f"status: {status}\nhead: {self.head}\n")
        if found is not None:
            (run / "findings.json").write_text(json.dumps({"schema": 1, "reviewer": {"label": "jreview"},
                                                           "findings": found}))
        for fid, data in (extra or {}).items():
            (run / "repros").mkdir(exist_ok=True)
            (run / "repros" / f"{fid}.json").write_text(json.dumps(data))
        exclude = Path(self.repo.git("rev-parse", "--absolute-git-dir"), "info", "exclude")
        if ".jreview/" not in exclude.read_text():
            exclude.write_text(exclude.read_text() + "\n.jreview/\n")
        return run

    def run_it(self, *extra):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = review.main(["--repo", self.repo.path, "--base", "origin/main", "--out", str(self.repo.out), *extra])
        path = self.repo.out / "result.json"
        result = json.loads(path.read_text()) if code != 3 else None
        if path.exists():
            path.unlink()
        return code, result, out.getvalue()

    def check(self, result, cid):
        return next(c for c in result["checks"] if c["id"] == cid)

    def rows(self, result):
        return {r["id"]: r["status"] for r in result["findings"]}

    def test_a_finding_whose_repro_fails_on_the_head_only_fails(self):
        self.change()
        self.jreview([finding("F1", repro())])
        code, result, text = self.run_it()
        self.assertEqual((code, self.check(result, "R-0")["status"], self.check(result, "R-1")["status"]),
                         (1, "pass", "fail"), result["checks"])
        self.assertEqual(self.check(result, "R-1")["evidence"], [f"F1 high {CACHE}:19 claim of F1"])
        self.assertEqual(result["needs_person"], [])
        self.assertEqual(self.repo.git("status", "--porcelain"), "")       # the repro is not left in the repo

    def test_findings_it_cannot_show_go_to_a_person(self):
        self.change()
        always = test_code('\tt.Fatal("fails everywhere")\n', name="TestBase")
        passes = test_code("\t_ = New(1)\n", name="TestPasses")
        broken = test_code("\tundefinedName()\n", name="TestBroken")
        marker = Path(self.repo.path, "cmd-ran")
        self.jreview([
            finding("F1", repro(always, "internal/cache/base_test.go", "internal/cache:TestBase")),
            finding("F2", repro(passes, "internal/cache/passes_test.go", "internal/cache:TestPasses")),
            finding("F3", repro(broken, "internal/cache/broken_test.go", "internal/cache:TestBroken")),
            finding("F4"),
            finding("F5", {"kind": "cmd", "cmd": f"touch {marker}", "expect_exit": 1}),
            finding("F6", repro(file="../x_test.go", test="..:TestRepro")),
            finding("F7", repro(file="internal/cache/cache_test.go")),      # the head has it
            finding("F8", repro(test="internal/audit:TestRepro")),
        ])
        code, result, _ = self.run_it()
        self.assertEqual((code, self.check(result, "R-1")["status"]), (0, "pass"), result["checks"])
        self.assertEqual(self.rows(result), {"F1": "on-base-too", "F2": "not-reproduced", "F3": "broken",
                                             "F4": "no-repro", "F5": "not-run", "F6": "not-run",
                                             "F7": "broken", "F8": "not-run"})
        self.assertEqual(sorted(p["evidence"].split()[0] for p in result["needs_person"]),
                         ["F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8"])
        self.assertFalse(marker.exists())

    def test_a_repro_file_in_the_run_folder_is_used(self):
        self.change()
        self.jreview([finding("F1")], extra={"F1": repro()})
        code, result, _ = self.run_it()
        self.assertEqual((code, self.rows(result)), (1, {"F1": "reproduced"}))

    def test_a_package_the_base_does_not_have_reproduces(self):
        code_file = "internal/stack/stack.go"
        self.change({code_file: "package stack\n\n// Top is wrong.\nfunc Top(s []int) int { return s[0] }\n"})
        rep = repro(test_code("\tif Top([]int{1, 2}) != 2 {\n\t\tt.Fatal(\"top\")\n\t}\n", package="stack"),
                    "internal/stack/repro_test.go", "internal/stack:TestRepro")
        self.jreview([finding("F1", rep, path=code_file, line=4)])
        code, result, _ = self.run_it()
        self.assertEqual((code, self.rows(result)), (1, {"F1": "reproduced"}), result["checks"])

    def test_no_run_another_head_or_a_bad_findings_file_is_unknown(self):
        self.change()
        code, result, _ = self.run_it()
        self.assertEqual((code, result["checks"][0]["id"]), (2, "R-0"))
        self.assertIn("run /jreview first", result["checks"][0]["why"])
        other = self.jreview([], head="0" * 40, name="20261207T000001Z-y")
        self.assertEqual(self.run_it()[0], 2)
        code, result, _ = self.run_it("--run", str(other))
        self.assertEqual(code, 2)
        self.assertIn("is not a jreview run of head", result["checks"][0]["why"])
        for bad in ({"schema": 2, "findings": []}, {"schema": 1, "findings": [{"id": "F1"}]},
                    {"schema": 1, "findings": [finding("F1"), finding("F1")]}):
            with self.subTest(bad=bad):
                run = self.jreview(None, name="20261207T000002Z-z")
                (run / "findings.json").write_text(json.dumps(bad))
                code, result, _ = self.run_it()
                self.assertEqual(code, 2)
                self.assertIn("not valid", result["checks"][0]["why"])
                shutil.rmtree(run)
        run = self.jreview(None, status="failed", name="20261207T000003Z-w")
        code, result, _ = self.run_it()
        self.assertEqual(code, 2)
        self.assertIn("no findings.json (status failed)", result["checks"][0]["why"])

    def test_the_newest_run_counts_and_an_unfinished_one_is_unknown(self):
        self.change()
        self.jreview([finding("F1", repro())], name="20261207T000000Z-old")
        self.jreview([], status="incomplete", name="20261207T000009Z-new")
        code, result, _ = self.run_it()
        self.assertEqual((code, self.check(result, "R-0")["status"], self.check(result, "R-1")["status"]),
                         (2, "unknown", "pass"))
        self.assertTrue(result["run"].endswith("20261207T000009Z-new"))

    def test_a_newer_run_of_another_head_is_passed_over(self):
        self.change()
        self.jreview([finding("F1", repro())], name="20261207T000000Z-mine")
        self.jreview([], head="1" * 40, name="20261207T000009Z-other")
        code, result, _ = self.run_it()
        self.assertEqual(code, 1)
        self.assertTrue(result["run"].endswith("20261207T000000Z-mine"))

    def test_an_unfinished_run_with_a_reproduced_finding_still_fails(self):
        self.change()
        self.jreview([finding("F1", repro())], status="incomplete")
        self.assertEqual(self.run_it()[0], 1)

    def test_a_repro_that_runs_past_the_timeout_is_unknown_not_reproduced(self):
        self.change()
        slow = ('package cache\n\nimport (\n\t"testing"\n\t"time"\n)\n\nfunc TestSlow(t *testing.T) {\n'
                '\ttime.Sleep(20 * time.Second)\n}\n')
        self.jreview([finding("F1", repro(slow, "internal/cache/slow_test.go", "internal/cache:TestSlow"))])
        code, result, _ = self.run_it("--timeout", "2")
        self.assertEqual((code, self.check(result, "R-1")["status"], self.rows(result)), (2, "unknown", {"F1": "error"}))
        self.assertEqual([p["evidence"].split()[0] for p in result["needs_person"]], ["F1"])

    def test_a_finding_that_could_not_run_is_named_next_to_a_reproduced_one(self):
        self.change()
        slow = ('package cache\n\nimport (\n\t"testing"\n\t"time"\n)\n\nfunc TestSlow(t *testing.T) {\n'
                '\ttime.Sleep(20 * time.Second)\n}\n')
        self.jreview([finding("F1", repro()),
                      finding("F2", repro(slow, "internal/cache/slow_test.go", "internal/cache:TestSlow"))])
        code, result, _ = self.run_it("--timeout", "2")
        self.assertEqual((code, self.rows(result)), (1, {"F1": "reproduced", "F2": "error"}))
        self.assertEqual([p["evidence"].split()[0] for p in result["needs_person"]], ["F2"])

    def test_a_base_that_does_not_build_without_the_repro_is_unknown(self):
        cache = self.repo.read(CACHE)
        parent = self.repo.change({CACHE: cache.replace(*NEWEST) + "\nfunc broken() { undefinedName() }\n"})
        self.repo.git("push", "-q", "-f", "origin", "HEAD:main")
        self.repo.git("fetch", "-q", "origin")
        self.addCleanup(self.restore_base)
        self.head = self.repo.change({CACHE: cache.replace(*NEWEST)}, parent=parent)
        self.base = parent
        self.jreview([finding("F1", repro())])
        code, result, _ = self.run_it()
        self.assertEqual((code, self.check(result, "R-1")["status"], self.rows(result)),
                         (2, "unknown", {"F1": "base-error"}), result["checks"])
        self.assertEqual([p["evidence"].split()[0] for p in result["needs_person"]], ["F1"])

    def test_a_repro_file_the_base_already_has_cannot_be_compared(self):
        # The change deletes cache_test.go; a repro of that name runs on the head only.
        self.change({CACHE: self.repo.read(CACHE).replace(*NEWEST), "internal/cache/cache_test.go": None})
        self.jreview([finding("F1", repro(file="internal/cache/cache_test.go"))])
        code, result, _ = self.run_it()
        self.assertEqual((code, self.rows(result)), (2, {"F1": "base-error"}), result["checks"])

    def test_a_repro_folder_that_is_a_link_in_the_head_is_not_used(self):
        self.change()
        link = Path(self.repo.path, "internal", "link")
        link.symlink_to("cache")
        self.repo.git("add", "-A")
        self.repo.git("commit", "-q", "-m", "link")
        self.head = self.repo.git("rev-parse", "HEAD")
        self.jreview([finding("F1", repro(file="internal/link/repro_test.go", test="internal/link:TestRepro"))])
        code, result, _ = self.run_it()
        self.assertEqual((code, self.rows(result)), (0, {"F1": "broken"}))

    def test_text_that_is_not_utf_8_is_not_valid_and_leaves_a_whole_result(self):
        self.change()
        run = self.jreview([])
        (run / "findings.json").write_text('{"schema": 1, "findings": [{"id": "F1", "path": "a.go", "line": 1, '
                                           '"severity": "high", "claim": "x\\ud800", "repro": null}]}')
        code, result, _ = self.run_it()
        self.assertEqual(code, 2)
        self.assertIn("not valid", result["checks"][0]["why"])
        (run / "findings.json").write_text(json.dumps({"schema": 1, "findings": [
            finding("F1", repro(code="package cache\n// \ud800\n"))]}, ensure_ascii=True))
        code, result, _ = self.run_it()
        self.assertEqual((code, self.rows(result)), (0, {"F1": "not-run"}))

    def restore_base(self):
        self.repo.git("push", "-q", "-f", "origin", f"{self.repo.base}:main")
        self.repo.git("fetch", "-q", "origin")

    def test_no_finding_passes(self):
        self.change()
        self.jreview([])
        code, result, _ = self.run_it()
        self.assertEqual((code, result["status"], result["needs_person"]), (0, "pass", []))


class Parts(unittest.TestCase):
    def test_repro_paths_must_be_plain(self):
        for path in ("/abs_test.go", "a/../b_test.go", ".git/x_test.go", ".jreview/x_test.go", "a\\b_test.go", "a//b_test.go"):
            self.assertFalse(review.plain(path), path)
        self.assertTrue(review.plain("internal/cache/repro_test.go"))

    def test_usage_errors_exit_3(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(review.main(["--nope"]), 3)
            self.assertEqual(review.main(["--timeout", "0"]), 3)


if __name__ == "__main__":
    unittest.main()
