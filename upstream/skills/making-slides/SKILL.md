---
name: making-slides
description: Plans, builds, and reviews PowerPoint decks end to end, on any template via a template profile folder, or by filling chosen slides of a reference pptx in its format. Use to make, rebuild, revise, or fill slides of a presentation or deck; runs outline, diagrams, build, and review with checkpoints.
---

# Making slides

One entry point. Run the stages below in order; each stage names the sub-skill to load with the
Skill tool. Scripts: `<this dir>/scripts/`. A company skill may call this one with its own template
profile; then use the profile and rules it passes.

## Settings (before the first script)
Each setting is taken from, in order: (a) the caller — a template profile folder passed as
`--profile` or `MAKING_SLIDES_PROFILE` (its `profile.yaml` can hold any setting); (b) environment
variables `MAKING_SLIDES_<KEY>` (e.g. `MAKING_SLIDES_SOFFICE`); (c) `config.yaml` in the user config
folder (`MAKING_SLIDES_CONFIG_DIR`, default `~/.config/making-slides/`) — or `config.md` there, a hand-written note: if it exists, read
it; (d) tools on PATH. Keys and an example: `config.example.yaml`.
1. Run `python3 <this dir>/scripts/cfg.py --check python slides_root tools.soffice tools.drawio` (add
   `profile` for template mode, `tools.mmdc` for Mermaid, `official_pptx_glob` before review: the
   OOXML validator). It lists missing keys (`python` is missing
   when it cannot import python-pptx), keys left at the built-in default ("default only"), and the
   user config folder. `$PY` below = `cfg.py python`.
2. Something missing or "default only", and you can talk to the user → ask with AskUserQuestion
   before any other step (the path, or install it: the message names the tool and where to get it).
   Then ask once more, also with AskUserQuestion, whether to save the answers; on yes run
   `cfg.py --save key=value …` — it writes only to `config.yaml` in the user config folder the check
   printed (`MAKING_SLIDES_CONFIG_DIR` when set). Never write a config file anywhere else. Re-run the
   check; go on only when it says ok. On no, pass the answers as `MAKING_SLIDES_<KEY>` for this run.
3. As a subagent or headless run → do not ask: stop and report the missing list from `cfg.py --check`
   with the install hints. ("default only" alone is not a stop.)

## 0. Set up the version folder
1. Short topic: 3–4 lowercase English words with hyphens (e.g. `customer-intro`).
2. Folder: `<slides_root>/<YYYY-MM-DD>-<topic>/v<N>/` (`date +%F`). New storyline, audience,
   language, or the user says "new version" → next N, copying the previous `deck.yaml`, `style.yaml`
   and `figures/`. Small fixes stay in the same version folder. Review rounds on a finished deck (figure fixes,
   wording, numbers) are small fixes: same folder, see "Review rounds" below.
3. Pick the mode:

| Mode | When | Base file |
|---|---|---|
| template | new deck on a template | the profile's template for the language (never edit the original) |
| reference | user names a pptx and the slides to change | copy of the reference in `<date-topic>/reference/` |
| marp-import | user has a Marp deck | `scripts/import_marp.py deck.md <vdir> --figure-map map.yaml --sections '1=…;9=…' --render` → deck.yaml + text figures, then template mode. Keep the call in `<vdir>/import.sh`; edit there, not in deck.yaml |

Reference lookup: an absolute path, or a file name searched in `ref_dir` (settings);
several matches → ask. `ref_dir` is read-only: copy first.

Version folder layout:
```
deck.yaml  style.yaml (reference mode)  outline.md
figures/src/*.drawio|*.mmd|*.svg   figures/<id>.fig.yaml   figures/<id>.changelog.md
figures/out/*.svg + *.png          build/<name>.pptx  build/<name>.pdf
qa/lint.json  qa/slide-*.png  qa/visual-review.md  qa/metrics.json
```

## 1. Outline — skill `outlining-talks`
Template mode: full outline. Reference mode: read the whole reference deck first
(`slide_text.py` of the official pptx skill) to learn what the deck is about and the flow around the
target slides; outline only the target slides.
**H1 (human):** show the slide table (slide, title, one message, evidence, figure idea) and wait for
approval. If the request says to report instead of waiting, record the choices in the result report.

## 2. Assemble a sample — skill `building-decks`
Build 3–6 representative slides first (template mode) or the target slides (reference mode).
**H2 (human):** show the rendered sample before drawing every figure.

## 3. Figures — skill `drawing-diagrams`
One `figures/<id>.fig.yaml` per figure; user instructions become requirement items. Draw at the slot
size from stage 2. **H3 (human):** figure meaning and labels.

## 4. Full build — skill `building-decks`
Template mode: `scripts/build_deck.py <vdir>`. Reference mode: `scripts/fill_slides.py <vdir>`.

## 5. Review — skill `reviewing-slides`
Lint + official validate + render + fresh-eyes visual QA. Fix in `deck.yaml` or the figure source,
rebuild, re-render only changed slides. Same defect three times → stop and show the user.
Decks with outside numbers also get the source check (`reviewing-slides` §3).

## 6. Finish
- Copy the PDF from `qa/` to `build/`. Write `qa/metrics.json`: lint errors/warnings per run and,
  once the user returns an edited pptx as `build/<name>.edited.pptx`, the human edit count.
- Template mode: also export a Marp copy for reading and sharing:
  `$PY scripts/spec_to_marp.py <vdir> [--html]` → `export/deck.marp.md` (+ `deck.html` via marp-cli).
  Tables become Markdown tables, figures SVG links, sources and notes keep their text. The pptx stays the deliverable.
- **H4 (human):** open the pptx in PowerPoint on the user's PC (fonts, numbers, SVG, notes), once in
  light and once in dark mode (Office theme). The LibreOffice render here is an approximation and
  shows light mode only.
- Report: path, what changed per slide, choices made and why, remaining defects.

## Review rounds (user feedback on a built deck)
Each round (1차, 2차, …) runs the same stages on the named slides only:
1. Copy the current build to `qa/pre-<date>/<name>.round<N>.pptx` before changing anything.
2. Load the sub-skills with the Skill tool in order: `drawing-diagrams` for figures (each remark
   becomes a fig.yaml requirement with a check where possible), `building-decks`
   (`fill_slides.py`), `reviewing-slides` (validate, lint with `--base` and `--map`, render, visual
   review). Do not run the scripts by hand outside these skills.
3. Prove only the named slides changed: `edit_count.py qa/pre-…/<name>.round<N>.pptx build/<name>.pptx`.
4. Append a section per round to one report: what changed per slide, checks, open decisions, and a
   skill-usage table (stage · skill · what was done). Close decisions the user answered.
5. A remark that a check should have caught → add or widen the check, with a test that fails on
   the old figure and passes on the fixed one, and a line in `recurring-defects.md`.

## Rules
- Only slides named by the user change in reference mode; lint `--base` proves the rest is untouched.
- Reference format wins over the company template when they differ.
- Numbers only from the given sources; mark estimates as estimates; one source line per slide.
- Never write into `template_dir` or `ref_dir`.
