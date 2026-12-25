git grep -Il "" -- compiler/src tools docs/ARCHITECTURE.md docs/CORE_LEVELS.md docs/CORE6_CORE7.md docs/ROADMAP.md \
  ':!compiler/src/00_state.core' \
  ':!compiler/src/10_emit_helpers.core' \
  ':!compiler/src/20_lexer.core' \
  ':!compiler/src/30_symbols_expr.core' \
  ':!compiler/src/31_diag.core' \
  ':!compiler/src/35_simd_kernels.core' \
  | xargs -I {} sh -c 'echo "=== {} ===" && cat "{}" && echo ""' > core_rest.txt

split -C 2M -d --additional-suffix=.txt core_rest.txt part_
ls -lh part_*.txt
