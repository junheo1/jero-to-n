#!/usr/bin/env python3
"""Build the Codex profiles of the jflow role cards.

Each card harness/agents/jflow-<role>.md (plan, test, work, review; chief stays Claude Code) becomes
<out>/jflow-<role>.config.toml, a Codex profile that `codex exec -p jflow-<role>` layers on the user
config: the card's text as developer_instructions, and the workspace-write sandbox. The card stays
the one source; the profiles are built at deploy time and not committed.

What does not carry over: the `tools` line of a card (Codex has no tool list; the review card's
rule never to edit the work is text only there) and `model` (the chief passes -m when the policy
names one).

  build_codex_agents.py --out DIR      write the profiles into DIR (deploy.sh: codex/)
  build_codex_agents.py --check        build them in memory and report problems only
"""
import argparse
import os
import re
import sys

sys.dont_write_bytecode = True

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROLES = ("plan", "test", "work", "review")

PREAMBLE = """You run in Codex, started by the jflow chief with `codex exec`. The card below was
written for Claude Code: where it says "end your turn", finish your answer; where it names Claude
Code tools (Read, Write, Bash), use your shell and file edits. Never run `claude` or `codex`.

"""


def card(role, agents):
    path = os.path.join(agents, f"jflow-{role}.md")
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    match = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if not match:
        raise ValueError(f"{path} has no front matter")
    fields = dict(line.split(":", 1) for line in match.group(1).splitlines() if ":" in line)
    if fields.get("name", "").strip() != f"jflow-{role}":
        raise ValueError(f"{path}: name is not jflow-{role}")
    body = PREAMBLE + text[match.end():].lstrip("\n")
    if "'''" in body:
        raise ValueError(f"{path} holds ''' and cannot go into a TOML literal string")
    bad = sorted({hex(ord(c)) for c in body if (ord(c) < 32 and c not in "\t\n") or ord(c) == 127})
    if bad:
        raise ValueError(f"{path} holds control characters {', '.join(bad)} that TOML does not allow")
    return (f"# Built by scripts/build_codex_agents.py from harness/agents/jflow-{role}.md. Do not edit:\n"
            f"# edit the card and deploy again.\n"
            f'sandbox_mode = "workspace-write"\n'
            f"developer_instructions = '''\n{body}'''\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--out")
    group.add_argument("--check", action="store_true")
    parser.add_argument("--agents", default=os.path.join(REPO, "harness/agents"))
    args = parser.parse_args(argv)
    try:
        built = {role: card(role, args.agents) for role in ROLES}
    except (OSError, ValueError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    if args.check:
        return 0
    os.makedirs(args.out, exist_ok=True)
    for role, text in built.items():
        with open(os.path.join(args.out, f"jflow-{role}.config.toml"), "w", encoding="utf-8") as handle:
            handle.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
