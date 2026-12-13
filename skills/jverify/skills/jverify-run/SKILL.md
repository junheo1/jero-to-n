---
name: jverify-run
description: Runs every jverify skill a committed change needs - jverify-grade first, then the skills it recommends (intake, static, tests, mutation, ...) - on the same commits, and gives one verdict, pass, fail or person, with the reasons. Runs the repository's tests through those skills. Use to verify a change in one step before reporting it as done or handing it on.
---

# jverify-run

The one-step entry to jverify. It runs `jverify-grade`, then each skill in grade's
`recommended` list, in that order, and reads their `result.json` files into one verdict.
It checks nothing itself. Needs Python 3.9 or newer; each skill it runs needs what that
skill needs (Go, gremlins, staticcheck, ...).

**Safety:** the skills it runs execute the repository's own tests and tools as you; run it
only on code you would run anyway.

## Run

Commit first: only committed changes are checked.

```bash
python3 ~/.claude/skills/jverify-run/scripts/run.py [--base origin/main]
```

| option | meaning |
|---|---|
| `--base REF` | the branch to compare with (default: origin's HEAD branch, else `main`) |
| `--head REF` | the commit to check (default `HEAD`) |
| `--skills-dir DIR` | where the `jverify-*` skills are (default: the folder this skill is in) |
| `--out DIR` | where every result goes (default `.git/jverify/<head>/`) |
| `--skill-timeout S` | a skill that runs longer is stopped and is `error` (14400) |

The head and the base are fixed as commits before the first skill runs, and every skill is
given the same ones. A skill that fails does not stop the others.

| exit | verdict | when |
|---|---|---|
| 0 | `pass` | every recommended skill ran and passed, and none lists `needs_person` |
| 1 | `fail` | a skill reports fail |
| 2 | `person` | a skill is unknown, ends with an error, gives no valid result, or is not installed or not written yet; or all passed and some item needs a person |
| 3 | - | usage or git error, or an internal error |

The result is `.git/jverify/<head>/jverify-run/result.json`, removed when a run starts, so
after exit 3 there is none: `verdict`, `status` (pass, fail, or unknown for `person`), `reasons`, one
check per skill (its status and the path of its own result), and every `needs_person`
entry of every skill, its rule prefixed with the skill's name. Each skill's output is in
`run.log` next to it.

A skill's result counts only when it was written by this run (an old one is removed
first), names that skill and this head, has checks with an id and a status, and its status
matches the skill's exit code.
Anything else is `error`, never a pass.

## Report

Write the report in the user's language from `result.json`, not from memory:

1. The verdict and its reasons, first.
2. Each skill with its status; for a failed or unknown skill, its checks that did not
   pass, with their evidence (read the skill's own `result.json`).
3. "Needs a person": every `needs_person` entry, none left out.
4. "Not run": every skill with `not-run` or `error`, and why.
5. The exact command you ran.

A `person` verdict is not a pass: say what a person has to look at. Never call the change
done on `fail` or `person`.

## When it fails

Fix what the failing skill reports, following that skill's "When it fails", commit, and run
`jverify-run` again: an earlier result does not carry over. Never skip a skill, edit
grade's rules or a skill, or run the skills one by one to leave a failing one out.

## Limits

- **Skills:** a recommended skill that is not installed is `not-run`. A red change runs
  `jverify-acceptance`; without an acceptance file it goes to a person. `jverify-review` reads
  a jreview run: run `/jreview` and jverify-review's repro step before `jverify-run`, or review
  is unknown (no run) or sends every finding to a person (no repros).
- **Time:** the skills run one after another; mutation testing can take many minutes.
- **One run at a time** per head and out folder: two runs at once overwrite each other's
  results.
- Options of single skills (`--min-kill`, `--race`, ...) are not passed on: their defaults
  apply. Run that skill by itself for other settings.
