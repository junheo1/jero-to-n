"""Tests for harness/jflow/jflow.py. Every repository is a throwaway one in a temporary folder."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

JFLOW = Path(__file__).resolve().parents[2] / "harness/jflow/jflow.py"


class JflowTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        # An empty home, so the user's git settings (signing, hooks, aliases) play no part.
        (self.tmp / "home").mkdir()
        self.env = {"PATH": os.environ["PATH"], "HOME": str(self.tmp / "home"), "GIT_CONFIG_NOSYSTEM": "1",
                    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
        self.source = self.tmp / "source"
        self.source.mkdir()
        self.git(self.source, "init", "--quiet", "-b", "main")
        (self.source / "app.txt").write_text("one\n")
        self.git(self.source, "add", "-A")
        self.git(self.source, "commit", "--quiet", "-m", "start")
        self.ledger = self.tmp / "ledger.jsonl"
        self.work_root = self.tmp / "work"

    def git(self, folder, *args):
        return subprocess.run(["git", "-C", str(folder), *args], env=self.env, check=True,
                              capture_output=True, text=True).stdout.strip()

    def jflow(self, *args, cwd=None):
        return subprocess.run([sys.executable, str(JFLOW), *args], env=self.env, cwd=str(cwd or self.tmp),
                              capture_output=True, text=True)

    def clone(self, job="j1", *extra):
        result = self.jflow("clone", job, "--source", str(self.source), "--base", "main",
                            "--work-root", str(self.work_root), "--ledger", str(self.ledger), *extra)
        self.assertEqual(result.returncode, 0, result.stderr)
        return self.work_root / job / "repo"

    def add(self, kind, job="j1", by="chief", **fields):
        with open(self.ledger, "a", encoding="utf-8") as handle:
            handle.write(json.dumps({"t": "2026-01-01T00:00:00Z", "by": by, "job": job, "kind": kind, **fields}) + "\n")

    def lines(self, kind=None):
        if not self.ledger.exists():
            return []
        found = [json.loads(raw) for raw in self.ledger.read_text().splitlines() if raw.strip().startswith("{")]
        return [line for line in found if kind is None or line["kind"] == kind]

    def commit(self, repo, name="app.txt", text="two\n", amend=False):
        (repo / name).write_text(text)
        self.git(repo, "add", "-A")
        self.git(repo, "commit", "--quiet", *(["--amend", "--no-edit"] if amend else ["-m", "change"]))
        return self.git(repo, "rev-parse", "HEAD")


class CloneTest(JflowTest):
    def test_makes_the_working_copy(self):
        repo = self.clone()
        self.assertEqual(self.git(repo, "rev-parse", "--abbrev-ref", "HEAD"), "jflow/j1")
        self.assertEqual(self.git(repo, "remote", "get-url", "--push", "origin"), "DISABLED")
        marker = json.loads((repo / ".git/jflow.json").read_text())
        self.assertEqual(marker, {"job": "j1", "ledger": str(self.ledger), "branch": "jflow/j1", "base": "origin/main"})
        self.assertEqual(self.lines(), [])  # clone writes no ledger line
        settings = json.loads((repo.parent / ".claude/settings.json").read_text())
        self.assertEqual(settings, {"worktree": {"bgIsolation": "none"}})
        self.assertEqual(self.git(repo, "status", "--porcelain"), "")

    def test_fork_and_upstream(self):
        fork = self.tmp / "fork.git"
        subprocess.run(["git", "clone", "--quiet", "--bare", str(self.source), str(fork)], env=self.env, check=True)
        repo = self.clone("j2", "--fork", str(fork), "--upstream", str(self.source))
        self.assertEqual(self.git(repo, "remote", "get-url", "--push", "origin"), str(fork))
        self.assertEqual(json.loads((repo / ".git/jflow.json").read_text())["base"], "upstream/main")

    def test_refuses(self):
        self.clone()
        again = self.jflow("clone", "j1", "--source", str(self.source), "--base", "main",
                           "--work-root", str(self.work_root), "--ledger", str(self.ledger))
        self.assertEqual(again.returncode, 2)
        self.assertIn("exists already", again.stderr)
        bad = self.jflow("clone", "Bad Name", "--source", str(self.source), "--base", "main",
                         "--work-root", str(self.work_root), "--ledger", str(self.ledger))
        self.assertEqual(bad.returncode, 2)
        self.assertFalse((self.work_root / "Bad Name").exists())


class BranchLengthTest(JflowTest):
    """Some hosts refuse a long branch name at the push, long after the job started."""
    def try_clone(self, job):
        return self.jflow("clone", job, "--source", str(self.source), "--base", "main",
                          "--work-root", str(self.work_root), "--ledger", str(self.ledger))

    def test_limit_of_the_default_policy(self):
        limit = json.loads((JFLOW.parent / "policy.json").read_text())["max_branch_length"]
        fits = "a" * (limit - len("jflow/"))
        self.assertEqual(self.try_clone(fits).returncode, 0)
        long = self.try_clone(fits + "b")
        self.assertEqual(long.returncode, 2)
        self.assertIn(f"longer than {limit}", long.stderr)
        self.assertFalse((self.work_root / (fits + "b")).exists())

    def test_policy_beside_the_ledger_wins(self):
        (self.tmp / "policy.json").write_text(json.dumps({"max_branch_length": 10}))
        self.assertEqual(self.try_clone("abcd").returncode, 0)
        self.assertEqual(self.try_clone("abcde").returncode, 2)
        (self.tmp / "policy.json").write_text(json.dumps({"max_branch_length": 0}))  # 0: no limit
        self.assertEqual(self.try_clone("a" * 60).returncode, 0)
        (self.tmp / "policy.json").write_text("{broken")
        self.assertIn("policy", self.try_clone("x").stderr)


class SubmitTest(JflowTest):
    def setUp(self):
        super().setUp()
        self.repo = self.clone()
        self.job = self.repo.parent
        self.add("job.added", skip=["test"])

    def test_pass_from_the_job_folder_and_from_the_repo(self):
        commit = self.commit(self.repo)
        result = self.jflow("submit", "--cmd", "test -f app.txt", cwd=self.job)
        self.assertEqual(result.returncode, 0, result.stderr)
        verified = self.lines("verified")[-1]
        self.assertEqual((verified["commit"], verified["status"], verified["by"]), (commit, "pass", "work"))
        self.assertTrue(Path(verified["log"]).is_file())
        self.assertEqual(self.lines("submitted")[-1]["commit"], commit)
        self.assertEqual(self.jflow("submit", "--cmd", "true", cwd=self.repo).returncode, 0)

    def test_no_command_is_recorded_as_skipped(self):
        self.commit(self.repo)
        self.assertEqual(self.jflow("submit", cwd=self.job).returncode, 0)
        self.assertEqual(self.lines("verified")[-1]["status"], "skipped")

    def test_basic_checks(self):
        cases = []
        (self.repo / "app.txt").write_text("dirty\n")
        cases.append(("clean tree", self.jflow("submit", cwd=self.job)))
        self.git(self.repo, "checkout", "--quiet", "--", "app.txt")
        cases.append(("one commit", self.jflow("submit", cwd=self.job)))  # no commit yet
        self.commit(self.repo)
        self.commit(self.repo, text="three\n")
        cases.append(("one commit", self.jflow("submit", cwd=self.job)))  # two commits
        self.add("submit.reset")  # three failures in a row would close submit
        self.git(self.repo, "switch", "--quiet", "-c", "other")
        cases.append(("branch", self.jflow("submit", cwd=self.job)))
        failed = self.lines("submit.failed")
        self.assertEqual(len(failed), len(cases))
        for (check, result), line in zip(cases, failed):
            self.assertEqual((result.returncode, line["check"]), (1, check), result.stderr)
        self.assertEqual(self.lines("submitted"), [])

    def test_any_exit_but_zero_fails(self):
        self.commit(self.repo)
        for code in (1, 2):
            result = self.jflow("submit", "--cmd", f"echo boom; exit {code}", cwd=self.job)
            self.assertEqual(result.returncode, 1)
            self.assertIn("boom", result.stderr)
        self.assertEqual([line["check"] for line in self.lines("submit.failed")], ["verify", "verify"])

    def test_timeout_fails(self):
        self.commit(self.repo)
        result = self.jflow("submit", "--cmd", "sleep 5", "--timeout", "1", cwd=self.job)
        self.assertEqual(result.returncode, 1)
        self.assertIn("timeout", Path(self.lines("submit.failed")[-1]["log"]).read_text())

    def test_closes_after_three_failures_and_opens_after_a_reset(self):
        self.commit(self.repo)
        for _ in range(3):
            self.assertEqual(self.jflow("submit", "--cmd", "false", cwd=self.job).returncode, 1)
        blocked = self.lines("submit.blocked")
        self.assertEqual(len(blocked), 1)
        report = Path(blocked[0]["file"]).read_text()
        self.assertEqual(report.count("check `verify`"), 3)
        refused = self.jflow("submit", "--cmd", "true", cwd=self.job)
        self.assertEqual(refused.returncode, 3)
        self.assertEqual(len(self.lines("submit.failed")), 3)  # a refused submit is not counted
        self.add("submit.reset")
        self.assertEqual(self.jflow("submit", "--cmd", "true", cwd=self.job).returncode, 0)

    def test_a_success_starts_the_count_again(self):
        self.commit(self.repo)
        for cmd, code in (("false", 1), ("false", 1), ("true", 0), ("false", 1), ("false", 1)):
            self.assertEqual(self.jflow("submit", "--cmd", cmd, cwd=self.job).returncode, code)
        self.assertEqual(self.lines("submit.blocked"), [])

    def test_outside_a_working_copy(self):
        result = self.jflow("submit", cwd=self.source)
        self.assertEqual(result.returncode, 2)
        self.assertIn("no jflow job here", result.stderr)


class TestStepTest(JflowTest):
    def setUp(self):
        super().setUp()
        self.repo = self.clone()
        self.job = self.repo.parent
        self.add("job.added", skip=[])

    def lock(self, cmd="grep -q expected tests/test_a.txt"):
        (self.repo / "tests").mkdir(exist_ok=True)
        (self.repo / "tests/test_a.txt").write_text("expected\n")
        result = self.jflow("submit", "--step", "test", "--cmd", cmd, "repo/tests/test_a.txt", cwd=self.job)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_work_waits_for_the_tests(self):
        self.commit(self.repo)
        result = self.jflow("submit", "--cmd", "true", cwd=self.job)
        self.assertEqual(result.returncode, 4)
        self.assertEqual(self.lines("submit.failed"), [])
        self.add("test.skipped", reason="needs hardware")
        self.assertEqual(self.jflow("submit", "--cmd", "true", cwd=self.job).returncode, 0)

    def test_recorded_command_runs_and_wins_over_the_work_sessions_own(self):
        self.lock()
        lock = self.lines("tests.locked")[-1]
        self.assertEqual((lock["by"], list(lock["files"])), ("test", ["tests/test_a.txt"]))
        self.commit(self.repo)  # the commit holds the test file too
        result = self.jflow("submit", "--cmd", "false", cwd=self.job)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.lines("verified")[-1]["cmd"], "grep -q expected tests/test_a.txt")

    def test_changed_or_missing_test_file_fails(self):
        self.lock(cmd="true")
        (self.repo / "app.txt").write_text("two\n")
        self.commit(self.repo, name="tests/test_a.txt", text="weakened\n")
        self.assertEqual(self.jflow("submit", cwd=self.job).returncode, 1)
        self.git(self.repo, "rm", "--quiet", "tests/test_a.txt")
        self.git(self.repo, "commit", "--quiet", "--amend", "--no-edit")
        self.assertEqual(self.jflow("submit", cwd=self.job).returncode, 1)
        details = [line["detail"] for line in self.lines("submit.failed")]
        self.assertIn("differs", details[0])
        self.assertIn("not in the commit", details[1])
        self.assertEqual([line["check"] for line in self.lines("submit.failed")], ["test files", "test files"])

    def test_a_new_record_replaces_the_old_one(self):
        self.lock(cmd="true")
        (self.repo / "tests/test_a.txt").write_text("fixed by the test session\n")
        self.assertEqual(self.jflow("submit", "--step", "test", "--cmd", "true", "tests/test_a.txt",
                                    cwd=self.repo).returncode, 0)
        self.commit(self.repo)
        self.assertEqual(self.jflow("submit", cwd=self.job).returncode, 0)

    def test_refuses_bad_test_files(self):
        (self.repo / "empty.txt").write_text("\n")
        for files in (["repo/empty.txt"], ["repo/none.txt"], [str(self.source / "app.txt")], []):
            result = self.jflow("submit", "--step", "test", "--cmd", "true", *files, cwd=self.job)
            self.assertEqual(result.returncode, 2, files)
        self.assertEqual(self.jflow("submit", "--step", "test", "repo/app.txt", cwd=self.job).returncode, 2)
        self.assertEqual(self.lines("tests.locked"), [])


class StatusTest(JflowTest):
    def test_receipts_and_counts(self):
        repo = self.clone()
        self.add("job.added", skip=["test"])
        commit = self.commit(repo)
        self.jflow("submit", "--cmd", "false", cwd=repo)
        self.jflow("submit", "--cmd", "true", cwd=repo)
        text = self.jflow("status", cwd=repo).stdout
        self.assertIn("missing receipts: plan approval, work review approval", text)
        self.assertIn("submit failures: 1 in all, 0 in a row", text)
        self.assertIn(f"commit: {commit}  verify: pass", text)

        self.add("submitted", by="plan", step="plan")
        self.add("review.done", by="review", step="plan-review", round=1, verdict="changes")
        self.add("submitted", by="plan", step="plan")
        self.add("review.done", by="review", step="plan-review", round=2, verdict="approve")
        self.add("review.done", by="review", step="work-review", round=1, verdict="approve", commit=commit)
        with open(self.ledger, "a") as handle:
            handle.write("not json\n[1]\n")
        text = self.jflow("status", "j1", "--ledger", str(self.ledger)).stdout
        self.assertIn("missing receipts: none", text)
        self.assertIn("plan-review: 2 round(s): changes, approve", text)
        self.assertIn("2 ledger line(s) could not be read", text)
        self.assertNotIn("pr:", text)
        self.add("session.started", job="j1 broken name")
        self.assertNotIn("broken", self.jflow("status", "--ledger", str(self.ledger)).stdout)
        self.assertNotIn("returned", text + "questions waiting")

        self.add("question", by="work", n=1, to="user", file="out/question-1.md")
        self.add("question", by="work", n=2, to="user", file="out/question-2.md")
        self.add("question", by="work", n=3, to="plan", file="out/question-3.md")
        self.add("answer", n=1, file="out/answer-1.md")
        self.add("plan.returned", reason="review limit", file="out/returned.md")
        self.add("job.stopped", reason="the plan is right", file="out/stopped.md")
        text = self.jflow("status", "j1", "--ledger", str(self.ledger)).stdout
        self.assertIn("j1: stopped (the plan is right)", text)
        self.assertIn("  returned to the plan: review limit\n", text)
        self.assertIn("  questions waiting for the user: 2\n", text)

        self.add("pr.opened", by="work", url="https://example.invalid/pr/1", commit=commit)
        text = self.jflow("status", "j1", "--ledger", str(self.ledger)).stdout
        self.assertIn("  pr: https://example.invalid/pr/1  ci: -\n", text)
        self.add("ci", result="fail", commit=commit, checks=["test"])
        self.add("ci", result="pass", commit=commit)
        self.assertIn("pr/1  ci: pass\n", self.jflow("status", "j1", "--ledger", str(self.ledger)).stdout)
        self.add("pr.opened", by="work", url="https://example.invalid/pr/1", commit="0" * 40)
        text = self.jflow("status", "j1", "--ledger", str(self.ledger)).stdout
        self.assertIn("pr: https://example.invalid/pr/1  (of an older commit)  ci: -", text)
        self.add("pr.updated", by="work", url="https://example.invalid/pr/1", commit=commit)
        self.assertIn("pr/1  ci: pass\n", self.jflow("status", "j1", "--ledger", str(self.ledger)).stdout)

    def test_approval_of_another_commit_or_an_older_plan_does_not_count(self):
        repo = self.clone()
        self.add("job.added", skip=["test"])
        old = self.commit(repo)
        self.jflow("submit", cwd=repo)
        self.add("review.done", by="review", step="plan-review", round=1, verdict="approve")
        self.add("submitted", by="plan", step="plan")  # the plan changed after its approval
        self.add("review.done", by="review", step="work-review", round=1, verdict="approve", commit=old)
        self.commit(repo, text="three\n", amend=True)
        self.jflow("submit", cwd=repo)
        text = self.jflow("status", cwd=repo).stdout
        self.assertIn("missing receipts: plan approval, work review approval", text)

    def test_skipped_plan_and_unknown_job(self):
        repo = self.clone()
        self.add("job.added", skip=["plan", "test"])
        self.assertIn("missing receipts: verified record, work review approval", self.jflow("status", cwd=repo).stdout)
        self.assertEqual(self.jflow("status", "nope", "--ledger", str(self.ledger)).returncode, 2)


class CheckExitTest(JflowTest):
    def setUp(self):
        super().setUp()
        self.repo = self.clone()
        self.add("job.added", skip=["test"], exit=["pr"])
        self.commit_id = self.commit(self.repo)
        self.jflow("submit", cwd=self.repo)

    def approve(self, commit=None):
        self.add("review.done", by="review", step="plan-review", round=1, verdict="approve")
        self.add("review.done", by="review", step="work-review", round=1, verdict="approve",
                 commit=commit or self.commit_id)

    def check(self, *args, cwd=None):
        return self.jflow("check-exit", *args, cwd=cwd or self.repo)

    def test_lists_what_is_missing(self):
        result = self.check("--exit", "pr")
        self.assertEqual(result.returncode, 1)
        self.assertIn("lacks: plan approval, work review approval", result.stderr)

    def test_passes_with_every_receipt(self):
        self.approve()
        self.assertEqual(self.check("--exit", "pr").returncode, 0)
        self.assertEqual(self.check("--exit", "pr", "--repo", str(self.repo), cwd=self.tmp).returncode, 0)

    def test_checks_the_tip_of_the_job_branch_not_what_is_checked_out(self):
        self.approve()
        self.git(self.repo, "switch", "--quiet", "--detach", "origin/main")
        self.assertEqual(self.check().returncode, 0)
        self.git(self.repo, "switch", "--quiet", "jflow/j1")
        self.commit(self.repo, text="changed after the approval\n", amend=True)
        result = self.check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("verified record, work review approval", result.stderr)
        self.assertEqual(self.check("--commit", self.commit_id).returncode, 0)

    def test_an_exit_the_job_was_not_registered_with(self):
        self.approve()
        result = self.check("--exit", "file")
        self.assertEqual(result.returncode, 1)
        self.assertIn("exit 'file' registered for this job", result.stderr)

    def test_a_plain_repository_passes(self):
        result = self.check(cwd=self.source)
        self.assertEqual(result.returncode, 0)
        self.assertIn("nothing to check", result.stdout)


class ResearchTest(JflowTest):
    """A job without a repository: one result file, pinned by its hash."""

    def setUp(self):
        super().setUp()
        result = self.jflow("open", "r1", "--work-root", str(self.work_root), "--ledger", str(self.ledger))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.folder = self.work_root / "r1"
        self.add("job.added", job="r1", exit=["file"], skip=[])
        self.dest = self.tmp / "published/answer.md"

    def approve(self, pin):
        self.add("submitted", job="r1", by="plan", step="plan")
        self.add("review.done", job="r1", by="review", step="plan-review", round=1, verdict="approve")
        self.add("review.done", job="r1", by="review", step="work-review", round=1, verdict="approve", commit=pin)

    def test_open_refuses_a_second_job_in_the_folder(self):
        self.assertTrue((self.folder / "out").is_dir())
        again = self.jflow("open", "r1", "--work-root", str(self.work_root), "--ledger", str(self.ledger))
        self.assertEqual(again.returncode, 2)

    def test_submit_needs_the_result_file_and_pins_its_hash(self):
        self.assertEqual(self.jflow("submit", cwd=self.folder).returncode, 1)
        self.assertEqual(self.lines("submit.failed")[-1]["check"], "result file")
        (self.folder / "out/result.md").write_text("# Answer\n")
        self.assertEqual(self.jflow("submit", cwd=self.folder).returncode, 0)
        pin = "sha256:" + hashlib.sha256(b"# Answer\n").hexdigest()
        self.assertEqual(self.lines("submitted")[-1]["commit"], pin)
        self.assertEqual(self.lines("verified")[-1]["status"], "skipped")
        self.assertEqual(self.jflow("submit", "--cmd", "grep -q Answer out/result.md", cwd=self.folder).returncode, 0)
        self.assertEqual(self.lines("verified")[-1]["status"], "pass")
        self.assertEqual(self.jflow("submit", "--cmd", "grep -q Nothing out/result.md", cwd=self.folder).returncode, 1)

    def test_export_copies_only_an_approved_file(self):
        (self.folder / "out/result.md").write_text("# Answer\n")
        self.jflow("submit", cwd=self.folder)
        pin = self.lines("submitted")[-1]["commit"]
        refused = self.jflow("export", str(self.dest), cwd=self.folder)
        self.assertEqual(refused.returncode, 1)
        self.assertIn("plan approval, work review approval", refused.stderr)
        self.approve(pin)
        self.assertEqual(self.jflow("export", str(self.dest), cwd=self.folder).returncode, 0)
        self.assertEqual(self.dest.read_text(), "# Answer\n")
        self.assertEqual(self.lines("exported")[-1]["commit"], pin)
        self.assertIn("missing receipts: none", self.jflow("status", "r1", "--ledger", str(self.ledger)).stdout)

        # A file changed after the review has no receipts, and an existing destination is kept.
        (self.folder / "out/result.md").write_text("# Another answer\n")
        changed = self.jflow("export", str(self.dest), "--replace", cwd=self.folder)
        self.assertEqual(changed.returncode, 1)
        self.assertIn("verified record, work review approval", changed.stderr)
        (self.folder / "out/result.md").write_text("# Answer\n")
        self.assertIn("exists", self.jflow("export", str(self.dest), cwd=self.folder).stderr)
        self.assertEqual(self.jflow("export", str(self.dest), "--replace", cwd=self.folder).returncode, 0)

    def test_export_needs_the_exit_file_and_a_job_without_a_repository(self):
        (self.folder / "out/result.md").write_text("# Answer\n")
        self.jflow("submit", cwd=self.folder)
        self.approve(self.lines("submitted")[-1]["commit"])
        self.add("job.added", job="r1", exit=["none"], skip=[])
        self.assertIn("exit 'file' registered", self.jflow("export", str(self.dest), cwd=self.folder).stderr)
        repo = self.clone()
        self.assertEqual(self.jflow("export", str(self.dest), cwd=repo).returncode, 2)


class VaultTest(JflowTest):
    """The exit vault: commit the approved result into a vault working copy."""
    approve = ResearchTest.approve

    def setUp(self):
        super().setUp()
        self.assertEqual(self.jflow("open", "r1", "--work-root", str(self.work_root), "--ledger",
                                    str(self.ledger)).returncode, 0)
        self.folder = self.work_root / "r1"
        self.add("job.added", job="r1", exit=["vault"], skip=[])
        self.vault = self.tmp / "vault"
        self.vault.mkdir()
        self.git(self.vault, "init", "--quiet", "-b", "main")
        (self.vault / "index.md").write_text("# Vault\n")
        self.git(self.vault, "add", "-A")
        self.git(self.vault, "commit", "--quiet", "-m", "start")
        self.config({"repo": str(self.vault), "branch": "main", "publish": "echo published > site.html"})
        (self.folder / "out/result.md").write_text("# Answer\n")
        self.jflow("submit", cwd=self.folder)
        self.pin = self.lines("submitted")[-1]["commit"]

    def config(self, data):
        (self.tmp / "vault.json").write_text(json.dumps(data))

    def export(self, *args):
        return self.jflow("export", "--vault", *args, cwd=self.folder)

    def test_commits_the_approved_file_alone_and_publishes(self):
        refused = self.export("notes/answer.md")
        self.assertEqual(refused.returncode, 1)
        self.assertIn("work review approval", refused.stderr)
        self.approve(self.pin)
        result = self.export("notes/answer.md")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("git -C", result.stdout)
        self.assertEqual((self.vault / "notes/answer.md").read_text(), "# Answer\n")
        self.assertEqual(self.git(self.vault, "log", "--format=%s", "-1"), "r1: add notes/answer.md")
        self.assertEqual(self.git(self.vault, "show", "--name-only", "--format=", "HEAD"), "notes/answer.md")
        self.assertEqual((self.vault / "site.html").read_text(), "published\n")
        line = self.lines("exported")[-1]
        self.assertEqual((line["commit"], line["published"], line["vault_commit"]),
                         (self.pin, "pass", self.git(self.vault, "rev-parse", "HEAD")))
        # The untracked file publish wrote does not block the next export.
        self.assertIn("exists", self.export("notes/answer.md").stderr)
        again = self.export("notes/answer.md", "--replace")
        self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
        self.assertIn("missing receipts: none", self.jflow("status", "r1", "--ledger", str(self.ledger)).stdout)

    def test_refuses_a_vault_that_is_not_ready(self):
        self.approve(self.pin)
        (self.vault / "index.md").write_text("changed\n")
        self.assertIn("without changes of its own", self.export("a.md").stderr)
        self.git(self.vault, "checkout", "--quiet", "--", "index.md")
        self.git(self.vault, "switch", "--quiet", "-c", "other")
        self.assertIn("on its branch main (it is on other)", self.export("a.md").stderr)
        self.git(self.vault, "switch", "--quiet", "main")
        for path in ("../outside.md", "/tmp/x.md", ".git/x.md", "a/../../x.md"):
            with self.subTest(path):
                result = self.export(path)
                self.assertEqual(result.returncode, 2)
                self.assertIn("inside the vault", result.stderr)
        self.add("job.added", job="r1", exit=["file"], skip=[])
        self.assertIn("exit 'vault' registered", self.export("a.md").stderr)
        self.assertFalse((self.vault / "a.md").exists())

    def test_a_failed_publish_keeps_the_commit(self):
        self.approve(self.pin)
        self.config({"repo": str(self.vault), "branch": "main", "publish": "exit 3"})
        result = self.export("a.md")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.lines("exported")[-1]["published"], "fail (exit 3)")
        self.assertEqual(self.git(self.vault, "log", "--format=%s", "-1"), "r1: add a.md")

    def test_refuses_links_folders_and_ignored_paths(self):
        self.approve(self.pin)
        outside = self.tmp / "outside"
        outside.mkdir()
        (self.vault / "link").symlink_to(outside)
        (self.vault / "f.md").symlink_to(outside / "victim.txt")
        (self.vault / "d").mkdir()
        (self.vault / ".gitignore").write_text("secret/\n")
        self.git(self.vault, "add", "-A")
        self.git(self.vault, "commit", "--quiet", "-m", "links")
        for path in ("link/x.md", "f.md"):
            with self.subTest(path):
                result = self.export(path, "--replace")
                self.assertEqual(result.returncode, 2)
                self.assertIn("through no symbolic link", result.stderr)
        self.assertEqual(list(outside.iterdir()), [])
        self.assertIn("is a folder", self.export("d", "--replace").stderr)
        result = self.export("secret/x.md")
        self.assertEqual(result.returncode, 1)
        self.assertIn("is ignored", result.stderr)
        self.assertFalse((self.vault / "secret").exists())

    def test_a_failed_commit_leaves_the_vault_as_it_was(self):
        self.approve(self.pin)
        hook = self.vault / ".git/hooks/pre-commit"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)
        for path, replace in (("new.md", ()), ("index.md", ("--replace",))):
            with self.subTest(path):
                result = self.export(path, *replace)
                self.assertEqual(result.returncode, 1)
                self.assertIn("the vault is as it was", result.stderr)
                self.assertEqual(self.git(self.vault, "status", "--porcelain"), "")
        self.assertEqual((self.vault / "index.md").read_text(), "# Vault\n")
        self.assertFalse(self.lines("exported"))
        hook.unlink()
        self.assertEqual(self.export("new.md").returncode, 0)

    def test_a_failed_publish_says_not_to_push_and_the_job_has_not_left(self):
        self.approve(self.pin)
        self.config({"repo": str(self.vault), "branch": "main", "publish": "exit 3"})
        result = self.export("a.md")
        self.assertIn("Do not push", result.stderr)
        self.assertNotIn("Push it", result.stdout)
        self.assertIn("0/1", self.jflow("status", "--stats", "--ledger", str(self.ledger)).stdout)
        self.add("vault.pushed", job="r1", by="work", commit="abc")
        self.assertIn("1/1", self.jflow("status", "--stats", "--ledger", str(self.ledger)).stdout)

    def test_the_push_command_quotes_the_path(self):
        self.approve(self.pin)
        spaced = self.tmp / "my vault"
        self.vault.rename(spaced)
        self.config({"repo": str(spaced), "branch": "main"})
        result = self.export("a.md")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"git -C '{spaced}' push origin main", result.stdout)

    def test_needs_the_vault_file(self):
        self.approve(self.pin)
        (self.tmp / "vault.json").unlink()
        self.assertIn("needs", self.export("a.md").stderr)
        self.config({"repo": str(self.vault)})
        self.assertIn('"repo" and "branch"', self.export("a.md").stderr)


class StatsTest(JflowTest):
    def stats(self, *args):
        result = self.jflow("status", "--stats", "--ledger", str(self.ledger), *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def line(self, minute, kind, job, by="chief", **fields):
        with open(self.ledger, "a", encoding="utf-8") as handle:
            handle.write(json.dumps({"t": f"2026-01-01T00:{minute:02d}:00Z", "by": by, "job": job, "kind": kind,
                                     **fields}) + "\n")

    def test_counts_reviews_people_and_loops(self):
        # a: approved at once, exported, nobody involved.
        self.line(0, "job.added", "a", flow="research", type="web", exit=["file"])
        self.line(0, "step.started", "a", step="plan", round=1)
        self.line(2, "submitted", "a", by="plan", step="plan")
        self.line(2, "step.started", "a", step="plan-review", round=1)
        self.line(3, "review.done", "a", by="review", step="plan-review", round=1, verdict="approve")
        self.line(3, "step.started", "a", step="work", round=1)
        self.line(7, "verified", "a", by="work", step="work", commit="sha256:1", status="skipped")
        self.line(7, "submitted", "a", by="work", step="work", commit="sha256:1")
        self.line(7, "step.started", "a", step="work-review", round=1)
        self.line(9, "review.done", "a", by="review", step="work-review", round=1, verdict="approve")
        self.line(10, "exported", "a", by="work", dest="/x", commit="sha256:1")
        self.line(10, "job.closed", "a", reason="done")
        # b: two plan rounds, three work rounds (work twice, test once), a question, a restart, a pull request.
        self.line(0, "job.added", "b", flow="code", type="fix", exit=["pr"])
        self.line(1, "review.done", "b", by="review", step="plan-review", round=1, verdict="changes", high=2)
        self.line(2, "review.done", "b", by="review", step="plan-review", round=2, verdict="approve")
        self.line(3, "question", "b", by="work", n=1, to="user", file="q")
        self.line(8, "answer", "b", n=1, file="a", **{"from": "user"})
        self.line(9, "question", "b", by="work", n=2, to="user", file="q")
        self.line(9, "answer", "b", n=2, file="a", **{"from": "chief"})
        self.line(9, "question", "b", by="work", n=3, to="test", criterion="C1", file="q")
        self.line(10, "submit.failed", "b", by="work", check="verify")
        self.line(11, "session.restarted", "b", step="work", reason="gone")
        self.line(12, "verified", "b", by="work", step="work", commit="c1", status="pass")
        self.line(13, "review.done", "b", by="review", step="work-review", round=1, verdict="changes", high=3,
                  targets=["work"])
        self.line(14, "review.done", "b", by="review", step="work-review", round=2, verdict="changes",
                  targets=["work", "test"])
        self.line(15, "review.done", "b", by="review", step="work-review", round=3, verdict="approve")
        self.line(20, "pr.opened", "b", by="work", url="u", commit="c1")
        self.line(21, "ci", "b", result="fail", commit="c1", checks=["t"])
        self.line(22, "ci.fix", "b", n=1, cause="this change", file="f")
        self.line(23, "pr.updated", "b", by="work", url="u", commit="c2")
        self.line(24, "feedback", "b", n=1, comments=4, file="f")
        # c: still running; d: stopped at a limit after a return to the plan.
        self.line(0, "job.added", "c", flow="code", type="fix", exit=["none"])
        self.line(0, "job.added", "d", flow="code", type="fix", exit=["none"])
        self.line(5, "plan.returned", "d", reason="review limit", file="r")
        self.line(6, "job.stopped", "d", reason="plan kept", file="s")
        with open(self.ledger, "a") as handle:
            handle.write("broken\n")

        text = self.stats()
        self.assertIn("jobs: 4 in the ledger, 3 counted, 1 still open", text)
        rows = {line.split()[0]: line.split() for line in text.split("Reviews by flow and type")[0].splitlines()
                if line.startswith("  ") and "group" not in line}
        # group, jobs, plan 1st ok, work 1st ok, median plan rounds, median work rounds, no person, minutes
        self.assertEqual(rows["research"], ["research", "1", "1/1", "(100%)", "1/1", "(100%)", "1", "1", "1/1", "(100%)", "10"])
        self.assertEqual(rows["code"], ["code", "2", "0/1", "(0%)", "0/1", "(0%)", "2", "3", "0/2", "(0%)", "13"])
        self.assertIn("code / fix", text)
        self.assertIn("by who had to fix: plan 2, work 4, test 1, unknown 0", text)
        self.assertIn("1/3 (33%) jobs reached their exit with no person", text)
        self.assertIn("questions to the user 2, stops at a limit 1, user commands on the way 2, minutes waiting for "
                      "answers 5", text)
        self.assertIn("Assumed by chief: 1 answers", text)
        self.assertIn("failed submits 1, restarts 1, returns to the plan 1, objections to tests 1", text)
        self.assertIn("plan 2, plan-review 1, work 4, work-review 2", text)
        self.assertIn("verify pass 1, skipped 1", text)
        self.assertIn("CI failures 1, reruns 0, CI fixes 1, feedback 1 (4 comments), pushes again 1", text)
        self.assertIn("  c: code/fix, open, no review yet, running", text)
        self.assertIn("  d: code/fix, stopped, no review yet, 6 min", text)
        self.assertIn("1 ledger line(s) could not be read", text)

    def test_one_job_and_an_empty_ledger(self):
        self.assertIn("jobs: 0 in the ledger", self.stats())
        self.line(0, "job.added", "a", flow="code", type="feature", exit=["none"])
        self.line(0, "job.added", "b", flow="code", type="feature", exit=["none"])
        self.line(4, "job.closed", "b", reason="cancelled")
        text = self.stats("b")
        self.assertIn("jobs: 1 in the ledger, 1 counted", text)
        self.assertIn("0/1 (0%) jobs reached their exit", text)
        self.assertNotIn("  a:", text)


if __name__ == "__main__":
    unittest.main()
