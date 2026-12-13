#!/usr/bin/env python3
"""Write a small template profile from python-pptx's default template (for tests and as an example).

Usage: make_sample_profile.py <out_dir>
Writes <out_dir>/profile.yaml, template_map.yaml and sample-en.pptx / sample-kr.pptx (16:9) with one
sample slide per role: cover, toc, section, disclaimer, body-dark, body-light, end.
A real profile has the same three parts; see reference/profile-format.md of the building-decks skill.
"""
import sys
from pathlib import Path

import yaml
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Inches

ROLES = [  # role, layout index in the default template, text for the sample slide
    ("cover", 0), ("toc", 1), ("section", 2), ("disclaimer", 1), ("body-dark", 1), ("body-light", 1), ("end", 6)]


def make_template(path, dark_body=True):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    for role, layout in ROLES:
        s = prs.slides.add_slide(prs.slide_layouts[layout])
        if role == "disclaimer":
            s.shapes.title.text = "Disclaimer"
            s.placeholders[1].text = "Sample disclaimer text."
        if role == "body-dark" and dark_body:
            s.background.fill.solid()
            s.background.fill.fore_color.rgb = RGBColor(0x15, 0x18, 0x2D)
    prs.save(path)


def main(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    for lang in ("en", "kr"):
        make_template(out / f"sample-{lang}.pptx")
    both = lambda v: {"en": v, "kr": v}  # noqa: E731
    tmap = {
        "version": "sample", "slide_size_in": [13.333, 7.5],
        "palette": {"dark": "#15182D", "accent": "#FFB81C", "text": "#000000", "white": "#FFFFFF"},
        "fonts": {"en": {"latin": "Arial", "ea": "Arial"}, "kr": {"latin": "Arial", "ea": "Pretendard"}},
        "content_slot_in": [0.6, 1.9, 12.1, 4.9],
        "roles": {
            "cover": {"sample": both(1), "slots": {"title": both(0), "subtitle": both(1)}},
            "toc": {"sample": both(2), "slots": {"title": both(0), "items": both(1)}},
            "section": {"sample": both(3), "slots": {"title": both(0), "caption": both(1)}},
            "disclaimer": {"sample": both(4), "slots": {}},
            "body-dark": {"sample": both(5), "slots": {"title": both(0), "content": both(1)}},
            "body-light": {"sample": both(6), "slots": {"title": both(0), "content": both(1)}},
            "end": {"sample": both(7), "slots": {}},
        },
        "split": {"bullet_line_in": 0.42, "chars_per_line": 70, "gap_in": 0.2, "figure_align": "left"},
        "source_line": {"box_in": [0.6, 6.85, 12.1, 0.24], "size_pt": 10, "color": "#7F7F7F"},
        "text_budget": {"title": {"en": 60, "kr": 34}, "governing": {"en": 120, "kr": 65}},
    }
    (out / "template_map.yaml").write_text(yaml.safe_dump(tmap, sort_keys=False), encoding="utf-8")
    meta = {"name": "sample", "templates": {"en": "sample-en.pptx", "kr": "sample-kr.pptx"},
            "template_map": "template_map.yaml"}
    (out / "profile.yaml").write_text(yaml.safe_dump(meta, sort_keys=False), encoding="utf-8")
    print(out)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
