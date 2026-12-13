#!/usr/bin/env python3
"""SessionStart hook: tell the session which ai-tools build it started with.

`build` writes dist/DEPLOYED (lines "commit: <sha>", "time: <iso time>"). This file is
deployed as <dist>/.claude/hooks/deployed_version.py and reached through the ~/.claude
links, so the DEPLOYED file is found by walking up from this file's real path. The text goes
to the session as additionalContext, so "which ai-tools version is this?" can be answered
without a tool call. Never blocks: on any problem it says the version is unknown and exits 0.
"""
import json
import os
import sys

sys.dont_write_bytecode = True
UP = 4  # <dist>/.claude/hooks/<this file>: DEPLOYED is two folders up; a little slack


def find_deployed(start):
    d = os.path.dirname(os.path.realpath(start))
    for _ in range(UP):
        f = os.path.join(d, "DEPLOYED")
        if os.path.isfile(f):
            return f
        d = os.path.dirname(d)
    return None


def read_deployed(path):
    out = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            k, sep, v = line.partition(":")
            if sep and k.strip() in ("commit", "time"):
                out[k.strip()] = v.strip()
    return out


def text(path):
    if not path:
        return "ai-tools build: unknown (no DEPLOYED file next to the deployed hooks; not a build?)"
    try:
        d = read_deployed(path)
    except (OSError, UnicodeDecodeError) as e:
        return f"ai-tools build: unknown ({path}: {e.__class__.__name__})"
    commit = d.get("commit") or "unknown"
    return (f"ai-tools build: commit {commit[:7]} ({commit}), built {d.get('time') or 'at an unknown time'}"
            f" (from {path}). This session's settings, hooks, rules, skills and agent cards are "
            f"that build. Answer questions about the ai-tools version from this line.")


def main():
    try:
        sys.stdin.read()
        msg = text(find_deployed(__file__))
    except Exception as e:  # noqa: BLE001 - a hook never breaks a session
        msg = f"ai-tools build: unknown ({e.__class__.__name__})"
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": msg}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
