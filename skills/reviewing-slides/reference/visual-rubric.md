# Visual review rubric

Report each defect with slide, location, fix, and severity (must / should).

1. Text overflow or cut off at a box or slide edge (check first).
2. Overlaps: text through shapes or lines, arrows crossing labels, stacked elements.
3. Spacing: gaps < 0.3 in, uneven gaps, margins < 0.5 in from slide edges.
4. Alignment: columns, title height across slides of the same type, same card layout across slides.
5. Contrast: low-contrast text or icons.
6. Breaks: word or number split across lines, number apart from its unit, one short orphan word.
7. Leftover placeholder or guide text.
8. Diagram: legible at slide size, flow understandable without narration, palette roles respected.
9. Consistency with neighbouring slides: fonts, sizes, kicker/title position, footer style.
10. Message: the slide's one message (from the outline) is visible as text.
11. Evidence: every number has a condition and a source line; estimates are marked.

12. Sizes: do not estimate point sizes from pixels. Use the lint numbers (`min_font`,
    `figure_text`) given with the renders; report a size defect only when lint flags it or text
    is clearly unreadable at 110 dpi.
13. Titles: cover title, section titles and body titles each on one line (lint `title_wrap`).
14. Key elements: you get the key list from each figure's `fig.yaml` (`key:`). For each key, look at
    the PNG: can you find it within 3 seconds, and does every copy of it look the same (shape,
    colour, border)? A key you cannot find, or one whose copies look different, is a **must**.
15. Quantities: lengths match the numbers written on them; equal amounts look equal; a "without"
    baseline shows what really happens; assumed numbers say so.

Scores 1–5 per slide: content clarity, visual integrity, visual consistency.
Known repeats and the checks that catch them: `recurring-defects.md`.
Note: renders use LibreOffice in light mode only. PowerPoint in dark mode can recolour SVGs that
still carry CSS colours (`check_figure` `css_color` catches them); H4 covers the rest.
Renders use LibreOffice. `render_deck.sh` turns off LibreOffice's Hangul/Latin auto-spacing, so
gaps like "KV 로" in a render are real spaces in the text. Line breaks still differ from PowerPoint when
the deck's fonts are missing (lint `font_missing`); install fonts from their official source first.
