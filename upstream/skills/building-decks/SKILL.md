---
name: building-decks
description: Assembles a .pptx from deck.yaml; clones a template profile's sample slides, fills placeholders (keeping masters, logos, footers, slide numbers), or edits only named slides of a reference deck in its format; places SVG figures with PNG fallback. Use whenever deck.yaml must become a PowerPoint file.
---

# Building decks

Freedom: low. Run the scripts; do not hand-edit XML. `<bundle>` = the making-slides folder: `${CLAUDE_CONFIG_DIR:-~/.claude}/skills/making-slides` (the installed skill, a sibling of this one).
Python = `$PY` (`scripts/cfg.py python`). Settings and lookup order: the top `SKILL.md`.

## Template mode (a template profile)
```bash
$PY <bundle>/scripts/build_deck.py <vdir> [--profile <profile_dir>]    # reads <vdir>/deck.yaml
```
- The profile folder holds `profile.yaml` (template file per language), `template_map.yaml` (roles,
  sample slides, placeholder idx, palette, fonts, content slot, text budget) and optional rules.
  Format: `reference/profile-format.md`. No profile yet: `<bundle>/scripts/make_sample_profile.py <dir>` writes
  an example from python-pptx's default template; map a real template the same way.
- If the profile has a rules file (`profile.yaml` `rules:`), read its checklist first.
- deck.yaml slide fields: `role` (the roles in template_map.yaml, e.g. cover | toc | section |
  disclaimer | body-dark | body-light | end), `title`, `subtitle`, `team`, `date`, `items` (toc),
  `caption` (section), `governing`, `content: {bullets: [...], figure: {svg, png, alt, box?, embed?,
  natural?}, table: {header, rows, col_widths_in?, font_pt?, row_in?}}` (any mix), `source`, `notes`.
- `table` is a native, editable PowerPoint table (`table_colors` in template_map.yaml). Use it when a
  text-only slide would leave the lower half empty; raise `font_pt` and `row_in` until it fills the slot.
- `source` puts one 10 pt grey line at the bottom of a body slide (model, hardware, condition, public
  or internal); the content slot shrinks by 0.32 in.
- Both bullets and figure: bullets on top (height from line count, `split` in template_map.yaml),
  figure below, top-aligned. `natural: true` keeps the figure's own size and only shrinks to fit.
- Cover title on one line; put the rest in `subtitle`. Section titles short so they do not wrap.
- Figures are fitted into `content_slot_in` keeping aspect.
- A language without a role's layout can borrow it from another language's template
  (`roles.<role>.sample.<lang>: borrow` + `borrow:` block; see profile-format.md).

## Reference mode (edit named slides only)
1. `$PY <bundle>/scripts/profile_reference.py ref.pptx -o qa/profile.yaml --slides <similar slides>`
   lists the fonts, sizes and colors actually used. Write `style.yaml` from it: `colors` (tokens),
   `text` (named styles: font, ea_font, size, bold, color), `selectors` (title, kicker, footer shape
   names). Read the shapes on the target slides first to get those names.
2. Write the target slides in `deck.yaml` (`meta.base`, `meta.style`, `meta.output`, `slides:
   [{n, title, footer, remove: [{text_contains}], add: [panel | text | figure], notes}]`).
   Boxes are inches `[x, y, w, h]`; copy the reference's grid (margins, card sizes, gaps).
   `title` is a string, or runs that keep the title's format with an optional color per run, e.g.
   `[{text: "Trend:", color: yellow}, {text: " Coding Agent — …"}]` to mark one slide's head.
   To change a number or a few words inside a reference text box (keeping colored bullet marks and
   other runs), use `replace: [{name | text_contains, find, with}]`; `find` must sit inside one run.
3. `$PY <bundle>/scripts/fill_slides.py <vdir>` copies the base and edits only those slides.
   `n` is always the base slide number. To add a slide, copy a similar base slide:
   `{id: uc5, clone: 10, ...}`; to swap or place slides, give `meta.order` (base numbers and new ids,
   each once); hard-coded page numbers ("07 / 23") are rewritten with
   `meta.page_number: {pattern: '\d{2} / \d{2}', format: '{n:02d} / {total}'}`. It writes
   `build/<name>.map.json` (final slide → base slide, null for new ones).
4. `lint_pptx.py --base <reference>` must show no `changed_other`; with structure edits add
   `--map build/<name>.map.json` and list the final slide numbers in `--slides`.

## Layout rules
- Keep text inside its box with about 10 % slack; shorten words rather than shrink fonts.
- Minimum 12 pt on slides for body text (10 pt only for footers/sources).
- One source line per slide in the deck's source/footer position.
- Figures: SVG + PNG fallback by default (`embed: png` per figure to switch).
