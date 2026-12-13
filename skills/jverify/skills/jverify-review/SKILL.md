---
name: jverify-review
description: Reproduces the findings of a jreview review of a committed Go change - has a subagent that did not write the change write a repro test per finding, runs each repro test on the change and on its merge-base, fails on a defect the change adds, and sends every finding it cannot show to a person. Runs the repository's tests. Use after /jreview when verifying a change, or through jverify-run.
---

# jverify-review

Layer 7 of jverify. A review finding is a claim; it fails the change only when its repro
test fails on the change and not on the base. Everything else goes to a person. The script
reviews nothing itself: it reads a jreview run folder. Needs Go and Python 3.9 or newer.

**Safety:** a repro is test code written from a review; it runs as you, like the
repository's own tests. A command repro (`kind: cmd`) is never run.

## Run

Commit first. Review the change with jreview, have the repros written, then run the script:

```bash
/jreview <base>                     # makes <repo>/.jreview/<time>-<head>/ with findings.json
python3 ~/.claude/skills/jverify-review/scripts/review.py [--base origin/main] [--run <folder>]
```

Without `--run` it takes the newest `<repo>/.jreview/` folder whose `packet/meta.txt` names
this head and merge base, so `jverify-run` finds it too.

| option | meaning |
|---|---|
| `--run DIR` | the jreview run folder |
| `--timeout S` | `go test -timeout` of one repro, in seconds (300) |

| exit | meaning |
|---|---|
| 0 | pass: no finding reproduced |
| 1 | fail: a finding reproduced |
| 2 | unknown: no finished jreview run, `findings.json` not valid, or go test could not run |
| 3 | usage or git error, or an internal error |

The result is `.git/jverify/<head>/jverify-review/result.json`, with one row per finding
and its status; the go test output is in `review.log` next to it.

## Write the repros (before review.py)

jreview writes no repro. A subagent that did not write the change writes one per finding;
you never write, edit or retell test code, nor pass it your notes on the change. `<s>` is
`python3 ~/.claude/skills/jverify-review/scripts/repros.py`, run from `<repo>`.

1. `<s> list <run>`: one line per finding; `todo` ones need a repro.
2. For each `todo` id, one at a time: `<s> start <run> <id>` prints a prompt; start one
   general-purpose subagent, not in the background, with exactly that output as its prompt.
   Then always `<s> save <run> <id>`: it checks the reply, writes `<run>/repros/<id>.json`
   and removes the worktree; exit 1 means no repro (the line says why). Each runs once per
   finding: a refusal is final, never ask the subagent again.
3. `<s> clean <run>` removes any worktree left. Then run `review.py`.

## Repros

A finding's repro is its `repro` in `findings.json`, else `<run>/repros/<id>.json`:

```json
{"kind": "test", "file": "internal/cache/repro_f1_test.go",
 "test": "internal/cache:TestReproF1", "expect": "fail", "code": "package cache\n..."}
```

`file` is a new `_test.go` file (not one the head has) in the package folder named by
`test`; `code` is its whole text. The test is added to the head written out of git and run
alone; when it fails, it is run on the base the same way.

## Checks

| id | status |
|---|---|
| `R-0` | unknown: no jreview run for this head and merge base, its `report.md` status is not `complete`, or `findings.json` is missing or not valid |
| `R-1` | fail: a repro test fails on the head, and on the base, whose package builds and tests without it, it passes, does not build, or has no package |

To person (`needs_person`), never a pass for the claim: a finding with no repro, a repro
that passes on the head (not reproduced), does not build or does not run there, fails on
the base too, is a command, or is not valid. `R-1` is unknown when go test could not run
a repro (it ran past `--timeout`, no Go), or the base cannot be compared (its package does
not build or test without the repro, or already has the repro's file); those findings are
listed under `needs_person` too.

## When it fails

A reproduced finding is a defect of the change: fix the code so the repro test passes,
commit, and review and verify again. Never edit the repro, `findings.json` or the run
folder to make a check pass. For a finding sent to a person, list it with its claim.

## Report

Name each reproduced finding (`id severity path:line claim`) and list every
`needs_person` entry under "Needs a person". When the status is unknown, say what is
missing (no jreview run, an unfinished one) and what would settle it.

## Limits

- **Language:** Go test repros only.
- **Findings:** at most 30. Each repro runs alone (`-run`), one after another in one
  written head (and one base); a repro that leaves files behind can change a later one.
- **What is written out and the environment:** as in jverify-tests.
