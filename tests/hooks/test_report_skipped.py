"""Tests for harness/hooks/report_skipped.py."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parents[2] / "harness/hooks/report_skipped.py"


class ReportTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name)
        self.folder = self.state / "harness/skipped"
        self.folder.mkdir(parents=True)

    def add(self, *names, session="s1"):
        with open(self.folder / f"{session}.jsonl", "a") as f:
            for name in names:
                f.write(json.dumps({"what": f"rm {name}", "why": "protected folder", "cwd": "/w"}) + "\n")

    def report(self, data='{"session_id": "s1"}'):
        run = subprocess.run([sys.executable, str(HOOK)], input=data, capture_output=True, text=True,
                             env=dict(os.environ, XDG_STATE_HOME=str(self.state)))
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)["systemMessage"] if run.stdout else None

    def test_each_skip_is_shown_once(self):
        self.assertIsNone(self.report())
        self.add("a", "a", "b")
        self.add("other", session="s2")
        message = self.report()
        self.assertIn("Skipped by the guards: 2", message)
        self.assertNotIn("other", message)
        self.assertIsNone(self.report())
        self.add("c")
        self.assertIn("Skipped by the guards: 1", self.report())

    def test_long_list(self):
        self.add(*range(25))
        self.assertIn("and 5 more", self.report())

    def test_bad_input(self):
        self.assertIsNone(self.report("not json"))


if __name__ == "__main__":
    unittest.main()
