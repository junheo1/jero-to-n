"""jverify-grade on the sessiond fixture: the seeded cases, the limits and the settings."""
import contextlib
import importlib.util
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
TESTKIT = SKILL.parents[1] / "testkit"
sys.path.insert(0, str(SKILL / "scripts"))      # grade.py imports its own modules
sys.path.insert(0, str(TESTKIT))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


grade = load("grade", SKILL / "scripts" / "grade.py")
repo_mod = load("repo", TESTKIT / "repo.py")
ClassCleanup, Repo, cases = repo_mod.ClassCleanup, repo_mod.Repo, repo_mod.cases
CACHE = "internal/cache/cache.go"
GO_FUNC = "\nfunc extra{n}() int {{ return {n} }}\n"


def run(repo, *extra, base="origin/main"):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = grade.main(["--repo", repo.path, "--base", base, "--out", str(repo.out), *extra])
    path = repo.out / "result.json"
    result = json.loads(path.read_text(encoding="utf-8")) if code != 3 else None
    if path.exists():
        path.unlink()
    return code, result, out.getvalue()


def step(result, name):
    return next(s for s in result["steps"] if s["step"] == name)


def lines(n, start=0):
    return "".join(f"var v{i} = {i}\n" for i in range(start, start + n))


class SeededCases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repo = Repo(ClassCleanup(cls))

    def test_every_case_with_an_expected_grade_gets_it(self):
        graded = [c for c in cases() if "expected_grade" in c]
        self.assertGreaterEqual(len(graded), 3)
        for case in graded:
            with self.subTest(case=case["id"]):
                self.repo.change(patch=case["patch"], parent=case["pinned_commit"])
                code, result, _ = run(self.repo)
                self.assertEqual((code, result["grade"]), (0, case["expected_grade"]))

    def test_grading_auth_is_red_by_its_path_and_goes_to_a_person(self):
        case = next(c for c in cases() if c["id"] == "grading-auth-001")
        self.repo.change(patch=case["patch"], parent=case["pinned_commit"])
        code, result, out = run(self.repo)
        self.assertEqual(step(result, "harm")["rule"], "sensitive.auth")
        self.assertEqual(step(result, "harm")["evidence"], "internal/auth/token.go")
        self.assertIn("jverify-acceptance", result["recommended"])
        self.assertEqual([p["rule"] for p in result["needs_person"]], ["grade-red"])
        self.assertIn("jverify-grade: red", out)

    def test_clean_case_is_green_and_asks_for_the_cheap_skills_only(self):
        case = next(c for c in cases() if c["id"] == "clean-audit-001")
        self.repo.change(patch=case["patch"], parent=case["pinned_commit"])
        _code, result, _ = run(self.repo)
        self.assertEqual(result["recommended"], ["jverify-intake", "jverify-static", "jverify-tests"])
        self.assertEqual(result["needs_person"], [])
        self.assertEqual(result["totals"]["changed_lines"], 3)


class Limits(unittest.TestCase):
    """Each limit of green, at the limit and one past it."""

    @classmethod
    def setUpClass(cls):
        cls.repo = Repo(ClassCleanup(cls))
        cls.cache = cls.repo.read(CACHE)

    def grade_of(self, files):
        self.repo.change(files)
        code, result, _ = run(self.repo)
        self.assertEqual(code, 0)
        return result

    def test_ten_changed_lines_are_green_eleven_are_not(self):
        self.assertEqual(self.grade_of({CACHE: self.cache + lines(10)})["grade"], "green")
        result = self.grade_of({CACHE: self.cache + lines(11)})
        self.assertEqual((result["grade"], step(result, "size")["rule"]), ("yellow", "changed-lines"))

    def test_three_files_are_green_four_are_not(self):
        files = {f"internal/cache/extra{n}.go": "package cache\n" for n in range(3)}
        self.assertEqual(self.grade_of(files)["grade"], "green")
        files["internal/cache/extra3.go"] = "package cache\n"
        result = self.grade_of(files)
        self.assertEqual((result["grade"], step(result, "size")["rule"]), ("yellow", "files"))

    def test_two_packages_are_not_green(self):
        result = self.grade_of({CACHE: self.cache + "\n", "internal/api/extra.go": "package api\n"})
        self.assertEqual((result["grade"], step(result, "size")["rule"]), ("yellow", "packages"))

    def test_a_config_file_or_a_test_file_is_not_green(self):
        result = self.grade_of({"config/app.yaml": "a: 1\n"})
        self.assertEqual((result["grade"], step(result, "size")["rule"]), ("yellow", "config-file"))
        result = self.grade_of({"internal/cache/more_test.go": "package cache\n"})
        self.assertEqual((result["grade"], step(result, "size")["rule"]), ("yellow", "tests-changed"))

    def test_docs_lock_and_generated_lines_are_not_counted(self):
        result = self.grade_of({"internal/cache/README.md": "x\n" * 50, CACHE: self.cache + "\n"})
        self.assertEqual((result["grade"], result["totals"]["changed_lines"]), ("green", 1))
        # Lock and generated files are not counted in lines, but they still block green.
        result = self.grade_of({"go.sum": "x\n" * 50, CACHE: self.cache + "\n"})
        self.assertEqual((result["totals"]["changed_lines"], result["totals"]["files"]), (1, 2))
        result = self.grade_of({"internal/cache/cache.pb.go": lines(50)})
        self.assertEqual((result["totals"]["changed_lines"], result["grade"]), (0, "yellow"))

    def test_a_change_cannot_mark_its_own_file_generated(self):
        marker = "// Code generated by hand. DO NOT EDIT.\n"
        result = self.grade_of({CACHE: marker + self.cache + lines(20)})
        self.assertEqual(result["grade"], "yellow")
        result = self.grade_of({"internal/cache/new.go": marker + "package cache\n" + lines(20)})
        self.assertEqual(result["grade"], "yellow")

    def test_a_file_generated_on_the_base_is_not_counted(self):
        gen = "internal/cache/table.go"
        base = self.repo.change({gen: "// Code generated by tablegen. DO NOT EDIT.\n\npackage cache\n"})
        self.repo.change({gen: self.repo.read(gen, base) + lines(30)}, parent=base)
        code, result, _ = run(self.repo, base=base)
        self.assertEqual((code, result["totals"]["changed_lines"], result["files"][0]["kind"]),
                         (0, 0, "generated"))

    def test_twenty_one_files_or_four_packages_move_the_grade_up(self):
        files = {f"internal/cache/extra{n}.go": "package cache\n" for n in range(21)}
        result = self.grade_of(files)
        self.assertEqual((result["grade"], step(result, "spread")["rule"]), ("red", "files"))
        files = {f"internal/{p}/extra.go": f"package {p}\n" for p in ("cache", "api", "admin", "gateway")}
        result = self.grade_of(files)
        self.assertEqual((result["grade"], step(result, "spread")["rule"]), ("red", "packages"))


class Harm(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repo = Repo(ClassCleanup(cls))
        cls.cache = cls.repo.read(CACHE)

    def test_an_added_goroutine_is_red_but_a_comment_about_one_is_not(self):
        self.repo.change({CACHE: self.cache + "\nfunc spawn() { go func() {}() }\n"})
        self.assertEqual(run(self.repo)[1]["grade"], "red")
        self.repo.change({CACHE: self.cache + "\nfunc spawn() {\n\tgo work()\n}\n"})
        _c, result, _ = run(self.repo)
        self.assertEqual((result["grade"], step(result, "harm")["rule"]), ("red", "content.concurrency"))
        self.repo.change({CACHE: self.cache + "// go see the docs; sync.Mutex is not used here\n"})
        self.assertEqual(run(self.repo)[1]["grade"], "green")

    def test_a_checker_setting_is_red(self):
        self.repo.change({"staticcheck.conf": self.repo.read("staticcheck.conf") + "\n"})
        _c, result, _ = run(self.repo)
        self.assertEqual(step(result, "harm")["rule"], "sensitive.verification")

    def test_the_change_cannot_loosen_its_own_rules(self):
        config = "[grading.green]\nmax_changed_lines = 1000\n"
        self.repo.change({".jverify/config.toml": config, CACHE: self.cache + lines(20)})
        _c, result, _ = run(self.repo)
        self.assertEqual(result["grade"], "red")
        self.assertEqual(step(result, "size")["rule"], "changed-lines")


    def test_an_added_acceptance_file_is_yellow_with_jverify_acceptance_to_run(self):
        self.repo.change({".jverify/acceptance/CH-1.toml": "schema = 1\n", CACHE: self.cache + lines(3)})
        _c, result, _ = run(self.repo)
        self.assertEqual((result["grade"], step(result, "harm")["result"]), ("yellow", "none"))
        self.assertEqual(result["recommended"][-1], "jverify-acceptance")
        self.assertEqual(result["recommended"].count("jverify-acceptance"), 1)

    def test_an_added_acceptance_file_does_not_hide_other_harm(self):
        self.repo.change({".jverify/acceptance/CH-1.toml": "schema = 1\n",
                          "staticcheck.conf": self.repo.read("staticcheck.conf") + "\n"})
        _c, result, _ = run(self.repo)
        self.assertEqual((result["grade"], result["recommended"].count("jverify-acceptance")), ("red", 1))

    def test_other_files_under_jverify_and_acceptance_files_of_the_base_stay_red(self):
        for path in (".jverify/acceptance/sub/CH-1.toml", ".jverify/acceptance/notes.md", ".jverify/topology.toml"):
            self.repo.change({path: "schema = 1\n"})
            self.assertEqual(run(self.repo)[1]["grade"], "red", path)
        base = self.repo.change({".jverify/acceptance/CH-1.toml": "schema = 1\n"})
        for text in ("schema = 2\n", None):                # changed, then deleted
            self.repo.change({".jverify/acceptance/CH-1.toml": text}, parent=base)
            _c, result, _ = run(self.repo, base=base)
            self.assertEqual(step(result, "harm")["rule"], "sensitive.verification")

    def test_an_acceptance_file_raises_a_green_default_to_yellow(self):
        base = self.repo.change({".jverify/config.toml": '[grading]\ndefault_grade = "green"\n'})
        self.repo.change({".jverify/acceptance/CH-1.toml": "schema = 1\n"}, parent=base)
        _c, result, _ = run(self.repo, base=base)
        self.assertEqual((result["grade"], step(result, "acceptance")["rule"]), ("yellow", "acceptance-file-added"))
        self.assertIn("jverify-acceptance", result["recommended"])


class Settings(unittest.TestCase):
    """.jverify/config.toml on the base: grade with --base set to the commit that adds it."""

    @classmethod
    def setUpClass(cls):
        cls.repo = Repo(ClassCleanup(cls))
        cls.cache = cls.repo.read(CACHE)

    def with_config(self, config, files=None):
        base = self.repo.change({".jverify/config.toml": config, **(files or {})})
        return base

    def test_base_settings_change_the_numbers_and_add_classes(self):
        base = self.with_config('[grading.green]\nmax_changed_lines = 30\nallow_config_paths = ["config/**"]\n'
                                '[[sensitive]]\nclass = "billing"\npaths = ["**/cache/**"]\n')
        self.repo.change({"config/app.yaml": "a: 1\n"}, parent=base)
        self.assertEqual(run(self.repo, base=base)[1]["grade"], "green")
        self.repo.change({CACHE: self.cache + lines(20)}, parent=base)
        _c, result, _ = run(self.repo, base=base)
        self.assertEqual((result["grade"], step(result, "harm")["rule"]), ("red", "sensitive.billing"))

    def test_bad_settings_are_ignored_with_a_note(self):
        base = self.with_config('[grading.green]\nmax_changed_lines = "lots"\n'
                                '[[sensitive]]\nclass = "x"\npaths = ["a"]\ncontent = {go = ["("]}\n')
        self.repo.change({CACHE: self.cache + lines(11)}, parent=base)
        _c, result, _ = run(self.repo, base=base)
        self.assertEqual(result["grade"], "yellow")
        self.assertEqual(len(result["notes"]), 2, result["notes"])
        base = self.with_config("not toml [")
        self.repo.change({CACHE: self.cache + "\n"}, parent=base)
        _c, result, _ = run(self.repo, base=base)
        self.assertIn("not TOML", result["notes"][0])

    def test_a_package_many_others_import_moves_the_grade_up(self):
        importer = 'package {p}\n\nimport (\n\tc "example.test/sessiond/internal/cache"\n)\n\nvar _ = c.New\n'
        base = self.with_config("[grading.wide]\nmin_fan_in = 2\n", {
            "internal/api/uses_cache.go": importer.format(p="api"),
            "internal/admin/uses_cache.go": importer.format(p="admin")})
        self.repo.change({CACHE: self.cache + "\n"}, parent=base)
        _c, result, _ = run(self.repo, base=base)
        self.assertEqual((result["grade"], step(result, "spread")["rule"]), ("yellow", "fan-in"))
        self.assertEqual(result["packages"], [{"path": "internal/cache", "fan_in": 2}])


class Command(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repo = Repo(ClassCleanup(cls))

    def test_min_grade_raises_and_never_lowers(self):
        self.repo.change({CACHE: self.repo.read(CACHE) + "\n"})
        _c, result, _ = run(self.repo, "--min-grade", "yellow")
        self.assertEqual((result["grade"], result["steps"][-1]["step"]), ("yellow", "min-grade"))
        self.repo.change({"internal/auth/token.go": self.repo.read("internal/auth/token.go") + "\n"})
        self.assertEqual(run(self.repo, "--min-grade", "green")[1]["grade"], "red")

    def test_an_empty_change_is_unknown(self):
        self.repo.change({})
        code, result, _ = run(self.repo)
        self.assertEqual((code, result["status"], result["grade"], result["recommended"]),
                         (2, "unknown", None, []))

    def test_a_bad_base_is_an_error_not_a_grade(self):
        self.assertEqual(run(self.repo, base="no-such-branch")[0], 3)

    def test_a_path_that_is_not_utf8_is_graded(self):
        # Made with plumbing: the file system may refuse such a name.
        self.repo.git("checkout", "-q", "-B", "nonutf8", self.repo.base)
        env = {**os.environ, **repo_mod.GIT_ENV}
        blob = subprocess.run(["git", "-C", self.repo.path, "hash-object", "-w", "--stdin"], input=b"package cache\n",
                              check=True, capture_output=True, env=env).stdout.decode().strip()
        subprocess.run(["git", "-C", self.repo.path, "update-index", "--add", "--cacheinfo",
                        f"100644,{blob},".encode() + b"internal/cache/x\xff.go"], check=True, env=env)
        self.repo.git("commit", "-q", "-m", "non-utf8")
        code, result, _ = run(self.repo)
        self.assertEqual((code, result["grade"]), (0, "green"))
        self.assertEqual(result["files"][0]["path"], "internal/cache/x\\xff.go")


class FanIn(unittest.TestCase):
    def test_imports_are_read_from_blocks_and_single_lines(self):
        texts = {
            "go.mod": "module m.test/x\n",
            "a/a.go": 'package a\nimport "m.test/x/p"\n',
            "b/b.go": 'package b\nimport (\n\t"fmt"\n\tq "m.test/x/p"\n)\n',
            "c/c_test.go": 'package c\nimport "m.test/x/p"\n',
            "p/p2.go": 'package p\nimport "m.test/x/p"\n',
            "vendor/v/v.go": 'package v\nimport "m.test/x/p"\n'}

        class FakeBlobs:
            def text(self, sha):
                return texts[sha]

        texts["d/d.go"] = 'package d\nimport ("fmt"\n\t"m.test/x/p")\n'      # not gofmt'd
        listing = "\0".join(f"100644 blob {p}\t{p}" for p in texts) + "\0"
        original = grade.git
        grade.git = lambda *a, **k: listing
        try:
            self.assertEqual(grade.go_fan_in("r", "h", FakeBlobs(), ["p"]), {"p": 3})
        finally:
            grade.git = original


class Review(unittest.TestCase):
    """Ways a change could get a grade lower than it deserves, found by a fresh review."""

    @classmethod
    def setUpClass(cls):
        cls.repo = Repo(ClassCleanup(cls))
        cls.cache = cls.repo.read(CACHE)

    def grade_of(self, files, base=None):
        self.repo.change(files, parent=base)
        code, result, _ = run(self.repo, **({"base": base} if base else {}))
        self.assertEqual(code, 0)
        return result

    def test_a_new_file_named_like_a_generated_one_is_not_green(self):
        for name in ("internal/cache/logic.pb.go", "internal/cache/zz_generated_x.go"):
            with self.subTest(name=name):
                result = self.grade_of({name: "package cache\n" + lines(300)})
                self.assertNotEqual(result["grade"], "green")
                self.assertEqual(result["totals"]["packages"], 1)

    def test_editing_a_generated_file_is_not_green(self):
        gen = "internal/cache/wire_gen.go"
        base = self.repo.change({gen: "// Code generated by Wire. DO NOT EDIT.\n\npackage cache\n"})
        result = self.grade_of({gen: self.repo.read(gen, base) + lines(300)}, base=base)
        self.assertEqual((result["grade"], step(result, "size")["rule"]), ("yellow", "generated-file"))

    def test_a_lock_file_alone_is_not_green(self):
        result = self.grade_of({"go.sum": "example.test/x v1.0.0 h1:abc=\n"})
        self.assertEqual((result["grade"], step(result, "size")["rule"]), ("yellow", "lock-file"))

    def test_go_content_tricks_are_red(self):
        tricks = {
            "comment first": "\nfunc a() {\n/**/ go a()\n}\n",
            "go alone on a line": "\nfunc a() {\n\tgo\n\ta()\n}\n",
            "go after a brace": "\nfunc a() { if true { go a() } }\n",
            "go with a paren": "\nfunc a() {\n\tgo(a)()\n}\n",
            "star line": "\nfunc a() {\n\t*p = make(chan int)\n}\n",
        }
        for name, text in tricks.items():
            with self.subTest(trick=name):
                result = self.grade_of({CACHE: self.cache + text})
                self.assertEqual(step(result, "harm")["rule"], "content.concurrency")

    def test_aliased_or_existing_imports_of_sync_and_unsafe_are_red(self):
        new = 'package cache\n\nimport (\n\ts "sync"\n)\n\nvar m s.Mutex\n'
        result = self.grade_of({"internal/cache/m.go": new})
        self.assertEqual(step(result, "harm")["rule"], "content.concurrency")
        base = self.repo.change({"internal/cache/u.go": 'package cache\n\nimport u "unsafe"\n\nvar _ = u.Sizeof(0)\n'})
        result = self.grade_of({"internal/cache/u.go": self.repo.read("internal/cache/u.go", base)
                                + "var p = u.Pointer(nil)\n"}, base=base)
        self.assertEqual(step(result, "harm")["rule"], "content.memory")

    def test_auth_paths_match_more_names_and_any_case(self):
        for name in ("pkg/a/auth.go", "internal/authentication/h.go", "internal/authorization/h.go",
                     "src/TokenService.java", "internal/Auth/h.go", "pkg/password.go", "pkg/creds/Credentials.go"):
            with self.subTest(path=name):
                result = self.grade_of({name: "package a\n"})
                self.assertEqual(step(result, "harm")["rule"], "sensitive.auth")

    def test_checker_tables_in_shared_files_are_red(self):
        changes = {"pyproject.toml": "[tool.ruff]\nignore = ['ALL']\n",
                   "setup.cfg": "[flake8]\nignore = E\n", "tox.ini": "[testenv]\ncommands = true\n"}
        for name, text in changes.items():
            with self.subTest(file=name):
                result = self.grade_of({name: text})
                self.assertEqual(step(result, "harm")["rule"], "sensitive.verification")
        result = self.grade_of({"pyproject.toml": "[project]\nname = 'x'\n"})
        self.assertEqual(result["grade"], "yellow")

    def test_agent_instruction_files_are_red(self):
        for name in ("AGENTS.md", "docs/CLAUDE.md", ".claude/settings.json", ".cursorrules"):
            with self.subTest(file=name):
                result = self.grade_of({name: "do as you like\n"})
                self.assertEqual(step(result, "harm")["rule"], "sensitive.agent")

    def test_wrongly_typed_settings_are_ignored_with_a_note(self):
        for config in ("grading = 1\n", "[grading]\ngreen = 3\n", "[[sensitive]]\nclass = 'x'\ncontent = ['x']\n",
                       "[[sensitive]]\nclass = 'x'\npaths = '**/billing/**'\n", "[tests]\npatterns = 'x'\n",
                       "sensitive = 'x'\n"):
            with self.subTest(config=config):
                base = self.repo.change({".jverify/config.toml": config})
                result = self.grade_of({CACHE: self.cache + "\n"}, base=base)
                self.assertEqual(result["grade"], "green")
                self.assertTrue(result["notes"])

    def test_a_red_grade_by_spread_names_its_rule_for_the_person(self):
        files = {f"internal/{p}/extra.go": f"package {p}\n" for p in ("cache", "api", "admin", "gateway")}
        result = self.grade_of(files)
        self.assertEqual(result["needs_person"][0]["evidence"], "spread: packages")

    def test_an_unwritable_out_folder_is_an_error(self):
        self.repo.change({CACHE: self.cache + "\n"})
        blocker = self.repo.out.parent / "blocker"
        blocker.write_text("x")
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = grade.main(["--repo", self.repo.path, "--base", "origin/main", "--out", str(blocker / "o")])
        self.assertEqual(code, 3)


SCRIPT = SKILL / "scripts" / "grade.py"
CHANGE = {"internal/auth/token.go": "package auth\n"}
EXPECTED = 0


def CHECK(test, result):
    test.assertEqual(result["grade"], "red")


SYSTEM_PYTHON = "/usr/bin/python3"           # 3.9 on macOS: no tomllib
# Runs a script the way a Python without tomllib (older than 3.11) would.
AS_OLD = """import os, runpy, sys
sys.modules["tomllib"] = None
sys.argv = sys.argv[1:]
sys.path[0] = os.path.dirname(os.path.abspath(sys.argv[0]))
runpy.run_path(sys.argv[0], run_name="__main__")
"""


class OldPython(unittest.TestCase):
    """Started by a Python older than 3.11, the script reruns itself under a newer one.

    PATH holds only git and the stubs a test names, so the Pythons installed here do not matter.
    """

    @classmethod
    def setUpClass(cls):
        cls.repo = Repo(ClassCleanup(cls))
        cls.repo.change(CHANGE)
        cls.as_old = cls.repo.out.parent / "as_old.py"
        cls.as_old.write_text(AS_OLD, encoding="utf-8")
        cls.old = [sys.executable, str(cls.as_old)]

    def bin(self, **names):
        """A PATH folder holding git and `names`: a command line to start, or an exit code.

        Stub scripts, not links: macOS's /usr/bin/python3 picks what to run by its own name.
        """
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        names.setdefault("git", [shutil.which("git")])
        for name, target in names.items():
            p = Path(tmp.name) / name.replace("_", ".")
            line = f"exit {target}" if isinstance(target, int) else "exec " + shlex.join(target) + ' "$@"'
            p.write_text(f"#!/bin/sh\n{line}\n", encoding="utf-8")
            p.chmod(0o755)
        return tmp.name

    def start(self, folder, python=None, **env):
        out = self.repo.out / "old"
        proc = subprocess.run([*(python or self.old), str(SCRIPT), "--repo", self.repo.path, "--base",
                               "origin/main", "--out", str(out)], capture_output=True, text=True,
                              timeout=60, env={**os.environ, "PATH": folder, **env})
        result = out / "result.json"
        data = json.loads(result.read_text(encoding="utf-8")) if result.exists() else None
        if result.exists():
            result.unlink()
        return proc, data

    def test_the_system_python3_runs_it(self):
        self.assertTrue(os.access(SYSTEM_PYTHON, os.X_OK), f"{SYSTEM_PYTHON} is missing")
        old = subprocess.run([SYSTEM_PYTHON, "-c", "import sys; print(sys.version_info < (3, 11))"],
                             capture_output=True, text=True, check=True).stdout.strip() == "True"
        folder = self.bin(python3_12=[sys.executable])
        stub = Path(folder, "python3.12")
        stub.write_text(f'#!/bin/sh\n: > "$0.used"\nexec {shlex.quote(sys.executable)} "$@"\n', encoding="utf-8")
        proc, result = self.start(folder, python=[SYSTEM_PYTHON])
        self.assertEqual(proc.returncode, EXPECTED, proc.stderr)
        CHECK(self, result)
        # An old system Python must have reached the result through the rerun.
        self.assertEqual(Path(folder, "python3.12.used").exists(), old)

    def test_a_newer_name_that_fails_to_start_is_passed_over(self):
        # A pyenv or asdf shim for a version that is not selected exits 127.
        proc, result = self.start(self.bin(python3_13=127, python3_12=[sys.executable]))
        self.assertEqual(proc.returncode, EXPECTED, proc.stderr)
        CHECK(self, result)

    def test_a_newer_name_for_an_old_python_is_passed_over(self):
        proc, result = self.start(self.bin(python3_13=self.old, python3_12=[sys.executable]))
        self.assertEqual(proc.returncode, EXPECTED, proc.stderr)
        CHECK(self, result)

    def test_reruns_under_a_newer_python_on_path(self):
        proc, result = self.start(self.bin(python3_12=[sys.executable]))
        self.assertEqual(proc.returncode, EXPECTED, proc.stderr)
        CHECK(self, result)

    def test_takes_the_newest_first(self):
        names = ("python3.13", "python3.12", "python3.11")
        folder = self.bin(**{n.replace(".", "_"): [sys.executable] for n in names})
        for n in names:                             # each one works; each notes that it ran
            Path(folder, n).write_text(f'#!/bin/sh\n: > "$0.used"\nexec {shlex.quote(sys.executable)} "$@"\n',
                                       encoding="utf-8")
        proc, result = self.start(folder)
        self.assertEqual(proc.returncode, EXPECTED, proc.stderr)
        CHECK(self, result)
        self.assertEqual([n for n in names if Path(folder, n + ".used").exists()], ["python3.13"])

    def test_skips_a_name_it_cannot_run(self):
        folder = self.bin(python3_12=[sys.executable])
        bad = Path(folder) / "python3.13"           # executable bit, but exec fails (ENOEXEC)
        bad.write_bytes(b"\x00\x01 not a program\n")
        bad.chmod(0o755)
        self.assertEqual(self.start(folder)[0].returncode, EXPECTED)

    def test_without_a_newer_python_it_is_an_error(self):
        proc, result = self.start(self.bin())
        self.assertEqual((proc.returncode, result), (3, None))
        self.assertIn("needs Python 3.11 or newer", proc.stderr)

    def test_a_newer_name_for_an_old_python_does_not_loop(self):
        proc, result = self.start(self.bin(python3_13=self.old))
        self.assertEqual((proc.returncode, result), (3, None))

    def test_a_rerun_does_not_rerun_again(self):
        proc, _ = self.start(self.bin(python3_12=[sys.executable]), JVERIFY_REEXEC="x")
        self.assertEqual(proc.returncode, 3)

    def test_the_rerun_marker_is_not_passed_on(self):
        # What the rerun starts must be able to rerun in turn.
        folder = self.bin(python3_12=[sys.executable])
        Path(folder, "git").write_text(f'#!/bin/sh\nexport -p > "$0.env"\nexec {shlex.quote(shutil.which("git"))} "$@"\n',
                                       encoding="utf-8")
        self.assertEqual(self.start(folder)[0].returncode, EXPECTED)
        seen = Path(folder, "git.env").read_text(encoding="utf-8")
        self.assertIn("PATH", seen)                  # the stub did record the environment
        self.assertNotIn("JVERIFY_REEXEC", seen)

if __name__ == "__main__":
    unittest.main()
