#!/usr/bin/env python3
"""Export a template-mode deck.yaml to Marp markdown (and HTML with --html).

The Marp copy is for reading and quick sharing (browser, vault); the pptx stays the deliverable.
Usage: spec_to_marp.py <vdir> [--out export/deck.marp.md] [--html]
Writes figures as relative image links (SVG), the source line as a footer paragraph, notes as
<!-- notes --> comments. Disclaimer and end slides become one short slide each.
"""
import argparse
import os
import subprocess
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from slidekit import config  # noqa: E402

THEME = """
section { font-family: Pretendard, Arial, sans-serif; color: #4C4A49; background: #FFFFFF; padding: 56px 64px; }
section h1 { color: #15182D; font-size: 38px; border-bottom: 2px solid #D8D9E4; padding-bottom: 8px; }
section .gov { font-size: 26px; color: #2B2A29; margin: 8px 0 12px; }
section ul { font-size: 22px; }
section table { font-size: 18px; border-collapse: collapse; }
section th { background: #15182D; color: #FFFFFF; }
section td, section th { padding: 6px 10px; }
section tr:nth-child(even) td { background: #F1F1F5; }
section img { display: block; max-width: 100%; max-height: 52vh; margin: 8px 0; }
section .src { position: absolute; bottom: 30px; left: 64px; font-size: 14px; color: #7F7F7F; }
section.lead { background: #15182D; color: #FFFFFF; justify-content: center; }
section.lead h1 { color: #FFFFFF; border: none; font-size: 54px; }
section.lead h2 { color: #FFB81C; font-size: 30px; }
section.lead p { color: #D8D9E4; }
"""


def esc(text):
    return str(text).replace("<", "&lt;").replace(">", "&gt;")


def bullets(items):
    out = []
    for it in items:
        text, level = (it, 0) if isinstance(it, str) else (it["text"], it.get("level", 0))
        out.append("  " * level + f"- {text}")
    return out


def slide_md(s, rel):
    role = s["role"]
    lines = []
    if role == "cover":
        lines += ["<!-- _class: lead -->", "<!-- _paginate: false -->", f"# {s.get('title', '')}"]
        if s.get("subtitle"):
            lines.append(f"## {s['subtitle']}")
        meta = " · ".join(x for x in (s.get("team"), s.get("date")) if x)
        if meta:
            lines.append(meta)
    elif role == "toc":
        lines += ["# 목차", ""] + [f"{i}. {t}" for i, t in enumerate(s.get("items", []), 1)]
    elif role == "section":
        lines += ["<!-- _class: lead -->", f"## {s.get('caption', '')}", f"# {s.get('title', '')}"]
    elif role == "disclaimer":
        lines += ["# Disclaimer", "", "All of the information contained in this document is considered confidential. "
                  "See the PowerPoint version for the full disclaimer."]
    elif role == "end":
        lines += ["<!-- _class: lead -->", "<!-- _paginate: false -->", "# End of Document"]
    else:
        lines.append(f"# {s.get('title', '')}")
        if s.get("governing"):
            lines.append(f'<p class="gov">{esc(s["governing"])}</p>')
        content = s.get("content") or {}
        if content.get("bullets"):
            lines += [""] + bullets(content["bullets"])
        tbl = content.get("table")
        if tbl:
            cell = lambda t: esc(t).replace("|", "\\|")
            lines += ["", "| " + " | ".join(cell(h) for h in tbl["header"]) + " |",
                      "|" + "---|" * len(tbl["header"])]
            lines += ["| " + " | ".join(cell(c) for c in row) + " |" for row in tbl["rows"]]
        fig = content.get("figure")
        if fig:
            path = fig.get("svg") or fig.get("png")
            lines += ["", f"![{esc(fig.get('alt', ''))}]({os.path.relpath(path, rel)})"]
        if s.get("source"):
            lines += ["", f'<p class="src">{esc(s["source"])}</p>']
    if s.get("notes"):
        lines += ["", "<!--", str(s["notes"]).replace("-->", "—>"), "-->"]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("vdir")
    ap.add_argument("--out", default="export/deck.marp.md")
    ap.add_argument("--html", action="store_true", help="also run marp-cli to write the .html next to it")
    a = ap.parse_args()
    vdir = Path(a.vdir).resolve()
    spec = yaml.safe_load((vdir / "deck.yaml").read_text(encoding="utf-8"))
    if spec.get("meta", {}).get("mode") == "reference":
        sys.exit("reference-mode decks keep the reference format; export the pptx instead")
    out = vdir / a.out
    out.parent.mkdir(parents=True, exist_ok=True)
    rel = os.path.relpath(vdir, out.parent)
    title = next((s.get("title") for s in spec["slides"] if s["role"] == "cover"), vdir.parent.name)
    front = {"marp": True, "paginate": True, "size": "16:9", "title": title}
    body = "\n\n---\n\n".join(slide_md(s, ".") for s in spec["slides"])
    # figure paths in deck.yaml are relative to vdir; make them relative to the export folder
    body = body.replace("](figures/", f"]({rel}/figures/")
    text = "---\n" + yaml.safe_dump(front, allow_unicode=True, sort_keys=False) + "style: |" + \
        "".join("\n  " + ln for ln in THEME.strip().splitlines()) + "\n---\n\n" + body + "\n"
    out.write_text(text, encoding="utf-8")
    print(out)
    if a.html:
        tools = config.load()["tools"]
        env = dict(os.environ, PUPPETEER_CACHE_DIR=tools["puppeteer_cache"], CHROME_PATH=tools["chrome"])
        html = out.with_suffix("").with_suffix(".html")
        r = subprocess.run([tools["marp"], str(out), "--html", "--allow-local-files", "-o", str(html)],
                           capture_output=True, text=True, env=env, timeout=300)
        if r.returncode:
            sys.exit(r.stderr[-800:])
        print(html)


if __name__ == "__main__":
    main()
