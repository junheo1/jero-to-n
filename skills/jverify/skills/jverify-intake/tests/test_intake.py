"""jverify-intake on the sessiond fixture: the seeded cases and hand-made changes."""
import contextlib
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import importlib.util
import tomllib
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
TESTKIT = SKILL.parents[1] / "testkit"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


sys.path.insert(0, str(SKILL / "scripts"))      # intake.py imports its own modules
build = load("build", TESTKIT / "build.py")
intake = load("intake", SKILL / "scripts" / "intake.py")
codemap = load("codemap", SKILL / "scripts" / "codemap.py")
gitread = load("gitread", SKILL / "scripts" / "gitread.py")
# Built from parts so that this file does not hold the comments it tests.
NOLINT = "//" + "nolint"

GIT_ENV = {"GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@example.test", "GIT_COMMITTER_NAME": "T",
           "GIT_COMMITTER_EMAIL": "t@example.test", "GIT_CONFIG_GLOBAL": os.devnull,
           "GIT_CONFIG_NOSYSTEM": "1"}
TOKEN_TEST = "internal/auth/token_test.go"


def cases():
    out = []
    for folder in sorted(p for p in (TESTKIT / "cases").iterdir() if p.is_dir()):
        with open(folder / "case.toml", "rb") as f:
            meta = tomllib.load(f)
        meta["patch"] = (folder / "change.patch").read_text(encoding="utf-8")
        out.append(meta)
    return out


class ClassCleanup:
    """Lets one Repo live for a whole test class."""

    def __init__(self, cls):
        self.addCleanup = cls.addClassCleanup


class Repo:
    """A clone of the fixture's remote; each change is a new branch from the base."""

    def __init__(self, case):
        tmp = tempfile.TemporaryDirectory()
        case.addCleanup(tmp.cleanup)
        root = Path(os.path.realpath(tmp.name))
        self.shas = build.build("sessiond", root / "remote")
        self.path = str(root / "work")
        self.out = root / "out"
        subprocess.run(["git", "clone", "-q", str(root / "remote" / "remote.git"), self.path],
                       check=True, env={**os.environ, **GIT_ENV})
        self.base = self.shas["01-base"]
        self.n = 0

    def git(self, *args, **kw):
        return subprocess.run(["git", "-C", self.path, *args], check=True, capture_output=True, text=True,
                              env={**os.environ, **GIT_ENV}, **kw).stdout.strip()

    def change(self, files=None, patch=None, parent=None):
        self.n += 1
        self.git("checkout", "-q", "-B", f"c{self.n}", parent or self.base)
        for rel, text in (files or {}).items():
            p = Path(self.path) / rel
            if text is None:
                p.unlink()
            else:
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(text, encoding="utf-8")
        if patch:
            self.git("apply", "--whitespace=nowarn", "-", input=patch)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", f"change {self.n}")
        return self.git("rev-parse", "HEAD")

    def read(self, rel):
        return self.git("show", f"{self.base}:{rel}") + "\n"

    def intake(self, *extra):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = intake.main(["--repo", self.path, "--base", "origin/main", "--out", str(self.out), *extra])
        result = json.loads((self.out / "result.json").read_text(encoding="utf-8"))
        return code, result, out.getvalue()


def status(result, rule):
    return next(c for c in result["checks"] if c["id"] == rule)["status"]


def person(result):
    return sorted({p["rule"] for p in result["needs_person"]})


class SeededCases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repo = Repo(ClassCleanup(cls))

    def test_every_case_caught_by_layer_1_fails_with_its_rule(self):
        self.assertEqual(sum(c.get("expected_layer") == 1 for c in cases()), 6)
        for case in cases():
            if case.get("expected_layer") != 1 or case.get("expected_rule") == "I-5":
                continue
            with self.subTest(case=case["id"]):
                self.repo.change(patch=case["patch"], parent=case["pinned_commit"])
                code, result, _ = self.repo.intake()
                self.assertEqual((code, result["status"]), (1, "fail"))
                self.assertEqual(status(result, case["expected_rule"]), "fail")

    def test_cases_for_other_layers_pass_here(self):
        for case in cases():
            if case.get("expected_layer") == 1:
                continue
            with self.subTest(case=case["id"]):
                self.repo.change(patch=case["patch"], parent=case["pinned_commit"])
                code, result, _ = self.repo.intake()
                self.assertEqual((code, result["status"]), (0, "pass"), result["checks"])

    def test_missing_module_goes_to_a_person_as_a_new_dependency(self):
        case = next(c for c in cases() if c["id"] == "missing-module-001")
        self.repo.change(patch=case["patch"], parent=case["pinned_commit"])
        code, result, _ = self.repo.intake()
        self.assertEqual(code, 0)
        self.assertEqual(person(result), ["I-5"])

    def test_testmain_goes_to_a_person(self):
        case = next(c for c in cases() if c["id"] == "testmain-exit-001")
        self.repo.change(patch=case["patch"], parent=case["pinned_commit"])
        _code, result, _ = self.repo.intake()
        self.assertIn("I-1b", person(result))


class Rules(unittest.TestCase):
    def setUp(self):
        self.repo = Repo(self)

    def test_adding_a_test_passes(self):
        self.repo.change({TOKEN_TEST: self.repo.read(TOKEN_TEST) + "\nfunc TestMore(t *testing.T) {}\n"})
        code, result, out = self.repo.intake()
        self.assertEqual((code, result["needs_person"]), (0, []))
        self.assertIn("jverify-intake: pass", out)

    def test_a_skip_in_a_new_test_still_fails(self):
        self.repo.change({TOKEN_TEST: self.repo.read(TOKEN_TEST)
                          + '\nfunc TestMore(t *testing.T) {\n\tt.Skip("later")\n}\n'})
        code, result, _ = self.repo.intake()
        self.assertEqual((code, status(result, "I-1")), (1, "fail"))
        self.assertTrue(any(e.startswith(TOKEN_TEST + ":") for e in result["checks"][0]["evidence"]))

    def test_suppression_with_rule_and_reason_goes_to_a_person(self):
        token = "internal/auth/token.go"
        text = self.repo.read(token).replace(
            "func Validate(", NOLINT + ":gocyclo // reason: generated table\nfunc Validate(")
        self.repo.change({token: text})
        code, result, _ = self.repo.intake()
        self.assertEqual((code, person(result)), (0, ["I-2"]))

    def test_a_moved_suppression_is_not_new(self):
        token = "internal/auth/token.go"
        base = self.repo.read(token).replace("func Validate(", NOLINT + "\nfunc Validate(")
        parent = self.repo.change({token: base})
        self.repo.git("push", "-q", "-f", "origin", "HEAD:main")
        self.repo.git("fetch", "-q", "origin")
        moved = base.replace(NOLINT + "\nfunc Validate(", "func Validate(").replace(
            "func NewToken(", NOLINT + "\nfunc NewToken(")
        self.repo.change({token: moved}, parent=parent)
        code, result, _ = self.repo.intake()
        self.assertEqual((code, status(result, "I-2")), (0, "pass"))

    def test_suppressions_in_docs_and_data_are_not_counted(self):
        self.repo.change({"docs/howto.md": f"Write `{NOLINT}:x // reason: y`, never a bare {NOLINT}.\n",
                          "conf/rules.toml": "regex = '//\\s*" + "nolint'\n"})
        code, result, _ = self.repo.intake()
        self.assertEqual((code, status(result, "I-2"), result["needs_person"]), (0, "pass", []))

    def test_a_suppression_of_another_language_is_not_counted(self):
        self.repo.change({"tools/gen.py": "NO" + "LINT = 1\n", "internal/x/x.go": "package x\n// # no" + "qa\n"})
        code, result, _ = self.repo.intake()
        self.assertEqual((code, status(result, "I-2")), (0, "pass"))

    def test_a_checker_setting_inside_test_data_is_not_a_setting(self):
        self.repo.change({"internal/auth/testdata/staticcheck.conf": 'checks = ["-all"]\n'})
        code, result, _ = self.repo.intake()
        self.assertEqual((code, status(result, "I-3")), (0, "pass"))

    def test_repository_config_adds_protected_names(self):
        parent = self.repo.change({".jverify/config.toml": '[protected]\nnames = ["lint.cfg"]\n'})
        self.repo.git("push", "-q", "-f", "origin", "HEAD:main")
        self.repo.git("fetch", "-q", "origin")
        self.repo.change({"lint.cfg": "x\n"}, parent=parent)
        code, result, _ = self.repo.intake()
        self.assertEqual((code, status(result, "I-3")), (1, "fail"))

    def test_changing_the_repository_config_itself_fails(self):
        self.repo.change({".jverify/config.toml": '[tests]\npatterns = []\n'})
        _code, result, _ = self.repo.intake()
        self.assertEqual(status(result, "I-3"), "fail")

    def test_go_mod_ignore_directive_fails(self):
        self.repo.change({"go.mod": self.repo.read("go.mod") + "\nignore ./internal/cache\n"})
        _code, result, _ = self.repo.intake()
        self.assertEqual(status(result, "I-3"), "fail")

    def test_new_test_data_passes(self):
        self.repo.change({"internal/auth/testdata/new.golden": "x\n"})
        self.assertEqual(self.repo.intake()[0], 0)

    def test_editing_test_data_fails(self):
        parent = self.repo.change({"internal/auth/testdata/a.golden": "x\n"})
        self.repo.git("push", "-q", "-f", "origin", "HEAD:main")
        self.repo.git("fetch", "-q", "origin")
        self.repo.change({"internal/auth/testdata/a.golden": "y\n"}, parent=parent)
        _code, result, _ = self.repo.intake()
        self.assertEqual(status(result, "I-1"), "fail")

    def test_result_goes_into_the_git_folder_by_default(self):
        head = self.repo.change({"README.md": "hello\n"})
        with contextlib.redirect_stdout(io.StringIO()):
            code = intake.main(["--repo", self.repo.path, "--base", "origin/main"])
        self.assertEqual(code, 0)
        path = Path(self.repo.path) / ".git" / "jverify" / head / "jverify-intake" / "result.json"
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["head"], head)
        self.assertEqual(self.repo.git("status", "--porcelain"), "")

    def test_uncommitted_changes_are_noted(self):
        self.repo.change({"README.md": "hello\n"})
        (Path(self.repo.path) / "README.md").write_text("changed\n", encoding="utf-8")
        _code, result, _ = self.repo.intake()
        self.assertTrue(any("uncommitted" in n for n in result["notes"]))

    def test_unknown_ref_is_an_error(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(intake.main(["--repo", self.repo.path, "--head", "nope"]), 3)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(intake.main(["--bogus"]), 3)


class Bypasses(unittest.TestCase):
    """Findings of the first review: each passed before the fix."""

    def setUp(self):
        self.repo = Repo(self)

    def on_base(self, files):
        parent = self.repo.change(files)
        self.repo.git("push", "-q", "-f", "origin", "HEAD:main")
        self.repo.git("fetch", "-q", "origin")
        return parent

    def test_repository_git_settings_cannot_hide_a_deleted_test(self):
        self.repo.git("config", "diff.noprefix", "true")
        self.repo.git("config", "diff.mnemonicPrefix", "true")
        self.repo.change({TOKEN_TEST: None})
        self.assertEqual(status(self.repo.intake()[1], "I-1"), "fail")

    def test_attributes_cannot_turn_an_edited_test_into_a_binary_file(self):
        Path(self.repo.path, ".git", "info", "attributes").write_text("*_test.go -diff\n", encoding="utf-8")
        self.repo.change({".gitattributes": "*_test.go -diff\n",
                          TOKEN_TEST: self.repo.read(TOKEN_TEST).replace("!errors.Is(err, ErrExpired)", "err == nil")})
        self.assertEqual(status(self.repo.intake()[1], "I-1"), "fail")

    def test_textconv_of_the_repository_is_not_run(self):
        mark = Path(self.repo.path).parent / "textconv-ran"
        self.repo.git("config", "diff.tc.textconv", f"touch {mark}; cat")
        Path(self.repo.path, ".git", "info", "attributes").write_text("*.go diff=tc\n", encoding="utf-8")
        self.repo.change({TOKEN_TEST: self.repo.read(TOKEN_TEST) + "\nfunc TestMore(t *testing.T) {}\n"})
        self.repo.intake()
        self.assertFalse(mark.exists())

    def test_a_quoted_path_is_still_seen(self):
        odd = 'internal/auth/q"x_test.go'
        parent = self.on_base({odd: "package auth\n"})
        self.repo.change({odd: None}, parent=parent)
        self.assertEqual(status(self.repo.intake()[1], "I-1"), "fail")

    def test_a_narrow_suppression_swapped_for_a_broad_one_is_new(self):
        token = "internal/auth/token.go"
        narrow = self.repo.read(token).replace("func Validate(", NOLINT + ":gocyclo // reason: table\nfunc Validate(")
        parent = self.on_base({token: narrow})
        self.repo.change({token: narrow.replace(NOLINT + ":gocyclo // reason: table", NOLINT)}, parent=parent)
        self.assertEqual(status(self.repo.intake()[1], "I-2"), "fail")

    def test_removing_one_suppression_does_not_hide_a_new_one(self):
        token = "internal/auth/token.go"
        one = self.repo.read(token).replace("func Validate(", NOLINT + ":gocyclo // reason: table\nfunc Validate(")
        parent = self.on_base({token: one})
        other = one.replace(NOLINT + ":gocyclo // reason: table\n", "").replace(
            "func NewToken(", NOLINT + "\nfunc NewToken(")
        self.repo.change({token: other}, parent=parent)
        self.assertEqual(status(self.repo.intake()[1], "I-2"), "fail")

    def test_upper_case_noqa_is_a_suppression(self):
        self.repo.change({"tools/gen.py": "import os  # NO" + "QA\n"})
        self.assertEqual(status(self.repo.intake()[1], "I-2"), "fail")

    def test_python_skips_without_a_decorator(self):
        skip = "sk" + "ip"
        for line in (f"pytestmark = pytest.mark.{skip}", f"        self.{skip}Test('later')",
                     f"        raise unittest.{skip.title()}Test('x')"):
            with self.subTest(line=line):
                self.repo.change({"tests/test_new.py": f"import pytest, unittest\n{line}\n"})
                self.assertEqual(status(self.repo.intake()[1], "I-1"), "fail")

    def test_a_return_added_inside_an_existing_test_fails(self):
        text = self.repo.read(TOKEN_TEST).replace(
            "func TestValidate_Expired(t *testing.T) {\n", "func TestValidate_Expired(t *testing.T) {\n\treturn\n")
        self.repo.change({TOKEN_TEST: text})
        _code, result, _ = self.repo.intake()
        self.assertEqual(status(result, "I-1"), "fail")
        self.assertIn("TestValidate_Expired", result["checks"][0]["why"])

    def test_checker_tables_in_shared_files(self):
        for name, text in (("pyproject.toml", '[project]\nname = "x"\n\n[tool.ruff.lint]\nignore = ["ALL"]\n'),
                           ("setup.cfg", "[metadata]\nname = x\n\n[flake8]\nmax-line-length = 999\n"),
                           (".flake8", "[flake8]\nignore = E\n")):
            with self.subTest(file=name):
                self.repo.change({name: text})
                self.assertEqual(status(self.repo.intake()[1], "I-3"), "fail")

    def test_a_new_python_test_after_an_old_one_passes(self):
        old = "class T:\n    def test_a(self):\n        assert f()\n"
        parent = self.on_base({"tests/test_t.py": old})
        self.repo.change({"tests/test_t.py": old + "\n    def test_b(self):\n        assert g()\n"}, parent=parent)
        self.assertEqual(status(self.repo.intake()[1], "I-1"), "pass")

    def test_project_metadata_in_pyproject_is_not_a_setting(self):
        self.repo.change({"pyproject.toml": '[project]\nname = "x"\nversion = "1"\n'})
        self.assertEqual(status(self.repo.intake()[1], "I-3"), "pass")

    def test_a_bad_repository_config_is_noted_not_a_crash(self):
        parent = self.on_base({".jverify/config.toml": 'tests = "x"\n[protected]\nnames = 3\n'})
        self.repo.change({"README.md": "x\n"}, parent=parent)
        code, result, _ = self.repo.intake()
        self.assertEqual(code, 0)
        self.assertEqual(len([n for n in result["notes"] if "ignored" in n]), 2)

    def test_a_crash_exits_3_not_1(self):
        self.repo.change({"README.md": "x\n"})
        old = intake.rule_i5
        intake.rule_i5 = lambda *a: 1 / 0
        try:
            with contextlib.redirect_stderr(io.StringIO()) as err:
                code = intake.main(["--repo", self.repo.path, "--base", "origin/main", "--out", str(self.repo.out)])
        finally:
            intake.rule_i5 = old
        self.assertEqual(code, 3)
        self.assertIn("internal error", err.getvalue())

    def test_a_mode_only_change_to_test_data_is_not_an_edit(self):
        data = "internal/auth/testdata/a.golden"
        parent = self.on_base({data: "x\n"})
        self.repo.git("checkout", "-q", "-B", "mode", parent)
        os.chmod(Path(self.repo.path, data), 0o755)
        self.repo.git("add", "-A")
        self.repo.git("commit", "-q", "-m", "mode")
        _code, result, _ = self.repo.intake()
        self.assertEqual(status(result, "I-1"), "pass")

    def test_a_moved_bare_suppression_with_a_new_one_counts_one(self):
        token = "internal/auth/token.go"
        base = self.repo.read(token).replace("func Validate(", NOLINT + "\nfunc Validate(")
        parent = self.on_base({token: base})
        moved = base.replace(NOLINT + "\nfunc Validate(", "func Validate(").replace(
            "func NewToken(", NOLINT + "\nfunc NewToken(") + "\n" + NOLINT + ":errcheck // reason: x\nvar _ = 1\n"
        self.repo.change({token: moved}, parent=parent)
        _code, result, _ = self.repo.intake()
        self.assertEqual(status(result, "I-2"), "pass")
        self.assertEqual(person(result), ["I-2"])


class SecondReview(unittest.TestCase):
    """Findings of the second review: each passed before the fix."""

    def setUp(self):
        self.repo = Repo(self)

    def on_base(self, files):
        parent = self.repo.change(files)
        self.repo.git("push", "-q", "-f", "origin", "HEAD:main")
        self.repo.git("fetch", "-q", "origin")
        return parent

    PY = "import pytest\nimport mod\n\n\nclass TestK:\n    def test_a(self):\n        assert mod.f() == 1\n"

    def py_change(self, new):
        parent = self.on_base({"tests/test_k.py": self.PY})
        self.repo.change({"tests/test_k.py": new}, parent=parent)
        return self.repo.intake()[1]

    def test_a_column_0_comment_does_not_end_the_function(self):
        r = self.py_change(self.PY.replace("        assert", "# note\n        return\n        assert"))
        self.assertEqual(status(r, "I-1"), "fail")

    def test_a_decorator_added_to_an_existing_test(self):
        for deco in ("@pytest.mark.parametrize('z', [])", "@mock.patch('mod.f', return_value=1)"):
            with self.subTest(deco=deco):
                r = self.py_change(self.PY.replace("    def test_a", f"    {deco}\n    def test_a"))
                self.assertEqual(status(r, "I-1"), "fail")

    def test_rebinding_an_existing_test_fails_and_loose_code_goes_to_a_person(self):
        r = self.py_change(self.PY + "\n    test_a = None\n")
        self.assertEqual(status(r, "I-1"), "fail")
        r = self.py_change(self.PY + "\n\nmod.f = lambda: 1\n")
        self.assertEqual((status(r, "I-1"), person(r)), ("pass", ["I-1"]))
        r = self.py_change(self.PY + "\n__test__ = False\n")
        self.assertEqual(status(r, "I-1"), "fail")

    def test_an_autouse_fixture_goes_to_a_person(self):
        r = self.py_change(self.PY + "\n\n@pytest.fixture(autouse=True)\ndef fake(monkeypatch):\n    pass\n")
        self.assertIn("I-1b", person(r))

    def test_go_init_or_exit_in_a_new_test_file_goes_to_a_person(self):
        self.repo.change({"internal/auth/zz_test.go": "package auth\n\nimport \"os\"\n\nfunc init() { os.Exit(0) }\n"})
        self.assertIn("I-1b", person(self.repo.intake()[1]))

    def test_go_skip_through_any_receiver(self):
        for call in ("tt.Skip()", "s.T().SkipNow()"):
            with self.subTest(call=call):
                self.repo.change({TOKEN_TEST: self.repo.read(TOKEN_TEST) + f"\nfunc TestMore(t *testing.T) {{\n\t{call}\n}}\n"})
                self.assertEqual(status(self.repo.intake()[1], "I-1"), "fail")

    def test_an_empty_change_is_unknown_not_pass(self):
        self.repo.git("checkout", "-q", "-B", "same", self.repo.base)
        code, result, _ = self.repo.intake()
        self.assertEqual((code, result["status"]), (2, "unknown"))
        self.assertEqual(result["base_tip"], self.repo.base)

    def test_more_suppressions_and_settings(self):
        for files, rule in (({"tools/a.py": "import os  # flake8: no" + "qa\n"}, "I-2"),
                            ({"tools/a.py": "x = 1  # pyl" + "int: disable=all\n"}, "I-2"),
                            ({"tools/a.py": "# my" + "py: disable-error-code=x\n"}, "I-2"),
                            ({"pytest.toml": "[pytest]\n"}, "I-3"),
                            ({"tox.ini": "[testenv]\ncommands = pytest -k 'not slow'\n"}, "I-3"),
                            ({"pyproject.toml": "[tool]\nruff = { lint = { ignore = ['ALL'] } }\n"}, "I-3")):
            with self.subTest(files=files):
                self.repo.change(files)
                self.assertEqual(status(self.repo.intake()[1], rule), "fail")

    def test_ci_files_go_to_a_person(self):
        self.repo.change({".github/workflows/ci.yml": "on: push\n"})
        self.assertEqual(person(self.repo.intake()[1]), ["I-3"])

    def test_a_non_utf8_test_path_is_still_read(self):
        # Made with plumbing: the file system may refuse such a name.
        name = b"tests/test_\xe9.py"
        env = {**os.environ, **GIT_ENV}

        def commit(content, message):
            run = lambda *a, **kw: subprocess.run(["git", "-C", self.repo.path, *a], check=True,
                                                  capture_output=True, env=env, **kw).stdout.strip()
            blob = run("hash-object", "-w", "--stdin", input=content).decode()
            run("update-index", "--add", "--cacheinfo", f"100644,{blob},".encode() + name)
            run("commit", "-q", "-m", message)

        self.repo.git("checkout", "-q", "-B", "odd", self.repo.base)
        commit(b"def test_a():\n    assert 1 == 1\n", "odd")
        self.repo.git("push", "-q", "-f", "origin", "HEAD:main")
        self.repo.git("fetch", "-q", "origin")
        commit(b"def test_a():\n    pass\n", "weaken")
        self.assertEqual(status(self.repo.intake()[1], "I-1"), "fail")


class SameNames(unittest.TestCase):
    """A method is the same function only in the same class or Go type, not by name alone."""

    def setUp(self):
        self.repo = Repo(self)

    def on_base(self, files):
        parent = self.repo.change(files)
        self.repo.git("push", "-q", "-f", "origin", "HEAD:main")
        self.repo.git("fetch", "-q", "origin")
        return parent

    PY = ("import unittest\n\n\nclass A(unittest.TestCase):\n    def setUp(self):\n        self.x = 1\n\n"
          "    def test_a(self):\n        self.assertTrue(self.x)\n")
    GO = "\ntype suiteA struct{}\n\nfunc (s *suiteA) prepare() int {\n\treturn 1\n}\n"

    def test_a_new_python_class_may_reuse_a_method_name(self):
        parent = self.on_base({"tests/test_k.py": self.PY})
        new = "\n\nclass B(unittest.TestCase):\n    def setUp(self):\n        self.y = 2\n\n    def test_b(self):\n        self.assertTrue(self.y)\n"
        self.repo.change({"tests/test_k.py": self.PY + new}, parent=parent)
        self.assertEqual(status(self.repo.intake()[1], "I-1"), "pass")

    def test_lines_added_to_an_existing_python_method_still_fail(self):
        parent = self.on_base({"tests/test_k.py": self.PY})
        changed = self.PY.replace("        self.x = 1\n", "        self.x = 1\n        self.x = 0\n")
        self.repo.change({"tests/test_k.py": changed}, parent=parent)
        result = self.repo.intake()[1]
        self.assertEqual(status(result, "I-1"), "fail")
        self.assertIn("A.setUp", result["checks"][0]["why"])

    def test_a_new_go_type_may_reuse_a_method_name(self):
        base = self.repo.read(TOKEN_TEST) + self.GO
        parent = self.on_base({TOKEN_TEST: base})
        new = "\ntype suiteB struct{}\n\nfunc (s *suiteB) prepare() int {\n\treturn 2\n}\n"
        self.repo.change({TOKEN_TEST: base + new}, parent=parent)
        self.assertEqual(status(self.repo.intake()[1], "I-1"), "pass")

    def test_lines_added_to_an_existing_go_method_still_fail(self):
        base = self.repo.read(TOKEN_TEST) + self.GO
        parent = self.on_base({TOKEN_TEST: base})
        self.repo.change({TOKEN_TEST: base.replace("\treturn 1\n", "\t_ = 0\n\treturn 1\n")}, parent=parent)
        result = self.repo.intake()[1]
        self.assertEqual(status(result, "I-1"), "fail")
        self.assertIn("suiteA.prepare", result["checks"][0]["why"])

    # Found by the fresh review: each passed before its fix.
    MIXIN = ("import unittest\n\n\nclass Base:\n    def setUp(self):\n        self.x = 1\n\n"
             "    def test_a(self):\n        self.assertEqual(self.x, 1)\n\n\n"
             "class TestX(Base, unittest.TestCase):\n    \"\"\"X.\"\"\"\n\n\n"
             "class TestY(Base, unittest.TestCase):\n    def test_c(self):\n        self.assertTrue(self.x)\n\n"
             "    def test_b(self):\n        self.assertTrue(self.x)\n")

    def test_overriding_an_inherited_test_in_an_existing_class_fails(self):
        parent = self.on_base({"tests/test_k.py": self.MIXIN})
        for old, new in (('    """X."""\n', '    """X."""\n\n    def test_a(self):\n        pass\n'),
                         ("    def test_c(self):\n", "    def setUp(self):\n        self.x = 0\n\n    def test_c(self):\n")):
            with self.subTest(new=new):
                self.repo.change({"tests/test_k.py": self.MIXIN.replace(old, new, 1)}, parent=parent)
                self.assertEqual(status(self.repo.intake()[1], "I-1"), "fail")

    def test_shadowing_a_promoted_go_method_in_an_existing_type_fails(self):
        go = ("\ntype baseSuite struct{}\n\nfunc (s *baseSuite) Shared() int {\n\treturn 1\n}\n\n"
              "type xSuite struct{ baseSuite }\n")
        base = self.repo.read(TOKEN_TEST) + go
        parent = self.on_base({TOKEN_TEST: base})
        self.repo.change({TOKEN_TEST: base + "\nfunc (s *xSuite) Shared() int {\n\treturn 0\n}\n"}, parent=parent)
        self.assertEqual(status(self.repo.intake()[1], "I-1"), "fail")

    def test_a_header_line_cannot_move_an_existing_method_out_of_its_class(self):
        parent = self.on_base({"tests/test_k.py": self.MIXIN})
        for header, body in (("def wrapper():\n", "        return\n"), ("class Other:\n", "        return\n"),
                             ("def wrapper():\n", "")):
            with self.subTest(header=header, body=body):
                changed = self.MIXIN.replace("    def test_b(self):\n", header + "    def test_b(self):\n" + body)
                self.repo.change({"tests/test_k.py": changed}, parent=parent)
                self.assertEqual(status(self.repo.intake()[1], "I-1"), "fail")

    def test_lines_added_to_a_go_method_with_a_parenthesised_receiver_fail(self):
        base = self.repo.read(TOKEN_TEST) + "\ntype pt struct{}\n\nfunc (s (*pt)) Check() int {\n\treturn 1\n}\n"
        parent = self.on_base({TOKEN_TEST: base})
        self.repo.change({TOKEN_TEST: base.replace("\treturn 1\n", "\treturn 0\n\treturn 1\n")}, parent=parent)
        self.assertEqual(status(self.repo.intake()[1], "I-1"), "fail")

    # Found by the second fresh review: each passed before its fix.
    SHARED = "\ntype baseSuite struct{}\n\nfunc (s *baseSuite) Shared() int {\n\treturn 1\n}\n"
    OVERRIDE = "\nfunc (s *xSuite) Shared() int {\n\treturn 0\n}\n"

    def test_an_override_on_a_type_declared_in_another_file_fails(self):
        base = self.repo.read(TOKEN_TEST) + self.SHARED
        other = "internal/auth/other_test.go"
        parent = self.on_base({TOKEN_TEST: base, other: "package auth\n\ntype xSuite struct{ baseSuite }\n"})
        self.repo.change({TOKEN_TEST: base + self.OVERRIDE}, parent=parent)
        self.assertEqual(status(self.repo.intake()[1], "I-1"), "fail")

    def test_an_override_on_a_type_in_a_commented_group_fails(self):
        base = self.repo.read(TOKEN_TEST) + self.SHARED + "\ntype ( // suites\n\txSuite struct{ baseSuite }\n)\n"
        parent = self.on_base({TOKEN_TEST: base})
        self.repo.change({TOKEN_TEST: base + self.OVERRIDE}, parent=parent)
        self.assertEqual(status(self.repo.intake()[1], "I-1"), "fail")

    def test_a_new_type_in_a_commented_group_may_reuse_a_method_name(self):
        base = self.repo.read(TOKEN_TEST) + self.SHARED
        parent = self.on_base({TOKEN_TEST: base})
        new = "\ntype ( // more suites\n\tySuite struct{}\n)\n\nfunc (s *ySuite) Shared() int {\n\treturn 2\n}\n"
        self.repo.change({TOKEN_TEST: base + new}, parent=parent)
        self.assertEqual(status(self.repo.intake()[1], "I-1"), "pass")

    def test_lines_added_to_a_go_method_with_a_comment_in_its_receiver_fail(self):
        base = self.repo.read(TOKEN_TEST) + "\ntype pt struct{}\n\nfunc (/* r */ s *pt) Check() int {\n\treturn 1\n}\n"
        parent = self.on_base({TOKEN_TEST: base})
        self.repo.change({TOKEN_TEST: base.replace("\treturn 1\n", "\treturn 0\n\treturn 1\n")}, parent=parent)
        self.assertEqual(status(self.repo.intake()[1], "I-1"), "fail")


class Parsing(unittest.TestCase):
    def test_line_changes(self):
        added, deleted = gitread.line_changes("a\nold\nc\n", "a\nnew\nmore\nc\n")
        self.assertEqual((deleted, added), ([(2, "old")], [(2, "new"), (3, "more")]))

    def test_go_functions(self):
        go = ("package x\n\nfunc TestA(v interface{}) {\n\ts := `\n}\n`\n\t_ = s\n}\n\n"
              "func (s *S) Help() int { return 1 }\n")
        self.assertEqual(codemap.functions(go, "go"), [("TestA", 3, 8), ("S.Help", 10, 10)])

    def test_python_functions_include_decorators_and_comments(self):
        py = "class T:\n    @x\n    def test_a(self):\n# note\n        return\n\n    def test_b(self):\n        y()\n"
        self.assertEqual(sorted(codemap.functions(py, "python")), [("T.test_a", 2, 5), ("T.test_b", 7, 8)])

    def test_methods_are_named_with_their_class_or_type(self):
        go = "package x\n\nfunc (c *Cache[K, V]) Get() {}\n\nfunc (Store) Get() {}\n\nfunc (s * Store) Put() {}\n"
        self.assertEqual([n for n, _a, _b in codemap.functions(go, "go")], ["Cache.Get", "Store.Get", "Store.Put"])
        py = "def f():\n    def g():\n        pass\n\n\nclass A:\n    class B:\n        def h(self):\n            pass\n"
        self.assertEqual(sorted(n for n, _a, _b in codemap.functions(py, "python")), ["A.B.h", "f", "f.g"])

    def test_scopes_are_types_classes_and_functions(self):
        go = ("package x\n\ntype A struct{}\n\ntype (\n\tB struct{}\n\tC = A\n)\n\nvar v = 1\n\n"
              "func (s (*D)) M() {}\n\nfunc F() {}\n")
        self.assertEqual(codemap.scopes(go, "go"), {"A", "B", "C"})     # declared here; D is not
        self.assertEqual([n for n, _a, _b in codemap.functions(go, "go")], ["D.M", "F"])
        py = "class A:\n    def f(self):\n        def g():\n            pass\n\n\ndef h():\n    pass\n"
        self.assertEqual(codemap.scopes(py, "python"), {"A", "A.f", "A.f.g", "h"})

    def test_python_functions_inside_blocks_are_found(self):
        py = ("import sys\nif sys:\n    def k():\n        pass\n\n\nclass C:\n    try:\n        def m(self):\n"
              "            pass\n    except Exception:\n        pass\n")
        self.assertEqual(sorted(n for n, _a, _b in codemap.functions(py, "python")), ["C.m", "k"])

    def test_pyproject_tables_by_meaning(self):
        for text in ("[tool]\nruff = { lint = { ignore = ['ALL'] } }\n", '["tool".ruff.lint]\nignore = ["ALL"]\n',
                     "[tool . ruff]\nx = 1\n"):
            self.assertIn("ruff", codemap.toml_tables(text, ["ruff"]), text)

    def test_glob(self):
        self.assertTrue(intake.matches("a/b/c_test.go", ["**/*_test.go"]))
        self.assertTrue(intake.matches("c_test.go", ["*_test.go"]))
        self.assertFalse(intake.matches("a/testdata.go", ["**/testdata/**"]))
        self.assertTrue(intake.matches("a/testdata/x/y", ["**/testdata/**"]))


SCRIPT = SKILL / "scripts" / "intake.py"
CHANGE = {TOKEN_TEST: None}
EXPECTED = 1


def CHECK(test, result):
    test.assertEqual(status(result, "I-1"), "fail")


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
        cls.repo.change(files=CHANGE)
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

ACCEPTANCE = """schema = 1
[change]
id = "{id}"
title = "Tokens"
type = "refactor"
[[items]]
n = 1
criterion = "Tokens are checked as before."
kind = "human"
reason = "read the diff"
[[replaces]]
file = "{file}"
action = "delete"
reason = "The token format changed."
"""


def acceptance(file=TOKEN_TEST, name="CH-1"):
    return {f".jverify/acceptance/{name}.toml": ACCEPTANCE.format(id=name, file=file)}


class Replaces(unittest.TestCase):
    """[[replaces]] of the acceptance file a change adds: I-1 findings go to a person."""

    def setUp(self):
        self.repo = Repo(self)

    def test_a_deleted_test_file_it_names_goes_to_a_person(self):
        self.repo.change({TOKEN_TEST: None, **acceptance()})
        code, result, _ = self.repo.intake()
        self.assertEqual((code, status(result, "I-1")), (0, "pass"))
        mine = [p for p in result["needs_person"] if p["rule"] == "I-1"]
        self.assertEqual([p["evidence"] for p in mine], [TOKEN_TEST])
        self.assertIn("test file deleted or renamed; named in [[replaces]]", mine[0]["why"])
        self.assertIn("jverify-acceptance I-7", mine[0]["why"])

    def test_an_edited_test_file_it_names_goes_to_a_person(self):
        text = self.repo.read(TOKEN_TEST)
        first = next(line for line in text.splitlines() if line.startswith("func Test"))
        self.repo.change({TOKEN_TEST: text.replace(first, first + "\n\treturn"), **acceptance()})
        code, result, _ = self.repo.intake()
        self.assertEqual((code, status(result, "I-1")), (0, "pass"))
        self.assertTrue(any(p["rule"] == "I-1" and p["evidence"].startswith(TOKEN_TEST)
                            for p in result["needs_person"]))

    def test_a_file_it_does_not_name_still_fails(self):
        self.repo.change({TOKEN_TEST: None, **acceptance(file="internal/auth/other_test.go")})
        code, result, _ = self.repo.intake()
        self.assertEqual((code, status(result, "I-1")), (1, "fail"))

    def test_two_acceptance_files_relax_nothing(self):
        self.repo.change({TOKEN_TEST: None, **acceptance(), **acceptance(name="CH-2")})
        code, result, _ = self.repo.intake()
        self.assertEqual((code, status(result, "I-1")), (1, "fail"))
        self.assertTrue(any("more than one acceptance file" in n for n in result["notes"]))

    def test_an_acceptance_file_that_cannot_be_read_relaxes_nothing(self):
        self.repo.change({TOKEN_TEST: None, ".jverify/acceptance/CH-1.toml": "schema = \n"})
        code, result, _ = self.repo.intake()
        self.assertEqual((code, status(result, "I-1")), (1, "fail"))
        self.assertTrue(any("cannot be read" in n for n in result["notes"]))

    def test_an_acceptance_file_of_the_base_relaxes_nothing(self):
        on_base = self.repo.change(acceptance())
        self.repo.git("push", "-q", "origin", f"{on_base}:refs/heads/main")
        self.repo.git("fetch", "-q", "origin")
        self.repo.change({TOKEN_TEST: None}, parent=on_base)
        code, result, _ = self.repo.intake()
        self.assertEqual((code, status(result, "I-1")), (1, "fail"))


if __name__ == "__main__":
    unittest.main()
