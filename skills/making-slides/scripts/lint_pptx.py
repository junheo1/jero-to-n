#!/usr/bin/env python3
"""Structural lint for a built deck. Prints one line per finding and writes JSON.

Usage: lint_pptx.py deck.pptx [--slides 7,8] [--base base.pptx] [--style style.yaml]
                    [--json out.json] [--min-pt 10] [--figure-min-pt 12]
Checks (on --slides, default all):
  off_slide      shape extends past the slide edge
  overflow       estimated wrapped text height exceeds its box (real font metrics)
  overlap        two text-bearing shapes intersect (containers/panels excluded)
  min_font       run smaller than --min-pt
  palette        run color or shape fill not in style colors (needs --style)
  title_wrap     a slide title uses more than TITLE_ERROR (90 %) of its box width as measured here (error;
                 PowerPoint draws wider and wraps it) or more than TITLE_WARN (89 %) (warning); the
                 overflow check misses it because title boxes are tall enough for two lines
  orphan_wrap    a paragraph wraps and its last line is under 25 % of the box width (warning)
  leftover       placeholder markers remain (작성 예정, lorem, TODO, [ ], xxx)
  font_missing   font not installed here, so renders are approximate (warning)
  picture_dpi    raster shown below 150 dpi; svg_missing when no SVG part (warning)
  figure_text    smallest text inside an SVG figure is below --figure-min-pt at its shown size
                 (text_figure.py SVGs carry data-font-px; other SVGs use their font-size values)
  changed_other  a slide outside --slides differs from --base (must be untouched); with --map
                 (fill_slides map.json) slides are matched through the map and page numbers ignored
Exit 1 when any error-level finding exists.
"""
import argparse
import json
import re
import subprocess
import sys
import zipfile
from functools import lru_cache
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import yaml  # noqa: E402
from lxml import etree  # noqa: E402
from PIL import ImageFont  # noqa: E402
from pptx import Presentation  # noqa: E402
from pptx.util import Emu  # noqa: E402

EMU_IN = 914400
LEFTOVER = re.compile(r"작성 예정|lorem|ipsum|\bTODO\b|\[\s*\]|\bxxx+\b|\[insert", re.I)
NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"


# A title must fit on one line using at most this share of its box width. PowerPoint lays out the same
# font wider than PIL/LibreOffice measure it: on one deck (32 pt bold Korean/Latin titles) PowerPoint
# wrapped titles measured here at 0.908 and 0.923 of the box and kept 0.889 and 0.890 on one line.
# Above TITLE_ERROR is an error; between TITLE_WARN and TITLE_ERROR (not observed either way) a warning.
TITLE_ERROR = 0.90
TITLE_WARN = 0.89


def is_title(shp, style):
    """True for title placeholders and for the shape named by style.yaml selectors.title."""
    try:
        if shp.is_placeholder and "TITLE" in str(shp.placeholder_format.type):
            return True
    except ValueError:
        pass
    sel = ((style or {}).get("selectors") or {}).get("title") or {}
    return bool(sel.get("name")) and shp.name == sel["name"]


# Metric-compatible substitutes: same advance widths, so wrapping in renders matches.
METRIC_ALIASES = {"arial": "liberation sans", "helvetica": "liberation sans",
                  "times new roman": "liberation serif", "courier new": "liberation mono"}


@lru_cache(maxsize=None)
def font_file(name, bold):
    pat = f"{name}:bold" if bold else name
    out = subprocess.run(["fc-match", "-f", "%{file}|%{family}", pat], capture_output=True, text=True).stdout
    path, fam = out.split("|", 1)
    fam = fam.lower()
    return path, name.lower() in fam or METRIC_ALIASES.get(name.lower(), "\0") in fam


@lru_cache(maxsize=None)
def pil_font(name, bold, size_pt):
    path, _ = font_file(name, bold)
    return ImageFont.truetype(path, max(1, int(round(size_pt * 10))))  # 10x scale for precision


def text_width_pt(text, name, bold, size_pt):
    return pil_font(name, bold, size_pt).getlength(text) / 10.0


def wrap_lines(text, name, bold, size_pt, width_pt):
    """Greedy wrap at spaces, falling back to characters (CJK)."""
    lines = 0
    for para in text.split("\n"):
        cur = ""
        lines += 1
        for token in re.findall(r"\S+\s*|\s+", para):
            trial = cur + token
            if text_width_pt(trial.rstrip(), name, bold, size_pt) <= width_pt:
                cur = trial
                continue
            if cur:
                lines += 1
            cur = ""
            for ch in token:
                if text_width_pt((cur + ch).rstrip(), name, bold, size_pt) > width_pt and cur:
                    lines += 1
                    cur = ch
                else:
                    cur += ch
    return lines


def last_line_width(text, name, bold, size_pt, width_pt):
    """Width of the last wrapped line of the last paragraph (same greedy rule as wrap_lines)."""
    cur = ""
    for token in re.findall(r"\S+\s*|\s+", text.split("\n")[-1]):
        if text_width_pt((cur + token).rstrip(), name, bold, size_pt) <= width_pt:
            cur += token
        else:
            cur = token
    return text_width_pt(cur.rstrip(), name, bold, size_pt)


HANGUL = re.compile(r"[\u3131-\u318e\uac00-\ud7a3]")
NS_P = "http://schemas.openxmlformats.org/presentationml/2006/main"


def _theme_fonts(shape):
    """{'+mj-lt': ..., '+mn-lt': ..., '+mj-ea': ..., '+mn-ea': ...} from the deck theme."""
    try:
        master = shape.part.slide_layout.slide_master if hasattr(shape.part, "slide_layout") else None
        if master is None:
            return {}
        theme_part = [r.target_part for r in master.part.rels.values() if r.reltype.endswith("/theme")][0]
        th = etree.fromstring(theme_part.blob)
        out = {}
        for kind, tag in (("mj", "majorFont"), ("mn", "minorFont")):
            for script in ("latin", "ea"):
                el = th.find(f".//{{{NS_A}}}{tag}/{{{NS_A}}}{script}")
                if el is not None and el.get("typeface"):
                    out[f"+{kind}-{script[:2] if script == 'ea' else 'lt'}"] = el.get("typeface")
        return out
    except Exception:
        return {}


def _chain(shape, level):
    """rPr-like elements from most to least specific: the shape's own lstStyle, then the layout and
    master placeholders it inherits from, then the master's title/body text style."""
    lvl = f"lvl{level + 1}pPr"
    out = []
    sp = shape
    seen = 0
    while sp is not None and seen < 3:
        seen += 1
        tx = sp._element.find(f".//{{{NS_A}}}lstStyle")
        if tx is not None:
            out += tx.findall(f"{{{NS_A}}}{lvl}/{{{NS_A}}}defRPr")
        if seen > 1:                       # layout/master placeholder: their own runs carry sizes too
            out += sp._element.findall(f".//{{{NS_A}}}r/{{{NS_A}}}rPr")[:1]
        try:
            sp = sp._base_placeholder if sp.is_placeholder else None
        except Exception:
            sp = None
    try:
        master = shape.part.slide_layout.slide_master
        ph_type = shape.placeholder_format.type if shape.is_placeholder else None
        style = "titleStyle" if ph_type is not None and "TITLE" in str(ph_type) else \
            "bodyStyle" if shape.is_placeholder else "otherStyle"
        el = master._element.find(f".//{{{NS_P}}}txStyles/{{{NS_P}}}{style}/{{{NS_A}}}{lvl}/{{{NS_A}}}defRPr")
        if el is not None:
            out.append(el)
    except Exception:
        pass
    return out


def run_props(shape):
    """Yield (paragraph_text, font, size, bold, color) using the first run of each paragraph.
    Missing size/font/bold are resolved through placeholder inheritance (layout, master)."""
    theme = None
    for p in shape.text_frame.paragraphs:
        if not p.runs:
            continue
        r = p.runs[0]
        f = r.font
        try:
            color = str(f.color.rgb)
        except Exception:
            color = None
        text = p.text if hasattr(p, "text") else "".join(x.text for x in p.runs)
        size = f.size.pt if f.size else None
        bold = f.bold
        rpr = r._r.find(f"{{{NS_A}}}rPr")
        want_ea = bool(HANGUL.search(text))
        name = None
        chain = ([rpr] if rpr is not None else []) + _chain(shape, p.level or 0)
        for el in chain:
            if size is None and el.get("sz"):
                size = int(el.get("sz")) / 100
            if bold is None and el.get("b") is not None:
                bold = el.get("b") in ("1", "true")
            if name is None:
                face = el.find(f"{{{NS_A}}}ea") if want_ea else None
                face = face if face is not None and face.get("typeface") else el.find(f"{{{NS_A}}}latin")
                if face is not None and face.get("typeface"):
                    name = face.get("typeface")
        if name and name.startswith("+"):
            theme = theme if theme is not None else _theme_fonts(shape)
            key = name[:4] + ("ea" if want_ea else "lt")
            name = theme.get(key) or theme.get(name)
        yield text, name or f.name, size, bool(bold), color


def box_in(sh):
    return (sh.left / EMU_IN, sh.top / EMU_IN, sh.width / EMU_IN, sh.height / EMU_IN)


def intersect(a, b, tol=0.02):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return ax + aw - tol > bx and bx + bw - tol > ax and ay + ah - tol > by and by + bh - tol > ay


def contains(a, b):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return ax <= bx + 0.01 and ay <= by + 0.01 and ax + aw >= bx + bw - 0.01 and ay + ah >= by + bh - 0.01


PAGE_NO = re.compile(rb"<a:t>\s*\d{1,3} / \d{1,3}\s*</a:t>")


def canon_slide_xml(pptx_path, n, ignore_page_no=False):
    with zipfile.ZipFile(pptx_path) as z:
        pres = etree.fromstring(z.read("ppt/presentation.xml"))
        rels = etree.fromstring(z.read("ppt/_rels/presentation.xml.rels"))
        rid_target = {r.get("Id"): r.get("Target") for r in rels}
        ns = {"p": "http://schemas.openxmlformats.org/presentationml/2006/main",
              "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
        ids = pres.findall("p:sldIdLst/p:sldId", ns)
        target = rid_target[ids[n - 1].get(f"{{{ns['r']}}}id")]
        name = "ppt/" + target.lstrip("/").replace("ppt/", "")
        xml = etree.tostring(etree.fromstring(z.read(name)), method="c14n")
        return PAGE_NO.sub(b"<a:t>N / N</a:t>", xml) if ignore_page_no else xml


def lint(deck, slides=None, base=None, style=None, min_pt=10.0, figure_min_pt=12.0, smap=None):
    prs = Presentation(deck)
    sw, sh_ = prs.slide_width / EMU_IN, prs.slide_height / EMU_IN
    palette = None
    if style:
        palette = {v.lstrip("#").upper() for v in style.get("colors", {}).values()}
    missing_fonts = set()
    targets = slides or list(range(1, len(prs.slides) + 1))
    out = []

    def add(level, check, n, shape, msg):
        out.append({"level": level, "check": check, "slide": n, "shape": shape, "msg": msg})

    for n in targets:
        slide = prs.slides[n - 1]
        text_shapes = []
        ink = {}
        for shp in slide.shapes:
            x, y, w, h = box_in(shp)
            if x < -0.01 or y < -0.01 or x + w > sw + 0.01 or y + h > sh_ + 0.01:
                add("error", "off_slide", n, shp.name, f"box {x:.2f},{y:.2f},{w:.2f},{h:.2f} past slide")
            if palette is not None:
                try:
                    if shp.fill.type == 1 and str(shp.fill.fore_color.rgb).upper() not in palette:
                        add("warn", "palette", n, shp.name, f"fill {shp.fill.fore_color.rgb} not in style")
                except Exception:
                    pass
            if shp.shape_type == 13:  # picture
                el = shp._element
                if el.find(f".//{{{NS_A}}}extLst") is None:
                    add("warn", "svg_missing", n, shp.name, "raster only (no SVG part)")
                try:
                    px_w = shp.image.size[0]
                    dpi = px_w / max(w, 0.01)
                    if dpi < 150:
                        add("warn", "picture_dpi", n, shp.name, f"{dpi:.0f} dpi at shown size")
                except Exception:
                    pass
                pt = svg_min_text_pt(slide, shp, w)
                if pt is not None and pt < figure_min_pt:
                    add("warn", "figure_text", n, shp.name,
                        f"smallest figure text {pt:.1f} pt < {figure_min_pt} at shown width {w:.2f} in")
            if not shp.has_text_frame or not shp.text_frame.text.strip():
                continue
            tf = shp.text_frame
            text_shapes.append(shp)
            if LEFTOVER.search(tf.text):
                add("error", "leftover", n, shp.name, f"marker in text: {tf.text[:40]!r}")
            mx = (tf.margin_left + tf.margin_right) / 12700.0
            my = (tf.margin_top + tf.margin_bottom) / 12700.0
            width_pt = w * 72 - mx
            need = 0.0
            title_shape = is_title(shp, style)
            max_size = 0.0
            max_w = 0.0
            for text, fname, size, bold, color in run_props(shp):
                if size is None or fname is None:
                    continue
                max_size = max(max_size, size)
                if size < min_pt:
                    add("warn", "min_font", n, shp.name, f"{size} pt < {min_pt}")
                _, found = font_file(fname, bold)
                if not found and fname not in missing_fonts:
                    missing_fonts.add(fname)
                    add("warn", "font_missing", n, shp.name, f"{fname} not installed; render approximate")
                if palette is not None and color and color.upper() not in palette:
                    add("warn", "palette", n, shp.name, f"text color {color} not in style")
                max_w = max(max_w, min(width_pt, max(text_width_pt(t, fname, bold, size) for t in text.split("\n"))))
                lines = wrap_lines(text, fname, bold, size, width_pt) if tf.word_wrap is not False \
                    else 1
                if tf.word_wrap is False and text_width_pt(text, fname, bold, size) > width_pt:
                    add("error", "overflow", n, shp.name, "single line wider than box")
                if lines > 1 and tf.word_wrap is not False:
                    tail = last_line_width(text, fname, bold, size, width_pt)
                    if tail < 0.25 * width_pt:
                        add("warn", "orphan_wrap", n, shp.name, f"short last line: {text[-12:]!r}")
                need += lines * size * 1.2
                if title_shape and tf.word_wrap is not False:
                    longest = max(text_width_pt(t, fname, bold, size) for t in text.split("\n"))
                    ratio = longest / width_pt if width_pt else 0
                    if ratio > TITLE_WARN:
                        level, lim = ("error", TITLE_ERROR) if ratio > TITLE_ERROR else ("warn", TITLE_WARN)
                        add(level, "title_wrap", n, shp.name,
                            f"title uses {ratio:.1%} of box {width_pt / 72:.2f} in (> {lim:.0%}; PowerPoint "
                            f"wraps from about 90 %): {text[:30]!r} (shorten it)")
            ink_w = (max_w + mx) / 72 if max_w else w
            align = tf.paragraphs[0].alignment
            ink_x = x + (w - ink_w) * (0.5 if align == 2 else 1.0 if align == 3 else 0.0)
            ink[shp.shape_id] = (ink_x, y, ink_w, min(h, (need + my) / 72) if need else h)
            # a single line may sit taller than a tight box; flag only real extra lines
            if need > h * 72 - my + 0.6 * max_size:
                add("error", "overflow", n, shp.name,
                    f"needs {need / 72:.2f} in, box {h:.2f} in: {tf.text[:30]!r}")
        for i, a in enumerate(text_shapes):
            for b in text_shapes[i + 1:]:
                ba, bb = ink.get(a.shape_id, box_in(a)), ink.get(b.shape_id, box_in(b))
                if intersect(ba, bb) and not contains(ba, bb) and not contains(bb, ba):
                    add("error", "overlap", n, f"{a.name} / {b.name}", "text boxes intersect")
    if base and smap:
        # structure changed (fill_slides map): compare each untouched slide with its base slide
        for k in range(1, len(prs.slides) + 1):
            src = smap.get(str(k))
            if k in targets or src is None:
                continue
            if canon_slide_xml(deck, k, True) != canon_slide_xml(base, src, True):
                add("error", "changed_other", k, "", f"slide outside targets differs from base slide {src}")
    elif base:
        others = [k for k in range(1, len(prs.slides) + 1) if k not in targets]
        base_n = len(Presentation(base).slides)
        if base_n != len(prs.slides):
            add("error", "changed_other", 0, "", f"slide count {len(prs.slides)} != base {base_n}")
        else:
            for k in others:
                if canon_slide_xml(deck, k) != canon_slide_xml(base, k):
                    add("error", "changed_other", k, "", "slide outside targets changed")
    return out


NS_ASVG = "http://schemas.microsoft.com/office/drawing/2016/SVG/main"
NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def svg_min_text_pt(slide, shp, shown_w_in):
    """Smallest text size (pt) inside the picture's SVG part at its shown width, or None."""
    blip = shp._element.find(f".//{{{NS_ASVG}}}svgBlip")
    if blip is None:
        return None
    try:
        root = etree.fromstring(slide.part.related_part(blip.get(f"{{{NS_R}}}embed")).blob)
    except Exception:
        return None
    vb = root.get("viewBox")
    vb_w = float(vb.split()[2]) if vb else float(re.sub(r"[a-z]+$", "", root.get("width", "0")) or 0)
    if not vb_w:
        return None
    sizes = []
    if root.get("data-font-px"):
        sizes.append(float(root.get("data-font-px")))
    for el in root.iter("{http://www.w3.org/2000/svg}text", "{http://www.w3.org/2000/svg}tspan"):
        fs = el.get("font-size") or (re.search(r"font-size:\s*([\d.]+)", el.get("style", "")) or [None, None])[1]
        if fs:
            sizes.append(float(re.sub(r"(px|pt)$", "", str(fs))))
    if not sizes:
        return None
    return min(sizes) * shown_w_in * 72 / vb_w


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("deck")
    ap.add_argument("--slides")
    ap.add_argument("--base")
    ap.add_argument("--style")
    ap.add_argument("--map", help="fill_slides <output>.map.json: final slide -> base slide (page numbers ignored)")
    ap.add_argument("--json")
    ap.add_argument("--min-pt", type=float, default=10.0)
    ap.add_argument("--figure-min-pt", type=float, default=12.0)
    a = ap.parse_args()
    slides = [int(s) for s in a.slides.split(",")] if a.slides else None
    style = yaml.safe_load(Path(a.style).read_text(encoding="utf-8")) if a.style else None
    smap = json.loads(Path(a.map).read_text()) if a.map else None
    res = lint(a.deck, slides, a.base, style, a.min_pt, a.figure_min_pt, smap)
    for r in res:
        print(f"{r['level']:5} {r['check']:13} s{r['slide']:<3} {r['shape']}: {r['msg']}")
    errors = sum(r["level"] == "error" for r in res)
    summary = {"errors": errors, "warnings": len(res) - errors,
               "by_check": {c: sum(r["check"] == c for r in res) for c in sorted({r["check"] for r in res})}}
    print(f"summary: {summary}")
    if a.json:
        Path(a.json).write_text(json.dumps({"summary": summary, "findings": res}, ensure_ascii=False, indent=1),
                                encoding="utf-8")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
