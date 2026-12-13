#!/usr/bin/env python3
"""Count how much a person changed a generated deck (the human edit-count metric).

Compares the generated pptx with the version the person saved, slide by slide. Shapes are matched
by name (then by order among unnamed shapes of the same type). Counted per slide:
  text_chars   character edit distance of each matched shape's text (added/removed shapes count fully)
  shapes_added / shapes_removed
  moved        matched shapes whose box changed by more than --tol inches
  pictures     matched pictures whose image bytes changed
  notes_chars  edit distance of the speaker notes
Slides are matched by position; extra or missing slides are reported as slides_added/removed.
With --map (JSON {edited slide: generated slide or null}, e.g. fill_slides' <output>.map.json when the
new version reordered or added slides), slides are matched through the map; null means a new slide,
counted as slides_added with all its shapes and text added. --slides then names edited slides.

Usage: edit_count.py generated.pptx edited.pptx [--slides 7,8] [--map map.json] [--tol 0.05] [--json out.json]
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

from pptx import Presentation
from pptx.util import Emu


def levenshtein(a, b):
    if a == b:
        return 0
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def shape_text(sh):
    if sh.has_text_frame:
        return sh.text_frame.text
    if getattr(sh, "has_table", False) and sh.has_table:
        return "\n".join("\t".join(c.text for c in row.cells) for row in sh.table.rows)
    return ""


def shape_key_list(slide):
    """[(key, shape)] with unique keys: name, or type#k for duplicate names."""
    seen, out = {}, []
    for sh in slide.shapes:
        base = sh.name or str(sh.shape_type)
        k = seen.get(base, 0)
        seen[base] = k + 1
        out.append((base if k == 0 else f"{base}#{k}", sh))
    return out


def image_hash(sh):
    try:
        return hashlib.sha1(sh.image.blob).hexdigest()
    except Exception:
        return None


def box_in(sh):
    vals = [sh.left, sh.top, sh.width, sh.height]
    return [Emu(v).inches if v is not None else 0.0 for v in vals]


def notes_text(slide):
    return slide.notes_slide.notes_text_frame.text if slide.has_notes_slide else ""


def compare_slide(gs, es, tol):
    g, e = dict(shape_key_list(gs)), dict(shape_key_list(es))
    r = {"text_chars": 0, "shapes_added": 0, "shapes_removed": 0, "moved": 0, "pictures": 0}
    for k, sh in g.items():
        if k not in e:
            r["shapes_removed"] += 1
            r["text_chars"] += len(shape_text(sh))
            continue
        other = e[k]
        r["text_chars"] += levenshtein(shape_text(sh), shape_text(other))
        if max(abs(a - b) for a, b in zip(box_in(sh), box_in(other))) > tol:
            r["moved"] += 1
        h1, h2 = image_hash(sh), image_hash(other)
        if h1 and h2 and h1 != h2:
            r["pictures"] += 1
    for k, sh in e.items():
        if k not in g:
            r["shapes_added"] += 1
            r["text_chars"] += len(shape_text(sh))
    r["notes_chars"] = levenshtein(notes_text(gs), notes_text(es))
    return r


def new_slide_counts(es):
    shapes = [sh for _, sh in shape_key_list(es)]
    return {"text_chars": sum(len(shape_text(sh)) for sh in shapes), "shapes_added": len(shapes),
            "shapes_removed": 0, "moved": 0, "pictures": 0, "notes_chars": len(notes_text(es))}


def compare(gen, edited, slides=None, tol=0.05, smap=None):
    gp, ep = Presentation(gen), Presentation(edited)
    n = max(len(gp.slides), len(ep.slides))
    if smap is None:
        smap = {str(i): i for i in range(1, n + 1)}
    targets = slides or list(range(1, len(ep.slides) + 1))
    per, total, added = {}, {}, 0
    for i in targets:
        src = smap.get(str(i))
        if i > len(ep.slides) or (src is not None and src > len(gp.slides)):
            continue
        if src is None:
            r, added = new_slide_counts(ep.slides[i - 1]), added + 1
        else:
            r = compare_slide(gp.slides[src - 1], ep.slides[i - 1], tol)
            if src != i:
                r["from_slide"] = src
        if any(v for k, v in r.items() if k != "from_slide"):
            per[i] = r
        for k, v in r.items():
            if k != "from_slide":
                total[k] = total.get(k, 0) + v
    total["slides_changed"] = len(per)
    mapped = {v for v in smap.values() if v is not None}
    total["slides_added"] = added if slides else max(added, len(ep.slides) - len(gp.slides))
    total["slides_removed"] = len([k for k in range(1, len(gp.slides) + 1) if k not in mapped]) \
        if len(mapped) else max(0, len(gp.slides) - len(ep.slides))
    return {"generated": str(gen), "edited": str(edited), "total": total, "per_slide": per}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("generated")
    ap.add_argument("edited")
    ap.add_argument("--slides")
    ap.add_argument("--tol", type=float, default=0.05)
    ap.add_argument("--json")
    ap.add_argument("--map", help="JSON {edited slide: generated slide or null}")
    a = ap.parse_args()
    slides = [int(s) for s in a.slides.split(",")] if a.slides else None
    smap = json.loads(Path(a.map).read_text()) if a.map else None
    res = compare(a.generated, a.edited, slides, a.tol, smap)
    text = json.dumps(res, ensure_ascii=False, indent=1)
    if a.json:
        Path(a.json).write_text(text, encoding="utf-8")
    print("total:", json.dumps(res["total"], ensure_ascii=False))
    for i, r in res["per_slide"].items():
        print(f"  slide {i}: " + ", ".join(f"{k}={v}" for k, v in r.items() if v))


if __name__ == "__main__":
    sys.exit(main())
