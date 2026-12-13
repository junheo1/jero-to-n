# Recurring defects and what catches them

From the visual reviews of two decks (2026-11-26 and 27): a customer intro deck (use-case slides, reference mode) and a product intro deck (25 slides, template mode).
User edits are not in yet; when `edit_count.py` data arrives, add rows from it.

| Defect (seen in) | Caught by | Level |
|---|---|---|
| Gaps between Hangul and Latin/digits in renders ("KV 로") (customer deck 7–10, all) | `render_deck.sh` turns off LibreOffice auto-spacing; not a deck defect | fixed in render |
| Fonts missing, so wraps differ (customer deck) | lint `font_missing`; Arial etc. count as present via metric-compatible Liberation fonts | warn |
| Title wraps into the next placeholder (product deck cover) / section title wraps with an orphan (product deck 19) | lint `overflow`, `orphan_wrap` now resolve sizes inherited from layout and master | error / warn |
| Arrow or line through a label (customer deck 7, 10) | `check_figure.py` `label_line` (draw.io sources) | FAIL |
| Boxes joined by an arrow too close, arrowhead touches the box (customer deck 8: 0.09 in) | `check_figure.py` `box_gap` (< 0.25 in) | WARN |
| Grey text on grey or blue fills (customer deck 8, 9, 10) | `check_figure.py` `contrast` (< 3:1 FAIL, < 4.5:1 WARN; free labels need spec `background`) | FAIL / WARN |
| Figure text too small at its shown size (product deck 13 raised by review) | lint `figure_text` measures it (SVG font-size or text_figure `data-font-px` × shown width) | warn |
| Reviewer estimated sizes from a low-dpi render and got them wrong (product deck 13: said 8–9 pt, measured 12.3 pt) | rubric: sizes come from lint numbers, not pixels | process |
| Long bullet wraps with a hanging indent (product deck 22) | `build_deck.py` budget warning (`text_budget`, `split.chars_per_line`) | build warning |
| Foreign SVG with CSS, markers, `sans-serif` → boxes for Hangul, lost arrows in PowerPoint (product deck) | `normalize_svg.py` before use | fixed in pipeline |
| ASCII diagrams misaligned without the mono font (product deck) | `text_figure.py` (glyph outlines) | fixed in pipeline |
| Figures under bullets centred with different widths (product deck) | `template_map.yaml` `split.figure_align: left` | fixed in builder |
| Slide title wraps to two lines in PowerPoint though the box is tall enough, so `overflow` stays silent (customer deck 11, user 2026-11-27) | `lint_pptx.py` `title_wrap`: error above `TITLE_ERROR` (90 % of the box width), warning above `TITLE_WARN` (89 %); title = placeholder TITLE or style.yaml `selectors.title` | error / warn |
| Titles at 0.908 and 0.923 of the box width wrapped in PowerPoint; 0.889 and 0.890 stayed on one line (customer deck 10–11, user 2026-11-27) | the `title_wrap` limits `TITLE_ERROR` 0.90 and `TITLE_WARN` 0.89 sit between these measurements | error / warn |
| Block inside a same-coloured container loses its border, so the "same" block looks different (customer deck 7 store, user 2026-11-27) | `check_figure.py` `box_contrast` (FAIL for a lost border, WARN for a faint borderless box) and requirement check `same_style` | error |
| draw.io SVGs carry CSS `light-dark()` colours (31–66 per figure); PowerPoint dark mode recolours them (customer deck, user 2026-11-27) | `render_figure.py` strips them (`normalize_svg.strip_css_colors`); `check_figure.py` `css_color` FAIL | error |
| Key block hard to find / copies look different; visual review gave only should (customer deck 7) | fig.yaml `key:` → `key_contrast` 3:1, `key_size`, `key_same_style`; rubric item 14 makes it a must | error |
| Operator-like names in labels ("세션 X" read as ×) (customer deck 9) | `check_figure.py` `operator_label` WARN; style rule in drawing-diagrams | warn |
| A label row (chips) meant to split a bar runs past the bar ends; visual review gave only should (customer deck 11) | fig.yaml `check: {same_span: {a: [chips], b: [bar segments]}}` | error |

Still visual only (no check yet): empty space under a short figure, mixed arrow glyphs in text
diagrams, card condition text too small for the space (customer deck), title height drift.
