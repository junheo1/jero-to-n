#!/usr/bin/env bash
# Render a pptx to PDF and per-slide PNGs for visual QA.
# Usage: render_deck.sh deck.pptx outdir [dpi] [first last]
# LibreOffice output is an approximation (install the deck's fonts); PowerPoint is the final check.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# settings: profile -> MAKING_SLIDES_* env -> ~/.config/making-slides -> PATH (slidekit/config.py)
BOOT=${MAKING_SLIDES_PYTHON:-python3}
cfg() { "$BOOT" "$HERE/scripts/cfg.py" "$1"; }
PY=$(cfg python)
SOFFICE=$(cfg tools.soffice)
PROFILE=$(cfg tools.lo_profile)
DECK=$(readlink -f "$1"); OUT=$2; DPI=${3:-110}; mkdir -p "$OUT"
STEM=$(basename "$DECK" .pptx)
# LibreOffice adds space between Hangul and Latin/digits (PowerPoint does not). Export through UNO with
# that auto-spacing turned off; fall back to a plain conversion if the UNO route fails.
LOPY="$(dirname "$SOFFICE")/python"
rm -f "$OUT/$STEM.pdf"
if [ -x "$LOPY" ]; then
  timeout 600 "$LOPY" "$HERE/scripts/lo_export_pdf.py" "$SOFFICE" file://"$PROFILE" "$DECK" "$(readlink -f "$OUT")/$STEM.pdf" >/dev/null 2>&1 \
    || echo "warn: UNO export failed; plain conversion (Hangul/Latin gaps are a render artefact)" >&2
fi
[ -f "$OUT/$STEM.pdf" ] || timeout 600 "$SOFFICE" -env:UserInstallation=file://"$PROFILE" --headless --convert-to pdf --outdir "$OUT" "$DECK" >/dev/null 2>&1
[ -f "$OUT/$STEM.pdf" ] || { echo "render failed: no $OUT/$STEM.pdf" >&2; exit 1; }
rm -f "$OUT"/slide-*.png
if [ $# -ge 5 ]; then pdftoppm -png -r "$DPI" -f "$4" -l "$5" "$OUT/$STEM.pdf" "$OUT/slide"
else pdftoppm -png -r "$DPI" "$OUT/$STEM.pdf" "$OUT/slide"; fi
ls -1 "$OUT"/slide-*.png
