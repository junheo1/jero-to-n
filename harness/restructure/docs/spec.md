# Feature-folder repo layout and two-way sync

Date: 2026-12-06 · Source: interview

> Superseded in part (2026-12-13): the sync described here (the outbox lists, `upstream/`,
> `offer.sh`, `receive.sh --take/--keep`) was removed. `scripts/receive.sh` now adds what the
> vault copy has and this repository lacks; see "Receive from the vault" in the root README.

## Problem

I keep my AI settings in two repositories: the company one, `ai-tools` (A), and the personal
one, `jero-to-n` (B). Between them sits a folder in my Obsidian vault, `1_jero_to_n` (C),
which carries A's content with the company parts removed. The company machine can read B
(clone, pull) but cannot push to it, so C is the only way from A to B.

Today B is a whole-tree mirror of C: `jun-harness/`, `jun-skills/` and `skills.list` are
replaced on every sync, deletions included. That fits the usual direction (A → C → B), but I
also build harness parts and skills at home, and those have to go back to A. In the current
layout they survive only through exception lists (`harness-local.list`, kept files in
`.relay-kept.sha256`, the `mac-harness/` layer), and there is no defined way back to A.

The layout is also by kind, not by feature. One feature (jflow) is spread over `agents/`,
`hooks/`, a `jflow/` folder and entries in one shared `settings.json`. The build puts
everything into `dist/` or nothing, so I cannot pick the features I want on a machine.

## Solution

Lay the repository out by feature: one folder per harness feature and one per skill. Each
machine names the features it wants in a list; one install script connects exactly those to
`~/.claude` through `dist/`. Both sync directions use the same idea, an outbox of changed
folders plus a note that describes the change: C is A's outbox towards B, and `upstream/` in
B is B's outbox towards A, which A reads with git. The new structure is applied to B only; A
adopts it on its own by reading B.

## Decisions

Top-level layout

- The top level holds `harness/`, `skills/`, `upstream/`, `scripts/`, `tools/`, `tests/`,
  plus `dist/` and `research/`, which git ignores.
- `harness/` and `skills/` hold every feature, whoever wrote it first. There is no folder split
  by owner; the newest version of a feature is the source.
- `scripts/` holds the programs a person runs. `tools/` holds the Python modules those
  programs use. `tests/` holds the tests of `scripts/` and `tools/`.
- `jun-harness/`, `jun-skills/`, `mac-harness/`, `skills.list`, `harness-local.list`,
  `.relay-kept.sha256`, `setup.sh`, `link.sh`, `sync-from-vault.sh`, `tools/merge.py` and
  `jreview/install.sh` are replaced by this structure and removed at the end of the migration.
- B holds no company content. C only ever carries content with the company parts removed, so
  B needs no company layer and no overlay mechanism.

Harness features

- `harness/<feature>/` is one feature. Inside it the Claude kinds are subfolders: `agents/`,
  `hooks/`, `rules/`, and `files/` for anything else that is placed under `~/.claude`. A
  feature may also hold a `settings.json` fragment and an `AGENTS.md` fragment.
- Everything else in the folder is not installed: `docs/` (spec, plan, review records, a
  research summary), `tests/`, `README.md`.
- `harness/core/` holds the global Claude settings that belong to no feature: the shared
  `AGENTS.md`, the base `settings.json` values, the status line, the secret and git-push guard
  hooks, the rule files. It follows the same rules as any other feature and is chosen in the
  list like any other.
- Harness features are expected to be mostly md files.

Skills

- `skills/<skill>/` is one skill, and the folder name is the skill name. The whole folder is
  the skill: it is linked as one entry. Skills are expected to be md files plus scripts.
- Skills are flat. A skill made of other skills does not contain them: all of them sit side by
  side in `skills/` and the parent names the others as required. The four sub-skills of
  `making-slides` (`outlining-talks`, `drawing-diagrams`, `building-decks`,
  `reviewing-slides`) move to the top of `skills/`.
- The sub-skills of `making-slides` reach the parent's scripts by a relative path today. That
  path is changed to the installed location of the parent, in B, and the change is offered to
  A through `upstream/`.
- A feature that has both a harness part and a skill is split: the skill in `skills/<name>/`,
  the rest in `harness/<name>/`, committed together, and the skill requires the harness part.
  jreview becomes `skills/jreview/` (`SKILL.md`, the format checker, its tests) and
  `harness/jreview/` (role prompts, reference files, the `REVIEW.md` template, its settings
  file, `docs/`). The role prompts are not registered agents: the skill starts general
  subagents and tells each to follow one role file, so they stay out of `agents/`.
- The files of `harness/jreview` are placed under `~/.claude/jreview/` and `SKILL.md` reads
  them at that path. (inferred)
- `harness/jverify/` holds `docs/` only until the tool exists; it installs nothing. (inferred)

Feature declaration

- Every folder under `harness/` and `skills/` has a small `feature.toml`: a one-line
  description and `requires`, the list of other features it needs (written as
  `harness/<name>` or `skills/<name>`).
- What is installed is decided by the fixed subfolder names, not by a long declaration.

Choosing and installing

- Each machine has a list of the features to install, outside the repository:
  `~/.config/jero-to-n/features.list`. The repository carries an example list only. Without a
  list the install script installs nothing and says how to make one.
- `dist/` is empty in git and is made by the install. `dist/.claude/` has the shape of
  `~/.claude`. It holds links into `harness/` and `skills/`, and the two generated files:
  `settings.json` (the fragments of the chosen features, deep-merged) and `AGENTS.md` (their
  fragments, joined). It holds no copies, so an edit in a feature folder is live at once and
  deleting `dist/` loses nothing. This is how A already uses its `dist/`.
- `~/.claude` is connected to `dist/` by symlinks, one per entry (`settings.json`, `hooks`,
  each skill, each agent, and so on), never by replacing `~/.claude` as a whole: that folder
  also holds session records, caches and the tool's own `skills/synced/`.
- `scripts/install.sh` does both steps, separately: `--apply` makes `dist/`; `--link [DIR]`
  makes the links in `DIR` (default `~/.claude`). The dry run is the default. `--check`
  changes nothing and reports whether `dist/` and the links match the list.
- A feature that was removed from the list is reported by the dry run and by `--check`. Its
  links are removed only with `--prune`. The script records the links it made in `dist/` and
  removes only those.
- The script runs on macOS and Ubuntu. It detects the system itself; `--os mac|ubuntu`
  overrides the detection for tests. (inferred)

Machine differences

- There are no per-machine variant folders and no kept-files list. A script inside a feature
  works on both macOS and Ubuntu.
- Values that differ per machine (tool paths, the jflow config with or without the GPT keys)
  are read from a per-machine config file outside the repository, as `making-slides` already
  does with `~/.config/making-slides/config.yaml`.
- The two kept files of `making-slides` and the `mac-harness/` jflow config are removed by
  making those features work on both systems.

Sync, A to B

- C is A's outbox: it holds the changed feature folders, an md file that describes the
  changes, and a list file with the feature names and a hash per file.
- `scripts/receive.sh` brings C into B. The dry run is the default and lists what would be
  added, changed or deleted; `--apply` writes into the work tree and commits nothing.
- Before anything is written it checks: every listed file is present with the listed hash (a
  vault that is not fully synced stops the run); no file holds a secret (B is public); the
  paths it would write have no uncommitted change; no feature was changed on both sides.

Sync, B to A

- `upstream/` is B's outbox. A reads B with git and takes what is in `upstream/`; nothing
  goes through C in this direction.
- `scripts/offer.sh <feature>` puts a feature into `upstream/`: a copy of its folder and an md
  file that describes the change. It records which version the change was based on. A copy
  that no longer equals its source is reported by the check.
- `upstream/` is emptied by hand: when I say that A has taken a feature,
  `scripts/offer.sh --clear <feature>` removes that entry and nothing else.
- How A reads `upstream/` and applies it is A's work. B only fixes the folder shape and the
  form of the change note. (inferred)

Conflicts

- A feature changed on both sides since the recorded base stops the run. Nothing is merged
  automatically and nothing is overwritten: the script shows both versions and the change
  note, and I decide.

Failure handling

- Every script plans the whole run first and changes something only when the whole plan can
  be done. A stop prints the reason and the next step, one line each.
- Install stops on: a name in the list that is no feature; a missing `requires`; two features
  that place a file at the same path; `settings.json` fragments that hold different types
  under one key; an entry in `~/.claude` that is in the way and was not made by this script.
- Receive stops on: a hash list that does not match; a secret; an uncommitted change in a
  path it would write; a conflict.
- All three scripts take the target folders as arguments, so that a test never needs the real
  home or the real C.

Research material

- A feature keeps a summary and reference links in `docs/research.md`. The full material (the
  long report, research notes, rendered pages) lives in `research/<feature>/`, which git
  ignores.
- `reports/` is left as it is in this work and is taken out of the repository in a later pull
  request. `verification/` moves to `research/jverify/`. The empty `jun-mods/` is removed.

Migration, in three pull requests

1. The new structure, the three scripts and their tests. Content moved: `harness/core` and
   the skills. The old scripts stay and the machine keeps running on them.
2. jflow and jreview move to the new structure; `mac-harness/` and the kept files go away;
   the `making-slides` sub-skill paths are fixed and offered through `upstream/`; `research/`
   is set up. jreview's own documents are updated to the new paths in this pull request.
3. The real `~/.claude` is switched to the new install, after a dry run that I approve and
   with a backup folder; then the old scripts and the old folders are deleted. The pull
   request states the commands that undo the switch.

## Testing

- The scripts are tested through their command lines against a temporary home and a temporary
  copy of the repository. No test touches the real `~/.claude` or the real C.
- The same tests run on macOS and on Ubuntu (the servers run Ubuntu). A test that applies to
  one system is marked and skipped on the other. macOS is checked on this Mac; Ubuntu is
  checked on a server and the result is reported back.
- A feature's own tests live in its folder (`tests/`). `scripts/test.sh` runs everything: the
  script tests and every feature's tests.
- Covered at least: each stop condition of install and receive leaves everything unchanged;
  choosing a subset installs only that subset; `--prune` removes only links the script made;
  `offer.sh` and `--clear`; a second `--apply` changes nothing.
- No CI is built; the tests are run by hand.
- Similar tests that exist: `tests/test_build_link.sh` (build and links) and
  `tests/test_setup.sh` (setup and sync), both on a temporary copy and test homes;
  `jreview/tests/test_install.sh`. They are the model and are replaced.

## Out of scope

- Applying the structure to A, and A's side of both sync directions.
- Codex as an install target (`~/.codex`, `~/.agents/skills`): deferred.
- Cleaning up `reports/` (a later pull request).
- Rewriting git history to remove files that were already pushed.
- The jflow problem on macOS (`/proc` is read to see whether a process is alive).
- CI.

## Done when

1. The repository top level holds `harness/`, `skills/`, `upstream/`, `scripts/`, `tools/` and `tests/`, and `jun-harness/`, `jun-skills/`, `mac-harness/` and the old scripts are gone.
2. With a `features.list` that names a subset, `install.sh --apply --link` connects only those features to `dist/` and to the config folder, and `install.sh --check` exits 0.
3. After a feature is removed from the list, `install.sh --apply --prune` removes that feature's links and no other entry.
4. Install changes nothing and exits non-zero for a list with a missing `requires`, for two features that place the same path, and for a foreign entry that is in the way.
5. `receive.sh --apply` changes nothing and exits non-zero for a hash mismatch, a secret, an uncommitted change in a written path, and a feature changed on both sides.
6. `offer.sh <feature>` creates the copy and the change note in `upstream/`, and `offer.sh --clear <feature>` removes that entry only.
7. `scripts/test.sh` passes on macOS and on Ubuntu.
8. After the real `~/.claude` is switched to the new install, `/jreview`, the jflow hooks and every skill that was installed before still work.
9. The README describes the new layout, the three scripts and both sync directions.

## Open questions

- Whether A → B syncs pause while A still writes the old layout to C, and when they resume:
  my decision, outside this spec.
- How A produces the hash list in C: A's work.
- Whether a link that points to a link (config folder → `dist/` → feature folder) is read as
  a skill was not tried; each single case below was.

## Checked on 2026-12-06

- Claude Code reads a skill in all three forms tried in a scratch project's `.claude/skills/`:
  a real folder whose `SKILL.md` is a symlink, a skill folder that is itself a symlink, and a
  plain folder. Each answered its `/name` call with its own token.
- The user-level skills on this Mac are already folder symlinks into `dist/` and work.
