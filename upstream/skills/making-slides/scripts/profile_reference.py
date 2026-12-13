#!/usr/bin/env python3
"""Profile a deck's visual format and write a draft style.yaml (fonts, sizes, colors, selectors).

Usage: profile_reference.py deck.pptx -o style.yaml [--slides 5,6,12]
The draft lists measured values; review the token names before using it with fill_slides.py.
"""
import argparse
import collections
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import yaml  # noqa: E402
from pptx import Presentation  # noqa: E402


def color_of(obj):
    try:
        return str(obj.color.rgb)
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("deck")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--slides", help="comma list of slide numbers to profile (default all)")
    a = ap.parse_args()
    prs = Presentation(a.deck)
    pick = {int(s) for s in a.slides.split(",")} if a.slides else None
    styles = collections.Counter()
    fills = collections.Counter()
    for n, slide in enumerate(prs.slides, 1):
        if pick and n not in pick:
            continue
        for sh in slide.shapes:
            try:
                if sh.fill.type == 1:
                    fills[str(sh.fill.fore_color.rgb)] += 1
            except Exception:
                pass
            if not sh.has_text_frame:
                continue
            for p in sh.text_frame.paragraphs:
                for r in p.runs:
                    f = r.font
                    styles[(f.name, f.size.pt if f.size else None, bool(f.bold), color_of(f))] += 1
    out = {
        "source": str(a.deck),
        "slide_size_in": [prs.slide_width / 914400, prs.slide_height / 914400],
        "measured_text_styles": [
            {"font": k[0], "size": k[1], "bold": k[2], "color": k[3], "count": c}
            for k, c in styles.most_common(25)],
        "measured_fills": [{"color": k, "count": c} for k, c in fills.most_common(15)],
        "colors": {}, "text": {}, "selectors": {},
    }
    Path(a.out).write_text(yaml.safe_dump(out, allow_unicode=True, sort_keys=False), encoding="utf-8")
    print(f"wrote {a.out}: {len(styles)} text styles, {len(fills)} fills")


if __name__ == "__main__":
    main()
