# Hook guideline

A hook is a script that Claude Code or Codex runs at a fixed moment, such as before a shell command.
One script in `harness/hooks/` serves both tools and must give the same result in both.

`scripts/deploy.sh` checks the rules marked (checked) and deploys nothing if one is broken.

## Add a common hook

1. Write `harness/hooks/<name>.py`. Use only the Python standard library.
2. Register it under `hooks` in `harness/settings.json`:

   ```json
   {
     "hooks": {
       "PreToolUse": [
         {
           "matcher": "Bash",
           "hooks": [
             {
               "type": "command",
               "command": "python3 \"$HOME/.claude/hooks/<name>.py\"",
               "timeout": 10
             }
           ]
         }
       ]
     }
   }
   ```

   Do not write `codex/hooks.json`. `deploy.sh` generates it and changes the path to `~/.codex/hooks/`.
3. Write `tests/hooks/test_<name>.py` with `unittest`. (checked: it exists, runs at least one test and passes)
4. Add a row to `harness/hooks-list.md`. (checked)
5. Run `scripts/deploy.sh`, then `scripts/deploy.sh --apply`.
6. In Codex, open `/hooks` and trust the hook. Codex skips a new or changed hook until then.

## Rules for common hooks

- Use only the events both tools have (checked): `SessionStart`, `SessionEnd`, `UserPromptSubmit`,
  `PreToolUse`, `PermissionRequest`, `PostToolUse`, `Stop`, `Interrupt`, `SubagentStart`,
  `SubagentStop`, `PreCompact`, `PostCompact`.
- Register only `type`, `command` and `timeout`. (checked)
- To block, print the reason on stderr and exit 2. Do not return `ask`: Codex does not support it in
  `PreToolUse` and runs the tool anyway.
- Handle both input shapes. Shell commands are the same in both tools: `tool_name` is `Bash` and the
  text is in `tool_input.command`. File edits differ:

  | Tool | `tool_name` | New text |
  |---|---|---|
  | Claude Code | `Write`, `Edit` | `tool_input.content`, `tool_input.new_string` |
  | Codex | `apply_patch` | lines starting with `+` in `tool_input.command` |

- Test with both shapes: exit 2 for input to block, exit 0 for the rest.

## Exceptions: hooks for one tool

The folder marks the exception. The two registration rules above do not apply to these hooks, the
other checks do. Write the reason in `hooks-list.md`.

| Kind | Script | Registered in | In `codex/hooks.json` |
|---|---|---|---|
| Common | `harness/hooks/` | `harness/settings.json` | yes |
| Claude only | `harness/hooks/claude/` | `harness/settings.json` | no |
| Codex only | `harness/hooks/codex/` | `harness/codex-hooks.json` | yes |

`harness/codex-hooks.json` has the same shape (`{"hooks": {...}}`) and calls
`$HOME/.codex/hooks/codex/<name>.py`.
