"""Unit tests of the Python modules in tools/ used by scripts/install.sh and receive.sh.

Run: python3 -m unittest tests/test_tools.py   (from the repository root; Python 3.9 or later)
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.dont_write_bytecode = True

import features  # noqa: E402
import secretscan  # noqa: E402
import settings_merge  # noqa: E402

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11
    tomllib = None


class FeatureTomlTest(unittest.TestCase):
    GOOD = [
        'description = "One line"\nrequires = []\n',
        'description = "Core, with a comma"\nrequires = ["harness/core"]\n',
        'description = "x"\nrequires = ["harness/core", "skills/making-slides"]\n',
        'requires = ["skills/a-b"]\ndescription = "order does not matter"\n',
    ]
    BAD = {
        "extra key": 'description = "x"\nrequires = []\nversion = "1"\n',
        "comment": '# a comment\ndescription = "x"\nrequires = []\n',
        "trailing comment": 'description = "x" # note\nrequires = []\n',
        "multi-line array": 'description = "x"\nrequires = [\n  "harness/core",\n]\n',
        "missing requires": 'description = "x"\n',
        "missing description": 'requires = []\n',
        "single quotes": "description = 'x'\nrequires = []\n",
        "escape": 'description = "a \\" b"\nrequires = []\n',
        "bad name": 'description = "x"\nrequires = ["harness/Core"]\n',
        "bad kind": 'description = "x"\nrequires = ["tools/x"]\n',
        "no space": 'description="x"\nrequires = []\n',
        "duplicate key": 'description = "x"\ndescription = "y"\nrequires = []\n',
        "blank line": 'description = "x"\n\nrequires = []\n',
    }

    def test_good(self):
        for text in self.GOOD:
            with self.subTest(text=text):
                d = features.parse_feature_toml(text)
                self.assertEqual(set(d), {"description", "requires"})
                if tomllib is not None:
                    self.assertEqual(d, tomllib.loads(text))

    def test_bad(self):
        for why, text in self.BAD.items():
            with self.subTest(why=why):
                with self.assertRaises(features.FeatureError):
                    features.parse_feature_toml(text)

    def test_real_feature_files_parse(self):
        names = features.all_features(ROOT)
        self.assertIn("harness/core", names)
        self.assertIn("skills/tdd", names)
        self.assertNotIn("skills/jverify", names)       # it has its own install
        for n in names:
            with self.subTest(feature=n):
                features.read_feature(ROOT, n)


class FeatureListTest(unittest.TestCase):
    def test_comments_blank_order(self):
        text = "# my list\n\nharness/core\n  skills/tdd  \n# end\n"
        self.assertEqual(features.parse_list(text), ["harness/core", "skills/tdd"])

    def test_stops(self):
        for why, text in {
            "duplicate": "harness/core\nharness/core\n",
            "odd character": "harness/core;\n",
            "inner space": "harness/core skills/tdd\n",
            "upper case": "skills/TDD\n",
            "no kind": "core\n",
            "trailing comment": "harness/core # base\n",
            "path": "harness/core/hooks\n",
            "not a feature": "harness/core\nskills/jverify\n",
            "old kind name": "skill/tdd\n",
        }.items():
            with self.subTest(why=why):
                with self.assertRaises(features.FeatureError):
                    features.parse_list(text)


class SettingsMergeTest(unittest.TestCase):
    def test_union_and_order(self):
        a = {"hooks": {"Pre": [{"m": "a"}]}, "x": 1, "perm": {"allow": ["A", "B"]}}
        b = {"hooks": {"Pre": [{"m": "b"}, {"m": "a"}], "Stop": [1]}, "perm": {"allow": ["B", "C"]}}
        out = settings_merge.merge_fragments([("harness/a", a), ("harness/b", b)])
        self.assertEqual(out["hooks"]["Pre"], [{"m": "a"}, {"m": "b"}])
        self.assertEqual(out["hooks"]["Stop"], [1])
        self.assertEqual(out["perm"]["allow"], ["A", "B", "C"])
        self.assertEqual(out["x"], 1)
        self.assertEqual(list(out), ["hooks", "x", "perm"])

    def test_same_scalar_is_fine(self):
        out = settings_merge.merge_fragments([("harness/a", {"x": "v"}), ("harness/b", {"x": "v"})])
        self.assertEqual(out, {"x": "v"})

    def test_type_clash(self):
        with self.assertRaises(settings_merge.MergeError) as cm:
            settings_merge.merge_fragments([("harness/a", {"k": {"x": 1}}), ("harness/b", {"k": [1]})])
        self.assertIn("k", str(cm.exception))
        self.assertIn("harness/b", str(cm.exception))
        with self.assertRaises(settings_merge.MergeError):
            settings_merge.merge_fragments([("harness/a", {"k": "1"}), ("harness/b", {"k": 1})])
        with self.assertRaises(settings_merge.MergeError):
            settings_merge.merge_fragments([("harness/a", {"k": True}), ("harness/b", {"k": 1})])

    def test_scalar_clash(self):
        with self.assertRaises(settings_merge.MergeError) as cm:
            settings_merge.merge_fragments([("harness/a", {"o": {"model": "opus"}}),
                                            ("harness/b", {"o": {"model": "fable"}})])
        self.assertIn("o.model", str(cm.exception))

    def test_machine_file_wins_on_scalars(self):
        frags = [("harness/a", {"model": "opus", "env": {"A": "1"}, "list": [1]})]
        out = settings_merge.merge_fragments(frags, machine=("m.json", {"model": "fable", "env": {"B": "2"}, "list": [2]}))
        self.assertEqual(out, {"model": "fable", "env": {"A": "1", "B": "2"}, "list": [1, 2]})
        with self.assertRaises(settings_merge.MergeError):
            settings_merge.merge_fragments(frags, machine=("m.json", {"model": ["x"]}))

    def test_inputs_not_changed(self):
        a = {"k": {"l": [1]}}
        b = {"k": {"l": [2]}}
        settings_merge.merge_fragments([("harness/a", a), ("harness/b", b)])
        self.assertEqual(a, {"k": {"l": [1]}})


class SecretScanTest(unittest.TestCase):
    def test_finds_without_printing(self):
        with tempfile.TemporaryDirectory() as d:
            sample = "gh" + "p_" + "A1b2C3d4" * 5
            p = Path(d) / "f.txt"
            p.write_text("token: " + sample + "\n")
            (Path(d) / "clean.txt").write_text("nothing here\n")
            hits = secretscan.scan([d], environ={})
            self.assertEqual([h[0] for h in hits], [str(p)])
            r = subprocess.run([sys.executable, str(ROOT / "tools" / "secretscan.py"), d],
                               capture_output=True, text=True, env={"PATH": os.environ.get("PATH", "")})
            self.assertEqual(r.returncode, 1)
            self.assertIn("f.txt", r.stdout + r.stderr)
            self.assertNotIn(sample, r.stdout + r.stderr)


class HookPathLintTest(unittest.TestCase):
    """Every hook command of a feature's settings.json names a hooks/<file> of that feature."""

    def test_hook_commands(self):
        for n in features.all_features(ROOT):
            if not n.startswith("harness/"):
                continue
            f = ROOT / n / "settings.json"
            if not f.is_file():
                continue
            with self.subTest(feature=n):
                probs = features.hook_command_problems(ROOT / n, json.loads(f.read_text()))
                self.assertEqual(probs, [])

    def test_lint_catches_missing_file(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "hooks").mkdir()
            s = {"hooks": {"Stop": [{"hooks": [{"type": "command",
                                                "command": 'python3 "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/hooks/nope.py"'}]}]}}
            self.assertEqual(len(features.hook_command_problems(Path(d), s)), 1)


if __name__ == "__main__":
    unittest.main()
