# Hook list

Add a row for every registered hook; `scripts/deploy.sh` stops if one is missing. Write the script
path under `harness/hooks/` in backticks, such as `name.py` or `claude/name.py`. For a hook in
`claude/` or `codex/`, say why it serves only one tool.

| Hook | What it does | Event | Tried in Claude Code | Tried in Codex |
|---|---|---|---|---|
