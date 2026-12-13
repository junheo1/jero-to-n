#!/usr/bin/env python3
"""Make an SVG from elsewhere safe for PowerPoint, then write SVG + PNG.

PowerPoint's SVG renderer ignores <style> sheets, CSS `font` shorthand, `dominant-baseline` and is
unreliable with <marker>. This script:
  - applies simple <style> rules (`text`, `.cls`, comma lists) as presentation attributes;
  - sets every text's font family (Hangul never falls back to boxes) and turns
    `dominant-baseline: middle/central` into a y shift;
  - expands marker-start/marker-end on M/L/H/V paths and lines into filled polygons;
  - maps colors (`--color old=new`, repeatable) to the deck palette.

Usage: normalize_svg.py in.svg outdir [--font Pretendard] [--color '#086862=#062052'] [--width-in 12]
                        [--viewbox 'x y w h']   (crop, e.g. drop a chart's own title and source line)
Writes outdir/<stem>.svg and outdir/<stem>.png.
"""
import argparse
import math
import re
import sys
from pathlib import Path

import cairosvg
from lxml import etree

SVG_NS = "http://www.w3.org/2000/svg"
Q = f"{{{SVG_NS}}}"
SHAPES = {"rect", "circle", "ellipse", "line", "path", "polyline", "polygon", "text", "tspan"}
INHERITED_TEXT = {"fill", "font-size", "font-weight", "font-family", "text-anchor", "dominant-baseline"}


_RGB = re.compile(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)[^)]*\)")
_COLOR_PROPS = ("fill", "stroke", "color", "stop-color", "background", "background-color")


def _light_value(v):
    """light-dark(a, b) -> a; var(--x, a) -> a; rgb(r, g, b) -> #rrggbb."""
    v = v.strip()
    for fn in ("light-dark(", "var("):
        while fn in v:
            start = v.index(fn)
            depth, j = 0, start + len(fn) - 1
            for j in range(start + len(fn) - 1, len(v)):
                depth += {"(": 1, ")": -1}.get(v[j], 0)
                if depth == 0:
                    break
            inner = v[start + len(fn):j]
            parts, d, cur = [], 0, ""
            for ch in inner:
                if ch == "," and d == 0:
                    parts.append(cur)
                    cur = ""
                    continue
                d += {"(": 1, ")": -1}.get(ch, 0)
                cur += ch
            parts.append(cur)
            pick = parts[0] if fn == "light-dark(" else (parts[1] if len(parts) > 1 else "none")
            v = v[:start] + pick.strip() + v[j + 1:]
    m = _RGB.fullmatch(v)
    return "#%02X%02X%02X" % tuple(int(x) for x in m.groups()) if m else v


def strip_css_colors(text):
    """Remove CSS colour functions that PowerPoint resolves differently in dark mode.

    draw.io exports style="fill: light-dark(light, dark)" next to the fixed fill="" attribute;
    PowerPoint (dark mode) and some viewers use the dark value. Keep one fixed colour as a
    presentation attribute (the existing attribute, else the light value) and drop the CSS copy.
    Returns (text, number of declarations removed)."""
    count = 0

    def fix(m):
        nonlocal count
        tag = m.group(0)
        sm = re.search(r'\s+style="([^"]*)"', tag)
        if not sm:
            return tag
        keep, add = [], {}
        for decl in sm.group(1).split(";"):
            if ":" not in decl:
                continue
            k, v = (x.strip() for x in decl.split(":", 1))
            if k == "color-scheme":
                count += 1
                continue
            if k in _COLOR_PROPS and ("light-dark(" in v or "var(" in v):
                count += 1
                if k in ("fill", "stroke", "stop-color") and not re.search(rf'\s{k}="', tag):
                    add[k] = _light_value(v)
                continue
            keep.append(f"{k}: {v}")
        extra = "".join(f' {k}="{v}"' for k, v in add.items())
        new_style = f' style="{"; ".join(keep)};"' if keep else ""
        return tag[:sm.start()] + extra + new_style + tag[sm.end():]

    text = re.sub(r"<[^<>!?]+>", fix, text)
    return text, count


def parse_css(css):
    """Return [(selector, {prop: value})] in source order; only `tag` and `.class` selectors."""
    rules = []
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    for sels, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        props = {}
        for decl in body.split(";"):
            if ":" in decl:
                k, v = decl.split(":", 1)
                props[k.strip()] = v.strip()
        if "font" in props:
            props.update(expand_font(props.pop("font")))
        for sel in sels.split(","):
            sel = sel.strip()
            if re.fullmatch(r"[a-z]+|\.[\w-]+", sel):
                rules.append((sel, props))
            elif sel:
                print(f"warn: selector {sel!r} not supported; ignored", file=sys.stderr)
    return rules


def expand_font(value):
    """CSS font shorthand: [style] [weight] size family."""
    out = {}
    m = re.search(r"(\d+(?:\.\d+)?)px\s+(.+)$", value)
    if m:
        out["font-size"] = m.group(1)
        out["font-family"] = m.group(2)
        head = value[: m.start()].split()
        for tok in head:
            if tok in ("bold", "bolder") or tok.isdigit():
                out["font-weight"] = tok
    return out


def style_for(el, rules):
    tag = etree.QName(el).localname
    classes = (el.get("class") or "").split()
    # presentation attributes this script rewrites (e.g. already inlined by inline_svg_styles.mjs)
    props = {k: el.attrib.pop(k) for k in ("marker-start", "marker-end", "dominant-baseline") if k in el.attrib}
    for sel, p in rules:                       # element selectors first (lower specificity)
        if sel == tag:
            props.update(p)
    for sel, p in rules:
        if sel.startswith(".") and sel[1:] in classes:
            props.update(p)
    for decl in (el.get("style") or "").split(";"):
        if ":" in decl:
            k, v = decl.split(":", 1)
            props[k.strip()] = v.strip()
    if "font" in props:
        props.update(expand_font(props.pop("font")))
    return props


def path_points(el):
    """Absolute vertices of a line or an M/L/H/V path (single subpath)."""
    tag = etree.QName(el).localname
    if tag == "line":
        return [(float(el.get("x1", 0)), float(el.get("y1", 0))),
                (float(el.get("x2", 0)), float(el.get("y2", 0)))]
    if tag == "polyline":
        nums = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", el.get("points", ""))]
        return list(zip(nums[0::2], nums[1::2]))
    d = el.get("d", "")
    toks = re.findall(r"[A-Za-z]|-?\d*\.?\d+(?:e-?\d+)?", d)
    pts, cmd, i, x, y = [], None, 0, 0.0, 0.0
    while i < len(toks):
        t = toks[i]
        if re.fullmatch(r"[A-Za-z]", t):
            cmd = t
            i += 1
            if cmd in "Zz":
                if pts:
                    pts.append(pts[0])
                continue
            continue
        if cmd in ("M", "L"):
            x, y = float(toks[i]), float(toks[i + 1])
            i += 2
        elif cmd in ("m", "l"):
            x, y = x + float(toks[i]), y + float(toks[i + 1])
            i += 2
        elif cmd == "H":
            x = float(toks[i]); i += 1
        elif cmd == "h":
            x += float(toks[i]); i += 1
        elif cmd == "V":
            y = float(toks[i]); i += 1
        elif cmd == "v":
            y += float(toks[i]); i += 1
        elif cmd in ("Q", "C", "S", "T"):
            # control points then end point: the last control point gives the end direction
            n = {"Q": 4, "C": 6, "S": 4, "T": 2}[cmd]
            vals = [float(v) for v in toks[i:i + n]]
            i += n
            for k in range(0, n - 2, 2):
                pts.append((vals[k], vals[k + 1]))
            x, y = vals[-2], vals[-1]
        else:
            raise ValueError(f"path command {cmd!r} not supported for markers: {d}")
        pts.append((x, y))
    return pts


def marker_polygon(marker, at, angle):
    """Marker shape (single M/L/Z path) placed at `at`, rotated by `angle` radians."""
    vb = [float(v) for v in marker.get("viewBox", "0 0 10 10").split()]
    mw = float(marker.get("markerWidth", vb[2]))
    s = mw / vb[2]
    rx, ry = float(marker.get("refX", 0)), float(marker.get("refY", 0))
    shape = marker.find(f"{Q}path")
    nums = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", shape.get("d", ""))]
    out = []
    ca, sa = math.cos(angle), math.sin(angle)
    for px, py in zip(nums[0::2], nums[1::2]):
        dx, dy = (px - rx) * s, (py - ry) * s
        out.append((at[0] + dx * ca - dy * sa, at[1] + dx * sa + dy * ca))
    fill = shape.get("fill", "#000")
    return out, fill


def _px(v, size):
    v = str(v)
    return float(v[:-2]) * size if v.endswith("em") else float(re.sub(r"px$", "", v))


def flatten_text(t):
    """Merge word-level <tspan>s without their own position into their line, keep spaces, and turn
    em offsets into px (Mermaid writes one tspan per word with em offsets)."""
    size = float(re.sub(r"px$", "", t.get("font-size", "16") or "16"))
    for line in [t] + list(t.iter(f"{Q}tspan")):
        kids = list(line)
        if kids and all(etree.QName(k).localname == "tspan" and not any(k.get(a) for a in ("x", "y", "dx", "dy"))
                        and len(k) == 0 for k in kids):
            weights = {k.get("font-weight") for k in kids} - {None}
            line.text = (line.text or "") + "".join((k.text or "") + (k.tail or "") for k in kids)
            for k in kids:
                line.remove(k)
            if len(weights) == 1:
                line.set("font-weight", weights.pop())
    y0 = t.get("y")
    for el in [t] + list(t.iter(f"{Q}tspan")):
        for a in ("y", "dy"):
            if el.get(a) and str(el.get(a)).endswith("em"):
                el.set(a, f"{_px(el.get(a), size):.2f}")
    if y0 is not None:
        t.set("y", f"{_px(t.get('y'), size):.2f}")
    t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")


def crop(root, vb):
    """Set a new viewBox and drop text whose baseline falls outside it (chart titles, source lines
    that the slide already shows)."""
    x, y, w, h = (float(v) for v in vb.split())
    root.set("viewBox", f"{x:g} {y:g} {w:g} {h:g}")
    root.set("width", f"{w:g}")
    root.set("height", f"{h:g}")
    for t in list(root.iter(f"{Q}text")):
        ty = t.get("y")
        if ty is None:
            continue
        try:
            ty = float(re.sub(r"px$", "", ty))
        except ValueError:
            continue
        if not (y <= ty <= y + h):
            t.getparent().remove(t)


def normalize(src, font, cmap, viewbox=None):
    root = etree.parse(str(src)).getroot()
    css = "".join(s.text or "" for s in root.iter(f"{Q}style"))
    rules = parse_css(css)
    markers = {m.get("id"): m for m in root.iter(f"{Q}marker")}
    for el in list(root.iter()):
        if not isinstance(el.tag, str):
            continue
        tag = etree.QName(el).localname
        if tag not in SHAPES:
            continue
        props = style_for(el, rules)
        marker_start = props.pop("marker-start", None)
        marker_end = props.pop("marker-end", None)
        baseline = props.pop("dominant-baseline", None)
        for k, v in props.items():
            el.set(k, v)
        for k in ("class", "style"):
            el.attrib.pop(k, None)
        if tag in ("text", "tspan"):
            el.set("font-family", font)
            if baseline in ("middle", "central") and el.get("y") is not None:
                size = float(re.sub(r"px$", "", el.get("font-size", "16")))
                el.set("y", f"{float(el.get('y')) + 0.35 * size:.2f}")
        for which, ref in (("start", marker_start), ("end", marker_end)):
            if not ref or ref == "none":
                continue
            mid = re.search(r"#([\w-]+)", ref).group(1)
            if mid not in markers or markers[mid].find(f"{Q}path") is None:
                print(f"warn: marker {mid} has no path; dropped", file=sys.stderr)
                continue
            try:
                pts = path_points(el)
            except ValueError as e:
                print(f"warn: {e}; marker dropped (use straight edges)", file=sys.stderr)
                continue
            if len(pts) < 2:
                continue
            if which == "end":
                (x0, y0), (x1, y1) = pts[-2], pts[-1]
                at, ang = (x1, y1), math.atan2(y1 - y0, x1 - x0)
            else:
                (x1, y1), (x0, y0) = pts[0], pts[1]
                at, ang = (x1, y1), math.atan2(y1 - y0, x1 - x0)
                if markers[mid].get("orient") != "auto-start-reverse":
                    ang += math.pi
            poly, fill = marker_polygon(markers[mid], at, ang)
            p = etree.Element(f"{Q}polygon")
            p.set("points", " ".join(f"{x:.2f},{y:.2f}" for x, y in poly))
            p.set("fill", fill)
            el.addnext(p)
    for t in root.iter(f"{Q}text"):
        flatten_text(t)
    if viewbox:
        crop(root, viewbox)
    for tag in ("style", "marker"):
        for el in list(root.iter(f"{Q}{tag}")):
            el.getparent().remove(el)
    for d in list(root.iter(f"{Q}defs")):
        if len(d) == 0:
            d.getparent().remove(d)
    text = etree.tostring(root, encoding="unicode")
    for old, new in cmap.items():
        text = re.sub(re.escape(old), new, text, flags=re.I)
    return text


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("outdir")
    ap.add_argument("--font", default="Pretendard")
    ap.add_argument("--color", action="append", default=[], help="old=new hex, repeatable")
    ap.add_argument("--viewbox", help="'x y w h': crop; text outside is dropped")
    ap.add_argument("--width-in", type=float, default=12.0)
    ap.add_argument("--scale", type=float, default=2.0)
    a = ap.parse_args()
    cmap = dict(c.split("=", 1) for c in a.color)
    src, out = Path(a.src), Path(a.outdir)
    out.mkdir(parents=True, exist_ok=True)
    text = normalize(src, a.font, cmap, a.viewbox)
    svg = out / (src.stem + ".svg")
    svg.write_text(text, encoding="utf-8")
    png = out / (src.stem + ".png")
    cairosvg.svg2png(bytestring=text.encode("utf-8"), write_to=str(png),
                     output_width=int(a.width_in * 96 * a.scale))
    print(svg)
    print(png)


if __name__ == "__main__":
    main()
