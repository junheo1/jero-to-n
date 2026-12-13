---
name: jreview-find
description: Lists suspected behaviour and security defects that the current branch adds against a base branch, as unverified candidates in candidates.json of a jreview run folder. Use when asked to find defects in a branch or diff with jreview, or as the first stage of a jreview review.
---

# jreview-find

Run the steps in order. One subagent reads the code; you do not review code yourself. Write
only in the run folder and `.jreview/worktrees/` (`start_run.py` also adds to `info/exclude`);
never edit the code under review. Report; never block. `<skill>` is the folder of this file; read nothing
else outside the run folder, `<repo>` and the `--settings` file. Run each shell command alone,
without `;`, `&&`, `$(...)` or here-documents, from `<repo>` (`git rev-parse --show-toplevel`).

## 1. Arguments

- base branch: the first word that is neither an option nor an option's value (default `main`);
- `--run <folder>`: add to that run folder instead of making a new one;
- `--settings <file>`: `<set>` = the output of `python3 <skill>/bin/read_settings.py <file>
  find`; it exits non-zero: print its output and stop (nothing written). No `--settings`:
  `<set>` = `find: model session, effort session`;
- `--deadline <unix seconds>` (set by `jreview`): start no subagent after it.

## 2. Run folder and packet

1. Run `python3 <skill>/bin/start_run.py find <base>`, adding `<the --run folder>` when given.
   It fixes the change (merge base, head), makes or reopens the run folder and writes
   `packet/meta.txt`, `packet/diff.patch` and `packet/rules.md` (`REVIEW.md` of the base
   branch, else default rules). Non-zero exit: print its output and stop. Else `<run>` (last
   part `<run name>`) and `<head>` are its `run: ` and `head: ` lines; keep each `note: ` line
   for the final message. Never write the packet yourself, nor add commit messages, `git log`
   output or agent reports to it. From here on use `<head>`, never `HEAD`.
2. Run `python3 <skill>/bin/read_settings.py --record <run> <the --settings file, or -> find`
   (it writes the `find:` line of `packet/settings.txt`); never edit that file yourself. Non-zero
   exit: find failed: its output; go to step 5.

## 3. Find

1. `--deadline` given and `date +%s` past it: find failed: `time limit`; go to step 5.
   `git worktree add --detach <repo>/.jreview/worktrees/<run name>-find <head>` (fails: 3.4).
2. Start one general-purpose subagent with `model` and `effort` as in `<set>` (leave out a
   value that is `session` or `default`); not in the background: wait for its reply.
   Its prompt is exactly this, with the three values filled in and nothing added:
   `Read the file <skill>/find.md from its first line to its last and follow it.`, then
   `repository: <worktree>`, then `rules:` and the contents of `packet/rules.md` in a fenced
   block, then `diff:` and the contents of `packet/diff.patch` in a fenced block. Do not copy,
   shorten or retell `find.md` yourself: the subagent reads it.
3. Write its reply to `<run>/candidates/find.txt` word for word. Then, in every case,
   `git worktree remove --force <worktree>` and `git worktree prune`.
4. The subagent or worktree failed, or its reply has no JSON list block that parses, or a row
   lacks `path`, `line` or `claim`, or its last line is not `role-read: find`: find failed.
   Change nothing in `candidates.json`; go to step 5.

## 4. Append to `candidates.json`

`<run>/candidates.json` is a JSON list (start with `[]` when missing). Append one row per
reply row, ids going on from the highest `C<n>` already there; keep existing rows as they are:

`{"candidate": "C<n>", "source": "find", "path": ..., "line": ..., "order_severity": ...,
"claim": ..., "evidence": ..., "outcome": null}`

`order_severity` = the row's `severity` if `high`, `medium` or `low`, else `medium` (it only
orders candidates; the verifier decides).

## 5. Status and message

Write `<run>/find-status.txt`, one line: `find: ok, <N> candidates` or
`find: failed: <reason>`. Then print that line, the run folder path, the notes of 2.1, and the
new candidates, one per line: `<id> <order_severity> <path>:<line> <claim>`, or "no
candidates". Say that they are unverified; `/jreview-verify --run <run>` checks them.
