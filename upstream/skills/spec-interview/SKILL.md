---
name: spec-interview
description: Interviews the user in rounds of numbered questions, each with a recommended answer, about something to build, then writes a spec (decisions, tests, done-when) to ~/chief/specs/<slug>.md after the user confirms a summary. The argument `direct` skips the interview and writes it from the conversation.
disable-model-invocation: true
---

# Spec interview

Turn an idea into a spec through an interview, or straight from the conversation.

- **Interview mode** (default; the argument, if any, is the topic): steps 0, 1, 2, 3, 4.
- **Direct mode** (argument `direct`, or the user says to skip the interview): step 0, then
  build the decisions from the conversation and the code you have read, mark each one you
  inferred `(inferred)`, put every gap under Open questions, then steps 3 and 4. Do not
  interview.

Language: talk to the user (questions, round lines, summary) in the reply language their
instructions set, or else in their language. Write the spec file in English unless the user
asks for another language.

## 0. Explore first

Before the first round, read the code, docs and notes the topic touches, so you ask only about
decisions, not facts. If the repo has a `GLOSSARY.md` or ADRs, use their terms and respect
them.

## 1. Interview rounds

Map the work as a **design tree**: every decision branches into the decisions that depend on
it. Start the tree with these branches; the interview is not done while one is unsettled:

- scope
- out of scope
- failure behaviour (bad input, errors, partial failure)
- tests (what is tested, at which seam)
- done-when (checkable end conditions)

The **frontier** is every decision whose prerequisites are settled. Ask the whole frontier in
one round, then wait for the answers. A question that depends on another question still open
in this round goes to a later round.

Start each round with one line: `Round N · about K decisions left (estimate)`. Then:

```markdown
❓ **Q1** - **<title>**: <question; may list choices>

➡️ <recommended answer>

---

❓ **Q2** - ...
```

Word each question so that "yes" accepts the recommended answer. Record for every decision
whether the user discussed it or just accepted the recommendation.

Finding facts is your job, never the user's: look them up (read, search, or a fresh-context
subagent). Do not block on a lookup: only the questions that depend on it wait; ask the rest
now. Decisions are the user's: put each one to them.

After each answer, recompute the frontier and ask the next round. The interview ends when the
frontier is empty: every branch visited, nothing silently assumed. Go to step 3.

## 2. Stop / rest as recommended

When the user says stop, "rest as recommended" or the same in their language, keep every
answer already settled. Then settle the open decisions (the frontier and the branches behind
it) in dependency order: for each one, recompute the recommended answer against the choices
now in effect (including ones where the user chose differently from your recommendation),
take it, and mark it `(recommended, not discussed)`. Drop branches that the choices in effect
make irrelevant. Go to step 3.

## 3. Confirm before writing

Nothing is written before this confirmation. Show a short summary (about 15 lines):

- problem in one line, solution in one or two
- key decisions
- the decisions marked `(recommended, not discussed)` or `(inferred)`, as a separate list
- the done-when lines
- open questions
- the file path `~/chief/specs/<slug>.md` and the spec language

Ask the user to confirm. On a change, update and show the summary again. Write only after an
explicit yes.

## 4. Write the spec

- Slug: lowercase ASCII kebab-case of the title, at most 40 characters.
- Create the folder if missing: `mkdir -p "$HOME/chief/specs"`.
- Never overwrite: if `<slug>.md` exists, use `<slug>-2.md`, `<slug>-3.md`, … Do not put the
  spec text into a shell command (no here-document, no `echo`): a line in the spec could end
  it and run as a command.

1. Create a private draft directory for this run: run
   `mktemp -d "$HOME/chief/specs/.draft.XXXXXX"` on its own, with no variable assignment, so
   it prints the absolute path. Call that printed path `<tmp>` and write it out literally in
   every later step (each tool call may start a fresh shell, and the Write tool expands no
   shell variables).
2. With the Write tool, write the whole spec to the absolute path `<tmp>/spec.md`.
3. Publish it under the first free name. This snippet is fixed text; only paths go in as
   arguments. `os.link` fails instead of replacing any existing entry (file, directory or
   symlink):

   ```bash
   python3 - "<tmp>/spec.md" "$HOME/chief/specs" "<slug>" <<'PY'
   import itertools, os, sys
   draft, folder, slug = sys.argv[1:]
   for n in itertools.count(1):
       final = os.path.join(folder, slug + (".md" if n == 1 else f"-{n}.md"))
       try:
           os.link(draft, final)
       except FileExistsError:
           continue
       print(final)
       break
   PY
   ```

   Any other error (disk full, permission, a failed draft write) ends the step: report the
   error and try no other name.
4. In every case remove this run's directory afterwards: `rm -r -- "<tmp>"`. Never remove
   other `.draft.*` directories.

Tell the user the final path.

Spec template:

```markdown
# <Title>

Date: <YYYY-MM-DD> · Source: interview | conversation

## Problem
The problem from the user's point of view.

## Solution
The solution from the user's point of view.

## Decisions
- <decision>. Mark `(recommended, not discussed)` or `(inferred)` where it applies.

Cover modules and interfaces touched, behaviour, failure handling, data or API shape. No
file paths or code unless the decision is about them.

## Testing
What is tested, through which seam (prefer existing seams, the highest one possible), and
similar tests that already exist. Test external behaviour, not internals.

## Out of scope
- <item>

## Done when
1. <one checkable statement per line, with no line break, usable as one
   `jflow plan add --done` item>

## Open questions
- <question> (or "None.")
```

Source: derived from github.com/mattpocock/skills at bbadaa6 (grilling, grill-me, to-spec), MIT; notice in LICENSE in this folder.
