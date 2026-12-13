# Template profile format

A template profile is a folder that tells `build_deck.py` how to use one slide template.

```
<profile>/
  profile.yaml        name, template_dir (optional), templates: {<lang>: file.pptx}, template_map,
                      rules (optional), and any setting from config.example.yaml (e.g. ref_dir)
  template_map.yaml   how to fill the template (below)
  <rules>.md          optional: the template's own rules; the builder reads its checklist first
```

`template_dir` defaults to the profile folder; relative template names are resolved against it.
Keep machine paths (`template_dir`, `ref_dir`) out of a profile that lives in git: put them in the
user's `config.yaml` under `profiles.<profile name>` instead; those values override `profile.yaml`.
```yaml
profiles:
  my-company-2026:
    template_dir: ~/templates/my-company
    ref_dir: ~/slide-refs/my-company
```

## template_map.yaml
```yaml
slide_size_in: [13.333, 7.5]
palette: {dark: "#15182D", accent: "#FFB81C", white: "#FFFFFF"}   # names usable below
fonts: {en: {latin: Arial, ea: Arial}, kr: {latin: Arial, ea: Pretendard}}
content_slot_in: [x, y, w, h]          # where figures, bullets and tables go on body slides
roles:
  cover: {sample: {en: 1, kr: 1}, slots: {title: {en: 0, kr: 0}, subtitle: {en: 1, kr: 1}}}
  body-light: {sample: {en: 6, kr: 5}, slots: {title: {en: 0, kr: 0}, content: {en: 1, kr: 1}}}
  disclaimer:                           # a language without this layout borrows it
    sample: {en: 4, kr: borrow}
    borrow: {host_role: body-dark, from_lang: en, from_sample: 4,
             title_shape: "<shape name>", text_shape: "<shape name>", title_idx: {kr: 0}}
    slots: {}
guide_slides: {en: [8, 9]}             # template slides that are guides, never shipped
split: {bullet_line_in: 0.42, chars_per_line: 70, gap_in: 0.2, figure_align: left}
source_line: {box_in: [x, y, w, h], size_pt: 10, color: "#7F7F7F"}
text_budget: {title: {en: 60, kr: 34}, governing: {en: 120, kr: 65}}
table_colors: {head_fill: dark, head_text: white, text: "#333333", band: "#F1F1F5", fill: white}
```
- `sample` is the 1-based slide number in that language's template; `slots` map deck.yaml fields to
  placeholder idx. Find them with python-pptx (`slide.placeholders` → `placeholder_format.idx`).
- Slide-number placeholders (idx 12 in many templates) are kept even when empty.
- Example: `<bundle>/scripts/make_sample_profile.py <dir>` (`<bundle>` = the making-slides skill folder) writes a full working profile.
