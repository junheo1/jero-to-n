---
name: jverify-basics
description: The baseline for verifying a code change before calling it done - what "done" means, the order of checks, what you must never do to make checks pass, and how to report what you ran and what you could not. Use when a code change is about to be reported as finished, when asked to verify or check a change, or before handing a change to a person or another agent.
---

# jverify-basics: verifying a change

A change is done when its checks ran on the final code and the report shows them. Saying
"it works" without output is not a check. This skill needs no script; the other
`jverify-*` skills add automated checks one at a time.

## 1. What "done" means

All of these, on the commit you hand on (not on an earlier state of the files):

1. It builds: the project's build command exits 0.
2. The tests of the packages you changed pass.
3. The whole test suite passes, or you name each failure and show it also fails on the base
   branch (so it is not yours).
4. The code formatter and the linter the repository already uses report nothing new.
5. New behaviour has a test that fails without your change. Check this: put the base
   branch's code back with the new tests kept (`git checkout <base> -- <code files>`, not
   the test files), run the new test, see it fail, then `git checkout HEAD -- <code files>`.
6. Every item of the task or its acceptance criteria is either checked by a test or
   command, or listed as not checked.

If a step cannot run (no tool, no network, too slow), it is not done: list it under
"not checked" with the reason. Never guess its result.

## 2. Order

Run the cheap checks first and stop at the first failure; fix it, then start again:

1. Commit, then read your own diff (`git diff <base>...HEAD`) once, as a reviewer would.
2. Build. 3. Format and lint. 4. Tests of the changed packages. 5. The whole suite.
6. The "fails without the change" check of step 1.5.

After any fix, run again from step 2 on the new code: an earlier pass does not carry over.

## 3. Never do this to get a pass

- Do not delete, rename, skip or weaken existing tests, test data or assertions. Add tests
  instead. If an existing test is wrong, stop and say so: replacing it is a person's call.
- Do not add suppression comments (`//nolint`, `# noqa`, `eslint-disable`, `@ts-ignore`,
  ...). If one is truly needed, name the rule and write `reason: <why>`, and list it in the
  report.
- Do not change checker settings (linter configs, coverage thresholds, CI files, test
  timeouts) in the same change. Fix the code, not the checker.
- Do not retry a failing run unchanged until it passes. A test that fails sometimes is a
  finding: report it as unstable with how often it failed.
- Do not catch and ignore errors, add sleeps, or special-case test inputs in production
  code to make a test pass.
- Do not read logs and decide a failed run "really" passed.

## 4. Report

End with this block, filled from real output. Keep the commands exact so a person can
run them again.

```markdown
## Verification
Commit: <sha> (base: <branch> @ <sha>)

Ran:
- `<command>` → exit <n>; <one line: what the output said>
- ...

New tests that fail without the change: <test names>, or "none" with why.

Not checked:
- <step or criterion> - <why>

Needs a person:
- <anything you were not allowed or not able to decide: a test that looks wrong,
  a needed suppression, an unstable test>
```

Write "none" under a heading rather than leaving it out. A report without "Not checked"
reads as "everything was checked".

## More checks

Installed `jverify-*` skills automate parts of this; run the ones you have and quote their
`result.json` status in the report:

| skill | checks |
|---|---|
| `jverify-intake` | the diff does not delete, skip or weaken tests or relax checker settings |
| `jverify-grade` | how risky the change is and which checks it needs |
| `jverify-tests` | new test failures against the base branch, unstable tests |
| `jverify-static` | new findings of the static checkers |
| `jverify-mutation` | whether the tests can fail at all |
| `jverify-review` | an independent review whose findings are reproduced |
| `jverify-acceptance` | acceptance criteria written and locked before the code |

A skill that is not installed is a step for section 1 done by hand, or a line under
"Not checked".
