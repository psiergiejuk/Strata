#!/usr/bin/env bash
set -euo pipefail

MODE="${1:-all}"
CHUNK_SIZE="${CHUNK_SIZE:-150K}"
OUT_DIR="${OUT_DIR:-pack}"

rm -rf "$OUT_DIR"
mkdir -p "$OUT_DIR"

EXCLUDES=(
  ':!bin/*'
  ':!build/*'
  ':!benchmarks/bin/*'
  ':!*__pycache__*'
  ':!*.pyc'
  ':!*.class'
  ':!*.png'
  ':!*.gif'
  ':!*.ico'
  ':!*.apk'
  ':!*.so'
  ':!pack_repo.sh'
  ':!core_rest.txt'
  ':!part_*.txt'
)

case "$MODE" in
  all)
    PATHS=(.)
    ;;
  compiler)
    PATHS=(compiler/src Makefile scripts/check_golden.sh)
    ;;
  core)
    PATHS=(compiler/src tools docs Makefile README.md AGENTS.md)
    ;;
  std)
    PATHS=(std)
    ;;
  bench)
    PATHS=(README.md benchmarks suite/performance suite/run_suite.py suite/reports/latest.json exp/core67)
    ;;
  *)
    echo "Użycie: $0 [all|compiler|core|std|bench]" >&2
    exit 1
    ;;
esac

BUNDLE="$OUT_DIR/bundle.txt"
FILELIST="$OUT_DIR/files.z"

git grep -Ilz "" -- "${PATHS[@]}" "${EXCLUDES[@]}" | LC_ALL=C sort -z > "$FILELIST"

COUNT=$(tr -cd '\0' < "$FILELIST" | wc -c)
if [ "$COUNT" -eq 0 ]; then
  echo "Brak plików tekstowych dla trybu: $MODE" >&2
  exit 1
fi

{
  echo "=== REPO MANIFEST (mode=$MODE, files=$COUNT) ==="
  tr '\0' '\n' < "$FILELIST"
  echo ""
  while IFS= read -r -d '' f; do
    echo "=== $f ==="
    cat "$f"
    printf '\n\n'
  done < "$FILELIST"
} > "$BUNDLE"

split -C "$CHUNK_SIZE" -d -a 2 --additional-suffix=.txt "$BUNDLE" "$OUT_DIR/part_"
rm -f "$BUNDLE" "$FILELIST"

echo "Spakowano $COUNT plików (tryb: $MODE, limit części: $CHUNK_SIZE) -> $OUT_DIR"
ls -lh "$OUT_DIR"/part_*.txt
