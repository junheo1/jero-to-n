"""Settings for the making-slides bundle.

Each value is looked up in this order (first hit wins):
  (a) the template profile passed by the caller: --profile <dir> or MAKING_SLIDES_PROFILE=<dir>;
      <dir>/profile.yaml may hold any key below (a company skill passes its own templates here)
  (b) environment variables MAKING_SLIDES_<KEY>, e.g. MAKING_SLIDES_SOFFICE, MAKING_SLIDES_PYTHON
  (c) the user's file in MAKING_SLIDES_CONFIG_DIR (default ~/.config/making-slides/):
      config.yaml, or config.md (a hand-written note; lines "key: value" are read)
      config.yaml may also hold machine paths for one profile under profiles.<profile name>
      (e.g. template_dir, ref_dir); they override that profile's profile.yaml, so a profile
      kept in git needs no absolute paths
  (d) tools on PATH (soffice/libreoffice, mmdc, marp, drawio, chrome/chromium)
  (e) nothing found: MissingConfig lists the keys and how to install or set them

Keys: python, slides_root, ref_dir, profile, official_pptx_glob, and tools.<name> for
soffice, lo_profile, mmdc, marp, drawio, chrome, puppeteer_cache.
"""
import glob
import json
import os
import re
import shutil
import sys
from pathlib import Path

try:
    import yaml
except ImportError:                     # cfg.py can run under a bare python3
    yaml = None

BUNDLE = Path(__file__).resolve().parent.parent

TOOLS = {
    "soffice": (["soffice", "libreoffice"], "LibreOffice (renders pptx to PDF/PNG): https://www.libreoffice.org"),
    "mmdc": (["mmdc"], "mermaid-cli: npm install @mermaid-js/mermaid-cli"),
    "marp": (["marp"], "Marp CLI (only for Marp export): npm install @marp-team/marp-cli"),
    "drawio": (["drawio", "draw.io"], "draw.io desktop (figure export): https://github.com/jgraph/drawio-desktop"),
    "chrome": (["google-chrome", "chromium", "chromium-browser", "chrome"],
               "Chrome or Chromium (Mermaid and foreign SVG styles)"),
}
DEFAULTS = {
    "slides_root": "~/slides",
    "official_pptx_glob": "~/.claude/skills/*/pptx",
    "tools.lo_profile": "~/.cache/making-slides/lo-profile",
    "tools.puppeteer_cache": "~/.cache/puppeteer",
}
HINTS = {
    "profile": "a template profile folder (profile.yaml + template_map.yaml); see the building-decks skill",
    "ref_dir": "folder of reference decks (only for reference mode by file name)",
    "official_pptx_glob": "glob that finds the official pptx skill folder (its OOXML validator)",
    "python": "python with python-pptx, cairosvg, lxml, Pillow, PyYAML (defaults to the running one)",
}


class MissingConfig(LookupError):
    pass


def config_dir():
    return Path(os.environ.get("MAKING_SLIDES_CONFIG_DIR", "~/.config/making-slides")).expanduser()


def _flatten(d, prefix=""):
    out = {}
    for k, v in (d or {}).items():
        key = f"{prefix}{k}"
        if isinstance(v, dict) and k in ("tools", "templates"):
            out.update(_flatten(v, key + "."))
            out[key] = v
        else:
            out[key] = v
    return out


def _read_yaml(path):
    text = Path(path).read_text(encoding="utf-8")
    if yaml is not None:
        return yaml.safe_load(text) or {}
    return _read_kv(text)


def _read_kv(text):
    """'key: value' lines (also '- key: value', '`key`: value'); 'tools.x' or an indented block under
    'tools:' become tools.x. Used for config.md and when PyYAML is missing."""
    out, block = {}, None
    for line in text.splitlines():
        m = re.match(r"^(\s*)[-*]?\s*`?([A-Za-z_][\w.]*)`?\s*:\s*(.*?)\s*(#.*)?$", line)
        if not m:
            continue
        indent, key, val = m.group(1), m.group(2), m.group(3).strip("`'\" ")
        val = re.split(r"\s{2,}|\s+\(", val)[0].strip("`'\" ")   # drop trailing notes: "path  (why)"
        if not val:
            block = key if not indent else block
            continue
        if indent and block in ("tools", "templates"):
            key = f"{block}.{key}"
        out[key] = val
    return out


def _user_file():
    d = config_dir()
    if (d / "config.yaml").exists():
        return _flatten(_read_yaml(d / "config.yaml")), d / "config.yaml"
    if (d / "config.md").exists():
        return _read_kv((d / "config.md").read_text(encoding="utf-8")), d / "config.md"
    return {}, None


def profile_dir(explicit=None):
    p = explicit or os.environ.get("MAKING_SLIDES_PROFILE")
    if not p:
        p = _user_file()[0].get("profile")
    return Path(p).expanduser().resolve() if p else None


def _user_profile_values(name):
    """Machine values for one profile from the user's config.yaml: profiles.<name>.<key>."""
    block = _user_file()[0].get("profiles") if name else None
    vals = block.get(name) if isinstance(block, dict) else None
    return _flatten(vals) if isinstance(vals, dict) else {}


def _profile_values(explicit=None):
    d = profile_dir(explicit)
    if d and (d / "profile.yaml").exists():
        meta = _read_yaml(d / "profile.yaml")
        vals = _flatten(meta)
        vals.update(_user_profile_values(meta.get("name")))
        vals["profile"] = str(d)
        return vals
    return {"profile": str(d)} if d else {}


def _env(key):
    return os.environ.get("MAKING_SLIDES_" + key.split(".")[-1].upper())


def get(key, profile=None, required=True):
    """Value for key ('python', 'slides_root', 'tools.soffice', ...), following the order above."""
    bare = key.split(".", 1)[1] if key.startswith("tools.") else None
    for source in (_profile_values(profile), {key: _env(key)}, _user_file()[0]):
        v = source.get(key) or (source.get(bare) if bare else None)    # notes may say "soffice: …"
        if v:
            return os.path.expanduser(v) if isinstance(v, str) else v
    if key == "python":
        return sys.executable
    if key.startswith("tools.") and key.split(".", 1)[1] in TOOLS:
        for name in TOOLS[key.split(".", 1)[1]][0]:
            hit = shutil.which(name)
            if hit:
                return hit
    if key in DEFAULTS:
        return os.path.expanduser(DEFAULTS[key])
    if required:
        raise MissingConfig(missing_message([key]))
    return None


def tools():
    """All tool paths that can be found (missing ones are left out)."""
    out = {}
    for name in list(TOOLS) + ["lo_profile", "puppeteer_cache"]:
        v = get(f"tools.{name}", required=False)
        if v:
            out[name] = v
    return out


def hint(key):
    name = key.split(".", 1)[-1]
    return TOOLS[name][1] if name in TOOLS else HINTS.get(key, "")


def missing_message(keys):
    lines = ["making-slides settings missing:"]
    for k in keys:
        lines.append(f"  - {k}: {hint(k)}  (env MAKING_SLIDES_{k.split('.')[-1].upper()})")
    lines.append(f"Set them in {config_dir()}/config.yaml (see config.example.yaml) or config.md.")
    return "\n".join(lines)


PY_MODULES = ("pptx", "lxml", "yaml")


def python_ok(py):
    """True when py can import the modules the build scripts need."""
    import subprocess
    try:
        r = subprocess.run([py, "-c", "import " + ", ".join(PY_MODULES)], capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0


def check(keys=("tools.soffice", "tools.drawio"), profile=None):
    """Missing keys among those a run needs. 'python' counts as missing when it cannot import
    python-pptx, lxml and PyYAML (the running interpreter is only a fallback)."""
    miss = []
    for k in keys:
        v = get(k, profile=profile, required=False)
        if (not v or (k == "python" and not python_ok(v))
                or (k == "official_pptx_glob" and not glob.glob(os.path.expanduser(v)))):
            miss.append(k)
    return miss


def defaulted(keys, profile=None):
    """Keys among keys whose value is only the built-in default (nobody set it)."""
    out = []
    for k in keys:
        if k not in DEFAULTS:
            continue
        bare = k.split(".", 1)[1] if k.startswith("tools.") else None
        if not any(src.get(k) or (bare and src.get(bare))
                   for src in (_profile_values(profile), {k: _env(k)}, _user_file()[0])):
            out.append(k)
    return out


def _dump(data, indent=""):
    """Small YAML writer for nested string maps (works without PyYAML)."""
    lines = []
    for k, v in data.items():
        if isinstance(v, dict):
            lines.append(f"{indent}{k}:")
            lines.append(_dump(v, indent + "  ").rstrip("\n"))
        else:
            lines.append(f"{indent}{k}: {json.dumps(str(v), ensure_ascii=False)}")
    return "\n".join(lines) + "\n"


def save(values):
    """Merge {key: value} (dotted keys such as tools.soffice allowed) into config.yaml in
    config_dir() and return its path. config.md, if present, is left alone."""
    path = config_dir() / "config.yaml"
    data = {}
    if path.exists():
        flat = _flatten(_read_yaml(path))
        data = {k: v for k, v in flat.items() if not isinstance(v, dict)}
        values = {**data, **values}
        data = {}
    for key, val in values.items():
        node = data
        *parents, last = key.split(".")
        for part in parents:
            node = node.setdefault(part, {})
        node[last] = val
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("# making-slides settings (written by cfg.py --save). Keys: config.example.yaml.\n"
                    + _dump(data), encoding="utf-8")
    return path


def load():
    """Backward-compatible dict view used by older scripts."""
    out = {"tools": tools()}
    for k in ("python", "slides_root", "ref_dir", "official_pptx_glob"):
        out[k] = get(k, required=False)
    return out


def official_pptx_dir():
    """Return the official pptx skill directory, or raise with a fix hint."""
    pattern = os.path.expanduser(get("official_pptx_glob"))
    hits = sorted(glob.glob(pattern))
    if not hits:
        raise FileNotFoundError(
            f"official pptx skill not found at {pattern}; set official_pptx_glob (MAKING_SLIDES_OFFICIAL_PPTX_GLOB)")
    return Path(hits[0])


def find_reference(name):
    """Resolve a reference deck: absolute path, or a file name (substring) inside ref_dir."""
    p = Path(name).expanduser()
    if p.is_absolute():
        if not p.exists():
            raise FileNotFoundError(p)
        return p
    ref_dir = Path(get("ref_dir"))
    hits = [q for q in ref_dir.glob("*.pptx") if name in q.name]
    if len(hits) != 1:
        raise LookupError(f"{len(hits)} matches for {name!r} in {ref_dir}: {[h.name for h in hits]}")
    return hits[0]


def load_profile(profile=None):
    """The template profile: profile.yaml (templates per language) + template_map.yaml."""
    d = profile_dir(profile)
    if not d:
        raise MissingConfig(missing_message(["profile"]))
    meta = _read_yaml(d / "profile.yaml") if (d / "profile.yaml").exists() else {}
    tmap = _read_yaml(d / meta.get("template_map", "template_map.yaml"))
    local = _user_profile_values(meta.get("name"))
    tdir = Path(os.path.expanduser(str(local.get("template_dir") or meta.get("template_dir") or d)))
    if not tdir.is_absolute():
        tdir = (d / tdir).resolve()
    templates = {lang: tdir / f for lang, f in (meta.get("templates") or {}).items()}
    return {"dir": d, "meta": meta, "map": tmap, "templates": templates}
