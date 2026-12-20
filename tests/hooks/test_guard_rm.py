"""Tests for harness/hooks/guard_rm.py. Commands are only given to the hook as text, never run."""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOKS = Path(__file__).resolve().parents[2] / "harness/hooks"
spec = importlib.util.spec_from_file_location("guard_rm", HOOKS / "guard_rm.py")
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)

# These folders do not exist, so nothing depends on the computer the tests run on.
HOME = "/Users/tester" if guard.MAC else "/home/tester"
PROJECT = HOME + "/work/app"


def skips(command, cwd=PROJECT, lists=HOOKS / "protected-paths", tool="Bash", **inputs):
    checker = guard.Checker(cwd, HOME, lists)
    guard.check(tool, {"command": command, **inputs}, checker)
    return checker.skips


class ShellTest(unittest.TestCase):
    def assert_skipped(self, commands, **kwargs):
        for command in commands:
            with self.subTest(command):
                self.assertTrue(skips(command, **kwargs))

    def assert_runs(self, commands, **kwargs):
        for command in commands:
            with self.subTest(command):
                self.assertEqual(skips(command, **kwargs), [])

    def test_protected_folders(self):
        self.assert_skipped([
            "rm -rf /", "rm -rf /*", "rm -rf /etc", "rm -rf /usr/*", "rm -rf /usr/local/bin/x",
            "rm -rf ~", "rm -rf ~/", "rm -rf ~/*", "rm -rf $HOME", 'rm -rf "${HOME}"/*', "rm -rf ${HOME:?}",
            "rm -rf ~/Documents", "rm -rf ~/Documents/*", "rm -rf ~/.ssh", "rm ~/.ssh/config", "rm ~/.zshrc",
            "rm -rf ~/.claude/projects", "rm -rf ~/.codex", "rm -rf ~/.ss*", "rm -rf ~/.config/gh",
            f"rm -rf {HOME}/Documents", f"rm -rf {os.path.dirname(HOME)}", "rm --no-preserve-root x",
            "rmdir ~/Desktop", "unlink ~/.gitconfig", "\\rm -rf ~", "/bin/rm -rf ~",
        ])

    def test_other_homes(self):
        other = os.path.dirname(HOME) + "/other"
        self.assert_skipped([f"rm -rf {other}", f"rm -rf {other}/*", f"rm {other}/a/b", "rm -rf /home/*",
                             "rm -rf /home/other"])

    def test_git_folder(self):
        self.assert_skipped(["rm -rf .git", "rm .git/index.lock", "rm -rf .git/*", "rm -rf .g*", "rm -rf .*",
                             "rm -rf sub/.git", "find . -name .git -exec rm -rf {} +"])
        self.assert_runs(["rm .gitignore"])

    def test_whole_project(self):
        self.assert_skipped(["rm -rf .", "rm -rf *", "rm -rf ./*", "rm -rf $PWD", "find . -delete",
                             "find . -type f -delete", "find . ! -name keep -delete", "cd .. && rm -rf app"])

    def test_outside(self):
        self.assert_skipped(["rm ~/Documents/a.txt", "rm -rf ../other", "rm -rf ~/work/other/build",
                             "rm -rf ~/.cache/pip", "rm -rf build ../other/build"])

    def test_inside_project_and_temporary(self):
        self.assert_runs([
            "rm -rf build", "rm -rf node_modules dist", "rm a.txt", "rm -f *.log", "rm -rf ./build/*",
            'rm -rf "$(pwd)/build"', "rm -rf $PWD/build", f"rm -rf {PROJECT}/build", "rm -rf {dist,build}",
            "rm -rf build 2>/dev/null", "D=build; rm -rf \"$D\"", "for f in a b; do rm -rf \"$f\"; done",
            "for f in *.txt; do rm -f ${f%.txt}.bak; done", "cd sub && rm -rf *", "rm -rf sub/../build",
            "find . -name '*.pyc' -delete", "find . -type d -name node_modules -prune -exec rm -rf {} +",
            "find build -type f | xargs rm -f", "git ls-files -z | xargs -0 rm",
            "rm -rf /tmp/x", "rm -rf /tmp/x/*", "rm -rf /tmp/*", "rm -rf \"$(mktemp -d)\"",
            "T=$(mktemp -d); trap 'rm -rf \"$T\"' EXIT; cd \"$T\"", "cd /tmp/x && rm -rf *",
            "rm -rf ${OUT:-build}", "sudo rm -rf build", "timeout 5 rm -rf build",
        ])

    def test_not_a_delete(self):
        self.assert_runs([
            "ls ~", "echo 'rm -rf ~'", "git commit -m 'rm -rf / guard'", "grep -rn 'rm -rf ~' .",
            "git rm -r old", "docker run --rm x", "cat <<'E' > notes.md\nrm -rf ~\nE", "ls # rm -rf ~",
            "git clean -nfdx", "rsync -a a/ ~/b/", "rsync -avn --delete a/ ~/b/", "npm run clean",
            "python3 -c \"print('rm -rf ~')\"", "cp a ~/b", "echo $((1 + 2))",
        ])

    def test_folder_changes(self):
        self.assert_skipped([
            "cd ~ && rm -rf *", "cd ~; rm -rf build", "cd / && rm -rf *", "cd .. && rm -rf *", "cd; rm -rf x",
            "cd ~/missing; rm -rf *", "(cd ~ && rm -rf x)", "pushd ~ && rm -rf x", "cd \"$X\" && rm -rf y",
            "if true; then cd ~; fi; rm -rf x", "cd - && rm -rf x",
        ])
        self.assert_runs(["(cd ~ && ls); rm -rf build", "cd ~ && cd work/app && rm -rf build"])

    def test_hidden_deletes(self):
        self.assert_skipped([
            "bash -c 'rm -rf ~'", "sh -c \"rm -rf $HOME\"", "eval 'rm -rf ~'", "echo ~ | xargs rm -rf",
            "echo 'rm -rf ~' | bash", "bash <<E\nrm -rf ~\nE", "find ~ -exec rm -rf {} +", "find ~ -delete",
            "find ~ -name '*.x' | xargs rm", "find ~ -exec sh -c 'rm \"$1\"' _ {} \\;", "sudo rm -rf /",
            "sudo -u root rm -rf /", "timeout 5 rm -rf ~", "if true; then rm -rf ~; fi", "{ rm -rf ~; }",
            "for d in ~; do rm -rf $d; done", "! rm -rf ~", "rm -rf {~,/tmp/x}", "echo $(rm -rf ~)",
            "trap 'rm -rf ~' EXIT", "f() { rm -rf ~; }; f", "case x in x) rm -rf ~;; esac", "A=~; rm -rf $A",
            "cat <<'E'\nit's\nE\nrm -rf ~", "true && rm -rf ~ || true", "rm -rf build\nrm -rf ~",
            "python3 -c \"import shutil; shutil.rmtree('/usr/x')\"", "xargs -I{} rm -rf ~/{} < list",
        ])

    def test_unknown_paths(self):
        self.assert_skipped([
            'rm -rf "$NOT_SET_X/"', "rm -rf $(cat list)", "cat list | xargs rm", "rm -rf build/$NOT_SET_X",
            "while read -r f; do rm \"$f\"; done < list", "bash -c \"rm -rf '$NOT_SET_X'\"",
            "D=build; if true; then D=~; fi; rm -rf $D", "rm -rf 'unclosed",
        ])

    def test_other_deleting_commands(self):
        self.assert_skipped([
            "git clean -fdx", "git clean -f -d", "git -C sub clean --force", "rsync -a --delete a/ ~/b/",
            "rsync -a --delete a/ ./", "rsync -a --delete a/ host:b/", "ssh host 'rm -rf x'",
        ])
        self.assert_runs(["rsync -a --delete a/ build/", "git -C /tmp/x clean -fdx", "ssh host ls"])

    def test_jflow_node_is_read_as_ssh(self):
        jflow = 'python3 "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/jflow/jflow.py" node gpu1'
        self.assert_skipped([f"{jflow} -- rm -rf /data/x", f"{jflow} -- 'rm -rf build'",
                             "python3 x/jflow.py node --timeout 9 gpu1 -- rm -r b", "/x/jflow.py node gpu1 -- rm -rf /data/x",
                             # a `--` later on, other spellings of python
                             f"{jflow} rm -rf /data/x --", f"{jflow} bash -c 'rm -rf /data/x' -- x",
                             "python3 -u x/jflow.py node gpu1 -- rm -rf /data/x", "python3 -I x/jflow.py node gpu1 -- rm -rf /d",
                             "env python3 -u x/jflow.py node gpu1 -- rm -rf /d", "python3 -W ignore x/jflow.py node g -- rm -rf /d",
                             "cd ~/.claude/jflow && python3 -m jflow node gpu1 -- rm -rf /data/x",
                             "python3 x/jflow.py node --timeout=9 gpu1 -- rm -rf /d"])
        self.assert_runs([f"{jflow} -- make test", f"{jflow} -- 'cd /tmp/jflow-work/j1/tree && rm -rf build'",
                          f"{jflow} -- rm -rf /tmp/jflow-work/j1/tree/build", "python3 /x/jflow.py status"])

    def test_no_project_in_the_home_folder(self):
        self.assert_skipped(["rm -rf x/y", "rm a"], cwd=HOME)
        self.assert_runs(["rm -rf /tmp/x"], cwd=HOME)

    def test_own_home_stays_usable_next_to_other_homes(self):
        rules = guard.Rules(home=HOME)
        rules.rules.append(("protect-all", guard.split(os.path.dirname(HOME)) + ["*"]))
        self.assertIsNone(rules.decide(guard.split(PROJECT + "/build"), "self"))
        self.assertEqual(rules.decide(guard.split(os.path.dirname(HOME) + "/other/a"), "self"), "protect-all")


class FilesTest(unittest.TestCase):
    """Cases that need real folders. A list of their own protects a fake home in the temporary folder."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.lists = self.base / "lists"
        shutil.copytree(HOOKS / "protected-paths", self.lists)
        self.project = self.base / "project"
        self.safe = self.base / "safe"
        self.project.mkdir()
        self.safe.mkdir()
        (self.lists / "company.txt").write_text(f"protect-all {self.safe}\n")

    def skips(self, command, **kwargs):
        return skips(command, cwd=str(self.project), lists=self.lists, **kwargs)

    def script(self, name, text):
        (self.project / name).write_text(text)

    def test_company_list(self):
        self.assertTrue(self.skips(f"rm {self.safe}/a"))
        self.assertTrue(self.skips(f"rm -rf {self.base}"))

    def test_links(self):
        (self.project / "link").symlink_to(self.safe)
        self.assertEqual(self.skips("rm link"), [])
        for command in ("rm -rf link/", "rm -rf link/*", "rm link/a", "cd link && rm -rf x"):
            self.assertTrue(self.skips(command), command)

    def test_scripts(self):
        self.script("bad.sh", f'#!/bin/bash\nset -e\nD={self.safe}\nrm -rf "$D/x"\n')
        self.script("outer.sh", "bash bad.sh\n")
        self.script("arg.sh", 'rm -rf "$1"\n')
        self.script("here.sh", 'cd "$(dirname "$0")"\nrm -rf build\n')
        self.script("tool", f"#!/usr/bin/env bash\nrm -rf {self.safe}/x\n")
        self.script("broken.sh", "rm -rf 'x\n")
        for command in ("bash bad.sh", "./bad.sh", "source bad.sh", ". ./bad.sh", "sudo ./bad.sh", "bash outer.sh",
                        f"sh arg.sh {self.safe}/x", "./tool", "bash broken.sh", "nohup bash -x bad.sh &"):
            self.assertTrue(self.skips(command), command)
        for command in ("./here.sh", "bash arg.sh build", "cat bad.sh", "bash missing.sh"):
            self.assertEqual(self.skips(command), [], command)
        self.assertIn("bad.sh: rm", self.skips("bash bad.sh")[0][0])

    def test_broken_lists(self):
        for name, text in (("common.txt", "protect ~/x\n"), ("common.txt", ""), ("company.txt", "protect-all\n")):
            with self.subTest(name=name, text=text):
                before = (self.lists / name).read_text()
                (self.lists / name).write_text(text)
                with self.assertRaises(guard.ConfigError):
                    self.skips("rm -rf build")
                self.assertEqual(self.skips("ls"), [])
                (self.lists / name).write_text(before)
        (self.lists / "common.txt").unlink()
        with self.assertRaises(guard.ConfigError):
            self.skips("rm a")


class WrittenTest(unittest.TestCase):
    def claude(self, path, text):
        return skips(None, tool="Write", file_path=path, content=text)

    def codex(self, path, text):
        patch = f"*** Begin Patch\n*** Add File: {path}\n" + "".join(f"+{x}\n" for x in text.splitlines())
        return skips(patch + "*** End Patch", tool="apply_patch")

    def test_recursive_delete_in_a_script(self):
        for path, text in (
            ("a.sh", "rm -rf build"), ("a.sh", "rm build -r"), ("a.sh", "find . -name x -delete"),
            ("a.sh", "find . -exec rm {} +"), ("Makefile", "clean:\n\trm -fr build"),
            ("tool", "#!/bin/sh\nrm -r x"), ("a.py", "shutil.rmtree(path)"),
            ("a.py", "subprocess.run(['rm', '-rf', x])"), ("a.py", "os.system('rm -rf x')"),
        ):
            for write in (self.claude, self.codex):
                with self.subTest(path=path, text=text, tool=write.__name__):
                    self.assertTrue(write(path, text))
        self.assertTrue(skips("cat > a.sh <<'E'\nrm -rf x\nE"))

    def test_allowed_text(self):
        for path, text in (
            ("a.sh", "rm -f a.txt\nrmdir x"), ("a.sh", "# rm -rf x"), ("a.sh", "rm a; ls -R"), ("a.sh", "git rm -r x"),
            ("a.sh", "t=$(mktemp -d)\ntrap 'rm -rf \"$t\"' EXIT"), ("notes.md", "rm -rf x"),
            ("a.py", "d = tempfile.mkdtemp()\nshutil.rmtree(d)"), ("a.py", "cases = ['rm -rf ~']"),
        ):
            for write in (self.claude, self.codex):
                with self.subTest(path=path, text=text, tool=write.__name__):
                    self.assertEqual(write(path, text), [])

    def test_only_new_lines(self):
        edit = {"tool": "Edit", "file_path": "a.sh", "old_string": "rm -rf build\necho a"}
        self.assertEqual(skips(None, new_string="rm -rf build\necho b", **edit), [])
        self.assertTrue(skips(None, new_string="rm -rf build\nrm -rf dist", **edit))

    def test_patch_deletes_a_file(self):
        patch = "*** Begin Patch\n*** Delete File: {}\n*** End Patch"
        self.assertEqual(skips(patch.format("a.txt"), tool="apply_patch"), [])
        self.assertTrue(skips(patch.format(HOME + "/.zshrc"), tool="apply_patch"))


class HookTest(unittest.TestCase):
    def hook(self, data, state):
        return subprocess.run([sys.executable, str(HOOKS / "guard_rm.py")], input=data, capture_output=True,
                              text=True, env=dict(os.environ, HOME=HOME, XDG_STATE_HOME=state))

    def test_exit_codes_and_record(self):
        with tempfile.TemporaryDirectory() as state:
            data = {"session_id": "s/1", "cwd": PROJECT, "tool_name": "Bash"}
            run = self.hook(json.dumps({**data, "tool_input": {"command": "rm -rf build"}}), state)
            self.assertEqual((run.returncode, run.stderr), (0, ""))
            run = self.hook(json.dumps({**data, "tool_input": {"command": "rm -rf ~"}}), state)
            self.assertEqual((run.returncode, run.stdout), (2, ""))
            self.assertIn("do not ask the user", run.stderr)
            lines = (Path(state) / "harness/skipped/s_1.jsonl").read_text().splitlines()
            self.assertEqual(json.loads(lines[0])["why"], "protected folder")
            self.assertEqual(self.hook("not json", state).returncode, 2)

    def test_a_record_that_fails_still_blocks(self):
        data = {"cwd": PROJECT, "tool_name": "Bash", "tool_input": {"command": "rm -rf ~"}}
        self.assertEqual(self.hook(json.dumps(data), "/dev/null").returncode, 2)


if __name__ == "__main__":
    unittest.main()
