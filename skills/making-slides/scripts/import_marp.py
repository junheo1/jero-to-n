#!/usr/bin/env python3
"""Import a Marp deck.md into a template-mode deck.yaml.

Each Marp slide becomes a body slide: `# title` -> title, a `**bold line**` -> governing,
`- items` -> bullets, a ```text block -> a text figure (figures/src/sNN.txt, rendered by
text_figure.py with --render), `<!-- notes: ... -->` and `<!-- 출처: ... -->` -> speaker notes.
A figure map replaces a slide's text block with an existing SVG/PNG pair.

Usage:
  import_marp.py deck.md <vdir> [--figure-map map.yaml] [--lang kr] [--role body-light]
                 [--team T] [--date D] [--subtitle S]
                 [--sections '1=Part one;9=Part two'] [--overrides over.yaml] [--render]
over.yaml: {12: {bullets: [...], governing: ..., title: ..., notes_add: ...}} replaces those fields of
body slide 12 (Marp numbering) and lists each change in the slide notes ("편집:"), so the source
deck stays untouched and every deviation is visible.
map.yaml: {6: figures/out/06-put-paths.svg, ...} (PNG next to it with the same stem).
Writes <vdir>/deck.yaml. Cover, toc (when sections are given), section dividers, disclaimer and
end slides are added around the body.
"""
import argparse
import re
import subprocess
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent


def split_slides(md):
    md = md.replace("\r\n", "\n")
    front = {}
    m = re.match(r"^---\n(.*?)\n---\n", md, re.S)
    if m:
        front = yaml.safe_load(m.group(1)) or {}
        md = md[m.end():]
    parts = re.split(r"\n---\n", "\n" + md)
    return front, [p.strip("\n") for p in parts if p.strip()]


def parse_slide(text):
    s = {"title": None, "governing": None, "bullets": [], "code": None, "notes": [], "sources": []}
    for kind, body in re.findall(r"<!--\s*(notes|출처|source)\s*:\s*(.*?)\s*-->", text, re.S):
        (s["notes"] if kind == "notes" else s["sources"]).append(body.strip())
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    code = re.search(r"```(?:text)?\n(.*?)```", text, re.S)
    if code:
        s["code"] = code.group(1).rstrip("\n")
        text = text[: code.start()] + text[code.end():]
    for line in text.split("\n"):
        if line.startswith("# ") and s["title"] is None:
            s["title"] = line[2:].strip()
        elif re.fullmatch(r"\*\*(.+)\*\*", line.strip()) and s["governing"] is None:
            s["governing"] = line.strip()[2:-2]
        elif re.match(r"^(\s*)[-*] ", line):
            indent = len(re.match(r"^(\s*)", line).group(1))
            item = re.sub(r"^\s*[-*] ", "", line).strip()
            s["bullets"].append(item if indent == 0 else {"text": item, "level": min(indent // 2, 4)})
    if not s["title"]:
        raise ValueError(f"slide without '# title':\n{text[:200]}")
    return s


def parse_sections(arg):
    out = {}
    for part in filter(None, (arg or "").split(";")):
        n, name = part.split("=", 1)
        out[int(n)] = name.strip()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("deck_md")
    ap.add_argument("vdir")
    ap.add_argument("--figure-map")
    ap.add_argument("--lang", default="kr")
    ap.add_argument("--role", default="body-light")
    ap.add_argument("--team", default="")
    ap.add_argument("--date", default="")
    ap.add_argument("--subtitle", default="")
    ap.add_argument("--title", help="cover title (default: Marp front matter title)")
    ap.add_argument("--sections", help="'1=Part one;9=Part two' (body slide numbers)")
    ap.add_argument("--output", help="pptx path relative to vdir (default build/<vdir parent name>.pptx)")
    ap.add_argument("--overrides", help="yaml {slide_no: {title|governing|bullets|notes_add}}")
    ap.add_argument("--render", action="store_true", help="render text figures with text_figure.py")
    a = ap.parse_args()

    vdir = Path(a.vdir).resolve()
    front, raw = split_slides(Path(a.deck_md).read_text(encoding="utf-8"))
    fmap = {int(k): v for k, v in (yaml.safe_load(Path(a.figure_map).read_text()) or {}).items()} \
        if a.figure_map else {}
    sections = parse_sections(a.sections)
    over = {int(k): v for k, v in (yaml.safe_load(Path(a.overrides).read_text(encoding="utf-8")) or {}).items()} \
        if a.overrides else {}
    src_dir = vdir / "figures/src"
    src_dir.mkdir(parents=True, exist_ok=True)

    title = a.title or str(front.get("title", "")).strip()
    slides = [{"role": "cover", "title": title, "subtitle": a.subtitle, "team": a.team, "date": a.date}]
    if sections:
        slides.append({"role": "toc", "items": list(sections.values())})
    to_render = []
    for n, text in enumerate(raw, 1):
        if n in sections:
            slides.append({"role": "section", "title": sections[n],
                           "caption": f"{list(sections).index(n) + 1:02d}"})
        s = parse_slide(text)
        edits = []
        for field in ("title", "governing", "bullets"):
            if field in over.get(n, {}):
                s[field] = over[n][field]
                edits.append(field)
        if over.get(n, {}).get("notes_add"):
            s["notes"].append(over[n]["notes_add"])
        if edits:
            s["notes"].append(f"편집: {', '.join(edits)} (원본 {Path(a.deck_md).name} {n}장과 다름)")
        content = {}
        if s["bullets"]:
            content["bullets"] = s["bullets"]
        fig = None
        if n in fmap:
            svg = fmap[n]
            fig = {"svg": svg, "png": str(Path(svg).with_suffix(".png")), "alt": s["governing"] or s["title"]}
        elif s["code"]:
            txt = src_dir / f"s{n:02d}.txt"
            txt.write_text(s["code"] + "\n", encoding="utf-8")
            to_render.append(txt)
            fig = {"svg": f"figures/out/s{n:02d}.svg", "png": f"figures/out/s{n:02d}.png",
                   "alt": s["code"], "natural": True}
        if fig:
            content["figure"] = fig
        notes = "\n".join(s["notes"] + [f"출처: {x}" for x in s["sources"]])
        slide = {"role": a.role, "src_slide": n, "title": s["title"]}
        if s["governing"]:
            slide["governing"] = s["governing"]
        if content:
            slide["content"] = content
        if notes:
            slide["notes"] = notes
        slides.append(slide)
    slides += [{"role": "disclaimer"}, {"role": "end"}]

    out = a.output or f"build/{vdir.parent.name}.pptx"
    spec = {"meta": {"mode": "template", "lang": a.lang, "output": out, "source": str(Path(a.deck_md).resolve())},
            "slides": slides}
    (vdir / "deck.yaml").write_text(yaml.safe_dump(spec, allow_unicode=True, sort_keys=False, width=120),
                                    encoding="utf-8")
    print(f"wrote {vdir / 'deck.yaml'}: {len(raw)} body slides, {len(slides)} total, "
          f"{len(to_render)} text figures, {len(fmap)} mapped figures")
    if a.render:
        for txt in to_render:
            r = subprocess.run([sys.executable, str(HERE / "text_figure.py"), str(txt), str(vdir / "figures/out")],
                               capture_output=True, text=True)
            if r.returncode:
                sys.exit(r.stderr)
            if r.stderr.strip():
                print(r.stderr.strip(), file=sys.stderr)


if __name__ == "__main__":
    main()
