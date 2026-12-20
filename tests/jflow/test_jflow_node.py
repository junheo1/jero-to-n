"""Tests for jflow node (harness/jflow/jflow_node.py). A fake ssh runs the remote command here."""
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

JFLOW = Path(__file__).resolve().parents[2] / "harness/jflow/jflow.py"

FAKE_SSH = """#!/bin/sh
# Fake ssh: drop the options, note the destination, run the remote command here.
while [ "$1" = "-o" ]; do shift 2; done
echo "$1" >> "$SSH_LOG"
if [ "$1" = "show" ]; then shift; cat > /dev/null; echo "$*"; exit 0; fi
shift
exec sh -c "$*"
"""


class NodeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        (self.tmp / "home").mkdir()
        (self.tmp / "bin").mkdir()
        ssh = self.tmp / "bin/ssh"
        ssh.write_text(FAKE_SSH)
        ssh.chmod(ssh.stat().st_mode | stat.S_IEXEC)
        self.env = {"PATH": f"{self.tmp / 'bin'}:{os.environ['PATH']}", "HOME": str(self.tmp / "home"),
                    "GIT_CONFIG_NOSYSTEM": "1", "SSH_LOG": str(self.tmp / "ssh.log"),
                    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
        source = self.tmp / "source"
        source.mkdir()
        self.git(source, "init", "--quiet", "-b", "main")
        (source / "app.txt").write_text("one\n")
        (source / ".gitignore").write_text("build/\n")
        self.git(source, "add", "-A")
        self.git(source, "commit", "--quiet", "-m", "start")
        self.ledger = self.tmp / "chief/ledger.jsonl"
        self.ledger.parent.mkdir()
        self.remote = self.tmp / "remote"
        (self.tmp / "chief/nodes.json").write_text(json.dumps({
            "gpu1": {"ssh": "me@gpu1", "root": str(self.remote), "about": "two GPUs"},
            "gpu2": {"ssh": "gpu2"}, "show": {"ssh": "show"}}))
        result = self.jflow("clone", "j1", "--source", str(source), "--base", "main",
                            "--work-root", str(self.tmp / "work"), "--ledger", str(self.ledger))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.job = self.tmp / "work/j1"
        self.repo = self.job / "repo"

    def git(self, folder, *args):
        return subprocess.run(["git", "-C", str(folder), *args], env=self.env, check=True,
                              capture_output=True, text=True).stdout.strip()

    def jflow(self, *args, cwd=None):
        return subprocess.run([sys.executable, str(JFLOW), *args], env=self.env, cwd=str(cwd or self.tmp),
                              capture_output=True, text=True)

    def add(self, kind, **fields):
        with open(self.ledger, "a", encoding="utf-8") as handle:
            handle.write(json.dumps({"t": "2026-01-01T00:00:00Z", "by": "chief", "job": "j1", "kind": kind,
                                     **fields}) + "\n")

    def test_runs_on_an_allowed_node_with_the_working_tree(self):
        self.add("job.added", nodes=["gpu1"], sudo=False)
        (self.repo / "new.txt").write_text("untracked\n")
        (self.repo / "build").mkdir()
        (self.repo / "build/out.o").write_text("ignored\n")
        result = self.jflow("node", "gpu1", "--", "cat app.txt new.txt; pwd", cwd=self.job)
        self.assertEqual(result.returncode, 0, result.stderr)
        tree = self.remote / "j1/tree"
        self.assertEqual(result.stdout.splitlines(), ["one", "untracked", str(tree)])
        self.assertFalse((tree / "build").exists())
        self.assertTrue((tree / ".gitignore").exists())
        self.assertEqual(set((self.tmp / "ssh.log").read_text().split()), {"me@gpu1"})

    def test_passes_the_exit_code_and_quotes_several_words(self):
        self.add("job.added", nodes=["gpu1"], sudo=False)
        result = self.jflow("node", "gpu1", "--", "sh", "-c", "exit 7", cwd=self.repo)
        self.assertEqual(result.returncode, 7, result.stderr)

    def test_refuses_a_node_the_job_may_not_use(self):
        self.add("job.added", nodes=["gpu1"], sudo=False)
        result = self.jflow("node", "gpu2", "--", "true", cwd=self.job)
        self.assertEqual(result.returncode, 2)
        self.assertIn("may not use node gpu2", result.stderr)
        self.assertFalse((self.tmp / "ssh.log").exists())

    def test_refuses_a_node_missing_from_nodes_json(self):
        self.add("job.added", nodes=["gpu3"], sudo=False)
        result = self.jflow("node", "gpu3", "--", "true", cwd=self.job)
        self.assertEqual(result.returncode, 2)
        self.assertIn("not in", result.stderr)

    def test_sudo_only_when_allowed(self):
        self.add("job.added", nodes=["gpu1"], sudo=False)
        for cmd in ("sudo true", "make && sudo -n true", "x;sudo y", "su -c id", "doas id", "pkexec id"):
            result = self.jflow("node", "gpu1", "--", cmd, cwd=self.job)
            self.assertEqual(result.returncode, 2, cmd)
            self.assertIn("may not use sudo", result.stderr)
        self.assertEqual(self.jflow("node", "gpu1", "--", "echo pseudo-sudo-x", cwd=self.job).returncode, 0)
        self.add("nodes.allowed", nodes=["gpu2"], sudo=True)
        result = self.jflow("node", "gpu1", "--", "echo sudo is allowed", cwd=self.job)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_lists_the_nodes_of_the_job(self):
        self.add("job.added", nodes=["gpu1"], sudo=False)
        self.add("nodes.allowed", nodes=["gpu2"])
        result = self.jflow("node", cwd=self.job)
        self.assertEqual(result.stdout.splitlines(), ["gpu1: two GPUs", "gpu2: ", "sudo: not allowed"])

    def test_no_node_without_a_line(self):
        self.add("job.added", exit=["none"])
        self.assertIn("may use no node", self.jflow("node", cwd=self.job).stdout)
        self.assertEqual(self.jflow("node", "gpu1", "--", "true", cwd=self.job).returncode, 2)

    def test_names_files_left_from_an_earlier_copy_and_deletes_nothing(self):
        self.add("job.added", nodes=["gpu1"], sudo=False)
        (self.repo / "old.txt").write_text("x\n")
        self.assertEqual(self.jflow("node", "gpu1", "--", "true", cwd=self.job).returncode, 0)
        (self.repo / "old.txt").unlink()
        result = self.jflow("node", "gpu1", "--", "ls", cwd=self.job)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("old.txt", result.stdout)
        self.assertIn("1 file(s) copied before are still in", result.stderr)

    def test_ssh_failure_is_reported(self):
        self.add("job.added", nodes=["gpu1"], sudo=False)
        result = self.jflow("node", "gpu1", "--", "exit 255", cwd=self.job)
        self.assertEqual(result.returncode, 255)
        self.assertIn("ssh to gpu1 failed", result.stderr)

    def test_the_command_comes_after_a_double_dash(self):
        self.add("job.added", nodes=["gpu1"], sudo=False)
        for words in (["gpu1", "true"], ["gpu1", "--"], ["gpu1", "true", "--"]):
            with self.subTest(words):
                result = self.jflow("node", *words, cwd=self.job)
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertIn("give the command after --", result.stderr)
        self.assertFalse((self.tmp / "ssh.log").exists())

    def test_timeout(self):
        self.add("job.added", nodes=["gpu1"], sudo=False)
        result = self.jflow("node", "--timeout", "1", "gpu1", "--", "sleep 5", cwd=self.job)
        self.assertEqual(result.returncode, 124, result.stderr)
        self.assertIn("timeout after 1s", result.stderr)
        result = self.jflow("node", "gpu1", "--timeout", "1", "--", "sleep 5", cwd=self.job)
        self.assertEqual(result.returncode, 124, result.stderr)

    def test_odd_file_names(self):
        self.add("job.added", nodes=["gpu1"], sudo=False)
        (self.repo / " lead.txt").write_text("a\n")
        (self.repo / os.fsdecode(b"bad\xff.txt")).write_text("b\n")
        self.git(self.repo, "add", "-A")
        self.git(self.repo, "commit", "--quiet", "-m", "odd")
        result = self.jflow("node", "gpu1", "--", "true", cwd=self.job)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.remote / "j1/tree/ lead.txt").exists())
        self.assertTrue(os.path.exists(os.path.join(os.fsencode(self.remote), b"j1/tree/bad\xff.txt")))
        self.assertEqual(self.jflow("node", "gpu1", "--", "true", cwd=self.job).returncode, 0)

    def test_nested_repository_is_not_copied(self):
        self.add("job.added", nodes=["gpu1"], sudo=False)
        self.git(self.repo, "init", "--quiet", "inner")
        (self.repo / "inner/secret.txt").write_text("x\n")
        result = self.jflow("node", "gpu1", "--", "ls -a", cwd=self.job)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("inner", result.stdout.split())

    def test_default_root(self):
        self.add("job.added", nodes=["show"], sudo=False)
        result = self.jflow("node", "show", "--", "make", cwd=self.job)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("/tmp/jflow-work/j1/tree", result.stdout)

    def test_job_without_a_repository(self):
        folder = self.tmp / "work/r1"
        self.assertEqual(self.jflow("open", "r1", "--work-root", str(self.tmp / "work"),
                                    "--ledger", str(self.ledger)).returncode, 0)
        with open(self.ledger, "a", encoding="utf-8") as handle:
            handle.write(json.dumps({"t": "x", "by": "chief", "job": "r1", "kind": "job.added",
                                     "nodes": ["gpu1"], "sudo": False}) + "\n")
        result = self.jflow("node", "gpu1", "--", "pwd; ls", cwd=folder)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), str(self.remote / "r1"))

    def test_bad_nodes_file(self):
        self.add("job.added", nodes=["gpu1"], sudo=False)
        (self.tmp / "chief/nodes.json").write_text('{"gpu1": {"about": "no ssh"}}')
        result = self.jflow("node", cwd=self.job)
        self.assertEqual(result.returncode, 2)
        self.assertIn('with "ssh"', result.stderr)


if __name__ == "__main__":
    unittest.main()
