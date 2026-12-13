"""Marp import, text figures, SVG normalization."""
import subprocess
import sys
from pathlib import Path

import yaml
from lxml import etree

BUNDLE = Path(__file__).resolve().parent.parent
SCRIPTS = BUNDLE / "scripts"

MARP = """---
marp: true
title: Demo deck
---

# First slide

**One message.**

- point one
  - sub point
- point two

```text
노드 A ─▶ 저장
```

<!-- notes: say this -->
<!-- 출처: somewhere -->

---

# Second slide

**Another message.**

- only bullets
"""


def run(*args):
    r = subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r


def test_import_marp(tmp_path):
    md = tmp_path / "deck.md"
    md.write_text(MARP, encoding="utf-8")
    vdir = tmp_path / "v1"
    run(SCRIPTS / "import_marp.py", md, vdir, "--sections", "1=Part", "--render")
    spec = yaml.safe_load((vdir / "deck.yaml").read_text(encoding="utf-8"))
    roles = [s["role"] for s in spec["slides"]]
    assert roles == ["cover", "toc", "section", "body-light", "body-light", "disclaimer", "end"]
    s1 = spec["slides"][3]
    assert s1["title"] == "First slide" and s1["governing"] == "One message."
    assert s1["content"]["bullets"][1] == {"text": "sub point", "level": 1}
    assert s1["content"]["figure"]["natural"] is True
    assert "say this" in s1["notes"] and "출처: somewhere" in s1["notes"]
    assert (vdir / "figures/out/s01.svg").exists() and (vdir / "figures/out/s01.png").exists()
    assert "figure" not in spec["slides"][4].get("content", {})


def test_text_figure_has_no_text_nodes(tmp_path):
    src = tmp_path / "t.txt"
    src.write_text("가나 ─▶ AB\n", encoding="utf-8")
    run(SCRIPTS / "text_figure.py", src, tmp_path)
    root = etree.parse(str(tmp_path / "t.svg")).getroot()
    assert not root.findall(".//{http://www.w3.org/2000/svg}text")
    assert root.findall(".//{http://www.w3.org/2000/svg}path")


def test_normalize_svg(tmp_path):
    src = tmp_path / "f.svg"
    src.write_text("""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 50">
<defs><marker id="m" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="10" markerHeight="10"
 markerUnits="userSpaceOnUse" orient="auto"><path d="M0 0 L10 5 L0 10 Z" fill="#086862"/></marker></defs>
<style>text { fill: #25282b; font: 18px sans-serif; dominant-baseline: middle; }
.a { stroke: #086862; marker-end: url(#m); }</style>
<path class="a" d="M10 10 H90"/><text x="5" y="30">한글</text></svg>""", encoding="utf-8")
    run(SCRIPTS / "normalize_svg.py", src, tmp_path / "out", "--color", "#086862=#062052")
    out = (tmp_path / "out/f.svg").read_text(encoding="utf-8")
    assert "<style" not in out and "marker" not in out and "dominant-baseline" not in out
    assert 'font-family="Pretendard"' in out and "#062052" in out and "<polygon" in out
