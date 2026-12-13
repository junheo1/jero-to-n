# spec-interview

## mattpocock import


Source: `https://github.com/mattpocock/skills`, commit `bbadaa6`, paths
`skills/productivity/grilling/SKILL.md`, `skills/productivity/grill-me/SKILL.md` and
`skills/engineering/to-spec/SKILL.md`. MIT, Copyright (c) 2026 Matt Pocock; full text in
`LICENSE` in this folder.

### Skills
| Skill | What it does | When | Call alone |
|---|---|---|---|
| `spec-interview` | Interviews the user in rounds and writes a spec to `~/chief/specs/<slug>.md` (or writes it straight from the conversation with `direct`) | before planning something to build | yes, only as `/spec-interview` |

It sets `disable-model-invocation: true`: it runs a long interview and writes a file outside
the repo, so it starts only when the user asks. It calls no other skill.

### Local changes
- Merged `grilling` (interview engine), `grill-me` (entry) and `to-spec` (spec template) into
  one self-contained file.
- Dropped from `to-spec`: the issue-tracker publish and its label, `/setup-matt-pocock-skills`,
  the mandatory glossary/ADR step (kept as "follow `GLOSSARY.md`/ADRs if present"), the long
  user-story list and the separate seam-confirmation step.
- Added: a seed checklist (scope, out of scope, failure behaviour, tests, done-when), a
  remaining-decisions estimate per round, the stop / rest-as-recommended exit, a confirmation
  gate before any write, a no-overwrite write to `~/chief/specs/<slug>.md` (private `mktemp -d`
  draft, `os.link` publish with a numeric suffix), the done-when section and a language rule.

### Re-import
Diff the three upstream files at a new commit against the old commit, port the upstream
changes into `spec-interview/SKILL.md`, keep the local changes above and update the commit here
and in the source line at the end of `SKILL.md`.
