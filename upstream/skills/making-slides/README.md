# making-slides (slide bundle)

The four sub-skills used to live in `making-slides/skills/`. They are now siblings in `skills/`;
each requires `skills/making-slides` and this skill requires the four (`feature.toml`). The
sub-skills find this skill's scripts at its installed path, `<bundle>` =
`${CLAUDE_CONFIG_DIR:-~/.claude}/skills/making-slides` (restructure pull request 2; it was
the folder two levels above the sub-skill), so install all five together.


### Skills
| Skill | What it does | When | Call alone |
|---|---|---|---|
| `making-slides` (top) | Runs a deck end to end: settings → outline → sample → figures → build → review → finish, with human checkpoints H1–H4 and review rounds | "make / revise / fill slides" on any template profile or reference pptx | yes: `/making-slides` |
| `outlining-talks` | Outline and deck.yaml entries, one message per slide, evidence with conditions | first stage, or choosing content for given slides | through the top skill |
| `building-decks` | Template mode (clone a template profile's sample slides, fill placeholders) and reference mode (edit only named slides in the reference's format) | whenever deck.yaml becomes a pptx | through the top skill |
| `drawing-diagrams` | draw.io / Mermaid / SVG figures at slot size, requirements and key elements in `<id>.fig.yaml`, SVG + PNG | new figure or "change this figure" | yes: `/drawing-diagrams` |
| `reviewing-slides` | lint + official validate + render + fresh-eyes visual review + source check + metrics | after any build, or "is this deck good?" | yes: `/reviewing-slides` |

### Hierarchy
```
<company skill, optional: passes its template profile and rules>
└── making-slides
    ├── outlining-talks
    ├── building-decks
    ├── drawing-diagrams        (also standalone)
    └── reviewing-slides        (also standalone)
```

### Folder
```
making-slides/
├── SKILL.md              top skill: settings, stages, version folders, checkpoints, review rounds
├── config.example.yaml   all settings with examples (copy to ~/.config/making-slides/config.yaml)
├── slidekit/             Python: config (lookup order), fill (reference mode), template_build, images, drawio
├── scripts/              CLIs: cfg, build_deck, fill_slides, make_sample_profile, profile_reference,
│                         render_figure, check_figure, lint_pptx, render_deck.sh (+ lo_export_pdf),
│                         import_marp, spec_to_marp, normalize_svg, text_figure, edit_count
├── tests/                pytest on a generated sample profile; portable checks (no listed forbidden words, no machine paths)
(the four sub-skills sit beside it in skills/: outlining-talks, building-decks,
 drawing-diagrams, reviewing-slides; each SKILL.md + reference/)
```

### Settings
Each value: caller's template profile (`--profile` / `MAKING_SLIDES_PROFILE`) → `MAKING_SLIDES_<KEY>`
environment → `config.yaml` or `config.md` in the user config folder (`MAKING_SLIDES_CONFIG_DIR`,
default `~/.config/making-slides/`) → tools on PATH → ask the user (or, headless, report the missing
list). `cfg.py --check` also flags a python without python-pptx, a validator glob that finds nothing,
and keys left at the built-in default. Answers are saved only after the user agrees, with
`cfg.py --save key=value …`, into the user config folder. `cfg.py --show` prints what is used and from where.

### Calls
- `/making-slides 이 내용으로 사내 발표 15장 만들어 줘` (template mode, with a profile)
- `/making-slides customer-intro.pptx 7–10쪽에 use case 넣어 줘` (reference mode)
- `/drawing-diagrams figures/routing.fig.yaml: 서버 A 화살표를 빨간 점선으로` (figure only)
- `/reviewing-slides build/x.pptx 7–10쪽`

### State
| Part | State |
|---|---|
| reference mode (clone, reorder, renumber, `--map`), figures, lint, render, visual review | built; used on a customer intro deck through five review rounds |
| template mode on a profile (`build_deck.py --profile`, `make_sample_profile.py`, `table_colors`) | built + tested on the generated sample profile |
| settings lookup (`slidekit/config.py`, `scripts/cfg.py`, config.md, PATH, missing list) | built + tested (2026-11-27) |
| interactive settings path (ask → offer to save → `cfg.py --save` → build) from an empty config folder | tried in a live session, fixed, passed (2026-11-27) |
| forbidden word list kept outside the bundle (portable test + sync guard) | built + tested (2026-11-27) |
| Marp import / export, Mermaid path, foreign SVG, text diagrams | built |
| figure checks: contrast, label_line, box_gap, box_contrast, same_size, same_span, same_style, key_* , css_color, operator_label | built + tested |
| lint: overflow, title_wrap, figure_text, changed_other with `--base`/`--map` | built + tested |
| title_wrap limits from PowerPoint wraps: error > 90 %, warning > 89 % of the title box (was 93 %) | built + tested (2026-11-27) |
| title as runs with a colored head (`title: [{text, color}, …]` in deck.yaml) | built + tested (2026-11-27) |
| `replace: [{name | text_contains, find, with}]` in reference mode: edit words inside one run, other runs keep their format | built + tested (2026-11-27) |
| human edit-count metric (`edit_count.py`) | built + tested; waiting for a human-edited deck |
| TODO: pixel check on the rendered PNG (ring brightness inside/outside each key border; greyscale and blur) | not built |
