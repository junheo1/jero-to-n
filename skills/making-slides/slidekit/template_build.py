"""Build a deck from a template profile by cloning role sample slides and filling placeholders."""
import copy
from pathlib import Path

import yaml
from pptx import Presentation
from pptx.util import Inches

from . import config, images

NS_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


class BuildError(ValueError):
    pass


def load_map(profile=None):
    return config.load_profile(profile)["map"]


def clone_sample(prs, sample):
    """Append a slide that copies the sample's shape tree (keeps the slide-number field)."""
    new = prs.slides.add_slide(sample.slide_layout)
    tree = new.shapes._spTree
    for el in list(tree)[2:]:            # keep nvGrpSpPr and grpSpPr
        tree.remove(el)
    for el in list(sample.shapes._spTree)[2:]:
        tree.append(copy.deepcopy(el))
    return new


def placeholder(slide, idx):
    for ph in slide.placeholders:
        if ph.placeholder_format.idx == idx:
            return ph
    raise BuildError(f"placeholder idx {idx} not on slide (layout {slide.slide_layout.name})")


def set_paragraphs(ph, items):
    """items: str, or list of str / {text, level}. Keeps inherited formatting."""
    if isinstance(items, str):
        items = [items]
    tf = ph.text_frame
    for p in list(tf.paragraphs)[1:]:
        p._p.getparent().remove(p._p)
    first = True
    for it in items:
        text, level = (it, 0) if isinstance(it, str) else (it["text"], it.get("level", 0))
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        for r in list(p.runs)[1:]:
            r._r.getparent().remove(r._r)
        if p.runs:
            p.runs[0].text = text
        else:
            p.add_run().text = text
        p.level = level
        first = False


def drop_slide(prs, slide):
    sld_ids = prs.slides._sldIdLst
    for sid in list(sld_ids):
        if prs.part.related_part(sid.get(f"{{{NS_R}}}id")) is slide.part:
            prs.part.drop_rel(sid.get(f"{{{NS_R}}}id"))
            sld_ids.remove(sid)
            return
    raise BuildError("slide to drop not found")


def build(spec, deck_dir, out_path, tmap=None, profile=None):
    """spec: dict with meta.lang and slides [{role, fields..., content..., notes}].
    profile: template profile folder (else spec meta.profile, MAKING_SLIDES_PROFILE, user config)."""
    prof = config.load_profile(profile or (spec.get("meta") or {}).get("profile"))
    tmap = tmap or prof["map"]
    cfg = prof
    lang = spec["meta"]["lang"]
    tpl = prof["templates"][lang]
    prs = Presentation(tpl)
    originals = list(prs.slides)
    warnings = []
    for i, s in enumerate(spec["slides"], 1):
        role = tmap["roles"].get(s["role"])
        if role is None:
            raise BuildError(f"slide {i}: unknown role {s['role']!r}; roles: {sorted(tmap['roles'])}")
        sample_no = role["sample"].get(lang)
        if sample_no is None:
            warnings.append(f"slide {i}: role {s['role']} has no {lang} sample; skipped")
            continue
        if sample_no == "borrow":
            host = tmap["roles"][role["borrow"]["host_role"]]["sample"][lang]
            slide = clone_sample(prs, originals[host - 1])
        else:
            slide = clone_sample(prs, originals[sample_no - 1])
        for field, idx_by_lang in role["slots"].items():
            if field == "content" or field not in s:
                continue
            set_paragraphs(placeholder(slide, idx_by_lang[lang]), s[field])
        if s["role"] == "disclaimer" and sample_no == "borrow":
            borrow_disclaimer(slide, lang, role, cfg)
        content = s.get("content")
        if content is not None:
            ph = placeholder(slide, role["slots"]["content"][lang])
            lay = tmap
            if s.get("source"):                 # leave the source line free
                x, y, w, h = tmap["content_slot_in"]
                lay = dict(tmap, content_slot_in=[x, y, w, h - 0.32])
                ph.left, ph.top, ph.width, ph.height = _emu_box(lay["content_slot_in"])
            fill_content(slide, ph, content, deck_dir, lay)
        for ph in list(slide.placeholders):     # empty optional slots would show prompt text
            if ph.placeholder_format.idx != 12 and ph.has_text_frame and not ph.text_frame.text.strip():
                ph._element.getparent().remove(ph._element)
        if s.get("source"):
            add_source_line(slide, s["source"], tmap)
        warnings += budget_warnings(i, s, lang, tmap)
        if s.get("notes"):
            slide.notes_slide.notes_text_frame.text = s["notes"]
    for sl in originals:
        drop_slide(prs, sl)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(out_path)
    return warnings


def _emu_box(box_in):
    return tuple(int(Inches(v)) for v in box_in)


def _png_size_in(png, natural_dpi=96 * 2):
    """Natural size in inches of a PNG rendered at scale 2 from a 96-dpi SVG."""
    from PIL import Image
    with Image.open(png) as im:
        return im.size[0] / natural_dpi, im.size[1] / natural_dpi


def fill_content(slide, ph, content, deck_dir, tmap):
    """bullets only, figure only, or bullets on top and the figure below in the content slot."""
    sx, sy, sw, sh = tmap["content_slot_in"]
    bullets, fig = content.get("bullets"), content.get("figure")
    table = content.get("table")
    fig_area = (sx, sy, sw, sh)
    if bullets:
        set_paragraphs(ph, bullets)
        if fig or table:
            lay = tmap.get("split", {})
            per_line = lay.get("bullet_line_in", 0.42)
            lines = sum(1 + len(b if isinstance(b, str) else b["text"]) // lay.get("chars_per_line", 70)
                        for b in bullets)
            bh = min(per_line * lines + 0.15, sh * 0.5)
            ph.left, ph.top, ph.width, ph.height = _emu_box((sx, sy, sw, bh))
            gap = lay.get("gap_in", 0.2)
            fig_area = (sx, sy + bh + gap, sw, sh - bh - gap)
    elif fig or table:
        ph._element.getparent().remove(ph._element)
    if table:
        add_table(slide, table, fig_area, tmap)
        return
    if not fig:
        return
    png = Path(deck_dir, fig["png"])
    box_in = fig.get("box", fig_area)
    ax, ay, aw, ah = box_in
    nw, nh = _png_size_in(png)
    # natural: keep one text size across slides (shrink only to fit); else fill the area.
    k = min(1.0, aw / nw, ah / nh) if fig.get("natural") else min(aw / nw, ah / nh)
    top = ay if bullets else ay + (ah - nh * k) / 2      # under bullets the figure follows the text
    left = ax if bullets and tmap.get("split", {}).get("figure_align", "left") == "left" else ax + (aw - nw * k) / 2
    box_in = (left, top, nw * k, nh * k)
    images.add_svg_picture(slide, Path(deck_dir, fig["svg"]) if fig.get("svg") else None, png,
                           _emu_box(box_in), name=fig.get("name", "figure"), alt=fig.get("alt"),
                           embed=fig.get("embed", "svg" if fig.get("svg") else "png"))


def borrow_disclaimer(slide, lang, role, cfg):
    """KR has no disclaimer layout: put the EN disclaimer title and text on a KR body slide."""
    spec = role["borrow"]
    en = Presentation(cfg["templates"][spec["from_lang"]])
    layout = en.slides[spec["from_sample"] - 1].slide_layout
    by_name = {sh.name: sh for sh in layout.shapes}
    title_ph = placeholder(slide, spec["title_idx"][lang])
    set_paragraphs(title_ph, by_name[spec["title_shape"]].text_frame.text.strip())
    for ph in list(slide.placeholders):
        if ph.placeholder_format.idx not in (spec["title_idx"][lang], 12):
            ph._element.getparent().remove(ph._element)
    slide.shapes._spTree.append(copy.deepcopy(by_name[spec["text_shape"]]._element))


def budget_warnings(i, s, lang, tmap):
    """Text that is likely to wrap or crowd the slide (text_budget in template_map.yaml)."""
    b = tmap.get("text_budget", {})
    out = []
    for field in ("title", "governing"):
        limit = b.get(field, {}).get(lang)
        if limit and isinstance(s.get(field), str) and len(s[field]) > limit:
            out.append(f"slide {i}: {field} has {len(s[field])} chars > {limit}; shorten")
    bullets = (s.get("content") or {}).get("bullets") or []
    cpl = tmap.get("split", {}).get("chars_per_line", 70)
    for k, it in enumerate(bullets, 1):
        text = it if isinstance(it, str) else it["text"]
        if len(text) > cpl:
            out.append(f"slide {i}: bullet {k} has {len(text)} chars > {cpl}; it wraps, shorten or move to notes")
    if len(bullets) > b.get("bullets_max_lines", 7):
        out.append(f"slide {i}: {len(bullets)} bullets > {b.get('bullets_max_lines')}; split the slide")
    return out


def add_source_line(slide, text, tmap):
    """One small source line above the copyright band (template body slides have no source slot)."""
    from pptx.dml.color import RGBColor
    from pptx.util import Pt
    st = tmap.get("source_line", {})
    box = _emu_box(st.get("box_in", (0.52, 6.78, 12.285, 0.24)))
    tb = slide.shapes.add_textbox(*box)
    tb.name = "source"
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    run = tf.paragraphs[0].add_run()
    run.text = text
    run.font.size = Pt(st.get("size_pt", 10))
    run.font.color.rgb = RGBColor.from_string(st.get("color", "7F7F7F").lstrip("#"))


def add_table(slide, spec, area_in, tmap):
    """Native, editable table under the bullets (or in the whole content slot).
    spec: {header: [...], rows: [[...]], col_widths_in?: [...], font_pt?: 14}"""
    from pptx.dml.color import RGBColor
    from pptx.enum.text import MSO_ANCHOR
    from pptx.util import Pt
    st = tmap.get("table", {})
    header, rows = spec["header"], spec["rows"]
    ax, ay, aw, ah = area_in
    size = spec.get("font_pt", st.get("font_pt", 14))
    row_h = spec.get("row_in", st.get("row_in", 0.42))
    h = min(ah, row_h * (len(rows) + 1))
    shape = slide.shapes.add_table(len(rows) + 1, len(header), *_emu_box((ax, ay, aw, h)))
    shape.name = spec.get("name", "table")
    tbl = shape.table
    widths = spec.get("col_widths_in")
    if widths:
        k = aw / sum(widths)
        for i, w in enumerate(widths):
            tbl.columns[i].width = int(Inches(w * k))
    # template_map.yaml `table_colors` (hex or palette names); defaults: dark header, light bands
    pal = tmap.get("palette", {})
    want = dict({"head_fill": "#15182D", "head_text": "#FFFFFF", "text": "#333333", "band": "#F1F1F5",
                 "fill": "#FFFFFF"}, **(tmap.get("table_colors") or {}))
    colors = {k: pal.get(v, v) for k, v in want.items()}

    def fill_cell(cell, text, bold, fg, bg):
        cell.text = str(text)
        cell.fill.solid()
        cell.fill.fore_color.rgb = RGBColor.from_string(bg.lstrip("#"))
        cell.margin_left = cell.margin_right = Inches(0.08)
        cell.margin_top = cell.margin_bottom = Inches(0.04)
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        for p in cell.text_frame.paragraphs:
            for r in p.runs:
                r.font.size = Pt(size)
                r.font.bold = bold
                r.font.color.rgb = RGBColor.from_string(fg.lstrip("#"))

    for j, t in enumerate(header):
        fill_cell(tbl.cell(0, j), t, True, colors["head_text"], colors["head_fill"])
    for i, row in enumerate(rows, 1):
        for j, t in enumerate(row):
            fill_cell(tbl.cell(i, j), t, j == 0, colors["text"], colors["band"] if i % 2 == 0 else colors["fill"])
    return shape
