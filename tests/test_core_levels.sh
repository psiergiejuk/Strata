#!/bin/sh
# Comprehensive zero-Python E2E, contract, 8x8 matrix, onion_app, and mutation test suite
# for STRATA Core 0..7 layers.
set -eu

ROOT="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
cd "$ROOT"

STRATA="$ROOT/build/strata"
STRATAC="$ROOT/build/stratac"
CL="$ROOT/build/strata-core-level"
MUT="$ROOT/build/strata-mutate"

PASS=0
FAIL=0
ok() { PASS=$((PASS + 1)); }
bad() {
    printf 'FAIL: %s\n' "$1" >&2
    FAIL=$((FAIL + 1))
}

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

echo "=== [1/10] Binary safety (zero-libc, strict W^X) & rule mirror drift check ==="
PH="$(readelf -lW "$CL")"
if printf '%s\n' "$PH" | grep -qE '^[[:space:]]*(INTERP|DYNAMIC)[[:space:]]'; then
    bad "strata-core-level has PT_INTERP/PT_DYNAMIC"
else
    ok
fi
if printf '%s\n' "$PH" | grep -qE '^[[:space:]]*LOAD[[:space:]].*[[:space:]]RWE[[:space:]]'; then
    bad "strata-core-level violates W^X"
else
    ok
fi
awk '/^@mutate\(100\)/{p=1; next} p{sub(/^pub fn /, "fn "); print} /^}$/{if(p){print "---"; p=0}}' tools/strata_core_level_rules.core > "$TMP/r_src.txt"
awk '/^@mutate\(100\)/{p=1; next} p{print} /^}$/{if(p){print "---"; p=0}}' tests/core_levels_mutate.core > "$TMP/r_tst.txt"
if diff -u "$TMP/r_src.txt" "$TMP/r_tst.txt" >/dev/null; then
    echo "  [OK] 23 rule functions mirror 1:1 (0 drift lines)"
    ok
else
    diff -u "$TMP/r_src.txt" "$TMP/r_tst.txt" >&2 || true
    bad "drift between tools/strata_core_level_rules.core and tests/core_levels_mutate.core"
fi

echo "=== [2/10] Unit tests + native mutation testing (strata-mutate, 100 mutants) ==="
"$STRATA" test tests/core_levels_mutate.core >/dev/null && ok || bad "core_levels_mutate unit tests failed"
MUT_OUT="$("$MUT" "$STRATAC" --max-mutants 256 --min-score 95 tests/core_levels_mutate.core 2>&1)" || {
    printf '%s\n' "$MUT_OUT" >&2
    bad "strata-mutate below 95% threshold"
}
printf '%s\n' "$MUT_OUT" | grep -q "Mutants tested: 100" && ok || bad "unexpected mutant count: $MUT_OUT"
printf '%s\n' "$MUT_OUT" | grep -q "Killed: 96" && ok || bad "unexpected killed count: $MUT_OUT"
echo "  [OK] $(printf '%s\n' "$MUT_OUT" | grep 'Mutants tested:')"
echo "  [OK] $(printf '%s\n' "$MUT_OUT" | grep 'Mutation Score:')"

echo "=== [3/10] All 25 runnable single-file examples (examples/levels/core0..core7) ==="
EX_CNT=0
for f in examples/levels/core*.core; do
    EX_CNT=$((EX_CNT + 1))
    bname="$(basename "$f")"
    lvl="$(printf '%s' "$bname" | sed 's/^core\([0-7]\)_.*/\1/')"
    if "$STRATA" run "$f" >/dev/null 2>&1; then ok; else bad "strata run failed on $f"; fi
    OUT="$("$CL" --check-imports -I "$ROOT" "$f" 2>&1)" || { bad "classifier failed on $f: $OUT"; continue; }
    printf '%s\n' "$OUT" | grep -q "effective=Core $lvl " && ok || bad "wrong effective core on $f: $OUT"
done
[ "$EX_CNT" -eq 25 ] && ok || bad "expected 25 single-file examples, got $EX_CNT"
echo "  [OK] $EX_CNT/$EX_CNT examples compile, run (exit 0), and classify exact Core 0..7"

echo "=== [4/10] Multi-file onion_app (Core 7 -> 6 -> 5 -> 4 -> 3 -> 2) ==="
if "$STRATA" build -I "$ROOT" -I "$ROOT/examples/levels/onion_app" "$ROOT/examples/levels/onion_app/app_main.core" -o "$TMP/onion_app_bin" >/dev/null 2>&1; then
    ok
    if "$TMP/onion_app_bin" | grep -q "onion_app_result=36 deinits=2"; then ok; else bad "onion_app output mismatch"; fi
else
    bad "onion_app failed to build"
fi
for pair in \
    "low_math.core:2" \
    "checked_guard.core:3" \
    "arena_store.core:4" \
    "scope_report.core:5" \
    "oop_shape.core:6" \
    "app_main.core:7"; do
    fn="${pair%%:*}"
    lvl="${pair##*:}"
    OUT="$("$CL" --check-imports -I "$ROOT" -I "$ROOT/examples/levels/onion_app" "examples/levels/onion_app/$fn" 2>&1)" || { bad "onion_app/$fn failed: $OUT"; continue; }
    printf '%s\n' "$OUT" | grep -q "effective=Core $lvl " && ok || bad "onion_app/$fn wrong core: $OUT"
done
# Break middle link: copy onion_app and make Core 4 import a Core 6 file -> must emit E6010
cp -r examples/levels/onion_app "$TMP/onion_bad"
printf '@core(6)\nclass Illegal { x: i64 }\n' > "$TMP/onion_bad/high6.core"
printf '@core(4)\nimport high6\n' > "$TMP/onion_bad/arena_store.core"
set +e
OB_OUT="$("$CL" --check-imports -I "$ROOT" -I "$TMP/onion_bad" "$TMP/onion_bad/arena_store.core" 2>&1)"
OB_RC=$?
set -e
if [ "$OB_RC" -eq 1 ] && printf '%s\n' "$OB_OUT" | grep -q '\[E6010\]'; then ok; else bad "broken middle onion link expected E6010, got rc=$OB_RC: $OB_OUT"; fi
echo "  [OK] onion_app builds, runs (36, deinits=2), classifies 6/6, catches broken middle link [E6010]"

echo "=== [5/10] Audit std/*.core (zero false Core 6/7, E6010, or E6900 hits) ==="
STD_FP=0
STD_CNT=0
for f in std/*.core; do
    STD_CNT=$((STD_CNT + 1))
    set +e
    OUT="$("$CL" --check-imports "$f" 2>&1)"
    RC=$?
    set -e
    if [ "$RC" -ne 0 ] || printf '%s\n' "$OUT" | grep -qE "Core [67]|E6010|E6900"; then
        printf '  std audit fail (rc=%s): %s\n' "$RC" "$OUT" >&2
        STD_FP=$((STD_FP + 1))
    fi
done
if [ "$STD_FP" -eq 0 ]; then
    echo "  [OK] $STD_CNT/$STD_CNT std/*.core modules free of false Core 6/7, E6010, and E6900 hits"
    ok
else
    bad "$STD_FP std/*.core audit failures"
fi

expect_ok() {
    name="$1"; shift
    if out="$("$CL" "$@" 2>&1)"; then ok; else bad "$name expected OK, got: $out"; fi
}
expect_lvl() {
    name="$1"; lvl="$2"; shift 2
    if out="$("$CL" "$@" 2>&1)"; then
        if printf '%s\n' "$out" | grep -q "effective=Core $lvl "; then ok; else bad "$name expected Core $lvl, got: $out"; fi
    else
        bad "$name expected OK (Core $lvl), got: $out"
    fi
}
expect_err() {
    name="$1"; code="$2"; shift 2
    set +e
    out="$("$CL" "$@" 2>&1)"
    rc=$?
    set -e
    if [ "$rc" -ne 1 ]; then
        bad "$name expected exit 1, got rc=$rc ($out)"
    elif printf '%s\n' "$out" | grep -q "\[$code\]"; then
        ok
    else
        bad "$name expected [$code], got: $out"
    fi
}
expect_usage() {
    name="$1"; shift
    set +e
    "$CL" "$@" >/dev/null 2>&1
    rc=$?
    set -e
    if [ "$rc" -eq 2 ]; then ok; else bad "$name expected exit 2, got rc=$rc"; fi
}

echo "=== [6/10] Full 8x8 cap x feature matrix (64 combinations) ==="
printf 'exit(0)\n' > "$TMP/feat0.core"
printf 'core1 fn f() { ret }\n' > "$TMP/feat1.core"
printf 'fn add(a: i64, b: i64) -> i64 { return a + b }\n' > "$TMP/feat2.core"
printf '@pure\nfn f() -> i64 { return 1 }\n' > "$TMP/feat3.core"
printf 'import std.arena\n' > "$TMP/feat4.core"
printf 'scope a { x = 1 }\n' > "$TMP/feat5.core"
printf 'class Shape { x: i64 }\n' > "$TMP/feat6.core"
printf 'weak parent = 0\n' > "$TMP/feat7.core"
for cap in 0 1 2 3 4 5 6 7; do
    for feat in 0 1 2 3 4 5 6 7; do
        if [ "$feat" -le "$cap" ]; then
            expect_ok "m_${cap}_${feat}" --no-toml --max-core="$cap" "$TMP/feat${feat}.core"
        else
            expect_err "m_${cap}_${feat}" "E600${feat}" --no-toml --max-core="$cap" "$TMP/feat${feat}.core"
        fi
    done
done
echo "  [OK] 64/64 (cap 0..7 x feature 0..7) combinations verified"

echo "=== [7/10] Edge cases, TOML matrix, false positives, onion, JSON & CLI exit codes ==="
# False-positive immunity (comments, strings, escaped quotes, char literals, ident prefixes, val=, p.sum())
cat << 'EOF' > "$TMP/fp_comments.core"
# class Foo; weak x; scope a {}; try { catch extends eval("x")
// core7_mem.rc_alloc(1); arena.alloc_local(a, 8); xs.filter(f).sum()
//! dyn Shape; @shared; @core(7)
/// deinit; interface Bar; borrow y; @core(6)
fn plain(x: i64) -> i64 { return x + 1 }
EOF
cat << 'EOF' > "$TMP/fp_strings.core"
fn msg() -> []u8 {
    s1 = "class Foo weak scope try { catch extends eval(\"dyn\")"
    s2 = "core7_mem rc_alloc cow_new @shared borrow ?. ?? @core(7)"
    return s1
}
EOF
cat << 'EOF' > "$TMP/fp_chars.core"
fn ch_ok(x: i64) -> i64 {
    c1 = '#'
    c2 = '{'
    c3 = '?'
    return x + c1 + c2 + c3
}
EOF
cat << 'EOF' > "$TMP/fp_idents.core"
fn ok_names(x: i64) -> i64 {
    classic_mode = 1
    dynamic_sz = 2
    weak_flag = 3
    borrow_count = 4
    val = classic_mode + dynamic_sz + weak_flag + borrow_count
    total = p.sum(x)
    return val + total
}
EOF
# Single `?` inside fn body is NOT top-level Core 5; pub fn Type.method IS Core 5; with mock IS Core 3
printf 'fn inside_q() -> i64 {\n    x = load()?\n    return x\n}\n' > "$TMP/in_fn_q.core"
printf 'pub fn Point.scale(self: Point) -> Point { return self }\n' > "$TMP/pub_ufcs.core"
printf 'fn t() {\n    with mock {\n        x = 1\n    }\n}\n' > "$TMP/with_mock.core"
printf 'fn t() {\n    with f {\n        x = 1\n    }\n}\n' > "$TMP/with_res.core"
printf '@core( 5 )\nfor i in 0..3 { x = i }\n' > "$TMP/spaced_attr.core"
printf 'for i in 0..3 { x = i }\n' > "$TMP/forin_only.core"
printf '@core(4)\n@core(4)\nimport std.arena\n' > "$TMP/dup_ok.core"
printf 'fn no_call_ufcs() { x = a.b }\n' > "$TMP/not_ufcs.core"
printf 'soa class Particles { x: i64 }\n' > "$TMP/c6_soa.core"
printf 'value class Pt { x: i64 }\n' > "$TMP/c6_valc.core"
printf 'interface Drawable { }\n' > "$TMP/c6_iface.core"
printf 'fn deinit(self: S) { }\n' > "$TMP/c6_deinit.core"
printf 'pub(get) x = 1\n' > "$TMP/c6_pubget.core"
printf '@derive(Eq)\nstruct S { x: i64 }\n' > "$TMP/c6_derive.core"
printf 'y = a?.b\n' > "$TMP/c6_optchain.core"
printf 'y = a ?? b\n' > "$TMP/c6_coal.core"
printf 'fn draw(s: dyn Shape) { }\n' > "$TMP/c6_dyn.core"
printf 'p = arena.alloc_local(a, 16)\n' > "$TMP/c6_local.core"
printf '@cyclic\nfn mk() { }\n' > "$TMP/c7_cyclic.core"
printf '@no_rc\nfn hot() { }\n' > "$TMP/c7_norc.core"
printf '@no_heap\nfn rt() { }\n' > "$TMP/c7_noheap.core"
printf 'x = xs.map(f)\n' > "$TMP/c7_map.core"
printf 'x = xs.reduce(f)\n' > "$TMP/c7_red.core"
printf 'x = xs.filter(p)\n' > "$TMP/c7_flt.core"
printf 'h = sso_hash_two_words(1, 2, 3)\n' > "$TMP/c7_sso.core"
printf 'p = rc_reuse_or_alloc(pool, 8)\n' > "$TMP/c7_reuse.core"
printf 'v = cow_new(pool, 64)\n' > "$TMP/c7_cow.core"
printf '@shared\nfn sync() { }\n' > "$TMP/c7_shared.core"
printf 'fn f(x: borrow Buf) { }\n' > "$TMP/c7_borrow.core"

expect_lvl "fp_comments" 2 --no-toml "$TMP/fp_comments.core"
expect_lvl "fp_strings" 2 --no-toml "$TMP/fp_strings.core"
expect_lvl "fp_chars" 2 --no-toml "$TMP/fp_chars.core"
expect_lvl "fp_idents" 2 --no-toml "$TMP/fp_idents.core"
expect_lvl "in_fn_q" 2 --no-toml "$TMP/in_fn_q.core"
expect_lvl "pub_ufcs" 5 --no-toml "$TMP/pub_ufcs.core"
expect_lvl "with_mock" 3 --no-toml "$TMP/with_mock.core"
expect_lvl "with_res" 6 --no-toml "$TMP/with_res.core"
expect_ok "spaced_attr" --no-toml "$TMP/spaced_attr.core"
expect_ok "dup_ok" --no-toml "$TMP/dup_ok.core"
expect_lvl "not_ufcs" 2 --no-toml "$TMP/not_ufcs.core"
expect_lvl "c6_soa" 6 --no-toml "$TMP/c6_soa.core"
expect_lvl "c6_valc" 6 --no-toml "$TMP/c6_valc.core"
expect_lvl "c6_iface" 6 --no-toml "$TMP/c6_iface.core"
expect_lvl "c6_deinit" 6 --no-toml "$TMP/c6_deinit.core"
expect_lvl "c6_pubget" 6 --no-toml "$TMP/c6_pubget.core"
expect_lvl "c6_derive" 6 --no-toml "$TMP/c6_derive.core"
expect_lvl "c6_optchain" 6 --no-toml "$TMP/c6_optchain.core"
expect_lvl "c6_coal" 6 --no-toml "$TMP/c6_coal.core"
expect_lvl "c6_dyn" 6 --no-toml "$TMP/c6_dyn.core"
expect_lvl "c6_local" 6 --no-toml "$TMP/c6_local.core"
expect_lvl "c7_cyclic" 7 --no-toml "$TMP/c7_cyclic.core"
expect_lvl "c7_norc" 7 --no-toml "$TMP/c7_norc.core"
expect_lvl "c7_noheap" 7 --no-toml "$TMP/c7_noheap.core"
expect_lvl "c7_map" 7 --no-toml "$TMP/c7_map.core"
expect_lvl "c7_red" 7 --no-toml "$TMP/c7_red.core"
expect_lvl "c7_flt" 7 --no-toml "$TMP/c7_flt.core"
expect_lvl "c7_sso" 7 --no-toml "$TMP/c7_sso.core"
expect_lvl "c7_reuse" 7 --no-toml "$TMP/c7_reuse.core"
expect_lvl "c7_cow" 7 --no-toml "$TMP/c7_cow.core"
expect_lvl "c7_shared" 7 --no-toml "$TMP/c7_shared.core"
expect_lvl "c7_borrow" 7 --no-toml "$TMP/c7_borrow.core"

# Malformed & conflicting @core(N) -> E6000
printf '@core(8)\nexit(0)\n' > "$TMP/bad8.core"
printf '@core(-1)\nexit(0)\n' > "$TMP/badneg.core"
printf '@core(abc)\nexit(0)\n' > "$TMP/badalpha.core"
printf '@core()\nexit(0)\n' > "$TMP/badempty.core"
printf '@core(4)\n@core(5)\nexit(0)\n' > "$TMP/dup_conflict.core"
expect_err "bad8" E6000 --no-toml "$TMP/bad8.core"
expect_err "badneg" E6000 --no-toml "$TMP/badneg.core"
expect_err "badalpha" E6000 --no-toml "$TMP/badalpha.core"
expect_err "badempty" E6000 --no-toml "$TMP/badempty.core"
expect_err "dup_conflict" E6000 --no-toml "$TMP/dup_conflict.core"

# Non-goals E6900
printf 'try { x = 1 } catch e { }\n' > "$TMP/ng_try.core"
printf 'class B extends A { }\n' > "$TMP/ng_ext.core"
printf 'r = eval("1+1")\n' > "$TMP/ng_eval.core"
expect_err "ng_try" E6900 --no-toml "$TMP/ng_try.core"
expect_err "ng_ext" E6900 --no-toml "$TMP/ng_ext.core"
expect_err "ng_eval" E6900 --no-toml "$TMP/ng_eval.core"

# Specific Core 5 UFCS + top-level ? violation inside @core(4)
printf '@core(4)\nfn Point.move(self: Point) -> Point { return self }\n' > "$TMP/v5_ufcs.core"
printf '@core(4)\nx = load()?\n' > "$TMP/v5_topq.core"
printf '@core(5)\nval x = 42\n' > "$TMP/v6_val.core"
expect_err "v5_ufcs" E6005 --no-toml "$TMP/v5_ufcs.core"
expect_err "v5_topq" E6005 --no-toml "$TMP/v5_topq.core"
expect_err "v6_val" E6006 --no-toml "$TMP/v6_val.core"

# TOML matrix: [project], [build], ignored [dependencies], ignored comment, 3-way conflict
mkdir -p "$TMP/tbld" "$TMP/tdep" "$TMP/tconf"
printf '[build]\ncore = 4\n' > "$TMP/tbld/strata.toml"
printf 'scope a { x = 1 }\n' > "$TMP/tbld/bad5.core"
expect_err "toml_build_cap" E6005 "$TMP/tbld/bad5.core"

printf '[project]\n# core = 0\nname = "x"\n[dependencies]\ncore = 2\n' > "$TMP/tdep/strata.toml"
printf 'class Ok6 { x: i64 }\n' > "$TMP/tdep/ok6.core"
expect_ok "toml_ignore_dep_and_comment" "$TMP/tdep/ok6.core"

printf '[project]\ncore = 4\n' > "$TMP/tconf/strata.toml"
printf '@core(6)\nclass C { x: i64 }\n' > "$TMP/tconf/c6.core"
printf '@core(3)\n@pure\nfn p() -> i64 { return 1 }\n' > "$TMP/tconf/ok3.core"
expect_ok "toml_stricter_file" --max-core=7 "$TMP/tconf/ok3.core"
expect_ok "no_toml_bypass" --no-toml "$TMP/tconf/c6.core"
set +e
C3_OUT="$("$CL" --max-core=3 --json "$TMP/tconf/c6.core" 2>&1)"
C3_RC=$?
set -e
[ "$C3_RC" -eq 1 ] && ok || bad "3-way conflict exit 1 expected, got $C3_RC"
printf '%s\n' "$C3_OUT" | grep -q '"ok":false' && ok || bad "3-way json missing ok:false"
printf '%s\n' "$C3_OUT" | grep -q '"code":"E6006"' && ok || bad "3-way json missing E6006"
printf '%s\n' "$C3_OUT" | grep -q '"code":"E6000"' && ok || bad "3-way json missing E6000"
printf '%s\n' "$C3_OUT" | grep -q '"effective_cap":3' && ok || bad "3-way json wrong effective_cap"

# Onion import where dep body is Core 2 but dep header declares @core(6) -> E6010 for @core(4) caller
mkdir -p "$TMP/onion"
printf '@core(2)\nfn base() -> i64 { return 1 }\n' > "$TMP/onion/m2.core"
printf '@core(6)\nfn tiny() -> i64 { return 1 }\n' > "$TMP/onion/declared6.core"
printf '@core(4)\nimport declared6\n' > "$TMP/onion/c4_imp_d6.core"
printf '@core(4)\nimport m2\n' > "$TMP/onion/c4_imp_m2.core"
expect_err "onion_declared_cap" E6010 --check-imports -I "$TMP/onion" --no-toml "$TMP/onion/c4_imp_d6.core"
expect_ok "onion_down_m2" --check-imports -I "$TMP/onion" --no-toml "$TMP/onion/c4_imp_m2.core"

# JSON schema + explain-core + CLI usage exit 2
JSON_OUT="$("$CL" --json --max-core=6 "$TMP/feat5.core")"
printf '%s\n' "$JSON_OUT" | grep -q '"schema_version":"1.0"' && ok || bad "json schema_version"
printf '%s\n' "$JSON_OUT" | grep -q '"effective_core":5' && ok || bad "json effective_core"
printf '%s\n' "$JSON_OUT" | grep -q '"command":"core-level"' && ok || bad "json command"
"$CL" --explain-core "$TMP/feat6.core" | grep -q "Core 6" && ok || bad "explain-core"
expect_usage "usage_no_args"
expect_usage "usage_missing_file" "$TMP/does_not_exist.core"
expect_usage "usage_bad_max_9" --max-core=9 "$TMP/feat0.core"
expect_usage "usage_bad_max_abc" --max-core=abc "$TMP/feat0.core"
expect_usage "usage_bad_max_12" --max-core=12 "$TMP/feat0.core"
expect_usage "usage_unknown_flag" --bogus "$TMP/feat0.core"
expect_usage "usage_dangling_I" -I
echo "  [OK] Edge-case, TOML, onion, JSON & CLI matrix passed"

echo "=== [8/10] Deep-review regressions (adversarial probes + exp/core67 safety) ==="
# A1: Transitive onion violation C4 -> C2 -> C6 (must emit E6010 and keep caller effective=Core 0)
mkdir -p "$TMP/rev_tr"
printf '@core(6)\nclass Secret { x: i64 }\n' > "$TMP/rev_tr/c6.core"
printf 'import c6\nfn mid() -> i64 { return 1 }\n' > "$TMP/rev_tr/mid.core"
printf '@core(4)\nimport mid\n' > "$TMP/rev_tr/top4.core"
set +e
TR_OUT="$("$CL" --check-imports -I "$TMP/rev_tr" --no-toml "$TMP/rev_tr/top4.core" 2>&1)"
TR_RC=$?
set -e
[ "$TR_RC" -eq 1 ] && ok || bad "rev A1 transitive rc=$TR_RC"
printf '%s\n' "$TR_OUT" | grep -q 'effective=Core 0 (raw)' && ok || bad "rev A1 dep_line_buf clobbered caller"
printf '%s\n' "$TR_OUT" | grep -q 'E6010' && ok || bad "rev A1 missing E6010"

# A2: >256 features before Core 7 `weak` line must NOT silently pass
{
    echo "@core(2)"
    ri=0
    while [ "$ri" -lt 265 ]; do echo "fn f${ri}() -> i64 { return 0 }"; ri=$((ri + 1)); done
    echo "weak leak = 0"
} > "$TMP/rev_ovf.core"
expect_err "rev_A2_feat_overflow" E6007 --no-toml "$TMP/rev_ovf.core"

# A3a..d: try{ without space, fn + eval("1"), trailing tokens after @core(N)
printf 'try{ x = 1 }\n' > "$TMP/rev_try_ns.core"
printf 'fn bad() -> i64 { return eval("1") }\n' > "$TMP/rev_fn_eval.core"
printf '@core(2)\nfn eval(x: i64) -> i64 { return x + 1 }\n' > "$TMP/rev_eval_def.core"
printf '@core(4) class Leak { x: i64 }\n' > "$TMP/rev_cap_cls.core"
printf '@core(4) garbage\n' > "$TMP/rev_cap_garb.core"
expect_err "rev_A3a_try_nospace" E6900 --no-toml "$TMP/rev_try_ns.core"
expect_err "rev_A3b_fn_eval" E6900 --no-toml "$TMP/rev_fn_eval.core"
expect_ok "rev_A3b_eval_def_ok" --no-toml "$TMP/rev_eval_def.core"
expect_err "rev_A3c_cap_cls" E6000 --no-toml "$TMP/rev_cap_cls.core"
expect_err "rev_A3d_cap_garb" E6000 --no-toml "$TMP/rev_cap_garb.core"

# A4a..b: semicolon bypasses
printf '@core(4)\nx = 1; scope a { y = 2 }\n' > "$TMP/rev_semi_s.core"
printf '@core(5)\nx = 1; with f { y = 2 }\n' > "$TMP/rev_semi_w.core"
expect_err "rev_A4a_semi_scope" E6005 --no-toml "$TMP/rev_semi_s.core"
expect_err "rev_A4b_semi_with" E6006 --no-toml "$TMP/rev_semi_w.core"

# A5: single-quote '"' inside dependency file must not hide class
mkdir -p "$TMP/rev_cq"
printf "c = '\"'; class Hidden { x: i64 }\n" > "$TMP/rev_cq/dep_q.core"
printf '@core(4)\nimport dep_q\n' > "$TMP/rev_cq/call_q.core"
expect_err "rev_A5_dep_char_quote" E6010 --check-imports -I "$TMP/rev_cq" --no-toml "$TMP/rev_cq/call_q.core"

# A6a..c & A7: TOML strict validation, minimum across sections, no cwd leak
mkdir -p "$TMP/rev_t12" "$TMP/rev_t9" "$TMP/rev_td" "$TMP/rev_cwd"
printf '[project]\ncore = 12\n' > "$TMP/rev_t12/strata.toml"; printf 'exit(0)\n' > "$TMP/rev_t12/a.core"
printf '[project]\ncore = 9\n' > "$TMP/rev_t9/strata.toml"; printf 'exit(0)\n' > "$TMP/rev_t9/a.core"
printf '[project]\ncore = 7\n[build]\ncore = 3\n' > "$TMP/rev_td/strata.toml"; printf 'import std.arena\n' > "$TMP/rev_td/a.core"
printf '[project]\ncore = 1\n' > "$TMP/rev_cwd/strata.toml"; printf 'fn ok() -> i64 { return 1 }\n' > "$TMP/rev_alone.core"
expect_err "rev_A6a_toml_12" E6000 "$TMP/rev_t12/a.core"
expect_err "rev_A6b_toml_9" E6000 "$TMP/rev_t9/a.core"
expect_err "rev_A6c_toml_dual_min" E6004 "$TMP/rev_td/a.core"
(cd "$TMP/rev_cwd" && "$CL" "$TMP/rev_alone.core" >/dev/null 2>&1) && ok || bad "rev_A7_cwd_toml_leaked"

# A8: multiple positional files rejected (exit 2)
expect_usage "rev_A8_multi_pos" --no-toml --max-core=2 "$TMP/feat6.core" "$TMP/feat0.core"

# A9d: streaming JSON > 16 KiB never truncates
{
    echo "@core(0)"
    ri=0
    while [ "$ri" -lt 260 ]; do echo "scope s${ri} { x = 1 }"; ri=$((ri + 1)); done
} > "$TMP/rev_big_json_filename_exceeding_sixteen_kib_buffer.core"
set +e
BIGJ="$("$CL" --no-toml --json "$TMP/rev_big_json_filename_exceeding_sixteen_kib_buffer.core" 2>/dev/null)"
set -e
BIGJ_LEN="$(printf '%s' "$BIGJ" | wc -c)"
[ "$BIGJ_LEN" -gt 20000 ] && ok || bad "rev_A9d_json_len=$BIGJ_LEN"
printf '%s' "$BIGJ" | grep -q '"violation_count":256' && ok || bad "rev_A9d_json_viol_cnt"
printf '%s' "$BIGJ" | grep -q '\]}$' && ok || bad "rev_A9d_json_truncated_tail"

# A10 & A13 & A15: oversized main file, >4096 B line, oversized dep file
{
    ri=0
    while [ "$ri" -lt 7000 ]; do echo "# padding comment line number ${ri} xxxxxxxxxxxxxxx"; ri=$((ri + 1)); done
    echo "weak hidden_at_end = 0"
} > "$TMP/rev_huge.core"
expect_err "rev_A10_huge_file" E6000 --no-toml --max-core=2 "$TMP/rev_huge.core"

printf 'x = 1; %4150sweak z = 0\n' " " > "$TMP/rev_long_line.core"
expect_err "rev_A13_long_line_weak" E6007 --no-toml --max-core=2 "$TMP/rev_long_line.core"

mkdir -p "$TMP/rev_bdep"
{
    ri=0
    while [ "$ri" -lt 2000 ]; do echo "# dep pad ${ri} xxxxxxxxxxxxxxxxxxxxxxxxx"; ri=$((ri + 1)); done
    echo "weak hidden_dep = 0"
} > "$TMP/rev_bdep/big_dep.core"
printf '@core(4)\nimport big_dep\n' > "$TMP/rev_bdep/use_big_dep.core"
expect_err "rev_A15_big_dep_trunc" E6000 --check-imports -I "$TMP/rev_bdep" --no-toml "$TMP/rev_bdep/use_big_dep.core"

# A12, A14, A16, A17
printf '@core(2)\nfn demo() -> i64 {\n    list = 10\n    dict = 20\n    with = 30\n    return list + dict + with\n}\n' > "$TMP/rev_vars.core"
expect_ok "rev_A12_vars_list_dict_with" --no-toml "$TMP/rev_vars.core"

mkdir -p "$TMP/rev_cyc"
printf '@core(4)\nimport cyc_b\nfn a() -> i64 { return 1 }\n' > "$TMP/rev_cyc/cyc_a.core"
printf 'import cyc_a\nfn b() -> i64 { return 2 }\n' > "$TMP/rev_cyc/cyc_b.core"
expect_ok "rev_A14_cyclic_ok" --check-imports -I "$TMP/rev_cyc" --no-toml "$TMP/rev_cyc/cyc_a.core"
expect_lvl "rev_A16_hello_core2" 2 examples/hello.core
expect_usage "rev_A17_mfoo_unknown" --mfoo examples/hello.core

# A18: exp/core67 runtime safety guards
cat << 'EOF' > "$TMP/rev_c67_safe.core"
import exp.core67.core6_oop
import exp.core67.core7_mem
import exp.core67.core7_extras
import std.arena

ar = arena.new(4096)
cnt = arena.alloc(ar, 16)
_ = __mem_st64(cnt, 0)
bad1 = core7_mem.pool_new(0, 32)
bad2 = core7_mem.pool_new(4, -8)
bad3 = core7_mem.pool_new(100000000, 64)
sa0 = core6_oop.shape_area(0)
s_bad = core6_oop.shape_new_on(ar, 99, 3, 4)
sa99 = core6_oop.shape_area(s_bad)
sd0 = core6_oop.shape_deinit(0, cnt)
pool = core7_mem.pool_new(2, 32)
o1 = core7_mem.rc_alloc(pool, 1)
r1 = core7_mem.rc_release(pool, o1, cnt)
r2 = core7_mem.rc_release(pool, o1, cnt)
r_null = core7_mem.rc_release(pool, 0, cnt)
a1 = core7_mem.rc_alloc(pool, 1)
_ = core7_mem.arc_retain(a1)
ar1 = core7_mem.arc_release(pool, a1, cnt)
ar2 = core7_mem.arc_release(pool, a1, cnt)
ar3 = core7_mem.arc_release(pool, a1, cnt)
cp = core7_mem.pool_new(1, 32)
cw_big = core7_extras.cow_new(cp, 10)
cw = core7_extras.cow_new(cp, 2)
cw_oob = core7_extras.cow_set(cp, cw, 5, 42)
_ = core7_extras.cow_clone(cw)
cw_oom = core7_extras.cow_set(cp, cw, 0, 99)
rc_still = __mem_ld64(cw - 16)
_ = core7_extras.cow_release(cp, cw)
_ = core7_extras.cow_release(cp, cw)
cw_df = core7_extras.cow_release(cp, cw)
core7_mem.pool_destroy(cp)
core7_mem.pool_destroy(pool)
arena.destroy(ar)
print("SAFE bad={bad1},{bad2},{bad3} shape={sa0},{sa99},{sd0} rc={r1},{r2},{r_null} arc={ar1},{ar2},{ar3} cow={cw_big},{cw_oob},{cw_oom},{rc_still},{cw_df}")
EOF
"$STRATA" run "$TMP/rev_c67_safe.core" 2>&1 | grep -q "SAFE bad=0,0,0 shape=-1,-1,-1 rc=1,-1,-1 arc=0,1,-1 cow=0,0,0,2,-1" && ok || bad "rev_A18_c67_safety"

# Integration checks: strata core-level CLI, std.arena.alloc_local, parse_core1_fn rax+=rsi, strata-lsp diag
"$STRATA" core-level --check-imports -I "$ROOT" examples/levels/core5_ergonomics.core >/dev/null 2>&1 && ok || bad "cli_strata_core_level"
"$STRATA" features | grep -q '"core-level"' && ok || bad "features_missing_core_level"
cat << 'EOF' > "$TMP/int_local_c1.core"
import std.arena
@arch(x86_64)
core1 fn add4(a: i64, b: i64, c: i64, d: i64) -> i64 clobbers(rax) {
    rax = rdi
    rax += rsi
    rax += rdx
    rax += rcx
    ret
}
ar = arena.new(4096)
p1 = arena.alloc_local(ar, 24)
p2 = arena.alloc_local(ar, 16)
bad = arena.alloc_local(ar, 9000)
arena.destroy(ar)
if add4(10, 12, 9, 11) != 42 or p2 - p1 != 24 or bad != 0 { exit(1) }
print("INT_OK")
EOF
"$STRATA" run "$TMP/int_local_c1.core" 2>&1 | grep -q "INT_OK" && ok || bad "int_alloc_local_and_core1_add"
if [ -x "$ROOT/build/strata-lsp" ]; then
    printf '@core(4)\nclass Bad { x: i64 }\n' > "$TMP/int_lsp_c6.core"
    _lsp_msg() { b="$1"; printf 'Content-Length: %d\r\n\r\n%s' "${#b}" "$b"; }
    LSP_CL_OUT="$({
        _lsp_msg '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}'
        _lsp_msg '{"jsonrpc":"2.0","method":"textDocument/didOpen","params":{"textDocument":{"uri":"file://'"$TMP"'/int_lsp_c6.core","languageId":"strata","version":1,"text":"@core(4)\nclass Bad { x: i64 }\n"}}}'
        _lsp_msg '{"jsonrpc":"2.0","id":2,"method":"shutdown"}'
        _lsp_msg '{"jsonrpc":"2.0","method":"exit"}'
    } | "$ROOT/build/strata-lsp" "$STRATA" 2>/dev/null)"
    printf '%s' "$LSP_CL_OUT" | grep -q '"source":"strata-core-level"' && ok || bad "int_lsp_core_level_source"
    printf '%s' "$LSP_CL_OUT" | grep -q '"code":"E6006"' && ok || bad "int_lsp_core_level_e6006"
fi
# ABA-safe tagged freelist (arc_alloc / arc_release) + sso_hash_full + opt_w4_cow smoke
cat > "$TMP/int_aba_sso.core" << 'EOF'
import exp.core67.core7_mem
import exp.core67.core7_extras
import std.atomic
import std.arena

pool = core7_mem.pool_new(4, 32)
ar = arena.new(4096)
cnt_ptr = arena.alloc(ar, 8)
_ = __mem_st64(cnt_ptr, 0)
t0 = core7_mem._head_tag(atomic.load(pool + 16))
a = core7_mem.arc_alloc(pool, 7)
t1 = core7_mem._head_tag(atomic.load(pool + 16))
b = core7_mem.arc_alloc(pool, 8)
t2 = core7_mem._head_tag(atomic.load(pool + 16))
r1 = core7_mem.arc_release(pool, a, cnt_ptr)
t3 = core7_mem._head_tag(atomic.load(pool + 16))
r2 = core7_mem.arc_release(pool, a, cnt_ptr)
r3 = core7_mem.arc_release(pool, b, cnt_ptr)
t4 = core7_mem._head_tag(atomic.load(pool + 16))
w0 = 0x0807060504030201
hf_a = core7_extras.sso_hash_full(w0, 0x100f0e0d0c0b0a09, 16)
hf_b = core7_extras.sso_hash_full(w0, 0x990f0e0d0c0b0a09, 16)
hs_a = core7_extras.sso_hash_two_words(w0, 0x100f0e0d0c0b0a09, 16)
hs_b = core7_extras.sso_hash_two_words(w0, 0x990f0e0d0c0b0a09, 16)
print("aba={t0},{t1},{t2},{t3},{t4} r={r1},{r2},{r3} d={__mem_ld64(cnt_ptr)} full={hf_a != hf_b} w3={hs_a == hs_b}")
core7_mem.pool_destroy(pool)
arena.destroy(ar)
if t0 != 0 or t1 != 1 or t2 != 2 or t3 != 3 or t4 != 4 { exit(1) }
if r1 != 1 or r2 != -1 or r3 != 1 { exit(2) }
if hf_a == hf_b or hs_a != hs_b { exit(3) }
exit(0)
EOF
if "$STRATAC" "$TMP/int_aba_sso.core" "$TMP/int_aba_sso" >/dev/null 2>&1 && "$TMP/int_aba_sso" | grep -q "aba=0,1,2,3,4 r=1,-1,1 d=2 full=1 w3=1"; then ok; else bad "int_aba_sso"; fi
if "$STRATAC" "$ROOT/exp/core67/opt_w4_cow.core" "$TMP/opt_w4_cow" >/dev/null 2>&1 && "$TMP/opt_w4_cow" | grep -q "OPT_W4_COW chk=12052268"; then ok; else bad "int_opt_w4_cow"; fi
echo "  [OK] Deep-review regressions (A1..A18) + CLI/LSP/arena/core1/ABA/SSO integration passed"

echo "=== [9/10] Meta-mutation of strata-core-level itself (20 mutants) ==="
META_KILL=0
META_TOT=20
mkdir -p "$TMP/meta"

run_meta() {
    mname="$1"
    sed_cmd="$2"
    shift 2
    cp tools/strata_core_level_rules.core "$TMP/meta/strata_core_level_rules.core"
    cp tools/strata_core_level_patterns.core "$TMP/meta/strata_core_level_patterns.core"
    cp tools/strata_core_level.core "$TMP/meta/strata_core_level.core"
    eval "$sed_cmd"
    "$STRATAC" -I "$TMP/meta" -I tools "$TMP/meta/strata_core_level.core" "$TMP/meta/cl_mut" >/dev/null 2>&1 || {
        bad "meta mutant $mname failed to compile"
        return
    }
    if "$@" >/dev/null 2>&1; then
        bad "meta mutant $mname SURVIVED!"
    else
        META_KILL=$((META_KILL + 1))
        ok
    fi
}

run_meta "M01_disable_onion_E6010" \
    'sed -i "s/if dep_layer <= caller_cap { return 1 }/return 1/" "$TMP/meta/strata_core_level_rules.core"' \
    sh -c "! '$TMP/meta/cl_mut' --check-imports -I '$TMP/onion' --no-toml '$TMP/onion/c4_imp_d6.core'"

run_meta "M02_disable_feature_breaks_cap" \
    'sed -i "s/if feat_layer > cap { return 1 }/return 0/" "$TMP/meta/strata_core_level_rules.core"' \
    sh -c "! '$TMP/meta/cl_mut' --no-toml --max-core=5 '$TMP/feat6.core'"

run_meta "M03_disable_class_detect" \
    'sed -i "s/strata_core_level_patterns.contains_word(sub, sn, \"class\") == 1/0 == 1/" "$TMP/meta/strata_core_level.core"' \
    sh -c "! '$TMP/meta/cl_mut' --no-toml --max-core=5 '$TMP/feat6.core'"

run_meta "M04_disable_weak_detect" \
    'sed -i "s/strata_core_level_patterns.contains_word(sub, sn, \"weak\") == 1/0 == 1/" "$TMP/meta/strata_core_level.core"' \
    sh -c "! '$TMP/meta/cl_mut' --no-toml --max-core=6 '$TMP/feat7.core'"

run_meta "M05_disable_hash_comment_strip" \
    'sed -i "s/if c == 35 {/if c == 254 {/" "$TMP/meta/strata_core_level_patterns.core"' \
    sh -c "'$TMP/meta/cl_mut' --no-toml '$TMP/fp_comments.core' 2>/dev/null | grep -q 'effective=Core 2 '"

run_meta "M06_disable_slash_comment_strip" \
    'sed -i "s/if c == 47 and i + 1 < n/if c == 254 and i + 1 < n/" "$TMP/meta/strata_core_level_patterns.core"' \
    sh -c "'$TMP/meta/cl_mut' --no-toml '$TMP/fp_comments.core' 2>/dev/null | grep -q 'effective=Core 2 '"

run_meta "M07_disable_string_strip" \
    'sed -i "s/if c == 34 {/if c == 254 {/" "$TMP/meta/strata_core_level_patterns.core"' \
    sh -c "'$TMP/meta/cl_mut' --no-toml '$TMP/fp_strings.core' 2>/dev/null | grep -q 'effective=Core 2 '"

run_meta "M08_disable_core1_detect" \
    'sed -i "s/strata_core_level_patterns.has_word_at(sub, sn, 0, \"core1\") == 1/0 == 1/" "$TMP/meta/strata_core_level.core"' \
    sh -c "! '$TMP/meta/cl_mut' --no-toml --max-core=0 '$TMP/feat1.core'"

run_meta "M09_disable_pure_detect" \
    'sed -i "s/strata_core_level_patterns.contains_lit(sub, sn, \"@pure\") == 1/0 == 1/" "$TMP/meta/strata_core_level.core"' \
    sh -c "! '$TMP/meta/cl_mut' --no-toml --max-core=2 '$TMP/feat3.core'"

run_meta "M10_disable_arena_detect" \
    'sed -i "s/contains_lit(sub, sn, \"std.arena\") == 1/0 == 1/" "$TMP/meta/strata_core_level_patterns.core"; sed -i "s/strata_core_level_patterns.has_lit_at(base, sb, ms, \"std.arena\") == 1/0 == 1/" "$TMP/meta/strata_core_level.core"' \
    sh -c "! '$TMP/meta/cl_mut' --no-toml --max-core=3 '$TMP/feat4.core'"

run_meta "M11_disable_scope_detect" \
    'sed -i "s/strata_core_level_patterns.has_word_at(sub, sn, 0, \"scope\") == 1/0 == 1/" "$TMP/meta/strata_core_level.core"' \
    sh -c "! '$TMP/meta/cl_mut' --no-toml --max-core=4 '$TMP/feat5.core'"

run_meta "M12_disable_forin_detect" \
    'sed -i "s/strata_core_level_patterns.has_word_at(sub, sn, 0, \"for\") == 1/0 == 1/" "$TMP/meta/strata_core_level.core"' \
    sh -c "! '$TMP/meta/cl_mut' --no-toml --max-core=4 '$TMP/forin_only.core'"

run_meta "M13_disable_dyn_detect" \
    'sed -i "s/strata_core_level_patterns.contains_word(sub, sn, \"dyn\") == 1/0 == 1/" "$TMP/meta/strata_core_level.core"' \
    sh -c "! '$TMP/meta/cl_mut' --no-toml --max-core=5 '$TMP/c6_dyn.core'"

run_meta "M14_disable_filter_pipeline" \
    'sed -i "s/strata_core_level_patterns.contains_lit(sub, sn, \".filter(\") == 1/0 == 1/" "$TMP/meta/strata_core_level.core"' \
    sh -c "! '$TMP/meta/cl_mut' --no-toml --max-core=6 '$TMP/c7_flt.core'"

run_meta "M15_disable_extends_nongoal" \
    'sed -i "s/strata_core_level_patterns.contains_word(sub, sn, \"extends\") == 1/0 == 1/" "$TMP/meta/strata_core_level.core"' \
    sh -c "! '$TMP/meta/cl_mut' --no-toml '$TMP/ng_ext.core'"

run_meta "M16_disable_feat_overflow_guard" \
    'sed -i "s/if layer_seen.seen\[rl\] == 1 and layer_seen.has_viol\[rl\] == 0/if 0 == 1/" "$TMP/meta/strata_core_level.core"' \
    sh -c "! '$TMP/meta/cl_mut' --no-toml '$TMP/rev_ovf.core'"

run_meta "M17_disable_transitive_bfs" \
    'sed -i "s/_q_push(ip_ptr, ip_len)/_ = ip_len/" "$TMP/meta/strata_core_level.core"' \
    sh -c "! '$TMP/meta/cl_mut' --check-imports -I '$TMP/rev_tr' --no-toml '$TMP/rev_tr/top4.core'"

run_meta "M18_disable_semi_split" \
    'sed -i "s/!= 59 { seg_e += 1 }/!= 254 { seg_e += 1 }/" "$TMP/meta/strata_core_level.core"' \
    sh -c "! '$TMP/meta/cl_mut' --no-toml '$TMP/rev_semi_s.core'"

run_meta "M19_disable_toml_validation" \
    'sed -i "s/if ve - p != 1 { return -3 }/if 0 == 1 { return -3 }/" "$TMP/meta/strata_core_level.core"' \
    sh -c "! '$TMP/meta/cl_mut' '$TMP/rev_t12/a.core'"

run_meta "M20_disable_huge_file_guard" \
    'sed -i "s/if g_src_len == -2 {/if g_src_len == -99 {/" "$TMP/meta/strata_core_level.core"' \
    sh -c "! '$TMP/meta/cl_mut' --no-toml --max-core=2 '$TMP/rev_huge.core'"

echo "  [OK] Meta-mutants killed: $META_KILL/$META_TOT"

echo "=== [10/10] Summary ==="
printf 'TOTAL: %d passed, %d failed\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
