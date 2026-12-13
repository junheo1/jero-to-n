"""Apply slide edits from a deck spec to an existing deck (reference mode or template mode).

Only slides listed in the spec are touched. Geometry is in inches; colors and text
styles come from a style file (tokens), so a deck follows its own reference format.
"""
from pathlib import Path

from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Inches, Pt

from . import images

ALIGN = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT}
ANCHOR = {"top": MSO_ANCHOR.TOP, "middle": MSO_ANCHOR.MIDDLE, "bottom": MSO_ANCHOR.BOTTOM}


class SpecError(ValueError):
    pass


def _rgb(style, token):
    value = style["colors"].get(token, token)
    if not (isinstance(value, str) and len(value.lstrip("#")) == 6):
        raise SpecError(f"unknown color token {token!r}; add it to style colors")
    return RGBColor.from_string(value.lstrip("#"))


def _box(spec_box):
    if len(spec_box) != 4:
        raise SpecError(f"box needs [x, y, w, h] in inches, got {spec_box}")
    return tuple(int(Inches(v)) for v in spec_box)


def _set_text_keep_format(shape, text, style=None):
    """Replace the text of a shape, keeping the first run's formatting.

    text is a string, or a list of runs [{text, color?}, ...] (or plain strings) for a title whose head
    gets its own color, e.g. [{"text": "Trend:", "color": "yellow"}, " Coding Agent"]. Every run copies the
    first run's format; color is a style color token or #RRGGBB."""
    import copy
    segs = [text] if isinstance(text, str) else list(text)
    segs = [{"text": sg} if isinstance(sg, str) else sg for sg in segs]
    tf = shape.text_frame
    paras = tf.paragraphs
    first = paras[0]
    runs = first.runs
    if runs:
        runs[0].text = segs[0]["text"]
        for r in runs[1:]:
            r._r.getparent().remove(r._r)
    else:
        first.text = segs[0]["text"]
    for p in paras[1:]:
        p._p.getparent().remove(p._p)
    r0 = first.runs[0]
    prev = r0._r
    for sg in segs[1:]:
        el = copy.deepcopy(r0._r)
        prev.addnext(el)
        prev = el
    for run, sg in zip(first.runs, segs):
        run.text = sg["text"]
        if sg.get("color"):
            run.font.color.rgb = _rgb(style or {"colors": {}}, sg["color"])


def _match(shape, sel):
    if "name" in sel and shape.name != sel["name"]:
        return False
    if "text_contains" in sel:
        if not shape.has_text_frame or sel["text_contains"] not in shape.text_frame.text:
            return False
    if "placeholder_idx" in sel:
        if not shape.is_placeholder or shape.placeholder_format.idx != sel["placeholder_idx"]:
            return False
    return True


def find_shapes(slide, sel):
    return [s for s in slide.shapes if _match(s, sel)]


def _apply_text_style(run, style, name):
    ts = style["text"].get(name)
    if ts is None:
        raise SpecError(f"unknown text style {name!r}; add it to style text")
    f = run.font
    f.name = ts["font"]
    f.size = Pt(ts["size"])
    f.bold = bool(ts.get("bold", False))
    f.color.rgb = _rgb(style, ts["color"])
    if ts.get("ea_font"):
        rpr = run._r.get_or_add_rPr()
        ea = rpr.find("{http://schemas.openxmlformats.org/drawingml/2006/main}ea")
        if ea is None:
            from lxml import etree
            ea = etree.SubElement(rpr, "{http://schemas.openxmlformats.org/drawingml/2006/main}ea")
        ea.set("typeface", ts["ea_font"])


def add_text(slide, item, style):
    x, y, w, h = _box(item["box"])
    tb = slide.shapes.add_textbox(Emu(x), Emu(y), Emu(w), Emu(h))
    if item.get("name"):
        tb.name = item["name"]
    tf = tb.text_frame
    tf.word_wrap = True
    for side in ("left", "right", "top", "bottom"):
        setattr(tf, f"margin_{side}", 0)
    tf.vertical_anchor = ANCHOR[item.get("anchor", "top")]
    paras = item["paras"] if "paras" in item else [{"text": item["text"], "style": item["style"]}]
    for i, para in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = ALIGN[para.get("align", item.get("align", "left"))]
        if para.get("space_before"):
            p.space_before = Pt(para["space_before"])
        runs = para["runs"] if "runs" in para else [{"text": para["text"], "style": para.get("style", item.get("style"))}]
        for r in runs:
            run = p.add_run()
            run.text = r["text"]
            _apply_text_style(run, style, r["style"])
    return tb


def add_panel(slide, item, style):
    x, y, w, h = _box(item["box"])
    kind = MSO_SHAPE.ROUNDED_RECTANGLE if item.get("rounded", True) else MSO_SHAPE.RECTANGLE
    shp = slide.shapes.add_shape(kind, Emu(x), Emu(y), Emu(w), Emu(h))
    if item.get("name"):
        shp.name = item["name"]
    if kind == MSO_SHAPE.ROUNDED_RECTANGLE:
        shp.adjustments[0] = item.get("radius", style.get("panel_radius", 0.05))
    shp.fill.solid()
    shp.fill.fore_color.rgb = _rgb(style, item.get("fill", "panel"))
    if item.get("line"):
        shp.line.color.rgb = _rgb(style, item["line"])
        shp.line.width = Pt(item.get("line_width", 1))
    else:
        shp.line.fill.background()
    shp.shadow.inherit = False
    return shp


def add_figure(slide, item, deck_dir):
    box = _box(item["box"])
    svg = Path(deck_dir, item["svg"]) if item.get("svg") else None
    png = Path(deck_dir, item["png"])
    embed = item.get("embed", "svg" if svg else "png")
    return images.add_svg_picture(slide, svg, png, box, name=item.get("name"),
                                  alt=item.get("alt"), embed=embed)


def set_notes(slide, text):
    slide.notes_slide.notes_text_frame.text = text


def replace_in_runs(slide, rep):
    """Replace text inside the runs of matching shapes, keeping every run's own format.

    rep = {name? | text_contains?, find, with}. `find` must sit inside one run of a matching shape
    (a reference bullet with a colored mark keeps its mark); otherwise SpecError."""
    sel = {k: rep[k] for k in ("name", "text_contains", "placeholder_idx") if k in rep}
    if not sel:
        raise SpecError(f"replace needs name or text_contains: {rep}")
    count = 0
    for shape in find_shapes(slide, sel):
        if not shape.has_text_frame:
            continue
        for para in shape.text_frame.paragraphs:
            for run in para.runs:
                if rep["find"] in run.text:
                    run.text = run.text.replace(rep["find"], rep["with"])
                    count += 1
    if not count:
        raise SpecError(f"replace: {rep['find']!r} is not inside one run of a shape matching {sel}")
    return f"replaced {rep['find']!r} x{count}"


def apply_slide(slide, sspec, style, deck_dir):
    """Apply one slide's edits. Returns a list of change descriptions."""
    log = []
    for sel in sspec.get("remove", []):
        hits = find_shapes(slide, sel)
        if not hits:
            raise SpecError(f"remove: nothing matches {sel}")
        for s in hits:
            s._element.getparent().remove(s._element)
            log.append(f"removed {s.name}")
    for rep in sspec.get("replace", []):
        log.append(replace_in_runs(slide, rep))
    for key, sel_key in (("title", "title_sel"), ("kicker", "kicker_sel"), ("footer", "footer_sel")):
        if key in sspec:
            sel = sspec.get(sel_key) or style["selectors"][key]
            hits = find_shapes(slide, sel)
            if len(hits) != 1:
                raise SpecError(f"{key}: selector {sel} matched {len(hits)} shapes, need 1")
            _set_text_keep_format(hits[0], sspec[key], style)
            log.append(f"{key} set")
    for item in sspec.get("add", []):
        kind = item["type"]
        if kind == "panel":
            add_panel(slide, item, style)
        elif kind == "text":
            add_text(slide, item, style)
        elif kind == "figure":
            add_figure(slide, item, deck_dir)
        else:
            raise SpecError(f"unknown add type {kind!r} (panel | text | figure)")
        log.append(f"added {kind} {item.get('name', '')}".strip())
    if "notes" in sspec:
        set_notes(slide, sspec["notes"])
        log.append("notes set")
    return log


# --- structure edits for reference mode: clone, reorder, renumber -------------------------------
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def clone_slide(prs, src):
    """Append a copy of `src` (same layout, shapes, image/media relations; notes copied as text)."""
    import copy
    new = prs.slides.add_slide(src.slide_layout)
    for shp in list(new.shapes):
        shp._element.getparent().remove(shp._element)
    rid_map = {}
    for rid, rel in src.part.rels.items():
        if rel.reltype.endswith(("/slideLayout", "/notesSlide")):
            continue
        rid_map[rid] = new.part.rels.get_or_add_ext_rel(rel.reltype, rel.target_ref) if rel.is_external \
            else new.part.relate_to(rel.target_part, rel.reltype)
    tree = new.shapes._spTree
    for el in src.shapes._spTree:
        if el.tag.endswith(("}nvGrpSpPr", "}grpSpPr")):
            continue
        el = copy.deepcopy(el)
        for node in el.iter():
            for attr, val in list(node.attrib.items()):
                if attr.startswith(f"{{{R_NS}}}") and val in rid_map:
                    node.set(attr, rid_map[val])
        tree.append(el)
    if src.has_notes_slide:
        # copy the notes page shapes: a fresh notes slide from the notes master may lack a body box
        ntree = new.notes_slide.shapes._spTree
        for el in list(ntree):
            if not el.tag.endswith(("}nvGrpSpPr", "}grpSpPr")):
                ntree.remove(el)
        for el in src.notes_slide.shapes._spTree:
            if not el.tag.endswith(("}nvGrpSpPr", "}grpSpPr")):
                ntree.append(copy.deepcopy(el))
    return new


def reorder(prs, slides_in_order):
    """Rewrite the slide list to the given order of slide objects (all slides, each once)."""
    lst = prs.slides._sldIdLst
    by_rid = {}
    for sid in list(lst):
        by_rid[sid.get(f"{{{R_NS}}}id")] = sid
        lst.remove(sid)
    for slide in slides_in_order:
        rid = next(r for r, rel in prs.part.rels.items() if not rel.is_external and rel.target_part is slide.part)
        lst.append(by_rid[rid])


def renumber(prs, pattern, fmt):
    """Rewrite page-number text boxes (whole text matching `pattern`) as fmt.format(n=, total=)."""
    import re
    total, changed = len(prs.slides), []
    for n, slide in enumerate(prs.slides, 1):
        for shp in slide.shapes:
            if shp.has_text_frame and re.fullmatch(pattern, shp.text_frame.text.strip()):
                new = fmt.format(n=n, total=total)
                if shp.text_frame.text != new:
                    _set_text_keep_format(shp, new)
                    changed.append(n)
    return changed
