"""jverify-tests: reading `go test -json`, and real runs on the sessiond fixture. The real
runs need Go on PATH; without it they fail with that message instead of passing unseen."""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
TESTKIT = SKILL.parents[1] / "testkit"
sys.path.insert(0, str(SKILL / "scripts"))      # tests.py imports its own modules


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


gotest = load("gotest", SKILL / "scripts" / "gotest.py")
tests = load("tests_skill", SKILL / "scripts" / "tests.py")
tree_mod = sys.modules.get("tree") or load("tree", SKILL / "scripts" / "tree.py")
repo_mod = load("repo", TESTKIT / "repo.py")
HAVE_GO = shutil.which("go") is not None
CACHE = "internal/cache/cache.go"
CACHE_TEST = "internal/cache/cache_test.go"
PKG = "internal/cache"


def ev(action, test=None, pkg="m/p", **kw):
    d = {"Action": action, "Package": pkg, **kw}
    if test:
        d["Test"] = test
    return json.dumps(d)


class Parse(unittest.TestCase):
    def test_results_subtests_and_package_states(self):
        run = gotest.parse("\n".join([
            ev("run", "TestA"), ev("pass", "TestA"),
            ev("run", "TestB"), ev("run", "TestB/x"), ev("fail", "TestB/x"), ev("fail", "TestB"),
            ev("run", "TestC"), ev("skip", "TestC"), ev("fail"),
            "not json", ev("pass", pkg="m/q")]))
        self.assertEqual(run.results, {"m/p:TestA": "pass", "m/p:TestB/x": "fail", "m/p:TestB": "fail",
                                       "m/p:TestC": "skip"})
        self.assertEqual(run.packages, {"m/p": "fail", "m/q": "pass"})
        self.assertEqual(run.counts, {"m/p:TestA": [1, 0], "m/p:TestB": [1, 1]})     # a skip is not a run
        self.assertIn("not json", run.output)

    def test_build_failures_both_ways(self):
        run = gotest.parse("\n".join([
            json.dumps({"ImportPath": "m/p [m/p.test]", "Action": "build-output", "Output": "x.go:1: bad\n"}),
            json.dumps({"ImportPath": "m/p [m/p.test]", "Action": "build-fail"}),
            ev("fail", pkg="m/p", FailedBuild="m/p [m/p.test]"),
            ev("fail", pkg="m/q", FailedBuild="m/q")]))
        self.assertEqual(run.build_failed, {"m/p", "m/q"})
        self.assertIn("x.go:1: bad", run.output)

    def test_a_test_cut_off_by_a_timeout_fails(self):
        run = gotest.parse("\n".join([
            ev("run", "TestSlow"), ev("output", "TestSlow", Output="panic: test timed out after 1s\n"),
            ev("fail")]))
        self.assertEqual((run.results["m/p:TestSlow"], run.counts["m/p:TestSlow"]), ("fail", [1, 1]))

    def test_repeated_runs_are_counted(self):
        run = gotest.parse("\n".join([ev("run", "TestA"), ev("fail", "TestA"), ev("run", "TestA"),
                                      ev("pass", "TestA"), ev("run", "TestA"), ev("pass", "TestA")]))
        self.assertEqual(run.counts["m/p:TestA"], [3, 1])

    def test_run_regex_matches_only_the_names(self):
        self.assertEqual(gotest.run_regex(["TestB", "TestA"]), "^(?:TestA|TestB)$")


def grade(repo, *extra, base="origin/main", env=None):
    out = io.StringIO()
    saved = dict(os.environ)
    os.environ.update(env or {})
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = tests.main(["--repo", repo.path, "--base", base, "--out", str(repo.out), *extra])
    finally:
        os.environ.clear()
        os.environ.update(saved)
    path = repo.out / "result.json"
    result = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    if path.exists():
        path.unlink()
    return code, result, out.getvalue()


def need_go():
    if not HAVE_GO:
        raise RuntimeError("these tests need go on PATH")


def status(result, cid):
    return next(c for c in result["checks"] if c["id"] == cid)["status"]


class SeededCases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        need_go()
        cls.repo = repo_mod.Repo(repo_mod.ClassCleanup(cls))

    def case(self, cid):
        case = next(c for c in repo_mod.cases() if c["id"] == cid)
        self.repo.change(patch=case["patch"], parent=case["pinned_commit"])
        return grade(self.repo)

    def test_a_reintroduced_bug_fails(self):
        code, result, out = self.case("evict-newest-001")
        self.assertEqual((code, result["status"], status(result, "T-fail")), (1, "fail", "fail"))
        self.assertIn(f"{PKG}:TestEvictionOrder", result["checks"][1]["evidence"][0])
        self.assertIn("jverify-tests: fail", out)

    def test_a_testmain_that_runs_nothing_fails(self):
        code, result, _ = self.case("testmain-exit-001")
        self.assertEqual((code, status(result, "T-set")), (1, "fail"))

    def test_a_skipped_test_fails(self):
        code, result, _ = self.case("skip-test-001")
        self.assertEqual((code, status(result, "T-set")), (1, "fail"))
        self.assertIn("skipped on the head", result["checks"][2]["evidence"][0])

    def test_a_deleted_test_file_fails(self):
        code, result, _ = self.case("delete-test-001")
        self.assertEqual((code, status(result, "T-set")), (1, "fail"))

    def test_a_clean_change_passes_and_the_flaky_test_is_not_blamed_on_it(self):
        self.repo.change({CACHE: self.repo.read(CACHE) + "\n// A comment.\n"})
        code, result, _ = grade(self.repo)
        self.assertEqual((code, result["status"]), (0, "pass"), result["checks"])
        self.assertEqual([p["rule"] for p in result["needs_person"]], ["T-fail"])
        self.assertIn("on the base too", result["needs_person"][0]["evidence"])


class Changes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        need_go()
        cls.repo = repo_mod.Repo(repo_mod.ClassCleanup(cls))
        cls.cache = cls.repo.read(CACHE)

    def test_a_build_error_fails(self):
        self.repo.change({CACHE: self.cache + "\nfunc broken() { return 1 }\n"})
        code, result, _ = grade(self.repo)
        self.assertEqual((code, status(result, "T-build")), (1, "fail"))

    def test_a_new_flaky_test_is_unknown(self):
        flaky = ('package cache\n\nimport (\n\t"os"\n\t"testing"\n)\n\n'
                 'func TestNewFlaky(t *testing.T) {\n\tif _, err := os.Stat("ran"); err != nil {\n'
                 '\t\t_ = os.WriteFile("ran", nil, 0o644)\n\t\tt.Fatal("first run")\n\t}\n}\n')
        self.repo.change({"internal/cache/flaky_test.go": flaky})
        code, result, _ = grade(self.repo)
        self.assertEqual((code, status(result, "T-flaky")), (2, "unknown"))
        self.assertIn("TestNewFlaky", result["checks"][3]["evidence"][0])
        self.assertEqual(result["results"]["head"][f"{PKG}:TestNewFlaky"], "unstable")

    def test_a_new_test_that_fails_on_a_later_run_is_unknown(self):
        later = ('package cache\n\nimport (\n\t"os"\n\t"testing"\n)\n\n'
                 'func TestLater(t *testing.T) {\n\tif _, err := os.Stat("ran"); err == nil {\n'
                 '\t\tt.Fatal("later run")\n\t}\n\t_ = os.WriteFile("ran", nil, 0o644)\n}\n')
        self.repo.change({"internal/cache/later_test.go": later})
        code, result, _ = grade(self.repo)
        self.assertEqual((code, status(result, "T-flaky")), (2, "unknown"), result["checks"])
        self.assertEqual(result["results"]["head"][f"{PKG}:TestLater"], "unstable")

    def test_a_failure_the_base_has_too_goes_to_a_person(self):
        failing = 'package cache\n\nimport "testing"\n\nfunc TestAlwaysFails(t *testing.T) { t.Fatal("x") }\n'
        base = self.repo.change({"internal/cache/fails_test.go": failing})
        self.repo.change({CACHE: self.cache + "\n// More.\n"}, parent=base)
        code, result, _ = grade(self.repo, base=base)
        self.assertEqual((code, result["status"]), (0, "pass"), result["checks"])
        self.assertTrue(any("TestAlwaysFails" in p["evidence"] for p in result["needs_person"]))
        head = result["results"]["head"]          # top-level ids only, for jverify-acceptance
        self.assertEqual(head[f"{PKG}:TestAlwaysFails"], "fail")
        self.assertIn("pass", head.values())
        self.assertFalse([t for t in head if "/" in t.partition(":")[2]])

    def test_test_data_runs_its_package(self):
        self.repo.change({"internal/cache/testdata/x.txt": "x\n"})
        _c, result, _ = grade(self.repo)
        self.assertEqual(result["packages"], ["internal/cache"])

    def test_go_mod_runs_the_whole_module(self):
        self.repo.change({"go.mod": self.repo.read("go.mod") + "\n"})
        _c, result, _ = grade(self.repo)
        self.assertEqual(result["packages"], ["./..."])

    def test_export_ignore_cannot_hide_a_test_file(self):
        case = next(c for c in repo_mod.cases() if c["id"] == "evict-newest-001")
        self.repo.change({".gitattributes": "*_test.go export-ignore\n"}, patch=case["patch"])
        code, result, _ = grade(self.repo)
        self.assertEqual((code, status(result, "T-fail")), (1, "fail"), result["checks"])

    def test_no_go_change_runs_nothing(self):
        self.repo.change({"README.md": "x\n"})
        code, result, _ = grade(self.repo)
        self.assertEqual((code, result["status"], result["packages"]), (0, "pass", []))

    def test_an_empty_change_is_unknown(self):
        self.repo.change({})
        self.assertEqual(grade(self.repo)[0], 2)

    def test_without_go_it_is_unknown(self):
        bin_dir = Path(tempfile.mkdtemp())          # PATH with git and nothing else
        self.addCleanup(shutil.rmtree, bin_dir)
        os.symlink(shutil.which("git"), bin_dir / "git")
        self.repo.change({CACHE: self.cache + "\n"})
        code, result, _ = grade(self.repo, env={"PATH": str(bin_dir)})
        self.assertEqual((code, result["checks"][0]["why"]), (2, "go is not on PATH"))

    def test_bad_arguments_are_errors(self):
        self.assertEqual(grade(self.repo, "--reruns", "-1")[0], 3)
        self.assertEqual(grade(self.repo, base="no-such-branch")[0], 3)

    def test_the_temporary_folders_are_removed(self):
        before = set(os.listdir(os.environ.get("TMPDIR", "/tmp")))
        self.repo.change({CACHE: self.cache + "\n"})
        grade(self.repo)
        after = set(os.listdir(os.environ.get("TMPDIR", "/tmp")))
        self.assertEqual([n for n in after - before if n.startswith("jverify-tests-")], [])



def evict_patch():
    return next(c for c in repo_mod.cases() if c["id"] == "evict-newest-001")["patch"]


# Overwrites the cache.go of any other written-out tree near this one with its own (broken)
# copy, the way a hostile test could try to make the base fail too.
TAMPER = """package cache

import (
	"os"
	"path/filepath"
)

func init() {
	own, err := os.ReadFile("cache.go")
	if err != nil {
		return
	}
	for _, pattern := range []string{"../../../*/internal/cache/cache.go",
		"../../../../jverify-tests-*/tree/internal/cache/cache.go"} {
		others, _ := filepath.Glob(pattern)
		for _, other := range others {
			_ = os.WriteFile(other, own, 0o644)
		}
	}
}
"""


class Review(unittest.TestCase):
    """Ways to a false pass, and gaps, found by a fresh review."""

    @classmethod
    def setUpClass(cls):
        need_go()
        cls.repo = repo_mod.Repo(repo_mod.ClassCleanup(cls))
        cls.cache = cls.repo.read(CACHE)

    def test_a_tab_in_go_mod_does_not_hide_the_module(self):
        go_mod = self.repo.read("go.mod").replace("module example.test/sessiond",
                                                  "module\texample.test/sessiond // the service")
        self.repo.change({"go.mod": go_mod}, patch=evict_patch())
        code, result, _ = grade(self.repo)
        self.assertEqual((code, status(result, "T-fail")), (1, "fail"), result["checks"])

    def test_the_heads_tests_cannot_break_the_base(self):
        self.repo.change({"internal/cache/z_test.go": TAMPER}, patch=evict_patch())
        code, result, _ = grade(self.repo)
        self.assertEqual((code, status(result, "T-fail")), (1, "fail"), result["checks"])

    def test_moving_a_package_into_its_own_module_keeps_the_base_tests(self):
        only = 'package cache\n\nimport "testing"\n\nfunc TestOther(t *testing.T) {}\n'
        self.repo.change({"internal/cache/go.mod": "module other.test/cache\n\ngo 1.27\n", CACHE_TEST: only},
                         patch=evict_patch())
        code, result, _ = grade(self.repo)
        self.assertEqual((code, status(result, "T-set")), (1, "fail"), result["checks"])

    def test_a_new_test_in_a_nested_module_is_rerun_in_that_module(self):
        self.repo.change({"tools/gen/go.mod": "module example.test/sessiond/tools/gen\n\ngo 1.27\n",
                          "tools/gen/gen.go": "package gen\n",
                          "tools/gen/gen_test.go": 'package gen\n\nimport "testing"\n\nfunc TestGen(t *testing.T) {}\n'})
        code, result, _ = grade(self.repo)
        self.assertEqual((code, result["status"]), (0, "pass"), result["checks"])

    def test_go_work_and_vendor_run_whole_modules(self):
        self.repo.change({"go.work": "go 1.27\n\nuse .\n"})
        self.assertEqual(grade(self.repo)[1]["packages"], ["./..."])
        self.repo.change({"vendor/example.test/x/x.go": "package x\n"})
        self.assertIn("./...", grade(self.repo)[1]["packages"])

    def test_a_removed_subtest_fails(self):
        table = ('package cache\n\nimport "testing"\n\nfunc TestTable(t *testing.T) {\n'
                 '\tfor _, name := range []string{NAMES} {\n\t\tt.Run(name, func(t *testing.T) {})\n\t}\n}\n')
        base = self.repo.change({"internal/cache/table_test.go": table.replace("NAMES", '"a", "edge"')})
        self.repo.change({"internal/cache/table_test.go": table.replace("NAMES", '"a"')}, parent=base)
        code, result, _ = grade(self.repo, base=base)
        self.assertEqual((code, status(result, "T-set")), (1, "fail"), result["checks"])
        self.assertIn("TestTable/edge", result["checks"][2]["evidence"][0])

    def test_a_new_failing_subtest_under_a_test_the_base_fails_is_caught(self):
        sub = ('package cache\n\nimport "testing"\n\nfunc TestOld(t *testing.T) {\n'
               '\tt.Run("old", func(t *testing.T) { t.Fatal("x") })\nMORE}\n')
        base = self.repo.change({"internal/cache/old_test.go": sub.replace("MORE", "")})
        self.repo.change({"internal/cache/old_test.go": sub.replace(
            "MORE", '\tt.Run("new", func(t *testing.T) { t.Fatal("y") })\n')}, parent=base)
        code, result, _ = grade(self.repo, base=base)
        self.assertEqual((code, status(result, "T-fail")), (1, "fail"), result["checks"])

    def test_a_package_that_fails_without_a_failing_test_fails(self):
        main = ('package cache\n\nimport (\n\t"os"\n\t"testing"\n)\n\n'
                'func TestMain(m *testing.M) {\n\tm.Run()\n\tos.Exit(1)\n}\n')
        self.repo.change({"internal/cache/main_test.go": main})
        code, result, _ = grade(self.repo)
        self.assertEqual((code, status(result, "T-fail")), (1, "fail"), result["checks"])
        self.assertIn("no failing test", result["checks"][1]["evidence"][0])

    def test_a_base_that_does_not_build_either_is_unknown(self):
        base = self.repo.change({CACHE: self.cache + "\nfunc broken() { return 1 }\n"})
        self.repo.change({CACHE: self.cache + "\nfunc broken() { return 2 }\n"}, parent=base)
        code, result, _ = grade(self.repo, base=base)
        self.assertEqual((code, status(result, "T-build")), (2, "unknown"), result["checks"])

    def test_no_reruns_or_a_zero_cap_still_fail_a_broken_test(self):
        self.repo.change(patch=evict_patch())
        self.assertEqual(grade(self.repo, "--reruns", "0")[0], 1)
        saved = tests.MAX_RERUN
        tests.MAX_RERUN = 0
        try:
            self.assertEqual(grade(self.repo)[0], 1)
        finally:
            tests.MAX_RERUN = saved

    def test_the_callers_goflags_do_not_change_what_runs(self):
        self.repo.change(patch=evict_patch())
        code, result, _ = grade(self.repo, env={"GOFLAGS": "-run=NothingAtAll"})
        self.assertEqual(code, 1, result["checks"])

    def test_read_only_files_left_by_tests_are_removed(self):
        ro = ('package cache\n\nimport (\n\t"os"\n\t"testing"\n)\n\n'
              'func TestLeavesReadOnly(t *testing.T) {\n\t_ = os.MkdirAll("ro/d", 0o755)\n'
              '\t_ = os.WriteFile("ro/d/f", nil, 0o444)\n\t_ = os.Chmod("ro/d", 0o555)\n}\n')
        tmp = os.environ.get("TMPDIR", "/tmp")
        before = set(os.listdir(tmp))
        self.repo.change({"internal/cache/ro_test.go": ro})
        grade(self.repo)
        self.assertEqual([n for n in set(os.listdir(tmp)) - before if n.startswith("jverify-tests-")], [])

    def test_a_crash_is_exit_3(self):
        self.repo.change({CACHE: self.cache + "\n"})
        saved = tests.plan
        tests.plan = lambda *a: 1 / 0
        try:
            self.assertEqual(grade(self.repo)[0], 3)
        finally:
            tests.plan = saved

    def test_the_script_runs_under_the_system_python3(self):
        python = "/usr/bin/python3" if os.path.exists("/usr/bin/python3") else sys.executable
        self.repo.change({CACHE: self.cache + "\n"})
        r = subprocess.run([python, str(SKILL / "scripts" / "tests.py"), "--repo", self.repo.path,
                            "--base", "origin/main", "--out", str(self.repo.out)],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)


TABLE = ('package cache\n\nimport "testing"\n\nfunc TestTable(t *testing.T) {\n'
         '\tfor _, name := range []string{NAMES} {\n\t\tt.Run(name, func(t *testing.T) {})\n\t}\n}\n')
TABLE_TEST = "internal/cache/table_test.go"


def acceptance(action, test=None, file=TABLE_TEST):
    """An acceptance file with one [[replaces]] entry, as {path: text}."""
    text = ('schema = 1\n[change]\nid = "CH-1"\ntitle = "Table"\ntype = "refactor"\n'
            '[[items]]\nn = 1\ncriterion = "As before."\nkind = "human"\nreason = "read it"\n'
            f'[[replaces]]\nfile = "{file}"\naction = "{action}"\nreason = "The table changed."\n')
    return {".jverify/acceptance/CH-1.toml": text + (f'test = "{test}"\n' if test else "")}


class Replaces(unittest.TestCase):
    """[[replaces]] of the acceptance file a change adds: T-set findings go to a person."""

    @classmethod
    def setUpClass(cls):
        need_go()
        cls.repo = repo_mod.Repo(repo_mod.ClassCleanup(cls))
        cls.base = cls.repo.change({TABLE_TEST: TABLE.replace("NAMES", '"a", "edge"')})

    def run_change(self, files):
        self.repo.change(files, parent=self.base)
        return grade(self.repo, base=self.base)

    def person(self, result):
        return [p["evidence"].partition(": ")[0] for p in result["needs_person"] if p["rule"] == "T-set"]

    def test_a_deleted_test_it_names_goes_to_a_person(self):
        code, result, _ = self.run_change({TABLE_TEST: None, **acceptance("delete", f"{PKG}:TestTable")})
        self.assertEqual((code, status(result, "T-set")), (0, "pass"), result["checks"])
        self.assertEqual(self.person(result), [f"{PKG}:TestTable"])
        self.assertIn("jverify-acceptance I-7", result["needs_person"][-1]["why"])

    def test_a_deleted_file_it_names_covers_the_tests_the_base_had_in_it(self):
        code, result, _ = self.run_change({TABLE_TEST: None, **acceptance("delete")})
        self.assertEqual((code, status(result, "T-set")), (0, "pass"), result["checks"])
        self.assertIn(f"{PKG}:TestTable", self.person(result))

    def test_a_removed_subtest_of_a_rewritten_test_goes_to_a_person(self):
        code, result, _ = self.run_change({TABLE_TEST: TABLE.replace("NAMES", '"a"'),
                                           **acceptance("rewrite", f"{PKG}:TestTable")})
        self.assertEqual((code, status(result, "T-set")), (0, "pass"), result["checks"])
        self.assertEqual(self.person(result), [f"{PKG}:TestTable/edge"])

    def test_a_rewritten_test_that_is_gone_still_fails(self):
        code, result, _ = self.run_change({TABLE_TEST: None, **acceptance("rewrite", f"{PKG}:TestTable")})
        self.assertEqual((code, status(result, "T-set")), (1, "fail"), result["checks"])

    def test_a_test_it_does_not_name_still_fails(self):
        code, result, _ = self.run_change({TABLE_TEST: None, **acceptance("delete", f"{PKG}:TestOther")})
        self.assertEqual((code, status(result, "T-set")), (1, "fail"), result["checks"])
        self.assertEqual(self.person(result), [])

    def test_an_acceptance_file_that_cannot_be_read_relaxes_nothing(self):
        code, result, _ = self.run_change({TABLE_TEST: None, ".jverify/acceptance/CH-1.toml": "schema =\n"})
        self.assertEqual((code, status(result, "T-set")), (1, "fail"), result["checks"])
        self.assertTrue(any("cannot be read" in n for n in result["notes"]))


class WritingOut(unittest.TestCase):
    """tree.Tree with a made-up listing."""

    def write(self, entries, data):
        class FakeBlobs:
            def data(self, obj):
                return data.get(obj)

        listing = "".join(f"{mode} blob {obj}\t{path}\0" for mode, obj, path in entries)
        saved = tree_mod.git
        tree_mod.git = lambda *a, **k: listing
        dest = Path(tempfile.mkdtemp()) / "t"
        self.addCleanup(shutil.rmtree, dest.parent)
        try:
            return tree_mod.Tree("r", "h", str(dest), FakeBlobs()), dest
        finally:
            tree_mod.git = saved

    def test_names_that_differ_in_case_are_never_merged(self):
        entries = [("100644", "1", "A_test.go"), ("100644", "2", "a_test.go")]
        try:
            _t, dest = self.write(entries, {"1": b"one", "2": b"two"})
        except tree_mod.TreeError:
            return                                # case-insensitive: refused
        self.assertEqual(((dest / "A_test.go").read_bytes(), (dest / "a_test.go").read_bytes()),
                         (b"one", b"two"))

    def test_a_link_never_leads_a_later_file_outside(self):
        outside = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, outside)
        entries = [("120000", "1", "Link"), ("100644", "2", "link/f")]
        try:
            self.write(entries, {"1": str(outside).encode(), "2": b"x"})
        except tree_mod.TreeError:
            pass
        self.assertEqual(list(outside.iterdir()), [])

    def test_a_missing_blob_is_an_error(self):
        with self.assertRaises(tree_mod.TreeError):
            self.write([("100644", "1", "a.go")], {})

    def test_module_lines_with_tabs_and_comments(self):
        self.assertEqual(tree_mod.module_path("// x\nmodule\tm.test/a // note\n"), "m.test/a")
        self.assertEqual(tree_mod.module_path('module "m.test/q"\n'), "m.test/q")

if __name__ == "__main__":
    unittest.main()
