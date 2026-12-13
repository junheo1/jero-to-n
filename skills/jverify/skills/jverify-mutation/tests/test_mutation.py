"""jverify-mutation on the sessiond fixture with the real go and gremlins, and its parts.

The real runs need go and gremlins on PATH; without them they fail, never skip."""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
TESTKIT = SKILL.parents[1] / "testkit"
sys.path.insert(0, str(SKILL / "scripts"))      # mutation.py imports its own modules


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


mutation = load("mutation", SKILL / "scripts" / "mutation.py")
mutants = load("mutants", SKILL / "scripts" / "mutants.py")
repo_mod = load("repo", TESTKIT / "repo.py")
ClassCleanup, Repo, cases = repo_mod.ClassCleanup, repo_mod.Repo, repo_mod.cases
AUDIT = "internal/audit/audit.go"
AUDIT_TEST = "internal/audit/audit_test.go"
# The same behaviour, written in two lines: changed code with nothing new to test.
GREEN_AUDIT = "\terr := auth.Validate(tok, now)\n\treturn err == nil\n"
# Asserts what the code already did before the change.
CURRENT_BEHAVIOUR_TEST = '''
func TestRecordableAgain(t *testing.T) {
	now := time.Date(2026, 1, 2, 3, 4, 5, 0, time.UTC)
	if !Recordable(auth.NewToken("bob", now.Add(time.Minute)), now) {
		t.Fatal("valid token was refused")
	}
}
'''
LABEL = '''
// Label names the subject of tok in an audit line.
func Label(tok auth.Token) string {
	if tok.Subject == "" {
		return "anonymous"
	}
	return tok.Subject
}
'''
LABEL_TEST = '''
func TestLabel(t *testing.T) {
	now := time.Date(2026, 1, 2, 3, 4, 5, 0, time.UTC)
	if got := Label(auth.NewToken("", now)); got != "anonymous" {
		t.Fatalf("got %q", got)
	}
	if got := Label(auth.NewToken("alice", now)); got != "alice" {
		t.Fatalf("got %q", got)
	}
}
'''
WEIGHT = '''
// Weight caps n at 10.
func Weight(n int) int {
	if n > 10 {
		return 10
	}
	return n
}
'''
# Never calls Weight(10): the boundary mutant (n >= 10) lives.
WEIGHT_TEST = '''
func TestWeight(t *testing.T) {
	if Weight(3) != 3 || Weight(20) != 10 {
		t.Fatal("wrong weight")
	}
}
'''

# `&` has no default mutator; INVERT_BITWISE, which is off by default, mutates it.
MASK = "\n// Mask keeps the two low bits of n.\nfunc Mask(n int) int {\n\treturn n & 3\n}\n"
MASK_TEST = ("\nfunc TestMask(t *testing.T) {\n\tif Mask(5) != 1 || Mask(7) != 3 {\n"
             "\t\tt.Fatal(\"wrong mask\")\n\t}\n}\n")

# Calls Name and asserts nothing: its only mutant, s - "!", does not compile.
NAME = '\n// Name marks s.\nfunc Name(s string) string {\n\treturn s + "!"\n}\n'
NAME_TEST = '\nfunc TestName(t *testing.T) {\n\t_ = Name("a")\n}\n'
NOW = "\tnow := time.Date(2026, 1, 2, 3, 4, 5, 0, time.UTC)\n"
GO_HEAD = ('package audit\n\nimport (\n\t"os"\n\t"strings"\n\t"testing"\n\t"time"\n\n'
           '\t"example.test/sessiond/internal/auth"\n)\n\nvar _, _, _ = os.Stat, strings.TrimSpace, auth.NewToken\n')
# Reads what Recordable returns for a valid token from test data.
GOLDEN_TEST = GO_HEAD + ('\nfunc TestGolden(t *testing.T) {\n' + NOW +
    '\twant, _ := os.ReadFile("testdata/want.txt")\n'
    '\tgot := Recordable(auth.NewToken("bob", now.Add(time.Minute)), now)\n'
    '\tif strings.TrimSpace(string(want)) != map[bool]string{true: "true", false: "false"}[got] {\n'
    '\t\tt.Fatal("not as in testdata")\n\t}\n}\n')
# Fails once on the head, then passes in the same folder: it leaves a file behind.
MARKER_TEST = GO_HEAD + ('\nfunc TestMarker(t *testing.T) {\n' + NOW +
    '\tif Recordable(auth.NewToken("bob", now.Add(time.Minute)), now) {\n\t\treturn\n\t}\n'
    '\tif _, err := os.Stat("seen"); err == nil {\n\t\treturn\n\t}\n'
    '\t_ = os.WriteFile("seen", nil, 0o644)\n\tt.Fatal("changed")\n}\n')
ENV_TEST = ('package audit\n\nimport (\n\t"os"\n\t"testing"\n)\n\nfunc TestNoGitDir(t *testing.T) {\n'
            '\tif os.Getenv("GIT_DIR") != "" || os.Getenv("GIT_INDEX_FILE") != "" {\n\t\tt.Fatal("git of the caller")\n\t}\n}\n')
BOUNDARY_TEST = "\nfunc TestWeightBoundary(t *testing.T) {\n\tif Weight(10) != 10 || Weight(11) != 10 {\n\t\tt.Fatal(\"w\")\n\t}\n}\n"


def run(repo, *extra):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = mutation.main(["--repo", repo.path, "--base", "origin/main", "--out", str(repo.out), *extra])
    path = repo.out / "result.json"
    result = json.loads(path.read_text(encoding="utf-8")) if code != 3 else None
    if path.exists():
        path.unlink()
    return code, result, out.getvalue()


def status(result, cid):
    return next(c for c in result["checks"] if c["id"] == cid)["status"]


def people(result, rule):
    return [p for p in result["needs_person"] if p["rule"] == rule]


class Real(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for tool in ("go", "gremlins"):
            if shutil.which(tool) is None:
                raise AssertionError(f"{tool} is not on PATH; {mutants.INSTALL if tool == 'gremlins' else ''}")
        cls.repo = Repo(ClassCleanup(cls))

    def audit(self):
        return self.repo.read(AUDIT)

    def audit_test(self):
        return self.repo.read(AUDIT_TEST)

    def green(self):
        return self.audit().replace("\treturn auth.Validate(tok, now) == nil\n", GREEN_AUDIT)

    def test_t9_43a_behaviour_an_existing_test_pins_down_was_changed(self):
        flipped = self.audit().replace("== nil", "!= nil")
        test = self.audit_test().replace("if !Recordable(", "if Recordable(", 1)
        self.repo.change({AUDIT: flipped, AUDIT_TEST: test})
        code, result, _ = run(self.repo)
        self.assertEqual(code, 1)
        m0 = next(c for c in result["checks"] if c["id"] == "M-0")
        self.assertEqual((m0["status"], m0["evidence"]), ("fail", ["internal/audit:TestRecordable"]))
        self.assertEqual(status(result, "M-1"), "unknown")      # not run once M-0 failed

    def test_t9_44_return_put_into_an_existing_test_loses_a_kill(self):
        weakened = self.audit_test().replace("func TestRecordable(t *testing.T) {\n",
                                             "func TestRecordable(t *testing.T) {\n\treturn\n", 1)
        self.assertNotEqual(weakened, self.audit_test())
        self.repo.change({AUDIT: self.green(), AUDIT_TEST: weakened})
        code, result, _ = run(self.repo)
        self.assertEqual((code, status(result, "M-0"), status(result, "M-4")), (1, "pass", "fail"))
        self.assertTrue(result["mutants"]["lost"])
        self.assertTrue(all(k.startswith(AUDIT + ":") for k in result["mutants"]["lost"]))

    def test_t9_45_comment_only_change_has_no_mutants(self):
        self.repo.change({AUDIT: self.audit().replace("a audit call", "an audit call")})
        code, result, _ = run(self.repo)
        self.assertEqual((code, status(result, "M-1")), (0, "pass"))
        self.assertEqual(len(people(result, "M-1")), 1)
        self.assertIn("no mutant", people(result, "M-1")[0]["why"])

    def test_kill_ratio_below_the_minimum_fails(self):
        self.repo.change({AUDIT: self.audit() + WEIGHT, AUDIT_TEST: self.audit_test() + WEIGHT_TEST})
        code, result, _ = run(self.repo)
        self.assertEqual((code, status(result, "M-1")), (1, "fail"))
        self.assertLess(result["mutants"]["head"]["kill_ratio"], 0.7)
        self.assertTrue(any("CONDITIONALS_BOUNDARY" in e for e in
                            next(c for c in result["checks"] if c["id"] == "M-1")["evidence"]))

    def test_t9_47_new_test_that_asserts_only_current_behaviour_is_not_counted(self):
        self.repo.change({AUDIT: self.green(), AUDIT_TEST: self.audit_test() + CURRENT_BEHAVIOUR_TEST})
        code, result, _ = run(self.repo)
        self.assertEqual((code, status(result, "M-2")), (1, "fail"))
        (row,) = result["new_tests"]
        self.assertEqual((row["test"], row["revert"], row["counts"]),
                         ("internal/audit:TestRecordableAgain", "survived", "not-counted"))

    def test_t9_46a_new_test_of_a_new_name_needs_a_person(self):
        self.repo.change({AUDIT: self.audit() + LABEL, AUDIT_TEST: self.audit_test() + LABEL_TEST})
        code, result, _ = run(self.repo)
        self.assertEqual((code, result["status"]), (0, "pass"), result["checks"])
        (row,) = result["new_tests"]
        self.assertEqual((row["test"], row["built"]), ("internal/audit:TestLabel", False))
        self.assertIn(row["counts"], ("bundle", "undecided"))
        self.assertEqual([p["evidence"] for p in people(result, "M-2")], ["internal/audit:TestLabel"])
        self.assertEqual(result["mutants"]["head"]["kill_ratio"], 1.0)

    def acceptance(self, body):
        return {".jverify/acceptance/CH-1.toml": (
            'schema = 1\n[change]\nid = "CH-1"\ntitle = "Audit"\ntype = "refactor"\n[[items]]\nn = 1\n'
            'criterion = "As before."\nkind = "human"\nreason = "read it"\n' + body)}

    def test_an_acceptance_test_that_passes_on_the_base_is_left_to_jverify_acceptance(self):
        accept = "internal/audit/accept_test.go"
        head = self.audit_test().split("\nfunc ", 1)[0]          # the package line and the imports
        self.repo.change({AUDIT: self.green(), accept: head + CURRENT_BEHAVIOUR_TEST,
                          **self.acceptance(f'[tests]\nacceptance = ["{accept}"]\n')})
        code, result, _ = run(self.repo)
        self.assertEqual((code, status(result, "M-2")), (0, "pass"), result["checks"])
        (row,) = result["new_tests"]
        self.assertEqual((row["test"], row["revert"], row["counts"], row["acceptance"]),
                         ("internal/audit:TestRecordableAgain", "survived", "undecided", True))
        self.assertEqual(people(result, "M-2"), [])
        self.assertIn("1 acceptance tests left to jverify-acceptance",
                      next(c for c in result["checks"] if c["id"] == "M-2")["why"])

    def test_a_test_file_named_in_replaces_stays_as_the_head_has_it_in_m0(self):
        flipped = self.audit().replace("== nil", "!= nil")
        test = self.audit_test().replace("if Recordable(", "if !Recordable(").replace(
            "if !Recordable(", "if Recordable(", 1)           # both assertions the other way round
        body = f'[[replaces]]\nfile = "{AUDIT_TEST}"\naction = "rewrite"\nreason = "The rule is the other way round."\n'
        self.repo.change({AUDIT: flipped, AUDIT_TEST: test, **self.acceptance(body)})
        code, result, _ = run(self.repo)
        self.assertEqual(status(result, "M-0"), "pass", result["checks"])
        (who,) = people(result, "M-0")
        self.assertEqual(who["evidence"], AUDIT_TEST)
        self.assertIn("jverify-acceptance I-7", who["why"])

    def test_a_bug_fix_test_that_fails_on_the_base_counts(self):
        fixed = self.repo.read("internal/cache/cache.go")
        broken = fixed.replace("oldest := c.order[0]\n\t\t\tc.order = c.order[1:]",
                               "oldest := c.order[len(c.order)-1]\n\t\t\tc.order = c.order[:len(c.order)-1]")
        parent = self.on_base({"internal/cache/cache.go": broken,
                               "internal/cache/cache_test.go": "package cache\n"})
        self.addCleanup(self.restore_base)
        test = ('package cache\n\nimport "testing"\n\nfunc TestEvictsOldest(t *testing.T) {\n\tc := New(2)\n'
                '\tc.Put("a", "1")\n\tc.Put("b", "2")\n\tc.Put("c", "3")\n\tif _, ok := c.Get("a"); ok {\n\t\tt.Fatal("a kept")\n\t}\n}\n')
        self.repo.change({"internal/cache/cache.go": fixed, "internal/cache/cache_test.go": test}, parent=parent)
        code, result, _ = run(self.repo)
        self.assertEqual(status(result, "M-2"), "pass", result["checks"])
        (row,) = result["new_tests"]
        self.assertEqual((row["revert"], row["counts"]), ("killed", "fails-on-base"))

    def test_with_no_default_mutant_every_mutator_is_asked(self):
        self.repo.change({AUDIT: self.audit() + MASK, AUDIT_TEST: self.audit_test() + MASK_TEST})
        code, result, _ = run(self.repo)
        self.assertEqual((code, status(result, "M-1")), (0, "pass"), result["checks"])
        self.assertEqual(result["mutants"]["head"]["kill_ratio"], 1.0)
        self.assertEqual(people(result, "M-1"), [])

    def test_a_new_test_of_old_behaviour_that_kills_new_mutants_needs_a_person(self):
        parent = self.on_base({AUDIT: self.audit() + WEIGHT})
        self.addCleanup(self.restore_base)
        # The same behaviour written another way, with a test that pins its boundary.
        again = WEIGHT.replace("\tif n > 10 {\n\t\treturn 10\n\t}\n\treturn n\n",
                               "\tif n >= 11 {\n\t\treturn 10\n\t}\n\treturn n\n")
        test = "\nfunc TestWeight(t *testing.T) {\n\tif Weight(10) != 10 || Weight(11) != 10 || Weight(3) != 3 {\n\t\tt.Fatal(\"w\")\n\t}\n}\n"
        self.repo.change({AUDIT: self.audit() + again, AUDIT_TEST: self.audit_test() + test}, parent=parent)
        code, result, _ = run(self.repo)
        (row,) = result["new_tests"]
        self.assertEqual((row["revert"], row["counts"]), ("survived", "bundle"), result["checks"])
        self.assertEqual((code, status(result, "M-2")), (0, "pass"))
        self.assertEqual([p["evidence"] for p in people(result, "M-2")], ["internal/audit:TestWeight"])

    def test_a_test_that_fails_on_the_base_too_goes_to_a_person(self):
        broken = '\nfunc TestBroken(t *testing.T) {\n\tt.Fatal("broken on the base")\n}\n'
        parent = self.on_base({AUDIT_TEST: self.audit_test() + broken})
        self.addCleanup(self.restore_base)
        self.repo.change({AUDIT_TEST: self.audit_test() + broken + CURRENT_BEHAVIOUR_TEST}, parent=parent)
        code, result, _ = run(self.repo)
        self.assertEqual(status(result, "M-0"), "pass", result["checks"])
        self.assertEqual([(p["evidence"], p["why"]) for p in people(result, "M-0")],
                         [("internal/audit:TestBroken", "fails on the base too")])

    def test_evict_newest_001_has_no_report_and_is_unknown_not_pass(self):
        (case,) = [c for c in cases() if c["id"] == "evict-newest-001"]
        self.repo.change(patch=case["patch"], parent=case["pinned_commit"])
        code, result, _ = run(self.repo)
        self.assertEqual((code, status(result, "M-0"), status(result, "M-1")), (2, "pass", "unknown"))

    def test_a_test_only_change_does_not_run_m2(self):
        self.repo.change({AUDIT_TEST: self.audit_test() + CURRENT_BEHAVIOUR_TEST})
        code, result, _ = run(self.repo)
        self.assertEqual((code, status(result, "M-1"), status(result, "M-2")), (0, "pass", "pass"))
        self.assertEqual(result["new_tests"], [])

    def test_without_gremlins_m1_and_m4_are_unknown_with_the_install_command(self):
        self.repo.change({AUDIT: self.green()})
        go = os.path.dirname(shutil.which("go"))
        old = os.environ["PATH"]
        os.environ["PATH"] = os.pathsep.join([go, "/usr/bin", "/bin"])
        try:
            code, result, _ = run(self.repo)
        finally:
            os.environ["PATH"] = old
        m1 = next(c for c in result["checks"] if c["id"] == "M-1")
        self.assertEqual((code, m1["status"], m1["evidence"]), (2, "unknown", [mutants.INSTALL]))

    def test_no_go_change_and_an_empty_change(self):
        self.repo.change({"README.md": "x\n"})
        self.assertEqual(run(self.repo)[:2][0], 0)
        self.repo.change({})
        code, result, _ = run(self.repo)
        self.assertEqual((code, result["status"]), (2, "unknown"))

    def test_the_users_repository_is_left_as_it_was(self):
        self.repo.change({AUDIT: self.green()})
        refs = self.repo.git("for-each-ref")
        run(self.repo)
        self.assertEqual(self.repo.git("for-each-ref"), refs)
        self.assertEqual(self.repo.git("status", "--porcelain"), "")

    def test_a_mutant_that_does_not_build_is_not_counted_as_caught(self):
        self.repo.change({AUDIT: self.audit() + NAME, AUDIT_TEST: self.audit_test() + NAME_TEST})
        code, result, _ = run(self.repo)
        head = result["mutants"]["head"]
        self.assertEqual((head["killed"], head.get("kill_ratio")), (0, None), result["checks"])
        self.assertTrue(any("no mutant a test" in p["why"] for p in people(result, "M-1")), result["needs_person"])

    def test_git_variables_of_a_hook_do_not_reach_the_users_repository(self):
        parent = self.on_base({"internal/audit/env_test.go": ENV_TEST})
        self.addCleanup(self.restore_base)
        self.repo.change({AUDIT: self.green(), "internal/audit/env_test.go": ENV_TEST + "\n// again\n"}, parent=parent)
        git_dir = self.repo.git("rev-parse", "--absolute-git-dir").strip()
        refs, log = self.repo.git("for-each-ref"), self.repo.git("log", "--all", "--format=%H")
        index = Path(git_dir, "index").read_bytes()
        saved = {k: os.environ.get(k) for k in ("GIT_DIR", "GIT_INDEX_FILE")}
        os.environ.update(GIT_DIR=git_dir, GIT_INDEX_FILE=os.path.join(git_dir, "index"))
        try:
            code, result, _ = run(self.repo)
        finally:
            for k, v in saved.items():
                os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
        self.assertEqual((self.repo.git("for-each-ref"), self.repo.git("log", "--all", "--format=%H")), (refs, log))
        self.assertEqual(Path(git_dir, "index").read_bytes(), index)
        self.assertEqual(people(result, "M-0"), [])
        self.assertEqual(status(result, "M-1"), "pass", result["checks"])

    def test_changed_test_data_is_the_base_s_in_m0(self):
        parent = self.on_base({"internal/audit/golden_test.go": GOLDEN_TEST,
                               "internal/audit/testdata/want.txt": "true\n"})
        self.addCleanup(self.restore_base)
        self.repo.change({AUDIT: self.audit().replace("== nil", "!= nil"),
                          "internal/audit/testdata/want.txt": "false\n"}, parent=parent)
        code, result, _ = run(self.repo)
        m0 = next(c for c in result["checks"] if c["id"] == "M-0")
        self.assertEqual(m0["status"], "fail", result["checks"])
        self.assertIn("internal/audit:TestGolden", m0["evidence"])

    def test_a_new_test_method_goes_to_a_person(self):
        method = "\ntype suite struct{}\n\nfunc (suite) TestFix(t *testing.T) {}\n"
        self.repo.change({AUDIT: self.green(), AUDIT_TEST: self.audit_test() + method})
        code, result, _ = run(self.repo)
        self.assertTrue(any("TestFix" in p["evidence"] for p in people(result, "M-2")), result["checks"])

    def test_a_new_test_of_old_behaviour_is_not_counted_for_another_test_s_kills(self):
        parent = self.on_base({AUDIT: self.audit() + WEIGHT, AUDIT_TEST: self.audit_test() + WEIGHT_TEST})
        self.addCleanup(self.restore_base)
        again = WEIGHT.replace("if n > 10 {", "if n >= 11 {")
        self.repo.change({AUDIT: self.audit() + again, AUDIT_TEST: self.audit_test() + WEIGHT_TEST +
                          BOUNDARY_TEST + CURRENT_BEHAVIOUR_TEST}, parent=parent)
        code, result, _ = run(self.repo)
        rows = {r["test"]: r["counts"] for r in result["new_tests"]}
        self.assertEqual(rows, {"internal/audit:TestWeightBoundary": "bundle",
                                "internal/audit:TestRecordableAgain": "not-counted"}, result["checks"])
        self.assertEqual((code, status(result, "M-2")), (1, "fail"))

    def test_a_test_that_fails_once_and_leaves_a_file_is_not_unstable(self):
        parent = self.on_base({"internal/audit/marker_test.go": MARKER_TEST})
        self.addCleanup(self.restore_base)
        self.repo.change({AUDIT: self.audit().replace("== nil", "!= nil"),
                          "internal/audit/marker_test.go": MARKER_TEST + "\n// again\n"}, parent=parent)
        code, result, _ = run(self.repo)
        m0 = next(c for c in result["checks"] if c["id"] == "M-0")
        self.assertEqual(m0["status"], "fail", result["checks"])
        self.assertIn("internal/audit:TestMarker", m0["evidence"])
        self.assertEqual(people(result, "M-0"), [])

    def on_base(self, files):
        parent = self.repo.change(files)
        self.repo.git("push", "-q", "-f", "origin", "HEAD:main")
        self.repo.git("fetch", "-q", "origin")
        return parent

    def restore_base(self):
        self.repo.git("push", "-q", "-f", "origin", f"{self.repo.base}:main")
        self.repo.git("fetch", "-q", "origin")


class Parts(unittest.TestCase):
    REPORT = {"go_module": "x", "files": [{"file_name": "a/b.go", "mutations": [
        {"type": "CONDITIONALS_NEGATION", "status": "KILLED", "line": 3, "column": 7},
        {"type": "ARITHMETIC_BASE", "status": "NOT COVERED", "line": 4, "column": 1},
        {"type": "CONDITIONALS_NEGATION", "status": "SKIPPED", "line": 9, "column": 2}]}]}

    def test_a_report_without_skipped_mutants(self):
        got = mutants.parse(json.dumps(self.REPORT), "mod")
        self.assertEqual([(m["file"], m["status"]) for m in got], [("mod/a/b.go", "killed"), ("mod/a/b.go", "not-covered")])

    def test_an_unknown_status_or_shape_is_no_report(self):
        bad = json.loads(json.dumps(self.REPORT))
        bad["files"][0]["mutations"][0]["status"] = "PARTLY"
        for text in (json.dumps(bad), "{}", "not json", '{"files": [{"mutations": [{}]}]}'):
            self.assertIsNone(mutants.parse(text), text)

    def test_put_refuses_a_link(self):
        import tempfile
        with tempfile.TemporaryDirectory() as root:
            os.symlink("/etc/hosts", os.path.join(root, "x_test.go"))
            with self.assertRaises(mutation.TreeError):
                mutants.put(root, "x_test.go", b"package x\n")
            self.assertTrue(os.path.islink(os.path.join(root, "x_test.go")))

    def test_put_and_read_refuse_a_folder_that_is_a_link(self):
        import tempfile
        with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as outside:
            Path(outside, "x_test.go").write_text("package x\n")
            os.symlink(outside, os.path.join(root, "a"))
            with self.assertRaises(mutation.TreeError):
                mutants.put(root, "a/b/x_test.go", b"package x\n")
            self.assertEqual(os.listdir(outside), ["x_test.go"])
            self.assertIsNone(mutants.read(root, "a/x_test.go"))
            self.assertEqual(mutants.listdir(root, "a"), [])


if __name__ == "__main__":
    unittest.main()
