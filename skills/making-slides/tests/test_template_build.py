"""Template mode on the generated sample profile: every role, slots filled, originals dropped."""
from pathlib import Path

from pptx import Presentation

from slidekit import template_build

FIX = Path(__file__).parent / "fixtures" / "synthetic"


def test_build_all_roles_on_sample_profile(tmp_path):
    spec = {"meta": {"lang": "kr"}, "slides": [
        {"role": "cover", "title": "고객 소개 덱", "subtitle": "합성 시험"},
        {"role": "toc", "title": "목차", "items": ["문제", "설계", "결과"]},
        {"role": "section", "title": "설계", "caption": "01"},
        {"role": "body-light", "title": "본문", "content": {"bullets": ["하나", {"text": "둘", "level": 1}]},
         "notes": "speaker notes"},
        {"role": "body-dark", "title": "그림", "content": {"figure": {"svg": "flow.svg",
                                                                      "png": "flow.png", "alt": "flow"}}},
        {"role": "disclaimer"}, {"role": "end"}]}
    out = tmp_path / "d.pptx"
    warnings = template_build.build(spec, FIX, out)
    prs = Presentation(out)
    assert len(prs.slides) == 7 and not warnings
    texts = [" ".join(sh.text_frame.text for sh in s.shapes if sh.has_text_frame) for s in prs.slides]
    assert "고객 소개 덱" in texts[0] and "문제" in texts[1] and "Disclaimer" in texts[5]
    pics = [sh for sh in prs.slides[4].shapes if sh.shape_type == 13]
    assert len(pics) == 1 and b"svgBlip" in pics[0]._element.xml.encode()
    assert prs.slides[3].notes_slide.notes_text_frame.text == "speaker notes"


def test_config_lookup_order(tmp_path, monkeypatch):
    """profile > MAKING_SLIDES_* env > user config.md/config.yaml > PATH; missing keys listed."""
    from slidekit import config
    cfg = tmp_path / "cfg"
    cfg.mkdir()
    (cfg / "config.md").write_text("# note\n- `soffice`: ~/lo/soffice  (my build)\n- python: ~/venv/bin/python\n",
                                   encoding="utf-8")
    monkeypatch.setenv("MAKING_SLIDES_CONFIG_DIR", str(cfg))
    monkeypatch.delenv("MAKING_SLIDES_SOFFICE", raising=False)
    monkeypatch.setenv("PATH", str(tmp_path))                 # nothing on PATH
    assert config.get("tools.soffice").endswith("/lo/soffice")
    monkeypatch.setenv("MAKING_SLIDES_SOFFICE", "/env/soffice")
    assert config.get("tools.soffice") == "/env/soffice"
    prof = tmp_path / "prof"
    prof.mkdir()
    (prof / "profile.yaml").write_text("tools:\n  soffice: /profile/soffice\n", encoding="utf-8")
    assert config.get("tools.soffice", profile=str(prof)) == "/profile/soffice"
    assert config.check(["tools.drawio"]) == ["tools.drawio"]
    assert "MAKING_SLIDES_DRAWIO" in config.missing_message(["tools.drawio"])


def test_config_check_python_defaults_and_save(tmp_path, monkeypatch):
    """A python without python-pptx is missing; unset defaults are flagged; --save writes to the config dir."""
    import sys
    from slidekit import config
    cfg = tmp_path / "cfg"
    monkeypatch.setenv("MAKING_SLIDES_CONFIG_DIR", str(cfg))
    for k in ("PYTHON", "SLIDES_ROOT", "SOFFICE", "PROFILE"):
        monkeypatch.delenv(f"MAKING_SLIDES_{k}", raising=False)
    bad = tmp_path / "nopptx"
    bad.write_text("#!/bin/sh\nexit 1\n")
    bad.chmod(0o755)
    monkeypatch.setenv("MAKING_SLIDES_PYTHON", str(bad))
    assert config.check(["python"]) == ["python"]
    monkeypatch.setenv("MAKING_SLIDES_PYTHON", sys.executable)
    assert config.check(["python"]) == []
    assert config.defaulted(["slides_root", "python"]) == ["slides_root"]
    path = config.save({"slides_root": str(tmp_path / "s"), "tools.soffice": "/a b/soffice"})
    config.save({"tools.drawio": "/d/drawio"})
    assert path == cfg / "config.yaml"
    assert config.get("tools.soffice") == "/a b/soffice" and config.get("tools.drawio") == "/d/drawio"
    assert config.defaulted(["slides_root"]) == []
