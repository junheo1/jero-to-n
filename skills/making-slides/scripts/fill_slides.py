#!/usr/bin/env python3
"""Fill or rewrite only the slides listed in a deck spec, on a copy of a base deck.

Usage: fill_slides.py <version_dir>   (reads <version_dir>/deck.yaml)
deck.yaml keys: meta.base (pptx relative to version dir), meta.style (style yaml),
meta.output (pptx to write), slides: [{n, title, footer, remove, add, notes}, ...]
`n` is always the slide number in the base deck.

Structure edits (optional):
  slides: [{id: uc5, clone: 10, ...}]   new slide copied from base slide 10, then filled
  meta.order: [1, 2, ..., 9, 8, 10, uc5, 11, ...]   final order: base numbers and new ids, each once
  meta.page_number: {pattern: '\\d{2} / \\d{2}', format: '{n:02d} / {total}'}   rewrite page numbers
Writes <output>.map.json: final slide number -> base slide number (null for new slides), which
`lint_pptx.py --base --map` uses to prove untouched slides are unchanged (page numbers aside).
Slides not listed are left byte-identical apart from the page number.
"""
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import yaml  # noqa: E402
from pptx import Presentation  # noqa: E402

from slidekit import fill  # noqa: E402


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    vdir = Path(sys.argv[1]).resolve()
    spec = yaml.safe_load((vdir / "deck.yaml").read_text(encoding="utf-8"))
    meta = spec["meta"]
    style = yaml.safe_load((vdir / meta["style"]).read_text(encoding="utf-8"))
    base = (vdir / meta["base"]).resolve()
    out = vdir / meta["output"]
    out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(base, out)
    prs = Presentation(out)
    n_slides = len(prs.slides)
    slide_of = {n: prs.slides[n - 1] for n in range(1, n_slides + 1)}
    # clone from the untouched base slides first, so a clone never inherits another slide's fill
    for sspec in spec["slides"]:
        if "clone" in sspec:
            if not 1 <= sspec["clone"] <= n_slides or "id" not in sspec:
                sys.exit(f"clone needs id and a base slide 1..{n_slides}: {sspec}")
            slide_of[sspec["id"]] = fill.clone_slide(prs, slide_of[sspec["clone"]])
    for sspec in spec["slides"]:
        key = sspec["id"] if "clone" in sspec else sspec["n"]
        if key not in slide_of:
            sys.exit(f"slide {key} out of range 1..{n_slides}")
        log = fill.apply_slide(slide_of[key], sspec, style, vdir)
        print(f"slide {key}: " + "; ".join(log))
    order = meta.get("order") or list(slide_of)
    if sorted(map(str, order)) != sorted(map(str, slide_of)):
        sys.exit(f"meta.order must list every slide once: {sorted(map(str, slide_of))}")
    fill.reorder(prs, [slide_of[k] for k in order])
    if meta.get("page_number"):
        pn = meta["page_number"]
        changed = fill.renumber(prs, pn["pattern"], pn["format"])
        print(f"page numbers rewritten on {len(changed)} slides")
    prs.save(out)
    mapping = {i: (k if isinstance(k, int) else None) for i, k in enumerate(order, 1)}
    out.with_suffix(".map.json").write_text(json.dumps(mapping, indent=0), encoding="utf-8")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
