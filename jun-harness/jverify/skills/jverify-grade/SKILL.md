---
name: jverify-grade
description: Grades how risky a committed change is (green, yellow or red) from its diff and lists the jverify skills to run next. Use first when verifying a change, to decide how much checking it needs; reads git only.
---

# jverify-grade

Layer 0 of jverify. It grades the diff between the merge-base and the head: how much checking
the change needs, and in `recommended` the skills to run. It runs no repository code and needs no Go.

## Run

Commit first: only committed changes are graded. An older `python3` than 3.11 reruns the
script with `python3.13`, `python3.12` or `python3.11` from PATH; with none, exit 3.

```bash
python3 ~/.claude/skills/jverify-grade/scripts/grade.py [--base origin/main] [--min-grade yellow]
```

| exit | meaning |
|---|---|
| 0 | graded; the grade is in the summary and in `result.json` |
| 2 | unknown: the change is empty (head is on the base branch; check `--base`) |
| 3 | usage or git error, or an internal error; there is no grade |

The result is `.git/jverify/<head>/jverify-grade/result.json`: `grade`, `steps` (why),
`totals`, `packages` (with Go fan-in), `files`, `recommended` and `needs_person`.
When something else will trust the result, pass `--base` as a fixed commit SHA.

## How the grade is made

1. **Harm → red.** A changed file on a sensitive path (case ignored); an added line that
   matches a sensitive content pattern (`/* */` comments are removed first, and lines that
   are only a comment are left out); in Go, an added import of `sync`, `sync/atomic`,
   `unsafe` or `C`, or an added line that uses a name under which the file imports one.
   Classes: `auth`, `crypto`, `concurrency`, `schema`, `deploy`, `memory`, `verification`
   (checker settings, also the checker tables of `pyproject.toml`, `setup.cfg` and
   `tox.ini`, and `.jverify/`) and `agent` (`AGENTS.md`, `CLAUDE.md`, `.claude/`, …).
2. **Size.** Green needs all of: at most 10 changed lines, at most 3 files, one package,
   and no config, test, lock or generated file changed. Anything else gets the default
   grade, yellow.
3. **Spread → one step up.** 21 or more files, 4 or more packages, or a changed Go
   package that 10 or more other packages import.
4. **An added acceptance file** (`.jverify/acceptance/<id>.toml`) is not a sensitive path. The
   grade is at least yellow, and `jverify-acceptance` is added to `recommended` at any grade.
5. **`--min-grade`** raises the grade. Nothing lowers it.

What counts:

- **Changed lines:** lines added plus deleted in code and config files. Test files, test
  data, docs (`.md`, `.rst`, `.adoc`), lock files and generated files are left out.
- **Generated files:** a file is generated when its path says so (`*.pb.go`,
  `zz_generated*`, …) or when its base version starts with `// Code generated … DO NOT
  EDIT.` Their lines are not counted, but they keep the change from green, so neither a
  generated name nor a hand edit of a generated file gets a change to green.
- **Packages:** folders with changed code files, test and generated code included.

## Next skills

| grade | recommended |
|---|---|
| green | `jverify-intake`, `jverify-static`, `jverify-tests` |
| yellow | the green ones, `jverify-mutation`, `jverify-review` |
| red | the yellow ones, `jverify-acceptance`; and a person looks at it (`needs_person`) |

Run only the installed skills; report the ones you could not run as not checked (`jverify-basics`).

## Settings

A repository can change the numbers and add to the rules in `.jverify/config.toml` on the
base branch. The change being graded cannot: settings are read from the merge-base, and
a change to `.jverify/` (all but an added acceptance file) is itself red.

```toml
[grading]
default_grade = "yellow"
[grading.green]
max_changed_lines = 10
allow_config_paths = ["config/**"]     # config files that do not block green
[grading.wide]
min_fan_in = 10
[tests]
patterns = ["**/it/**/*.go"]           # more test files
[[sensitive]]
class = "billing"
paths = ["**/billing/**"]
content = { go = ['\bstripe\.'] }
```

A setting with the wrong type is ignored and noted in `notes`. `imports = { go = [...] }`
in a `[[sensitive]]` entry adds Go packages whose use makes the change red.

## Limits

- Fan-in is counted for Go only, from the head's non-test files (not `vendor/`, `testdata/`).
- Each added line is read alone: `sync` used through a value from another file is missed.
- The grade sees only the diff, not what the change is for. When you know the change is riskier
  than it looks, pass `--min-grade`.
- The sensitive paths are broad on purpose: `**/mem*` also matches `member.go`.
- Uncommitted and untracked files are not graded; `notes` says so.
