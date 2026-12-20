"""Tests for scripts/build_codex_agents.py."""
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BUILD = REPO / "scripts/build_codex_agents.py"
ROLES = ("plan", "test", "work", "review")
try:
    import tomllib
except ImportError:  # Python 3.10
    tomllib = None


class BuildTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def build(self, *args):
        return subprocess.run([sys.executable, str(BUILD), *args], capture_output=True, text=True)

    def test_one_profile_per_role_with_the_card_text(self):
        run = self.build("--out", str(self.tmp / "codex"))
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(sorted(p.name for p in (self.tmp / "codex").iterdir()),
                         sorted(f"jflow-{role}.config.toml" for role in ROLES))
        for role in ROLES:
            with self.subTest(role):
                text = (self.tmp / f"codex/jflow-{role}.config.toml").read_text(encoding="utf-8")
                card = (REPO / f"harness/agents/jflow-{role}.md").read_text(encoding="utf-8")
                body = card[re.match(r"---\n.*?\n---\n", card, re.S).end():].lstrip("\n")
                self.assertIn('sandbox_mode = "workspace-write"', text)
                self.assertNotIn("\nmodel =", text)
                if tomllib:
                    data = tomllib.loads(text)
                    self.assertEqual(set(data), {"sandbox_mode", "developer_instructions"})
                    self.assertTrue(data["developer_instructions"].startswith("You run in Codex"))
                    self.assertTrue(data["developer_instructions"].endswith(body))
                else:
                    self.assertTrue(text.endswith(body + "'''\n"))

    def test_check_writes_nothing(self):
        agents = self.tmp / "agents"
        shutil.copytree(REPO / "harness/agents", agents)
        before = sorted(p.name for p in self.tmp.rglob("*"))
        run = subprocess.run([sys.executable, str(BUILD), "--check", "--agents", str(agents)], cwd=self.tmp,
                             capture_output=True, text=True)
        self.assertEqual((run.returncode, run.stdout, run.stderr), (0, "", ""))
        self.assertEqual(sorted(p.name for p in self.tmp.rglob("*")), before)

    def test_a_card_that_cannot_be_built(self):
        agents = self.tmp / "agents"
        shutil.copytree(REPO / "harness/agents", agents)
        work = agents / "jflow-work.md"
        work.write_text(work.read_text(encoding="utf-8") + "\nx = '''y'''\n", encoding="utf-8")
        run = self.build("--check", "--agents", str(agents))
        self.assertEqual(run.returncode, 1)
        self.assertIn("'''", run.stderr)
        work.write_text("---\nname: jflow-work\n---\nline\x01bell\n", encoding="utf-8")
        run = self.build("--check", "--agents", str(agents))
        self.assertEqual(run.returncode, 1)
        self.assertIn("control characters 0x1", run.stderr)
        work.unlink()
        run = self.build("--out", str(self.tmp / "codex"), "--agents", str(agents))
        self.assertEqual(run.returncode, 1)
        self.assertFalse((self.tmp / "codex").exists())


if __name__ == "__main__":
    unittest.main()
