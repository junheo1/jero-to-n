"""The bundle is shared outside the company: no company words and no machine paths in any file.

The forbidden words are not kept in the bundle. They come from MAKING_SLIDES_FORBIDDEN_TERMS
(regexes separated by newlines or ';') or from forbidden-terms.txt in the user config folder
(MAKING_SLIDES_CONFIG_DIR, default ~/.config/making-slides/; one regex per line, # comments).
Without either, the word test is skipped.
"""
import os
import re
from pathlib import Path

import pytest

BUNDLE = Path(__file__).resolve().parent.parent
# The four sub-skills are siblings of this skill (skills/<name>/ in the repository) and are
# checked with it.
SUBSKILLS = ("outlining-talks", "drawing-diagrams", "building-decks", "reviewing-slides")
ROOTS = [BUNDLE] + [BUNDLE.parent / name for name in SUBSKILLS]
SKIP_DIRS = {".pytest_cache", "__pycache__", "out", ".git"}
TEXT = {".md", ".py", ".yaml", ".yml", ".sh", ".mjs", ".svg", ".txt", ".json"}
TERMS_FILE = "forbidden-terms.txt"
ABS_PATH = re.compile(r"(?<![\w.~$})])/(home|work|Users|mnt|opt|srv|usr|var|tmp)/")


def _files():
    for root in ROOTS:
        for p in root.rglob("*"):
            if p.is_file() and p.suffix in TEXT and not SKIP_DIRS & set(p.relative_to(root).parts):
                yield p


def forbidden_terms():
    """Return (terms, source); terms is empty when no list is configured."""
    env = os.environ.get("MAKING_SLIDES_FORBIDDEN_TERMS", "")
    if env.strip():
        lines, src = re.split(r"[;\n]", env), "MAKING_SLIDES_FORBIDDEN_TERMS"
    else:
        cdir = Path(os.environ.get("MAKING_SLIDES_CONFIG_DIR", "~/.config/making-slides")).expanduser()
        f = cdir / TERMS_FILE
        if not f.is_file():
            return [], f"no MAKING_SLIDES_FORBIDDEN_TERMS and no {f}"
        lines, src = f.read_text(encoding="utf-8").splitlines(), str(f)
    return [t.strip() for t in lines if t.strip() and not t.strip().startswith("#")], src


def test_no_company_terms():
    terms, src = forbidden_terms()
    if not terms:
        pytest.skip(f"forbidden word list not configured ({src})")
    COMPANY = re.compile("|".join(f"(?:{t})" for t in terms), re.I)
    hits = [f"{p.relative_to(BUNDLE.parent)}:{i}: {m.group(0)}" for p in _files()
            for i, line in enumerate(p.read_text(encoding="utf-8", errors="ignore").splitlines(), 1)
            for m in [COMPANY.search(line)] if m]
    assert not hits, "\n".join(hits)


def test_no_absolute_paths():
    hits = []
    for p in _files():
        for i, line in enumerate(p.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
            if line.startswith("#!"):
                continue
            m = ABS_PATH.search(line)
            if m:
                hits.append(f"{p.relative_to(BUNDLE.parent)}:{i}: {line.strip()[:80]}")
    assert not hits, "\n".join(hits)
