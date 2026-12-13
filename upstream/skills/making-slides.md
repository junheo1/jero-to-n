# skills/making-slides
from: B
date: 2026-12-06
source: 9ba94b7
base: none
tree: f5eb892f42280238aa621295ee5f4992c59b88400f6916d86cc8107721c193c3
## Change
Stale paths after the sub-skills became siblings of `making-slides`: `scripts/build_deck.py`
and `scripts/make_sample_profile.py` (docstrings) and `slidekit/config.py` (a help text)
named `skills/building-decks/...`; they now name the building-decks skill.
`tests/test_skill_meta.py` and `tests/test_portable.py` looked for the sub-skills in
`skills/*/`; they now check the four sibling folders (`../outlining-talks`, ...), so the
sub-skills keep their frontmatter, forbidden-word and absolute-path checks. `README.md`
explains the `<bundle>` path of the sub-skills. Skill text otherwise unchanged; the
description that fails `test_frontmatter[making-slides]` ("Use to") is left as it is.
## Check
`<python> -m pytest -q tests` in the skill folder with the four sub-skills beside it: all
pass except `test_frontmatter[making-slides]` (pre-existing); `-v` shows
`test_frontmatter[building-decks]` and the other three sub-skills.
