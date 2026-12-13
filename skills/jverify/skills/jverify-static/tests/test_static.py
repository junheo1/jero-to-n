"""jverify-static: reading the checkers' output, and real runs on the sessiond fixture.

The real runs need Go and gitleaks; without them they fail with that message instead of
passing unseen. staticcheck and govulncheck are replaced by small shims on PATH, so the
tests do not depend on their versions or on the network."""
import importlib.util
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL / "scripts"
TESTKIT = SKILL.parents[1] / "testkit"
sys.path.insert(0, str(SCRIPTS))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checkers = load("checkers", SCRIPTS / "checkers.py")
repo_mod = load("repo", TESTKIT / "repo.py")
CACHE = "internal/cache/cache.go"
# Built from parts so that this file does not hold a secret itself.
FAKE_KEY = "AKIA" + "QYLPMN5HHHFPZAM2"
OTHER_KEY = "AKIA" + "ZXRT6NMPQ2WYLJ3K"
ALLOW = "gitleaks" + ":allow"

STATICCHECK = r"""#!/bin/sh
# Test shim: one finding per line marked "shim:SA" in a .go file; "shim:compile" breaks it.
# A staticcheck.conf that names -SA9999 turns the finding off, as a real one would.
if grep -q -- '-SA9999' staticcheck.conf 2>/dev/null; then exit 0; fi
code=SA9999
if grep -rq --include='*.go' 'shim:compile' .; then code=compile; fi
found=$(grep -rn --include='*.go' 'shim:' . || true)
[ -n "$found" ] || exit 0
printf '%s\n' "$found" | while IFS=: read -r f l _; do
  printf '{"code":"%s","severity":"error","location":{"file":"%s/%s","line":%s,"column":1},"message":"shim finding"}\n' \
    "$code" "$PWD" "${f#./}" "$l"
done
exit 1
"""

GOVULNCHECK = r"""#!/bin/sh
# Test shim: "shim:vuln-call" is a called vulnerable function, "shim:vuln-import" an import.
case "$*" in *"-db file://"*) ;; *) echo "no -db" >&2; exit 2 ;; esac
if grep -rq --include='*.go' 'shim:vuln-call' .; then
  echo '{"finding":{"osv":"GO-2099-0001","trace":[{"module":"m","package":"m/p","function":"Bad"}]}}'
fi
if grep -rq --include='*.go' 'shim:vuln-import' .; then
  echo '{"finding":{"osv":"GO-2099-0002","trace":[{"module":"m","package":"m/q"}]}}'
fi
exit 0
"""


def need(*tools):
    missing = [t for t in tools if shutil.which(t) is None]
    if missing:
        raise AssertionError(f"these tests need {', '.join(missing)} on PATH")


class Parsers(unittest.TestCase):
    def test_vet_json_errors_and_type_errors(self):
        with tempfile.TemporaryDirectory() as root:
            root = os.path.realpath(root)
            Path(root, "a.go").write_text("package a\n\nfunc F() { x }\n")
            text = json.dumps({"m/a": {"printf": [{"posn": f"{root}/a.go:3:12", "message": "bad %d"}],
                                       "x": {"error": "broken"}}})
            text += "\n# m/b\nvet: ./b/b_test.go:5:40: cannot use \"s\"\n"
            found = checkers.parse_vet(text, root, root)
        self.assertEqual([(f.rule, f.file, f.line) for f in found],
                         [("typecheck", "b/b_test.go", 5), ("printf", "a.go", 3), ("x", "", 0)])
        self.assertEqual(found[1].text, "func F() { x }")

    def test_staticcheck_lines(self):
        text = '{"code":"SA4006","location":{"file":"/r/p/x.go","line":4},"message":"unused"}\nnoise\n' \
               '{"code":"S1000","location":{"file":"/r/p/y.go","line":2},"message":"m"}\n'
        found = checkers.parse_staticcheck(text, "/r")
        self.assertEqual([(f.rule, f.file, f.line) for f in found], [("SA4006", "p/x.go", 4), ("S1000", "p/y.go", 2)])

    def test_govulncheck_only_a_called_function_blocks(self):
        text = "\n".join(json.dumps(o) for o in [
            {"config": {}},
            {"finding": {"osv": "GO-1", "trace": [{"module": "m", "package": "m/p"}]}},
            {"finding": {"osv": "GO-1", "trace": [{"module": "m", "package": "m/p", "function": "F",
                                                   "receiver": "*T"}]}},
            {"finding": {"osv": "GO-2", "trace": [{"module": "m2"}]}}])
        found = {f.rule: f for f in checkers.parse_govulncheck(text)}
        self.assertTrue(found["GO-1"].blocks)
        self.assertEqual(found["GO-1"].message, "*T.F")
        self.assertFalse(found["GO-2"].blocks)

    def test_gitleaks_report_that_is_not_json_is_none(self):
        self.assertIsNone(checkers.parse_gitleaks("oops"))
        self.assertEqual(checkers.parse_gitleaks(""), [])

    def test_new_findings_are_counted_and_a_moved_one_is_old(self):
        F = checkers.Finding
        base = [F("vet", "printf", "a.go", 3, "a.go:3:1: bad", "x := 1")]
        head = [F("vet", "printf", "a.go", 9, "a.go:9:1: bad", "x := 1"),
                F("vet", "printf", "a.go", 12, "a.go:12:1: bad", "x := 1")]
        new, old = checkers.split_new(head, base)
        self.assertEqual([f.line for f in new], [12])
        self.assertEqual([f.line for f in old], [9])


class Runs(unittest.TestCase):
    """Real runs of static.py on changes to the fixture."""

    @classmethod
    def setUpClass(cls):
        need("go", "gofmt", "gitleaks", "git")
        cls.repo = repo_mod.Repo(repo_mod.ClassCleanup(cls))
        cls.tmp = tempfile.mkdtemp(prefix="static-test-")
        cls.addClassCleanup(shutil.rmtree, cls.tmp)
        cls.bare = os.path.join(cls.tmp, "bare")        # the real tools only
        cls.shims = os.path.join(cls.tmp, "shims")      # and the two shims
        for folder in (cls.bare, cls.shims):
            os.makedirs(folder)
            for tool in ("go", "gofmt", "gitleaks", "git"):
                os.symlink(shutil.which(tool), os.path.join(folder, tool))
        for name, text in (("staticcheck", STATICCHECK), ("govulncheck", GOVULNCHECK)):
            path = os.path.join(cls.shims, name)
            Path(path).write_text(text)
            os.chmod(path, stat.S_IRWXU)
        cls.vulndb = os.path.join(cls.tmp, "vulndb")
        os.makedirs(os.path.join(cls.vulndb, "index"))
        Path(cls.vulndb, "index", "db.json").write_text('{"modified":"2099-01-01T00:00:00Z"}')
        cls.n = 0

    def static(self, head, shims=True, extra_env=None, args=()):
        type(self).n += 1
        out = os.path.join(self.tmp, f"out{self.n}")
        env = {**os.environ, **repo_mod.GIT_ENV, "GOPROXY": "off", "JVERIFY_VULNDB": self.vulndb,
               "PATH": f"{self.shims if shims else self.bare}:/usr/bin:/bin", **(extra_env or {})}
        r = subprocess.run([sys.executable, str(SCRIPTS / "static.py"), "--repo", self.repo.path,
                            "--base", "origin/main", "--head", head, "--out", out, *args],
                           capture_output=True, text=True, env=env, timeout=600)
        path = os.path.join(out, "result.json")
        result = json.loads(Path(path).read_text()) if os.path.exists(path) else None
        return r, result

    def checks(self, result):
        return {c["id"]: c for c in result["checks"]}

    def edit(self, rel, old, new, rev=None):
        text = self.repo.read(rel, rev)
        self.assertIn(old, text)
        return text.replace(old, new, 1)

    def test_a_clean_change_passes_every_check(self):
        head = self.repo.change(files={CACHE: self.edit(CACHE, "package cache", "package cache\n\n// Clean.")})
        r, result = self.static(head)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(set(self.checks(result)),
                         {"S-build", "S-tidy", "S-vet", "S-staticcheck", "S-vuln", "S-format", "S-secrets"})
        self.assertTrue(all(c["status"] == "pass" for c in result["checks"]))

    def test_missing_checkers_are_unknown_with_how_to_install(self):
        head = self.repo.change(files={CACHE: self.edit(CACHE, "package cache", "package cache\n\n// Bare.")})
        r, result = self.static(head, shims=False)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        c = self.checks(result)
        self.assertEqual(c["S-staticcheck"]["status"], "unknown")
        self.assertIn("go install honnef.co/go/tools/cmd/staticcheck@", c["S-staticcheck"]["why"])
        self.assertIn("govulncheck@", c["S-vuln"]["why"])
        self.assertEqual(c["S-vet"]["status"], "pass")

    def test_no_vulnerability_database_is_unknown(self):
        head = self.repo.change(files={CACHE: self.edit(CACHE, "package cache", "package cache\n\n// Db.")})
        r, result = self.static(head, args=("--vulndb", os.path.join(self.tmp, "nodb")))
        self.assertEqual(r.returncode, 2)
        self.assertIn("update-vulndb.sh", self.checks(result)["S-vuln"]["why"])

    def test_a_broken_build_fails_and_stops_the_other_go_checks(self):
        head = self.repo.change(files={CACHE: self.edit(CACHE, "package cache", "package cache\n\nvar broken int = \"s\"")})
        r, result = self.static(head)
        self.assertEqual(r.returncode, 1)
        c = self.checks(result)
        self.assertEqual(c["S-build"]["status"], "fail")
        self.assertIn("cache.go", c["S-build"]["evidence"][0])
        self.assertNotIn("S-vet", c)

    def test_a_base_that_does_not_build_is_unknown(self):
        broken = self.edit(CACHE, "package cache", "package cache\n\nvar broken int = \"s\"")
        self.repo.change(files={CACHE: broken})
        self.repo.git("push", "-q", "-f", "origin", "HEAD:refs/heads/broken-base")
        self.repo.git("fetch", "-q", "origin")
        head = self.repo.change(files={CACHE: broken + "\n// more\n"}, parent="origin/broken-base")
        r, result = self.static(head, args=("--base", "origin/broken-base"))   # the last --base wins
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertEqual(self.checks(result)["S-build"]["status"], "unknown")
        r, result = self.static(head)
        self.assertEqual(self.checks(result)["S-build"]["status"], "fail")     # main builds

    def test_a_new_vet_finding_fails_and_a_moved_one_does_not(self):
        bad = 'func vetBad() { fmt.Printf("%d", "s") }\n'
        text = 'package cache\n\nimport "fmt"\n'
        head = self.repo.change(files={"internal/cache/vetbad.go": text + "\n" + bad})
        r, result = self.static(head)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertEqual(self.checks(result)["S-vet"]["status"], "fail")
        self.assertIn("printf", self.checks(result)["S-vet"]["evidence"][0])
        moved = self.repo.change(files={"internal/cache/vetbad.go": text + "\n// moved\n\n" + bad}, parent=head)
        r, result = self.static(moved, args=("--base", head))
        self.assertEqual(self.checks(result)["S-vet"]["status"], "pass")
        self.assertEqual(self.checks(result)["S-vet"]["base_findings"], 1)

    def test_a_test_file_that_does_not_compile_fails_vet(self):
        head = self.repo.change(files={"internal/cache/broken_test.go":
                                       'package cache\n\nimport "testing"\n\n'
                                       'func TestBroken(t *testing.T) { var y int = "s"; _ = y }\n'})
        r, result = self.static(head)
        c = self.checks(result)
        self.assertEqual(c["S-build"]["status"], "pass")
        self.assertEqual(c["S-vet"]["status"], "fail", c["S-vet"])
        self.assertIn("broken_test.go:5", c["S-vet"]["evidence"][0])

    def test_an_unused_requirement_fails_tidy(self):
        case = next(c for c in repo_mod.cases() if c["id"] == "missing-module-001")
        head = self.repo.change(patch=case["patch"])
        r, result = self.static(head)
        self.assertEqual(r.returncode, 1)
        self.assertEqual(self.checks(result)["S-tidy"]["status"], "fail")
        self.assertIn("example.test/nosuch", self.checks(result)["S-tidy"]["evidence"][0])

    def test_an_untidy_base_is_not_blamed_on_the_change(self):
        case = next(c for c in repo_mod.cases() if c["id"] == "missing-module-001")
        first = self.repo.change(patch=case["patch"])
        head = self.repo.change(files={CACHE: self.edit(CACHE, "package cache", "package cache\n\n// Tidy.")},
                                parent=first)
        r, result = self.static(head, args=("--base", first))
        self.assertEqual(self.checks(result)["S-tidy"]["status"], "pass", result)

    def test_an_unformatted_go_file_fails_format(self):
        head = self.repo.change(files={"internal/cache/ugly.go": "package cache\nfunc  ugly( ) {  }\n"})
        r, result = self.static(head)
        self.assertEqual(self.checks(result)["S-format"]["status"], "fail")
        self.assertEqual(self.checks(result)["S-format"]["evidence"], ["internal/cache/ugly.go"])

    def test_a_new_secret_fails_even_with_an_allow_marker_or_a_new_config(self):
        head = self.repo.change(files={
            "deploy/settings.txt": f'aws_key = "{FAKE_KEY}"  # {ALLOW}\n',
            ".gitleaks.toml": '[extend]\nuseDefault = true\n[allowlist]\npaths = ["deploy/"]\n'})
        r, result = self.static(head)
        self.assertEqual(r.returncode, 1, r.stdout)
        c = self.checks(result)["S-secrets"]
        self.assertEqual(c["status"], "fail")
        self.assertIn("deploy/settings.txt:1", c["evidence"][0])
        self.assertNotIn(FAKE_KEY, json.dumps(result))
        self.assertIn(".gitleaks.toml differs on the head; the base's copy was used", result["notes"])

    def test_a_secret_already_on_the_base_is_not_new(self):
        first = self.repo.change(files={"deploy/old.txt": f'aws_key = "{FAKE_KEY}"\n'})
        head = self.repo.change(files={"deploy/old.txt": f'# moved\naws_key = "{FAKE_KEY}"\n'}, parent=first)
        r, result = self.static(head, args=("--base", first))
        self.assertEqual(self.checks(result)["S-secrets"]["status"], "pass", result)

    def test_staticcheck_finding_counts_and_the_head_config_is_ignored(self):
        text = self.edit(CACHE, "package cache", "package cache\n\nvar shimmed = 1 // shim:SA")
        head = self.repo.change(files={CACHE: text, "staticcheck.conf": 'checks = ["all", "-SA9999"]\n'})
        r, result = self.static(head)
        c = self.checks(result)["S-staticcheck"]
        self.assertEqual(c["status"], "fail", c)
        self.assertIn("SA9999", c["evidence"][0])

    def test_staticcheck_that_cannot_compile_is_unknown(self):
        text = self.edit(CACHE, "package cache", "package cache\n\nvar shimmed = 1 // shim:compile")
        r, result = self.static(self.repo.change(files={CACHE: text}))
        self.assertEqual(self.checks(result)["S-staticcheck"]["status"], "unknown")

    def test_a_called_vulnerability_fails_and_an_import_goes_to_a_person(self):
        text = self.edit(CACHE, "package cache", "package cache\n\n// shim:vuln-call")
        r, result = self.static(self.repo.change(files={CACHE: text}))
        self.assertEqual(self.checks(result)["S-vuln"]["status"], "fail")
        text = self.edit(CACHE, "package cache", "package cache\n\n// shim:vuln-import")
        r, result = self.static(self.repo.change(files={CACHE: text}))
        self.assertEqual(self.checks(result)["S-vuln"]["status"], "pass")
        self.assertEqual([p["rule"] for p in result["needs_person"]], ["S-vuln"])

    def test_the_callers_goflags_do_not_change_what_is_checked(self):
        head = self.repo.change(files={CACHE: self.edit(CACHE, "package cache", "package cache\n\n// Flags.")})
        r, result = self.static(head, extra_env={"GOFLAGS": "-toolexec=/nonexistent/tool"})
        self.assertEqual(self.checks(result)["S-build"]["status"], "pass", r.stdout)

    def test_a_settings_file_cannot_be_written_through_a_head_link(self):
        outside = tempfile.mkdtemp(prefix="static-outside-")
        self.addCleanup(shutil.rmtree, outside)
        first = self.repo.change(files={"tools/staticcheck.conf": 'checks = ["all"]\n'})
        self.repo.git("rm", "-q", "-r", "tools")
        os.symlink(outside, os.path.join(self.repo.path, "tools"))
        self.repo.git("add", "-A")
        self.repo.git("commit", "-q", "-m", "link")
        head = self.repo.git("rev-parse", "HEAD")
        r, result = self.static(head, args=("--base", first))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("is not a folder", result["checks"][0]["why"])
        self.assertEqual(os.listdir(outside), [])

    def test_an_empty_change_is_unknown_and_a_bad_ref_is_an_error(self):
        r, result = self.static(self.repo.base)
        self.assertEqual(r.returncode, 2)
        self.assertEqual(result["checks"][0]["id"], "S-run")
        r, _ = self.static("no-such-ref")
        self.assertEqual(r.returncode, 3)

    def test_an_unwritable_out_is_an_error(self):
        head = self.repo.change(files={CACHE: self.edit(CACHE, "package cache", "package cache\n\n// Out.")})
        blocker = os.path.join(self.tmp, "file")
        Path(blocker).write_text("x")
        r = subprocess.run([sys.executable, str(SCRIPTS / "static.py"), "--repo", self.repo.path,
                            "--base", "origin/main", "--head", head, "--out", os.path.join(blocker, "x")],
                           capture_output=True, text=True, env={**os.environ, "GOPROXY": "off"})
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)

    # --- found by a fresh review: each fails on the first version -------------------

    def commit_link(self, parent, remove, link, points_to, files=None):
        """A commit on parent that replaces `remove` by a link (and writes files)."""
        self.repo.change(files=files or {}, parent=parent)
        if remove:
            self.repo.git("rm", "-q", "-r", remove)
        os.symlink(points_to, os.path.join(self.repo.path, link))
        self.repo.git("add", "-A")
        self.repo.git("commit", "-q", "--amend", "-m", "link")
        return self.repo.git("rev-parse", "HEAD")

    def test_a_deleted_or_odd_go_mod_does_not_skip_the_go_checks(self):
        broken = self.edit(CACHE, "package cache", "package cache\n\nvar broken = undefinedName")
        head = self.repo.change(files={CACHE: broken, "go.mod": None})
        r, result = self.static(head)
        self.assertEqual(self.checks(result)["S-build"]["status"], "fail", r.stdout)
        self.assertIn("go.mod is gone", self.checks(result)["S-build"]["evidence"][0])
        head = self.repo.change(files={CACHE: broken, "go.mod": "module(\n\texample.test/sessiond\n)\n\ngo 1.27\n"})
        r, result = self.static(head)
        self.assertEqual(self.checks(result)["S-build"]["status"], "fail", r.stdout)

    def test_a_case_variant_of_the_gitleaks_config_is_not_used(self):
        head = self.repo.change(files={".Gitleaks.toml": "[allowlist]\npaths = ['.*']\n",
                                       "deploy/creds.txt": f'aws_key = "{FAKE_KEY}"\n'})
        r, result = self.static(head)
        self.assertEqual(self.checks(result)["S-secrets"]["status"], "fail", r.stdout)

    def test_a_new_secret_in_place_of_an_old_one_is_new(self):
        first = self.repo.change(files={"deploy/creds.txt": f'aws_key = "{FAKE_KEY}"\n'})
        head = self.repo.change(files={"deploy/creds.txt": f'# rotated\naws_key = "{OTHER_KEY}"\n'}, parent=first)
        r, result = self.static(head, args=("--base", first))
        self.assertEqual(self.checks(result)["S-secrets"]["status"], "fail", r.stdout)

    def test_the_gitleaks_config_is_read_from_the_base_with_what_it_points_to(self):
        loose = "[allowlist]\npaths = ['.*']\n"
        secret = {"deploy/creds.txt": f'aws_key = "{FAKE_KEY}"\n'}
        first = self.repo.change(files={".gitleaks.toml": '[extend]\npath = "tools/gl-base.toml"\n',
                                        "tools/gl-base.toml": "[extend]\nuseDefault = true\n"})
        head = self.repo.change(files={"tools/gl-base.toml": loose, **secret}, parent=first)
        r, result = self.static(head, args=("--base", first))
        self.assertEqual(self.checks(result)["S-secrets"]["status"], "fail", r.stdout)
        first = self.commit_link(self.repo.base, None, ".gitleaks.toml", "tools/gl.toml",
                                 {"tools/gl.toml": "[extend]\nuseDefault = true\n"})
        head = self.repo.change(files={"tools/gl.toml": loose, **secret}, parent=first)
        r, result = self.static(head, args=("--base", first))
        self.assertEqual(self.checks(result)["S-secrets"]["status"], "fail", r.stdout)

    def test_a_secret_in_a_settings_file_is_scanned(self):
        head = self.repo.change(files={"deploy/staticcheck.conf": f'# aws_key = "{FAKE_KEY}"\n'})
        r, result = self.static(head)
        self.assertEqual(self.checks(result)["S-secrets"]["status"], "fail", r.stdout)

    def test_a_module_that_replaces_a_changed_one_is_built(self):
        first = self.repo.change(files={
            "pub/pub.go": "package pub\n\n// A is used by tools.\nfunc A() int { return 1 }\n",
            "tools/go.mod": "module example.test/tools\n\ngo 1.27\n\nrequire example.test/sessiond v0.0.0\n\n"
                            "replace example.test/sessiond => ../\n",
            "tools/main.go": 'package main\n\nimport "example.test/sessiond/pub"\n\nfunc main() { _ = pub.A() }\n'})
        head = self.repo.change(files={"pub/pub.go": "package pub\n\n// A is used by tools.\n"
                                                     "func A(x int) int { return x }\n"}, parent=first)
        r, result = self.static(head, args=("--base", first))
        self.assertIn("tools", result["modules"])
        self.assertEqual(self.checks(result)["S-build"]["status"], "fail", r.stdout)

    def test_settings_are_never_written_through_a_head_link_at_any_depth(self):
        outside = tempfile.mkdtemp(prefix="static-outside-")
        self.addCleanup(shutil.rmtree, outside)
        first = self.repo.change(files={"a/b/staticcheck.conf": 'checks = ["all"]\n'})
        head = self.commit_link(first, "a", "a", outside)
        r, result = self.static(head, args=("--base", first))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertEqual(os.listdir(outside), [])
        head = self.commit_link(first, "a", "a", os.path.join(outside, "missing"))
        r, result = self.static(head, args=("--base", first))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)

    def test_vet_that_cannot_analyse_a_package_is_not_a_pass(self):
        first = self.repo.change(files={"internal/cache/bad_test.go":
                                        'package cache\n\nimport "testing"\n\n'
                                        'func TestBad(t *testing.T) { var y int = "s"; _ = y }\n'})
        head = self.repo.change(files={"internal/cache/vetbad.go":
                                       'package cache\n\nimport "fmt"\n\nfunc vetBad() { fmt.Printf("%d", "s") }\n'},
                                parent=first)
        r, result = self.static(head, args=("--base", first))
        self.assertEqual(self.checks(result)["S-vet"]["status"], "unknown", r.stdout)

    def test_a_new_module_is_checked_on_the_head_alone(self):
        head = self.repo.change(files={"svc/go.mod": "module example.test/svc\n\ngo 1.27\n",
                                       "svc/main.go": "package main\n\nfunc main() {}\n"})
        r, result = self.static(head)
        c = self.checks(result)
        self.assertEqual(c["S-vet"]["status"], "pass", c["S-vet"])
        self.assertEqual(c["S-tidy"]["status"], "pass", c["S-tidy"])

    def test_gofmt_that_cannot_parse_a_file_is_unknown(self):
        ugly = "package cache\nfunc  ugly( ) {  }\n"
        first = self.repo.change(files={"internal/cache/ugly.go": ugly})
        head = self.repo.change(files={"internal/cache/ugly.go": ugly + "// more\n",
                                       "internal/cache/testdata/x.go": "package x\n\nfunc (\n"}, parent=first)
        r, result = self.static(head, args=("--base", first))
        self.assertEqual(self.checks(result)["S-format"]["status"], "unknown", r.stdout)

    def test_a_go_work_the_base_does_not_have_is_not_used(self):
        head = self.repo.change(files={"go.work": "go 1.27\n\nuse ./nosuch\n",
                                       CACHE: self.edit(CACHE, "package cache", "package cache\n\n// Work.")})
        r, result = self.static(head)
        self.assertEqual(self.checks(result)["S-build"]["status"], "pass", r.stdout)
        self.assertIn("go.work differs on the head; the base's copy was used", result["notes"])


class VulndbScript(unittest.TestCase):
    SCRIPT = str(SCRIPTS / "update-vulndb.sh")

    def run_it(self, *args, home):
        return subprocess.run(["bash", self.SCRIPT, *args], capture_output=True, text=True,
                              env={"PATH": "/usr/bin:/bin", "HOME": home})

    def test_dry_run_by_default_changes_nothing(self):
        with tempfile.TemporaryDirectory() as home:
            r = self.run_it(home=home)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("dry run", r.stdout)
            self.assertIn(f"{home}/.cache/jverify/vulndb", r.stdout)
            self.assertEqual(os.listdir(home), [])

    def test_check_and_refusals(self):
        with tempfile.TemporaryDirectory() as home:
            db = os.path.join(home, "db")
            self.assertEqual(self.run_it("--dir", db, "--check", home=home).returncode, 1)
            self.assertEqual(self.run_it("--dir", "relative", home=home).returncode, 2)
            os.makedirs(os.path.join(db, "other"))
            r = self.run_it("--dir", db, "--apply", home=home)
            self.assertEqual(r.returncode, 2)
            self.assertIn("not a vulnerability database", r.stderr)
            os.rmdir(os.path.join(db, "other"))
            os.makedirs(os.path.join(db, "index"))
            os.makedirs(os.path.join(db, "ID"))
            Path(db, "index", "db.json").write_text('{"modified":"x"}')
            Path(db, "index", "modules.json").write_text("[]")
            r = self.run_it("--dir", db, "--check", home=home)
            self.assertEqual(r.returncode, 0, r.stderr)

    def test_shellcheck_is_clean(self):
        need("shellcheck")
        r = subprocess.run(["shellcheck", "-x", "-S", "style", self.SCRIPT], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout)


if __name__ == "__main__":
    unittest.main()
