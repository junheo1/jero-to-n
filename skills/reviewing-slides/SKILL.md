---
name: reviewing-slides
description: Checks a .pptx with structural lint and the official OOXML validator, renders slides to images, runs a fresh-eyes visual review against a rubric, and writes a defect list and metrics. Use after building or editing any deck, or when asked whether a deck or some slides are good enough.
---

# Reviewing slides

Freedom: low for the checks, medium for the visual review. `<bundle>` = the making-slides folder: `${CLAUDE_CONFIG_DIR:-~/.claude}/skills/making-slides` (the installed skill, a sibling of this one).

## 1. Scripts (all must run)
```bash
$PY <official pptx>/scripts/office/validate.py build/x.pptx --original <base or template>
$PY <bundle>/scripts/lint_pptx.py build/x.pptx --slides <targets> [--base <reference>] \
    [--map build/x.map.json] [--style style.yaml] --json qa/lint.json
<bundle>/scripts/render_deck.sh build/x.pptx qa 110 [first last]
```
Official pptx skill dir: `slidekit.config.official_pptx_dir()`.
Errors (exit 1) must be fixed: off_slide, overflow, overlap, leftover, changed_other, title_wrap
(a title that would wrap; shorten the words, keep the meaning).
Warnings to read: font_missing (render is approximate), orphan_wrap, palette, min_font,
picture_dpi, svg_missing, figure_text (figure text below 12 pt at shown size).
Figures from draw.io: `check_figure.py` also runs layout checks (contrast, label_line, box_gap).

## 2. Visual review (fresh eyes)
Give a sonnet subagent only the PNG paths (110 dpi), the neighbouring original slides, the lint
summary lines, the `key:` list of each figure on those slides, and `reference/visual-rubric.md`; ask for `qa/visual-review.md` (verdict line, defect table with
must/should, 1–5 scores). Do not pass your own reasoning. Fix all "must" items; check whether a
"must" is a render artefact (font substitution) by reading the slide XML before changing content.

## 3. Evidence check (decks with outside numbers)
Every outside number gets a source-check row: slide · sentence · quote from the original · URL ·
verdict (맞음 / 고칠 것 / 확인 못 함) · proposed sentence. Look at number, unit, condition, what it is
compared with, publisher, date, overstatement, and the "not our measurement" label (e.g. "자사 측정치 아님"). Apply only
"고칠 것" rows; report "확인 못 함" rows without changing them. Table format and a brief for another
session (GPT or Claude) to do this: `reference/source-check.md`.

## 4. Record
Append to `qa/metrics.json`: `{run, lint_errors, lint_warnings, visual_must, visual_should}`.
After the user's PowerPoint pass (H4), keep their saved file as `build/<name>.edited.pptx` and run
`$PY <bundle>/scripts/edit_count.py build/<name>.pptx build/<name>.edited.pptx --json qa/edit-count.json`;
put `total` into metrics.json `human_edit_count`. Add new repeat defects to `recurring-defects.md`.
Between versions whose slides moved or were added (v1 → v2), pass the new version's map:
`edit_count.py ../v1/build/x.pptx build/x.pptx --map build/x.map.json --json qa/edit-count-v1-v2.json`.
