"""Machine paths for a profile can live in the user's config.yaml (profiles.<name>.*)."""
import yaml

from slidekit import config


def _profile(tmp_path, meta):
    d = tmp_path / "prof"
    d.mkdir()
    (d / "profile.yaml").write_text(yaml.safe_dump(meta), encoding="utf-8")
    (d / "template_map.yaml").write_text("roles: {}\n", encoding="utf-8")
    return d


def _user_config(tmp_path, monkeypatch, data):
    c = tmp_path / "cfg"
    c.mkdir()
    (c / "config.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    monkeypatch.setenv("MAKING_SLIDES_CONFIG_DIR", str(c))
    monkeypatch.delenv("MAKING_SLIDES_REF_DIR", raising=False)


def test_user_profile_block_sets_template_and_ref_dir(tmp_path, monkeypatch):
    d = _profile(tmp_path, {"name": "acme", "templates": {"en": "t.pptx"}})
    tdir, rdir = tmp_path / "tpl", tmp_path / "refs"
    _user_config(tmp_path, monkeypatch,
                 {"ref_dir": "/elsewhere", "profiles": {"acme": {"template_dir": str(tdir), "ref_dir": str(rdir)}}})
    prof = config.load_profile(d)
    assert prof["templates"]["en"] == tdir / "t.pptx"
    assert config.get("ref_dir", profile=d) == str(rdir)


def test_user_profile_block_overrides_profile_yaml(tmp_path, monkeypatch):
    d = _profile(tmp_path, {"name": "acme", "template_dir": "/old", "templates": {"en": "t.pptx"}})
    _user_config(tmp_path, monkeypatch, {"profiles": {"acme": {"template_dir": str(tmp_path / "new")}}})
    assert config.load_profile(d)["templates"]["en"] == tmp_path / "new" / "t.pptx"


def test_other_profile_names_are_ignored(tmp_path, monkeypatch):
    d = _profile(tmp_path, {"name": "acme", "templates": {"en": "t.pptx"}})
    _user_config(tmp_path, monkeypatch, {"ref_dir": str(tmp_path / "generic"),
                                         "profiles": {"other": {"template_dir": "/x", "ref_dir": "/y"}}})
    assert config.load_profile(d)["templates"]["en"] == d.resolve() / "t.pptx"
    assert config.get("ref_dir", profile=d) == str(tmp_path / "generic")
