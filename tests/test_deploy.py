"""Tests for scripts/deploy.sh on a copy of the repository with a temporary home folder."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PASSING_TEST = "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_ok(self):\n        pass\n"


def entry(script, tool="claude", matcher="Bash", **extra):
    command = f'python3 "$HOME/.{tool}/hooks/{script}"'
    return {"matcher": matcher, "hooks": [{"type": "command", "command": command, "timeout": 10, **extra}]}


class DeployTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.home = base / "home"
        self.home.mkdir()
        self.repo = base / "my repo"
        self.repo.mkdir()
        # Only the managed files: claude/ and codex/ can hold chats and logins.
        for name in ("AGENTS.md", "harness", "skills", "scripts"):
            source = REPO / name
            (shutil.copytree if source.is_dir() else shutil.copy)(source, self.repo / name)
        (self.repo / "tests/hooks").mkdir(parents=True)
        for name in ("claude/CLAUDE.md", "claude/settings.json", "claude/hooks", "claude/skills",
                     "claude/output-styles", "claude/statusline", "codex/AGENTS.md", "codex/hooks"):
            path = self.repo / name
            path.parent.mkdir(exist_ok=True)
            path.symlink_to(os.readlink(REPO / name))
        self.settings({})

    def settings(self, hooks, name="settings.json", **other):
        (self.repo / "harness" / name).write_text(json.dumps({**other, "hooks": hooks}))

    def add_script(self, script, test=PASSING_TEST, listed=True):
        path = self.repo / "harness/hooks" / script
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("")
        if test is not None:
            (self.repo / f"tests/hooks/test_{path.stem}.py").write_text(test)
        if listed:
            with open(self.repo / "harness/hooks-list.md", "a") as f:
                f.write(f"| `{script}` | test | - | - | - |\n")

    def deploy(self, *args, gh=None):
        env = dict(os.environ, HOME=str(self.home))
        if gh is not None:  # a fake gh that only prints this version line
            tool = self.home.parent / "bin/gh"
            tool.parent.mkdir(exist_ok=True)
            tool.write_text(f"#!/bin/sh\necho '{gh}'\n")
            tool.chmod(0o755)
            env["PATH"] = f"{tool.parent}{os.pathsep}{env['PATH']}"
        return subprocess.run([self.repo / "scripts/deploy.sh", *args], capture_output=True, text=True, env=env)

    def home_names(self):
        # Apple's python3 creates ~/Library by itself.
        return sorted(p.name for p in self.home.iterdir() if p.name != "Library")

    def assert_rejected(self, message):
        run = self.deploy("--apply")
        self.assertEqual(run.returncode, 1, run.stdout + run.stderr)
        self.assertIn(message, run.stderr)
        self.assertIn("harness/hooks-guideline.md", run.stderr)
        self.assertEqual(self.home_names(), [])
        self.assertFalse((self.repo / "codex/hooks.json").exists())

    def codex_hooks(self):
        return json.loads((self.home / ".codex/hooks.json").read_text())

    def test_preview_changes_nothing(self):
        (self.home / ".claude").mkdir()
        run = self.deploy()
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("Preview only", run.stdout)
        self.assertIn("jflow-{plan,test,work,review}.config.toml", run.stdout)
        self.assertFalse((self.repo / "codex/jflow-work.config.toml").exists())
        self.assertEqual(self.home_names(), [".claude"])
        self.assertFalse((self.home / ".claude").is_symlink())
        self.assertFalse((self.repo / "codex/hooks.json").exists())

    def test_old_gh_gets_a_warning(self):
        # The jflow cards use gh features up to 2.18.0; an older gh only warns, the deploy goes on.
        for line in ("gh version 2.4.0+dfsg1 (2022-03-23 Ubuntu 2.4.0+dfsg1-2)", "gh version 2.17.9 (2022-10-01)",
                     "something else"):
            with self.subTest(line):
                run = self.deploy(gh=line)
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertIn("WARNING: gh", run.stderr)
                self.assertIn("2.18.0", run.stderr)
        for line in ("gh version 2.18.0 (2022-10-18)", "gh version 2.91.0 (2026-04-22)", "gh version 10.0.1 (2030-01-01)"):
            with self.subTest(line):
                run = self.deploy(gh=line)
                self.assertEqual((run.returncode, run.stderr), (0, ""))
        run = self.deploy("--apply", gh="gh version 2.4.0 (2021-12-21)")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("WARNING: gh 2.4.0", run.stderr)
        self.assertTrue((self.home / ".claude").is_symlink())

    def test_apply_links_the_home_folders(self):
        run = self.deploy("--apply")
        self.assertEqual(run.returncode, 0, run.stderr)
        agents = (self.repo / "AGENTS.md").read_text()
        self.assertEqual((self.home / ".claude/CLAUDE.md").read_text(), agents)
        self.assertEqual((self.home / ".codex/AGENTS.md").read_text(), agents)
        for role in ("plan", "test", "work", "review"):
            profile = (self.home / f".codex/jflow-{role}.config.toml").read_text()
            self.assertIn("developer_instructions = " + "'" * 3, profile)
            self.assertIn("You run in Codex", profile)
        self.assertFalse((self.home / ".codex/jflow-chief.config.toml").exists())
        for path in (".claude/skills", ".agents/skills"):
            self.assertEqual((self.home / path).resolve(), self.repo / "skills")
        for path in (".claude/hooks", ".codex/hooks"):
            self.assertEqual((self.home / path).resolve(), self.repo / "harness/hooks")
        self.assertEqual(self.codex_hooks(), {"hooks": {}})

    def test_existing_files_are_backed_up_once(self):
        (self.home / ".codex").mkdir()
        (self.home / ".codex/auth.json").write_text("login")
        (self.home / ".claude").symlink_to("/nowhere")
        self.assertEqual(self.deploy("--apply").returncode, 0)
        backup, = self.home.glob(".codex.backup-*")
        self.assertEqual((backup / "auth.json").read_text(), "login")
        link, = self.home.glob(".claude.backup-*")
        self.assertEqual(os.readlink(link), "/nowhere")
        before = self.home_names()
        run = self.deploy("--apply")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertNotIn("backup ", run.stdout)
        self.assertEqual(self.home_names(), before)

    def test_codex_config_gets_our_values_and_keeps_the_rest(self):
        (self.repo / "harness/codex.toml").write_text('model = "new"\n\n[tui]\nnotifications = true\n')
        config = self.repo / "codex/config.toml"
        config.write_text('model = "old"\n\n[projects."/x"]\ntrust_level = "trusted"\n')
        run = self.deploy()
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("merge ", run.stdout)
        self.assertIn('model = "old"', config.read_text())
        run = self.deploy("--apply")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual((self.home / ".codex/config.toml").read_text(), (
            'model = "new"\n\n[projects."/x"]\ntrust_level = "trusted"\n\n[tui]\nnotifications = true\n'))

    def test_codex_config_that_cannot_be_merged_stops_the_deploy(self):
        (self.repo / "harness/codex.toml").write_text("[tui]\nnotifications = true\n")
        (self.repo / "codex/config.toml").write_text("tui.notifications = false\n")
        run = self.deploy("--apply")
        self.assertEqual(run.returncode, 1, run.stdout + run.stderr)
        self.assertIn("outside [tui]", run.stderr)
        self.assertEqual(self.home_names(), [])
        self.assertEqual((self.repo / "codex/config.toml").read_text(), "tui.notifications = false\n")

    def test_unknown_argument(self):
        self.assertEqual(self.deploy("--aply").returncode, 2)
        self.assertEqual(self.home_names(), [])

    def test_codex_gets_common_and_codex_hooks_only(self):
        for script in ("guard.py", "claude/error.py", "codex/tokens.py"):
            self.add_script(script)
        mixed = entry("guard.py")
        mixed["hooks"] += entry("claude/error.py", asyncRewake=True)["hooks"]
        self.settings({"PreToolUse": [mixed], "StopFailure": [entry("claude/error.py")]}, model="x")
        self.settings({"PostModelRequest": [entry("codex/tokens.py", "codex")]}, "codex-hooks.json")
        run = self.deploy("--apply")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("/hooks", run.stdout)
        self.assertEqual(self.codex_hooks(), {"hooks": {
            "PreToolUse": [entry("guard.py", "codex")],
            "PostModelRequest": [entry("codex/tokens.py", "codex")],
        }})

    def test_event_must_be_common(self):
        self.add_script("guard.py")
        self.settings({"StopFailure": [entry("guard.py")]})
        self.assert_rejected("StopFailure is not an event both tools have")

    def test_extra_fields(self):
        self.add_script("guard.py")
        self.settings({"PreToolUse": [entry("guard.py", **{"if": "Bash(rm *)"})]})
        self.assert_rejected("not allowed in a common hook: if")

    def test_script_must_exist(self):
        self.add_script("guard.py")
        (self.repo / "harness/hooks/guard.py").unlink()
        self.settings({"PreToolUse": [entry("guard.py")]})
        self.assert_rejected("harness/hooks/guard.py does not exist")

    def test_script_must_be_listed(self):
        self.add_script("guard.py", listed=False)
        self.settings({"PreToolUse": [entry("guard.py")]})
        self.assert_rejected("guard.py: not in harness/hooks-list.md")

    def test_hook_test_must_exist_run_and_pass(self):
        self.settings({"PreToolUse": [entry("guard.py")]})
        self.add_script("guard.py", test=None)
        self.assert_rejected("tests/hooks/test_guard.py does not exist")
        self.add_script("guard.py", test="")
        self.assert_rejected("tests/hooks/test_guard.py has no tests")
        self.add_script("guard.py", test=PASSING_TEST.replace("pass", "self.fail()"))
        self.assert_rejected("tests/hooks/test_guard.py failed")

    def test_checks_also_cover_exceptions(self):
        self.add_script("claude/error.py", listed=False)
        self.settings({"StopFailure": [entry("claude/error.py")]})
        self.assert_rejected("claude/error.py: not in harness/hooks-list.md")

    def test_command_must_call_a_managed_script(self):
        for command in ("echo hi", 'python3 "$HOME/.claude/hooks/../x.py"', None):
            self.settings({"Stop": [{"hooks": [{"type": "command", "command": command}]}]})
            self.assert_rejected("must call exactly one script")

    def test_broken_json(self):
        (self.repo / "harness/settings.json").write_text("{")
        self.assert_rejected("cannot read it")


if __name__ == "__main__":
    unittest.main()
