---
name: jverify-static
description: Runs the Go build, go vet, go mod tidy, staticcheck, govulncheck, gofmt and a gitleaks secret scan on a committed change and on its merge-base, and reports only the findings the change adds. Runs none of the repository's tests or programs. Use after jverify-intake when verifying a change.
---

# jverify-static

Layer 2 of jverify. It writes the merge-base and the head out of git into temporary
folders, runs the checkers in both, and keeps only what is new on the head. A finding
that only moved (same file, rule, message and line text) is not new. Needs Python 3.9 or
newer; each checker below is used when it is on `PATH`.

**Settings come from the base.** In the head's tree every `staticcheck.conf`,
`.gitleaks.toml`, `.gitleaksignore`, `go.work` and `go.work.sum` (in any case) is
replaced by the base's, read through links, and a note says so. gitleaks reads its
settings, and any file they point to, from the base's tree. A change cannot turn its own
checks off. Inline markers (`//lint:ignore`, `//nolint`, `gitleaks:allow`) are
jverify-intake's job; the secret scan ignores `gitleaks:allow`.

## Run

Commit first: only committed changes are checked.

```bash
python3 ~/.claude/skills/jverify-static/scripts/static.py [--base origin/main] [--vulndb DIR]
```

| exit | meaning |
|---|---|
| 0 | pass: nothing new |
| 1 | fail: a check below found something new |
| 2 | unknown: a checker is missing or cannot run, the base does not build either, or the change is empty |
| 3 | usage or git error, or an internal error |

The result is `.git/jverify/<head>/jverify-static/result.json`; every command and its
output is in `static.log` next to it.

## Checks

| id | fails when | needs |
|---|---|---|
| `S-build` | `go build ./...` passes on the base and not on the head (both broken: unknown), or a module's `go.mod` is gone while its Go files stay | Go |
| `S-tidy` | `go mod tidy -diff` wants a line in `go.mod` or `go.sum` that it did not want on the base | Go 1.23+ |
| `S-vet` | a new `go vet` finding, or a new type error (often a test file that does not compile); a package vet could not analyse on the head makes it unknown | Go |
| `S-staticcheck` | a new staticcheck finding | staticcheck |
| `S-vuln` | a vulnerable function the code now calls; an import or a required module only goes to `needs_person` | govulncheck and the offline database |
| `S-format` | a changed `.go` file that gofmt would change, and the base's copy would not; a file it cannot parse makes it unknown | Go |
| `S-secrets` | a new gitleaks finding in a changed file (settings files too) | gitleaks |

The Go checks run in every module the change touches (looked up on both sides), in every
module whose `go.mod` replaces one of those with a local folder, and in every module when
`go.work` changed; and only when `S-build` passes. A checker that is not installed makes
its check unknown, with the command that installs it (staticcheck v0.8.2, govulncheck
v1.10.0 via `go install`; `brew install gitleaks`). Install only with the user's consent.

## Vulnerability database

govulncheck runs offline: `-db file://DIR`, where DIR is `--vulndb`, else
`$JVERIFY_VULNDB`, else `~/.cache/jverify/vulndb`. Nothing about the repository is sent
anywhere. Without a database `S-vuln` is unknown. `scripts/update-vulndb.sh` fetches the
public one: a dry run by default; `--apply` downloads into DIR (the old copy is kept as
DIR.prev); `--check` says whether there is one and of what date.

## Report

Name each new finding with its file and line, and every `needs_person` entry. When the
status is unknown, say which checker could not answer and what would settle it (install
it, fetch the database, fix the base). Do not call a change statically clean when this
skill did not pass.

## Limits

- **Languages:** the build and analysis checks are Go only; the secret scan reads every
  changed file.
- **Secrets:** only the changed files at the head are scanned, not the history: a secret
  added and removed again inside the change is not seen.
- **gitleaks' own skips:** with its default rules it does not look in, among others,
  `node_modules/`, images, `go.sum`, lock files, archives, or UTF-16 text.
- **Matching:** a finding whose line text changed counts as new, even if the problem is
  old.
- **Platform:** Go is checked for this machine's GOOS/GOARCH only; a file built only on
  another platform (`_linux.go`, build tags) is not compiled.
- **Other modules:** a module that imports a changed one through the module proxy, not a
  local replace, is not built.
- **Environment:** the `GOFLAGS` and `GOWORK` environment variables are not passed on (a
  `GOFLAGS` set with `go env -w` still applies), `GOWORK=off` unless the base has a
  `go.work`, and `GOTOOLCHAIN=local`. Modules may be fetched through the usual `GOPROXY`.
  A head `go.work` the base does not have is not used, so its new modules may fail to build.
- **What the build reads:** the compiler follows what the code names (cgo `#include`
  paths, `replace` folders), also outside the repository, and its errors may quote it in
  the result.
- **What is written out:** as in jverify-tests: no submodules; names that differ only in
  case make the result unknown.
