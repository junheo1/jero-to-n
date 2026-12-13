---
name: jreview
description: Reviews the current branch against a base branch in one call - runs jreview-find, grades the change with jverify-grade, adds the built-in reviewers and Codex through jreview-sources on a yellow or red grade, then jreview-verify on the run folder find made - and prints the report. Use when asked to review a branch or diff with jreview.
---

# jreview

You only order other skills; their own `SKILL.md` says what each does. Never do their steps
yourself, never review code, write no file of your own. Needs the skills `jreview-find` and
`jreview-verify` installed beside this one, `jreview-intent` when intent or criteria are given,
`jreview-sources` for a yellow or red grade, and `jverify-grade` (of jverify) for the grade. Run each shell command alone, without `;`,
`&&`, `$(...)` or here-documents. Take the deadline from one call:
`python3 -c 'import time; print(int(time.time()) + 600)'`, and wait for its output before
step 2 (never call it in parallel with a skill).

1. Arguments: base branch = the first word that is not an option or its value (default
   `main`); `--settings <file>` (model and effort of the subagents); `--previous <run
   folder>` (a re-review of that earlier run: for verify only); `--skip <name>[,<name>]`
   (sources switched off, for jreview-sources only: each name must be `code-review`,
   `security-review` or `codex`, else say "unknown source <name>" and stop now). Text after
   `intent:` or `criteria:` is the intent and the acceptance criteria (text or file paths),
   passed on unchanged in step 4. `<opts>` = `--deadline <the number that call printed>` (the time
   limit of the whole run, fixed; never compute it yourself), then `--settings <file as an
   absolute path>` when given.
2. Call the Skill tool with skill `jreview-find` and args `<base> <opts>`. Follow its steps to
   the end of its message, then come back here. If the Skill tool has no such skill, say
   "jreview needs jreview-find and jreview-verify: add skills/jreview-find and
   skills/jreview-verify to features.list, then scripts/install.sh --apply --link" and stop.
3. `<run>` = the run folder find printed, as an absolute path. Stop, with find's message as the
   result, when find printed no run folder (it stopped before making one) or
   `<run>/find-status.txt` does not start with `find: ok`: say "not verified: <its line>".
   Zero candidates is no reason to stop: verify then writes a report that says `none`.
   Grade (it never stops the review): call the Skill tool with skill `jverify-grade` and
   args `--base <merge base> --head <head>` (the values in `<run>/packet/meta.txt`); run
   only its `grade.py`, from the folder the Skill tool names for it, none of the skills it
   recommends. `<grade>` = on exit 0 `<its grade> (<the why of checks in the result.json it
   names>)`, else `not graded (<reason>)`: `jverify-grade not installed`, `empty change`
   (exit 2), or its error line (exit 3, e.g. Python older than 3.11).
4. Only when intent or criteria were given: call the Skill tool with skill `jreview-intent`
   and args `--run <run> <opts>`, then the `intent: ...` and `criteria: ...` text as given.
   Follow its steps to the end, then come back here. No such skill: say "intent not checked:
   add skills/jreview-intent to features.list" and go on. Its failure does not stop the review.
5. Sources: only when `<grade>` starts with `yellow` or `red`: call the Skill tool with skill
   `jreview-sources` and args `--run <run> <opts>`, plus `--skip <names>` when given; follow its steps to the end, then come
   back here. No such skill: say "sources: not run: add skills/jreview-sources to features.list" and go
   on; its failure does not stop the review. Any other grade: say "sources: skipped (grade
   <the grade word: green or not graded>)".
6. Call the Skill tool with skill `jreview-verify` and args `--run <run> <opts>`, plus
   `--previous <folder as an absolute path>` when given. Follow its
   steps to the end, then come back here. No such skill: the message of step 2, and stop.
   Last in the args, always: `--grade <grade>`.
7. Your last message replaces the messages of find, intent, sources and verify; write it even if they
   already printed theirs. Start it with every note find printed (such as uncommitted changes
   not reviewed) and, when step 4 ran, the line of `<run>/intent-status.txt` (or "intent not
   checked"), and `grade: <grade>` and the sources line of step 5 when `report.md` has no
   `grade:` line. Then copy word
   for word the lines of `<run>/report.md` before its `## Dropped` line (or "no report.md":
   verify stopped; give its reason), then the paths of `<run>/findings.json` and
   `<run>/report.md`, writing "(not written)" after each that does not exist. With `time limit:
   reached`, end with verify's time-limit line (never suggest verifying this folder again).
