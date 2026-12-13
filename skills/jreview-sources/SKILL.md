---
name: jreview-sources
description: Runs Claude Code's built-in reviewers code-review and security-review and the Codex CLI review (read-only) on the change of a jreview run folder and adds their findings to candidates.json as unverified candidates. Use as /jreview-sources --run <folder>, or as the sources stage of a jreview review of a yellow or red change.
---

# jreview-sources

Run the steps in order. You only relay: one subagent per built-in reviewer calls its skill,
`bin/sources.py` runs Codex and turns every reply into candidates; you do not review code,
judge or edit replies. Write only in the run folder; never edit the code under review. Report; never
block: a reviewer that is missing or fails is recorded as `not run: <reason>` and the next
one runs. `<skill>` is the folder of this file. Run each shell command alone, without `;`,
`&&`, `$(...)` or here-documents, from `<repo>` (`git rev-parse --show-toplevel`).

## 1. Arguments and checks (a stop here writes no `sources-status.txt`)

- `--run <folder>` is required (else say "jreview-sources needs --run <run folder>" and
  stop): `<run>` = it as an absolute path.
- `--settings <file>`; `--deadline <unix seconds>` (set by `jreview`): start no reviewer
  after it; `--skip <name>[,<name>]`: reviewers switched off for this run.

1. `<set>` = the output of `python3 <skill>/bin/read_settings.py --record <run> <the
   --settings file, or -> sources`; it exits non-zero: print its output and stop.
2. `python3 <skill>/bin/sources.py check <run>`, plus `--settings <file>` and `--skip
   <names>` when given, exits non-zero: print its line and stop. Else take `<merge base>`
   and `<head>` from its lines; each reviewer line says `ready`, `skipped (off)` or `not run:
   <reason>` (already recorded in `<run>/sources-status.txt`; skip that reviewer).

## 2. Each `ready` reviewer, in this order: `code-review`, `security-review`, `codex`

`codex`: one Bash call (timeout 400000 ms), nothing else: `python3 <skill>/bin/sources.py
codex <run>`, plus `--deadline <d>` when given. It runs Codex read-only, adds the candidates
and writes the status line, also when it exits non-zero. Steps 1-5 below are for the two
built-in reviewers.

`<name>` is the reviewer. `not-run` below means: run `python3 <skill>/bin/sources.py not-run
<run> <name> '<reason>'` (the reason in single quotes) and go on with the next reviewer.

1. `--deadline` given and `date +%s` past it: not-run `time limit`.
2. Your Skill tool lists no skill `<name>`: not-run `not installed (it comes with Claude
   Code: claude update)`.
3. Start one general-purpose subagent with `model` and `effort` as in `<set>` (leave out a
   value that is `session` or `default`); not in the background: wait for its reply. Its
   prompt is exactly this, values filled in, nothing added (no candidates, packet or notes):
   - `code-review`: ``Call the Skill tool with skill code-review and args `low <merge
     base>...<head>`. If it finishes later as a notification, wait for it. Reply with its full
     result text, unchanged, and nothing else.``
   - `security-review`: `Call the Skill tool with skill security-review and no args. Wait for
     its result. Reply with its full result text, unchanged, and nothing else.`
4. The subagent failed, or its reply says the skill could not be called or did not finish:
   not-run `<that reason, in a few words>`. Else write its reply to
   `<run>/candidates/<name>.txt` word for word.
5. Run `python3 <skill>/bin/sources.py add <run> <name> <run>/candidates/<name>.txt`. It
   appends the candidates (pre-existing ones dropped, severities mapped) and writes the
   reviewer's status line, also when it exits non-zero. Never edit `candidates.json` or
   `sources-status.txt` yourself.

## 3. Message

Print the lines of `<run>/sources-status.txt`, the run folder path and the new candidates as
`add` printed them (`<id> <path>:<line> <claim>`), or "no candidates". Say that they are
unverified; `/jreview-verify --run <run>` checks them.
