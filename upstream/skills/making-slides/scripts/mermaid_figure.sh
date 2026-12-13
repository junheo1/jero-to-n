#!/usr/bin/env bash
# Mermaid source -> PowerPoint-safe SVG + PNG.
# mmdc (plain <text> labels) -> inline computed CSS in Chrome -> normalize_svg.py (markers, font,
# baseline, palette). Usage: mermaid_figure.sh src/<id>.mmd out/ [--width-in 12] [normalize args…]
# The .mmd must set htmlLabels false at the top level and flowchart.curve linear (see SKILL.md).
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# settings: profile -> MAKING_SLIDES_* env -> ~/.config/making-slides -> PATH (slidekit/config.py)
BOOT=${MAKING_SLIDES_PYTHON:-python3}
cfg() { "$BOOT" "$HERE/scripts/cfg.py" "$1"; }
PY=$(cfg python)
SRC=$(readlink -f "$1"); OUT=$2; shift 2
mkdir -p "$OUT"; STEM=$(basename "$SRC" .mmd)
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
PUPPETEER_CACHE_DIR=$(cfg tools.puppeteer_cache) "$(cfg tools.mmdc)" -i "$SRC" -o "$TMP/$STEM.raw.svg" -b transparent >/dev/null
if grep -q foreignObject "$TMP/$STEM.raw.svg"; then
  echo "foreignObject labels: set %%{init: {\"htmlLabels\": false}}%% in $SRC" >&2; exit 1
fi
"$HERE/scripts/foreign_svg.sh" "$TMP/$STEM.raw.svg" "$OUT" "$@"
