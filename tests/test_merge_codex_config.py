"""Tests for scripts/merge_codex_config.py."""
import importlib.util
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("merge_codex_config", REPO / "scripts/merge_codex_config.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

VALUES = {"": {"model": '"new"', "sandbox_mode": '"workspace-write"'}, "tui": {"notifications": "true"}}


class ReadValuesTest(unittest.TestCase):
    def test_tables_comments_and_values(self):
        text = '# note\nmodel = "a"  \n\n[features]\n# why\napps = false\n[tui]\nlist = ["x", "y"]\n'
        self.assertEqual(m.read_values(text), {
            "": {"model": '"a"'}, "features": {"apps": "false"}, "tui": {"list": '["x", "y"]'}})

    def test_the_committed_file_is_readable(self):
        values = m.read_values((REPO / "harness/codex.toml").read_text())
        self.assertEqual(values[""]["approvals_reviewer"], '"auto_review"')
        self.assertEqual(values["features"], {"apps": "false"})

    def test_rejects_what_it_cannot_merge(self):
        for text in ('a = [\n  1,\n]\n', 'a.b = 1\n', '[[hooks.Stop]]\n', 'a = """\nx"""\n', "just words\n"):
            with self.assertRaises(m.MergeError, msg=text):
                m.read_values(text)


class MergeTest(unittest.TestCase):
    def test_empty_target(self):
        self.assertEqual(m.merge("", VALUES),
                         'model = "new"\nsandbox_mode = "workspace-write"\n\n[tui]\nnotifications = true\n')

    def test_replaces_adds_and_keeps_the_rest(self):
        target = ('model = "old"\nnotify = ["/a b/x", "turn-ended"]\n\n[tui]\ndone = true\n\n'
                  '[projects."/x/y"]\ntrust_level = "trusted"\n')
        self.assertEqual(m.merge(target, VALUES), (
            'model = "new"\nnotify = ["/a b/x", "turn-ended"]\nsandbox_mode = "workspace-write"\n\n'
            '[tui]\ndone = true\nnotifications = true\n\n[projects."/x/y"]\ntrust_level = "trusted"\n'))

    def test_second_run_changes_nothing(self):
        once = m.merge('[projects."/x"]\ntrust_level = "trusted"\n', VALUES)
        self.assertEqual(m.merge(once, VALUES), once)

    def test_top_level_keys_go_above_the_first_table(self):
        merged = m.merge('[plugins."a@b"]\nenabled = true\n', VALUES)
        self.assertLess(merged.index("sandbox_mode"), merged.index("[plugins"))
        self.assertIn('[plugins."a@b"]\nenabled = true\n', merged)

    def test_a_key_of_the_same_name_in_another_table_is_left_alone(self):
        target = '[profiles.x]\nmodel = "other"\n\n[tui.sub]\nnotifications = false\n'
        merged = m.merge(target, VALUES)
        self.assertIn('[profiles.x]\nmodel = "other"\n', merged)
        self.assertIn("[tui.sub]\nnotifications = false\n", merged)
        self.assertTrue(merged.startswith('model = "new"\n'))

    def test_lines_of_a_long_value_are_not_headers(self):
        target = 'notify = [\n  "a",\n  ["b"]\n]\ntext = """\n[tui]\n"""\n\n[tui]\ndone = true\n'
        merged = m.merge(target, VALUES)
        self.assertIn('notify = [\n  "a",\n  ["b"]\n]\ntext = """\n[tui]\n"""\n', merged)
        self.assertTrue(merged.endswith("[tui]\ndone = true\nnotifications = true\n"))

    def test_refuses_instead_of_guessing(self):
        for target in ('tui.notifications = false\n', 'tui = { notifications = false }\n',
                       '[tui]\na = 1\n[x]\n[tui]\nb = 2\n', 'model = [\n  "a"\n]\n',
                       'model = "a"\nmodel = "b"\n'):
            with self.assertRaises(m.MergeError, msg=target):
                m.merge(target, VALUES)


if __name__ == "__main__":
    unittest.main()
