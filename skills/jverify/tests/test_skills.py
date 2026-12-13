"""Every skill folder follows the shape the plan sets (plan.md, chapters 2 and 6)."""
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILLS = sorted(p for p in (ROOT / "skills").iterdir() if p.is_dir())
MAX_SKILL_LINES = 100
SHARED = ("accread.py", "codemap.py", "gitread.py", "globs.py", "gotest.py", "tree.py")


def front_matter(text):
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    if not m:
        return {}
    out = {}
    for line in m.group(1).splitlines():
        key, _, value = line.partition(":")
        out[key.strip()] = value.strip()
    return out


class Skills(unittest.TestCase):
    def test_there_is_at_least_the_basics_skill(self):
        self.assertIn("jverify-basics", [p.name for p in SKILLS])

    def test_each_skill_has_a_named_short_skill_md(self):
        for folder in SKILLS:
            with self.subTest(skill=folder.name):
                self.assertTrue(folder.name.startswith("jverify-"))
                text = (folder / "SKILL.md").read_text(encoding="utf-8")
                meta = front_matter(text)
                self.assertEqual(meta.get("name"), folder.name)
                self.assertGreater(len(meta.get("description", "")), 40)
                self.assertLessEqual(len(text.splitlines()), MAX_SKILL_LINES)

    def test_shared_modules_are_the_same_in_every_skill(self):
        # Each skill installs on its own, so it keeps its own copy of these files.
        for name in SHARED:
            copies = {p.read_bytes() for p in ROOT.glob(f"skills/*/scripts/{name}")}
            with self.subTest(module=name):
                self.assertEqual(len(copies), 1, f"copies of {name} differ")

    def test_an_old_python_is_an_error_not_a_fail(self):
        # The system python3 may be older than the skills need; exit 1 would read as "fail".
        python = "/usr/bin/python3" if Path("/usr/bin/python3").exists() else sys.executable
        for script in sorted(ROOT.glob("skills/*/scripts/*.py")):
            if not script.read_text(encoding="utf-8").startswith("#!/usr/bin/env python3"):
                continue
            with self.subTest(script=script.name):
                r = subprocess.run([python, str(script), "--help"], capture_output=True, text=True)
                self.assertIn(r.returncode, (0, 3), r.stderr)

    def test_readme_lists_every_skill(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for folder in SKILLS:
            self.assertIn(f"`{folder.name}`", readme)


if __name__ == "__main__":
    unittest.main()
