# Global settings for Claude Code and Codex

[한국어](README.ko.md)

One set of global instructions, skills and hooks for both Claude Code and Codex. Clone this
repository on any computer and run `scripts/deploy.sh` to use it there.

## Deploy

Requires `bash` and `python3`. The Claude Code status line also needs `jq`. The pull request steps of
jflow need `gh` 2.18.0 or newer; `deploy.sh` warns when it is older or missing and goes on.

```sh
scripts/deploy.sh          # check the hooks and show what would change
scripts/deploy.sh --apply  # do it
```

`--apply` links three places in your home folder to this repository:

| Home | Repository |
|---|---|
| `~/.claude` | `claude/` |
| `~/.codex` | `codex/` |
| `~/.agents/skills` | `skills/` |

It also generates `codex/hooks.json` from the hooks in `harness/settings.json`, the Codex profiles
of the jflow role cards (`codex/jflow-<role>.config.toml`), and puts the values
of `harness/codex.toml` into `codex/config.toml`. Codex writes the rest of that file itself, so it
is not committed and other entries in it are left as they are.

Before you apply:

- **Your current setup is set aside, not merged.** An existing folder is renamed to
  `<name>.backup-<time>`. Settings, permissions, hooks, skills, chats, plugins and the Codex login in
  it are not carried over. Moving them is still to be decided (`plan1.md`).
- Quit Claude Code and Codex first.
- Keep the clone where it is. The links hold its full path, so run `--apply` again if you move it.

To undo, delete the three links and rename the backups to their old names.

## What to edit

| To change | Edit |
|---|---|
| Global instructions | `AGENTS.md` |
| Skills | `skills/<name>/SKILL.md` |
| Claude Code settings and hook registration | `harness/settings.json` |
| Codex settings | `harness/codex.toml`, then run `scripts/deploy.sh --apply` |
| Hooks | `harness/hooks/`; read `harness/hooks-guideline.md` first |
| Claude Code output style | `harness/output-styles/brief.md` |
| Claude Code status line | `harness/statusline/` |
| jflow role cards (Claude Code, and the Codex profiles `codex/jflow-*.config.toml` that `deploy.sh --apply` builds from them) | `harness/agents/jflow-*.md` |
| jflow script, flow cards and default policy | `harness/jflow/` |

`claude/` and `codex/` only connect these files to the names each program reads.

After changing a hook registration, run `scripts/deploy.sh --apply` again and trust the hook with
`/hooks` in Codex. Other edits apply to new sessions without a deploy.

## Files that are not committed

Because the home folders are links, the programs write chats, caches and the Codex login into
`claude/` and `codex/`. `.gitignore` ignores everything there except the managed files.

**`git clean -fdx`, or deleting this folder, deletes those chats and the login too.**

## Test

```sh
python3 -m unittest tests/test_deploy.py tests/test_merge_codex_config.py tests/test_build_codex_agents.py \
  tests/jflow/test_jflow.py tests/jflow/test_jflow_node.py tests/jflow/test_cards.py \
  tests/hooks/test_guard_git_push.py tests/hooks/test_guard_rm.py tests/hooks/test_report_skipped.py
```
