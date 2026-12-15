#!/usr/bin/env python3
"""Check the registered hooks and build the Codex hooks file from the Claude settings.

Without --out only the checks run. Exit 1 if a rule of harness/hooks-guideline.md is broken;
nothing is written then.
"""
import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

COMMON_EVENTS = {
    "SessionStart", "SessionEnd", "UserPromptSubmit", "PreToolUse", "PermissionRequest",
    "PostToolUse", "Stop", "Interrupt", "SubagentStart", "SubagentStop", "PreCompact",
    "PostCompact",
}
COMMON_FIELDS = {"type", "command", "timeout"}
TEST_TIMEOUT = 120


class Checker:
    def __init__(self, root):
        self.root = root
        self.errors = []
        self.scripts = set()

    def error(self, message):
        if message not in self.errors:
            self.errors.append(message)

    def load(self, name, only_hooks=False):
        """Return the hooks of a registration file, or {} if it cannot be used."""
        try:
            data = json.loads((self.root / name).read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            self.error(f"{name}: cannot read it: {e}")
            return {}
        hooks = data.get("hooks", {}) if isinstance(data, dict) else None
        if not isinstance(hooks, dict):
            self.error(f"{name}: expected an object with a \"hooks\" object")
            return {}
        if only_hooks and set(data) - {"hooks"}:
            self.error(f"{name}: only \"hooks\" is allowed at the top level")
        return hooks

    def script_of(self, where, handler, tool):
        """Return the script path under harness/hooks/ that a handler calls, or None."""
        command = handler.get("command")
        prefix = f"$HOME/.{tool}/hooks/"
        found = re.findall(re.escape(prefix) + r"([\w./-]+)", command) if isinstance(command, str) else []
        if len(found) != 1 or ".." in found[0].split("/"):
            self.error(f"{where}: the command must call exactly one script in {prefix}")
            return None
        return found[0]

    def handlers(self, name, hooks):
        """Yield (event, group, handler) and report entries with the wrong shape."""
        for event, groups in hooks.items():
            if not isinstance(groups, list):
                self.error(f"{name}: {event} must be a list")
                continue
            for group in groups:
                entries = group.get("hooks") if isinstance(group, dict) else None
                if not isinstance(entries, list) or not all(isinstance(h, dict) for h in entries):
                    self.error(f"{name}: each {event} entry needs a \"hooks\" list of objects")
                    continue
                for handler in entries:
                    yield event, group, handler

    def check_common(self, event, group, handler, script):
        if event not in COMMON_EVENTS:
            self.error(f"{script}: {event} is not an event both tools have")
        extra = (set(handler) - COMMON_FIELDS) | (set(group) - {"matcher", "hooks"})
        if extra:
            self.error(f"{script}: not allowed in a common hook: {', '.join(sorted(extra))}")
        if handler.get("type") != "command":
            self.error(f"{script}: type must be \"command\"")

    def check_script(self, script):
        if not (self.root / "harness/hooks" / script).is_file():
            self.error(f"{script}: harness/hooks/{script} does not exist")
        listed = self.root / "harness/hooks-list.md"
        rows = listed.read_text(encoding="utf-8").splitlines() if listed.is_file() else []
        if not any(row.startswith("|") and f"`{script}`" in row.split("|")[1] for row in rows):
            self.error(f"{script}: not in harness/hooks-list.md")
        self.run_test(script)

    def run_test(self, script):
        test = f"tests/hooks/test_{Path(script).stem}.py"
        if not (self.root / test).is_file():
            self.error(f"{script}: {test} does not exist")
            return
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        try:
            run = subprocess.run([sys.executable, "-m", "unittest", test], cwd=self.root, env=env,
                                 stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                 timeout=TEST_TIMEOUT)
        except subprocess.TimeoutExpired:
            self.error(f"{script}: {test} took more than {TEST_TIMEOUT} seconds")
            return
        if "Ran 0 tests" in run.stderr:
            self.error(f"{script}: {test} has no tests")
        elif run.returncode != 0:
            self.error(f"{script}: {test} failed:\n{run.stderr.strip()}")


def add(result, event, group, handler):
    """Add a handler to result, next to the others with the same matcher."""
    same = {k: v for k, v in group.items() if k != "hooks"}
    groups = result.setdefault(event, [])
    if not groups or {k: v for k, v in groups[-1].items() if k != "hooks"} != same:
        groups.append(dict(same, hooks=[]))
    groups[-1]["hooks"].append(handler)


def build(checker):
    """Check every registration and return the hooks for Codex."""
    result = {}
    name = "harness/settings.json"
    for event, group, handler in checker.handlers(name, checker.load(name)):
        script = checker.script_of(f"{name}: {event}", handler, "claude")
        if script is None:
            continue
        checker.scripts.add(script)
        if script.startswith("codex/"):
            checker.error(f"{script}: register Codex-only hooks in harness/codex-hooks.json")
        elif not script.startswith("claude/"):
            checker.check_common(event, group, handler, script)
            command = handler["command"].replace("$HOME/.claude/hooks/", "$HOME/.codex/hooks/")
            add(result, event, group, dict(handler, command=command))

    name = "harness/codex-hooks.json"
    if (checker.root / name).exists():
        for event, group, handler in checker.handlers(name, checker.load(name, only_hooks=True)):
            script = checker.script_of(f"{name}: {event}", handler, "codex")
            if script is None:
                continue
            checker.scripts.add(script)
            if not script.startswith("codex/"):
                checker.error(f"{script}: only scripts in harness/hooks/codex/ belong in {name}")
            add(result, event, group, handler)

    for script in sorted(checker.scripts):
        checker.check_script(script)
    return {"hooks": result}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, help="write the Codex hooks file here")
    args = parser.parse_args()
    checker = Checker(Path(__file__).resolve().parent.parent)
    result = build(checker)
    if checker.errors:
        for message in checker.errors:
            print(f"ERROR: {message}", file=sys.stderr)
        print("Nothing was deployed. Read harness/hooks-guideline.md.", file=sys.stderr)
        return 1
    print(f"hooks: {len(checker.scripts)} checked")
    if args.out:
        text = json.dumps(result, indent=2, ensure_ascii=False) + "\n"
        if args.out.is_file() and args.out.read_text(encoding="utf-8") == text:
            print(f"ok      {args.out}")
        else:
            args.out.write_text(text, encoding="utf-8")
            print(f"wrote   {args.out}")
            if result["hooks"]:
                print("Open /hooks in Codex and trust the new or changed hooks; they are skipped until then.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
