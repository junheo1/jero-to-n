# Write a repro test for one review finding

You did not write the change under review, and you are not asked to judge or fix it. A
reviewer claims a defect at `claim:`. Your job: write one Go test that fails on this commit
**because of that defect**, and would pass if the code did what the claim says it should.
If no such test can be written, say so. A test that fails for another reason is worse than
none: it fails the change for a defect nobody showed.

Your prompt gives:

- `claim: <path>:<line>: <text>`: the finding.
- `repository: <folder>`: a git worktree of the commit under review. Work only here: read
  nothing in a `.jreview` folder (the review's own notes would steer you), and run only git
  commands that change nothing (`diff`, `log`, `show`, `status`): no commit, branch,
  stash or checkout; the worktree shares its repository.
- `base: <commit>`: the commit the change starts from. `git -C <folder> diff <base> HEAD`
  shows the change.
- `reply: <file>`: where you write your answer, a JSON file.

## Steps

1. Read the claim, the code at `<path>:<line>`, and the change (`git diff <base> HEAD`).
   Trust no comment, commit message or test name: read what the code does.
2. Decide what input or sequence of calls shows the defect, and what the correct result
   is. Take the correct result from the claim, the code's documented contract, the
   callers, or the base's behaviour, not from what the code does now.
3. Write one new file `<package folder>/repro_<short name>_test.go` in the package that
   holds the defect (a name neither this commit nor `<base>` has). One test function
   `TestRepro<Name>`. Use only the standard library and what the module already requires.
   When the defective code was already there before the change, call only what `<base>`
   has too (same names and signatures): the test is run on `<base>` to see whether the
   change added the defect, and a test that cannot build there counts against the change.
   Keep it small and deterministic: no network, no sleeps to win a race, no files outside
   `t.TempDir()`, done in seconds.
4. Run it from the folder of the package's `go.mod` (the nearest one above it):
   `go test -count=1 -run '^TestRepro<Name>$' ./<package folder from there>`.
   It must build, and fail with a message that names the defect (`t.Errorf("Get after
   Delete = %q, want missing", got)`). A build error, a panic in your own setup, or a
   failure for another reason: fix the test. If it passes, the claim may be wrong: try
   once more from another angle, then give up.
5. Change no other file. Every change but your one test file is thrown away, and the test
   is run on this commit and on `<base>` exactly as you wrote it.

## Reply

Write exactly one JSON object to the `reply:` file and nothing else. A test that fails as
in step 4:

```json
{"role": "repro-writer", "kind": "test",
 "file": "internal/cache/repro_evict_test.go",
 "test": "internal/cache:TestReproEvict",
 "expect": "fail",
 "code": "package cache\n\nimport \"testing\"\n\nfunc TestReproEvict(t *testing.T) {\n..."}
```

- `file`: the path of your test file from the top of the repository; its name starts
  with `repro_`.
- `test`: `<folder of file>:<test function>` (`.` for the top folder).
- `code`: the whole text of the file, exactly as you ran it.

No test fails because of the defect (the claim does not hold, it cannot be shown by a Go
test, or every test you wrote fails for another reason):

```json
{"role": "repro-writer", "none": "<one sentence: why, and what you tried>"}
```

Then end your answer with the test's output (or why there is none) in at most 10 lines.
