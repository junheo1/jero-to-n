---
name: code
steps: plan, plan-review, test, work, work-review, exit
workspace: clone
pin: commit
exits: none, pr
types: feature, fix, refactor, perf
---

The `code` flow: the result is one commit in the job's working copy. Each section holds the
lines for every type first, then the lines for one type. Read the section of your role.

## plan

`out/plan.md` has three parts under these headings, in this order. The test session reads
`## Common` and `## Test` only; the work session reads all three.

Every type, `## Common`:
- Goal: what changes for a user of the code, in two or three sentences.
- Boundary: every entry point the change adds or changes (function, command, endpoint, file
  format): its name, inputs, outputs and errors, exact enough that a test can be written from
  it without seeing the code.
- Done criteria: a numbered list (C1, C2, ...). Each is one behaviour that can be observed
  through the boundary: for this input or call, that result. Copy the spec's criteria and add
  what they imply.

Every type, `## Test`:
- Test files: the paths the test session writes (new files, or existing test files it adds
  to). The work session does not touch them.
- Test command: one shell command, run in `repo/`, that exits 0 only when the done criteria
  hold. It runs the new tests and the existing tests of the code the change touches. Use the
  test tool the repository already uses. It is the verify command of the job. When it needs
  another machine (one of the job's nodes), it is
  `python3 "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/jflow/jflow.py" node <node> -- '<command>'`.
- Level and doubles: unit or through a real process, file or service; what may be replaced by
  a double and what must be real.
- Not testable: the criteria no test can check, and how the reviewer checks each instead.
  When no criterion can be tested, write the one line "Test: none" and why; then no test
  session runs and nothing but the review checks the result.

Every type, `## Work`:
- Changes: file by file, what changes and why. Name the existing code the change connects to.
- Design: the inner structure, where the boundary leaves a choice.
- Risks: what could break, and what is out of scope.

`feature`: every new entry point is in the boundary; one test per criterion.
`fix`: the boundary names the call that shows the bug; `## Test` names the test that fails
before the fix; `## Work` describes how to reproduce the bug and its cause.
`refactor`: `## Common` says what must stay the same; `## Test` names the existing tests that
show it and only the gaps to fill.
`perf`: `## Common` says what is measured, how, and the number to reach. The measurement is not
part of the test command; the work session reports the numbers before and after. `## Test`
names the existing tests that show the behaviour stays, and only the gaps to fill.

## test

Every type:
- Write from `## Common` and `## Test` of the plan only.
- The existing tests of the base still pass in the copy of the base with your files added,
  apart from the new tests that wait for the change.

`feature`: one new test per done criterion at least. In the copy of the base each new test
fails because the behaviour is missing.
`fix`: the test that reproduces the bug. In the copy of the base it fails for the reason the
plan gives.
`refactor`: add tests only where the existing ones do not cover a behaviour that must stay.
Every test you add passes in the copy of the base.
`perf`: as `refactor`. Write no timing test.

## work

Every type:
- Follow the plan. When it cannot be followed, ask; do not choose another design in silence.
- Follow the repository's own rules first: its `AGENTS.md` or `CLAUDE.md`, its skills, its
  formatter and its commit message style. A rule there that this flow forbids (a push, a second
  commit) does not apply.
- With a test session: its test files are not yours. Without one: write the tests the plan
  names; a test checks behaviour, with expected values worked out by hand, not computed by
  the code under test.
- Run the test command yourself before you submit.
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
- For a plan: a done criterion that cannot be observed through the boundary, a boundary too
  loose to write a test from, a test command that would pass with the criteria unmet, a
  missing part (`## Common`, `## Test`, `## Work`), or a change that does not fit the code it
  connects to.

`fix`: the new test does not fail on the old code.
`refactor`: behaviour changed, or an existing test had to change.
`perf`: `out/perf.md` is missing, or its numbers do not reach the plan's number.

## report

What chief tells the user when the job is done: the commit and its branch, the done criteria
with how each was checked, who wrote the tests (a test session, or the work session), the
verify status (`pass` or `skipped`), the number of review rounds
of each step, and anything a reviewer marked Low that the user may want to know.
