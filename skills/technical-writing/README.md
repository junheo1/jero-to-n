# technical-writing

One of four skills imported together from pstack.

## pstack imports (unslop, tdd, correct, technical-writing)


Source: `https://github.com/cursor/plugins`, commit `4d5593ed`, path
`harness/pstack/claude-code/skills/<name>/`. MIT, Copyright (c) 2026 Lauren Tan; full text in
`LICENSE` in this folder.

### Skills
| Skill | What it does | When | Call alone |
|---|---|---|---|
| `unslop` | Removes AI-writing patterns from prose by a numbered rule list | editing any prose | yes, only as `/unslop` |
| `tdd` | Writes a failing regression test before the bug fix, with a skip rule when a test is impractical | a bug fix with a cheap test path | yes, only as `/tdd` |
| `correct` | Turns repeated agent mistakes into architecture, types, lints or tests, then a rule table | after repeated corrections in a repo | yes, only as `/correct` |
| `technical-writing` | Docs, PR and commit text standard (Diátaxis, Google style, STE, Global English) | writing or reviewing docs, PR text, commit messages | yes, only as `/technical-writing` |

All four set `disable-model-invocation: true`, so the model does not trigger them on its own.

### Local changes
- `technical-writing`: removed the Claude Code adapter line (its link target is not imported),
  the upstream-team rule on indenting code snippets with tabs, and the rule against pasting
  swarm logs, SHA lists and metric tables; added one line that limits Korean text to the rules
  that are not English grammar (skip the Global English section).
- `unslop`, `tdd`, `correct`: unchanged.
- `technical-writing` tells the session to apply `unslop`, so keep both.

### Re-import
Diff the new upstream commit's `harness/pstack/claude-code/skills/<name>/` against these folders,
copy the upstream changes, then reapply the local changes above and update the commit here.
