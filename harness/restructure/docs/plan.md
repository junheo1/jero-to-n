# Feature-folder layout and two-way sync: implementation plan

Date: 2026-12-06 · Implements: `spec.md` in this folder (fixed; its decisions are not reopened)
· Repository: `jero-to-n` (B), branch `main` at `6f1b77e` · Status: **revision 2**, after
`plan-review.md` (verdict fix: 2 High, 14 Medium, 10 Low, 7 questions). The user chose the
reviewer's recommended option for every finding and question; section 9 maps each finding to
what changed. Departures from the spec are listed in section 8 for the user.

Facts below cite `file:line` as checked on 2026-12-06. "Not checked" marks what was not.

## 0. Starting state that shapes the plan

- Local `main` is 3 commits ahead of `origin/main` and 0 behind: `e6cb533`, `f895b75` and the
  merge `6f1b77e` (`git rev-list --left-right --count origin/main...main` = `0 3`). PR 1
  starts from local `main`; before PR 1 is pushed, the user pushes local `main` (a
  fast-forward), else PR 1's description lists the three commits it carries. PR 2 starts from
  `main` after PR 1 is merged; PR 3 from `main` after PR 2.
- `~/.claude` is linked per entry into `<repo>/dist/.claude/` with absolute links:
  `AGENTS.md`, `CLAUDE.md`, `settings.json`, `hooks`, `rules`, `jflow`,
  `statusline-command.sh`, `statusline.conf`, `ccusage-cache.sh`, one link per agent (8) in
  `agents/`, one per skill (10) in `skills/`; `skills/synced/` is the tool's own. jreview is
  not installed. `~/.config/jflow/` and `~/.config/jero-to-n/` do not exist.
- Today's `dist/` holds copies made by `tools/merge.py`. **Three** of its files were changed
  after the build (`python3 tools/distctl.py verify dist` → `changed:` for
  `.claude/ccusage-cache.sh`, `.claude/settings.json`, `.claude/statusline-command.sh`; the
  two scripts have mtime 2026-12-05 19:40). In `settings.json`: `"model": "fable"`
  (`dist/.claude/settings.json:156`; source `"opus"`, `jun-harness/claude/settings.json:179`)
  and an added `"agentPushNotifEnabled": true` (`:256`). What rewrote the two scripts: not
  known (section 8). PR 3 decides each file on purpose (step 3.2).
- Claude Code resolved the `@AGENTS.md` import of `~/.claude/CLAUDE.md` against the link
  target's folder: this session's instruction list names
  `/Users/jun/Documents/jero-to-n/dist/.claude/AGENTS.md`. Whether that is the general rule:
  not checked; the plan does not depend on it (choice 6, step 1.0).
- jflow is off on this Mac (no `~/.config/jflow/config.json`; lookup
  `jun-harness/claude/hooks/jflow_hooklib.py:44-46`).
- `python3` is `/usr/bin/python3` 3.9.6 (no `tomllib`), bash 3.2.57; `shellcheck` and `pytest`
  8.4.2 are installed; no Python linter. Ubuntu server versions and tools: not checked.
- `jun-harness/jverify/` (untracked, about 190 files and growing) and `verification/` are
  untracked. jverify is being written now and holds code, `agents/`, `rules/`, `skills/`.
  `nonexistent/` at the top is junk from a run with `HOME=nonexistent`.

## 1. What gets built

```
harness/
  core/        feature.toml AGENTS.md settings.json hooks/ rules/ files/ tests/run.sh
  jflow/       feature.toml settings.json agents/ hooks/ files/jflow/ README.md tests/run.sh
  jreview/     feature.toml files/jreview/{settings.yaml,roles/,references/,templates/} docs/ README.md
  jverify/     feature.toml README.md docs/ (incl. docs/research.md)   installs nothing
  restructure/ feature.toml docs/{spec,plan,plan-review}.md            installs nothing
skills/
  making-slides/ outlining-talks/ drawing-diagrams/ building-decks/ reviewing-slides/
  correct/ tdd/ technical-writing/ unslop/ spec-interview/ jreview/   (each with feature.toml)
upstream/    README.md BASES  (+ <kind>/<name>/ and <kind>/<name>.md per offered feature)
scripts/     install.sh receive.sh offer.sh test.sh features.list.example
tools/       distctl.py srcfiles.py features.py settings_merge.py treehash.py outbox.py
             secretscan.py installer.py syncer.py snapshot.py
tests/       lib.sh test_install.sh test_receive.sh test_offer.sh test_tools.py
dist/        git-ignored, made by install.sh
research/    git-ignored: research/jverify/ (was verification/)
reports/     unchanged (a later pull request)
```

### Mapping of current files

| Current path | New path |
|---|---|
| `jun-harness/AGENTS.md` | `harness/core/AGENTS.md` |
| `jun-harness/claude/settings.json` | split: `harness/core/settings.json`, `harness/jflow/settings.json` (choice 3) |
| `jun-harness/claude/hooks/secret_guard.py`, `git_push_guard.py` | `harness/core/hooks/` |
| `jun-harness/claude/hooks/jflow_{guard,prompt,session,stop,stopfail}.py` | `harness/jflow/hooks/`, unchanged |
| `jun-harness/claude/hooks/jflow_hooklib.py` | `harness/jflow/hooks/`, **changed**: library lookup (choice 12) |
| `jun-harness/claude/agents/jflow-*.md` (8) | `harness/jflow/agents/` |
| `jun-harness/claude/rules/scripts.md` | `harness/core/rules/scripts.md` |
| `jun-harness/claude/statusline-command.sh`, `statusline.conf`, `ccusage-cache.sh` | `harness/core/files/` (the version the user picks in step 3.2) |
| generated `dist/.claude/CLAUDE.md` (`@AGENTS.md`) | generated link `dist/.claude/CLAUDE.md -> AGENTS.md` (choice 6) |
| `jun-harness/claude/jflow/**` | `harness/jflow/files/jflow/**`, unchanged |
| `mac-harness/claude/jflow/config.mac.json` | removed in PR 3; per-machine `~/.config/jflow/config.json` (choice 18) |
| `jun-harness/jreview/SKILL.md`, `bin/check_findings.py` | `skills/jreview/` (SKILL.md paths changed, choice 14) |
| `jun-harness/jreview/tests/{test_check_findings.py,fixtures/,fake-codex/}` | `skills/jreview/tests/` |
| `jun-harness/jreview/tests/make_scratch.sh` | `skills/jreview/tests/`, **changed**: settings source (step 2.2) |
| `jun-harness/jreview/install.sh`, `tests/test_install.sh` | removed |
| `jun-harness/jreview/{settings.yaml,roles/,references/,templates/}` | `harness/jreview/files/jreview/` → `~/.claude/jreview/` |
| `jun-harness/jreview/{spec,plan,plan-review*,impl-review*}.md` | `harness/jreview/docs/` |
| `jun-harness/jreview/README.md` | `harness/jreview/README.md` (paths updated) |
| `jun-harness/jverify/{spec,design,plan,plan-review*}.md`, `README.md` | `harness/jverify/docs/`, `harness/jverify/README.md` |
| `jun-harness/jverify/` tool folders (in progress) | placed by the jverify work (choice 17; section 8) |
| `jun-skills/{correct,tdd,technical-writing,unslop,spec-interview}/` | `skills/<same>/` |
| `jun-skills/making-slides/` without `skills/` | `skills/making-slides/` (stale paths fixed, step 2.3) |
| `jun-skills/making-slides/skills/<sub>/` (4) | `skills/<sub>/` |
| `jun-skills/THIRD_PARTY/pstack-LICENSE` | `skills/{unslop,tdd,correct,technical-writing}/LICENSE` |
| `jun-skills/THIRD_PARTY/mattpocock-LICENSE` | `skills/spec-interview/LICENSE` (its `SKILL.md:161` updated) |
| `jun-skills/README.md` | making-slides part → `skills/making-slides/README.md`; import parts → each imported skill's `README.md`; "Working rules" (A's `update.sh`) dropped |
| `skills.list`, `harness-local.list`, `.relay-kept.sha256`, `.relay-scripts.sha256` | removed in PR 3 |
| `setup.sh`, `link.sh` → `scripts/install.sh`; `sync-from-vault.sh` → `scripts/receive.sh` | old ones removed in PR 3 |
| `tools/distctl.py`, `tools/srcfiles.py` | kept; distctl gains functions, its constants stay (choice 15) |
| `tools/merge.py`, `tools/layers.py`, `tools/localdirs.py` | removed in PR 3 |
| `tests/test_build_link.sh`, `tests/test_setup.sh` | removed in PR 3 |
| `reports/` | unchanged |
| `verification/` | `research/jverify/` (git-ignored); summary in `harness/jverify/docs/research.md` |
| `jun-mods/` (empty), `nonexistent/`, `dist.replaced-20261130-084240/` | removed by hand (listed to the user first) |
| `docs/restructure/{spec,plan,plan-review}.md` | `harness/restructure/docs/` in PR 1 |

## 2. Choices this plan makes

1. **`feature.toml`.** Exactly two lines, both required: `description = "<one line>"` and
   `requires = ["harness/<name>", ...]` (may be `[]`, one line). One strict parser in
   `tools/features.py` on every system (no `tomllib`, so Mac 3.9 and Ubuntu 3.11+ give the
   same result); `tests/test_tools.py` cross-checks with `tomllib` where present. Comments,
   other keys, other quoting or multi-line arrays stop install. Names match
   `^(harness|skill)/[a-z0-9]+(-[a-z0-9]+)*$`. Requires are checked for presence only;
   cycles are allowed (making-slides and its sub-skills).
2. **Installed parts.** In `harness/<f>/`: `agents/`, `hooks/`, `rules/`, `files/`,
   `settings.json`, `AGENTS.md`. Not installed: `docs/`, `tests/`, `README.md`,
   `feature.toml`. Any other top-level name stops install (`scripts.md:24`). `skills/<s>/`:
   the whole folder, one link.
3. **Split of `settings.json`.** `harness/jflow/settings.json`: the third `hooks.PreToolUse`
   item (`jflow_guard.py`, `jun-harness/claude/settings.json:213-222`) and the whole
   `SessionStart`, `Stop`, `UserPromptSubmit`, `StopFailure` arrays (224-267).
   `harness/core/settings.json`: all else (lines 1-190, 269-271) and the first two
   `PreToolUse` items (193-212). `worktree.bgIsolation` stays in core (its link to jflow: not
   checked).
4. **Merge rules.** Fragments merge in `features.list` order: objects by key; arrays
   concatenated, duplicates (same JSON, sorted keys) dropped, order kept (as
   `tools/merge.py:86-104`). Different types under one key stop install (spec). A scalar set
   to different values by two fragments also stops install (section 8). The example list
   says that list order decides array order (core before jflow gives today's `PreToolUse`)
   and that `requires` does not order anything. Output: JSON, `indent=2`, newline at end.
5. **`AGENTS.md` join.** `features.list` order; first line
   `<!-- generated by scripts/install.sh; edit the fragments -->`; each fragment preceded by
   `<!-- harness/<name>/AGENTS.md -->`; one blank line between. A skill's own `AGENTS.md` is
   part of the linked skill only.
6. **`CLAUDE.md`.** Whenever install generates `dist/.claude/AGENTS.md`, it also makes the
   relative link `dist/.claude/CLAUDE.md -> AGENTS.md`. Claude Code then reads the joined text
   as `CLAUDE.md` itself, with no `@` import, so it does not matter which folder an import
   would be resolved against (H2). The link `~/.claude/AGENTS.md` stays (adopted as today).
   Step 1.0 tests this before anything relies on it. Section 8 lists it as a departure (a
   third entry beside the two generated files).
7. **`features.list`.** `~/.config/jero-to-n/features.list` (`--list FILE` overrides). One
   feature per line, `harness/<name>` or `skills/<name>`; `#` comments; blank lines ignored. A
   duplicate, unknown name or odd character stops. No list: `install: no feature list at
   <path>` / `next: cp scripts/features.list.example <path>`, exit 1, nothing changed.
8. **What `dist/` holds.**
   ```
   dist/FEATURES          first line "# made by scripts/install.sh v1"; installed features in order
   dist/LINKS             links made or adopted in config folders (choice 9)
   dist/MANIFEST          distctl format over dist/.claude only: f:<sha256> or l:<target>
   dist/.claude/settings.json, AGENTS.md         generated files
   dist/.claude/CLAUDE.md -> AGENTS.md           generated link
   dist/.claude/{agents,hooks,rules}/<entry> -> <rel>/harness/<f>/{agents,hooks,rules}/<entry>
   dist/.claude/skills/<name>                -> <rel>/skills/<name>
   dist/.claude/<top entry of files/>        -> <rel>/harness/<f>/files/<entry>
   ```
   `<rel>` is computed with `os.path.relpath` between the real paths (`realpath`) of the link's
   folder and the target, so any `--dist` works, inside or outside the repository, and
   `/var` versus `/private/var` on macOS does not matter (M6). `--check` resolves every link
   and reports one that does not resolve.
9. **`dist/LINKS`.** One line per link in a config folder: `<owner>\t<link path>\t<target>`;
   `<owner>` is the feature, or `-` for shared entries (`hooks`, `rules`, `settings.json`,
   `AGENTS.md`, `CLAUDE.md`). A link whose target already equals the planned one is adopted
   (recorded, unchanged). `--prune` removes a recorded link only when its target entry is no
   longer in the planned `dist/` and the link still points at the recorded target; so a
   shared `hooks` link stays while any listed feature has hooks. `--check` and `--prune` act
   only on lines whose link path lies under the given DIR. `LINKS` and `FEATURES` are outside
   `MANIFEST`; `--link` rewrites `LINKS` only; `--apply` copies `LINKS` into the new build
   before the swap. If `dist/` is deleted, `--check` reports links into this `dist/` that are
   not recorded as "unrecorded", with the `rm` line to run by hand.
10. **Links in the config folder.** One link per top entry of `dist/.claude`, except
    `agents/` and `skills/`, which stay real folders with one link per item (as
    `link.sh:143`).
11. **Where `files/` lands.** `harness/<f>/files/<path>` appears at `~/.claude/<path>`; the
    linked unit is the top entry (`files/jflow` → `~/.claude/jflow`). Reserved names in
    `files/`: `agents`, `hooks`, `rules`, `skills`, `settings.json`, `AGENTS.md`,
    `CLAUDE.md`. The same top entry from two features, the same name in `hooks/`, `rules/` or
    `agents/`, or a skill name twice stops install; names compare case-folded on both
    systems.
12. **Hook commands and the jflow library.** Commands name the installed path, as today:
    `python3 "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/hooks/<file>"`. `tests/test_tools.py` checks
    every command under `hooks.*` (not `statusLine`) of a feature's `settings.json` names a
    `hooks/<file>` of the same feature that exists. jflow hooks find `jflow_hooklib.py` via
    `realpath(__file__)` (`jflow_guard.py:54`), which works. But `jflow_hooklib.py:19-22` sets
    `LIB`, `JFLOW_BIN`, `MD_FORMAT` from `HERE/../jflow/...`; in the new layout that is
    `harness/jflow/jflow/`, which does not exist, and `run()` (`:148-155`) turns the import
    error into exit 0, silently disabling every jflow gate (H1). Change: use `HERE/../jflow`
    when it is a folder, else `HERE/../files/jflow` (right in A's old and B's new layout). It
    is offered to A (step 2.4). `install.sh --check` also reports a hook command whose file
    is missing under `DIR/hooks` (M11).
13. **making-slides sub-skills.** `<bundle>` = `realpath <this dir>/../..`
    (`{building-decks,drawing-diagrams,reviewing-slides}/SKILL.md:8`) becomes
    "`<bundle>` = `${CLAUDE_CONFIG_DIR:-~/.claude}/skills/making-slides`". Bare
    `scripts/make_sample_profile.py` (`building-decks/SKILL.md:17`,
    `reference/profile-format.md:46`) becomes `<bundle>/scripts/...`. Other stale paths after
    flattening: `making-slides/scripts/build_deck.py:7`, `scripts/make_sample_profile.py:7`,
    `slidekit/config.py:48` (`skills/building-decks/...` → `the building-decks skill`).
    Tests: `test_skill_meta.py:9` globs `skills/*/SKILL.md` → the four sibling folders
    `ROOT.parent / <name>`; `test_portable.py` scans `BUNDLE.rglob` → also scans those four
    folders, so they keep their forbidden-word and path checks. Each sub-skill requires
    `skills/making-slides`; making-slides requires the four.
14. **jreview paths.** `SKILL.md` section 0 (`jun-harness/jreview/SKILL.md:13-17`) adds
    `<jr>` = `${CLAUDE_CONFIG_DIR:-~/.claude}/jreview`. Paths starting with `roles/`,
    `references/`, `templates/`, `settings.yaml` become `<jr>/...` (lines 16, 25, 36, 48, 63,
    67, 79, 80, 93, 105, 108, 126, 133, 136, 152, 155, 204); `bin/` stays under `<skill>`
    (line 200; `test_check_findings.py:10-11` uses `../bin`, still right). `skills/jreview`
    requires `harness/jreview`. Role files stay out of `agents/` (spec).
15. **`tools/` reuse.** `srcfiles.py` as is. `distctl.py`: its constants (`HEADER_PREFIX`,
    `HEADER`, `distctl.py:32-33`) and `is_generated` stay as they are, because `merge.py`
    writes them into `AGENTS.md`, `CLAUDE.md`, `MANIFEST` (`merge.py:71, 108, 240`) and the
    old `setup.sh` must give the same result in PR 1-2 (M10). New functions are added
    beside them: `scan` and `write_manifest` take the header as an argument, plus
    `is_install_dist()` (true only when `dist/FEATURES` starts with the install marker). The
    new installer treats any other non-empty `dist/` as "not made by install.sh" and stops;
    the old prefix never counts as its own (M4). `merge.deep_merge` is copied into
    `settings_merge.py` with the scalar rule. `merge.py`, `layers.py`, `localdirs.py` are
    dropped in PR 3. Path and case checks of `link.sh:80-140` are rewritten in
    `installer.py`; the secret scan of `sync-from-vault.sh:224-257` moves to `secretscan.py`
    (imports `harness/core/hooks/secret_guard.py`, never prints the match).
16. **Generated files changed through a link.** `--apply` compares `dist/.claude` with
    `MANIFEST`. A changed `settings.json` or `AGENTS.md` is copied to
    `~/.config/jero-to-n/replaced/<yyyymmdd-HHMMSS>/` (outside `dist/`), its diff is shown
    in the dry run, and the run says `install: <file> was changed by a tool; copy kept at
    <path>; move wanted values into a fragment`. Other files are links into the work tree, so a
    tool that writes through them changes `harness/` or `skills/` and `git status` shows it.
    Any other difference in `dist/` stops install.
17. **jverify.** `harness/jverify/` gets `feature.toml`, `README.md`, `docs/` (incl.
    `research.md`: summary of and pointer to `research/jverify/`). Its in-progress tool
    folders are placed by the jverify work (section 8). It is left out of the example list;
    `scripts/test.sh` runs feature tests only through `tests/run.sh`, which it lacks.
18. **Per-machine config.** jflow reads `$JFLOW_CONFIG`, else `~/.config/jflow/config.json`.
    `harness/jflow/README.md` gives the command that writes a machine's file from
    `files/jflow/config.json` as a real file: drop `codex_bin`, `gpt_root`, `gpt_session`,
    `gpt_models`, `slots.gpt`, and set `slots.claude` to the machine's value (this Mac: 6, as
    `config.mac.json`; the server file says 10). making-slides reads
    `~/.config/making-slides/config.yaml`. The two kept files already work on both systems
    (`render_figure.py:55`, `text_figure.py:23-26`) and are offered to A (step 2.4).
19. **Install command lines.**
    ```
    scripts/install.sh [--dry-run] [--apply] [--link [DIR]] [--prune] [--list FILE] [--dist DIR] [--os mac|ubuntu]
    scripts/install.sh --check [--link [DIR]] [--list FILE] [--dist DIR] [--os mac|ubuntu]
    ```
    Neither `--apply` nor `--link`: dry run of both against the default DIR. `--dry-run`
    with any action shows its plan only. `--apply` builds `dist/` (into a sibling temp folder,
    then swap); `--link [DIR]` makes links in DIR (default `$CLAUDE_CONFIG_DIR`, else
    `~/.claude`; DIR is taken when the next word does not start with `-`); `--link` alone
    needs a `dist/` that matches the list. `--prune` per choice 9. `--check` checks `dist/`
    against the list and, with `--link`, the links (target, resolution, hook files); without
    `--link` it checks `dist/` only. A dry run prints the whole plan even when it would stop,
    then each stop with its next step (for "in the way": the `mv` line into a backup
    folder, replacing the old `--backup-existing`). `--os` only sets the system name printed,
    exported as `JERO_OS` to feature tests and used to skip marked tests; install itself
    behaves the same on both. Detection: Darwin → mac, any Linux → ubuntu (a note names a
    non-Ubuntu Linux). Exit: 0 done, nothing to do, or `--check` matches; 1 stop (nothing
    changed) or `--check` difference; 2 usage. A dry run whose plan would stop exits 1.
20. **Receive command lines.**
    ```
    scripts/receive.sh [--apply] [--from DIR] [--repo DIR]
    scripts/receive.sh --apply --take <kind>/<name> [--from DIR] [--repo DIR]
    scripts/receive.sh --apply --keep <kind>/<name> [--from DIR] [--repo DIR]
    ```
    `--from` defaults to `$JERO_RELAY`. `--take` writes C's version of one feature after a
    conflict (all checks except the conflict still apply); `--keep` writes nothing in the
    feature and records C's tree in `BASES` as seen. After `--apply` the last line says
    `next: review git diff; scripts/install.sh --apply` (settings change only on the next
    `--apply`; hooks, agents and skills are live at once). Exit 0/1/2.
21. **Offer command lines.**
    ```
    scripts/offer.sh [--dry-run] <kind>/<name> [--note FILE] [--repo DIR]
    scripts/offer.sh --clear <kind>/<name> [--repo DIR]
    scripts/offer.sh --check [--repo DIR]
    ```
    Before copying: the secret scan over the feature; an untracked file in the feature
    (`git ls-files --others --exclude-standard`) stops with its name (M9). A new note's body is
    `TODO: describe the change`; a second offer keeps the body and updates `date`, `source`,
    `base`, `tree` only; `--note FILE` replaces the body. `--check` fails while a note holds
    `TODO` or a copy's tree differs from its source. `--clear` removes the two paths and sets
    the feature's `BASES` line to the offered `tree` (section 8). Exit 0/1/2.
22. **Test command line.** `scripts/test.sh [--os mac|ubuntu] [--only scripts|features|<kind>/<name>]`.
    Runs, in order: `shellcheck -x -S style scripts/*.sh tests/*.sh` (missing: printed as
    skipped); `python3 -m py_compile` on `tools/*.py` and `pyflakes` when installed; a secret
    scan over `harness/ skills/ upstream/`; `python3 -m unittest tests/test_tools.py`;
    `tests/test_install.sh`, `test_receive.sh`, `test_offer.sh` (named, not a glob: the old
    `test_build_link.sh` and `test_setup.sh` are not run; in PR 1-2 also
    `tests/test_migration.sh`); then each feature's `tests/run.sh` (0 pass, 77 skipped with a
    reason, other fail). Exit 0 when nothing failed, 1 otherwise, 2 usage.
23. **Tree hash** (`tools/treehash.py`). sha256 over lines `<sha256 of file>  <path in the
    feature>\n`, sorted bytewise, files only, skipping `.DS_Store`, `__pycache__/`, `*.pyc`,
    and in B what git ignores (`srcfiles.py`). The exec bit is not hashed.
24. **Hash list in C** (`C/outbox.list`), beside the changed feature folders and
    `C/CHANGES.md`:
    ```
    # jero-to-n outbox v1
    feature harness/jflow base <tree hash|none>
    <sha256>  harness/jflow/hooks/jflow_guard.py
    delete skills/old-skill base <tree hash>
    # digest sha256:<hash of every line above>
    ```
    A missing or wrong digest line means a half-synced list (L9). File lines belong to the
    feature line above. Stops ("vault not fully synced" or "unsafe path"): a listed file
    missing or with another hash; an unlisted file inside a listed feature (`.DS_Store`
    aside); two paths equal case-folded; a path that is absolute, holds `..`, or is not under
    `^(harness|skill)/<name>/`; a symlink anywhere in C's feature folders; a non-ASCII name; a
    written path whose parent in B is a symlink; a path B's git ignores (M8). A file starting
    with `#!` is made executable after writing. `tools/treehash.py --list <folder>...` prints
    the lines, so A can use B's tool.
25. **Change note.** `upstream/<kind>/<name>.md`, and one `## <kind>/<name>` section per
    feature in `C/CHANGES.md` (missing section: a warning):
    ```
    # <kind>/<name>
    from: B | A
    date: YYYY-MM-DD
    source: <short commit of the source repo>[-dirty]
    base: <tree hash> | none
    tree: <tree hash of the copy>
    ## Change
    <what changed and why>
    ## Check
    <how to see it works>
    ```
26. **Base and "changed on both sides".** `base` means: the tree of this feature that both
    repositories last agreed on (B last received it from A, or A last took it from B). It is
    written down in `upstream/README.md`. `upstream/BASES` lines `<kind>/<name>  <tree hash>
    <date>` are written by `receive.sh --apply` (taken, equal, `--take`, `--keep`) and by
    `offer.sh --clear`. Receive, per feature line in C:
    no folder in B → add; C tree = B tree → record in `BASES`, nothing to write;
    C tree = `BASES` entry → already received, nothing (M7); B tree = C's `base` or the
    `BASES` entry → take C; else changed on both sides → stop: reason line, next-step line
    (`next: compare below, then receive.sh --apply --take <f>, or --keep <f>`), `diff -ru`
    of the two folders, the `CHANGES.md` section. Per `delete` line: no folder in B → nothing;
    B tree = its `base` or `BASES` → delete; else conflict as above. Nothing is merged.
27. **`upstream/` layout.** `upstream/README.md`, `upstream/BASES`, and per offered feature
    `upstream/<kind>/<name>/` (the files `srcfiles.py` lists) and `upstream/<kind>/<name>.md`.
28. **macOS and Ubuntu.** Bash parses arguments, detects the system, calls Python 3.9+; file
    work, hashing, copying and path checks are Python (no `sed -i`, `stat`, `readlink -f`,
    `shasum`, `find -printf` differences). Bash 3.2: no associative arrays or `mapfile`; empty
    arrays as `${a[@]+"${a[@]}"}` (`setup.sh:206`). Names compare case-folded; paths as
    `env pwd -P` gives them (`setup.sh:25-27`); `.DS_Store`, `__pycache__`, `*.pyc` never
    sources. Tests copy with Python, not `rsync` (macOS `openrsync`: not checked). The `dist/`
    swap is atomic on Linux (`distctl` `_exchange`), two renames on macOS.
29. **Feature tests.** `harness/core/tests/run.sh`: the two guard hooks on sample input; the
    secret sample is joined from pieces at run time, so no file holds one (L5).
    `harness/jflow/tests/run.sh`: in a temp install, from `$H/.claude/hooks`,
    `import jflow_hooklib as H` and assert `os.path.isdir(H.LIB)`,
    `os.path.isfile(H.JFLOW_BIN)`, `os.path.isfile(H.MD_FORMAT)` and that `H.lib()` returns;
    then, with a test `JFLOW_CONFIG` and a session marker made the way `jflow_session.py`
    makes one (read before writing the test), `jflow_guard.py` blocks one write outside its
    limits with exit 2. `skills/making-slides/tests/run.sh`: pytest with `cfg.py python`, 77
    when unset. `skills/jreview/tests/run.sh`: pytest on `test_check_findings.py`, 77 without
    pytest.

## 3. Common rules for the steps

- Every step ends with a check that can fail. Script steps write the test first and see it
  fail. Each script step passes `shellcheck -x -S style scripts/*.sh tests/*.sh` with no
  output and `python3 -m py_compile tools/*.py`.
- "Snapshot" means `python3 tools/snapshot.py <dir>...`: one line per path with inode,
  `mtime_ns`, mode, sha256 or link target. "Unchanged" means two snapshots are identical. It
  covers `dist`, the whole temp home (incl. `.config/jero-to-n/replaced`) and the repo copy.
- `tests/lib.sh` copies only `harness skill upstream scripts tools tests` and the old
  `jun-*`/`mac-harness`/lists needed by migration tests (not `nonexistent`, `verification`,
  `reports`, `dist*`, untracked jverify); `git init` with
  `git -c user.name=t -c user.email=t@t commit`.
- Nothing touches the real `~/.claude`, `~/.config` or C before step 3.6 (`scripts.md:51-54`).
  Trials pass `--dist`, `--link`, `--list` with temp folders (`T=$(mktemp -d)`).

## 4. Steps

### Pull request 1: structure, three scripts, tests; core and skills copied

Old folders stay untouched; the machine keeps running on today's `dist/` and the old scripts.
New folders are copies, so the old build is unaffected.

1.0 **Probe Claude Code's reading of links** (before anything relies on it; H2 and the spec's
open question). By the implementer or user, not by a script. Scratch project `P`, temp `T`:
`$T/AGENTS.md` holds token `TOKEN-A`; `$T/CLAUDE.md -> AGENTS.md`;
`P/CLAUDE.md -> $T/CLAUDE.md`; `P/.claude/skills/probe -> $T/skills/probe -> $T/src/probe`
(skill answers `TOKEN-S`); same two-link chain for `P/.claude/agents/probe-agent.md`
(`TOKEN-G`) and `P/.claude/rules/probe.md` (`TOKEN-R`). For the record also
`$T/imp/CLAUDE.md` = `@AGENTS.md` beside no `AGENTS.md`, linked from a second project `Q`.
Run `cd P && claude -p "Print every TOKEN- word your instructions contain"`, then
`claude -p "/probe"`, then ask for the agent.
Check: the answers hold `TOKEN-A`, `TOKEN-S`, `TOKEN-G`, `TOKEN-R`. Any missing → stop and
report; the link design goes back to the user. The `Q` result is written into
`harness/restructure/docs/probe.md` (informative only). The same probe is run on Ubuntu with
the step 1.12 run.

1.1 **Layout and ignore rules.** Add `harness/`, `skills/`, `upstream/README.md` (layout,
base meaning, note format), `upstream/BASES` (header only), `scripts/`; `.gitignore` gets
`/research/` and `/dist.next/`. Move this folder to `harness/restructure/docs/` with a
`feature.toml`. Save `python3 tools/merge.py --out "$T/before"` first.
Check: `git check-ignore -q research/x && git check-ignore -q dist.next/x && echo ok` → `ok`.

1.2 **Copy core.** Per section 1 and choice 3; `feature.toml` with `requires = []`.
Check: a `python3 -c` that loads `jun-harness/claude/settings.json`, deletes the jflow parts
of choice 3 and compares with `harness/core/settings.json` by `==` prints `True` (and
`False` after a one-value edit of the copy, tried once).

1.3 **Copy skills.** All ten, flattened, text unchanged; licenses, READMEs, `feature.toml`.
Check: `for d in skills/*/; do n=$(basename "$d"); grep -q "^name: $n$" "$d/SKILL.md" || echo "$n"; done`
→ no output; `diff -r jun-skills/making-slides/scripts skills/making-slides/scripts` → no output.

1.4 **Unit tests first.** `tests/lib.sh` (section 3), `tools/snapshot.py`,
`tests/test_tools.py` (unittest): feature.toml parser (good; extra key; comment; multi-line
array; `tomllib` agrees where present), list parser, settings merge (union, type clash,
scalar clash), tree hash, outbox list (digest, `..`, absolute, case clash), hook-path lint on
the real `harness/` (choice 12).
Check: `python3 -m unittest tests/test_tools.py` → errors (tools missing).

1.5 **Tools.** `features.py`, `settings_merge.py`, `treehash.py`, `outbox.py`,
`secretscan.py`; additions to `distctl.py` (choice 15).
Check: `python3 -m unittest tests/test_tools.py` → OK; `python3 tools/merge.py --out
"$T/after"` and `python3 tools/distctl.py diff "$T/before" "$T/after"` → no output (the old
build is byte-identical).

1.6 **Install tests first** (`tests/test_install.sh`, temp repo copy, `HOME=$H`, temp list):
- no list → exit 1, snapshot unchanged;
- subset (core + tdd): links only for those; `dist/.claude/settings.json` has no `jflow_`
  string and `AGENTS.md` only core's fragment; `dist/LINKS` lists the links; `--check --link
  $H/.claude` → 0; `$H/.claude/CLAUDE.md` content equals `dist/.claude/AGENTS.md`;
- second `--apply --link` → "nothing to do", snapshot unchanged;
- core + jflow, then jflow removed, `--apply --prune --link` → `hooks` link stays, `jflow`
  and the 8 agent links gone, `settings.json` without jflow hooks, a hand-made link and a
  foreign file in `$H/.claude` unchanged;
- each stop, snapshot unchanged and exit 1: unknown name, missing `requires`, same path from
  two features incl. case-only, type clash, scalar clash, foreign entry in the way, old-style
  `dist/` (made by `merge.py`; next-step line names the `mv`);
- an existing link with the planned target is adopted; a changed
  `dist/.claude/settings.json` is kept under `replaced/` and rewritten;
- `--dist` outside the repo: every link resolves (`--check` would catch one that does not);
- `--check --link` reports a hook command whose file is missing;
- marked `skip_on ubuntu`: a case-only clash on the real case-insensitive file system.
Check: `bash tests/test_install.sh` → `FAIL` lines, exit 1.

1.7 **`scripts/install.sh` and `tools/installer.py`** per choices 2-12, 16, 19, 28.
Check: `bash tests/test_install.sh` → only `ok`, exit 0. Trial: `scripts/install.sh --list
scripts/features.list.example --dist "$T/dist" --link "$T/h/.claude"` (dry run), with
`--apply`, then `--check --link "$T/h/.claude" --dist "$T/dist" --list ...` → exit 0.

1.8 **Receive tests first** (`tests/test_receive.sh`, fake C from `tools/treehash.py
--list`): dry run lists add, change, delete and changes nothing; `--apply` writes, commits
nothing (`git rev-parse HEAD` unchanged), makes `#!` files executable, writes `BASES`; a
second `--apply` → "nothing to do"; an already received C entry plus a local B change →
nothing to do, no conflict; `delete` line (taken and conflicting); `--take` and `--keep`
after a conflict. Stops with exit 1 and repo snapshot plus `git status --porcelain`
unchanged: missing file, wrong hash, unlisted file, bad digest, case clash, `..` path,
absolute path, symlink in C, non-ASCII name, parent symlink in B, git-ignored path, secret,
uncommitted change in a written path, changed on both sides (output holds the `diff` and
the note).
Check: fails before 1.9.

1.9 **`scripts/receive.sh` and `tools/syncer.py`** per choices 20, 23, 24, 26.
Check: `bash tests/test_receive.sh` → exit 0.

1.10 **Offer tests first, then `scripts/offer.sh`.** Cases: `offer.sh skills/tdd` makes the
copy and note with `base:` from `BASES` or `none`; a secret in the feature → exit 1, nothing
written; an untracked file → exit 1 naming it; a second offer keeps the note body;
`--check` passes with a note, fails with `TODO`, fails after the source changes; `--clear
skills/tdd` removes those two paths, sets its `BASES` line to the offered tree, other entries
unchanged (snapshot of the rest); `--clear` of a name not offered → exit 1; `--dry-run`
changes nothing.
Check: `bash tests/test_offer.sh` → exit 0.

1.11 **`scripts/test.sh`**, `tests/run.sh` for core and the skills, temporary
`tests/test_migration.sh` (each copied folder equals its old source except differences
listed in it).
Check: `scripts/test.sh` → exit 0 here.

1.12 **Ubuntu run.** On a server: clone the branch, `scripts/test.sh`, and the step 1.0 probe.
Ubuntu needs `python3` with `pytest` for the jreview feature test (else that test reports 77
and the user decides whether that counts).
Check: the last 20 lines of the run, reported back, show exit 0.

1.13 **Review** (`scripts.md:45-49`): a new session that did not write the scripts reviews the
PR 1 diff and the test output of 1.11 and 1.12.
Check: its verdict is pass, or its findings are fixed and checked again.

1.14 **README section** "New layout (being migrated)": the three scripts, both directions,
not yet used for `~/.claude`.
Check: `grep -c 'scripts/install.sh' README.md` ≥ 1.

### Pull request 2: jflow and jreview; sub-skill paths; offers

2.1 **jflow.** Copy agents, hooks, `files/jflow/`, `settings.json`, `feature.toml`
(`requires = ["harness/core"]`), `README.md` (from README.md:91-123 and choice 18),
`tests/run.sh`; change `jflow_hooklib.py` per choice 12.
Check: core + jflow fragments merged `==` `jun-harness/claude/settings.json` → `True`;
`scripts/test.sh --only harness/jflow` → exit 0; the same test run against the unchanged
`jflow_hooklib.py` fails (tried once, then restored).

2.2 **jreview split** (section 1, choice 14). Rewrite `SKILL.md` paths. `make_scratch.sh`
reads its settings source from `$JREVIEW_SETTINGS`, default
`${CLAUDE_CONFIG_DIR:-$HOME/.claude}/jreview/settings.yaml` (today it reads
`$skill_dir/settings.yaml`, `make_scratch.sh:66-67, 405-408`, and only warns when missing);
a missing file now stops it. Update `harness/jreview/README.md` (install via
`features.list`, both folders). History docs stay as written; a note at the top of
`harness/jreview/docs/plan.md` points to the new paths. List both changed files in
`test_migration.sh`.
Check: `sed 's#<jr>/[A-Za-z0-9_./-]*##g' skills/jreview/SKILL.md | grep -nE '(roles|references|templates)/|settings\.yaml'`
→ no output; `sed 's#<skill>/bin/[A-Za-z0-9_./-]*##g' skills/jreview/SKILL.md | grep -n '<skill>/'`
→ no output; temp install of `harness/core harness/jreview skills/jreview` →
`test -f $H/.claude/jreview/roles/find.md && test -f $H/.claude/skills/jreview/bin/check_findings.py`;
`HOME=$H CLAUDE_CONFIG_DIR= bash skills/jreview/tests/make_scratch.sh "$T/s"` writes the
settings copies (no "not written" note).

2.3 **Sub-skill and stale paths** (choice 13), in `skills/` only; test changes in
`test_skill_meta.py`, `test_portable.py`.
Check: `grep -rnE 'this dir>/\.\./\.\.|skills/building-decks|`scripts/make_sample|THIRD_PARTY' skills/`
→ no output; `~/venvs/slides/bin/python -m pytest -q skills/making-slides/tests` → pass, and
`test_portable` lists files under `skills/drawing-diagrams/` (run with `-v`, grep the id); in
a temp install of the five skills, `B=$H/.claude/skills/making-slides; test -x
"$B/scripts/render_deck.sh" && ~/venvs/slides/bin/python "$B/scripts/cfg.py" --check python`
→ exit 0.

2.4 **Offer to A.** `scripts/offer.sh harness/jflow --note N0` (library lookup),
`skills/making-slides --note N1` (cross-system scripts, stale paths), `skills/building-decks`,
`skills/drawing-diagrams`, `skills/reviewing-slides` (path change), `skills/spec-interview`
(license path), each with its note.
Check: `scripts/offer.sh --check` → exit 0; `ls upstream/harness upstream/skill` lists six
folders and six notes.

2.5 **jverify docs and research.** `harness/jverify/{feature.toml,README.md,docs/}` with
`docs/research.md` (what `research/jverify/` holds, reference links from it); `mv
verification research/jverify`; remove the empty `jun-mods/`.
Check: `git status --porcelain research` → empty; `ls research/jverify` → `jverify-copy
reports research_notes spec-review`; `grep -c 'research/jverify' harness/jverify/docs/research.md` ≥ 1.

2.6 **Example list, migration test, review.** `scripts/features.list.example`: everything
installed today plus `harness/jreview`, `skills/jreview`, core first, with the order note of
choice 4. Then `scripts/test.sh` here and on Ubuntu (as 1.12), then a fresh-session review
of the PR 2 diff.
Check: both runs exit 0; review verdict pass or findings fixed.

### Pull request 3: switch the real `~/.claude`, then delete the old parts

**Steps 3.1-3.5 change nothing real. Step 3.6 waits for the user's approval of the 3.4 dry
run and the 3.5 rehearsal.**

3.1 **Review of the switch.** A new session reviews `install.sh`, the switch commands of
3.7 and the undo of 3.8, with the test output (`scripts.md:45-48`).
Check: verdict pass or findings fixed.

3.2 **Hand-changed files in `dist/`.** For each file that `python3 tools/distctl.py verify
dist` reports `changed:` (today `settings.json`, `statusline-command.sh`,
`ccusage-cache.sh`): show `diff <source in jun-harness> <dist file>` (for `settings.json`
via `python3 -m json.tool --sort-keys` on both). The user decides per file and per value:
move into `harness/core/` or drop. Commit the decision.
Check: run again; for each file, the diff between the new source (`harness/core/files/<f>`
or the merged settings) and the `dist/` file shows only what the user chose to drop.

3.3 **Write the list** to a temp file `$T/features.list` (copy of the example, edited).
Check: `scripts/install.sh --dry-run --list "$T/features.list" --dist "$T/d" --apply` → exit 0.

3.4 **Dry run on the real targets** (changes nothing):
`scripts/install.sh --dry-run --apply --link ~/.claude --list "$T/features.list"`.
Expected: the plan for the new `dist/`; the stop "old-format dist/ in the way" (handled by
the swap in 3.7); every current link "adopt (same target)"; new links `skills/jreview` and
`jreview`; nothing else in the way; no link to remove. Saved as `$T/dryrun.txt`; the user
reads it.
Check: `grep -c 'in the way' $T/dryrun.txt` → 1 (the old `dist/`); `grep -c '^add' $T/dryrun.txt` → 2.

3.5 **Rehearsal in a temp home.** `R` = copy of the repo work tree (Python copy, with the old
scripts still present), `H` = temp home, `HOME=$H`:
`cd $R && ./setup.sh --apply --claude $H/.claude` (old install), then the exact commands of
3.7 with `<repo>` = `$R`, `~/.claude` = `$H/.claude`, list in `$H/.config/jero-to-n/`; then
the checks of 3.9 that do not need Claude Code; then the undo of 3.8 from each of the three
stop points (after 3.7 line 4, line 5, line 6); after each undo
`bash $R/link.sh --check --claude $H/.claude` → exit 0.
Check: all of it exits as stated; the transcript is saved for the user.

3.6 **Approval.** The user approves `$T/dryrun.txt` and the rehearsal transcript. Then
`mkdir -p ~/.config/jero-to-n && cp "$T/features.list" ~/.config/jero-to-n/features.list`.

3.7 **Switch** (from a plain terminal on this Mac; build next to the live `dist/`, then swap):
```
1  cd <repo>; export S=$(date +%Y%m%d-%H%M%S); export B=~/claude-switch-backup-$S; mkdir "$B"
2  script -q "$B/switch.log"        # macOS form; a child shell (keeps S, B, cwd) recording until "exit"
3  scripts/install.sh --apply --dist "$PWD/dist.next" && scripts/install.sh --check --dist "$PWD/dist.next"
4  pgrep -lf claude                  # must list no Claude Code CLI process; else stop and close them
5  ls -la ~/.claude ~/.claude/skills ~/.claude/agents > "$B/links-before.txt"; cp -RP ~/.claude/skills ~/.claude/agents "$B/"
6  mv dist "$B/dist-old" && mv dist.next dist
7  scripts/install.sh --dry-run --link ~/.claude     # must equal the link part of 3.4
8  scripts/install.sh --link ~/.claude && scripts/install.sh --check --link ~/.claude; echo "rc=$?"
9  exit
```
`dist.next` is a sibling, so its relative links stay right after the rename. The links in
`~/.claude` break only between the two `mv` of line 6. **If any line fails, stop and run the
undo of 3.8 at once.** Hooks run from `~/.claude/hooks`; while they are broken, `python3`
exits 2 on the missing file, which PreToolUse reads as a block, hence line 4.
Check: `rc=0`; `comm -13 <(ls "$B/skills") <(ls ~/.claude/skills)` → `jreview`.

3.8 **Undo, from any point of 3.7** (in the PR description):
```
cd <repo>
if [ -d "$B/dist-old" ]; then
  if [ -e dist ] || [ -L dist ]; then mv dist "$B/dist-new"; fi
  mv "$B/dist-old" dist
fi
if [ -d dist.next ]; then mv dist.next "$B/dist-next-unused"; fi
for l in ~/.claude/skills/jreview ~/.claude/jreview; do if [ -L "$l" ]; then rm "$l"; fi; done
mv ~/.config/jero-to-n/features.list "$B/"
```
It works before line 6 (only `dist.next` exists), between the two `mv` (no `dist`), and after
line 8. The old `dist/` is self-contained copies and every old link points at the same
`<repo>/dist/.claude/...` paths, so nothing else is needed. After undo:
`./setup.sh --check` (still present until 3.10) → exit 0.
Check: rehearsed in 3.5 from three points.

3.9 **Checks after the switch** (done-when 8), in a new session:
- global instructions: `claude -p "Quote the first bullet of your global instructions"`
  → contains `Reply to the user in Korean`.
- skills: `for s in $(ls "$B/skills" | grep -v '^synced$'); do test -f ~/.claude/skills/$s/SKILL.md || echo "$s"; done`
  → no output; `claude -p "List the names of your user skills, one per line"` lists them and
  `jreview`.
- hooks: `bash harness/core/tests/run.sh` against `~/.claude/hooks` → exit 0;
  `bash harness/jflow/tests/run.sh` with `HOOKS=~/.claude/hooks` (library found, guard blocks
  with a test config) → exit 0.
- jreview: `bash skills/jreview/tests/make_scratch.sh "$T/scratch"`, then in it
  `/jreview --settings $T/scratch/settings.yaml` (the copy names its own engines file; the
  default `~/jflow/setup/engines.yaml` does not exist here, `settings.yaml:6`) → a run
  folder whose `findings.json` passes `python3 ~/.claude/skills/jreview/bin/check_findings.py`.
- making-slides: `python3 ~/.claude/skills/making-slides/scripts/cfg.py --check python` → 0.
- record: command, target, result and `$B/switch.log` are noted in the PR.

3.10 **Delete the old parts** (after 3.9 passes): `git rm -r jun-harness jun-skills
mac-harness skills.list harness-local.list .relay-kept.sha256 .relay-scripts.sha256 setup.sh
link.sh sync-from-vault.sh tools/merge.py tools/layers.py tools/localdirs.py
tests/test_build_link.sh tests/test_setup.sh tests/test_migration.sh`. Before it, the
untracked jverify tool folders are moved where the jverify work decides. Untracked
`nonexistent/` and ignored `dist.replaced-20261130-084240/` and `$B/dist-new` are shown to
the user and removed by the user.
Check: `ls` at the top → `README.md dist harness reports research scripts skill tests tools
upstream`; `scripts/test.sh` → exit 0; `scripts/install.sh --check --link ~/.claude` → exit 0.

3.11 **README rewrite** (done-when 9): layout, `features.list`, the three scripts with command
lines, A → B (C, `receive.sh`, then `install.sh --apply`; to review received content before it
goes live, receive with `--repo` into a separate worktree), B → A (`upstream/`, `offer.sh`),
per-machine configs, tests, and "Moving from an old install" (the order of 3.7, for another
machine set up with `setup.sh`).
Check: `for w in install.sh receive.sh offer.sh upstream/ 'old install'; do grep -q "$w" README.md || echo "$w"; done`
→ no output; `grep -n 'setup.sh\|jun-harness\|mac-harness' README.md` → only lines in the
"Moving from an old install" section.

3.12 **Final Ubuntu run** of `scripts/test.sh` on the final tree.
Check: exit 0, reported back.

## 5. Done-when mapping

| # | Done-when line | Step | Check |
|---|---|---|---|
| 1 | top level holds the new folders; old ones gone | 3.10 | `ls` at the top |
| 2 | subset list: `--apply --link` connects only those; `--check` exits 0 | 1.6, 1.7; real 3.7 | subset case incl. `settings.json` and `AGENTS.md` content; `rc=0` |
| 3 | after removal `--apply --prune` removes only that feature's links | 1.6 | jflow-removal case: shared `hooks` stays, foreign entries unchanged |
| 4 | install exits non-zero, changes nothing: missing requires, same path, foreign entry | 1.6 | stop cases with snapshots |
| 5 | receive exits non-zero, changes nothing: hash, secret, uncommitted, both sides | 1.8 | stop cases with snapshots and `git status` |
| 6 | `offer.sh` makes copy and note; `--clear` removes that entry only | 1.10 | `tests/test_offer.sh` (BASES line: section 8) |
| 7 | `scripts/test.sh` passes on macOS and Ubuntu | 1.11, 1.12, 2.6, 3.10, 3.12 | runs here and on the server |
| 8 | after the switch `/jreview`, jflow hooks, every earlier skill work | 3.9 | instruction, skill, hook, jreview, slides checks |
| 9 | README describes layout, scripts, both directions | 3.11 | grep checks |

## 6. Not in this plan

From the spec: the structure in A and A's side of both directions; Codex targets (the old
`dist/.codex` leaves with the old `dist/`); cleaning `reports/`; rewriting git history; the
jflow `/proc` problem on macOS (README.md:119-123); CI. Whether A → B syncs pause while A
still writes the old layout to C is the user's decision; until A writes the new layout,
`receive.sh` has nothing to read and `sync-from-vault.sh` works until PR 3.

## 7. Risks

1. **Claude Code may not read through two links** (H2, spec open question): step 1.0 first;
   the CLAUDE.md design needs no import.
2. **Copies drift during PR 1-2:** `tests/test_migration.sh`; pausing syncs.
3. **Broken hooks block tool calls.** At the switch: build-then-swap, `pgrep`, undo from any
   point (3.7, 3.8). Later (M11), a `git pull` or `receive.sh --apply` that removes a hook
   file: receive's last line, the README order, `--check --link` reporting missing hooks.
4. **Tool-written changes lost:** step 3.2 (all three files), choice 16.
5. **Deleting `dist/` loses `LINKS`:** "unrecorded" reports in `--check`.
6. **Received content live before review** (Q4): README worktree option, dry-run file list.
7. **jverify tool folders** (`agents/`, `rules/`) would install if listed: not in the example.
8. **Ubuntu run by someone else:** 1.12, 2.6, 3.12 need the server output.
9. **Secret check gaps** (B is public; `secret_guard` shapes only): scans in receive, offer,
   `scripts/test.sh`; `git diff` before each commit.
10. **Undo after 3.10:** works from `$B/dist-old`; old scripts via
    `git checkout <PR 2 merge> -- setup.sh link.sh tools/merge.py tools/layers.py tools/localdirs.py`.

## 8. For the user

Departures from the spec (the user decides; the plan follows the reviewer meanwhile):
- **`CLAUDE.md`** is a link `dist/.claude/CLAUDE.md -> AGENTS.md` beside the two generated files
  the spec names (choice 6, Q1).
- **`mac-harness/` and the kept files are removed in PR 3**, not PR 2 as the spec says: the old
  `sync-from-vault.sh` and `tests/test_build_link.sh:145-210` still use them until PR 3 (Q2).
- **`offer.sh --clear` also updates the feature's `BASES` line**; the spec says it removes the
  entry and nothing else (Q3). `receive.sh --take/--keep` are additions.
- **A scalar set to different values by two fragments stops install**; the spec's stop list
  does not name it (choice 4).

Open points (the review did not settle them):
- Where jverify's in-progress tool folders go (choice 17).
- `model` (`fable` live, `opus` in source), `agentPushNotifEnabled`, and which version of
  `statusline-command.sh` and `ccusage-cache.sh` to keep (step 3.2); what rewrote the two
  scripts on 2026-12-05 19:40 (Q5) is not known.
- Push local `main` before PR 1, or let PR 1 carry the three commits (section 0).
- Q4: received content becoming live before review is accepted, with the worktree option in
  the README; say if receive should instead always go through a branch.
- Q6: whether another machine runs the old install (the README section is written anyway).
- Q7: the restructure documents live in `harness/restructure/` (docs only), so core does not
  differ from A; say if they should go to A with core instead.

## 9. Review findings and what changed

| Id | What changed |
|---|---|
| H1 | Confirmed (`jflow_hooklib.py:19-22`, `:148-155`). Choice 12: library lookup fallback; mapping marks the file changed; jflow `tests/run.sh` checks `LIB`, `JFLOW_BIN`, `MD_FORMAT`, `H.lib()` and a guard block; step 2.1 shows the test fails on the old file; offered in 2.4; used in 3.9. |
| H2 | Choice 6: `CLAUDE.md` is a link to the generated `AGENTS.md` (no import); step 1.0 probes it, plus skills, agents, rules through two links; 3.9 checks the global instruction is loaded. |
| M1 | Confirmed (`make_scratch.sh:66-67, 405-408`; no `~/jflow/setup/engines.yaml`). Step 2.2 changes the settings source; 3.9 passes `--settings`. |
| M2 | Step 3.7: build `dist.next`, `pgrep`, swap, then link; 3.5 rehearsal; 3.8 undo from any point; "on failure, undo at once". |
| M3 | Confirmed (`distctl.py verify dist`: three files). Section 0 fixed; step 3.2 covers every `changed:` file. |
| M4 | Choice 15: old constants untouched; install owns only a `dist/` with the `FEATURES` marker; old-style `dist/` is a stop case in 1.6. |
| M5 | Choice 9: owner `-` for shared links, prune by planned entries, scope per DIR, `LINKS`/`FEATURES` outside `MANIFEST`, carried over on swap; jflow-removal test in 1.6. |
| M6 | Choice 8: relative links from real paths; `--check` resolves links; outside-repo `--dist` case in 1.6. |
| M7 | Choice 26: "already received" rule, `delete` rule, base meaning in `upstream/README.md`; `--take`/`--keep` (choice 20); `BASES` on equal and `--clear`; tests in 1.8, 1.10; restructure docs moved out of core (Q7). |
| M8 | Choice 24: path, symlink, parent-link, git-ignored and non-ASCII stops; each a 1.8 case. |
| M9 | Choice 21: secret scan, untracked-file stop, second offer keeps the body; 1.10 cases; repo-wide scan in `scripts/test.sh`. |
| M10 | 1.5 compares old builds byte for byte instead of `setup.sh --check`; snapshots replace `ls -lR`; `--os` role stated (choice 19); subset case checks `settings.json` and `AGENTS.md`; jreview grep strips `<jr>/` first; 3.7 checks with `--link`. |
| M11 | Choice 12 and 19: `--check --link` reports missing hook files; receive's last line and README order; risk 3. |
| M12 | Reviews at 1.13, 2.6, 3.1; `$B/switch.log` and a PR record (3.7, 3.9); `py_compile` and `pyflakes` in `scripts/test.sh`. |
| M13 | 2.5 writes `harness/jverify/docs/research.md`; the PR 3 removal is listed in section 8. |
| M14 | Choice 1: one strict parser everywhere; `test_tools.py` uses unittest; pytest need for jreview noted in 1.12. |
| L1 | Confirmed (`slots.claude` 6 vs 10). Choice 18 sets it per machine. |
| L2 | Confirmed (`build_deck.py:7`, `make_sample_profile.py:7`, `config.py:48`, `spec-interview/SKILL.md:161`). Choice 13 and step 2.3 fix them and widen `test_portable`. |
| L3 | Choice 22 names the tests instead of a glob. |
| L4 | 3.7 check uses `comm -13` → `jreview`. |
| L5 | Choice 29: sample joined at run time; choice 12 lint limited to `hooks.*`. |
| L6 | Confirmed now: `jun-harness/jverify/nonexistent` is gone, count ~190. Section 0 fixed. |
| L7 | Choice 4 order note; any Linux counts as ubuntu; stop lines give the `mv` (choice 19). |
| L8 | Section 3: `lib.sh` copies only what it needs, git identity per command; 3.12 final Ubuntu run; `plan-review.md` in the mapping. |
| L9 | Choice 24: digest line. |
| L10 | 3.11 adds "Moving from an old install" (Q6). |
| Q1 | Link `CLAUDE.md -> AGENTS.md` in `dist/` (reviewer's simplest form); section 8. |
| Q2 | Plan keeps removal in PR 3 (reviewer: safer); section 8. |
| Q3 | `--clear` updates `BASES`; `--take`/`--keep` added; section 8. |
| Q4 | Accepted with the README worktree option and receive's last line; section 8. |
| Q5 | Step 3.2 asks per file; cause unknown; section 8. |
| Q6 | README section written regardless; section 8. |
| Q7 | Docs in `harness/restructure/`, installs nothing; section 8. |

No finding was found wrong on checking; none is left unapplied.
