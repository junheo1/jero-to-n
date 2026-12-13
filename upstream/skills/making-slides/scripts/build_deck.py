#!/usr/bin/env python3
"""Build a deck from <version_dir>/deck.yaml on a template profile (template mode).

Usage: build_deck.py <version_dir> [--profile <profile_dir>]
deck.yaml: meta {lang, output: build/deck.pptx, profile?}, slides: [{role, title, subtitle, team, date,
governing, items, caption, content: {bullets: [...]} | {figure: {svg, png, alt, box?, embed?}}, notes}]
Roles and slots: <profile>/template_map.yaml (format: reference/profile-format.md of the building-decks skill).
Profile lookup: --profile, deck.yaml meta.profile, MAKING_SLIDES_PROFILE, user config `profile`.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import yaml  # noqa: E402

from slidekit import template_build  # noqa: E402


def main():
    ap = argparse.ArgumentParser(usage=__doc__)
    ap.add_argument("vdir")
    ap.add_argument("--profile")
    a = ap.parse_args()
    vdir = Path(a.vdir).resolve()
    spec = yaml.safe_load((vdir / "deck.yaml").read_text(encoding="utf-8"))
    out = vdir / spec["meta"].get("output", "build/deck.pptx")
    for w in template_build.build(spec, vdir, out, profile=a.profile):
        print("WARN", w)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
