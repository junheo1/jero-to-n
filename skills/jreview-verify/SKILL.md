---
name: jreview-verify
description: Checks every candidate in candidates.json of a jreview run folder with an independent verifier subagent, keeps only the confirmed ones, and writes findings.json (checked by its own format checker), dropped.json and report.md; with --previous <run folder> it also rechecks that run's findings (re-review, round 2). Use after /jreview-find, as /jreview-verify --run <folder>, or when asked to verify jreview candidates.
---

# jreview-verify

Run the steps in order; zero candidates still runs steps 1, 5 and 6 (and 3b with
`--previous`). Verifier subagents read the code; you do not review code yourself. Write only
in the run folder and `.jreview/worktrees/`; never edit the code under review. Report; never
block. `<skill>` is the folder of this file; read nothing else outside the run folder,
`<repo>`, the `--settings` file and, of the `--previous` folder, `findings.json`,
`packet/meta.txt` and the first lines of `report.md`. Run each shell command alone, without
`;`, `&&`, `$(...)` or here-documents, from `<repo>` (`git rev-parse --show-toplevel`).

## 1. Run folder (a stop in 1.1 to 1.3 leaves no file)

1. `--run <folder>` is required (else say "jreview-verify needs --run <run folder>" and stop):
   `<run>` = it as an absolute path, `<run name>` its last part. `--settings <file>`.
   `--deadline <unix seconds>` (set by `jreview`): start no verifier after it. `--previous
   <folder>`: a re-review (round 2) of that earlier run; see 3b, 5, 6. `--grade <text>` (set
   by `jreview`, always last): the rest of the arguments, for the report only (step 6).
2. `python3 <skill>/bin/check_run.py <run>` exits non-zero: print its line and stop; else take
   `<base>`, `<merge base>`, `<head>` from its lines. With `--previous`: `python3
   <skill>/bin/check_previous.py <previous> <run>` exits non-zero: print its line and stop
   (never suggest running without `--previous` or another way round); else `<previous>` = its
   `previous: ` value, `<prev line>` = its whole `previous head: ` line, `<prev head>` = the
   sha in it. Never guess a folder.
3. Always, also with zero candidates: `<set>` = the output of `python3
   <skill>/bin/read_settings.py --record <run> <the --settings file, or - without it> verify`
   (it checks the file and writes the `verify:` line of `packet/settings.txt`); it exits
   non-zero: print its output and stop (it wrote nothing).
4. With `unfinished: yes` only: remove the worktrees `<repo>/.jreview/worktrees/<run name>-*`,
   then `verifiers/`, `findings.json`, `findings.invalid.json`, `dropped.json`,
   `rechecked.json`. Then, always, write `<run>/report.md` as the one line `status: failed
   (not finished)` (step 6 replaces it).

## 2. Order and limit (every row gets an `outcome` by step 5)

Exact duplicates (same `path`, same `claim` text, lines within 3): keep the lowest id; the
others get `dropped:duplicate-of:<kept id>`. Order the rest by `order_severity` (high, medium,
low, missing last), then id. The first 20 are verified; the others get `dropped:not-verified`
(status `incomplete`).

## 3. Verify (at most 5 at a time; wait for each batch before the next)

Before each batch: `--deadline` given and `date +%s` past it: start no more; every candidate
not yet sent gets `dropped:not-verified`, every previous finding not yet sent (3b)
`not-rechecked` (time limit reached). For each candidate, `<id>` its `candidate`:

1. `git worktree add --detach <repo>/.jreview/worktrees/<run name>-<id> <head>` (fails: 3.4).
2. Start one general-purpose subagent with `model` and `effort` as in `<set>` (leave out a
   value that is `session` or `default`); not in the background. Its prompt is exactly this,
   values filled in, nothing added:
   `Read the file <skill>/verify.md from its first line to its last and follow it.`, then
   `claim: <path>:<line>: <claim>`, then `repository: <worktree>`, then `rules:` and the
   contents of `packet/rules.md` in a fenced block. Never pass the row's `evidence`, `source`,
   `order_severity` or other candidates: the verifier must judge the claim alone. Do not copy,
   shorten or retell `verify.md`: the subagent reads it.
3. Write its reply to `<run>/verifiers/<id>.txt` word for word (make `verifiers/` only then).
   Then, in every case, `git worktree remove --force <worktree>` and `git worktree prune`.
4. Failed (the subagent or worktree failed, no JSON object block that parses, or last line not
   `role-read: verify`): `dropped:verifier-failed` (status `incomplete`; never ask again).
   Kept only when `verdict` is exactly `confirmed`, `severity` is `high`, `medium` or `low`,
   and `evidence` names a `file:line`; any other verdict: `dropped:unconfirmed`. Kept takes
   the verifier's severity and evidence, its `line` if an integer >= 1 (else the row's), and
   the row's `path` and `claim`.

## 3b. Recheck (only with `--previous`; in the batches of step 3, before the candidates)

Each finding of `<previous>/findings.json` (`<fid>` its `id`) gets a verifier as in 3.1 to 3.3
(worktree and reply `previous-<fid>`), prompt exactly: `Read the file <skill>/recheck.md from
its first line to its last and follow it.`, `finding: <path>:<line>: <claim>`, `previous head:
<prev head>`, `repository: <worktree>`, `rules:` and `packet/rules.md` fenced; never its
severity, evidence, the previous report or replies. Outcome: the `verdict` if it is exactly
`still-present` or `resolved`, the reply is valid as in 3.4 (last line `role-read: recheck`)
and its `evidence` names a `file:line`; else (or unsent at the deadline) `not-rechecked`.

Then a candidate kept in 3.4 that names the same defect at the same `path` as a previous
finding is `dropped:duplicate-of:<fid>` at any severity; a `resolved` `<fid>` is then
`still-present` again (same id and severity; this verifier's `line` and evidence). Any other
below `high`: `dropped:below-high-in-re-review`. Last, `<run>/rechecked.json`: per previous
finding exactly `id`, `path`, `line`, `severity`, `claim` (as they were), `outcome`, `evidence`
(the verifier's), `new_line` (its `line` if an integer >= 1, else null).

## 4. Low cap

Keep at most 3 `low`, lowest ids first; the others get `dropped:over-low-cap`.

## 5. Write (in this order)

1. Candidates were left to verify after step 2 but no candidate verifier reply was usable
   (all failed, or the time limit came before the first was sent; rechecks do not count): no
   `findings.json`, status `failed`; go to 5.3. Else `findings.json`: `{"schema": 1,
   "reviewer": {"label": "jreview"}, "findings": [...]}`, kept findings as `F1`, `F2`, ...
   (high, medium, low, then candidate id), each with exactly `id`, `path`, `line`, `severity`,
   `claim`, `repro: null`. With `--previous`: first the still-present and not-rechecked
   previous findings as they were (`line` = `new_line` when set; report source `previous`),
   then the new ones numbered after the highest `F<n>` of `<previous>/findings.json`.
2. `python3 <skill>/bin/check_findings.py <run>/findings.json` exits non-zero: fix the lines
   it names once and run it again; a second failure: rename the file to
   `findings.invalid.json`, status `failed`. Keep its last output line for the report.
3. `candidates.json`: the same rows, each `outcome` set to its finding id or `dropped:<reason>`.
4. `dropped.json`: a JSON list, one row per dropped candidate: `id` (the candidate id), `path`,
   `line`, `severity` (the verifier's, else the `order_severity`), `claim`, `repro: null`,
   `source`, `reason` (the outcome without `dropped:`), and the verifier's `evidence` if any.

## 6. Report and message

Replace `report.md`. First lines, one each: `status: complete | incomplete | failed`,
`head: <head>`, `base: <base> @ <merge base>`, with `--grade` also `grade: <its text>` and
`sources: <the lines of sources-status.txt joined by "; ">` (no such file: `skipped (grade
green)` or `skipped (grade not graded)` as the grade says, else `not run`), `candidates: <N>`,
`verified: <N>`, `not verified: <N>`, `verifiers failed: <N>`, `checker: <its last line>`, `model: <the lines of packet/settings.txt joined by "; ">`,
`time limit: none | not reached | reached` (`none`: no `--deadline`; `reached`: a candidate
or previous finding was not sent because of it; else `not reached`); with `--previous` also `round: 2`, `previous: <previous>` and `<prev line>`
whole (its `(ancestor)` or `(not an ancestor)` too). Then `## Findings`: per finding by
severity: id, severity, `path:line`, claim, the verifier's evidence, candidate id and source;
or `none` (`complete`), or `none confirmed (<N> not checked)` otherwise. With `--previous`,
then `## Previous findings`: per previous finding `<fid> <outcome> <severity> <path>:<line>
<claim>` (the earlier `line`) and the evidence. Then `## Dropped`: one line per row, `<id>
<reason> <path>:<line> <claim>`, or `none`. `complete` = every candidate verified or dropped as
duplicate, low cap or below high, no verifier failed, every previous finding rechecked, the
checker accepted the file.

Before ending, remove every worktree `<repo>/.jreview/worktrees/<run name>-*` still there.
Print the status line, the counts by severity, each finding as `<id> <severity> <path>:<line>
<claim>` or "no findings", each previous finding's outcome, and the paths of `findings.json`
and `report.md`. Time limit reached: also print "time limit reached: <N> not verified; this
run folder cannot be verified again: start a new run, or run the stages by hand without
--deadline" (`<N>` counts unsent rechecks too).
