"""install.sh against a temporary source tree and a temporary skills folder."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

INSTALL = Path(__file__).resolve().parents[1] / "install.sh"


class Install(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(os.path.realpath(tmp.name))
        self.root = base / "src"
        self.skills = base / "skills"
        self.skills.mkdir()
        for name, extra in (("jverify-a", ["scripts/run.py", "tests/test_x.py"]), ("jverify-b", [])):
            folder = self.root / "skills" / name
            folder.mkdir(parents=True)
            (folder / "SKILL.md").write_text(f"---\nname: {name}\n---\n", encoding="utf-8")
            for rel in extra:
                (folder / rel).parent.mkdir(parents=True, exist_ok=True)
                (folder / rel).write_text("x\n", encoding="utf-8")
        shutil.copy(INSTALL, self.root / "install.sh")

    def run_install(self, *args):
        r = subprocess.run(["bash", str(self.root / "install.sh"), *args, "--skills-dir", str(self.skills)],
                           capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    def src(self, name):
        return self.root / "skills" / name

    def test_dry_run_is_the_default_and_changes_nothing(self):
        code, out = self.run_install()
        self.assertEqual(code, 0, out)
        self.assertIn("dry run: nothing changed", out)
        self.assertIn(f"link: {self.skills}/jverify-a/scripts -> {self.src('jverify-a')}/scripts", out)
        self.assertEqual(list(self.skills.iterdir()), [])

    def test_apply_links_entries_but_not_tests_then_check_passes(self):
        code, out = self.run_install("--apply")
        self.assertEqual(code, 0, out)
        a = self.skills / "jverify-a"
        self.assertEqual(sorted(p.name for p in a.iterdir()), [".jverify-install", "SKILL.md", "scripts"])
        self.assertEqual(os.readlink(a / "SKILL.md"), str(self.src("jverify-a") / "SKILL.md"))
        self.assertTrue((self.skills / "jverify-b" / "SKILL.md").is_symlink())
        self.assertEqual(self.run_install("--check")[0], 0)
        self.assertEqual(self.run_install("--apply")[0], 0)        # again: nothing to do

    def test_only_installs_the_named_skill(self):
        code, out = self.run_install("--apply", "--only", "jverify-b")
        self.assertEqual(code, 0, out)
        self.assertEqual([p.name for p in self.skills.iterdir()], ["jverify-b"])
        self.assertEqual(self.run_install("--check", "--only", "jverify-b")[0], 0)
        code, out = self.run_install("--check")
        self.assertEqual(code, 1)
        self.assertIn("not installed:", out)

    def test_unknown_skill_is_refused(self):
        code, out = self.run_install("--apply", "--only", "jverify-zzz")
        self.assertEqual(code, 1)
        self.assertIn("unknown skill", out)

    def test_a_folder_it_did_not_create_is_never_touched(self):
        (self.skills / "jverify-a").mkdir()
        (self.skills / "jverify-a" / "mine.txt").write_text("keep\n", encoding="utf-8")
        code, out = self.run_install("--apply")
        self.assertEqual(code, 1)
        self.assertIn("was not created by this script", out)
        self.assertEqual([p.name for p in (self.skills / "jverify-a").iterdir()], ["mine.txt"])
        self.assertFalse((self.skills / "jverify-b").exists())

    def test_check_finds_a_new_source_entry_and_apply_adds_it(self):
        self.run_install("--apply")
        (self.src("jverify-b") / "references").mkdir()
        code, out = self.run_install("--check")
        self.assertEqual(code, 1)
        self.assertIn("missing link:", out)
        self.assertEqual(self.run_install("--apply")[0], 0)
        self.assertEqual(self.run_install("--check")[0], 0)

    def test_a_removed_source_entry_leaves_a_stale_link_that_apply_removes(self):
        self.run_install("--apply")
        shutil.rmtree(self.src("jverify-a") / "scripts")
        code, out = self.run_install("--apply")
        self.assertEqual(code, 0, out)
        self.assertIn("remove link:", out)
        self.assertFalse(os.path.lexists(self.skills / "jverify-a" / "scripts"))

    def test_an_added_foreign_file_blocks_apply_and_remove(self):
        self.run_install("--apply")
        (self.skills / "jverify-a" / "notes.md").write_text("mine\n", encoding="utf-8")
        for mode in ("--apply", "--remove"):
            code, out = self.run_install(mode)
            self.assertEqual(code, 1, mode)
            self.assertIn("holds items this script did not create", out)
        self.assertTrue((self.skills / "jverify-a" / "notes.md").exists())

    def test_a_link_the_user_pointed_elsewhere_blocks_every_change(self):
        self.run_install("--apply")
        mine = self.root.parent / "my-ref.md"
        mine.write_text("mine\n", encoding="utf-8")
        link = self.skills / "jverify-a" / "SKILL.md"
        link.unlink()
        link.symlink_to(mine)
        for mode in ("--dry-run", "--apply", "--remove"):
            code, out = self.run_install(mode)
            self.assertEqual(code, 1, mode)
            self.assertIn("did not create", out)
        self.assertEqual(os.readlink(link), str(mine))
        self.assertTrue((self.skills / "jverify-a" / ".jverify-install").exists())
        code, out = self.run_install("--check")
        self.assertEqual(code, 1)

    def test_a_copy_in_place_of_a_link_blocks_remove_and_keeps_the_marker(self):
        self.run_install("--apply")
        target = self.skills / "jverify-a" / "SKILL.md"
        target.unlink()
        target.write_text("copy\n", encoding="utf-8")
        code, out = self.run_install("--remove")
        self.assertEqual(code, 1)
        self.assertTrue((self.skills / "jverify-a" / ".jverify-install").exists())
        self.assertTrue((self.skills / "jverify-a" / "scripts").is_symlink())
        self.assertTrue((self.skills / "jverify-b").exists(), "nothing changes when one skill is refused")

    def test_names_with_spaces_are_matched_exactly(self):
        (self.src("jverify-b") / "my notes.md").write_text("x\n", encoding="utf-8")
        self.run_install("--apply")
        self.assertTrue((self.skills / "jverify-b" / "my notes.md").is_symlink())
        (self.skills / "jverify-b" / "notes.md").write_text("mine\n", encoding="utf-8")
        code, out = self.run_install("--check")
        self.assertEqual(code, 1)
        self.assertIn("notes.md", out)

    def test_check_reports_every_skill_even_after_a_foreign_one(self):
        (self.skills / "jverify-a").mkdir()
        code, out = self.run_install("--check")
        self.assertEqual(code, 1)
        self.assertIn("was not created by this script", out)
        self.assertIn(f"not installed: {self.skills}/jverify-b", out)

    def test_usage_prints_the_header_only(self):
        r = subprocess.run(["bash", str(self.root / "install.sh"), "--bogus"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)
        self.assertIn("usage: install.sh", r.stderr)
        self.assertNotIn("set -euo", r.stderr)

    def test_remove_takes_away_only_what_apply_made(self):
        self.run_install("--apply")
        code, out = self.run_install("--remove")
        self.assertEqual(code, 0, out)
        self.assertEqual(list(self.skills.iterdir()), [])
        self.assertTrue((self.src("jverify-a") / "SKILL.md").exists())
        self.assertEqual(self.run_install("--remove")[0], 0)

    def test_relative_or_home_skills_folder_is_refused(self):
        r = subprocess.run(["bash", str(self.root / "install.sh"), "--skills-dir", "skills"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("absolute path", r.stderr)
        r = subprocess.run(["bash", str(self.root / "install.sh"), "--skills-dir", os.path.expanduser("~")],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("not a skills folder", r.stderr)


if __name__ == "__main__":
    unittest.main()
