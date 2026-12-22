#!/usr/bin/env bash
# render_deck.sh <deck.pptx> <outdir> [dpi]
# Uses a headless LibreOffice/soffice renderer and pdftoppm when available.
set -euo pipefail
deck="${1:?deck path required}"
outdir="${2:?output dir required}"
dpi="${3:-150}"
mkdir -p "$outdir"
bin=""
for candidate in soffice libreoffice; do
  if command -v "$candidate" >/dev/null 2>&1; then
    bin="$candidate"
    break
  fi
done
if [ -z "$bin" ]; then
  echo "no LibreOffice/soffice renderer found; use the environment office renderer" >&2
  exit 2
fi
profile="$(mktemp -d)"
trap 'rm -rf "$profile"' EXIT
"$bin" "-env:UserInstallation=file://$profile" --headless --norestore --convert-to pdf --outdir "$outdir" "$deck"
pdf="$outdir/$(basename "${deck%.*}").pdf"
if [ ! -s "$pdf" ]; then
  echo "PDF not written: $pdf" >&2
  exit 3
fi
if command -v pdftoppm >/dev/null 2>&1; then
  pdftoppm -png -r "$dpi" "$pdf" "$outdir/page"
else
  echo "pdftoppm not found; PDF only" >&2
fi
echo "rendered $pdf"
