"""Every SKILL.md follows the Claude skill authoring rules."""
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
# The four sub-skills are siblings of this skill (skills/<name>/ in the repository).
SUBSKILLS = ("outlining-talks", "drawing-diagrams", "building-decks", "reviewing-slides")
SKILLS = [ROOT / "SKILL.md"] + [ROOT.parent / name / "SKILL.md" for name in SUBSKILLS]


@pytest.mark.parametrize("path", SKILLS, ids=lambda p: p.parent.name)
def test_frontmatter(path):
    text = path.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    assert m, "frontmatter missing"
    meta = yaml.safe_load(m.group(1))
    name, desc = meta["name"], meta["description"]
    assert re.fullmatch(r"[a-z0-9-]{1,64}", name)
    assert "anthropic" not in name and "claude" not in name
    assert name == path.parent.name
    assert name.split("-")[0].endswith("ing")
    assert desc and len(desc) <= 1024 and "<" not in desc
    assert "Use when" in desc or "Use whenever" in desc or "Use after" in desc or "Use at" in desc
    assert len(text.splitlines()) < 500
