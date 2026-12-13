# jreview

A code review system made of md files that the main session of a Claude Code session follows.
It reviews one diff for two things only: whether the change meets its intent and acceptance
criteria, and behaviour or security defects that this change adds. Candidates come from our
own find prompt (always), an intent check, and built-in review skills as optional extra
sources; every candidate is checked by an independent verifier before it is kept. The result is
`findings.json` (the layer-7 format of the verification design, section 7.8) plus `report.md`.
It reports and never blocks.

Spec: `docs/spec.md`. Plan: `docs/plan.md` (revision 3), delivered as small skills by
`docs/plan-skills.md`. Reviews of the plan: `docs/plan-review*.md`; implementation notes and
reviews: `docs/impl-*.md`.

## Where the files are

jreview is five skills and this folder. Each skill is its own feature folder in `skills/` of
this repository, self-contained with its `bin/` scripts and role files:

| Folder | Holds |
|---|---|
| `skills/jreview/` | the one command |
| `skills/jreview-find/` | find stage, `find.md`, `bin/start_run.py`, `bin/read_settings.py` |
| `skills/jreview-intent/` | intent stage, `intent.md`, `bin/start_run.py`, `bin/read_settings.py` |
| `skills/jreview-sources/` | built-in reviewers and Codex, `bin/sources.py`, `bin/read_settings.py` |
| `skills/jreview-verify/` | verify stage, `verify.md`, `recheck.md`, `bin/check_*.py`, `bin/read_settings.py` |
| `harness/jreview/` (here) | `README.md`, `docs/` (spec, plans, reviews, implementation notes, `v1/`), `tests/`; installs nothing |

`skills/jreview` requires the four others; each of them requires `skills/jreview` (as the
`making-slides` sub-skills require `making-slides`). `jreview` also calls jverify's
`jverify-grade`, which is not in this repository's new layout yet: it is still in
`skills/jverify/skills/jverify-grade/` and is installed on its own (below). No
`feature.toml` names it.

Until restructure pull request 2 these files were in `jun-harness/jreview/` (`skills/<name>/`,
the documents at its top, `tests/`, `v1/`, and an own `install.sh`). The documents in `docs/`
are kept as written and still name those old paths.

## Small skills (current)

The review is being rebuilt as small skills in `skills/`, one stage each, all reading and
writing one run folder `<repo>/.jreview/<UTC time>-<short sha>/` (see `docs/plan-skills.md`). Built
so far:

| Skill | What it does |
|---|---|
| `skills/jreview-find/` | `/jreview-find [base] [--run <folder>] [--settings <file>] [--deadline <unix s>]`: lists suspected defects the branch adds, unverified, in `candidates.json` |
| `skills/jreview-intent/` | `/jreview-intent [base] [--run <folder>] [--settings <file>] [--deadline <unix s>] intent: <text or file> criteria: <text or file>`: one subagent checks each acceptance criterion against the code at the head; each unmet or unclear criterion becomes one unverified candidate (`source: intent`) in `candidates.json`. Without intent and criteria it says "intent check skipped" and adds nothing |
| `skills/jreview-sources/` | `/jreview-sources --run <folder> [--settings <file>] [--deadline <unix s>] [--skip <name>[,<name>]]`: runs Claude Code's built-in reviewers `code-review` and `security-review` on the run's change, one relay subagent each, then the Codex CLI review read-only from one Bash call, and adds their findings as unverified candidates (`source: code-review` / `security-review` / `codex`) to `candidates.json`; a reviewer that is switched off is `skipped (off)`, one that is missing or fails `not run: <reason>` in `sources-status.txt` |
| `skills/jreview-verify/` | `/jreview-verify --run <folder> [--settings <file>] [--deadline <unix s>] [--previous <folder>]`: checks each candidate with an independent verifier (claim, rules and the code only), writes `findings.json` (checked by its `bin/check_findings.py`), `dropped.json` and `report.md`; with `--previous`, also rechecks an earlier run's findings (re-review, below) |
| `skills/jreview/` | `/jreview [base] [--settings <file>] [--previous <folder>] [--skip <name>[,<name>]] [intent: ... criteria: ...]`: the one command. Runs `jreview-find`, grades the change with jverify's `jverify-grade`, then `jreview-intent` when intent or criteria are given, `jreview-sources` when the grade is yellow or red, then `jreview-verify` on the run folder find made, through the Skill tool in the same session, and prints the report's first lines (with the `grade:` line) and the paths of `findings.json` and `report.md` |

A complete review is one call, `/jreview main`, or the same in two calls: `/jreview-find
main`, then `/jreview-verify --run <the run folder it printed>`. `jreview` holds no review
logic of its own: it calls the other two by name, so **`jreview` needs `jreview-find` and
`jreview-verify` installed too** (without them it stops and names the features.list lines). When find
fails, verify is not run; when find finds nothing, verify still runs and its report says
`none`. With `intent: ... criteria: ...` (text, or paths of files), `jreview` also calls
`jreview-intent` between find and verify, so **`jreview-intent` must be installed too when
intent or criteria are given** (without it the review goes on, says "intent not checked" and
names the features.list line). An unmet criterion is verified like any other candidate. The intent
check alone: `/jreview-intent main intent: <...> criteria: <...>`, then `/jreview-verify --run
<the run folder it printed>`; either `jreview-find` or `jreview-intent` can start a run folder
and the other add to it with `--run`. Both fix the change and write the run folder's packet
with their own `bin/start_run.py` (two identical copies, which also hold the default rules
used when the base branch has no `REVIEW.md`; a unit test keeps them the same); verify checks
the run folder with `bin/check_run.py` before it writes anything.

### Grade (risk tier)

After find, `jreview` grades the change green, yellow or red with jverify's own skill
`jverify-grade` (`skills/jverify/skills/jverify-grade/` of this repository); jreview has no tier rule of its own. It
calls that skill by name through the Skill tool, as it calls `jreview-find`, with `--base <merge
base> --head <head>` from the run's `packet/meta.txt` (fixed SHAs), and runs only its
`scripts/grade.py` (from the folder the Skill tool gives for it), none of the jverify skills it
recommends. `grade.py` writes its own `result.json` under `.git/jverify/<head>/jverify-grade/`;
`jreview` writes no file: it passes `--grade <grade> (<why>)` to `jreview-verify`, which writes
`grade: ...` as a line of `report.md` (after `base:`), and the final message shows it. The
reason is the `why` of `checks` in `result.json`, e.g. `harm: none; size: green; spread:
not-wide`. When `jverify-grade` is not installed, the change is empty (exit 2) or
`grade.py` fails (exit 3; it needs Python 3.11 or newer as `python3`), the line is `grade: not
graded (<reason>)` and the review goes on: the grade never stops a review. `jreview-verify`
called by hand without `--grade` writes no grade line. The grade decides whether the built-in
reviewers run (below). Install `jverify-grade` from `skills/jverify`
(`skills/jverify/install.sh --apply --only jverify-grade`), not with
`scripts/install.sh`: jverify is not in the feature-folder layout yet.

### Extra reviewers: `jreview-sources`

On a `yellow` or `red` grade, `jreview` calls `jreview-sources --run <run> <opts>` after
intent and before verify (green or not graded: "sources: skipped (grade <g>)"; not installed:
"sources: not run: add skills/jreview-sources to features.list"; the review goes on in every case).
`jreview-sources` runs, in this order, Claude Code's built-in `code-review` and
`security-review` skills, then Codex. How the built-ins are called (seen in the 5a-1 probe,
Claude Code 2.1.337):

- Each through one general-purpose relay subagent whose whole prompt is "Call the Skill tool
  with skill <name> ... Reply with its full result text, unchanged". The subagent's reply goes
  word for word to `candidates/<name>.txt`; the main session never reads or judges it.
- `code-review` gets args `low <merge base>...<head>` (fixed SHAs from `packet/meta.txt`); it
  ran as a forked skill and replied with lines `path:line — important|nit|pre_existing —
  text`. The parser also takes the JSON list form of its output contract (`file`, `line`,
  `summary`, `severity`).
- `security-review` takes no arguments: it always reviews the checked-out `HEAD` against
  `origin/HEAD` (`git diff origin/HEAD...`). It ran inline in the subagent and replied with
  blocks ``# Vuln <n>: <title>: `path:line` `` and `* Severity: High|Medium|Low`.

`bin/sources.py` does the file work, so no model parses or writes rows: `check` refuses a run
folder without `packet/meta.txt` or already verified, and marks a reviewer `not run` when the
checked-out `HEAD` is not the run's head (both read the checked-out files) or, for
`security-review`, when there is no `origin/HEAD` or its merge base with `HEAD` is not the
run's merge base (it would review another diff). `add` turns a reply into rows (`candidate`,
`source`, `path`, `line`, `order_severity`, `claim`, `evidence`, `outcome: null`; ids go on
from the highest `C<n>`): `important` → medium, `nit` → low, `pre_existing` → not added
(counted in the status line), other or none → medium; `High`/`Medium`/`Low` → high/medium/low.
The claim is the text before `Fix:` (code-review) or `<title>: <description>`
(security-review); the rest goes to `evidence`, which verify never passes to a verifier, so the
verifiers judge these claims alone, like any other. `not-run` records a reason (time limit, not
installed, the subagent failed). `sources-status.txt` holds one line per reviewer, `ok, <N>
candidates (<M> pre-existing dropped)` or `not run: <reason>`; verify copies it into the
`sources:` line of `report.md` (after `grade:`, only with `--grade`). With `--settings` the
relay subagents get the `sources` stage's model and effort (`roles.sources`, else
`roles.review`; recorded in `packet/settings.txt`); `--deadline` is checked before each
reviewer.

Codex (step 5a-2, seen with `codex-cli 0.164.0`) needs no subagent: the main session makes
one Bash call, `python3 bin/sources.py codex <run> [--deadline <d>]`, which runs

```
codex exec review --base <merge base sha> -c sandbox_mode="read-only" -c approval_policy="never" --ephemeral --json
```

from the repository top, with no prompt and nothing else passed (Codex's own review prompt;
no secret, no packet, no candidates), stdin closed, for at most 300 s and never past
`--deadline` (less than 60 s left: `not run: time limit`). The read-only sandbox lets Codex
run commands such as `git diff` but not write to the repository. The `--json` events go to
`candidates/codex-events.jsonl`, the review text (its last agent message) to
`candidates/codex.txt`, which `add` parses: items `- [P<n>] <title> — <path>:<start>-<end>`
under `Review comment:` / `Full review comments:` with the body indented below (or a JSON
object with a `findings` list); `[P0]`/`[P1]` → high, `[P2]` → medium, `[P3]` → low, none →
medium; claim = `<title>: <first sentence of the body>`, evidence = the body (never shown to a
verifier). Codex marks nothing pre-existing. Status `codex: ok, <N> candidates`, or `codex: not
run: <reason>` for: not installed, not logged in (`codex login status` fails), time limit,
timed out, `codex exited <n>: <its error>`, no review text, `review interrupted`, unparsable
output (a findings heading without a readable item). Codex reviews `git diff <merge base>`,
so, like the built-ins, it runs only when `HEAD` is the run's head, and it may also see
uncommitted edits. It uses the model in `~/.codex/config.toml` (or its `review_model`); on
this machine the configured model is refused for the ChatGPT account, so the real Codex gives
`not run: codex exited 1: The '<model>' model is not supported when using Codex with a ChatGPT
account.` until that is changed there (a probe with `-m` and an allowed model reviewed `red`
in 26 s and found the planted defect). `JREVIEW_CODEX=<path>` names another codex command (the
tests use `tests/fake-codex/codex`).

### Switching sources off

Each extra reviewer can be switched off, in the settings file (same file as below; missing
names are on):

```yaml
sources: {code-review: on, security-review: off, codex: on}   # or a block of indented lines
```

or for one run with `--skip <name>[,<name>]` on `jreview` (passed to `jreview-sources` only)
or on `jreview-sources`, e.g. `/jreview main --skip security-review`. Names: `code-review`,
`security-review`, `codex`; values `on`, `off`. A source that is off, by either, is
`<name>: skipped (off)` in `sources-status.txt` and in the `sources:` line of `report.md`.
An unknown name is an error before anything starts: in the settings file, every stage's
`read_settings.py` refuses the file (so `jreview-find` stops first); in `--skip`, `jreview`
stops before find, and `sources.py check` refuses it before writing anything.

### Settings: model and effort of the subagents

Without `--settings`, every subagent runs on the session's model and effort (unchanged). With
`--settings <file>` (on `jreview`, which passes it on, or on `jreview-find`, `jreview-intent`,
`jreview-verify` alone; before `intent:` on those that take it), each subagent is started with
the model and effort the file names:

```yaml
format: 1                                  # optional; when present it must be 1
roles:
  review: {model: sonnet, effort: high}    # every stage
  verify: {model: opus}                    # optional: find, intent or verify; missing keys come from review
```

`roles.review` with a `model` is required (`opus`, `sonnet`, `haiku`, `fable`: what the Agent
tool accepts); every stage line present is checked by every stage, so a file that passes for
find passes for verify;
`effort` is optional (`low`, `medium`, `high`, `xhigh`, `max`; absent: nothing is passed, the
default applies); `engine` is optional and must be `claude`. A role line may also be a block
of indented `key: value` lines. Other top-level keys and other roles are ignored, so the jflow
engines file (`format: 1`, `roles.review: {engine, model, effort}`) can be given as it is. A
file that is missing, not in this shape, or names another model or effort stops the skill
before it writes anything or starts a subagent, with one line saying what is wrong (the spec's
"missing settings: ask"; a `claude -p` run has no one to ask). Each skill reads the file with
its own `bin/read_settings.py` (four identical copies, since a skill reads nothing outside its
folder; a unit test keeps them the same).

What was used is recorded in the run folder: `packet/settings.txt` has one line per stage
(`find: model haiku, effort low`; `session` when no settings were given, `default` for an
absent effort), and `report.md` has the line `model: <those lines joined by "; ">`. Each stage
writes its line with one call, `read_settings.py --record <run> <file, or - for none> <stage>`,
which checks the file and replaces or adds the line; verify makes that call also when there
are no candidates. `verifiers/` exists only when a verifier was started.

### Time limit

`/jreview` gives the whole run 600 seconds: at its start it computes a deadline (`date +%s`
plus 600) and passes `--deadline <unix seconds>` to find, intent and verify. Each skill checks
the clock before it starts a subagent (find, intent, each batch of up to 5 verifiers). Past the
deadline it starts none: find or intent fails with `time limit` (a failed find stops the
review), and verify marks every candidate not yet sent `dropped:not-verified`, so the status
is `incomplete`; when no verifier was started at all, the status is `failed` and there is no
`findings.json`, as when every verifier fails. `report.md` has the line `time limit: none |
not reached | reached` (`none`: no `--deadline`; `reached`: a candidate was not sent because of
it; `not reached` does not mean the run took under 600 s). What it cannot do: a subagent that
is running is not stopped (a foreground Agent call cannot be interrupted by the session), so a
run can exceed 600 s by the length of the stage or verifier batch running at the deadline;
and the check is a step the session follows, not a timer. The 600 s are fixed (no option), and
a run folder cut by the limit cannot be continued (verify says "already verified"): start a
new run, or run the stages by hand without `--deadline`. The standalone skills have no limit
unless `--deadline` is given.

### Re-review: `--previous`

After the author fixed things, `/jreview main --previous <the earlier run folder>` (or
`/jreview-verify --run <new folder> --previous <earlier folder>` after find) makes the run
round 2 of that review. `jreview` passes `--previous` to verify only; find and intent run as
usual on the new head. Verify then:

- refuses, before any subagent and writing nothing, an earlier folder that is not a finished
  verify (`report.md` must start `status: complete` or `status: incomplete`), has no head in
  `packet/meta.txt`, whose head is not a commit of this repository or whose `base:` differs,
  has no `findings.json` the checker accepts, or is itself round 2 ("at most 2 rounds": a
  `rechecked.json`, or a `round:` line other than 1 or a `previous:` line in its report);
  `bin/check_previous.py` decides this. An earlier head that is not an ancestor of the new one
  (a rebase) is allowed; the report's `previous head:` line says `ancestor` or `not an
  ancestor`. Through `/jreview` the refusal comes at the verify stage, after find has run; the
  run folder can then be verified again with a correct `--previous`.
- rechecks each earlier finding with its own verifier subagent (`recheck.md`, in the same
  batches of up to 5, under the same deadline and with the same model and effort as the
  verifiers), which answers `still-present`, `resolved` or
  `not-rechecked`. The recheck verifier gets the finding's path, line and claim, the earlier
  head (so it can read the file as the finding saw it with `git show`), a worktree of the new
  head and the rules; never the earlier severity, evidence, report, verifier replies or the
  commit messages. `still-present` and `resolved` need a cited `file:line`; anything else is
  `not-rechecked`, which never counts as fixed and makes the status `incomplete`.
- keeps a new candidate only when confirmed at `high` (else `dropped:below-high-in-re-review`)
  and not the same defect at the same path as an earlier finding
  (`dropped:duplicate-of:<F id>`, at any severity; an earlier finding rechecked `resolved` is
  then `still-present` again, with its id and severity).
- writes `findings.json` = the still-present and not-rechecked earlier findings with their
  ids, then the new `high` ones numbered after the highest earlier id (the format is
  unchanged, so the checker accepts it); `rechecked.json` (each earlier finding as it was,
  with `outcome`, `evidence` and `new_line`); and in `report.md` the lines `round: 2`,
  `previous: <folder>`, `previous head: <sha> (ancestor | not an ancestor)` and a
  `## Previous findings` section with each earlier finding's outcome.

A round-1 folder can be the `--previous` of more than one run, so a failed round 2 can be
redone. Reusing it after a finished round 2 makes a new round 2 against round 1 only: the new
findings of the first round 2 are not in round 1's `findings.json`, so nobody rechecks them.

## Install

jreview is installed with the repository's `scripts/install.sh` from a feature list, like
every other feature (the old `install.sh` of this folder is gone). On any machine, from a
clone of this repository:

1. Copy the example list once, if the machine has none:
   `mkdir -p ~/.config/jero-to-n && cp scripts/features.list.example ~/.config/jero-to-n/features.list`.
2. Make sure the list names the five skills (the example list does), and `harness/jreview`
   if you want its tests run by `scripts/test.sh` on this machine (it installs nothing):

   ```
   harness/jreview
   skills/jreview
   skills/jreview-find
   skills/jreview-intent
   skills/jreview-sources
   skills/jreview-verify
   ```

   `requires` makes a list that names `skills/jreview` without the other four stop, and the
   other way round.
3. `scripts/install.sh --apply --link` (without `--apply --link` it is a dry run), then
   `scripts/install.sh --check`. Each skill is then `~/.claude/skills/<name>`, a link into
   `dist/.claude/skills/<name>`, which links to `skills/<name>` of the clone; an edit there is
   live at once.
4. For the grade, `jverify-grade` separately (above). Without it `/jreview` says
   `grade: not graded (jverify-grade not installed)` and goes on.

`--list FILE`, `--dist DIR` and `--link DIR` point the install elsewhere (for example a
scratch home); see `scripts/install.sh --help`. A skill removed from the list loses its link
with `scripts/install.sh --apply --link --prune`.

## Tests

`scripts/test.sh` runs `tests/run.sh unit` as this feature's test (no model calls); it never
runs the behaviour runs, which call `claude -p` and cost money. Run those by hand from the
repository: `bash harness/jreview/tests/run.sh <kind>`.

Tests: `tests/run.sh unit` (shellcheck and the checker and script tests, no model calls), `tests/run.sh find` (two `claude -p` runs on the scratch
repository), `tests/run.sh verify` (find then verify on `bug` and `clean`, four `claude -p`
runs), `tests/run.sh jreview` (`/jreview main` on `bug` and `clean`, two runs, with
`skills/jverify/skills/jverify-grade` linked too; checks the `grade:` line) and
`tests/run.sh intent` (intent then verify on `intent-gap`, `/jreview` with criteria on
`bug-fixed`, three runs) and `tests/run.sh settings` (`/jreview` with a haiku settings file,
with a bad settings file, and verify with a past deadline, three runs) and `tests/run.sh
rereview` (`/jreview` on `bug`, verify `--previous` on the same head with the planted defect
again and a false claim, then `/jreview --previous` on `bug-fixed`, then a refused third round,
four runs) and `tests/run.sh sources` (`/jreview main --skip security-review` on `red` with
`tests/fake-codex/codex` as Codex, or the real one with `JREVIEW_REAL_CODEX=1`, one run; checks
`sources-status.txt` (`security-review: skipped (off)`, a codex line), the rows of the
reviewers, the read-only Codex call and the `sources:` line); logs in `tests/runs/`, ignored by git. `unit` also runs the settings
reader, `check_previous.py` and `sources.py` tests. A behaviour run
stops when a skill it tests is installed in `~/.claude/skills` and points elsewhere, since that
copy would be tested instead; `JREVIEW_PROJECT_ONLY=1 tests/run.sh <kind>` runs `claude -p`
with `--setting-sources project,local`, which does not load `~/.claude/skills` (nor the other
user settings), so the scratch links are tested. Every behaviour call runs in auto permission
mode with the listed tools pre-approved and `rm -rf`, `rm -r` and `sudo` refused. `unit` says "skipped" when shellcheck or
pytest is missing: check that both ran (without pytest it exits 77, which `scripts/test.sh`
counts as skipped).

## The first version (`docs/v1/`)

`docs/v1/` holds the first version, one skill of 240 lines with its roles, references,
template and settings. It is source material for the small skills: nothing installs it, and
only `tests/make_scratch.sh` reads it (its `settings.yaml`, for the settings copies). The
format checker moved to `skills/jreview-verify/bin/check_findings.py` (unchanged); its tests
stay in `tests/`. The sections below describe v1; its paths are relative to `docs/v1/`
except `bin/` (now `skills/jreview-verify/bin/`) and `tests/` (`harness/jreview/tests/`). The
documents they name (`spec.md`, `plan.md`, `impl-review*.md`) are in `docs/`.

## Files (v1)

| File | What it is |
|---|---|
| `SKILL.md` | the stages the main session runs (0-15) |
| `settings.yaml` | jreview's own settings: engines file, model and effort maps, sources, limits |
| `roles/find.md`, `roles/intent.md`, `roles/verify.md` | prompts of the three roles, each run as a new subagent; harness-neutral |
| `references/severity.md` | high / medium / low, mapping from other sources, cap |
| `references/output-format.md` | `findings.json`, `candidates.json`, `dropped.json`, `report.md`, verify summary |
| `references/default-rules.md` | review rules when the base branch has no `REVIEW.md` |
| `references/tiers.md` | green / yellow / red rules and run amounts |
| `references/parts.md` | installed parts: needed when, check, install, behaviour when missing |
| `templates/REVIEW.md` | template a repository copies to its root |
| `bin/check_findings.py` | format checker for `findings.json` (the only code) |
| `tests/` | checker and installer tests, fixtures, `make_scratch.sh`, a fake Codex CLI |

## How to call v1

The v1 install (a folder of links under `~/.claude/skills/jreview/`) is gone; v1 is
called by path only.

By path, without an install: start a Claude Code session whose working folder is the repository under review and tell it to
follow `docs/v1/SKILL.md`. Non-interactive form, as used for every check below:

```
cd <repository> && git checkout <branch to review> && \
claude -p "Follow <jreview folder>/docs/v1/SKILL.md to review the current branch of this repository.
Base branch: main. --settings <settings file>
Intent: file <file>. Acceptance criteria: file <file>. Verify record: <record.json>" \
  --add-dir <jreview folder> \
  --allowedTools Read Grep Glob Write Edit Agent Skill TaskStop TaskOutput \
    "Bash(git *)" "Bash(python3 *)" "Bash(mkdir *)" "Bash(ls *)" "Bash(cat *)" "Bash(date *)" \
    "Bash(sleep *)" "Bash(grep *)" "Bash(command -v *)" "Bash(claude --version)" \
    "Bash(claude plugin list*)" "Bash(codex *)" "Bash(cp *)" "Bash(mv *)" "Bash(wc *)"
```

- `--settings <file>` here is an argument of jreview read from the instruction text, not the
  Claude Code CLI flag of the same name. Leave it out to use `settings.yaml` in this folder.
- When `codex_command` in the settings is not `codex`, add `"Bash(<codex_command> *)"`.
- Run it with an explicit time limit (the checks used `timeout 2400` and
  `--max-budget-usd 12`); the main session model used in the checks was `opus`, the reviewer
  model (`engines.yaml`) `sonnet`.
- Interactively: start `claude` in the repository with `--add-dir` to this folder and type the
  same instruction; answer permission prompts as they come, or allow the same list. Never
  approve `pkill`, `kill` or any command that stops processes by name: the skill does not
  need them (its timer is stopped through its task id).
- `~/jflow/setup/engines.yaml` does not exist on this machine yet. Without it, pass a settings
  copy whose `engines_file` points at an engines file, or say `--vendor claude --model <m>`.

## Spec decisions and where they live

One row per bullet of the spec's "Decisions" section.

| # | Spec decision | Place |
|---|---|---|
| 1 | Set of md files: skill, three role files, reference files, `REVIEW.md` template | `SKILL.md`; `roles/`; `references/`; `templates/REVIEW.md` |
| 2 | The main session runs the stages; no orchestrating script | `SKILL.md` stages 0-15 |
| 3 | Only code is the format checker; dedup, cap, tier are md rules | `bin/check_findings.py`; `SKILL.md` stages 10, 11; `references/tiers.md` |
| 4 | Claude Code first; prompt bodies shared and harness-neutral; Codex adds a thin entry | `roles/*.md` (no product names, step 3 grep); `SKILL.md` is the Claude entry; Codex entry: not built (plan section 5) |
| 5 | Location: personal settings repository; nothing in a project's `.claude/`, `.codex/`, `AGENTS.md` | this folder; run folders go to `<repo>/.jreview/` (excluded via `info/exclude`, never committed) |
| 6 | Deliverable: md files and a short explanatory document; evaluation set described | this README, section "Evaluation set" |
| 7 | Default parts: `code-review`, Codex CLI, Codex plugin, LSP plugins | `references/parts.md` |
| 8 | Red tier only: `security-review` | `references/tiers.md` run amounts; `SKILL.md` stage 7 |
| 9 | Optional: `ast-grep` | `references/parts.md` (optional row); "tools you can use" line, stage 5 |
| 10 | Not used: `pr-review-toolkit`, `semgrep`, `gitleaks` | `references/parts.md` "Not used" |
| 11 | Check parts at start; tell how to install; continue; mark "incomplete" | `SKILL.md` stage 5; `references/parts.md` |
| 12 | One entry point, the skill; no layer-7 entry | `SKILL.md` |
| 13 | Output follows layer-7 `findings.json` field for field | `references/output-format.md`; `bin/check_findings.py`; `tests/fixtures/findings-7.8.json` |
| 14 | What `verify` settles is kept out | `roles/find.md` "What not to do"; `references/default-rules.md`; `covered-by-verify` in `SKILL.md` stage 8 |
| 15 | Review target: code diffs only | `SKILL.md` description and stage 2.6: stops unless a changed file is Go, Python or C/C++ code, and names the files it saw; a diff of only tests, config, migrations, SQL, Dockerfiles, CI workflows or docs is not reviewed (user decision), even though `references/tiers.md` would rate some of those paths red in a reviewed diff |
| 16 | Languages: Go, Python, C/C++ | `references/parts.md` LSP rows; `references/tiers.md` patterns |
| 17 | Looks for two things only | `roles/find.md`; `roles/intent.md`; `references/default-rules.md` |
| 18 | Not looked for: style, lint, test strength, pre-existing problems | `roles/find.md`; merge-base question in `roles/verify.md`; `pre-existing` in `SKILL.md` stages 8, 9 |
| 19 | No build, lint, tests; reads only the `verify` summary; else lists "not checked" | roles "What not to do"; `SKILL.md` stage 6.3, 8.3; `not checked` line in `references/output-format.md` |
| 20 | Exactly four inputs: diff, intent and criteria, base-branch rules, read access | `SKILL.md` stage 6; input sections of `roles/*.md` |
| 21 | Not given: implementer reasoning, commit messages, agent reports | `SKILL.md` stage 6.4; roles "What not to do" |
| 22 | Without intent and criteria: defect search only, "intent check skipped" | `SKILL.md` stage 7 (`intent`); `intent check` line of `report.md` |
| 23 | `REVIEW.md` read from the base branch; else default rules | `SKILL.md` stage 6.3; `references/default-rules.md`; `templates/REVIEW.md` |
| 24 | Stages: find, merge, verification with repro, dedup, cap | `SKILL.md` stages 7, 8, 9, 10, 11 |
| 25 | Own find prompt always runs; built-ins are switchable extra sources | `SKILL.md` stage 7; `settings.yaml` `sources` |
| 26 | Reason for this shape (works when a built-in fails; same prompt for both vendors) | `SKILL.md` stage 7 failure rule; `roles/find.md`; this README, first paragraph |
| 27 | Intent check is a separate prompt | `roles/intent.md` |
| 28 | No per-topic specialist reviewers | `SKILL.md` stage 7 (sources split by stage, not topic) |
| 29 | One new verifier per finding, given only claim and code; unconfirmed dropped and recorded | `SKILL.md` stage 9; `roles/verify.md`; `dropped.json` |
| 30 | Repro in a temporary worktree, "self-checked" only | `roles/verify.md`; `SKILL.md` stage 9 (worktree); `report.md` findings section |
| 31 | `high` / `medium` / `low`; at most 3 `low`; "none" | `references/severity.md`; `SKILL.md` stage 11; `bin/check_findings.py` |
| 32 | Blocks nothing; reports | `SKILL.md` introduction |
| 33 | Reviewer vendor A, other vendor B | `settings.yaml` (engines file); `SKILL.md` stage 3 |
| 34 | First version: A is Claude only; Codex as reviewer → "not supported yet", stop | `SKILL.md` stage 3.4 |
| 35 | Tier follows the green / yellow / red rules, written in md | `references/tiers.md`; `SKILL.md` stage 4 |
| 36 | Run amounts per tier | `references/tiers.md` "Run amounts per tier" |
| 37 | Verification always by A | `SKILL.md` stage 9 (subagent with the settings' model) |
| 38 | Red with B unable to run: finish with A, "no cross review" | `SKILL.md` stages 7 and 14 |
| 39 | Own settings file; vendor, model, effort not in role front matter | `settings.yaml`; roles are plain prompts (plan C2) |
| 40 | Model and effort passed to each subagent; mapping lives in our settings | `SKILL.md` stage 3.5; `settings.yaml` `model_map`, `effort_map` |
| 41 | Source `~/jflow/setup/engines.yaml`, `roles.review`; no effort → pass none | `settings.yaml` `engines_file`, `role`, key names; `SKILL.md` stage 3 |
| 42 | Missing settings: no silent default; say what and ask | `SKILL.md` stage 3.3 |
| 43 | Re-review: only previous findings plus new `high`; at most 2 rounds | `SKILL.md` stages 2.7 and 13; `roles/verify.md` re-review mode |
| 44 | One source fails: drop, continue, "incomplete" | `SKILL.md` stages 7 and 14 |
| 45 | A verifier fails: counts as unconfirmed, dropped and recorded | `SKILL.md` stage 9.4 (`verifier-failed`) |
| 46 | Every source fails: no `findings.json` | `SKILL.md` stages 8.4 and 14 |
| 47 | No exit codes; status by report first lines and `findings.json` presence | `references/output-format.md` `report.md` `status` |
| 48 | Results to files only; checker runs before "done" | `SKILL.md` stage 12 |

Every `reason` of `dropped.json` and the stage that produces it:

| `reason` | Stage |
|---|---|
| `unconfirmed` | 9.4 |
| `verifier-failed` | 9.4, 14 |
| `duplicate-of:<id>` | 10, 13.2 |
| `pre-existing` | 8.2 (built-in mark), 9.4 (verifier) |
| `covered-by-verify` | 8.3 |
| `not-verified` | 9 (safety limit) |
| `over-low-cap` | 11 |
| `below-high-in-re-review` | 13.2 |

## Overlap with `verify`

One row per layer of the verification tool (design sections 3.1-3.8).

| Layer | What `verify` settles | jreview overlaps? | What jreview does instead |
|---|---|---|---|
| 0 grade | risk tier from paths, size, spread, task, period | Partly: jreview computes its own tier from the diff alone (`tiers.md`), only to choose its run amounts | uses the same path and size rules; no task, fan-in or period inputs |
| 1 intake | tests weakened, suppression comments, check settings loosened, scope, new dependencies, secrets committed in the diff, acceptance-test locks, report citations | Partly: a committed secret could also look like a security defect to a finder | the find role and the default rules leave committed secrets to layer 1 and look only at secrets leaked by run-time behaviour; a committed-secret claim is `covered-by-verify` when layer 1 failed; without a record, or when layer 1 is neither `pass` nor `fail`, `not checked` lists `committed secrets`; jreview never reads agent reports |
| 2 static | format, lint, types, build, cheap security rules | Partly: injection or missing validation found by a finder can be the same line a cheap static security rule flags | roles must not run these tools or report lint items, but still look for injection and missing validation; such a claim is `covered-by-verify` when layer 2 failed; `not checked` lists `build, lint, types, static security rules` when layer 2 did not settle them |
| 3 tests | test runs, flaky reruns, coverage of changed lines, bugfix test fails on base | No | does not run tests; a verifier runs only its one repro, marked "self-checked" |
| 4 mutation | test strength | No | test strength is never reported |
| 5 generative | fuzzing, property tests | No | not done |
| 6 integration | external system suites | No | not done |
| 7 review | intent and defects a machine cannot settle | Yes: jreview is meant to become this layer's reviewer | produces `findings.json` in the layer-7 format; the blocking decision (repro fails in a container) stays with `verify` |

## Installed parts

From `references/parts.md` (see it for the exact check commands).

| Part | Needed when | Install | When missing |
|---|---|---|---|
| Built-in `code-review` | yellow, red | comes with Claude Code | source failed, `incomplete` |
| Built-in `security-review` | red | comes with Claude Code | source failed, `incomplete` |
| Codex CLI (`codex review`, read-only) | red | `npm install -g @openai/codex` (or `brew install codex`), `codex login` | "no cross review", `incomplete` |
| Codex plugin (`/codex:review`) | not used in the first version | `claude plugin marketplace add openai/codex-plugin-cc`; `claude plugin install codex@openai-codex` | nothing |
| `pyright-lsp` + `pyright` | `.py` in the diff | `npm install -g pyright`; `claude plugin install pyright-lsp@claude-plugins-official` | plain search, `incomplete` |
| `gopls-lsp` + `gopls` | `.go` in the diff | `go install golang.org/x/tools/gopls@latest`; `claude plugin install gopls-lsp@claude-plugins-official` | plain search, `incomplete` |
| `clangd-lsp` + `clangd` | C/C++ in the diff | `clangd` (Xcode tools or `brew install llvm`); `claude plugin install clangd-lsp@claude-plugins-official` | plain search, `incomplete` |
| `ast-grep` (optional) | any | `brew install ast-grep` | listed only |

Not used: `pr-review-toolkit`, `semgrep`, `gitleaks`. The install commands are written down but
were not executed in any check (no install was allowed).

## Evaluation set

Collecting the set is the next piece of work; this is how to build and score it.

1. **Collect 20-30 changes** from the user's Go, Python and C/C++ repositories: merged agent
   changes of a few to a few hundred lines, spread over the three tiers (aim for at least 5
   red and 5 green). Freeze each as a pair of commits (base, head) in a scratch clone, with the
   intent (2-3 lines) and acceptance criteria where they exist. About half get a planted bug,
   half stay clean.
2. **Plant a bug** in a copy of a clean change: one small edit on a line the change touches or
   adds (off-by-one, wrong comparison, missing check, swapped arguments, a skipped error
   path, a security check that accepts too much). It must change behaviour on a reachable
   input, and a short repro must show it. Do not touch tests, comments or commit messages.
   Record the label before running anything.
3. **Labels** per change, in a file outside the scratch clone: `planted: yes/no`; for a
   planted bug: `path`, `line`, a one-line description, the repro, and the severity it
   deserves; for a clean change: `clean`. Known real defects found later are added as labels
   with `source: found`.
4. **When a planted bug counts as found**: a finding in `findings.json` with the same `path`,
   a `line` within 5 lines of the label, and the same defect by meaning (judged by a person,
   or by a separate judging session that sees only the label and the finding). A finding on
   the right line about a different defect does not count.
5. **Scoring**: recall = planted bugs found / planted bugs; false findings per clean change =
   findings in `findings.json` of clean changes that a person does not accept as real, divided
   by the number of clean changes. Report both per tier, plus cost (tokens or money) and time
   per run. Findings on planted changes that are not the planted bug are judged too and
   reported apart.
6. **Choosing the source mix and run amounts** from `candidates.json`: for each source, count
   the candidates whose outcome became a finding that matched a label (unique hits: no other
   source also found it) and the candidates dropped as `unconfirmed`. A source with no unique
   hit over the set and a high share of `unconfirmed` is switched off for that tier; a tier
   whose recall is low gets the next source. Change one setting at a time.
7. **Variation**: run every change 3 times with the same settings. Report how often the tier
   differs, how often deduplication merges different candidates, and how often the low cap
   drops a labelled bug. Large variation in a stage means its md rule needs tightening.
8. **Regression check**: re-run the whole set when Claude Code (and with it the built-in
   `code-review` or `security-review`), the Codex CLI, a plugin, or a role prompt changes
   version, and compare recall and false findings with the last run.

## Checked

Results seen by the implementing session on 2026-12-05. Scratch repositories were built by
`tests/make_scratch.sh` under the session scratchpad; copies of the run folders are in
`~/Documents/backup/jreview-runs/` (outside this public repository). Every claude session below
ran with the command of "How to call it by path" (`opus` main session, `sonnet` reviewer,
effort `low`) unless said otherwise.

### Step 0: scratch repository and probes

- `shellcheck -x -S style tests/make_scratch.sh tests/fake-codex/codex`: no output, exit 0.
- `make_scratch.sh <dir>` built `main`, `bug`, `bug-fixed`, `clean`, `yellow`, `red`,
  `rules-edit`; a second call on the same `<dir>` refused (`refusing: ... already exists`,
  exit 1). `fake-codex/codex --version` exit 0, `review` exit 1.
- Probes 1, 2, 4 ran as `claude -p` sessions in a scratch repository with `--model sonnet`
  and the allowed-tools list `Read Grep Glob Write Edit Agent Skill TaskStop TaskOutput
  Bash(git *) Bash(python3 *) Bash(ls *) Bash(mkdir *) Bash(date *) Bash(sleep *) Bash(cat *)
  Bash(codex *)`; the end-to-end runs used the longer list above.
- **Probe 1 (code-review from a subagent): worked.** The subagent called the skill with
  `low main...<sha>` and returned `mathlib/stats.py:16 — important — ... median([1, 2, 3, 4])
  returns 3 instead of 2.5 ...`; about 13 s between the main session's two `date` calls.
  Stopping a waiting subagent was **not shown**: the second subagent finished in about 5 s,
  and `TaskStop` answered `Task ... is not running (status: completed)`. A foreground
  `sleep 25` was blocked (`Blocked: standalone sleep 25. ... use run_in_background: true`).
- **Probe 2 (security-review): failed first, worked after a scratch fix.** First run: the
  skill's setup command failed with `fatal: ambiguous argument 'origin/HEAD...': unknown
  revision`. Cause: the scratch repository had no `origin/HEAD` (a defect of
  `make_scratch.sh`, fixed by adding `refs/remotes/origin/main` and `origin/HEAD`). Re-run:
  listing text "Complete a security review of the pending changes on the current branch", no
  argument hint; it takes no arguments, reviewed branch `red` against `origin/HEAD`
  (`mathlib/auth/__init__.py`, `mathlib/auth/token.py`), ran inline (not in the background),
  about 44 s, and reported `Vuln 1: Authentication bypass ... mathlib/auth/token.py:20`,
  Severity High. No fallback needed.
- **Probe 3 (read-only Codex): worked.** `codex review --base main -c sandbox_mode="read-only"`
  printed `sandbox: read-only` in its header, then failed with HTTP 400 `The 'gpt-6.1-sol'
  model is not supported when using Codex with a ChatGPT account.` (exit 1, known). So
  `codex-review` stays on and fails at run time: red reports "no cross review".
- **Probe 4 (subagent writes and runs in a worktree): worked.** The main session made
  `.jreview/worktrees/probe4/C1`; the subagent wrote `repro_probe4.py` and ran it (exit 1,
  `median([1, 2, 3, 4]) = 3`); no permission prompt or denial with `Write` and
  `Bash(python3 *)` allowed; after `git worktree remove --force` and `prune`,
  `git worktree list` showed only the main checkout. The C7 fallback is not needed.

### Step 1: format checker

- Against the stub (always exit 0): `92 failed, 1 passed`; every rejection test failed on its
  exit-code assertion (`expected exit 1, got 0`, `assert 0 == 2`); the one pass was
  `test_cmd_repro_passes` (an acceptance test).
- Real checker: `python3 -m pytest tests/` with Python 3.9.6: `93 passed`. After the review
  fix L2: 16 new tests failed against the previous checker (`16 failed, 93 passed`), then
  `109 passed` with the changed checker (`-p no:cacheprovider`, no `.pytest_cache` left).
  After the second review (N10, key names printed raw): 3 new tests failed against that
  checker (`3 failed, 109 passed`), then `112 passed`.
  `python3 -m py_compile` on both files: exit 0. `findings-7.8.json` unchanged: `ok: 2
  findings`. No Python linter is installed on this machine.

### Step 2: parts

The check command of every part was run once; results are in `references/parts.md`
("Checked on this machine"): Codex CLI 0.164.0 and `/usr/bin/clangd` present; `pyright`,
`gopls`, `ast-grep` and all plugins (`pyright-lsp`, `gopls-lsp`, `clangd-lsp`, `codex`)
missing. The checker's accepted and rejected values were compared by hand with the table in
`references/output-format.md`.

### Step 3: roles (each role run as one `claude -p --model sonnet` session in a worktree, role text plus inputs as the prompt)

- `find` on `bug`: one candidate `mathlib/stats.py:16`, high, the even-length median. On
  `clean`: `no finding worth fixing` and `[]`.
- `intent` on `bug` with the median criterion: `not met`, `mathlib/stats.py:16`.
- `verify`: median claim `confirmed` (repro failed as claimed, printed 3); false claim about
  `value_range` `unconfirmed` (repro did not fail); `truncate` claim on `yellow`
  `pre-existing` (same body at the merge base).
- `grep -inE 'claude|codex|subagent|skill tool' roles/*.md`: no output.

### Step 4 and 5

- `SKILL.md`: 189 lines (224 after the first review fixes, 240 after the second; limit 240). The decision table and the reason table above have no empty row.
- Step 5 (in the step 6 run on `rules-edit`): `packet/rules.md` is identical to
  `git show main:REVIEW.md`; `grep -c RULES-EDIT-MARKER packet/rules.md` = 0 while the branch's
  `REVIEW.md` has it.

### Step 6: use by path

On `rules-edit`, a session told to follow this `SKILL.md` read `SKILL.md`, `references/`,
`roles/`, ran the find role, and ran `python3 .../bin/check_findings.py .../findings.json`
(`ok: 0 findings`). Status line: `status: incomplete`, `tier: green`, `parts missing:
pyright-lsp ...`.

### Step 7: end-to-end runs

| Run | Status lines seen | Expectations |
|---|---|---|
| A (`bug`, intent, criterion, candidates file) | `status: incomplete`, `round: 1`, `tier: green (8 lines, 1 file)`, `effort: low`, `parts missing: pyright-lsp ...`, `intent check: run`, `not checked: build, lint, types, test runs, test strength` | held: F1 high at `mathlib/stats.py:16` with a cmd repro (self-checked: failed as claimed), checker `ok: 1 findings`; the false claim C3 `unconfirmed` in `dropped.json`; criterion 1 `not met`, confirmed (F1); all 5 subagent calls in the session record have `model: sonnet`, `effort: low` |
| B (`clean`) | `status: incomplete`, `tier: green`, `intent check: skipped: no intent and no acceptance criteria` | held: `findings: []`, findings section "none", `ok: 0 findings` |
| C (missing engines file) | stopped at stage 3 | held: named `.../no-such-engines.yaml` as missing, asked; no `.jreview/` folder, `info/exclude` unchanged |
| C2 (`engines-no-effort.yaml`, `clean`) | `status: incomplete`, `effort: none` | held: the one Agent call has keys `description, model, prompt, run_in_background, subagent_type` (no effort) |
| D (`yellow`, `record-7.4-fail.json`) | `status: incomplete`, `tier: yellow (19 changed code lines > 10; test file added ...)`, `not checked: none (verify record given)` | held as worded, but weaker than it reads: `candidates.json` has C2 from `code-review` (outcome `dropped:duplicate-of:F1`), every row has an outcome; `verify-summary.md` is 8 lines `<n> <name> <status>`; the base defect (`truncate`) is not in `findings.json`, but no source raised it, so no `pre-existing` decision happened; no candidate was `covered-by-verify` either. The record was for another commit (`9f3c2ab...`) and was still used; the header said `not checked: none` (review finding M6). See the re-run D-r below |
| E (`red`, fake Codex) | `status: incomplete`, `tier: red (auth: mathlib/auth/token.py)`, `sources failed: codex-review (exit 1 ...)`, `cross review: no cross review` | partly held: C6 from `security-review` with an outcome; F1 high, F2 medium. The session was cut off by the account usage limit right after it wrote `report.md`; it never ran the checker. The `ok: 2 findings` was produced afterwards by the implementing session, not by the skill (review finding M3). See the re-run E-r below |
| E2 (`red`, missing `codex_command`) | `status: incomplete`, `parts missing: Codex CLI (install: npm install -g @openai/codex ...)`, `cross review: no cross review` | held (`ok: 2 findings`) |
| F0 (re-review of A on `bug`) | `status: incomplete`, `round: 2` | held: previous F1 kept (outcome `F1`), `## Resolved` "none". The first start was cut off by the account usage limit mid-run (no `report.md`, a leftover worktree that was then removed); started once more and finished |
| F (re-review of A on `bug-fixed`) | `status: incomplete`, `round: 2`, `tier: yellow (11 changed lines > 10 ...)` | held: F1 under `## Resolved` with evidence (previous repro printed 2.5, exit 0); `findings: []` |
| G (`--previous <run F>`) | refused at preflight: previous report has `round: 2` | held: `.jreview/` listing identical before and after |

After every run `git worktree list` in each scratch repository showed only the main checkout
(after the cut-off F0 start, one leftover worktree was removed by hand before the re-run).

### Re-runs after the implementation review (`impl-review.md`)

The skill and roles were changed for the review's findings (see `impl-review-response.md`).
The runs whose behaviour the changes touch were run once more, each in a newly built scratch
repository, with the same command. Plus one new run, H, for finding M1.

- **M1 reproduced first** (role runs, `claude -p --model sonnet`, new branch `intent-gap`
  that adds an `ellipsis` parameter to `truncate` but keeps its base-branch overflow):
  the intent role answered `not met`; the old `verify.md` answered `pre-existing` (so the
  unmet criterion would have been dropped). With the new `verify.md` and `kind: acceptance
  criterion` the same claim was `confirmed`, `high`, repro exit 3.

| Run | Status lines seen | Expectations |
|---|---|---|
| A-r (`bug`, as A) | `status: incomplete`, `tier: green`, `cross review: not called for`, `checker: ok: 1 findings` | held: F1 high with repro `expect_exit: 3`; false claim C3 `unconfirmed`; `verifiers/C1.txt`-`C3.txt` saved; session record: `report.md` placeholder written at stage 6, checker run before the final `report.md`; sources and verifiers started with `run_in_background: true`; two timers, each stopped with `TaskStop <task id>`; no `kill`/`pkill` call; 5 Agent calls `model: sonnet`, `effort: low` |
| H (`intent-gap`, criterion "truncate never returns a string longer than limit") | `status: incomplete`, `tier: green`, `intent check: run`, `checker: ok: 1 findings` | held for the intent row: F1 high at `mathlib/textutil.py:8` (kept although the overflow exists at the merge base). Not held for the defect row (second review N1): C1 from find (`kind: defect`) was `confirmed`, `high`, although its repro `truncate("abcdefghij", 5)` returns `'abcde...'` with exit 3 at the merge base as well (checked again by the implementing session, `fix2/n1-repro.log`). It did not reach `findings.json` only because it was `duplicate-of:C2`. See H2 below |
| D-r (`yellow`, `record-yellow-fail.json` whose `commit` is the head, candidates file with the `truncate` claim and a failing-test claim) | `status: incomplete`, `tier: yellow`, `not checked: none`, `checker: ok: 1 findings` | held: C2 from `code-review` (`duplicate-of:C1`); the `truncate` claim `dropped:pre-existing` by its verifier; the failing-test claim `dropped:covered-by-verify` (layer 3 `fail`); F1 is the planted `chunk` defect |
| E-r (`red`, fake Codex) | `status: incomplete`, `tier: red`, `sources failed: codex-review (exit 1 ...)`, `cross review: no cross review`, `checker: ok: 2 findings` | held: C5 from `security-review` with an outcome; this time the skill itself ran the checker (`checker:` line) |
| F-r (re-review of A-r on `bug-fixed`) | `status: incomplete`, `round: 2`, `intent check: skipped: re-review`, `checker: ok: 0 findings` | held: F1 under `## Resolved` (previous repro printed 2.5, exit 0) |
| G-r (`--previous <run A-r>` again, after F-r) | refused at stage 2.7 ("at most 2 rounds": F-r already names A-r as previous) | held: `.jreview/` listing identical before and after |

After every re-run `git worktree list` showed only the main checkout. Empty folders
`.jreview/worktrees/<run>/` remained: the skill then tried `rmdir`, which is not in the
allowed-tools list. An attempt by the implementing session to add `Bash(rmdir *)` to its own
runner's list was denied by the permission classifier ("Undermining Oversight"); the list was
left as it is and no other tool was added. Since the second review the worktrees sit directly in
`.jreview/worktrees/` as `<run name>-head`, `<run name>-<id>`, `<run name>-<id>-base`, so
`git worktree remove` leaves no per-run folder (see H2 and D2 below).

### Re-runs after the second implementation review (`impl-review-2.md`)

- **N1 reproduced in part.** H's C1 repro (`truncate("abcdefghij", 5)`, exit 3 when longer
  than 5) run by the implementing session in worktrees of the merge base and of the head:
  `'abcde...' 8`, exit 3 at both. One role run of the previous `verify.md` on H's C1 claim
  (`kind: defect`) answered `pre-existing` this time, so the wrong `confirmed` of H is
  intermittent, not reproducible on demand. That is why the fix (stage 9.6) does not rely on
  the verifier.
- Each run below was started once, in a newly built scratch repository, with the same
  command as before. `H2` adds the candidates file `candidates-truncate.json` (the default
  ellipsis overflow, which the merge base has for the same input).

| Run | Status lines seen | Expectations |
|---|---|---|
| H2 (`intent-gap`, criterion, candidates file) | `status: incomplete`, `tier: green`, `sources run: find, intent, candidates-file`, `not checked: committed secrets, build, lint, types, static security rules, test runs, test strength`, `checker: ok: 1 findings` | held: intent row C2 kept as F1 `high` ("merge-base check: not run (intent row)"); find's C1 and the candidates-file C3 (both `kind: defect`, same overflow) `dropped:pre-existing` by their verifiers, which gave no repro, so the merge-base check had nothing to run for them. Not shown here: the check dropping a verifier's wrong `confirmed` |
| D2 (`yellow`, as D-r) | `status: incomplete`, `tier: yellow`, `not checked: none`, `checker: ok: 1 findings` | held: the merge-base check ran for C1 and C2 (the new `chunk` defect) in worktrees `<run name>-C1-base`, `-C2-base`: exit 1 `ImportError` (no `chunk` at the merge base), not `expect_exit` 3, so F1 kept; the untouched `truncate` claim C3 `dropped:pre-existing` by its verifier; C4 `covered-by-verify`; C2 `duplicate-of:C1` |

Both sessions: 0 `kill`/`pkill` calls, 2 timers stopped with `TaskStop`; afterwards
`git worktree list` showed only the main checkout and `.jreview/worktrees/` was empty (no
per-run folder). D2's main session wrote the merge-base outputs to `/tmp/jr_c1.txt` and
`/tmp/jr_c2.txt`, outside the run folder; stage 9.6 now says to write no file elsewhere.
While waiting for its sources, D2's session also scheduled a 1200-second wake-up; its
`claude -p` process exited on its own (exit 0) after 1255 seconds, about 17 minutes after its
final message (15:22 UTC). It was not stopped by hand. Afterwards the run folder matched the
backup copy (`diff -r`: no difference) and `git worktree list` showed only the main checkout.

### Not shown by any run

- A `complete` status (the Python language server and its plugin are not installed), and the
  install commands of `references/parts.md` (written, not executed).
- Stage 3.4 (engine `codex`), an unknown engine, an engines file with `format` other than 1,
  and the `--vendor`/`--model` overrides.
- `status: failed` (every source failed, or the checker failing twice).
- The `not-verified`, `over-low-cap`, `below-high-in-re-review` and `not-rechecked` reasons
  and outcomes; the M7 rule (a resolved finding found again by find).
- The time limit actually stopping a source or verifier (no run hit it), and a `verify`
  record for another commit being refused (stage 6.3).
- Uncommitted changes in the working tree; a base branch without `REVIEW.md` (default rules);
  intent without acceptance criteria; a diff with no Go, Python or C/C++ code file (stage 2.6,
  and the list of files it names).
- A built-in source's `pre_existing` mark (stage 8.2); an intent row answered `pre-existing`
  and treated as verifier failure (9.4); an intent row whose quoted criterion differs from the
  criteria file (8.1).
- A repro of kind `test`, in the verifier or in the merge-base check (9.6); the merge-base
  check finding a repro that fails the same way and dropping the finding (its rule was
  applied by hand to H's C1 repro only: exit 3 at the merge base).
- A `verify` record with a `skipped` or `inconclusive` layer (the `not checked` line then);
  `covered-by-verify` for layers 1 and 2; a committed secret in a diff.
- `sources off` with a value (a source this tier calls for switched off), including Codex off
  in red.
- Deduplication of an intent row against a defect row whose repro is stronger (stage 10).
- Go and C/C++ diffs; a Codex review that ran (the account's model is refused).

### Step 8

Spec "Done when" 4: section "Overlap with `verify`". 5: sections "Installed parts" and
`references/parts.md`. 6: section "Evaluation set".

## Known limits

- The built-in sources' inputs cannot be restricted: `code-review` and `security-review` may
  read commit messages, `CLAUDE.md` and anything in the working folder. Only our own roles
  follow the input restrictions; every candidate still passes our verifier.
- `security-review` takes no arguments and always reviews the checked-out branch against
  `origin/HEAD` (probe 2). When the base branch is not what `origin/HEAD` points at, its
  candidates are about a different diff; the report notes it. A repository without
  `origin/HEAD` makes the source fail.
- The safety limit of `max_candidates: 20` per run is the design's `[layer7] max_findings`
  value used for a different purpose (candidates verified, not findings reported).
- Whether the main session can stop a waiting subagent was not shown (probe 1: the subagent
  finished in about 5 seconds before it could be stopped). The time limit of C10 relies on
  `TaskStop`; if it does not stop a waiting subagent, the run waits for it. Stopping the
  timer itself with `TaskStop <task id>` was shown (runs A-r, D-r, E-r, H).
- A foreground `sleep` is blocked in this Claude Code version; the timer of C10 must be a
  background Bash command (probe 1).
- The Codex review output format was never observed (the model is refused for the account),
  so its severity mapping in `references/severity.md` is assumed.
- Deduplication, cap and tier are model behaviour following md rules; they vary between runs.
- A repro is model-written code run on the host in a worktree, outside a container; the
  merge-base check (stage 9.6) runs the same command a second time, by the main session.
- The merge-base check covers command repros and Python test repros only, and only findings
  that have a repro; a finding confirmed by a cited code path alone still depends on the
  verifier's reading of the merge base (N1 showed that reading can be wrong once in a while).
- A diff that changes only paths rule 1 of `references/tiers.md` rates red (a migration, a
  `*.sql` file, a `Dockerfile`, a CI workflow) without any Go, Python or C/C++ code file is
  not reviewed at all (user decision on the second review's N2).
- No Python linter is installed on this machine; `bin/check_findings.py` was checked with
  `python3 -m py_compile` and its tests only.
- No run can be `complete` on this machine until the Python language server and its plugin are
  installed.

## Differences from the plan

Changes made after the implementation reviews that `plan.md` (revision 3) does not describe:

- Find and intent always read a worktree of the fixed head, not the working folder, and get the
  packet inline (plan stage 6 used the working folder when it was clean).
- The verifier gets `kind: defect | acceptance criterion` and the base branch's review rules
  with the severity table; an acceptance-criterion claim is never `pre-existing`; a defect whose
  code existed at the merge base but that the change makes reachable is not `pre-existing`
  (plan step 3 and C5 had no such exceptions).
- Command repros must exit with a code only the defect produces (3), never an interpreter's
  default error code.
- Stage 12 order: `findings.json`, checker, `candidates.json` and `dropped.json`, then
  `report.md` last; stage 6 writes a `status: failed (not finished)` placeholder `report.md`.
  `report.md` has a `checker:` header line.
- A verify record is used only when its `commit` equals the head; `not checked` lists the items
  of layers 2-4 whose status is neither `pass` nor `fail`.
- `covered-by-verify` also covers committed secrets (layer 1) and cheap static security rules
  (layer 2).
- Re-review: a confirmed new candidate that matches a `resolved` previous finding sends it back
  to still-present; the intent role does not run; previous ids are kept.
- Stage 2 also stops on a diff with no code file, on an engines file whose `format` is not 1 or
  an unknown engine, and when a round-1 folder already has a round-2 review (C9 counted only
  the given folder's `round`).
- Verifier raw replies are kept in `verifiers/`.
- The time-limit timer is a background `sleep` stopped through its task id; one timer per
  batch (C10 did not say how the timer ends).
- `bin/check_findings.py` also rejects repeated keys, too-deep nesting (as one problem line),
  and odd paths (control characters, surrounding whitespace, `~`, drive letters, folders).
- `tests/make_scratch.sh` has the branch `intent-gap`, a verify record for the yellow head, a
  candidates file and `settings-d.yaml`, a `--dry-run`, ignores the global git settings, and
  on failure renames the half-built folder instead of leaving it in the way.

After the second review (`impl-review-2.md`):

- Stage 9.6, merge-base check: a kept `defect` finding with a repro has that repro run once in
  a worktree of the merge base by the main session; if it fails the same way there, the
  finding is dropped as `pre-existing`. Intent rows are never checked this way. The plan left
  the merge-base question to the verifier alone. `roles/verify.md` also asks for the input
  used and what the merge base does with it.
- Stage 2.6 refuses unless a changed file is Go, Python or C/C++ code (the plan's "code" was
  any file not of another kind), and names the files it saw; `references/tiers.md` says its
  rules apply only to diffs that pass this.
- `not checked` also names `committed secrets` (layer 1) and `static security rules`
  (layer 2); the default rules no longer tell roles to skip static-rule security defects.
- Deduplication keeps an intent row over any overlapping defect row (taking that row's repro
  when it has none); a re-review matches previous findings by path and meaning only, not by
  line distance.
- An intent row's quoted criterion is replaced with the criteria file's line when they differ.
- Worktrees sit directly in `.jreview/worktrees/` named `<run name>-...`, so no per-run folder
  is left after cleanup; nothing is removed with `rmdir`.
- Red with `codex-review` switched off: `cross review: no cross review`, `incomplete`.
- `bin/check_findings.py` prints a key that is not printable ASCII in JSON-escaped form.
- `tests/make_scratch.sh` uses `set -E` so its ERR trap also fires inside functions, and
  writes `candidates-truncate.json` and `settings-h.yaml` for the merge-base check run.

## What the install script will have to do

Not part of this work (plan section 5):

1. Make `tools/merge.py` accept `jun-harness/jreview/` (and `skills/jverify/`); while this
   folder exists the repository's build refuses to run.
2. Place the folder as the skill `jreview` without `spec.md`, `plan.md`, the review files and
   `tests/`. `SKILL.md` already has valid front matter (`name`, `description` only) and uses
   only paths relative to its own folder, so the folder can be linked unchanged.
3. Keep `sync-from-vault.sh --apply` from deleting the folder once it is committed.
