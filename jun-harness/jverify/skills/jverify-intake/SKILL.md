---
name: jverify-intake
description: Check the diff of a committed change for ways to get a pass without fixing the code - deleted, skipped or edited existing tests, new suppression comments without a reason, relaxed checker settings, new dependencies. Use before reporting a change as done, when asked to verify a change or run jverify-intake, or when reviewing an agent's change for weakened tests.
---

# jverify-intake: does the change weaken the checks?

A script reads the diff between `HEAD` and its merge-base with the base branch. It runs
no code of the repository and needs no tools but `git` and Python 3.11+.

## Run

From the repository's work folder, after committing. Under a `python3` older than 3.11 the
script reruns itself with `python3.13`, `python3.12` or `python3.11` from PATH; with none, exit 3.

```bash
python3 <this skill's folder>/scripts/intake.py [--base origin/main] [--head <ref>]
```

- `--base`: the branch the change goes into (default: the remote's default branch, else
  `main`). The merge-base with it is the "before".
- Uncommitted changes are not checked; the result notes them. Commit first.
- The result is written to `.git/jverify/<head-sha>/jverify-intake/result.json`
  (`--out DIR` to change), and a summary is printed.

| exit | meaning | what you do |
|---|---|---|
| 0 | pass | go on; tell the person about every `needs_person` entry |
| 1 | fail | undo what the failed rule names (section below); commit; run again |
| 2 | unknown: the change is empty | check `--base`; never report this as a pass |
| 3 | usage or git error | fix the call (wrong ref, not a git folder) |

A person or script that relies on the result passes `--base` as a fixed SHA. The default
comes from a local ref that anyone in the folder can move; `base_tip` in the result shows
what was used.

## Rules

| rule | catches | result |
|---|---|---|
| I-1 | an existing test or test data file deleted, renamed or edited; lines or decorators added inside an existing test function (Go, Python; a method is matched with its class or type) or inside a new method that overrides one in an existing class or type; an existing test rebound, deleted or moved; a skip marker (`.Skip(`, `pytest.mark.skip`, `skipTest`, `__test__ = False`, ...) or a build constraint added to a test file | fail |
| I-1 | other code added outside functions in an existing test file | person |
| I-1 | any I-1 finding in a file named by `[[replaces]]` of the one acceptance file the change adds (`.jverify/acceptance/<id>.toml`); `jverify-acceptance` (I-7) checks that file against the lock of the test side | person |
| I-1b | test support touched: `TestMain`, `init`, `os.Exit` in test files, `conftest.py`, autouse fixtures, pytest hooks | person |
| I-2 | a new suppression comment (`//nolint`, `# noqa`, `//lint:ignore`, ...) without a rule name and `reason:` | fail |
| I-2 | the same with a rule name and `reason:` | person |
| I-3 | a protected checker setting changed (`staticcheck.conf`, `.golangci.yml`, `.flake8`, `pytest.toml`, `.jverify/config.toml`, ...), a checker table in `pyproject.toml` (`[tool.ruff]`, ...), `setup.cfg` or `tox.ini` (`[testenv]` too), a `go.mod` `ignore` directive, a flag that turns off warnings or sanitizers | fail |
| I-3 | CI files (`.github/workflows/`, ...), a submodule | person |
| I-5 | a new dependency (`go.mod`, `requirements.txt`) | person |

Adding new test files and new test functions is fine. A suppression that only moved is
not new; one swapped for a broader one is. The repository's git settings and attributes
do not change what the script reads.

## When it fails

- **I-1:** put the existing test back as it was and add a new test function instead. If the old
  test is really wrong (the task changes the behaviour it pins down), stop and say so.
  Replacing a test is for the test side (`[[replaces]]`, see `jverify-acceptance`) or a person.
- **I-2:** remove the suppression and fix the finding. If it is truly needed, write
  `//nolint:<rule> // reason: <why>` and report it.
- **I-3:** revert the setting. Fix the code, not the checker.

Never edit `rules.toml`, `.jverify/config.toml` or this skill to make a rule pass.

## needs_person

Entries that pass but must reach a person: list each one, with its evidence, under
"Needs a person" in your report (`jverify-basics`). Do not decide them yourself.

## Settings

A repository can add patterns (never remove them) in `.jverify/config.toml` on its base
branch:

```toml
[tests]
patterns = ["**/*.spec.ts"]      # more test files
data = ["**/golden/**"]          # more test data
support = ["**/setup_tests.go"]  # more test support files
[protected]
names = ["lint.cfg"]             # more checker settings
paths = ["ci/lint/**"]
```

The settings come from the merge-base, so a change cannot loosen its own check.

## Limits

- The rules read the diff. Not seen here, and left to `jverify-tests` and
  `jverify-mutation`, which run the tests:
  - a test helper outside the test file patterns (`tests/helpers.py`), unless the
    repository adds it to `[tests] support`;
  - a file a test embeds or reads from outside test data, build tags on non-test files,
    `go.mod` `replace` to a local folder, edits under `vendor/`;
  - what is inside a changed submodule.
- Untracked files are not checked (the result notes them); tests run from the work folder see them.
- I-5 does not look the dependency up in a registry. A person checks that it exists and
  is wanted.
- Only the suppression comments in `scripts/rules.toml` are known.
