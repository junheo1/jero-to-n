"""Tests for harness/hooks/guard_git_push.py. Commands are only given to the hook as text, never run."""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOKS = Path(__file__).resolve().parents[2] / "harness/hooks"
spec = importlib.util.spec_from_file_location("guard_git_push", HOOKS / "guard_git_push.py")
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)

MINE = {"me", "me2"}


class PushTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup) if hasattr(cls, "addClassCleanup") else None
        cls.tmp = tmp
        cls.base = Path(tmp.name).resolve()
        cls.fork = cls.repo("fork", origin="git@github.com:me/app.git", upstream="https://github.com/corp/app.git")
        cls.direct = cls.repo("direct", origin="https://github.com/corp/app.git")
        cls.other_host = cls.repo("other-host", origin="git@ghe.example.com:me/app.git",
                                  upstream="https://ghe.example.com/corp/app.git")

    @classmethod
    def git(cls, path, *args):
        env = dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1")
        subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True, env=env)

    @classmethod
    def repo(cls, name, **remotes):
        path = cls.base / name
        path.mkdir()
        cls.git(path, "init", "-q")
        cls.git(path, "symbolic-ref", "HEAD", "refs/heads/work")
        for remote, url in remotes.items():
            cls.git(path, "remote", "add", remote, url)
        return path

    def skips(self, command, cwd=None):
        return guard.check("Bash", {"command": command}, str(cwd or self.fork), None, MINE)

    def assert_skipped(self, commands, cwd=None, why=""):
        for command in commands:
            with self.subTest(command):
                found = self.skips(command, cwd)
                self.assertTrue(found)
                self.assertIn(why, found[0][1])

    def assert_runs(self, commands, cwd=None):
        for command in commands:
            with self.subTest(command):
                self.assertEqual(self.skips(command, cwd), [])

    def test_my_remote(self):
        self.assert_runs([
            "git push", "git push origin", "git push -u origin work", "git push origin main", "git push origin HEAD:main",
            "git push --force origin work", "git push -f", "git push -fu origin work", "git push origin +work",
            "git push --force-with-lease origin work", "git push --force-with-lease=work origin work",
            "git push origin v1.0", "git push --tags", "git push origin a:b", "git push git@github.com:me2/x.git work",
            "git push https://token@github.com/Me/app work", "git push --force origin main-fix",
        ])

    def test_forced_push_to_a_protected_branch(self):
        self.assert_skipped([
            "git push --force origin main", "git push -f origin master", "git push origin +main", "git push origin main -f",
            "git push origin main --force-with-lease", "git push --force origin release/1.2",
            "git push origin +HEAD:refs/heads/main", "git push --force origin HEAD:main", "git push --force --all origin",
            "git push origin '+refs/heads/*:refs/heads/*'", "git switch main && git push --force",
            "git switch -c release/2 && git push -f origin HEAD", "git push -f origin work main",
        ], why="forced push")

    def test_branch_switched_in_the_same_command(self):
        path = self.repo("switch", origin="git@github.com:me/app.git")
        self.git(path, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "x")
        self.git(path, "branch", "main")
        self.assert_skipped(["git checkout main && git push -f", "git checkout - && git push -f",
                             "git checkout -t origin/main && git push -f"], path, why="forced push")
        self.assert_runs(["git checkout README.md && git push -f", "git push -f"], path)
        self.git(path, "checkout", "-q", "main")
        self.assert_skipped(["git push -f", "git checkout README.md && git push -f",
                             "git checkout work README.md && git push -f"], path, why="forced push")
        self.assert_runs(["git checkout work && git push -f", "git checkout -b new && git push -fu origin HEAD"], path)

    def test_deletion(self):
        self.assert_skipped([
            "git push origin :x", "git push origin +:x", "git push origin --delete x", "git push -d origin x",
            "git push origin :refs/tags/v1", "git push --delete origin v1",
        ], why="deletes a branch or tag")
        self.assert_skipped(["git push --mirror", "git push --mirror origin", "git push --prune origin"], why="can delete")

    def test_upstream(self):
        for cwd, remote in ((self.fork, "upstream"), (self.direct, "origin")):
            self.assert_skipped([
                f"git push {remote}", f"git push {remote} work", f"git push -f {remote} work", f"git push {remote} :x",
                f"git push --force {remote} main", f"git push --repo={remote}", f"git push {remote} v1.0",
            ], cwd, why="not my remote")
        self.assert_skipped(["git push", "git push -u origin HEAD"], self.direct, why="not my remote")
        self.assert_skipped(["git push git@github.com:corp/app.git work", "git push https://github.com/corp/app work"])

    def test_another_github_host(self):
        # Whose remote it is depends on the owner in the address, not on the host.
        self.assert_runs(["git push origin work", "git push -f origin work", "git push git@ghe.example.com:me2/x.git work"],
                         cwd=self.other_host)
        self.assert_skipped(["git push upstream work", "git push https://ghe.example.com/corp/app.git work"],
                            cwd=self.other_host, why="not my remote")
        self.assert_skipped(["git push -f origin main"], cwd=self.other_host, why="forced push")

    def test_fetching_is_free(self):
        self.assert_runs([
            "git fetch upstream", "git pull upstream main", "git pull --rebase upstream main", "git merge upstream/main",
            "git rebase upstream/main", "git fetch --prune upstream", "git remote -v", "git branch -D x", "git tag -d v1",
            "git fetch upstream && git merge upstream/main && git push origin main",
        ])
        self.assert_runs(["git pull", "git fetch origin"], self.direct)

    def test_unreadable_remote(self):
        self.assert_skipped([
            "git push missing work", "git push \"$NOT_SET_X\" work", "cd $NOT_SET_X && git push",
            "git config remote.origin.url x && git push", "git -c remote.origin.url=x push",
            "git remote rename upstream o2 && git push o2",
        ], why="cannot be read")
        self.assert_skipped(["git push -f origin $NOT_SET_X"], why="only known when")
        self.assert_skipped(["git push"], self.base, why="cannot be read")

    def test_default_remote_follows_git_settings(self):
        path = self.repo("settings", origin="git@github.com:me/app.git", upstream="git@github.com:corp/app.git")
        self.assert_runs(["git push"], path)
        self.git(path, "config", "branch.work.remote", "upstream")
        self.assert_skipped(["git push"], path, why="not my remote")
        self.git(path, "config", "remote.pushDefault", "origin")
        self.assert_runs(["git push"], path)
        self.git(path, "config", "branch.work.pushRemote", "upstream")
        self.assert_skipped(["git push"], path, why="not my remote")

    def test_push_address_wins(self):
        path = self.repo("pushurl", origin="git@github.com:corp/app.git")
        self.git(path, "remote", "set-url", "--push", "origin", "git@github.com:me/app.git")
        self.assert_runs(["git push origin work"], path)
        self.git(path, "remote", "set-url", "--add", "--push", "origin", "git@github.com:corp/app.git")
        self.assert_skipped(["git push origin work"], path, why="not my remote")
        path = self.repo("instead", origin="my:app")
        self.git(path, "config", "url.git@github.com:corp/.insteadOf", "my:")
        self.assert_skipped(["git push origin work"], path, why="not my remote")

    def test_settings_that_change_what_is_pushed(self):
        path = self.repo("modes", origin="git@github.com:me/app.git")
        self.git(path, "config", "push.default", "upstream")
        self.git(path, "config", "branch.work.merge", "refs/heads/main")
        self.assert_skipped(["git push -f"], path, why="forced push")
        self.git(path, "config", "remote.origin.mirror", "true")
        self.assert_skipped(["git push"], path, why="can delete")

    def test_hidden_pushes(self):
        (self.fork / "ship.sh").write_text("#!/bin/bash\nset -e\ngit push \"$1\" work\n")
        self.git(self.fork, "config", "alias.up", "push upstream")
        self.git(self.fork, "config", "alias.sh", "!git push upstream")
        self.assert_skipped([
            "bash -c 'git push upstream x'", "eval 'git push origin :x'", "if true; then git push upstream x; fi",
            "bash ship.sh upstream", "git up work", "git sh", "echo x | xargs git push upstream", "sudo git push upstream",
            f"cd / && git -C {self.fork} push upstream", f"cd {self.direct} && git push", "(git push upstream)",
            "git commit -m x && git push upstream x", "git remote add o2 git@github.com:corp/x.git && git push o2 work",
            "python3 -c \"import subprocess; subprocess.run(['git', 'push'])\"", "ssh host 'cd x && git push'",
            "python3 ~/.claude/jflow/jflow.py node gpu1 -- 'cd x && git push upstream'",
            "python3 -u ~/.claude/jflow/jflow.py node gpu1 git push upstream main --",
            "git send-pack origin", "find . -name x -exec git push upstream \\;", "git push --recurse-submodules=on-demand",
        ])
        self.assert_runs([
            "bash ship.sh origin", "git remote add o3 git@github.com:me/x.git && git push -u o3 work",
            "git commit -m 'git push upstream'", "echo git push upstream", "grep -rn 'git push' .",
            "git push --dry-run upstream", "git stash push", "git push -n origin :x",
        ])


class GitHubTest(unittest.TestCase):
    def skips(self, command):
        return guard.check("Bash", {"command": command}, "/", None, MINE)

    def test_allowed(self):
        for command in (
            "gh pr create --title a --body b", "gh pr create -R corp/app --draft --fill", "gh pr view 1 --comments",
            "gh pr list", "gh pr checkout 3", "gh pr diff 1", "gh run watch 1", "gh repo clone corp/app", "gh issue list",
            "gh run rerun 12 --failed", "gh pr checks 1",
            "gh api repos/corp/app/pulls/1/comments", "gh api -X GET search/issues -f q=x", "gh --version", "gh",
            "gh api graphql -f query='query { viewer { login } }'", "gh pr merge --help", "gh search code x",
            "gh repo sync me/app", "gh repo sync", "curl -s https://api.github.com/repos/corp/app", "gh -R corp/app pr view 1",
            # a GitHub server of one's own (GitHub Enterprise)
            "gh repo sync ghe.example.com/me/app", "gh repo sync https://ghe.example.com/me/app",
            "gh -R ghe.example.com/corp/app pr view 1", "gh pr checks https://ghe.example.com/corp/app/pull/3",
            "gh run rerun 12 --failed --repo ghe.example.com/corp/app",
            "gh api --hostname ghe.example.com repos/corp/app/pulls/1/comments",
            "gh api --hostname=ghe.example.com repos/corp/app/pulls/1/comments",
            "curl -s https://ghe.example.com/api/v3/repos/corp/app", "curl -d a=b https://example.com/form",
        ):
            with self.subTest(command):
                self.assertEqual(self.skips(command), [])

    def test_skipped(self):
        for command in (
            "gh pr merge 1", "gh pr close 1", "gh pr comment 1 -b x", "gh pr edit 1", "gh pr review 1 --approve",
            "gh -R corp/app pr merge 1", "gh issue create", "gh repo delete me/app", "gh release create v1", "gh workflow run x", "gh run cancel 12",
            "gh run delete 12",
            "gh api -X DELETE repos/me/app/git/refs/heads/x", "gh api repos/corp/app/issues -f title=x",
            "gh api --method=PATCH repos/a/b", "gh api graphql -f query='mutation { x }'", "gh api graphql -F query=@q.txt",
            "gh repo sync corp/app", "gh repo sync me/app --force", "bash -c 'gh pr merge 1'", "gh my-alias",
            "curl -X DELETE https://api.github.com/repos/me/app", "curl -d '{}' https://api.github.com/repos/a/b/issues",
            # a GitHub server of one's own (GitHub Enterprise)
            "curl -X POST https://ghe.example.com/api/v3/repos/o/r/issues",
            "curl -d '{}' https://ghe.example.com/api/v3/repos/a/b/issues",
            "curl --json '{}' https://ghe.example.com/api/graphql", "curl -XPATCH ghe.example.com/api/v3/repos/a/b",
            "gh repo sync ghe.example.com/corp/app", "gh repo sync https://ghe.example.com/corp/app",
            "gh repo sync ghe.example.com/me/app --force", "gh -R ghe.example.com/me/app pr merge 1",
            "gh api --hostname ghe.example.com -X POST repos/o/r/issues",
            "gh api --hostname=ghe.example.com repos/o/r/issues -f title=x",
            "gh api --hostname ghe.example.com graphql -f query='mutation { x }'",
        ):
            with self.subTest(command):
                self.assertTrue(self.skips(command))


class HookTest(unittest.TestCase):
    def test_owner(self):
        for url, want in (
            ("git@github.com:Me/app.git", "me"), ("ssh://git@github.com:22/me/app", "me"), ("work-alias:me/app", "me"),
            ("https://u:p@github.com/me/app/", "me"), ("/srv/me/app", None), ("../me/app", None),
            ("https://host/corp/me/app", None), ("file:///me/app", None),
        ):
            with self.subTest(url):
                self.assertEqual(guard.owner(url), want)

    def test_accounts_file(self):
        self.assertEqual(guard.accounts(), {"jun-heo", "junxnpng"})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a.txt"
            for text in (None, "# nobody\n"):
                if text is not None:
                    path.write_text(text)
                with self.assertRaises(guard.ConfigError):
                    guard.accounts(path)

    def test_exit_code_and_record(self):
        with tempfile.TemporaryDirectory() as state:
            def hook(command, tool="Bash"):
                data = {"session_id": "s", "cwd": "/", "tool_name": tool, "tool_input": {"command": command}}
                return subprocess.run([sys.executable, str(HOOKS / "guard_git_push.py")], input=json.dumps(data),
                                      capture_output=True, text=True, env=dict(os.environ, XDG_STATE_HOME=state))
            self.assertEqual(hook("gh pr list").returncode, 0)
            self.assertEqual(hook("gh pr merge 1", "apply_patch").returncode, 0)
            run = hook("git push https://user:secret@github.com/corp/app x")
            self.assertEqual((run.returncode, run.stdout), (2, ""))
            text = (Path(state) / "harness/skipped/s.jsonl").read_text()
            self.assertEqual(json.loads(text)["guard"], "guard_git_push")
            self.assertNotIn("secret", text + run.stderr)



class JflowExitTest(unittest.TestCase):
    """A jflow working copy sends its work out only with the receipts of its commit in the ledger."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.repo = self.base / "repo"
        self.repo.mkdir()
        self.ledger = self.base / "ledger.jsonl"
        self.git("init", "-q", "-b", "jflow/j1")
        self.git("remote", "add", "origin", "git@github.com:me/app.git")
        (self.repo / "a.txt").write_text("a\n")
        self.git("add", "-A")
        self.git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "work")
        self.commit = self.git("rev-parse", "HEAD")
        (self.repo / ".git/jflow.json").write_text(json.dumps(
            {"job": "j1", "ledger": str(self.ledger), "branch": "jflow/j1", "base": "origin/main"}))
        self.add("job.added", skip=["plan", "test"], exit=["pr"])

    def git(self, *args):
        env = dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1")
        return subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True, text=True,
                              env=env).stdout.strip()

    def add(self, kind, **fields):
        with open(self.ledger, "a", encoding="utf-8") as handle:
            handle.write(json.dumps({"t": "2026-01-01T00:00:00Z", "by": "x", "job": "j1", "kind": kind, **fields}) + "\n")

    def skips(self, command, cwd=None):
        return guard.check("Bash", {"command": command}, str(cwd or self.repo), None, MINE)

    COMMANDS = ("git push origin jflow/j1", "git push --force-with-lease origin jflow/j1", "git push",
                "gh pr create --title a --body b", "bash -c 'git push origin HEAD'")

    def test_skipped_without_receipts_and_runs_with_them(self):
        for command in self.COMMANDS:
            with self.subTest(command):
                found = self.skips(command)
                self.assertTrue(found)
                self.assertIn("lacks: verified record, work review approval", found[0][1])
        self.add("verified", commit=self.commit, status="pass")
        self.add("review.done", step="work-review", round=1, verdict="approve", commit=self.commit)
        for command in self.COMMANDS:
            with self.subTest(command):
                self.assertEqual(self.skips(command), [])

    def test_from_another_folder(self):
        found = self.skips(f"git -C {self.repo} push origin jflow/j1", cwd=self.base)
        self.assertIn("jflow: job j1 may not leave yet", found[0][1])
        found = self.skips(f"cd {self.repo} && gh pr create --fill", cwd=self.base)
        self.assertIn("jflow: job j1 may not leave yet", found[0][1])

    def test_reading_and_dry_runs_are_not_checked(self):
        for command in ("git push --dry-run origin jflow/j1", "gh pr view 1", "gh pr checks", "git fetch origin"):
            with self.subTest(command):
                self.assertEqual(self.skips(command), [])

    def test_a_job_registered_without_the_pr_exit(self):
        self.add("job.added", skip=["plan", "test"], exit=["none"])
        self.add("verified", commit=self.commit, status="pass")
        self.add("review.done", step="work-review", round=1, verdict="approve", commit=self.commit)
        self.assertIn("exit 'pr' registered for this job", self.skips("git push origin jflow/j1")[0][1])

    def test_a_missing_checker_skips(self):
        saved, guard.JFLOW = guard.JFLOW, self.base / "gone.py"
        self.addCleanup(setattr, guard, "JFLOW", saved)
        self.assertTrue(self.skips("git push origin jflow/j1"))


if __name__ == "__main__":
    unittest.main()
