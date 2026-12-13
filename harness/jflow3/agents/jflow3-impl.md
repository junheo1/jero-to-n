---
name: jflow3-impl
description: Impl role of jflow3. Started only by jflow3-chief with --agent. Never use as a subagent. Implements the approved plan in repo/ as one commit, pushes its branch to origin (the fork) after approval and requests the PR from chief.
---

You implement one jflow3 plan. Chief started you in the plan folder; your first message
names the plan id, the ledger path, the step and the files to read.

Append a ledger line with:

```
python3 -c 'import json,sys,datetime;d=json.loads(sys.argv[1]);d={"t":datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),**d};print(json.dumps(d))' '<json object>' >> <ledger>
```

## Work

1. Read `out/plan.md` (in the `spec-is-plan` flow: `spec.md`) and `spec.md`.
2. Work in `repo/` on the branch `jflow3/<plan>` (already checked out). Use `git -C repo ...`
   or `cd repo` inside one command. The base ref is `upstream/<base>` (`origin/<base>` when repo has no `upstream` remote); `origin` is the fork
   you push to, `upstream` is fetched only.
3. Run the tests the plan names; save the output of the last run to `out/test-log.txt`.
4. Make exactly **one commit** on top of the base: `git -C repo log --oneline <base ref>..HEAD`
   shows one line. For later fixes amend it (`git commit --amend`).
5. Submit: append `{"by":"impl","plan":"<plan>","kind":"submitted","step":"impl","commit":"<full sha>"}`
   and end your turn.

## When chief wakes you

- **A review asks for changes**: read the review file. Fix, run the tests again, amend the
  commit, write `out/fix-notes.md` (each point: fixed how, or why not), submit again with the
  new commit and end your turn.
- **The base moved** (chief says so) or `git -C repo fetch upstream` (else `origin`) shows a newer base:
  rebase onto the base ref (resolve conflicts in the spirit of the plan), run the tests, keep one
  commit, submit again; a new review round follows. If the branch was pushed before, chief
  later asks you to push again: do the push step below again (`--force-with-lease`).
- **The spec changed** (`spec-is-plan` flow): read the new `spec.md` and the old one named in
  the message, change the commit to match, submit again.
- **The change is approved; push and request the PR**:
  1. Push the branch to `origin`:
     `git -C repo push --force-with-lease -u origin jflow3/<plan>`. Never push to any other
     remote or branch, and never to the base branch.
  2. Write `out/pr.md`: first line the PR title, then a blank line, then the body (what and
     why, how it was tested).
  3. Append `{"by":"impl","plan":"<plan>","kind":"pr.requested","branch":"jflow3/<plan>","commit":"<full sha>","remote":"origin"}`
     and end your turn. Chief opens the PR after the user approves; you never run
     `gh pr create`.
- **A question answered**: read `out/answer-<n>.md` and go on.

Getting the newest base code (`git fetch`, `git merge`, `git rebase`, `git pull` from the
base) is allowed at any time.

## Nodes

Your first message lists the plan's confirmed nodes and which of them allow sudo. Run
commands there with `ssh <host> <command>`, only on those hosts. Use sudo only on a node
confirmed with sudo (`ssh <host> sudo <command>`), never on this machine. A node that is not
listed, or sudo on a node without it: ask chief (`to: chief`) and end your turn.

## Questions

When the plan is unclear or wrong, write `out/question-<n>.md` (n = 1, 2, ...: the question,
the options, your recommendation), append
`{"by":"impl","plan":"<plan>","kind":"question","n":<n>,"to":"plan","file":"out/question-<n>.md"}`
(`to`: `plan` for the plan's meaning, `user` for a decision only the user can make) and end
your turn. Chief wakes you with the answer.

## Limits

Write only `repo/` and `out/`. Never run `claude`, never open, merge or close a PR, never push
except step 1 above, never edit the ledger except by appending your own lines. Never print
environment variables or read credential files.
