---
name: drawing-diagrams
description: Draws slide diagrams as draw.io, Mermaid, or SVG in the deck's palette at slot size, records each user instruction as a checkable requirement in a figure spec, and renders SVG plus PNG. Use when a slide needs a flow, architecture, scenario, or sequence figure, or to change an existing figure.
---

# Drawing diagrams

Freedom: medium for layout, low for the rules below. `<bundle>` = the making-slides folder: `${CLAUDE_CONFIG_DIR:-~/.claude}/skills/making-slides` (the installed skill, a sibling of this one).

## Files (per figure id, under `figures/` of the version folder, or the current folder standalone)
- `<id>.fig.yaml`: purpose, source, svg, png, `slot_in: [w, h]`, `min_pt`, `palette`,
  `requirements: [{id, text, check?}]`. check kinds: `label`, `no_label`, `color`,
  `same_size: [label, label]` (draw.io boxes with these exact labels share width and height),
  `same_span: {a: [label…], b: [label…], tol}` (the boxes in a cover the same x range as those in b,
  e.g. a chip row that splits a bar), `same_style: [label]` (same fill, border and text colour, and the border shows on its container).
  Always on for draw.io: `box_contrast` — a bordered box inside a filled box must keep its border
  visible (>= 1.5:1); e.g. a yellow-bordered block on a yellow store box fails.
- `key: [label, ...]`: the key elements (the blocks the slide is about) and `background` (the panel
  colour behind the figure). Key boxes need 3:1 against their container or background, at least
  `key_min_in` (default 0.3 in) per side, and one style per label (`key_*` checks).
- `src/<id>.drawio | .mmd | .svg`: the editable source (keep it; it ships with the deck).
- `<id>.changelog.md`: one line per change request, dated.

## Making a figure
1. Get the slot size from the slide (template content slot or the reference panel).
2. Pick the form: flow/architecture/scenario → draw.io; sequence → Mermaid; tiny icon → SVG.
   2–4 boxes with arrows or a data chart may be better as native PowerPoint objects (ask).
3. draw.io via Python: `slidekit/drawio.py` (`Diagram.box/text/arrow`); 100 units = 1 inch of the
   slot, `size_pt=` gives point size at slot scale. Labels must be plain text: html=0, no
   whiteSpace=wrap, line breaks as "\n". Put labels beside lines as text boxes, not on the line.
4. Render: `$PY <bundle>/scripts/render_figure.py src/<id>.drawio out/ --width-in <slot w>`.
   Mermaid: `<bundle>/scripts/mermaid_figure.sh src/<id>.mmd out/ --width-in <slot w>` (mmdc →
   Chrome inlines the computed CSS → `normalize_svg.py`). The `.mmd` starts with this init line,
   colors from the deck palette:
   `%%{init: {"theme":"base","htmlLabels":false,"markdownAutoWrap":false,"themeCSS":".edgeLabel rect, .labelBkg { opacity: 1 !important; fill: #FFFFFF !important; }","flowchart":{"wrappingWidth":420,"htmlLabels":false,"curve":"linear"},"themeVariables":{"fontFamily":"Pretendard","primaryColor":"#F1F1F5","primaryBorderColor":"#4C4A49","lineColor":"#4C4A49","primaryTextColor":"#2B2A29"}}}%%`
   (htmlLabels false: no foreignObject; opaque edge labels: lines do not show through the text).
   Accent boxes: `classDef hot fill:#FFF3D6,stroke:#062052,stroke-width:2px,color:#062052`.
   `render_figure.py` also removes the CSS colours draw.io writes (`light-dark()`, `var()`): PowerPoint in dark mode
   would use the dark values. `check_figure` fails (`css_color`) if any remain.
5. Check: `$PY <bundle>/scripts/check_figure.py <id>.fig.yaml`; every FAIL must be fixed. Then
   look at the PNG and mark each VISUAL item pass/fail in your reply.

## Figures that come from elsewhere
- SVG drawn by another tool or session: `$PY <bundle>/scripts/normalize_svg.py in.svg out/ --color '#old=#new' …`.
  It applies `<style>` rules as attributes, sets the font (default Pretendard), turns
  `dominant-baseline` into a y shift, expands markers into polygons (PowerPoint drops or misdraws
  these) and maps colors to the deck palette. Copy the original into `src/` first.
  `--viewbox 'x y w h'` crops it (e.g. a chart's own title and source line, which the slide already
  shows) and drops text outside the crop, so the rest of the chart is shown larger.
- SVG whose CSS uses nested selectors (Mermaid, chart libraries): `<bundle>/scripts/foreign_svg.sh in.svg out/ [normalize options]`
  inlines Chrome's computed styles first, then runs `normalize_svg.py`.
- Monospace text diagrams (```text blocks): `$PY <bundle>/scripts/text_figure.py s.txt out/` draws
  glyph outlines with D2Coding (Hangul = 2 columns), so alignment holds on any machine. A line
  starting with `!` is drawn in the accent color. Prefer a real diagram when the slide is central.

## Changing a figure on request (keeps earlier instructions)
1. Add the instruction as a new requirement (with a check when it is machine-checkable).
2. Edit only the affected part of the source; do not redraw from scratch.
3. Append a changelog line, re-render, re-run the check: all old and new requirements must pass.
   A FAIL on an older requirement means the change undid an earlier instruction: fix the source,
   do not drop the requirement (tested in `tests/test_mermaid_cumulative.py`). Change an old
   requirement only when the user's new instruction replaces it; say why in its text.
4. Turn each review remark into a requirement with a check where one exists, so the next run
   catches it. Examples from the customer intro deck (2026-11-27):
   - "the 140K blocks differ in size" → `check: {same_size: [140K 문맥, 같은 140K 문맥]}`
   - "the KV block in the store is invisible" → `key: [세션 X\n턴 1 KV]` + `check: {same_style: [...]}`
   - "the chips do not line up with the turn-4 bar" → `check: {same_span: {a: [chips], b: [로드 42K, 6K]}}`
   - "the old baseline text was wrong" → `check: {no_label: 48K를 매 턴}` plus a label for the new one

## Style
- Colors only from the deck palette (company: template_map.yaml `palette`; reference: style.yaml).
  KV/storage path = accent (e.g. yellow), requests/new compute = second accent, baseline = grey.
- Font: the deck's font with a fallback (`render_figure.py --font-fallback Pretendard`).
- Containers and blocks: a bordered block must keep its border visible on the box that holds it
  (`box_contrast`). Draw the same thing the same way everywhere it appears (`same_style`).
- Quantities: bar and block lengths are proportional to the amount; write the scale in the source
  (e.g. 600 units = 48K). Equal amounts get equal sizes. A baseline ("without X") row shows what
  really happens, e.g. every turn recomputes the whole context so far: 30/36/42/48K, not one 48K
  bar. Assumed numbers are marked "가정"/"assumed" in fig.yaml and in the speaker notes.
- Names: no symbol that reads as an operator in labels (a lone X, ×, +). Use names: "세션 A",
  "세션별 KV". `check_figure` warns (`operator_label`).
- Smallest label ≥ 12 pt at slot size. Transparent background; the slide panel shows through.
- No remote fonts or images inside SVGs.
