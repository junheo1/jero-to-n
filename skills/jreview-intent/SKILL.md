---
name: jreview-intent
description: Checks the current branch against its intent and acceptance criteria and adds one unverified candidate per unmet or unclear criterion to candidates.json of a jreview run folder. Use when asked to check a branch against its intent or acceptance criteria with jreview, or as the intent stage of a jreview review.
---

# jreview-intent

Run the steps in order. One subagent reads the code; you do not judge criteria yourself. Write
only in the run folder and `.jreview/worktrees/` (`start_run.py` also adds to `info/exclude`);
never edit the code under review. Report; never block. `<skill>` is the folder of this file;
read nothing else outside the run folder, `<repo>`, the `--settings` file and the intent and
criteria files named. Run each shell command alone, without `;`, `&&`, `$(...)` or
here-documents, from `<repo>` (`git rev-parse --show-toplevel`).

## 1. Arguments

- base branch: the first word that is neither an option nor an option's value (default `main`);
- `--run <folder>`: add to that run folder instead of making a new one;
- `--settings <file>`: `<set>` = the output of `python3 <skill>/bin/read_settings.py <file>
  intent`; it exits non-zero: print its output and stop (nothing written). No `--settings`:
  `<set>` = `intent: model session, effort session`;
- `--deadline <unix seconds>` (set by `jreview`): start no subagent after it;
- `intent: <text>` and `criteria: <text>`, last: the intent is the text after `intent:` up to
  `criteria:` or the end, the criteria the text after `criteria:`. A value that is the path of
  an existing file (absolute, or relative to `<repo>`) is that file's contents. A value that is
  one word ending in `.md` or `.txt`, or containing `/`, but is no readable file: say
  "intent check failed: cannot read <value>" (with `--run`, also in `intent-status.txt`). Stop.

No intent and no criteria: say "intent check skipped: no intent or criteria"; with `--run`,
write `<run>/intent-status.txt` as `intent: skipped: no intent or criteria`. Stop.

Criteria: numbered lines (`1.` or `1)`) keep their numbers, and a following line without a
number belongs to the one above; else each non-empty line is one criterion, numbered from 1.
No criteria but an intent: the one criterion is `1. The change does what the intent says:
<intent text>.` (the intent copied in, so the verifier sees it).

## 2. Run folder and packet

1. Run `python3 <skill>/bin/start_run.py intent <base>`, adding `<the --run folder>` when
   given (the same script as `jreview-find`'s, so either skill can start a run folder and the
   other add to it). It writes `packet/meta.txt`, `packet/diff.patch`, `packet/rules.md`.
   Non-zero exit: print its output and stop. Else `<run>` (last part `<run name>`) and `<head>`
   are its `run: ` and `head: ` lines; keep each `note: ` line for the final message.
2. Write `packet/intent.md` (the intent, or `(none)`) and `packet/acceptance.md` (the
   criteria as `<n>. <text>` lines). Never commit messages, `git log` output or agent reports.
   Run `python3 <skill>/bin/read_settings.py --record <run> <the --settings file, or ->
   intent` (it writes the `intent:` line of `packet/settings.txt`); never edit that file yourself.
   Non-zero exit: intent failed: its output; go to step 5.

## 3. Check

1. `--deadline` given and `date +%s` past it: intent failed: `time limit`; go to step 5.
   `git worktree add --detach <repo>/.jreview/worktrees/<run name>-intent <head>` (fails: 3.4).
2. Start one general-purpose subagent with `model` and `effort` as in `<set>` (leave out a
   value that is `session` or `default`); not in the background: wait for its reply. Its
   prompt is exactly this, values filled in, nothing added:
   `Read the file <skill>/intent.md from its first line to its last and follow it.`, then
   `repository: <worktree>`, then `rules:`, `intent:`, `criteria:` and `diff:`, each followed
   by the contents of `packet/rules.md`, `packet/intent.md`, `packet/acceptance.md`,
   `packet/diff.patch` in a fenced block. Do not copy, shorten or retell `intent.md`.
3. Write its reply to `<run>/candidates/intent.txt` word for word. Then, in every case,
   `git worktree remove --force <worktree>` and `git worktree prune`.
4. Intent failed when: the subagent or worktree failed; the reply has no JSON list block that
   parses; its last line is not `role-read: intent`; a criterion number has no row or two; a
   row's `verdict` is not `met`, `not met` or `unclear`; a `not met` or `unclear` row lacks
   `path` or an integer `line` >= 1. Then change nothing in `candidates.json`; go to step 5.

## 4. Append to `candidates.json`

`<run>/candidates.json` is a JSON list (start with `[]` when missing). For each `not met` and
`unclear` row, in criterion order, append, ids going on from the highest `C<n>` already there:

`{"candidate": "C<n>", "source": "intent", "path": ..., "line": ..., "order_severity": "high",
"claim": ..., "evidence": ..., "outcome": null}`

`claim`: `Acceptance criterion <n> not met: "<criterion n from packet/acceptance.md>". <case>`;
for `unclear`, `may not be met (unclear from the code)` in place of `not met`. The criterion
text comes from the packet, never from the reply. Keep existing rows as they are.

## 5. Status and message

Write `<run>/intent-status.txt`, one line: `intent: ok, <N> candidates (<M> criteria)` or
`intent: failed: <reason>`. Print that line, the run folder path, the notes of 2.1, each
criterion as `<n> <verdict>`, and the new candidates as `<id> <path>:<line> <claim>`, or "no
candidates". Say that they are unverified; `/jreview-verify --run <run>` checks them.
