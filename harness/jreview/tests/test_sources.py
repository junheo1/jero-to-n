"""Unit tests of skills/jreview-sources/bin/sources.py, run as a program the way the skill
runs it. The reply texts follow what the built-in reviewers returned in the 5a-1 probe."""
import json
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))  # the repository
SCRIPT = os.path.join(ROOT, "skills", "jreview-sources", "bin", "sources.py")
FAKE_CODEX = os.path.join(HERE, "fake-codex")

CODE_REVIEW = """Followed REVIEW.md from the default branch at ceafeb5a2085.

mathlib/auth/token.py:20 — important — `verify_token` compares only a prefix, so a \
truncated signature is accepted. A token like `payload.` verifies. Fix: compare the full \
values with `hmac.compare_digest(expected, signature)`.
mathlib/auth/token.py:7 — nit — The docstring names the wrong hash.
mathlib/util.py:3 — pre_existing — `mean([])` divides by zero.
- `./mathlib/auth/__init__.py:1` — suggestion — Exports a private name.
"""

SECURITY_REVIEW = """# Vuln 1: Authentication Bypass (Signature Truncation): `mathlib/auth/token.py:20`

* Severity: High
* Confidence: 10/10
* Category: auth_bypass
* Description: `verify_token` compares `expected[:len(signature)]` with the supplied
  signature, so an empty signature is accepted.
* Exploit Scenario: An attacker sends `admin.` and is accepted.
* Recommendation: Use `hmac.compare_digest(expected, signature)`.

# Vuln 2: Timing leak: `mathlib/auth/token.py:22`

* Severity: **Low**
* Description: Early return leaks length.
"""


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo)] + list(args), check=True,
                          stdout=subprocess.PIPE, universal_newlines=True).stdout.strip()


def run(cwd, *args, env=None):
    proc = subprocess.run([sys.executable, SCRIPT] + [str(a) for a in args], cwd=str(cwd),
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          universal_newlines=True, env=env)
    return proc.returncode, proc.stdout


@pytest.fixture
def repo(tmp_path):
    """main: a.py; topic: a.py changed, checked out; origin/HEAD -> origin/main = main."""
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.email", "t@example.com")
    git(repo, "config", "user.name", "t")
    (repo / "a.py").write_text("x = 1\n")
    git(repo, "add", "a.py")
    git(repo, "commit", "-q", "-m", "base")
    git(repo, "checkout", "-q", "-b", "topic")
    (repo / "a.py").write_text("x = 2\n")
    git(repo, "commit", "-q", "-am", "change")
    git(repo, "update-ref", "refs/remotes/origin/main", "main")
    git(repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    return repo


def make_run(repo, rows=None, head=None):
    rd = repo / ".jreview" / "r1"
    (rd / "packet").mkdir(parents=True)
    mb = git(repo, "merge-base", "main", "HEAD")
    (rd / "packet" / "meta.txt").write_text("base: main\nmerge base: %s\nhead: %s\n" % (
        mb, head or git(repo, "rev-parse", "HEAD")))
    if rows is not None:
        (rd / "candidates.json").write_text(json.dumps(rows))
    return rd


def status(rd):
    return (rd / "sources-status.txt").read_text().splitlines()


def reply(tmp_path, text, name="reply.txt"):
    p = tmp_path / name
    p.write_text(text)
    return p


FIND_ROW = {"candidate": "C3", "source": "find", "path": "a.py", "line": 1,
            "order_severity": "high", "claim": "x", "evidence": "e", "outcome": None}


# --- check

def test_check_ready(repo):
    rd = make_run(repo, [])
    rc, out = run(repo, "check", rd)
    assert rc == 0
    lines = out.splitlines()
    assert lines[0].startswith("merge base: ") and lines[1].startswith("head: ")
    assert lines[2:] == ["code-review: ready", "security-review: ready", "codex: ready"]
    assert status(rd) == []


def test_check_head_moved(repo):
    rd = make_run(repo, [])
    git(repo, "checkout", "-q", "main")
    rc, out = run(repo, "check", rd)
    assert rc == 0
    assert "code-review: not run: HEAD is " in out
    assert "security-review: not run: HEAD is " in out
    assert "codex: not run: HEAD is " in out
    assert len(status(rd)) == 3


def test_check_no_origin_head(repo):
    git(repo, "symbolic-ref", "--delete", "refs/remotes/origin/HEAD")
    rd = make_run(repo, [])
    rc, out = run(repo, "check", rd)
    assert rc == 0
    assert "code-review: ready" in out
    assert status(rd) == ["security-review: not run: no origin/HEAD (it takes no base and "
                           "always diffs against origin/HEAD)"]


def test_check_origin_head_other_base(repo):
    git(repo, "update-ref", "refs/remotes/origin/main", "topic")
    rd = make_run(repo, [])
    rc, out = run(repo, "check", rd)
    assert rc == 0
    assert "security-review: not run: it diffs against origin/HEAD (origin/main)" in out


def test_check_starts_status_fresh(repo):
    rd = make_run(repo, [])
    (rd / "sources-status.txt").write_text("code-review: ok, 9 candidates\n")
    rc, _ = run(repo, "check", rd)
    assert rc == 0 and status(rd) == []


@pytest.mark.parametrize("setup, says", [
    ("nometa", "no packet/meta.txt"),
    ("report", "already verified"),
])
def test_check_refuses(repo, setup, says):
    rd = make_run(repo, [])
    if setup == "nometa":
        (rd / "packet" / "meta.txt").unlink()
    else:
        (rd / "report.md").write_text("status: complete\n")
    rc, out = run(repo, "check", rd)
    assert rc == 1 and says in out
    assert not (rd / "sources-status.txt").exists()


# --- add: code-review

def test_add_code_review_lines(repo, tmp_path):
    rd = make_run(repo, [FIND_ROW])
    rc, out = run(repo, "add", rd, "code-review", reply(tmp_path, CODE_REVIEW))
    assert rc == 0, out
    rows = json.loads((rd / "candidates.json").read_text())
    assert rows[0] == FIND_ROW
    new = rows[1:]
    assert [r["candidate"] for r in new] == ["C4", "C5", "C6"]
    for r in new:
        assert set(r) == {"candidate", "source", "path", "line", "order_severity", "claim",
                          "evidence", "outcome"}
        assert r["source"] == "code-review" and r["outcome"] is None
        assert type(r["line"]) is int and r["line"] >= 1
    assert [(r["path"], r["line"], r["order_severity"]) for r in new] == [
        ("mathlib/auth/token.py", 20, "medium"), ("mathlib/auth/token.py", 7, "low"),
        ("mathlib/auth/__init__.py", 1, "medium")]
    assert "Fix:" not in new[0]["claim"] and "Fix:" in new[0]["evidence"]
    assert status(rd) == ["code-review: ok, 3 candidates (1 pre-existing dropped)"]
    assert out.splitlines()[0] == "code-review: ok, 3 candidates (1 pre-existing dropped)"
    assert out.splitlines()[1].startswith("C4 mathlib/auth/token.py:20 `verify_token`")


def test_add_code_review_json(repo, tmp_path):
    rd = make_run(repo, [])
    text = "Result:\n```json\n" + json.dumps([
        {"file": "a.py", "line": 1, "summary": "x is wrong. Fix: set 1.",
         "failure_scenario": "x == 2", "severity": "important"},
        {"file": "a.py", "line": 1, "summary": "old bug", "severity": "pre_existing"},
        {"file": "a.py", "line": 0, "summary": "bad line", "severity": "nit"},
    ]) + "\n```\n"
    rc, out = run(repo, "add", rd, "code-review", reply(tmp_path, text))
    assert rc == 0, out
    rows = json.loads((rd / "candidates.json").read_text())
    assert [(r["candidate"], r["claim"], r["order_severity"]) for r in rows] == [
        ("C1", "x is wrong.", "medium")]
    assert "Failure scenario: x == 2" in rows[0]["evidence"]
    assert status(rd) == ["code-review: ok, 1 candidate (1 pre-existing dropped)"]


def test_add_no_findings(repo, tmp_path):
    rd = make_run(repo, [])
    rc, out = run(repo, "add", rd, "code-review", reply(tmp_path, "No issues found.\n"))
    assert rc == 0
    assert json.loads((rd / "candidates.json").read_text()) == []
    assert status(rd) == ["code-review: ok, 0 candidates (0 pre-existing dropped)"]


def test_add_makes_candidates_json(repo, tmp_path):
    rd = make_run(repo)
    rc, _ = run(repo, "add", rd, "code-review", reply(tmp_path, CODE_REVIEW))
    assert rc == 0
    assert json.loads((rd / "candidates.json").read_text())[0]["candidate"] == "C1"


# --- add: security-review

def test_add_security_review(repo, tmp_path):
    rd = make_run(repo, [FIND_ROW])
    rc, out = run(repo, "add", rd, "security-review", reply(tmp_path, SECURITY_REVIEW))
    assert rc == 0, out
    new = json.loads((rd / "candidates.json").read_text())[1:]
    assert [(r["candidate"], r["path"], r["line"], r["order_severity"], r["source"])
            for r in new] == [
        ("C4", "mathlib/auth/token.py", 20, "high", "security-review"),
        ("C5", "mathlib/auth/token.py", 22, "low", "security-review")]
    assert new[0]["claim"].startswith("Authentication Bypass (Signature Truncation): "
                                      "`verify_token` compares")
    assert "so an empty signature is accepted" in new[0]["claim"]
    assert new[0]["evidence"].startswith("Exploit scenario: An attacker")
    assert status(rd) == ["security-review: ok, 2 candidates"]


def test_both_sources_keep_order(repo, tmp_path):
    rd = make_run(repo, [])
    run(repo, "add", rd, "security-review", reply(tmp_path, SECURITY_REVIEW, "s.txt"))
    run(repo, "add", rd, "code-review", reply(tmp_path, CODE_REVIEW, "c.txt"))
    rows = json.loads((rd / "candidates.json").read_text())
    assert [r["candidate"] for r in rows] == ["C1", "C2", "C3", "C4", "C5"]
    assert status(rd) == ["code-review: ok, 3 candidates (1 pre-existing dropped)",
                           "security-review: ok, 2 candidates"]


# --- add: refusals and not-run

def test_add_empty_reply_is_not_run(repo, tmp_path):
    rd = make_run(repo, [])
    rc, out = run(repo, "add", rd, "security-review", reply(tmp_path, "  \n"))
    assert rc == 1
    assert status(rd) == ["security-review: not run: empty reply"]
    assert json.loads((rd / "candidates.json").read_text()) == []


def test_add_twice_refused(repo, tmp_path):
    rd = make_run(repo, [])
    p = reply(tmp_path, CODE_REVIEW)
    assert run(repo, "add", rd, "code-review", p)[0] == 0
    before = (rd / "candidates.json").read_text()
    rc, out = run(repo, "add", rd, "code-review", p)
    assert rc == 1 and "already has code-review rows" in out
    assert (rd / "candidates.json").read_text() == before


def test_add_bad_candidates_json(repo, tmp_path):
    rd = make_run(repo)
    (rd / "candidates.json").write_text("{")
    rc, out = run(repo, "add", rd, "code-review", reply(tmp_path, CODE_REVIEW))
    assert rc == 1 and "does not parse" in out


def test_not_run(repo):
    rd = make_run(repo, [])
    rc, out = run(repo, "not-run", rd, "code-review", "not", "installed")
    assert rc == 0 and out.strip() == "code-review: not run: not installed"
    run(repo, "not-run", rd, "security-review", "time limit")
    run(repo, "not-run", rd, "code-review", "subagent failed")
    assert status(rd) == ["code-review: not run: subagent failed",
                           "security-review: not run: time limit"]


@pytest.mark.parametrize("args", [
    [], ["check"], ["add", "x", "codex-review", "r"], ["not-run", "x", "code-review"],
    ["not-run", "x", "code-review", " "], ["other", "x"], ["check", "x", "--skip"],
    ["check", "x", "--other", "y"], ["check", "x", "--skip", "a", "--skip", "b"],
    ["codex", "x", "--deadline", "soon"], ["codex", "x", "--timeout"],
])
def test_usage(tmp_path, args):
    assert run(tmp_path, *args)[0] == 2


def test_paths_made_relative(repo, tmp_path):
    """code-review wrote repo-rooted paths (`/mathlib/...`) in the 5a-1 behaviour run."""
    rd = make_run(repo, [])
    root = os.path.realpath(str(repo))
    text = ("/mathlib/auth/token.py:20 — important — Prefix match.\n"
            "%s/a.py:1 — nit — Absolute path.\n" % root)
    rc, out = run(repo, "add", rd, "code-review", reply(tmp_path, text))
    assert rc == 0, out
    rows = json.loads((rd / "candidates.json").read_text())
    assert [r["path"] for r in rows] == ["mathlib/auth/token.py", "a.py"]


# --- switching sources off

ROLES = "roles:\n  review: {model: haiku}\n"


def test_check_skip(repo):
    rd = make_run(repo, [])
    rc, out = run(repo, "check", rd, "--skip", "security-review,codex")
    assert rc == 0, out
    assert out.splitlines()[2:] == ["code-review: ready", "security-review: skipped (off)",
                                    "codex: skipped (off)"]
    assert status(rd) == ["security-review: skipped (off)", "codex: skipped (off)"]


def test_check_settings_off_and_skip(repo, tmp_path):
    rd = make_run(repo, [])
    path = tmp_path / "s.yaml"
    path.write_text(ROLES + "sources: {code-review: off, codex: on}\n")
    rc, out = run(repo, "check", rd, "--settings", path, "--skip", "codex")
    assert rc == 0, out
    assert status(rd) == ["code-review: skipped (off)", "codex: skipped (off)"]
    assert "security-review: ready" in out


def test_check_off_wins_over_not_run(repo):
    git(repo, "symbolic-ref", "--delete", "refs/remotes/origin/HEAD")
    rd = make_run(repo, [])
    run(repo, "check", rd, "--skip", "security-review")
    assert status(rd) == ["security-review: skipped (off)"]


@pytest.mark.parametrize("opts, says", [
    (["--skip", "security"], "--skip: unknown source security"),
    (["--skip", "code-review,codex-review"], "--skip: unknown source codex-review"),
    (["--settings", "BAD"], "unknown source codex-review"),
    (["--settings", "MISSING"], "cannot read"),
])
def test_check_unknown_source_writes_nothing(repo, tmp_path, opts, says):
    rd = make_run(repo, [])
    bad = tmp_path / "bad.yaml"
    bad.write_text(ROLES + "sources:\n  codex-review: off\n")
    opts = [str(bad) if o == "BAD" else str(tmp_path / "no.yaml") if o == "MISSING" else o
            for o in opts]
    rc, out = run(repo, "check", rd, *opts)
    assert rc == 1 and says in out, out
    assert not (rd / "sources-status.txt").exists()


def test_check_dash_settings_all_on(repo):
    rd = make_run(repo, [])
    rc, out = run(repo, "check", rd, "--settings", "-")
    assert rc == 0 and out.count(": ready") == 3


# --- codex: parser

CODEX = """The verifier accepts empty and truncated signatures.

Full review comments:

- [P1] Require a complete signature before accepting a token — {root}/mathlib/auth/token.py:20-20
  When `token` ends with a dot, `signature` is empty, so `compare_digest` returns `True`. An
  attacker can pass tokens without a valid HMAC.

- [P3] Name the hash in the docstring — /mathlib/auth/token.py:7-9
  The docstring says SHA-1.
- Untagged finding — mathlib/x.py:3
  Body.
"""


def test_add_codex_text(repo, tmp_path):
    rd = make_run(repo, [FIND_ROW])
    text = CODEX.format(root=os.path.realpath(str(repo)))
    rc, out = run(repo, "add", rd, "codex", reply(tmp_path, text))
    assert rc == 0, out
    new = json.loads((rd / "candidates.json").read_text())[1:]
    assert [(r["candidate"], r["source"], r["path"], r["line"], r["order_severity"])
            for r in new] == [
        ("C4", "codex", "mathlib/auth/token.py", 20, "high"),
        ("C5", "codex", "mathlib/auth/token.py", 7, "low"),
        ("C6", "codex", "mathlib/x.py", 3, "medium")]
    for r in new:
        assert set(r) == {"candidate", "source", "path", "line", "order_severity", "claim",
                          "evidence", "outcome"} and r["outcome"] is None
    assert new[0]["claim"] == ("Require a complete signature before accepting a token: When "
                               "`token` ends with a dot, `signature` is empty, so "
                               "`compare_digest` returns `True`.")
    assert "[P1]" not in new[0]["claim"]
    assert new[0]["evidence"].endswith("without a valid HMAC.")
    assert status(rd) == ["codex: ok, 3 candidates"]


def test_add_codex_json(repo, tmp_path):
    rd = make_run(repo, [])
    data = {"findings": [
        {"title": "[P0] Prefix match", "body": "Accepts any prefix. Fix it.", "priority": 0,
         "code_location": {"absolute_file_path": os.path.join(str(repo), "a.py"),
                           "line_range": {"start": 1, "end": 1}}},
        {"title": "No line", "body": "x", "code_location": {"absolute_file_path": "a.py"}},
    ], "overall_correctness": "patch is incorrect"}
    rc, out = run(repo, "add", rd, "codex", reply(tmp_path, json.dumps(data)))
    assert rc == 0, out
    rows = json.loads((rd / "candidates.json").read_text())
    assert [(r["path"], r["line"], r["order_severity"], r["claim"]) for r in rows] == [
        ("a.py", 1, "high", "Prefix match: Accepts any prefix.")]


def test_add_codex_no_findings(repo, tmp_path):
    rd = make_run(repo, [])
    rc, out = run(repo, "add", rd, "codex", reply(tmp_path, "The change looks correct.\n"))
    assert rc == 0
    assert status(rd) == ["codex: ok, 0 candidates"]


def test_add_codex_unparsable(repo, tmp_path):
    rd = make_run(repo, [])
    rc, out = run(repo, "add", rd, "codex",
                  reply(tmp_path, "Summary.\n\nReview comment:\n\n* something odd\n"))
    assert rc == 1
    assert status(rd)[0].startswith("codex: not run: unparsable output")
    assert json.loads((rd / "candidates.json").read_text()) == []


# --- codex: the run, with tests/fake-codex/codex on PATH

def fake_env(tmp_path, mode="finding", path=None):
    env = dict(os.environ)
    env["PATH"] = (path if path is not None else FAKE_CODEX) + os.pathsep + "/usr/bin:/bin"
    env["FAKE_CODEX"] = mode
    env["FAKE_CODEX_AT"] = "a.py:1"
    env["FAKE_CODEX_ARGS"] = str(tmp_path / "codex-args.txt")
    return env


def test_codex_run_finding(repo, tmp_path):
    rd = make_run(repo, [FIND_ROW])
    rc, out = run(repo, "codex", rd, env=fake_env(tmp_path))
    assert rc == 0, out
    rows = json.loads((rd / "candidates.json").read_text())
    assert [(r["candidate"], r["source"], r["path"], r["line"], r["order_severity"])
            for r in rows[1:]] == [("C4", "codex", "a.py", 1, "high")]
    assert status(rd) == ["codex: ok, 1 candidate"]
    assert (rd / "candidates" / "codex.txt").read_text().startswith("The verifier accepts")
    args = (tmp_path / "codex-args.txt").read_text().split()
    mb = git(repo, "merge-base", "main", "HEAD")
    assert args[:4] == ["exec", "review", "--base", mb]
    assert 'sandbox_mode="read-only"' in args and 'approval_policy="never"' in args
    assert "--json" in args and "--ephemeral" in args
    assert not any("danger" in a or "workspace-write" in a for a in args)
    assert git(repo, "status", "--porcelain", "--untracked-files=no") == ""


@pytest.mark.parametrize("mode, says", [
    ("none", "codex: ok, 0 candidates"),
    ("fail", "codex: not run: codex exited 1: The model is not supported (fake)."),
    ("interrupted", "codex: not run: review interrupted"),
    ("garbage", "codex: not run: unparsable output"),
    ("logged-out", "codex: not run: not logged in (codex login)"),
])
def test_codex_run_outcomes(repo, tmp_path, mode, says):
    rd = make_run(repo, [])
    rc, out = run(repo, "codex", rd, env=fake_env(tmp_path, mode))
    assert rc == (0 if mode == "none" else 1), out
    assert status(rd)[0].startswith(says), status(rd)


def test_codex_not_installed(repo, tmp_path):
    rd = make_run(repo, [])
    rc, out = run(repo, "codex", rd, env=fake_env(tmp_path, path=str(tmp_path / "empty")))
    assert rc == 1
    assert status(rd) == ["codex: not run: codex not installed (npm install -g @openai/codex, "
                           "then codex login)"]


def test_codex_timeout(repo, tmp_path):
    rd = make_run(repo, [])
    rc, out = run(repo, "codex", rd, "--timeout", "2", env=fake_env(tmp_path, "sleep"))
    assert rc == 1
    assert status(rd) == ["codex: not run: timed out after 2 s"]


def test_codex_deadline_passed(repo, tmp_path):
    rd = make_run(repo, [])
    rc, out = run(repo, "codex", rd, "--deadline", "1000", env=fake_env(tmp_path))
    assert rc == 1
    assert status(rd) == ["codex: not run: time limit"]
    assert not (tmp_path / "codex-args.txt").exists()


def test_codex_head_moved(repo, tmp_path):
    rd = make_run(repo, [])
    git(repo, "checkout", "-q", "main")
    rc, out = run(repo, "codex", rd, env=fake_env(tmp_path))
    assert rc == 1 and status(rd)[0].startswith("codex: not run: HEAD is ")


def test_three_sources_keep_order(repo, tmp_path):
    rd = make_run(repo, [])
    run(repo, "codex", rd, env=fake_env(tmp_path))
    run(repo, "not-run", rd, "security-review", "time limit")
    run(repo, "add", rd, "code-review", reply(tmp_path, CODE_REVIEW, "c.txt"))
    assert status(rd) == ["code-review: ok, 3 candidates (1 pre-existing dropped)",
                           "security-review: not run: time limit", "codex: ok, 1 candidate"]


def test_codex_from_environment(repo, tmp_path):
    rd = make_run(repo, [])
    env = fake_env(tmp_path, path=str(tmp_path / "empty"))
    env["JREVIEW_CODEX"] = os.path.join(FAKE_CODEX, "codex")
    rc, out = run(repo, "codex", rd, env=env)
    assert rc == 0, out
    assert status(rd) == ["codex: ok, 1 candidate"]
