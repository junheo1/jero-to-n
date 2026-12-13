"""jverify-run with fake skills (the verdict rules), and with the real skills on the sessiond
fixture. The real runs need go, gremlins, staticcheck, govulncheck and gitleaks; without
them they fail, never skip."""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
SKILLS = SKILL.parent
TESTKIT = SKILLS.parent / "testkit"
SCRIPT = SKILL / "scripts" / "run.py"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


run_mod = load("jverify_run", SCRIPT)
GIT_ENV = {"GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@example.test", "GIT_COMMITTER_NAME": "T",
           "GIT_COMMITTER_EMAIL": "t@example.test", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}

# A stand-in skill: does what spec.json next to its scripts folder says, and keeps its argv.
FAKE = textwrap.dedent('''\
    import json, os, sys
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    skill = os.path.basename(here)
    spec = json.load(open(os.path.join(here, "spec.json")))
    args = dict(zip(sys.argv[1::2], sys.argv[2::2]))
    with open(os.path.join(here, "argv.json"), "w") as f:
        json.dump(sys.argv[1:], f)
    with open(os.path.join(here, "pid"), "w") as f:
        f.write(str(os.getpid()))
    if spec.get("write", True):
        status = spec.get("status", "pass")
        result = {"schema": 1, "skill": spec.get("skill", skill), "head": spec.get("head", args["--head"]),
                  "base": spec.get("base", "b" * 40), "status": status,
                  "checks": [{"id": "X-1", "status": status, "why": "fake", "evidence": []}],
                  "needs_person": spec.get("needs_person", []), "notes": []}
        for k in ("checks", "needs_person"):
            if k + "_raw" in spec:
                result[k] = spec[k + "_raw"]
        if "recommended" in spec:
            result["recommended"] = spec["recommended"]
        os.makedirs(args["--out"], exist_ok=True)
        with open(os.path.join(args["--out"], "result.json"), "w") as f:
            json.dump(result, f)
    if spec.get("sleep"):
        import time
        time.sleep(spec["sleep"])
    sys.exit(spec.get("exit", {"pass": 0, "fail": 1, "unknown": 2}[spec.get("status", "pass")]))
''')
GREEN = ["jverify-intake", "jverify-static", "jverify-tests"]


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True,
                          env={**os.environ, **GIT_ENV}).stdout.strip()


class Fake(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(os.path.realpath(tmp.name))
        self.repo = self.root / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        (self.repo / "a.txt").write_text("a\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "base")
        self.base = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "checkout", "-q", "-b", "work")
        (self.repo / "a.txt").write_text("b\n")
        git(self.repo, "commit", "-q", "-am", "change")
        self.head = git(self.repo, "rev-parse", "HEAD")
        self.skills = self.root / "skills"
        self.out = self.root / "out"
        self.skill("jverify-grade", recommended=GREEN)
        for name in GREEN:
            self.skill(name)

    def skill(self, name, **spec):
        folder = self.skills / name
        (folder / "scripts").mkdir(parents=True, exist_ok=True)
        (folder / "scripts" / f"{name[len('jverify-'):]}.py").write_text(FAKE)
        (folder / "spec.json").write_text(json.dumps(spec))

    def argv(self, name):
        path = self.skills / name / "argv.json"
        return json.loads(path.read_text()) if path.exists() else None

    def run_it(self, *extra):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = run_mod.main(["--repo", str(self.repo), "--base", "main", "--skills-dir", str(self.skills),
                                 "--out", str(self.out), *extra])
        path = self.out / "jverify-run" / "result.json"
        return code, (json.loads(path.read_text()) if path.exists() else None), out.getvalue()

    def statuses(self, result):
        return [(c["id"], c["status"]) for c in result["checks"]]

    def test_every_skill_passes_and_gets_the_same_commits_in_order(self):
        code, result, text = self.run_it()
        self.assertEqual((code, result["verdict"], result["status"]), (0, "pass", "pass"))
        self.assertEqual(self.statuses(result), [("jverify-grade", "pass")] + [(s, "pass") for s in GREEN])
        for name in ["jverify-grade"] + GREEN:
            argv = dict(zip(self.argv(name)[::2], self.argv(name)[1::2]))
            self.assertEqual((argv["--head"], argv["--base"], argv["--repo"]), (self.head, self.base, str(self.repo)))
            self.assertEqual(argv["--out"], str(self.out / name))
        self.assertIn("jverify-run: pass", text)

    def test_a_failing_skill_fails_the_run_and_the_others_still_run(self):
        self.skill("jverify-intake", status="fail")
        code, result, _ = self.run_it()
        self.assertEqual((code, result["verdict"], result["status"]), (1, "fail", "fail"))
        self.assertEqual(self.statuses(result)[1:], [("jverify-intake", "fail"), ("jverify-static", "pass"),
                                                     ("jverify-tests", "pass")])
        self.assertTrue(result["reasons"][0].startswith("jverify-intake: X-1 fail"))

    def test_a_skill_that_is_not_installed_needs_a_person(self):
        self.skill("jverify-grade", recommended=GREEN + ["jverify-review"])
        code, result, _ = self.run_it()
        self.assertEqual((code, result["verdict"], result["status"]), (2, "person", "unknown"))
        self.assertEqual(self.statuses(result)[-1], ("jverify-review", "not-run"))

    def test_unknown_needs_a_person_and_fail_wins_over_it(self):
        self.skill("jverify-tests", status="unknown")
        self.assertEqual(self.run_it()[:1], (2,))
        self.skill("jverify-static", status="fail")
        code, result, _ = self.run_it()
        self.assertEqual((code, result["verdict"]), (1, "fail"))
        self.assertEqual(len(result["reasons"]), 2)

    def test_a_pass_with_needs_person_is_a_person_verdict(self):
        self.skill("jverify-static", needs_person=[{"rule": "S-x", "evidence": "a.go:1", "why": "look"}])
        code, result, _ = self.run_it()
        self.assertEqual((code, result["verdict"], result["status"]), (2, "person", "unknown"))
        self.assertEqual(result["needs_person"], [{"rule": "jverify-static S-x", "evidence": "a.go:1", "why": "look"}])

    def test_an_old_result_is_never_read_as_this_run_s(self):
        self.run_it()
        self.skill("jverify-tests", write=False, exit=0)       # writes nothing this time
        code, result, _ = self.run_it()
        self.assertEqual((code, self.statuses(result)[-1]), (2, ("jverify-tests", "error")))
        self.assertIn("no result.json", result["checks"][-1]["why"])

    def test_a_result_that_does_not_fit_is_an_error(self):
        for spec, why in (({"head": "c" * 40}, "is for head"), ({"skill": "jverify-other"}, "not this skill"),
                          ({"status": "fail", "exit": 0}, "does not match"), ({"exit": 3}, "does not match"),
                          ({"status": "maybe", "exit": 2}, "no valid status")):
            with self.subTest(spec=spec):
                self.skill("jverify-tests", **spec)
                code, result, _ = self.run_it()
                self.assertEqual((code, self.statuses(result)[-1]), (2, ("jverify-tests", "error")))
                self.assertIn(why, result["checks"][-1]["why"])

    def test_a_crash_without_a_result_is_an_error_not_a_fail(self):
        self.skill("jverify-intake", write=False, exit=1)
        code, result, _ = self.run_it()
        self.assertEqual((code, result["verdict"], self.statuses(result)[1]), (2, "person", ("jverify-intake", "error")))

    def test_without_a_grade_list_nothing_else_runs(self):
        self.skill("jverify-grade", status="unknown", recommended=GREEN)
        code, result, _ = self.run_it()
        self.assertEqual((code, self.statuses(result)), (2, [("jverify-grade", "unknown")]))
        self.assertIsNone(self.argv("jverify-intake"))
        shutil.rmtree(self.skills / "jverify-grade")
        code, result, _ = self.run_it()
        self.assertEqual((code, self.statuses(result)), (2, [("jverify-grade", "not-run")]))

    def test_names_that_are_not_skills_are_not_run(self):
        self.skill("jverify-grade", recommended=["../evil", "jverify-run", "jverify-grade", "jverify-intake",
                                                 "jverify-intake", "jverify-a/b", 7])
        bad = self.skills / "evil" / "scripts"
        bad.mkdir(parents=True)
        (bad / "evil.py").write_text("raise SystemExit(0)\n")
        code, result, _ = self.run_it()
        self.assertEqual(self.statuses(result), [("jverify-grade", "pass"), ("jverify-intake", "pass")])
        self.assertEqual(len(result["notes"]), 5, result["notes"])

    def test_skills_on_different_bases_need_a_person(self):
        self.skill("jverify-tests", base="d" * 40)
        code, result, _ = self.run_it()
        self.assertEqual((code, result["verdict"]), (2, "person"))
        self.assertIn("different bases", result["reasons"][-1])

    def test_uncommitted_files_are_named(self):
        (self.repo / "new.txt").write_text("x\n")
        code, result, _ = self.run_it("--head", "HEAD")
        self.assertIn("uncommitted", result["notes"][0])

    def test_the_default_skills_folder_is_the_installed_one(self):
        # Installed, jverify-run/scripts is a link into the repository; the other skills are
        # looked for next to the installed jverify-run, not next to the link's target.
        installed = self.skills / "jverify-run"
        installed.mkdir()
        os.symlink(SKILL / "scripts", installed / "scripts")
        r = subprocess.run([sys.executable, str(installed / "scripts" / "run.py"), "--repo", str(self.repo),
                            "--base", "main", "--out", str(self.out)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIsNotNone(self.argv("jverify-tests"))

    def test_a_run_that_ends_with_an_error_leaves_no_earlier_verdict(self):
        self.assertEqual(self.run_it()[0], 0)
        own = self.out / "jverify-run" / "result.json"
        self.assertTrue(own.exists())
        shutil.rmtree(self.out / "jverify-intake")
        (self.out / "jverify-intake").write_text("not a folder")
        code, result, _ = self.run_it()
        self.assertEqual((code, result), (3, None))
        self.assertFalse(own.exists())
        (self.out / "jverify-intake").unlink()
        self.run_it()
        code, result, _ = self.run_it("--base", "no-such-ref")
        self.assertEqual((code, result), (3, None))

    def test_entries_that_do_not_fit_the_contract_are_an_error_not_a_crash(self):
        for spec in ({"checks_raw": [{"status": "pass"}]}, {"checks_raw": ["X-1 pass"]},
                     {"checks_raw": [{"id": "X-1"}]}, {"needs_person_raw": ["look at x"]}):
            with self.subTest(spec=spec):
                self.skill("jverify-intake", **spec)
                code, result, _ = self.run_it()
                self.assertEqual((code, self.statuses(result)[1]), (2, ("jverify-intake", "error")))
                self.assertEqual(self.statuses(result)[-1], ("jverify-tests", "pass"))

    def test_a_skill_that_runs_too_long_is_stopped_and_is_an_error(self):
        self.skill("jverify-static", sleep=30)
        code, result, _ = self.run_it("--skill-timeout", "2")
        self.assertEqual((code, self.statuses(result)[2]), (2, ("jverify-static", "error")))
        self.assertIn("time limit", result["checks"][2]["why"])
        self.assertEqual(self.statuses(result)[-1], ("jverify-tests", "pass"))

    def test_an_interrupted_run_stops_the_skill_it_started(self):
        import signal
        import time
        self.skill("jverify-intake", sleep=60)
        proc = subprocess.Popen([sys.executable, str(SCRIPT), "--repo", str(self.repo), "--base", "main",
                                 "--skills-dir", str(self.skills), "--out", str(self.out)],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        pid_file = self.skills / "jverify-intake" / "pid"
        for _ in range(100):
            if pid_file.exists() and pid_file.read_text():
                break
            time.sleep(0.1)
        pid = int(pid_file.read_text())
        proc.send_signal(signal.SIGINT)
        self.assertNotEqual(proc.wait(timeout=20), 0)
        time.sleep(0.5)
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)

    def test_base_is_the_merge_base_even_without_a_grade_result(self):
        git(self.repo, "checkout", "-q", "main")
        (self.repo / "b.txt").write_text("b\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "main moves on")
        git(self.repo, "checkout", "-q", "work")
        shutil.rmtree(self.skills / "jverify-grade")
        code, result, _ = self.run_it()
        self.assertEqual(result["base"], self.base)

    def test_usage_and_git_errors_exit_3(self):
        with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(run_mod.main(["--nope"]), 3)
            self.assertEqual(run_mod.main(["--skill-timeout", "0"]), 3)
            self.assertEqual(run_mod.main(["--repo", str(self.root)]), 3)
            self.assertEqual(run_mod.main(["--repo", str(self.repo), "--base", "no-such-ref"]), 3)


class Real(unittest.TestCase):
    """The real skills of this folder on the sessiond fixture."""

    @classmethod
    def setUpClass(cls):
        for tool in ("go", "gremlins", "staticcheck", "govulncheck", "gitleaks"):
            if shutil.which(tool) is None:
                raise AssertionError(f"{tool} is not on PATH")
        if sys.version_info < (3, 11):
            raise AssertionError("the fixture helper needs Python 3.11 or newer")
        repo_mod = load("repo", TESTKIT / "repo.py")
        cls.repo = repo_mod.Repo(repo_mod.ClassCleanup(cls))

    def run_it(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = run_mod.main(["--repo", self.repo.path, "--base", "origin/main", "--skills-dir", str(SKILLS),
                                 "--out", str(self.repo.out)])
        result = json.loads((self.repo.out / "jverify-run" / "result.json").read_text())
        return code, result

    def test_a_change_that_breaks_a_test_fails_and_every_skill_ran(self):
        audit = self.repo.read("internal/audit/audit.go")
        self.repo.change({"internal/audit/audit.go": audit.replace("== nil", "!= nil")})
        code, result = self.run_it()
        self.assertEqual((code, result["verdict"]), (1, "fail"), result["checks"])
        checks = {c["id"]: c["status"] for c in result["checks"]}
        self.assertEqual(checks["jverify-tests"], "fail", result["checks"])
        grade = json.loads(Path(result["checks"][0]["evidence"][0]).read_text())
        self.assertEqual(list(checks), ["jverify-grade"] + grade["recommended"])
        self.assertNotIn("error", checks.values())

    def test_a_yellow_change_runs_mutation_and_needs_a_person_for_review(self):
        audit = self.repo.read("internal/audit/audit.go")
        test = self.repo.read("internal/audit/audit_test.go")
        weight = "\nfunc Weight(n int) int {\n\tif n > 10 {\n\t\treturn 0\n\t}\n\treturn n\n}\n"
        label = "\nfunc Label(s string) string {\n\tif s == \"\" {\n\t\treturn \"anonymous\"\n\t}\n\treturn s\n}\n"
        tests = ("\nfunc TestWeight(t *testing.T) {\n\tif Weight(10) != 10 || Weight(11) != 0 || Weight(3) != 3 {\n"
                 "\t\tt.Fatal(\"w\")\n\t}\n}\n\nfunc TestLabel(t *testing.T) {\n"
                 "\tif Label(\"\") != \"anonymous\" || Label(\"a\") != \"a\" {\n\t\tt.Fatal(\"l\")\n\t}\n}\n")
        self.repo.change({"internal/audit/audit.go": audit + weight + label,
                          "internal/audit/audit_test.go": test + tests})
        code, result = self.run_it()
        checks = {c["id"]: c["status"] for c in result["checks"]}
        self.assertEqual(list(checks), ["jverify-grade", "jverify-intake", "jverify-static", "jverify-tests",
                                        "jverify-mutation", "jverify-review"], result["checks"])
        self.assertEqual(checks["jverify-mutation"], "pass", result["checks"])
        self.assertEqual((checks["jverify-review"], code, result["verdict"], result["status"]),
                         ("unknown", 2, "person", "unknown"))
        own = json.loads(Path(next(c for c in result["checks"] if c["id"] == "jverify-review")["evidence"][0]).read_text())
        self.assertIn("run /jreview first", own["checks"][0]["why"])

    def test_a_harmless_change_passes(self):
        audit = self.repo.read("internal/audit/audit.go")
        self.repo.change({"internal/audit/audit.go": audit.replace("a audit call", "an audit call")})
        code, result = self.run_it()
        self.assertEqual((code, result["verdict"]), (0, "pass"), (result["checks"], result["needs_person"]))


if __name__ == "__main__":
    unittest.main()
