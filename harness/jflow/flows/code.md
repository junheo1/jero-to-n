---
name: code
steps: plan, plan-review, work, work-review, exit
workspace: clone
pin: commit
exits: none, pr
types: feature, fix, refactor, perf
---

The `code` flow: the result is one commit in the job's working copy. Each section holds the
lines for every type first, then the lines for one type. Read the section of your role.

## plan

Every type:
- Goal: what changes for a user of the code, in two or three sentences.
- Done criteria: a numbered list (C1, C2, ...). Each is one behaviour that can be observed from
  outside: for this input or call, that result. Copy the spec's criteria and add what they imply.
- Changes: file by file, what changes and why. Name the existing code the change connects to.
- Verify command: one shell command, run in `repo/`, that exits 0 only when the done criteria
  hold. It runs the tests the plan adds and the existing tests of the code the change touches.
  Use the test tool the repository already uses. When no command can check the result, write
  "Verify command: none" and why.
- Tests: which tests to add or change, one per done criterion where a test can check it.
- Risks: what could break, and what is out of scope.

`feature`: name each new entry point with its inputs, outputs and errors.
`fix`: describe how to reproduce the bug, and the test that fails before the fix.
`refactor`: say what must stay the same, and which existing tests show it.
`perf`: say what is measured, how, and the number to reach. The measurement is not part of the
verify command; the work session reports the numbers before and after.

## work

Every type:
- Follow the plan. When it cannot be followed, ask; do not choose another design in silence.
- Follow the repository's own rules first: its `AGENTS.md` or `CLAUDE.md`, its skills, its
  formatter and its commit message style. A rule there that this flow forbids (a push, a second
  commit) does not apply.
- Write the tests the plan names. A test checks behaviour, with expected values worked out by
  hand, not computed by the code under test.
- Run the verify command yourself before you submit.
- The commit message says what changed and why, in the repository's style.

`fix`: first run the new test on the old code and see it fail for the reason the plan gives.
`refactor`: no behaviour changes; the existing tests pass unchanged.
`perf`: measure before and after as the plan says, and write both numbers and the command into
`out/perf.md`.

## review

Every type, a High point is:
- A done criterion the result does not meet, or one that no test and no check of yours covers.
- A bug the change adds.
- A change the plan does not ask for.
- A test that cannot fail: it checks a mock, repeats the code's own computation, or only checks
  that nothing raises.
- A test of the base that was deleted, skipped or weakened without the plan saying so.
- For a plan: a done criterion that cannot be observed from outside, a verify command that would
  pass with the criteria unmet, or a change that does not fit the code it connects to.

`fix`: the new test does not fail on the old code.
`refactor`: behaviour changed, or an existing test had to change.
`perf`: `out/perf.md` is missing, or its numbers do not reach the plan's number.

## report

What chief tells the user when the job is done: the commit and its branch, the done criteria
with how each was checked, the verify status (`pass` or `skipped`), the number of review rounds
of each step, and anything a reviewer marked Low that the user may want to know.
