---
name: jverify-tests
description: Runs the Go tests of the packages a committed change touches, on the change and on its merge-base, and reports only what the change made worse - new failures, build breaks, tests that no longer run or are skipped, and unstable tests. Use after jverify-intake when verifying a Go change.
---

# jverify-tests

Layer 3 of jverify. It writes the merge-base and the head out of git into temporary
folders and runs `go test -json` in both. A failure that the base has too is not blamed
on the change; it goes to a person instead. Needs Go on `PATH` and Python 3.9 or newer.

**Order:** the base runs first, and its folder is deleted before the head's code runs, so
the head's tests cannot change the base's results. **Safety:** this runs the repository's
own test code as you; run it only on code you would run anyway.

## Run

Commit first: only committed changes are tested.

```bash
python3 ~/.claude/skills/jverify-tests/scripts/tests.py [--base origin/main] [--all] [--race]
```

| option | meaning |
|---|---|
| `--all` | every package of every module, not only the changed ones |
| `--reruns N` | runs of each failing or new test, to tell real failures from unstable ones (3) |
| `--timeout S` | `go test -timeout` per package, in seconds (300) |
| `--race` | with the race detector |

| exit | meaning |
|---|---|
| 0 | pass: nothing got worse, or no Go package was touched |
| 1 | fail: see the checks below |
| 2 | unknown: an unstable test, tests that do not build on the base either, no test ran, no Go, or the change is empty |
| 3 | usage or git error, or an internal error |

The result is `.git/jverify/<head>/jverify-tests/result.json`; every `go test` command
and its output is in `test.log` next to it. Its `results.head` gives each top-level test
of the head `pass`, `fail`, `skip` or `unstable` (jverify-acceptance reads it).

## Which packages run

- the folder of each changed `.go` file;
- for any other changed file (test data, embedded files), the nearest folder above it
  that holds Go files, looked up on the base and on the head (so a moved or deleted
  package still runs where it was);
- the whole module when its `go.mod`, `go.sum` or `vendor/` changed; every module when
  `go.work` changed.

The same package folders run on both sides, where they exist. Test ids are
`<folder>:<Test>`, so a package that moves to another module is still compared. The
caller's `GOFLAGS`, `GOWORK` and `GIT_` variables (a git hook sets `GIT_DIR`) are not passed on.

## Checks

| id | fails when |
|---|---|
| `T-build` | a package's tests build on the base and not on the head, or `go test` cannot run on the head at all (both broken: unknown) |
| `T-fail` | a test fails on every run on the head and not on the base, or a subtest fails that did not on the base; a package fails with no failing test (a `TestMain`, an `init`, a panic), also when its reruns pass |
| `T-set` | a test or subtest that passed on the base is skipped on the head, or runs under that name nowhere on the head |
| `T-flaky` | unknown: a failing test passes on a rerun, or a new test fails on one of its runs or cannot be run again |

- **Reruns:** a failing test is rerun `--reruns` times, on the head and on the base.
- **Already broken or unstable:** a test that fails on every base run, or is unstable on
  both sides, is not failed. It goes to `needs_person`.
- **New tests:** a test that is new on the head and passes runs `--reruns` more times.
- **Temporary folder:** each side has its own `TMPDIR`, so what one side's tests leave
  there does not change the other side's results.
- **`[[replaces]]`:** when the change adds one acceptance file (`.jverify/acceptance/<id>.toml`),
  a test its `[[replaces]]` deletes (`action = "delete"`; without `test`, every test the base's
  file had), or a subtest of one it rewrites, that no longer runs is not a `T-set` failure. It
  goes to `needs_person`; `jverify-acceptance` (I-7) checks the file against the test side's
  lock. Under Python older than 3.11 the file is not read (a note says so) and nothing is relaxed.

## Report

List the commands from `test.log` you rely on. Name every `needs_person` entry. When the
status is unknown, say why and what would settle it (fix the base, install Go, run again).
Do not call a change tested when this skill did not pass.

## Limits

- **What runs:** Go only. Only the changed packages, not the packages that import them;
  use `--all` for those.
- **Order and parallel runs:** a test that fails only with other tests running, or in a
  certain order, may be seen as stable.
- **A package the base already fails:** a new package-level failure (for example in a
  `TestMain` after `m.Run()`) is not told apart from the old one.
- **Moved tests:** a test counts as still running when a test of that name runs in any
  package of the head.
- **Coverage:** not measured. A changed line no test reaches is not reported.
- **What is written out:** submodules are not written out. On macOS, two names that differ
  only in case cannot both be written, and the result is unknown. `GOTOOLCHAIN=local` is
  set, so a repository that needs a newer Go is unknown. Go is never downloaded.
- **Many failures:** at most 20 failing tests are rerun per side. The rest count as
  failing every run.
