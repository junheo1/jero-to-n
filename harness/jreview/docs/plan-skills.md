# jreview split into small skills: implementation plan

> **Paths moved** (restructure pull request 2, after this plan was carried out): the skills
> `jun-harness/jreview/skills/<name>/` are now `skills/<name>/` of the repository; this file,
> the other documents and `v1/` are in `harness/jreview/docs/`; `tests/` is
> `harness/jreview/tests/`; `install.sh` and `tests/test_install.sh` are gone (installation is
> `scripts/install.sh` with a features list, see `harness/jreview/README.md`). The text below
> is kept as written and still names the old paths.

Date: 2026-12-06 · Replaces the delivery order of `plan.md` (revision 3), not its content.

## Why

The first version is one skill of 240 lines plus about 700 lines of role and reference files.
It was built and reviewed three times, but never run end to end with its current text, and a
change anywhere means rereading all of it. It is also not usable until all of it works.

This plan cuts the same design into small skills. Each skill does one stage, reads and writes
files in one run folder, and is usable on its own. Each step below is one pull request from
`origin/main`: implemented, tested on the scratch repository, merged, installed, used. A step
that is merged is a tool I can use the same day; the next step only adds to it.

The text of `SKILL.md`, `roles/` and `references/` is the source material: each new skill takes
the part it needs and drops the rest.

## Shape

```
jun-harness/jreview/
  skills/
    jreview-find/      SKILL.md, find.md (role)           diff -> candidates.json
    jreview-intent/    SKILL.md, intent.md (role)         intent + criteria -> candidates.json
    jreview-verify/    SKILL.md, verify.md (role), bin/   candidates.json -> findings.json, report.md
    jreview-sources/   SKILL.md                           built-in reviewers -> candidates.json
    jreview/           SKILL.md                           runs the others in order
  v1/                  the first version, unchanged (SKILL.md, roles/, references/, templates/, settings.yaml)
  install.sh           links chosen skills into a skills folder
  tests/               checker tests, install tests, make_scratch.sh, behaviour runs
  spec.md, plan.md, plan-skills.md, the review records
```

Rules every skill follows:

- One `SKILL.md` of at most about 80 lines; a role file only when a subagent runs it. No
  shared reference folder: the few lines of a format a skill needs are written in it.
- The run folder is `<repo>/.jreview/<time>-<short sha>/`. A skill given `--run <folder>`
  adds to that folder; without it, it makes a new one. So the skills chain by passing one path.
- `candidates.json` is the one hand-over format between skills (the v1 format: `candidate`,
  `source`, `path`, `line`, `order_severity`, `claim`; `outcome` filled by verify). Every
  producer appends; verify is the only consumer.
- Subagents run on the session's model and effort unless a settings file is given (step 6a).
- A skill reports and never blocks. A failure is shown by the first line of what it writes and
  by which files exist, as in v1.

What is dropped until a later step, and why:

| v1 part | Where it goes |
|---|---|
| tiers, parts preflight, built-in sources, Codex cross review | step 5 |
| `settings.yaml`, `engines.yaml` mapping | step 6a |
| re-review (`--previous`), rounds | step 6b |
| repro in a worktree, merge-base check (finding T1) | step 7, after the evaluation set shows it is worth it |
| `verify` record reading (finding T2) | when `verify` exists |
| language preflight (N2) | dropped: any diff is reviewed |
| time limit (step 6a); the background timer is dropped (a subagent cannot be stopped) | step 6a |

## Steps

Each step: branch from `origin/main`, implement, test, pull request, merge, then
`install.sh --apply` on this Mac (after I see the dry run) and one real use.

### Step 0. Layout and install (no new behaviour)

- Move the v1 files into `v1/` with `git mv`. Nothing reads them after this; they stay as source
  material.
- Rewrite `install.sh` as a knob that adds skills one at a time, not all at once:
  `install.sh [--apply | --check | --remove] [--skills-dir DIR] SKILL...` installs only the
  named skills; no name is a usage error; `install.sh --list` shows the skills in `skills/` and
  which are installed. Each named skill becomes one link
  `<skills dir>/<name> -> <jreview>/skills/<name>` (a folder link: checked to work on
  2026-12-06). A link whose target is inside `skills/` is this script's; anything else at that
  name stops the run. Dry run by default; removes only its own links.
- Tests: `tests/test_install.sh` rewritten for the new form, on a temporary folder.
- Usable after merge: nothing new; the install path is ready.
- Done when: shellcheck 0; install tests pass; `install.sh --check` on a temporary folder
  passes after `--apply` and fails after one link is removed.

### Step 1. `jreview-find`

- `SKILL.md`: arguments (base branch, default `main`; `--run`); fix the merge base and head
  SHA; write `packet/diff.patch`; read `REVIEW.md` from the base branch (`git show
  <base>:REVIEW.md`) or use the default rules written in the skill; start one subagent with
  `find.md`, the diff, the rules and read access; append its claims to `candidates.json`;
  print the candidates as a list.
- `find.md`: v1 `roles/find.md` trimmed to the two things looked for (unmet intent is the
  intent skill's job, so only added defects here), the bans (no build, lint, tests; no style;
  nothing that existed before), the output shape.
- Tests: a run on the scratch repository (`tests/make_scratch.sh`) in a scratch project whose
  `.claude/skills/` links the skill, so the real `~/.claude` is not used:
  `claude -p "/jreview-find main"` on branch `bug` lists the planted defect; on branch `clean`
  it lists nothing or only `low` claims. The run log and the run folder are kept under
  `tests/runs/<step>/` (ignored by git) and summarised in the pull request.
- Usable after merge: `/jreview-find` on any branch gives a list of suspected defects
  (unverified, marked so).

### Step 2. `jreview-verify` (with the report)

- `SKILL.md`: reads `candidates.json` of `--run`; drops exact duplicates (same path, lines
  within 3, same claim); orders by severity; keeps at most 20; starts one subagent per
  candidate with `verify.md`, the claim and read access only (at most 5 at a time); a candidate
  stays only when the verifier cites the code path that shows it; at most 3 `low`; writes
  `findings.json`, `dropped.json`, then `report.md`; runs `bin/check_findings.py` on
  `findings.json` and reports its result.
- `verify.md`: v1 `roles/verify.md` without the repro and merge-base parts.
- `bin/check_findings.py` and its 112 tests move here unchanged.
- Tests: the checker tests; a behaviour run: find then verify on `bug` keeps the planted
  defect and the checker accepts `findings.json`; on `clean` the result is "none"; a
  hand-written false claim in `candidates.json` ends in `dropped.json`.
- Usable after merge: `/jreview-find` then `/jreview-verify --run <folder>` gives checked
  findings and a readable report. This is the first complete review.

### Step 3. `jreview` (the one command)

- `SKILL.md`: runs find, then verify, with one run folder; passes intent and criteria on when
  given (used from step 4); prints the report's first lines and the paths. About 30 lines: it
  only orders the other skills.
- Tests: one behaviour run on `bug` and one on `clean`, same expectations as step 2.
- Usable after merge: `/jreview` is one call.

### Step 4. `jreview-intent`

- `SKILL.md` and `intent.md`: given intent text and acceptance criteria (as text or file
  paths), one subagent checks each criterion against the diff and appends one candidate per
  unmet or unclear criterion (`source: intent`). Without intent and criteria the skill writes
  "intent check skipped" and adds nothing.
- `jreview` calls it between find and verify when intent or criteria are given.
- Tests: on the intent-gap branch with `acceptance-truncate.md` the unmet criterion reaches
  `findings.json`; on `bug-fixed` with `acceptance-median.md` nothing is added.
- Usable after merge: `/jreview` with "intent: ... criteria: ..." also checks the request.

### Step 5. `jreview-sources` and tiers

Split (decided after PR 4) into three pull requests, in this order: **5b** tiers (first),
**5a-1** the Claude Code built-in reviewers (`code-review`, `security-review`), **5a-2** Codex
(`codex review`). The text below is the whole of step 5.

- `SKILL.md`: runs the installed built-in reviewers that are switched on and turns their
  output into candidates: `code-review` (lines `path:line — severity — text`, `pre_existing`
  dropped, severities mapped), `security-review`, `codex review` read-only. A source that is
  missing or fails is listed in `report.md` as "not run" with its install line; the review goes
  on.
- 5b (built, see `impl-notes-skills-5b.md`; decided 2026-12-06: no tier rule of jreview's
  own): `jreview` gets the grade (green, yellow, red) from jverify's `jverify-grade` skill,
  called by name through the Skill tool after find with `--base <merge base> --head <head>` of
  the run; it runs only `grade.py`. `jreview` passes `--grade <grade> (<why>)` to verify, which
  writes the `grade:` line of `report.md`; the final message shows it. Not installed, empty
  change or a `grade.py` error (such as Python older than 3.11): `grade: not graded (<reason>)`,
  and the review goes on. Nothing uses the grade yet.
- 5a-1 (built, see `impl-notes-skills-5a1.md`): `jreview` calls `jreview-sources --run <run>
  <opts>` for yellow and red, after intent and before verify (green or not graded: "sources:
  skipped (grade <g>)"). `jreview-sources` runs `code-review` (args `low <merge
  base>...<head>`) and `security-review` (no args; it reviews the checked-out `HEAD` against
  `origin/HEAD`), each through one relay subagent that only calls the Skill tool and returns
  the result unchanged; `bin/sources.py` checks the run folder, the head and `origin/HEAD`,
  turns the replies into `candidates.json` rows and writes `sources-status.txt` (one `ok` or
  `not run: <reason>` line per reviewer), which verify copies into the `sources:` line of
  `report.md`. Codex is 5a-2.
- 5a-2 (built, see `impl-notes-skills-5a2.md`): Codex is the third reviewer of
  `jreview-sources`, after the built-ins, run without a subagent by one Bash call of
  `bin/sources.py codex <run> [--deadline <d>]`: `codex exec review --base <merge base> -c
  sandbox_mode="read-only" -c approval_policy="never" --ephemeral --json` from the repository
  top, at most 300 s; its review text becomes `source: codex` rows (`[P0]`/`[P1]` high, `[P2]`
  medium, `[P3]` low); missing, not logged in, time limit, non-zero exit, interrupted or
  unparsable: `codex: not run: <reason>`. Sources can be switched off (user request): a
  `sources:` section in the settings file (`sources: {code-review: on, security-review: off,
  codex: on}`, default all on, read by `read_settings.py`) and `--skip <name>[,<name>]` on
  `jreview` (passed to `jreview-sources`) and `jreview-sources`; an off source is `<name>:
  skipped (off)`; an unknown name stops the review before anything starts.
- Tests: the fake `codex` from `tests/fake-codex`; a missing source; the `yellow` and `red`
  scratch branches.
  5b: `tests/run.sh jreview` checks the `grade:` line (green or not graded on `bug` and
  `clean`).
  5a-1: `tests/run.sh unit` runs `tests/test_sources.py`; `tests/run.sh sources` runs `/jreview
  main` once on `red`.
  5a-2: unit tests for the Codex parser and run (with the fake `codex`), the `sources:`
  settings and `--skip`; `tests/run.sh sources` runs `/jreview main --skip security-review`
  once on `red` with the fake `codex`.
- Usable after merge: risky changes get the extra reviewers.

### Step 6. Settings and re-review

Split into two pull requests: **6a** settings and the time limit (built, see
`impl-notes-skills-6a.md`), **6b** `--previous` (built, see `impl-notes-skills-6b.md`).

- 6a: read `roles.review` from the engines file (path given as input, as decided for jflow) and
  pass model and effort to the subagents; missing settings: ask, as the spec says. Built as
  `--settings <file>` on each skill (`jreview` passes it on), read by `bin/read_settings.py`;
  in a `claude -p` run there is no one to ask, so a missing or bad file stops before any
  subagent starts and says what is wrong.
- 6a: time limit of 600 s for the whole run. Built as `--deadline` from `jreview`: no new
  subagent after it; a running one is not stopped.
- 6b: `--previous <run folder>`: check each earlier finding (still present, resolved, not
  rechecked) and accept new findings only at `high`; at most 2 rounds. Built in
  `jreview-verify` (`--previous`, `recheck.md`, `bin/check_previous.py`); `jreview` passes it
  on; find and intent are unchanged.

### Step 7 (only if the evaluation set asks for it). Repro

- The verifier writes and runs a repro in a temporary worktree, and the merge-base check that
  drops pre-existing defects (with the T1 fix: compare the output, not only the exit code).

## Pull requests (decided 2026-12-06)

Steps 0 to 4 are delivered as four pull requests: PR 1 = steps 0 and 1, PR 2 = step 2,
PR 3 = step 3, PR 4 = step 4. Steps 5 to 7 are decided after PR 4 is in use.

## Tests per step

Every test can be run for one step alone, so a pull request runs only what it touches:

- `tests/run.sh unit` runs the fast tests (install, the checker); seconds, no model calls.
- `tests/run.sh find|verify|jreview|intent|settings|rereview|sources` runs the behaviour runs of that skill only (one
  scratch repository, two to three `claude -p` calls).
- `tests/run.sh` with no argument runs `unit` only. Behaviour runs are always named.

A pull request runs `unit` and its own skill's behaviour runs, not the earlier ones.

## How each step is run

- Implementation by one agent (Opus, medium), then one review by a fresh agent (Fable, high)
  with no summary from the implementer. A second review only when the first finds a High.
- The behaviour runs use `claude -p` in a scratch project, never the real `~/.claude`; the
  install on this Mac is done after the merge, after I read the dry run.
- Each pull request carries: what is usable now, the commands to install and call it, the test
  results, and what the next step adds.

## Done when (whole plan)

1. Steps 0 to 4 are merged and `/jreview` with intent and criteria gives `findings.json` (accepted by the checker) and `report.md` on a real branch of mine.
2. Each of `jreview-find`, `jreview-verify`, `jreview-intent` can be called alone and leaves a run folder another skill can continue.
3. No skill file is longer than about 80 lines, and none reads a file outside its own folder except the run folder and the repository under review. Exception, accepted in the 6b review (L13): `jreview-verify/SKILL.md` is 129 lines after steps 6a and 6b (settings, time limit, `--previous`; 139 before the trim, see `impl-notes-skills-trim.md`), and `jreview-intent/SKILL.md` 85; splitting the re-review part into a file read only with `--previous` is the way back if it grows further. The mechanical run-folder steps are scripts in each skill's own `bin/` (`start_run.py`, identical in find and intent; `check_run.py` in verify). Its `--previous` folder is read too (`findings.json`, `packet/meta.txt`, the first lines of `report.md`).
4. Steps 5 to 7 are each either merged or written down as not needed, with the reason.

## Not in this plan

- The repository restructure (feature folders, `install.sh` for all features, sync with A and
  C). It is paused; its branch, documents and the start of its implementation review are kept
  in `~/Documents/backup/restructure-20261206-1632/` and on the local branch `restructure-1`.
  When it resumes, these skills move to `skills/jreview-*/` as they are.
- Codex as the reviewer engine, the evaluation set, PR comments, CI.

## Open points

- Whether `jreview` (the one command) should come before `jreview-intent` (as above, so one
  call exists early) or after it.
- Whether step 5 is wanted at all before the evaluation set exists.
