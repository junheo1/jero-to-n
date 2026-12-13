---
name: jverify-acceptance
description: Checks the acceptance file of a committed change - the one .jverify/acceptance/<id>.toml it adds is valid, its acceptance tests match the lock the test side wrote, no acceptance file of the base is touched, no commit mixes acceptance files with implementation, and each acceptance item is verified by the results of jverify-tests and jverify-mutation. Also has a separate test-writer subagent write and lock the acceptance tests. Reads git and those results only. Use when a change has acceptance criteria, before implementing them (to write and lock the tests), or after (to check them), or through jverify-run.
---

# jverify-acceptance

Acceptance criteria say what a change must do. A test side that never reads the
implementation writes and locks their tests (a subagent); the implementer only reads them.
Needs Python 3.11 or newer (the scripts rerun under one on PATH if `python3` is older).

## 1. Write the acceptance file (a person, or the planning agent with one)

`.jverify/acceptance/<id>.toml`, named by its id; commit it alone or leave it to the test
side. One per change: a change stacked on another uses that branch as `--base`.

```toml
schema = 1
[change]
id = "AUTH-142"            # task = "AUTH-142" optional: the work item it belongs to
title = "Reject a session token at the exact expiry instant"
type = "bugfix"            # bugfix | feature | refactor | port
[scope]
paths = ["internal/auth/**"]
[interfaces]               # all the test side may read of the implementation
public = ["internal/auth: func Validate(tok Token, now time.Time) error"]
[tests]
acceptance = ["internal/auth/token_acceptance_test.go"]
[[items]]
n = 1
criterion = "Validate returns ErrExpired when now is equal to or later than ExpiresAt."
kind = "behaviour"         # behaviour | property | human (needs a reason = "...")
checks = []                # the test side fills in [{ test = "internal/auth:TestX" }]
```

A check is one of `test` (`<package folder>:<Test>`), `cmd` (with `expect_exit`), `suite` or
`differential`. Existing tests to rewrite or delete go under `[[replaces]]` (`file`, optional
`test`, `action` rewrite or delete, `reason`); only the test side changes them, in its own
commit. `[[objections]]` (`item`, `by` test-side or human, `decision`, `date`) records decisions.

## 2. Write and lock the tests (before the implementation)

Start one general-purpose subagent, not in the background, with exactly this prompt:
`Read the file ~/.claude/skills/jverify-acceptance/writer.md from its first line to its
last and follow it.`, then `acceptance: <file>` and `repository: <repo>`. Pass nothing
about the implementation. It writes the tests, commits them alone and runs `lock.py`.
You (the implementer) never run `lock.py`, never edit those files, and never lock again.

## 3. Check (after the implementation is committed)

Run jverify-tests and jverify-mutation on the same head and base first (jverify-run does).

```bash
python3 ~/.claude/skills/jverify-acceptance/scripts/acceptance.py [--base origin/main]
```

Exit 0 pass, 1 fail (a check below failed), 2 unknown (no lock, an item not verified, two
acceptance files or one that is not valid), 3 usage, git or internal error. The result is
`.git/jverify/<head>/jverify-acceptance/result.json`; locks (`locks/<id>.json`) and
objections (`objections/<id>.json`) are in `.git/jverify/`, outside the work tree.

## Checks

| id | status |
|---|---|
| `A-0` | person: the change adds no acceptance file; unknown: it adds two or more, or one that is not valid |
| `I-7` | fail: an acceptance file of the base modified or deleted; the head's acceptance file, acceptance tests or `[[replaces]]` files differ from the lock, or its lock cannot be read; a locked acceptance file (found by id or a branch at head) left out of the change. unknown: an acceptance file with no lock, or another lock that cannot be read |
| `H-1` | fail: a commit (merges aside) that touches acceptance-kind files also touches other files than those of `[[replaces]]` |
| `A-1` | fail: an item `failed`; unknown: an item `unverified` (no check, a test that is not an acceptance test, missing or skipped) or `disputed` (an open objection) |

An item takes the worst state of its checks. A test that fails or is unstable on the head
is `failed`; a passing one is judged by its run on the base's code, by `[change].type`: a
bug fix must fail there, a refactor or port must pass, a feature must fail or not build
(`BY_TYPE` in `scripts/items.py`). What no skill runs yet (`cmd`, `suite`, fuzzing) is
`needs-human`. To person: no acceptance file, `needs-human` and `disputed` items, `[[replaces]]`.

## When it fails

- **I-7 differs:** the implementation must meet the locked tests as they are. Restore the
  files (`git checkout <lock commit> -- <file>`) in a new commit.
- **A-1 failed:** make the implementation meet the item.
- **A test is wrong** (or a bug-fix test passes on the base): do not fix it; object with
  `scripts/objection.py <id> <item> "<why>"`. The item is `disputed` until the test side (step
  2's subagent, with `objection: <item>: <why>` added) or a person decides, locks and closes it.
- **H-1:** split the commit: acceptance files alone, then the implementation.
- **No lock:** have the test side run step 2. Never lock your own change.
- **Left out:** restore the acceptance commit. If that change was dropped for good, a person
  (never the implementer) removes its `.git/jverify/locks/<id>.json`.

## Report

Name the acceptance file, its lock state (`matched`, `differs`, `absent`), each item's state
(`items`), each failed check with its evidence, and `needs_person` under "Needs a person".

## Limits

- **Who ran it:** the scripts cannot tell who wrote or locked the files (step 2 must be
  followed); a renamed branch with no task id escapes the left-out check.
- **Other skills:** intake (I-1), tests (T-set) and mutation (M-0, M-4) send what `[[replaces]]`
  names to a person and trust I-7 here. A disputed test that fails still fails jverify-tests.
