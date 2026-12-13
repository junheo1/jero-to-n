#!/usr/bin/env python3
"""Feature folders: names, feature.toml, features.list, installed parts.

A feature is harness/<name>/ or skills/<name>/. Its feature.toml has exactly two lines, in
either order:
    description = "<one line>"
    requires = ["harness/<name>", "skills/<name>", ...]      (may be [], one line)
The parser here is strict and the same on every Python (no tomllib on 3.9): comments, other
keys, other quoting, escapes or multi-line arrays are errors.

features.list: one feature per line; lines starting with # are comments; blank lines are
ignored; a duplicate, an odd character or a name that is no feature name is an error.
"""
import json
import re
from pathlib import Path

import srcfiles

NAME_RE = re.compile(r"^(harness|skills)/[a-z0-9]+(-[a-z0-9]+)*$")
KINDS = ("harness", "skills")
# Folders under a kind folder that are not features. skills/jverify is a set of skills with
# its own tests and its own install (skills/jverify/install.sh); nothing here installs,
# receives or offers it.
NOT_FEATURES = {"skills/jverify": "it has its own install: skills/jverify/install.sh"}
_DESC_RE = re.compile(r'^description = "([^"\\\x00-\x1f\x7f]*)"$')
_REQ_RE = re.compile(r'^requires = \[((?:"[^"\\\x00-\x1f]*"(?:, "[^"\\\x00-\x1f]*")*)?)\]$')

# Top-level names of a harness feature: installed parts, then parts that are never installed.
HARNESS_PARTS = ("agents", "hooks", "rules", "files", "settings.json", "AGENTS.md")
NOT_INSTALLED = ("docs", "tests", "README.md", "feature.toml")
# Never sources, wherever they are (written by tools at run time or by the macOS Finder).
JUNK_NAMES = {".DS_Store"}
JUNK_DIRS = {"__pycache__"}
JUNK_SUFFIXES = (".pyc",)
# Hook commands name the installed path: .../hooks/<file>
_HOOK_FILE_RE = re.compile(r"/hooks/([A-Za-z0-9_.-]+)")


class FeatureError(Exception):
    pass


def check_name(name, where="name"):
    if not isinstance(name, str) or not NAME_RE.match(name):
        raise FeatureError(f"{where}: {name!r} is not a feature name (harness/<name> or skills/<name>)")
    if name in NOT_FEATURES:
        raise FeatureError(f"{where}: {name} is not a feature ({NOT_FEATURES[name]})")
    return name


def parse_feature_toml(text):
    """Return {"description": str, "requires": [names]} or raise FeatureError."""
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines = lines[:-1]
    if len(lines) != 2:
        raise FeatureError(f"feature.toml must have exactly two lines, has {len(lines)}")
    out = {}
    for line in lines:
        m = _DESC_RE.match(line)
        if m:
            if "description" in out:
                raise FeatureError("feature.toml: description given twice")
            out["description"] = m.group(1)
            continue
        m = _REQ_RE.match(line)
        if m:
            if "requires" in out:
                raise FeatureError("feature.toml: requires given twice")
            inner = m.group(1)
            names = [s[1:-1] for s in inner.split(", ")] if inner else []
            for n in names:
                check_name(n, "feature.toml requires")
            out["requires"] = names
            continue
        raise FeatureError(f"feature.toml: line not understood: {line!r} "
                           f'(only description = "..." and requires = [...] on one line each)')
    if set(out) != {"description", "requires"}:
        raise FeatureError("feature.toml: needs description and requires")
    return out


def read_feature(repo, name):
    check_name(name)
    folder = Path(repo) / name
    if folder.is_symlink() or not folder.is_dir():
        raise FeatureError(f"{name}: no such feature folder")
    toml = folder / "feature.toml"
    if toml.is_symlink() or not toml.is_file():
        raise FeatureError(f"{name}/feature.toml: missing")
    try:
        text = toml.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise FeatureError(f"{name}/feature.toml: not UTF-8")
    try:
        return parse_feature_toml(text)
    except FeatureError as e:
        raise FeatureError(f"{name}/{e}")


def all_features(repo):
    out = []
    for kind in KINDS:
        d = Path(repo) / kind
        if d.is_dir():
            out += [f"{kind}/{p.name}" for p in sorted(d.iterdir())
                    if p.is_dir() and not p.is_symlink() and NAME_RE.match(f"{kind}/{p.name}")
                    and f"{kind}/{p.name}" not in NOT_FEATURES]
    return out


def parse_list(text):
    """Return the feature names of a features.list text, in order."""
    out = []
    seen = set()
    for i, raw in enumerate(text.split("\n"), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if not NAME_RE.match(line):
            raise FeatureError(f"features.list line {i}: {line!r} is not a feature name "
                               f"(harness/<name> or skills/<name>, lower case, one per line)")
        if line in NOT_FEATURES:
            raise FeatureError(f"features.list line {i}: {line} is not a feature ({NOT_FEATURES[line]})")
        if line in seen:
            raise FeatureError(f"features.list line {i}: {line} is listed twice")
        seen.add(line)
        out.append(line)
    return out


def is_junk(rel):
    parts = Path(rel).parts
    return (any(p in JUNK_DIRS for p in parts) or parts[-1] in JUNK_NAMES
            or parts[-1].endswith(JUNK_SUFFIXES))


def source_files(repo, name):
    """Feature-relative paths of the files git would commit in the feature, junk left out."""
    files = srcfiles.list_files(repo, [name])
    prefix = name + "/"
    return [f[len(prefix):] for f in files if f.startswith(prefix) and not is_junk(f)]


def hook_command_problems(feature_dir, settings):
    """Problems with hook commands (hooks.* only): each must name an existing hooks/<file>."""
    probs = []
    hooks = settings.get("hooks") if isinstance(settings, dict) else None
    if not isinstance(hooks, dict):
        return probs

    def commands(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k == "command" and isinstance(v, str):
                    yield v
                else:
                    yield from commands(v)
        elif isinstance(x, list):
            for v in x:
                yield from commands(v)

    for cmd in commands(hooks):
        files = _HOOK_FILE_RE.findall(cmd)
        if not files:
            probs.append(f"hook command names no hooks/<file>: {cmd}")
        for f in files:
            if not (Path(feature_dir) / "hooks" / f).is_file():
                probs.append(f"hook command names hooks/{f}, which the feature does not have")
    return probs


def hook_files_named(settings):
    """File names under hooks/ that the hook commands of a settings object name."""
    out = []
    hooks = settings.get("hooks") if isinstance(settings, dict) else None
    text = json.dumps(hooks) if isinstance(hooks, dict) else ""
    for f in _HOOK_FILE_RE.findall(text):
        if f not in out:
            out.append(f)
    return out
