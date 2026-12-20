# Hook list

Add a row for every registered hook; `scripts/deploy.sh` stops if one is missing. Write the script
path under `harness/hooks/` in backticks, such as `name.py` or `claude/name.py`. For a hook in
`claude/` or `codex/`, say why it serves only one tool.

| Hook | What it does | Event | Tried in Claude Code | Tried in Codex |
|---|---|---|---|---|
| `guard_rm.py` | Skips deletes outside the project and temporary folders, and recursive deletes in new scripts. Reads `protected-paths/`. | `PreToolUse` | yes (2.1.347) | yes (0.164.0) |
| `guard_git_push.py` | Skips pushes to remotes that are not mine, forced pushes to main, deletions on a remote, and `gh` changes other than `gh pr create` and `gh run rerun`, on github.com and on any other GitHub host (`https://<host>/api/v3`). In a jflow working copy a push or `gh pr create` runs only when `jflow check-exit` finds the receipts of the commit. Reads `my-accounts.txt`. | `PreToolUse` | yes (2.1.348) | yes (0.164.0) |
| `report_skipped.py` | Shows the user what the `guard_*` hooks skipped | `Stop` | yes (2.1.347) | runs (0.164.0), message not seen in `codex exec` |

## Notes

- `guard_rm.py`: `codex exec` 0.164.0 itself rejects `rm -f` and `rm -rf`, even where the hook lets them run.
  `rm -r` works.
