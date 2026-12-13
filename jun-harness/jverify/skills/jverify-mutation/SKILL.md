---
name: jverify-mutation
description: Checks whether the tests of a committed Go change can actually fail - the base's tests still pass on the new code, gremlins mutants on the changed lines are caught, no kill is lost against the base's tests, and new tests fail on the old code. Runs the repository's tests. Use after jverify-tests when verifying a Go change.
---

# jverify-mutation

Layer 4 of jverify: tests of the tests. Passing tests show little if they could not fail.
The script writes trees out of git into temporary folders, runs `go test` and
[gremlins](https://github.com/go-gremlins/gremlins) on the changed lines only, and
compares. Needs Go and gremlins on `PATH` and Python 3.9 or newer.

**Safety:** this runs the repository's own test code as you, many times; run it only on
code you would run anyway. Nothing is written to the repository but the result.

## Run

Commit first: only committed changes are checked.

```bash
python3 ~/.claude/skills/jverify-mutation/scripts/mutation.py [--base origin/main]
```

| option | meaning |
|---|---|
| `--min-kill R` | M-1 minimum share of caught mutants (0.7) |
| `--timeout S` | `go test -timeout` per package, in seconds (300) |
| `--mutation-timeout S` | each gremlins run, in seconds (1800) |

| exit | meaning |
|---|---|
| 0 | pass |
| 1 | fail: see the checks below |
| 2 | unknown: gremlins missing or gave no report, go test did not run, no Go, or the change is empty |
| 3 | usage or git error, or an internal error |

The result is `.git/jverify/<head>/jverify-mutation/result.json`; every command and its
output is in `mutation.log` next to it.

## Checks

| id | fails when |
|---|---|
| `M-0` | a test of the base fails on every run on the head's code (the base's tests and test data with the head's code; each rerun in a fresh tree) and passes on the base, or the base's tests no longer build on the head's code |
| `M-1` | of the mutants a test reaches on the changed lines, the head's tests catch fewer than `--min-kill`; a mutant that does not build is not caught |
| `M-4` | a mutant the base's tests catch on the head's code is not caught by the head's tests: an existing test was weakened |
| `M-2` | a new test passes on the base's code too, so it cannot show the change works |

To person (`needs_person`), not failed:

- every mutant that lives or that no test reaches, and a change with no mutant a test
  can catch;
- a new test that does not build or run on the base's code (it uses a new name), or that
  passes there but, mutated alone, catches mutants the base's tests did not (at most 5
  are mutated alone; the rest go to a person too); a new test method (a suite's);
- an M-0 failure the base has too, or an unstable one;
- a test file named by `[[replaces]]` of the one acceptance file the change adds: for M-0 and
  M-4 it stays as the head has it (`jverify-acceptance` I-7 checks it against the lock).

Acceptance tests (in the `[tests].acceptance` files of that file) all run on the base's code and
are listed in `new_tests` with `acceptance: true`. M-2 does not judge them: `jverify-acceptance`
(A-1) does, by change type. Under Python older than 3.11 the file is not read; `notes` says so.

M-0 and M-4 run only when a test file changed; M-1 and M-4 only when Go code changed;
M-2 only when both did. gremlins does not run once M-0 has failed. gremlins gives no
report when a test fails before any mutant runs; M-1 is then unknown, never a pass.
Without gremlins, M-1 and M-4 are unknown with the install command:
`go install github.com/go-gremlins/gremlins/cmd/gremlins@v0.7.0` (only with the user's
consent; add `$(go env GOPATH)/bin` to `PATH`).

## When it fails

- **M-0:** the change breaks behaviour the existing tests pin down. If the task changes
  that behaviour on purpose, stop and say so; a person decides whether those tests may change.
- **M-1:** add tests that catch the listed mutants (each is `file:line:column TYPE`).
- **M-4:** put the weakened test back as it was.
- **M-2:** write a test that fails without the change. For a refactor that keeps the
  behaviour, say so: a person decides, or its tests go in an acceptance file of type `refactor`.

Never lower `--min-kill`, edit this skill, or delete tests to make a check pass.

## Report

Name each failed check with its evidence, and list every `needs_person` entry under
"Needs a person". When the status is unknown, say what could not run and what would
settle it.

## Limits

- **Language:** Go only; gremlins mutates only what its mutators know (comparisons,
  arithmetic, increments, negatives, ...). A change no mutator touches has no mutant.
- **Modules:** gremlins runs per module with changed code; tested on one-module repositories.
- **New tests:** at most 30 (acceptance tests aside) are run on the base's code; top-level `Test`
  and `Fuzz` functions only. New subtests and table rows in an existing test are not checked.
- **Test files:** `_test.go` files and files under `testdata/`; a helper outside those is
  code, mutated like the rest.
- **Time:** gremlins runs the tests once per mutant, twice when a test file changed.
- **Environment and what is written out:** as in jverify-tests (`GOFLAGS`, `GOWORK` not
  passed on, `GOTOOLCHAIN=local`, no submodules). No `GIT_` variable of the caller (a git
  hook sets `GIT_DIR`, `GIT_INDEX_FILE`) reaches git or the tests.
