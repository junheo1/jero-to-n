# skills/drawing-diagrams
from: B
date: 2026-12-06
source: 9ba94b7
base: none
tree: 865800a0bf4976051357400b6e049ea23fd2a9ad192915634b5c984c4db69853
## Change
`<bundle>` (the making-slides folder) was `realpath <this dir>/../..`, right only while
this skill lived in `making-slides/skills/drawing-diagrams/`. As a sibling of `making-slides` that is
the repository root. It is now `${CLAUDE_CONFIG_DIR:-~/.claude}/skills/making-slides`, the
installed parent skill.
## Check
With `making-slides` and this skill installed side by side in `~/.claude/skills/`:
`test -x ~/.claude/skills/making-slides/scripts/render_deck.sh`, and the skill's script
calls run from `<bundle>/scripts/`.
