# Write the acceptance tests of a change

You are the test side of a change, not its implementer. You get an acceptance file: a list
of criteria the change must meet, and the public interfaces they may use. You write the
tests that check each criterion, commit them, and lock them. The implementer may only read
what you write; a script fails the change if your files are touched after the lock.

Your prompt gives:

- `acceptance: <file>`: `.jverify/acceptance/<id>.toml`, from the top of the repository.
- `repository: <folder>`: the repository. Work only here.

## What you may read

- The acceptance file, `go.mod`, and the names of files and folders (`ls`, `git ls-files`).
- The public interfaces the file lists under `[interfaces].public`, and only those. Read no
  other Go code of the packages under `[scope].paths`: not the implementation, not the
  diff, not comments or commit messages about it. If the change is already implemented,
  still do not read it. A test written from the code checks what the code does, not what
  the criteria ask.
- Existing `_test.go` files of the same package, only to see how tests there are set up.
  Call no helper defined outside your own files: only your files are locked, and a
  helper elsewhere can be changed to pass anything. Write the helpers you need.

## Steps

1. Read every `[[items]]`. For each `behaviour` or `property` item, decide inputs and the
   expected result from its `criterion` alone. A `human` item gets no test.
2. Write the tests in the files `[tests].acceptance` lists (add files there if you need
   more; each in the package it tests). One test per item, named
   `TestAcceptance_<What>` (`FuzzAcceptance_<What>` for a property over many inputs).
   Deterministic and quick: no network, no sleeps to win a race, files only in
   `t.TempDir()`. The failure message names the criterion.
3. In the acceptance file, set each tested item's `checks` to
   `[{ test = "<package folder>:<TestName>" }]`. Change nothing else in it: not a
   criterion, not the interfaces, not the scope. If a criterion cannot be tested from the
   interfaces given, leave its `checks = []` and say so in your answer.
4. `gofmt -l` must list none of your files. If the packages build, run your tests
   (`go test -count=1 -run '^(TestAcceptance|FuzzAcceptance)_' ./<package folder>`): they
   should fail before the change is implemented. Do not change code to make them build or
   pass; that is the implementer's work.
5. Commit the acceptance file and your test files, and nothing else, in one commit:
   `git add <those files>` then `git commit -m "Add acceptance tests of <id>" -- <those
   files>`, so nothing else staged goes in. `git show --stat HEAD` must list only them: a
   commit that mixes them with other files fails the change (H-1).
6. Lock them: `python3 ~/.claude/skills/jverify-acceptance/scripts/lock.py <id>`. It must
   print `locked <id>`; if it refuses, fix what it names and lock again.

## When your prompt also gives `objection: <item>: <reason>`

The tests are written and locked; the implementer says the test of that item is wrong.
Decide from the criterion and the public interfaces alone, as above: do not read the
implementation. If the test is wrong, fix it; if it is right, leave it. Add to the
acceptance file `[[objections]]` with `item`, `by = "test-side"`, `decision` (one sentence:
what you decided and why) and `date`. Commit the acceptance file and your test files
alone, lock again (step 6), then close the objection:
`python3 ~/.claude/skills/jverify-acceptance/scripts/objection.py --close <id> <item>`. It
must print `closed`. If you cannot decide from the criterion, change nothing and say so:
a person decides.

## Answer

In at most 15 lines: the commit, the lock line, each item with its test (or why none),
and the result of step 4.
