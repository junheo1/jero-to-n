#!/usr/bin/env python3
"""Render figure sources to SVG + PNG for slides.

Usage: render_figure.py src.(drawio|mmd|svg) outdir [--width-in 7.0] [--scale 2]
Writes outdir/<stem>.svg and outdir/<stem>.png (PNG at width-in * 96 * scale px).
draw.io needs html=0 labels (see slidekit/drawio.py) so the SVG holds plain <text>.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import cairosvg  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
from normalize_svg import strip_css_colors  # noqa: E402

from slidekit import config  # noqa: E402


def run(cmd, env=None):
    r = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=300)
    if r.returncode != 0:
        sys.exit(f"failed: {' '.join(map(str, cmd))}\n{r.stderr[-800:]}")


def _first_installed(attr, fallback):
    families = [f.strip().strip("'\"") for f in attr.split('"')[1].split(",")]
    for fam in families:
        r = subprocess.run(["fc-match", "-f", "%{family}", fam], capture_output=True, text=True)
        if fam.lower() in r.stdout.lower():
            return f'font-family="{fam}"'
    return f'font-family="{fallback}"'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("outdir")
    ap.add_argument("--width-in", type=float, default=7.0)
    ap.add_argument("--scale", type=float, default=2.0)
    ap.add_argument("--font-fallback", default="Pretendard",
                    help="family appended to every font-family so Hangul never renders as boxes")
    a = ap.parse_args()
    cfg = config.load()["tools"]
    src, out = Path(a.src).resolve(), Path(a.outdir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    svg = out / (src.stem + ".svg")
    if src.suffix == ".drawio":
        # Linux servers have no display, so draw.io runs under a virtual one; macOS needs none.
        display = ["xvfb-run", "-a"] if sys.platform.startswith("linux") else []
        run([*display, cfg["drawio"], "--no-sandbox", "--disable-gpu", "-x", "-f", "svg",
             "-o", str(svg), str(src)])
    elif src.suffix == ".mmd":
        env = dict(os.environ, PUPPETEER_CACHE_DIR=cfg["puppeteer_cache"])
        run([cfg["mmdc"], "-i", str(src), "-o", str(svg), "-b", "transparent"], env=env)
    elif src.suffix == ".svg":
        if src != svg:
            shutil.copyfile(src, svg)
    else:
        sys.exit(f"unsupported source {src.suffix}")
    # draw.io writes CSS light-dark() colours; PowerPoint in dark mode picks the dark ones
    text, n_css = strip_css_colors(svg.read_text(encoding="utf-8"))
    svg.write_text(text, encoding="utf-8")
    if b"foreignObject" in svg.read_bytes():
        sys.exit(f"{svg} has foreignObject labels; PowerPoint will drop them. Use html=0 labels.")
    if a.font_fallback:
        text = svg.read_text(encoding="utf-8")
        text = re.sub(r'font-family="([^"]*)"',
                      lambda m: m.group(0) if a.font_fallback in m.group(1)
                      else f'font-family="{m.group(1)}, {a.font_fallback}, sans-serif"', text)
        svg.write_text(text, encoding="utf-8")
    png = out / (src.stem + ".png")
    # cairo takes one family name, so the PNG fallback is drawn with the fallback family when
    # the first family is not installed; the SVG keeps the full family list.
    text = svg.read_text(encoding="utf-8")
    if a.font_fallback:
        text = re.sub(r'font-family="[^"]*"', lambda m: _first_installed(m.group(0), a.font_fallback), text)
    cairosvg.svg2png(bytestring=text.encode("utf-8"), write_to=str(png),
                     output_width=int(a.width_in * 96 * a.scale))
    print(svg)
    print(png)


if __name__ == "__main__":
    main()
