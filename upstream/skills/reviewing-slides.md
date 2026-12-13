# skills/reviewing-slides
from: B
date: 2026-12-06
source: 9ba94b7
base: none
tree: 0e329372d23e9667609ab819f8aa1dab1ae62f71bd305c50abf57891383eea86
## Change
`<bundle>` (the making-slides folder) was `realpath <this dir>/../..`, right only while
this skill lived in `making-slides/skills/reviewing-slides/`. As a sibling of `making-slides` that is
the repository root. It is now `${CLAUDE_CONFIG_DIR:-~/.claude}/skills/making-slides`, the
installed parent skill.
## Check
With `making-slides` and this skill installed side by side in `~/.claude/skills/`:
`test -x ~/.claude/skills/making-slides/scripts/render_deck.sh`, and the skill's script
calls run from `<bundle>/scripts/`.
