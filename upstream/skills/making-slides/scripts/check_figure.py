#!/usr/bin/env python3
"""Check a rendered figure SVG against its spec (<id>.fig.yaml).

Usage: check_figure.py figures/<id>.fig.yaml   (paths in the spec are relative to its folder's parent)
Spec keys: svg, slot_in: [w, h], min_pt, palette: [hex...], requirements: [{id, text, check}]
check kinds (machine): label (string must appear), color (hex must be used),
no_label (string must not appear), same_style ([label]: every draw.io box with that label has the
same fill, border and text colour, and its border shows on its container), same_size ([label, label, ...]: draw.io boxes with exactly
these labels have the same width and height), same_span ({a: [label...], b: [label...], tol}: the boxes
named in a cover the same x range as those in b, left and right edge within tol units, default 2;
e.g. a chip row that splits a bar). Items without check are listed for visual review.
For draw.io sources it also checks the layout (defects that kept coming back in visual review):
  contrast     text on a filled box: FAIL below 3:1, WARN below 4.5:1; free labels are checked
               against spec `background` when given
  box_contrast a filled box inside a filled container: its border must stand out from the container,
               >= 1.5:1 (FAIL; customer deck 7: yellow-bordered block on a yellow store box). A borderless box
               whose fill is that close to the container is a WARN
  label_line   a free text label crossed by an edge (straight segment between exit/entry points)
  box_gap      boxes joined by an arrow closer than spec `min_gap_in` (default 0.25 in) (WARN)
Spec `key: [label, ...]` names the key elements (the blocks the slide is about). For each key box:
  key_contrast its border (else fill) against its container (else spec `background`) >= 3:1 (graphics
               contrast, stricter than box_contrast); key_size width and height >= spec `key_min_in`
               (default 0.3 in); a label used by several boxes also gets same_style automatically.
  operator_label WARN for labels that read as an operator: a lone X, ×, or a spaced + (name things
               "세션 A", "세션별", not "세션 X").
Always: css_color FAIL when the SVG still has light-dark( or var( (PowerPoint dark mode recolours them).
Prints PASS/FAIL/WARN per item; exit 1 on any FAIL.
"""
import re
import sys
from pathlib import Path

import yaml
from lxml import etree

SVG_NS = "{http://www.w3.org/2000/svg}"


def _style(s):
    return dict(kv.split("=", 1) for kv in (s or "").split(";") if "=" in kv)


def _lum(h):
    c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def contrast(a, b):
    la, lb = sorted([_lum(a), _lum(b)])
    return (lb + 0.05) / (la + 0.05)


def _seg_hits_rect(p, q, r, shrink=2.0):
    """Liang-Barsky: does segment p-q pass through rect r=(x, y, w, h) shrunk by `shrink`?"""
    x0, y0, x1, y1 = r[0] + shrink, r[1] + shrink, r[0] + r[2] - shrink, r[1] + r[3] - shrink
    if x1 <= x0 or y1 <= y0:
        return False
    dx, dy = q[0] - p[0], q[1] - p[1]
    t0, t1 = 0.0, 1.0
    for pk, qk in ((-dx, p[0] - x0), (dx, x1 - p[0]), (-dy, p[1] - y0), (dy, y1 - p[1])):
        if pk == 0:
            if qk < 0:
                return False
        else:
            t = qk / pk
            if pk < 0:
                t0 = max(t0, t)
            else:
                t1 = min(t1, t)
            if t0 > t1:
                return False
    return True


def _ink_rect(v):
    """Approximate rectangle the label's text covers inside its box (by alignment)."""
    import unicodedata
    x, y, w, h = v["r"]
    size = float(v["st"].get("fontSize", 12))
    lines = v["v"].split(chr(10))
    tw = max(sum(size if unicodedata.east_asian_width(ch) in "WF" else 0.58 * size for ch in ln)
             for ln in lines)
    th = len(lines) * size * 1.25
    tw, th = min(tw + 8, w), min(th, h)
    align = v["st"].get("align", "center")
    ix = x if align == "left" else x + w - tw if align == "right" else x + (w - tw) / 2
    return (ix, y + (h - th) / 2, tw, th)


def box_sizes(src):
    """Map each draw.io vertex label to the (width, height) of its boxes."""
    sizes = {}
    for c in etree.parse(str(src)).getroot().iter("mxCell"):
        g = c.find("mxGeometry")
        if c.get("vertex") == "1" and g is not None and c.get("value"):
            sizes.setdefault(c.get("value"), []).append((float(g.get("width", 0)), float(g.get("height", 0))))
    return sizes


def same_style(src, names):
    """(ok, message): boxes with these labels share fill, border and text colour, and each border
    stands out from the box that contains it (a border lost on its container changes the look)."""
    verts = {}
    for c in etree.parse(str(src)).getroot().iter("mxCell"):
        g = c.find("mxGeometry")
        if c.get("vertex") == "1" and g is not None:
            verts[c.get("id")] = {"r": tuple(float(g.get(k, 0)) for k in ("x", "y", "width", "height")),
                                  "st": _style(c.get("style")), "v": c.get("value", "")}
    cont = containers(verts)
    picked = [(k, v) for k, v in verts.items() if v["v"] in names]
    if not picked:
        return False, f"boxes not found: {names}"
    keys = {(v["st"].get("fillColor"), v["st"].get("strokeColor"), v["st"].get("fontColor")) for _, v in picked}
    lost = [k for k, v in picked if cont.get(k) and edge_on_container(v, verts[cont[k]]) < 1.5]
    ok = len(keys) == 1 and not lost
    return ok, f"{len(picked)} boxes, styles {sorted(map(str, keys))}" + (f", border lost in {lost}" if lost else "")


def same_size(sizes, names, tol=0.5):
    """(ok, message) for the same_size check: every named box exists and all share one size."""
    found = [(n, sz) for n in names for sz in sizes.get(n, [])]
    missing = [n for n in names if n not in sizes]
    if missing:
        return False, f"boxes not found: {missing}"
    w0, h0 = found[0][1]
    ok = all(abs(w - w0) <= tol and abs(h - h0) <= tol for _, (w, h) in found)
    detail = ", ".join(f"{n!r} {w:g}x{h:g}" for n, (w, h) in found)
    return ok, f"same size: {detail}"


def box_rects(src):
    """Map each draw.io vertex label to the (x, y, width, height) of its boxes."""
    rects = {}
    for c in etree.parse(str(src)).getroot().iter("mxCell"):
        g = c.find("mxGeometry")
        if c.get("vertex") == "1" and g is not None and c.get("value"):
            rects.setdefault(c.get("value"), []).append(tuple(float(g.get(k, 0)) for k in ("x", "y", "width", "height")))
    return rects


def same_span(rects, a, b, tol=2.0):
    """(ok, message) for the same_span check: boxes named in a and in b cover the same x range."""
    def span(names):
        rs = [r for n in names for r in rects.get(n, [])]
        return (min(r[0] for r in rs), max(r[0] + r[2] for r in rs)) if rs else None
    missing = [n for n in list(a) + list(b) if n not in rects]
    if missing:
        return False, f"boxes not found: {missing}"
    sa, sb = span(a), span(b)
    ok = abs(sa[0] - sb[0]) <= tol and abs(sa[1] - sb[1]) <= tol
    return ok, f"x span {sa[0]:g}-{sa[1]:g} vs {sb[0]:g}-{sb[1]:g} (tol {tol:g})"


def _hex(c):
    return c if c and c.startswith("#") and len(c) == 7 else None


def containers(verts):
    """Map box id -> id of the smallest filled box that contains it (or None)."""
    out = {}
    for k, v in verts.items():
        x, y, w, h = v["r"]
        best = None
        for ck, cv in verts.items():
            if ck == k or not _hex(cv["st"].get("fillColor")):
                continue
            cx, cy, cw, ch = cv["r"]
            if cx <= x and cy <= y and x + w <= cx + cw and y + h <= cy + ch and (cw, ch) != (w, h):
                if best is None or cw * ch < verts[best]["r"][2] * verts[best]["r"][3]:
                    best = ck
        out[k] = best
    return out


def edge_on_container(v, cont):
    """Contrast that makes box v visible on its container: border if drawn, else fill."""
    bg = _hex(cont["st"].get("fillColor"))
    stroke = _hex(v["st"].get("strokeColor"))
    fill = _hex(v["st"].get("fillColor"))
    if stroke:
        return contrast(stroke, bg)
    return contrast(fill, bg) if fill else 99.0


def key_checks(verts, cont, spec, report):
    """Key elements: graphics contrast 3:1 on their container, a minimum size, one look per label."""
    keys = spec.get("key") or []
    if not keys:
        return
    min_u = float(spec.get("key_min_in", 0.3)) * 100           # slidekit.drawio: 100 units = 1 inch
    bg_default = _hex(spec.get("background"))
    low, small, missing, mixed = [], [], [], []
    for name in keys:
        boxes = [(k, v) for k, v in verts.items() if v["v"] == name]
        if not boxes:
            missing.append(name)
            continue
        if len({(v["st"].get("fillColor"), v["st"].get("strokeColor"), v["st"].get("fontColor"))
                for _, v in boxes}) > 1:
            mixed.append(name)
        for k, v in boxes:
            c = verts[cont[k]] if cont.get(k) else None
            bg = _hex(c["st"].get("fillColor")) if c else bg_default
            if bg:
                r = edge_on_container(v, {"st": {"fillColor": bg}})
                if r < 3:
                    low.append(f"{name.splitlines()[0]!r} {r:.1f}:1")
            if v["r"][2] < min_u or v["r"][3] < min_u:
                small.append(f"{name.splitlines()[0]!r} {v['r'][2]:g}x{v['r'][3]:g}")
    report(not missing, "key_found", f"missing key boxes: {missing}" if missing else f"{len(keys)} key labels found")
    report(not low, "key_contrast", "; ".join(low) or "key boxes >= 3:1 on their containers")
    report(not small, "key_size", "; ".join(small) or f"key boxes >= {min_u / 100:g} in")
    report(not mixed, "key_same_style", f"one key label drawn in several styles: {mixed}" if mixed
           else "each key label has one style")


def drawio_layout(src, spec, report, warn):
    root = etree.parse(str(src)).getroot()
    verts, edges = {}, []
    for c in root.iter("mxCell"):
        st = _style(c.get("style"))
        g = c.find("mxGeometry")
        if c.get("vertex") == "1" and g is not None:
            verts[c.get("id")] = {"r": tuple(float(g.get(k, 0)) for k in ("x", "y", "width", "height")),
                                  "st": st, "v": c.get("value", "")}
        elif c.get("edge") == "1":
            edges.append((c.get("source"), c.get("target"), st))
    unit_in = 0.01                                   # slidekit.drawio: 100 units = 1 inch
    labels = {k: v for k, v in verts.items() if v["st"].get("fillColor", "none") == "none"
              and v["st"].get("strokeColor", "none") == "none" and v["v"]}
    boxes = {k: v for k, v in verts.items() if k not in labels}
    bad = []
    for k, v in verts.items():
        fg = v["st"].get("fontColor")
        bg = v["st"].get("fillColor", "none")
        if bg == "none":
            bg = spec.get("background")
        if v["v"] and fg and bg and bg.startswith("#") and fg.startswith("#"):
            ratio = contrast(fg, bg)
            if ratio < 4.5:
                bad.append((ratio, v["v"].split(chr(10))[0]))
    hard = [b for b in bad if b[0] < 3]
    report(not hard, "contrast", "; ".join(f"{t!r} {r:.1f}:1" for r, t in hard) or "text on fills >= 3:1")
    for r, t in bad:
        if r >= 3:
            warn("contrast", f"{t!r} {r:.1f}:1 (< 4.5:1)")

    cont = containers(verts)
    lost, faint = [], []
    for k, v in verts.items():
        if cont.get(k) and _hex(v["st"].get("fillColor")):
            r = edge_on_container(v, verts[cont[k]])
            if r < 1.5:
                c = verts[cont[k]]
                item = f"{(v['v'] or k).splitlines()[0]!r} on {(c['v'] or cont[k]).splitlines()[0]!r} {r:.1f}:1"
                # a drawn border that vanishes is a defect; a borderless tint is only a warning
                (lost if _hex(v["st"].get("strokeColor")) else faint).append(item)
    report(not lost, "box_contrast", "; ".join(lost) or "boxes stand out from their containers")
    for item in faint:
        warn("box_contrast", f"borderless box faint on its container: {item}")

    key_checks(verts, cont, spec, report)
    ops = sorted({v["v"].splitlines()[0] for v in verts.values()
                  if v["v"] and re.search(r"(^|[\s(·])X($|[\s)·의는가를])|×|\s\+\s", v["v"])})
    for o in ops:
        warn("operator_label", f"{o!r} has X, × or + that reads as an operator; use a name (A, B, 세션별)")

    def point(cid, fx, fy):
        x, y, w, h = verts[cid]["r"]
        return (x + w * fx, y + h * fy)

    crossed = []
    for s_id, t_id, st in edges:
        if s_id not in verts or t_id not in verts:
            continue
        p = point(s_id, float(st.get("exitX", 0.5)), float(st.get("exitY", 0.5)))
        q = point(t_id, float(st.get("entryX", 0.5)), float(st.get("entryY", 0.5)))
        for lk, lv in labels.items():
            if _seg_hits_rect(p, q, _ink_rect(lv)):
                crossed.append(lv["v"].split(chr(10))[0])
    report(not crossed, "label_line", f"labels crossed by edges: {sorted(set(crossed))}" if crossed
           else "no edge crosses a free label")
    min_gap = spec.get("min_gap_in", 0.25) / unit_in
    for s_id, t_id, _ in edges:                 # an arrow needs room between the boxes it joins
        if s_id not in boxes or t_id not in boxes:
            continue
        ax, ay, aw, ah = boxes[s_id]["r"]
        bx, by, bw, bh = boxes[t_id]["r"]
        if min(ay + ah, by + bh) - max(ay, by) > 0:
            gap = max(bx - (ax + aw), ax - (bx + bw))
        elif min(ax + aw, bx + bw) - max(ax, bx) > 0:
            gap = max(by - (ay + ah), ay - (by + bh))
        else:
            continue
        if 0 <= gap < min_gap:
            warn("box_gap", f"arrow {boxes[s_id]['v'][:12]!r} -> {boxes[t_id]['v'][:12]!r} has "
                            f"{gap * unit_in:.2f} in (< {min_gap * unit_in:.2f})")


def main():
    spec_path = Path(sys.argv[1]).resolve()
    spec = yaml.safe_load(spec_path.read_text(encoding="utf-8"))
    root_dir = spec_path.parent.parent
    svg_path = root_dir / spec["svg"]
    raw = svg_path.read_text(encoding="utf-8")
    tree = etree.fromstring(raw.encode("utf-8"))
    texts = " ".join("".join(t.itertext()) for t in tree.iter(f"{SVG_NS}text"))
    fails = 0

    def report(ok, item, msg):
        nonlocal fails
        fails += 0 if ok else 1
        print(f"{'PASS' if ok else 'FAIL'} {item}: {msg}")

    report("foreignObject" not in raw, "svg_text", "labels are plain <text>")
    css_fn = [f for f in ("light-dark(", "var(") if f in raw]
    report(not css_fn, "css_color", f"CSS colour functions left: {css_fn} (dark mode changes them; "
           "re-render with render_figure.py)" if css_fn else "fixed colours only (no light-dark()/var())")
    vb = [float(v) for v in tree.get("viewBox", "0 0 0 0").split()]
    slot_w, slot_h = spec["slot_in"]
    scale = min(slot_w / vb[2], slot_h / vb[3]) * 72 if vb[2] else 0  # pt per svg unit
    sizes = [float(m) for m in re.findall(r'font-size="([\d.]+)px"', raw)]
    if sizes:
        smallest = min(sizes) * scale
        report(smallest >= spec.get("min_pt", 11) - 0.05, "min_font",
               f"smallest label {smallest:.1f} pt at slot size")
    used = {c.upper() for c in re.findall(r"#[0-9a-fA-F]{6}", raw)}
    palette = {c.upper() for c in spec.get("palette", [])}
    if palette:
        extra = sorted(used - palette)
        report(not extra, "palette", f"colors outside palette: {extra}" if extra else "all colors in palette")
    def warn(item, msg):
        print(f"WARN {item}: {msg}")

    src = root_dir / spec.get("source", "")
    if spec.get("source", "").endswith(".drawio") and src.exists():
        drawio_layout(src, spec, report, warn)
    for req in spec.get("requirements", []):
        chk = req.get("check")
        if not chk:
            print(f"VISUAL {req['id']}: {req['text']}")
            continue
        if "label" in chk:
            report(chk["label"] in texts, req["id"], f"label {chk['label']!r} present")
        if "no_label" in chk:
            report(chk["no_label"] not in texts, req["id"], f"label {chk['no_label']!r} absent")
        if "same_style" in chk:
            if src.exists() and str(src).endswith(".drawio"):
                ok, msg = same_style(src, chk["same_style"])
                report(ok, req["id"], msg)
            else:
                report(False, req["id"], "same_style needs a draw.io source")
        if "same_size" in chk:
            if src.exists() and str(src).endswith(".drawio"):
                ok, msg = same_size(box_sizes(src), chk["same_size"])
                report(ok, req["id"], msg)
            else:
                report(False, req["id"], "same_size needs a draw.io source")
        if "same_span" in chk:
            if src.exists() and str(src).endswith(".drawio"):
                sp = chk["same_span"]
                ok, msg = same_span(box_rects(src), sp["a"], sp["b"], sp.get("tol", 2.0))
                report(ok, req["id"], msg)
            else:
                report(False, req["id"], "same_span needs a draw.io source")
        if "color" in chk:
            report(chk["color"].upper() in used, req["id"], f"color {chk['color']} used")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
