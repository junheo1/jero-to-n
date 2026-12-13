import json
import subprocess
import sys
from pathlib import Path

import yaml
from pptx import Presentation
from pptx.util import Inches

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


def _base(path, n=4):
    prs = Presentation()
    for i in range(1, n + 1):
        s = prs.slides.add_slide(prs.slide_layouts[6])
        s.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1)).text_frame.text = f"slide {i}"
        pn = s.shapes.add_textbox(Inches(8), Inches(7), Inches(1), Inches(0.3))
        pn.name = "pageno"
        pn.text_frame.text = f"{i:02d} / {n:02d}"
        s.notes_slide.notes_text_frame.text = f"notes {i}"
    prs.save(path)


def test_clone_reorder_renumber_and_lint_map(tmp_path):
    _base(tmp_path / "base.pptx")
    (tmp_path / "style.yaml").write_text(yaml.safe_dump({
        "colors": {"t": "#000000"}, "text": {"b": {"font": "Arial", "size": 14, "color": "t"}},
        "selectors": {"title": {"text_contains": "slide"}}}), encoding="utf-8")
    spec = {"meta": {"base": "base.pptx", "style": "style.yaml", "output": "build/out.pptx",
                     "order": [1, 3, 2, "new", 4],
                     "page_number": {"pattern": r"\d{2} / \d{2}", "format": "{n:02d} / {total:02d}"}},
            "slides": [{"n": 2, "title": "slide two edited"},
                       {"id": "new", "clone": 2, "title": "slide new", "notes": "new notes"}]}
    (tmp_path / "deck.yaml").write_text(yaml.safe_dump(spec), encoding="utf-8")
    r = subprocess.run([sys.executable, str(SCRIPTS / "fill_slides.py"), str(tmp_path)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    prs = Presentation(tmp_path / "build/out.pptx")
    texts = [[sh.text_frame.text for sh in s.shapes] for s in prs.slides]
    assert [t[0] for t in texts] == ["slide 1", "slide 3", "slide two edited", "slide new", "slide 4"]
    assert [t[1] for t in texts] == [f"{i:02d} / 05" for i in range(1, 6)]
    assert prs.slides[3].notes_slide.notes_text_frame.text == "new notes"
    smap = json.loads((tmp_path / "build/out.map.json").read_text())
    assert smap == {"1": 1, "2": 3, "3": 2, "4": None, "5": 4}
    lint = [sys.executable, str(SCRIPTS / "lint_pptx.py"), str(tmp_path / "build/out.pptx"), "--slides", "3,4",
            "--base", str(tmp_path / "base.pptx"), "--map", str(tmp_path / "build/out.map.json")]
    r = subprocess.run(lint, capture_output=True, text=True)
    assert "changed_other" not in r.stdout, r.stdout
    # leave the edited slide 3 (base 2) out of the targets: the map still catches the change
    r = subprocess.run(lint[:4] + ["4"] + lint[5:], capture_output=True, text=True)
    assert "differs from base slide 2" in r.stdout, r.stdout


def test_edit_count_with_map(tmp_path):
    sys.path.insert(0, str(SCRIPTS))
    import edit_count
    _base(tmp_path / "a.pptx", 3)
    prs = Presentation(tmp_path / "a.pptx")
    lst = prs.slides._sldIdLst
    first = lst[0]
    lst.remove(first)
    lst.insert(1, first)          # order 2, 1, 3
    prs.slides[2].shapes[0].text_frame.text = "slide 3 changed"
    prs.save(tmp_path / "b.pptx")
    res = edit_count.compare(tmp_path / "a.pptx", tmp_path / "b.pptx", smap={"1": 2, "2": 1, "3": 3})
    assert set(res["per_slide"]) == {3}
    assert res["total"]["slides_added"] == 0 and res["total"]["slides_removed"] == 0
    res = edit_count.compare(tmp_path / "a.pptx", tmp_path / "b.pptx", smap={"1": 2, "2": 1, "3": None})
    assert res["total"]["slides_added"] == 1 and res["total"]["slides_removed"] == 1


def test_title_runs_keep_format_and_color_the_head():
    """A title given as runs keeps the first run's format; the head run gets its own style color."""
    from pptx import Presentation
    from pptx.util import Inches, Pt
    from slidekit.fill import _set_text_keep_format
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    tb = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(8), Inches(1))
    run = tb.text_frame.paragraphs[0].add_run()
    run.text, run.font.size, run.font.bold = "old title", Pt(32), True
    style = {"colors": {"yellow": "#F5B21B"}}
    _set_text_keep_format(tb, [{"text": "Trend:", "color": "yellow"}, " Coding Agent"], style)
    runs = tb.text_frame.paragraphs[0].runs
    assert [r.text for r in runs] == ["Trend:", " Coding Agent"]
    assert str(runs[0].font.color.rgb) == "F5B21B"
    assert all(r.font.size == Pt(32) and r.font.bold for r in runs)
    _set_text_keep_format(tb, "plain", style)
    assert tb.text_frame.text == "plain" and len(tb.text_frame.paragraphs[0].runs) == 1


def test_replace_in_runs_keeps_each_run_format():
    """replace edits text inside one run and leaves the other runs (e.g. a colored bullet mark) alone."""
    import pytest
    from pptx import Presentation
    from pptx.util import Inches, Pt
    from slidekit.fill import SpecError, apply_slide
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    tb = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(8), Inches(1))
    tb.name = "bullets"
    p = tb.text_frame.paragraphs[0]
    mark, body = p.add_run(), p.add_run()
    mark.text, mark.font.bold, mark.font.size = "·  ", True, Pt(12)
    body.text, body.font.size = "hit rate 55% at turn boundary", Pt(12)
    log = apply_slide(slide, {"replace": [{"name": "bullets", "find": "55%", "with": "52%"}]}, {}, ".")
    runs = tb.text_frame.paragraphs[0].runs
    assert [r.text for r in runs] == ["·  ", "hit rate 52% at turn boundary"]
    assert runs[0].font.bold and runs[1].font.size == Pt(12)
    assert log == ["replaced '55%' x1"]
    with pytest.raises(SpecError):
        apply_slide(slide, {"replace": [{"name": "bullets", "find": "rate 52% at turn x", "with": "y"}]}, {}, ".")
