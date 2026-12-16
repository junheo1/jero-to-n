# Hook list

Add a row for every registered hook; `scripts/deploy.sh` stops if one is missing. Write the script
path under `harness/hooks/` in backticks, such as `name.py` or `claude/name.py`. For a hook in
`claude/` or `codex/`, say why it serves only one tool.

| Hook | What it does | Event | Tried in Claude Code | Tried in Codex |
|---|---|---|---|---|
| `guard_rm.py` | Skips deletes outside the project and temporary folders, and recursive deletes in new scripts. Reads `protected-paths/`. | `PreToolUse` | yes (2.1.347) | yes (0.164.0) |
| `report_skipped.py` | Shows the user what `guard_rm.py` skipped | `Stop` | yes (2.1.347) | runs (0.164.0), message not seen in `codex exec` |

## Notes

- `guard_rm.py`: `codex exec` 0.164.0 itself rejects `rm -f` and `rm -rf`, even where the hook lets them run.
  `rm -r` works.
