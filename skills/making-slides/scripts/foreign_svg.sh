#!/usr/bin/env bash
# Any SVG (CSS classes, complex selectors, markers) -> PowerPoint-safe SVG + PNG.
# Chrome inlines the computed CSS (inline_svg_styles.mjs), then normalize_svg.py fixes markers,
# font, baseline and palette. Usage: foreign_svg.sh in.svg out/ [normalize_svg args…]
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# settings: profile -> MAKING_SLIDES_* env -> ~/.config/making-slides -> PATH (slidekit/config.py)
BOOT=${MAKING_SLIDES_PYTHON:-python3}
cfg() { "$BOOT" "$HERE/scripts/cfg.py" "$1"; }
PY=$(cfg python)
SRC=$(readlink -f "$1"); OUT=$2; shift 2
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
STEM=$(basename "$SRC" .svg); STEM=${STEM%.raw}
NODE_PATH="$(dirname "$(cfg tools.mmdc)")/.." node "$HERE/scripts/inline_svg_styles.mjs" "$(cfg tools.chrome)" "$SRC" "$TMP/$STEM.svg"
mkdir -p "$OUT"
"$PY" "$HERE/scripts/normalize_svg.py" "$TMP/$STEM.svg" "$OUT" "$@"
