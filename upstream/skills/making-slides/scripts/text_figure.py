#!/usr/bin/env python3
"""Turn a monospace text diagram (```text block) into an SVG of glyph outlines, plus PNG.

The SVG holds paths, not <text>, so column alignment survives any machine and PowerPoint.
Glyph advance comes from the font (D2Coding: Hangul 2 columns, Latin/box drawing 1 column),
matching how such diagrams are typed.

Usage: text_figure.py in.txt outdir [--font-file D2Coding.ttf] [--size 30] [--color '#2B2A29']
       [--bg '#F1F1F5'] [--pad 24] [--width-in 12]
Lines starting with '!' are drawn in --accent color (the '!' is dropped).
"""
import argparse
import glob
import os
import sys
from pathlib import Path

import cairosvg
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

# Linux (a .ttf unpacked by hand), then macOS (the Homebrew cask font-d2coding installs a .ttc).
DEFAULT_FONT_GLOBS = [os.path.expanduser(g) for g in (
    "~/.local/share/fonts/d2coding/D2Coding-Ver*.ttf",
    "~/Library/Fonts/D2Coding-Ver*.tt[fc]",
)]


def find_font(path):
    if path:
        return path
    for pattern in DEFAULT_FONT_GLOBS:
        hits = sorted(glob.glob(pattern))
        if hits:
            return hits[-1]
    sys.exit("D2Coding not found; install from github.com/naver/d2-coding-font or pass --font-file")


def render(lines, font_file, size, color, accent, bg, pad, radius):
    font = TTFont(font_file, fontNumber=0)  # a .ttc holds several faces: 0 is the regular one
    cmap, hmtx, glyphs = font.getBestCmap(), font["hmtx"], font.getGlyphSet()
    upm = font["head"].unitsPerEm
    scale = size / upm
    ascent = font["hhea"].ascent * scale
    line_h = size * 1.45
    half = hmtx[cmap[ord("A")]][0] * scale
    paths, max_w = [], 0.0
    for i, raw in enumerate(lines):
        fill = color
        if raw.startswith("!"):
            raw, fill = raw[1:], accent
        x = pad
        y = pad + i * line_h + ascent
        d_parts = []
        for ch in raw:
            g = cmap.get(ord(ch))
            if g is None:
                print(f"warn: no glyph for {ch!r} (line {i + 1}); left blank", file=sys.stderr)
                x += half
                continue
            if not ch.isspace():
                pen = SVGPathPen(glyphs)
                glyphs[g].draw(TransformPen(pen, (scale, 0, 0, -scale, x, y)))
                d_parts.append(pen.getCommands())
            x += hmtx[g][0] * scale
        max_w = max(max_w, x - pad)
        if d_parts:
            paths.append(f'<path fill="{fill}" d="{" ".join(d_parts)}"/>')
    w = max_w + 2 * pad
    h = len(lines) * line_h + 2 * pad - (line_h - size * 1.2)
    rect = (f'<rect x="0" y="0" width="{w:.1f}" height="{h:.1f}" rx="{radius}" fill="{bg}"/>'
            if bg and bg != "none" else "")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.1f} {h:.1f}" '
            f'width="{w:.1f}" height="{h:.1f}" data-font-px="{size:g}">{rect}{"".join(paths)}</svg>')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("outdir")
    ap.add_argument("--font-file")
    ap.add_argument("--size", type=float, default=30)
    ap.add_argument("--color", default="#2B2A29")
    ap.add_argument("--accent", default="#062052")
    ap.add_argument("--bg", default="#F1F1F5")
    ap.add_argument("--pad", type=float, default=24)
    ap.add_argument("--radius", type=float, default=10)
    ap.add_argument("--width-in", type=float, default=0, help="PNG width; 0 = natural size at 96 dpi")
    ap.add_argument("--scale", type=float, default=2.0)
    a = ap.parse_args()
    src, out = Path(a.src), Path(a.outdir)
    out.mkdir(parents=True, exist_ok=True)
    lines = src.read_text(encoding="utf-8").rstrip("\n").split("\n")
    svg_text = render(lines, find_font(a.font_file), a.size, a.color, a.accent, a.bg, a.pad, a.radius)
    svg = out / (src.stem + ".svg")
    svg.write_text(svg_text, encoding="utf-8")
    png = out / (src.stem + ".png")
    kw = {"output_width": int(a.width_in * 96 * a.scale)} if a.width_in else {"scale": a.scale}
    cairosvg.svg2png(bytestring=svg_text.encode("utf-8"), write_to=str(png), **kw)
    print(svg)
    print(png)


if __name__ == "__main__":
    main()
