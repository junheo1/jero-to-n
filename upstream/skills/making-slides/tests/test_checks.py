"""Layout checks that came from repeated visual-review defects, and the edit-count metric."""
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from pptx import Presentation
from pptx.util import Inches

from slidekit import template_build
from slidekit.drawio import Diagram

BUNDLE = Path(__file__).resolve().parent.parent
SCRIPTS = BUNDLE / "scripts"
FIX = Path(__file__).parent / "fixtures" / "synthetic"
sys.path.insert(0, str(SCRIPTS))
import edit_count  # noqa: E402
import lint_pptx  # noqa: E402


def check(tmp_path, diagram, extra=None):
    (tmp_path / "figures/src").mkdir(parents=True)
    (tmp_path / "figures/src/f.drawio").write_text(diagram.xml(), encoding="utf-8")
    (tmp_path / "f.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 700 350"/>')
    spec = {"source": "figures/src/f.drawio", "svg": "f.svg", "slot_in": [7, 3.5], **(extra or {})}
    (tmp_path / "figures/f.fig.yaml").write_text(yaml.safe_dump(spec))
    r = subprocess.run([sys.executable, str(SCRIPTS / "check_figure.py"), str(tmp_path / "figures/f.fig.yaml")],
                       capture_output=True, text=True)
    return r.returncode, r.stdout


def test_figure_layout_defects_found(tmp_path):
    d = Diagram(700, 350, "Pretendard")
    a = d.box(0, 0, 180, 60, "A", fill="#232C45", color="#4A5570")        # grey on grey, < 3:1
    b = d.box(190, 0, 180, 60, "B", fill="#15223D", color="#EEF0F5")      # 0.10 in after A
    d.arrow(a, b)
    c = d.box(500, 0, 100, 60, "C", fill="#15223D", color="#EEF0F5")
    d.text(380, 15, 100, 30, "label", color="#EEF0F5")                     # on the B -> C line
    d.arrow(b, c)
    code, out = check(tmp_path, d, {"background": "#161D30"})
    assert code == 1
    assert "FAIL contrast" in out and "FAIL label_line" in out and "WARN box_gap" in out


def test_figure_layout_clean(tmp_path):
    d = Diagram(700, 350, "Pretendard")
    a = d.box(0, 0, 180, 60, "A", fill="#15223D", color="#EEF0F5")
    b = d.box(260, 0, 180, 60, "B", fill="#15223D", color="#EEF0F5")
    d.arrow(a, b)
    d.text(180, 70, 80, 30, "label", color="#EEF0F5")
    code, out = check(tmp_path, d, {"background": "#161D30"})
    assert code == 0, out
    assert "WARN" not in out


def test_budget_warning_for_long_bullet(tmp_path):
    spec = {"meta": {"lang": "kr"}, "slides": [
        {"role": "body-light", "title": "t", "content": {"bullets": ["가" * 90]}}]}
    warnings = template_build.build(spec, FIX, tmp_path / "b.pptx")
    assert any("bullet 1" in w for w in warnings)


def test_edit_count(tmp_path):
    spec = {"meta": {"lang": "en"}, "slides": [
        {"role": "body-light", "title": "Title", "governing": "Message", "content": {"bullets": ["one", "two"]},
         "notes": "n"}]}
    gen = tmp_path / "gen.pptx"
    template_build.build(spec, FIX, gen)
    prs = Presentation(gen)
    slide = prs.slides[0]
    title = [ph for ph in slide.placeholders if ph.placeholder_format.idx == 0][0]
    title.text_frame.paragraphs[0].runs[0].text = "Title!"
    title.left += Inches(0.5)
    slide.shapes.add_textbox(Inches(1), Inches(1), Inches(1), Inches(0.5)).text_frame.text = "new"
    edited = tmp_path / "edited.pptx"
    prs.save(edited)
    res = edit_count.compare(gen, edited)
    t = res["total"]
    assert t["text_chars"] == 1 + 3 and t["moved"] == 1 and t["shapes_added"] == 1
    assert t["slides_changed"] == 1 and t["notes_chars"] == 0
    assert edit_count.compare(gen, gen)["total"]["slides_changed"] == 0


def test_table_and_source_line(tmp_path):
    spec = {"meta": {"lang": "kr"}, "slides": [{
        "role": "body-light", "title": "t", "governing": "g", "source": "출처: x",
        "content": {"bullets": ["a"], "table": {"header": ["h1", "h2"], "rows": [["1", "가"], ["2", "나"]]}}}]}
    template_build.build(spec, FIX, tmp_path / "t.pptx")
    slide = Presentation(tmp_path / "t.pptx").slides[0]
    tables = [sh for sh in slide.shapes if sh.has_table]
    assert len(tables) == 1 and tables[0].table.cell(2, 1).text == "나"
    src = [sh for sh in slide.shapes if sh.name == "source"][0]
    assert src.text_frame.text == "출처: x" and src.top >= tables[0].top + tables[0].height


def test_spec_to_marp(tmp_path):
    vdir = tmp_path / "v1"
    vdir.mkdir()
    spec = {"meta": {"mode": "template", "lang": "kr"}, "slides": [
        {"role": "cover", "title": "T", "subtitle": "S"},
        {"role": "body-light", "title": "B", "governing": "G", "source": "출처: y", "notes": "n",
         "content": {"bullets": ["a"], "table": {"header": ["h"], "rows": [["r|1"]]},
                     "figure": {"svg": "figures/out/f.svg", "png": "figures/out/f.png"}}},
        {"role": "end"}]}
    (vdir / "deck.yaml").write_text(yaml.safe_dump(spec, allow_unicode=True), encoding="utf-8")
    r = subprocess.run([sys.executable, str(SCRIPTS / "spec_to_marp.py"), str(vdir)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    md = (vdir / "export/deck.marp.md").read_text(encoding="utf-8")
    assert md.startswith("---\nmarp: true") and md.count("\n---\n") >= 3
    assert "](../figures/out/f.svg)" in md and "| r\\|1 |" in md and 'class="src"' in md and "<!--\nn\n-->" in md


def test_same_size_check(tmp_path):
    """same_size passes only when all named draw.io boxes share one width and height."""
    import check_figure
    d = Diagram(400, 100, "Pretendard")
    d.box(0, 0, 120, 36, "140K 문맥")
    d.box(200, 0, 120, 36, "같은 140K 문맥")
    d.box(0, 50, 180, 36, "wide")
    src = tmp_path / "f.drawio"
    src.write_text(d.xml(), encoding="utf-8")
    sizes = check_figure.box_sizes(src)
    assert check_figure.same_size(sizes, ["140K 문맥", "같은 140K 문맥"])[0]
    assert not check_figure.same_size(sizes, ["140K 문맥", "wide"])[0]
    assert not check_figure.same_size(sizes, ["140K 문맥", "missing"])[0]


def test_title_wrap_flags_title_that_fits_box_height_but_not_one_line(tmp_path):
    """A tall title box hides a two-line title from the overflow check; title_wrap must catch it."""
    from pptx.util import Pt
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    for name, text in [("Text 1", "Use case 5: 다중 세션 — 세션이 늘어도 HBM 한도에 막히지 않음 정말로"),
                       ("Text 2", "Use case 5: 다중 세션 — 세션이 늘어도 HBM 한도에 막히지 않음 정말로")]:
        tb = slide.shapes.add_textbox(Inches(0.7), Inches(1.0 if name == "Text 1" else 3.0), Inches(8), Inches(1.6))
        tb.name = name
        tb.text_frame.word_wrap = True
        run = tb.text_frame.paragraphs[0].add_run()
        run.text = text
        run.font.size, run.font.bold, run.font.name = Pt(32), True, "Pretendard"
    out = tmp_path / "t.pptx"
    prs.save(out)
    found = lint_pptx.lint(str(out), style={"selectors": {"title": {"name": "Text 1"}}})
    hits = [f for f in found if f["check"] == "title_wrap"]
    assert [f["shape"] for f in hits] == ["Text 1"]          # only the title, not other text
    assert not any(f["check"] == "overflow" for f in found)  # the old check misses it


def _title_ratio_deck(tmp_path, ratios):
    """One slide per ratio: a 32 pt bold title box sized so the title uses that share of its width."""
    from pptx.util import Pt, Emu
    font = "IBM Plex Sans KR" if lint_pptx.font_file("IBM Plex Sans KR", True)[1] else "DejaVu Sans"
    text = "Use case 3-2: Multi-session (2/2) — 돌아오면 KV를 로드"
    width_pt = lint_pptx.text_width_pt(text, font, True, 32)
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    for r in ratios:
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        tb = slide.shapes.add_textbox(Inches(0.5), Inches(1.0), Emu(1), Inches(1.6))
        tf = tb.text_frame
        tf.word_wrap = True
        tb.width = Emu(int((width_pt / r + (tf.margin_left + tf.margin_right) / 12700) * 12700))
        tb.name = "Title"
        run = tf.paragraphs[0].add_run()
        run.text = text
        run.font.size, run.font.bold, run.font.name = Pt(32), True, font
    out = tmp_path / "titles.pptx"
    prs.save(out)
    found = lint_pptx.lint(str(out), style={"selectors": {"title": {"name": "Title"}}})
    return {f["slide"]: f["level"] for f in found if f["check"] == "title_wrap"}


def test_title_wrap_thresholds_match_powerpoint_wraps(tmp_path):
    """A customer deck (user 2026-11-27): titles at 0.908 and 0.923 of the box wrapped in PowerPoint, 0.889 and
    0.890 did not. The old 93 % limit passed both wrapped titles."""
    levels = _title_ratio_deck(tmp_path, [0.923, 0.908, 0.895, 0.888, 0.885])
    assert levels == {1: "error", 2: "error", 3: "warn"}


def _fig_spec(tmp_path, d, reqs):
    (tmp_path / "figures/src").mkdir(parents=True)
    (tmp_path / "figures/out").mkdir()
    (tmp_path / "figures/src/f.drawio").write_text(d.xml(), encoding="utf-8")
    (tmp_path / "figures/out/f.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"><text>x</text></svg>')
    spec = {"source": "figures/src/f.drawio", "svg": "figures/out/f.svg", "slot_in": [4, 1], "min_pt": 1,
            "requirements": reqs}
    (tmp_path / "figures/f.fig.yaml").write_text(yaml.safe_dump(spec, allow_unicode=True), encoding="utf-8")
    return subprocess.run([sys.executable, str(SCRIPTS / "check_figure.py"), str(tmp_path / "figures/f.fig.yaml")],
                          capture_output=True, text=True).stdout


def test_box_contrast_and_same_style_catch_border_lost_on_container(tmp_path):
    """A yellow-bordered block inside a yellow box loses its border (customer intro deck slide 7, review 5)."""
    d = Diagram(400, 100, "Pretendard")
    d.box(0, 0, 120, 90, "", fill="#15223D", stroke="#F5B21B", stroke_w=2)
    d.box(10, 20, 76, 48, "KV", fill="#2A2416", color="#F5B21B", stroke="#F5B21B", stroke_w=2)
    d.box(200, 0, 120, 90, "", fill="#F5B21B")
    d.box(210, 20, 76, 48, "KV", fill="#2A2416", color="#F5B21B", stroke="#F5B21B", stroke_w=2)
    out = _fig_spec(tmp_path, d, [{"id": "r1", "text": "same look", "check": {"same_style": ["KV"]}}])
    assert "FAIL box_contrast" in out and "FAIL r1" in out


def test_box_contrast_passes_dark_container(tmp_path):
    d = Diagram(400, 100, "Pretendard")
    for x in (0, 200):
        d.box(x, 0, 120, 90, "", fill="#15223D", stroke="#F5B21B", stroke_w=2)
        d.box(x + 10, 20, 76, 48, "KV", fill="#2A2416", color="#F5B21B", stroke="#F5B21B", stroke_w=2)
    out = _fig_spec(tmp_path, d, [{"id": "r1", "text": "same look", "check": {"same_style": ["KV"]}}])
    assert "PASS box_contrast" in out and "PASS r1" in out


def test_strip_css_colors_keeps_fixed_light_colour():
    """draw.io writes light-dark(); keep the attribute colour, drop the CSS that dark mode recolours."""
    import normalize_svg
    raw = ('<svg xmlns="http://www.w3.org/2000/svg" style="color-scheme: light dark;">'
           '<rect fill="#5b9bff" style="fill: light-dark(rgb(91, 155, 255), rgb(60, 115, 201));"/>'
           '<path style="stroke: light-dark(rgb(245, 178, 27), rgb(1, 2, 3)); stroke-width: 2;"/>'
           '<rect style="fill: var(--x, rgb(1, 2, 3));"/></svg>')
    out, n = normalize_svg.strip_css_colors(raw)
    assert n == 4 and "light-dark(" not in out and "var(" not in out
    assert 'fill="#5b9bff"' in out and 'stroke="#F5B21B"' in out and 'fill="#010203"' in out
    assert "stroke-width: 2" in out


def test_css_color_check_fails_old_svg_passes_cleaned(tmp_path):
    import normalize_svg
    d = Diagram(200, 100, "Pretendard")
    d.box(0, 0, 100, 50, "a", fill="#15223D")
    old = '<svg xmlns="http://www.w3.org/2000/svg"><rect fill="#15223d" style="fill: light-dark(rgb(21, 34, 61), rgb(0, 0, 0));"/><text>a</text></svg>'
    out = _fig_spec(tmp_path, d, [])
    (tmp_path / "figures/out/f.svg").write_text(old)
    r = subprocess.run([sys.executable, str(SCRIPTS / "check_figure.py"), str(tmp_path / "figures/f.fig.yaml")],
                       capture_output=True, text=True).stdout
    assert "FAIL css_color" in r
    (tmp_path / "figures/out/f.svg").write_text(normalize_svg.strip_css_colors(old)[0])
    r = subprocess.run([sys.executable, str(SCRIPTS / "check_figure.py"), str(tmp_path / "figures/f.fig.yaml")],
                       capture_output=True, text=True).stdout
    assert "PASS css_color" in r


def _key_spec(tmp_path, d):
    out = _fig_spec(tmp_path, d, [])
    p = tmp_path / "figures/f.fig.yaml"
    spec = yaml.safe_load(p.read_text(encoding="utf-8"))
    spec.update({"key": ["KV"], "background": "#161D30"})
    p.write_text(yaml.safe_dump(spec, allow_unicode=True), encoding="utf-8")
    return subprocess.run([sys.executable, str(SCRIPTS / "check_figure.py"), str(p)], capture_output=True, text=True).stdout


def test_key_checks_old_yellow_store_fails_dark_store_passes(tmp_path):
    """customer intro deck slide 7 review 4 (fails) vs review 5 (passes)."""
    d = Diagram(400, 100, "Pretendard")
    d.box(0, 0, 120, 90, "", fill="#15223D", stroke="#F5B21B", stroke_w=2)
    d.box(10, 20, 76, 48, "KV", fill="#2A2416", color="#F5B21B", stroke="#F5B21B", stroke_w=2)
    d.box(200, 0, 120, 90, "", fill="#F5B21B")
    d.box(210, 20, 76, 48, "KV", fill="#2A2416", color="#F5B21B", stroke="#F5B21B", stroke_w=2)
    out = _key_spec(tmp_path / "old", d)
    assert "FAIL key_contrast" in out
    d2 = Diagram(400, 100, "Pretendard")
    for x in (0, 200):
        d2.box(x, 0, 120, 90, "", fill="#15223D", stroke="#F5B21B", stroke_w=2)
        d2.box(x + 10, 20, 76, 48, "KV", fill="#2A2416", color="#F5B21B", stroke="#F5B21B", stroke_w=2)
    out = _key_spec(tmp_path / "new", d2)
    assert "PASS key_contrast" in out and "PASS key_size" in out and "PASS key_same_style" in out


def test_key_size_and_style_and_operator_label(tmp_path):
    d = Diagram(400, 100, "Pretendard")
    d.box(0, 0, 20, 20, "KV", fill="#F5B21B", color="#141A2A")
    d.box(100, 0, 80, 40, "KV", fill="#5B9BFF", color="#141A2A")
    d.box(200, 0, 100, 40, "세션 X KV", fill="#5B9BFF", color="#141A2A")
    out = _key_spec(tmp_path, d)
    assert "FAIL key_size" in out and "FAIL key_same_style" in out
    assert "WARN operator_label: '세션 X KV'" in out


def test_same_span_check(tmp_path):
    """same_span: a chip row must cover the same x range as the bar segments it splits.
    Old layout of a real deck: the last chip ran 14 units past the 6K bar (fails); fixed one passes."""
    import check_figure

    def rects(chip_end):
        d = Diagram(700, 120, "Pretendard")
        d.box(90, 0, 521, 22, "로드 42K")
        d.box(615, 0, 71, 22, "6K")
        d.box(90, 40, 128, 46, "칩 1")
        d.box(222, 40, 389, 46, "칩 2")
        d.box(615, 40, chip_end - 615, 46, "직전 칩")
        src = tmp_path / f"f{chip_end}.drawio"
        src.write_text(d.xml(), encoding="utf-8")
        return check_figure.box_rects(src)

    for end, want in [(700, False), (686, True)]:
        r = rects(end)
        assert check_figure.same_span(r, ["칩 1", "칩 2"], ["로드 42K"])[0]
        assert check_figure.same_span(r, ["칩 1", "칩 2", "직전 칩"], ["로드 42K", "6K"])[0] is want
    assert not check_figure.same_span(rects(686), ["칩 1"], ["missing"])[0]
