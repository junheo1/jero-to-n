# jero-to-n

My AI harness, built from zero to n. Skills, harness, and settings - stacked one layer at a time.

This repo holds my personal Claude Code settings, laid out by feature, and the scripts that
install them on a machine and carry changes between this repository (B) and the company
repository (A). Design: `harness/restructure/docs/spec.md`.

## Layout

```
harness/<feature>/    one harness feature: agents/, hooks/, rules/, files/, a settings.json
                      fragment, an AGENTS.md fragment (installed); docs/, tests/, README.md
                      (not installed). harness/core holds the global settings.
skills/<name>/         one skill, linked as a whole. Skills are flat: the making-slides
                      sub-skills and the five jreview skills are siblings.
scripts/              install.sh, receive.sh, test.sh, features.list.example
tools/                the Python modules the scripts use
tests/                tests of scripts/ and tools/
reports/              research output (to leave the repository later)
dist/                 made by install.sh, not committed
research/             full research material per feature, not committed
```

Every feature folder has a two-line `feature.toml`: `description` and `requires` (other
features it needs, as `harness/<name>` or `skills/<name>`).

`skills/jverify/` is not a feature: it holds the nine `jverify-*` skills with their shared
tests, and its own install (`skills/jverify/install.sh` puts `~/.claude/skills/jverify-*` in
place). `scripts/install.sh` and `receive.sh` leave it and those entries alone,
and a `features.list` cannot name it.

## Install on a machine

A machine names its features in `~/.config/jero-to-n/features.list`, one per line, with
`harness/core` first (the list order is the order of the merged hook arrays and of the joined
`AGENTS.md`):

```
git clone https://github.com/junxnpng/jero-to-n.git && cd jero-to-n
mkdir -p ~/.config/jero-to-n
cp scripts/features.list.example ~/.config/jero-to-n/features.list   # then remove what this machine does not need
scripts/install.sh                      # dry run of both steps: changes nothing
scripts/install.sh --apply --link       # build dist/, then link ~/.claude to it
scripts/install.sh --check              # exit 0 when dist/ and the links match the list
```

Needs bash 3.2 or later and python3 3.9 or later. Works on macOS and Ubuntu. The status line
also needs `jq`.

- `--apply` builds `dist/` (links into the feature folders, plus the merged `settings.json`
  and the joined `AGENTS.md`, with `CLAUDE.md` a link to it). An edit in a feature folder is
  live at once; deleting `dist/` loses nothing but the link record.
- `--link [DIR]` makes one link per entry, `DIR/<entry> -> dist/.claude/<entry>` (default
  `$CLAUDE_CONFIG_DIR`, else `~/.claude`). `skills/` and `agents/` stay real folders with one
  link per item; sessions, history, caches and other tools' entries stay as they are.
- Nothing is overwritten: an entry in the way that this script did not make stops the run
  and the stop line says how to move it away. A link that already points where the script
  would point it is adopted.
- `--prune` removes the links of features that left the list (only links the script made,
  recorded in `dist/LINKS`). The dry run and `--check` report them before that.
- `--list FILE`, `--dist DIR` and `--link DIR` take other places, for example a test home:

  ```
  T=$(mktemp -d)
  scripts/install.sh --apply --list scripts/features.list.example --dist "$T/dist" --link "$T/h/.claude"
  scripts/install.sh --check --list scripts/features.list.example --dist "$T/dist" --link "$T/h/.claude"
  ```

- A tool that saves `settings.json` through the link changes the generated file in `dist/`.
  The next `--apply` shows the difference, keeps a copy under
  `<folder of the list>/replaced/<time>/` and rebuilds; move a value you want into a fragment.

### Per-machine config

Values that differ per machine stay outside the repository:

- `settings.json` values such as `model`: a JSON file passed with
  `scripts/install.sh --machine-settings FILE`, merged last over the fragments.
- jflow: `~/.config/jflow/config.json` (`harness/jflow/README.md`); without it jflow stays off.
- making-slides: `~/.config/making-slides/config.yaml` (below).

## Receive from the vault

A publishes its copy into the vault folder in its own layout: `skills/<name>/`,
`harness/` and `scripts/` (with `DEPLOYED`, written last). `receive.sh` adds to this
repository what that copy has and this repository does not:

```
scripts/receive.sh --from <vault folder>            # dry run: what would be added, what differs
scripts/receive.sh --apply --from <vault folder>    # copy the missing items; nothing is committed
git status                                          # read it, then commit
scripts/install.sh --apply                          # rebuild dist/ (and --link if entries changed)
```

- An item is a skill folder, an agent, hook or rule file, or a file or folder of the Claude
  config folder. Where each goes is in the head of `tools/receiver.py`: a skill to
  `skills/<name>`; an agent, hook or rule to the harness feature its name starts with
  (`jflow3-chief.md` to `harness/jflow3/agents/`), else to `harness/core`; a folder
  `claude/<name>/` to `harness/<name>/files/<name>/`.
- An item this repository already has is never written, also when it differs. The run names
  it (`differs: ... (B is kept)`) with the files that differ; nothing records which side is
  newer, so compare by hand and copy what you want.
- A new feature folder gets a `feature.toml`: a harness one with a `TODO` description, a
  skill with the skill features its `SKILL.md` names in backticks as `requires`. The vault
  sync keeps no file modes, so a copied file is executable when it starts with `#!`. Add
  it to `features.list` to install it; a new hook needs its command in a `settings.json`
  fragment, written by hand.
- Never received: `harness/claude/settings.json` (this repository keeps a fragment per
  feature) and `scripts/` (A's deploy scripts).
- It stops before writing anything when `scripts/DEPLOYED` is missing (the vault is not
  fully synced), or on a symlink or a secret in what it would add.

There is no path back to A in this repository: A reads it with git.

## making-slides on macOS

The skill reads its tools from `~/.config/making-slides/config.yaml`, so the skill files
name no machine path. What a Mac needs, once:

```
brew install --cask libreoffice drawio font-d2coding
brew upgrade fontconfig          # 2.18.0 answers every fc-match with the same font
uv venv ~/venvs/slides --python 3.12
uv pip install --python ~/venvs/slides/bin/python python-pptx cairosvg lxml Pillow PyYAML fonttools pytest
npm install --prefix ~/.local/share/making-slides @mermaid-js/mermaid-cli @marp-team/marp-cli
S=skills/making-slides
~/venvs/slides/bin/python $S/scripts/cfg.py --save python=~/venvs/slides/bin/python \
  slides_root=~/slides 'official_pptx_glob=~/.claude/skills/synced/*/pptx' \
  tools.soffice=/Applications/LibreOffice.app/Contents/MacOS/soffice \
  tools.drawio=/Applications/draw.io.app/Contents/MacOS/draw.io \
  'tools.chrome=/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' \
  tools.mmdc=~/.local/share/making-slides/node_modules/.bin/mmdc \
  tools.marp=~/.local/share/making-slides/node_modules/.bin/marp
mkdir -p ~/.cache/making-slides/lo-profile/user/fonts
ln -s /System/Library/Fonts/AppleSDGothicNeo.ttc ~/.cache/making-slides/lo-profile/user/fonts/
python3 $S/scripts/cfg.py --check python slides_root tools.soffice tools.drawio official_pptx_glob
```

- Headless LibreOffice on macOS sees only its own fonts and those in its profile's
  `user/fonts/`: without the link above a render drops every Hangul glyph. Link each font a
  template uses into that folder as well.
- Renders for review go through LibreOffice's plain conversion here: macOS does not let the
  Python inside LibreOffice.app run outside the app, so `render_deck.sh` skips the export that
  turns off the space LibreOffice adds between Hangul and Latin. That gap is in the review
  images only, not in the `.pptx`.
- The skill's own tests: `~/venvs/slides/bin/python -m pytest -p no:cacheprovider $S/tests`.

## Tests

```
scripts/test.sh                  # everything
scripts/test.sh --only scripts   # shellcheck, compile, secret scan, tools and script tests
scripts/test.sh --only skills/making-slides
```

`scripts/test.sh` runs shellcheck, a compile check of `tools/*.py` (and pyflakes when
installed), the secret scan of `harness/ skills/`, `tests/test_tools.py`,
`tests/test_install.sh`, `tests/test_receive.sh`, and every
`harness/*/tests/run.sh` and `skills/*/tests/run.sh`. The script tests use temp homes and
temp copies of the repository; none touches the real config folder or the vault.

## Moving from an old install

A machine set up before the feature layout ran `setup.sh`: `<repo>/dist` is an old-format
build (copies, a `MANIFEST`, no `FEATURES` marker) and `~/.claude` holds links into it. This
is the order used on this Mac (restructure pull request 3; full text with the checks and the
undo in `harness/restructure/docs/impl-notes-pr3.md`). Run it from a plain terminal with no
Claude Code session open, in a current checkout. The old scripts are needed only for the
undo check; `git checkout <merge of restructure pull request 2> -- setup.sh link.sh tools/merge.py tools/layers.py tools/localdirs.py`
brings them back (remove them again afterwards):

1. Write `~/.config/jero-to-n/features.list` and run
   `scripts/install.sh --dry-run --apply --link ~/.claude`: expect one stop for the old
   `dist/`, "adopt (same target)" for the old links, and "in the way" for any hand-made link
   (move those into a backup folder first).
2. `B=~/claude-switch-backup-$(date +%Y%m%d-%H%M%S); mkdir "$B"`, then build next to the
   live `dist/`: `scripts/install.sh --apply --dist "$PWD/dist.next" && scripts/install.sh --check --no-link --dist "$PWD/dist.next"`.
3. `pgrep -lf claude` lists nothing; copy `~/.claude/skills` and `~/.claude/agents` to `$B`.
4. Swap: `mv dist "$B/dist-old" && mv dist.next dist`.
5. `scripts/install.sh --link ~/.claude && scripts/install.sh --check --link ~/.claude`.

Undo at any point: put `$B/dist-old` back as `dist` (moving a new `dist` to `$B/dist-new`),
remove the links install added and move the backed-up hand links back; the old links point
at the same `<repo>/dist/.claude/...` paths, so they work again; `bash link.sh --check`
(old script) exits 0. Old parts that go away with the move: `setup.sh`, `link.sh`,
`sync-from-vault.sh`, `jun-harness/` (jverify is now `skills/jverify`), `jun-skills/`,
`mac-harness/`, `skills.list`, `harness-local.list`.
