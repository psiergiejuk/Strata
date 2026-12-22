#!/bin/sh
# Pure zero-Python E2E smoke test for the native STRATA toolchain (21/21 CLI commands + project + stdlib + E2E corpus).
set -eu

ROOT="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
STRATA="$ROOT/build/strata"
STRATAC="$ROOT/build/stratac"
CLEAN_ENV="env -i PATH=/usr/bin:/bin HOME=${HOME:-/tmp}"

if [ ! -x "$STRATA" ]; then
    echo "error: $STRATA missing — run 'make bootstrap' first" >&2
    exit 1
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

echo "[1/18] --version, --help, features"
$CLEAN_ENV "$STRATA" --version | grep -q "strata 0.8.0"
$CLEAN_ENV "$STRATA" --help | grep -q "zero-Python native toolchain"
$CLEAN_ENV "$STRATA" features | grep -q '"language": "STRATA"'

echo "[2/18] check [--json], xray [--layer] [--json], ir [--layer]"
$CLEAN_ENV "$STRATA" check --json "$ROOT/examples/telemetry_engine.core" | grep -q '"ok": true'
$CLEAN_ENV "$STRATA" xray --json "$ROOT/examples/telemetry_engine.core" | grep -q '"command": "xray"'
$CLEAN_ENV "$STRATA" xray --layer core1 "$ROOT/examples/telemetry_engine.core" | grep -q 'STRATA LAYER (core1'
$CLEAN_ENV "$STRATA" ir --layer core2 "$ROOT/examples/telemetry_engine.core" | grep -q '"command": "ir"'
printf 'fn broken( {\n' > "$TMP/bad.core"
set +e
BAD_OUT="$($CLEAN_ENV "$STRATA" build --json "$TMP/bad.core" -o "$TMP/bad_out" 2>/dev/null)"
BAD_RC=$?
set -e
[ "$BAD_RC" -ne 0 ]
printf '%s\n' "$BAD_OUT" | grep -q '"ok":false'
printf 'fn f() {\n    x = 1\n    y = ghost + x\n}\n' > "$TMP/undef.core"
set +e
UNDEF_ERR="$($CLEAN_ENV "$STRATA" check "$TMP/undef.core" 2>&1)"
UNDEF_RC=$?
set -e
[ "$UNDEF_RC" -ne 0 ]
printf '%s\n' "$UNDEF_ERR" | grep -q ':3:9: error: undeclared variable '\''ghost'\'''
UNDEF_JSON="$($CLEAN_ENV "$STRATA" check --json "$TMP/undef.core" || true)"
printf '%s\n' "$UNDEF_JSON" | grep -q '"line": 3,'
printf '%s\n' "$UNDEF_JSON" | grep -q '"col": 9,'
printf 'fn f() {\n    typo += 1\n}\n' > "$TMP/undef_cmp.core"
set +e
UNDEF_CMP="$($CLEAN_ENV "$STRATA" check "$TMP/undef_cmp.core" 2>&1)"
UNDEF_CMP_RC=$?
set -e
[ "$UNDEF_CMP_RC" -ne 0 ]
printf '%s\n' "$UNDEF_CMP" | grep -q ':2:5: error: undeclared variable '\''typo'\'''
printf 'import std.atomic\nimport std.atomic\nexit(0)\n' > "$TMP/dup_imp.core"
set +e
DUP_ERR="$($CLEAN_ENV "$STRATA" check "$TMP/dup_imp.core" 2>&1)"
DUP_RC=$?
set -e
[ "$DUP_RC" -ne 0 ]
printf '%s\n' "$DUP_ERR" | grep -q 'duplicate import '\''std/atomic.core'\'''
printf 'import std.file\nimport std.sys\nexit(0)\n' > "$TMP/trans_imp.core"
$CLEAN_ENV "$STRATA" check "$TMP/trans_imp.core" >/dev/null
$CLEAN_ENV "$STRATA" run "$ROOT/examples/telemetry_engine.core" | grep -q 'hot_power=1752mW'
cat > "$TMP/r22_m.core" << 'EOF'
var g: i64 = 10
table pts[8] {
    x: i64
    y: i64
}
pub fn tag() -> []u8 { return "r22-ok" }
EOF
cat > "$TMP/r22_u.core" << 'EOF'
import r22_m
import std.string
import std.sys
fn main() {
    assert(string.eq(r22_m.tag(), "r22-ok") == 1)
    assert(string.eq(string.trim("  hi  "), "hi") == 1)
    assert(sys.slice_ptr(r22_m.tag()) != 0)
    assert(string.eq(os.argv(1), "argok") == 1)
    assert(r22_m.g == 10)
    r22_m.g += 5
    assert(r22_m.g == 15)
    r22_m.g = 42
    assert(r22_m.g == 42)
    for i in 0..8 {
        r22_m.pts.x[i] = i + 1
        r22_m.pts.y[i] = 4
    }
    assert(r22_m.pts.x[7] == 8)
    assert(r22_m.pts.sum(x) == 36)
    assert(r22_m.pts.count(x > y) == 4)
    print("R22_PASS")
}
main()
EOF
$CLEAN_ENV "$STRATA" build "$TMP/r22_u.core" -o "$TMP/r22_u" >/dev/null
"$TMP/r22_u" argok | grep -q 'R22_PASS'
cat > "$TMP/r23_ca.core" << 'EOF'
import std.string
const MAGIC = [83, 84, 82, 65, 84, 65]
const HEXB = [0x00, 0x7F, 0xFF, -1]
fn main() {
    assert(MAGIC.len == 6)
    assert(MAGIC[0] == 83)
    assert(string.eq(MAGIC, "STRATA") == 1)
    assert(MAGIC.ptr != 0)
    assert(HEXB[2] == 255)
    assert(HEXB[3] == 255)
    print("R23_CARR_OK")
}
main()
EOF
$CLEAN_ENV "$STRATA" run "$TMP/r23_ca.core" | grep -q 'R23_CARR_OK'
cat > "$TMP/r24_f64.core" << 'EOF'
var g_f: f64 = 2.5
fn add_f(a: f64, b: f64) -> f64 { return a + b }
fn main() {
    assert(f64_bits(0.1) == 0x3FB999999999999A)
    assert(f64_bits(1e-6) == 0x3EB0C6F7A0B5ED8D)
    assert(f64_bits(4.9e-324) == 1)
    assert(add_f(g_f, 1.25) == 3.75)
    assert(f64_sqrt(9.0) == 3.0)
    z = 0.0
    n = z / z
    inf_v = 1.0 / z
    p = 3.141592653589793
    print("p={p} inf={inf_v} nan={n}")
}
main()
EOF
$CLEAN_ENV "$STRATA" run "$TMP/r24_f64.core" | grep -q 'p=3.141593 inf=inf nan=nan'
$CLEAN_ENV "$STRATA" build --json --target linux-x86_64-debug "$ROOT/examples/hello.core" -o "$TMP/h_dbg" | grep -q '"profile":"debug"'
$CLEAN_ENV "$STRATA" build --json --target linux-x86_64-hardened "$ROOT/examples/hello.core" -o "$TMP/h_hrd" | grep -q '"profile":"hardened"'
! grep -aFq "Hello, STRATA!" "$TMP/h_hrd"
set +e
$CLEAN_ENV "$STRATA" build --profile bogus "$ROOT/examples/hello.core" -o "$TMP/h_bad" >/dev/null 2>&1
BP_RC=$?
set -e
[ "$BP_RC" -ne 0 ]
printf 'import std.math\nimport std.atomic\nprint(math.abs(-5))\n' > "$TMP/r26_wu.core"
$CLEAN_ENV "$STRATA" check --warn-unused "$TMP/r26_wu.core" 2>&1 | grep -q "warning: unused import 'atomic'"
cat > "$TMP/r26_pcmp.core" << 'EOF'
p1 = 7
p2 = 7
ok1 = (p1 == p2)
ok2 = (p1 == 9)
assert(ok1 == 1)
assert(ok2 == 0)
assert(((1 == 1) and (2 != 3)) == 1)
print("R26_PCMP_OK")
EOF
$CLEAN_ENV "$STRATA" run "$TMP/r26_pcmp.core" | grep -q 'R26_PCMP_OK'

echo "[3/18] build [--json] [--protect], run [--json], test [--json], bench [--json]"
$CLEAN_ENV "$STRATA" build --json "$ROOT/examples/hello.core" -o "$TMP/hello" | grep -q '"ok":true'
[ "$("$TMP/hello")" = "Hello, STRATA!" ]
$CLEAN_ENV "$STRATA" build --protect "$ROOT/examples/hello.core" -o "$TMP/hello_prot"
[ "$("$TMP/hello_prot")" = "Hello, STRATA!" ]
! grep -aFq "Hello, STRATA!" "$TMP/hello_prot"
$CLEAN_ENV "$STRATA" run --json "$ROOT/examples/hello.core" | grep -q '"ok":true'
TST_JSON="$($CLEAN_ENV "$STRATA" test --json "$ROOT/examples/testing_demo.core")"
printf '%s\n' "$TST_JSON" | grep -q '"ok":true'
printf '%s\n' "$TST_JSON" | grep -q '"failed":0'
$CLEAN_ENV "$STRATA" bench --json "$ROOT/examples/telemetry_engine.core" | grep -q '"ok": true'

echo "[4/18] verify [--json] (W^X zero RWX + reproducible SHA-256)"
VER_JSON="$($CLEAN_ENV "$STRATA" verify --json "$ROOT/examples/hello.core")"
printf '%s\n' "$VER_JSON" | grep -q '"passed": true'
printf '%s\n' "$VER_JSON" | grep -q '"rwx_segments": 0'
printf '%s\n' "$VER_JSON" | grep -q '"reproducible": {"passed": true'

echo "[5/18] new [--json], project [--json], clean"
$CLEAN_ENV "$STRATA" new "$TMP/proj" --json | grep -q '"engine":"native"'
(cd "$TMP/proj" && $CLEAN_ENV "$STRATA" project --json | grep -q '"name":"proj"')
(cd "$TMP/proj" && $CLEAN_ENV "$STRATA" build && [ -x build/proj ])
(cd "$TMP/proj" && $CLEAN_ENV "$STRATA" clean)

echo "[6/18] path + git fetch [--json] + --dep build/run"
mkdir -p "$TMP/mylib" "$TMP/depapp"
printf 'pub fn triple(x: i64) -> i64 { return x * 3 }\n' > "$TMP/mylib/lib.core"
printf '[project]\nname = "depapp"\nentry = "main.core"\n\n[dependencies]\nmylib = { path = "../mylib" }\n' > "$TMP/depapp/strata.toml"
printf 'import mylib\nprint(mylib.triple(14))\n' > "$TMP/depapp/main.core"
(cd "$TMP/depapp" && $CLEAN_ENV "$STRATA" fetch --json | grep -q '"ok": true')
[ "$(cd "$TMP/depapp" && $CLEAN_ENV "$STRATA" run)" = "42" ]

mkdir -p "$TMP/grepo" "$TMP/gapp"
printf 'pub fn seven() -> i64 { return 7 }\n' > "$TMP/grepo/lib.core"
git -c user.name=T -c user.email=t@t init -q "$TMP/grepo"
git -C "$TMP/grepo" add lib.core
git -C "$TMP/grepo" -c user.name=T -c user.email=t@t commit -q -m init
printf '[project]\nname = "gapp"\nentry = "main.core"\n\n[dependencies]\nglib = { git = "file://%s" }\n' "$TMP/grepo" > "$TMP/gapp/strata.toml"
printf 'import glib\nprint(glib.seven() * 6)\n' > "$TMP/gapp/main.core"
(cd "$TMP/gapp" && $CLEAN_ENV "$STRATA" fetch --json | grep -q '"source": "git"')
[ "$(cd "$TMP/gapp" && $CLEAN_ENV "$STRATA" run)" = "42" ]

echo "[7/18] doc [-o]"
$CLEAN_ENV "$STRATA" doc "$ROOT/examples/hello.core" -o "$TMP/doc.md"
grep -q "hello.core" "$TMP/doc.md"

echo "[8/18] debug"
printf 'fn add(a: i64, b: i64) -> i64 {\n  sum = a + b\n  return sum\n}\nx = 10\ny = add(x, 32)\nexit(y)\n' > "$TMP/dbg.core"
set +e
DBG_OUT="$(printf 'b 3\nc\nbt\np sum\nc\n' | $CLEAN_ENV "$STRATA" debug "$TMP/dbg.core")"
DBG_RC=$?
set -e
[ "$DBG_RC" -eq 42 ]
printf '%s\n' "$DBG_OUT" | grep -q "sum = 42"

echo "[9/18] dev status --json"
(cd "$TMP/proj" && $CLEAN_ENV "$STRATA" dev status --json | grep -q '"engine":"native"')

echo "[10/18] Windows PE32+ cross-compile (--protect + MZ header)"
$CLEAN_ENV "$STRATA" build --target windows-x86_64 --protect "$ROOT/examples/hello.core" -o "$TMP/hello_prot.exe"
[ "$(dd if="$TMP/hello_prot.exe" bs=1 count=2 2>/dev/null)" = "MZ" ]
! grep -aFq "Hello, STRATA!" "$TMP/hello_prot.exe"

echo "[11/18] SUEF v1 universal-x86_64: build --json, inspect, sign, verify-sig (incl. tamper check), exec"
UNIV_JSON="$($CLEAN_ENV "$STRATA" build --json --target universal-x86_64 "$ROOT/examples/hello.core" -o "$TMP/hello_univ.exe")"
printf '%s\n' "$UNIV_JSON" | grep -q '"command":"build"'
printf '%s\n' "$UNIV_JSON" | grep -q '"artifacts":'
[ "$(dd if="$TMP/hello_univ.exe" bs=1 count=2 2>/dev/null)" = "MZ" ]
$CLEAN_ENV "$STRATA" inspect --json "$TMP/hello_univ.exe" | grep -q '"command": "inspect"'
$CLEAN_ENV "$STRATA" sign --json "$TMP/hello_univ.exe" | grep -q '"ok": true'
$CLEAN_ENV "$STRATA" verify-sig --json "$TMP/hello_univ.exe" | grep -q '"ok": true'
[ "$($CLEAN_ENV "$STRATA" exec "$TMP/hello_univ.exe")" = "Hello, STRATA!" ]
printf 'X' | dd of="$TMP/hello_univ.exe" bs=1 seek=100 count=1 conv=notrunc 2>/dev/null
set +e
$CLEAN_ENV "$STRATA" verify-sig --json "$TMP/hello_univ.exe" >/dev/null 2>&1
TAMP_RC=$?
set -e
[ "$TAMP_RC" -ne 0 ]

echo "[12/18] mutate --json (native build/strata-mutate)"
MUT_JSON="$($CLEAN_ENV "$STRATA" mutate --json "$ROOT/examples/ipc_demo.core")"
printf '%s\n' "$MUT_JSON" | grep -q '"ok": true'
printf '%s\n' "$MUT_JSON" | grep -q '"mutation_score": 100.0'

echo "[13/18] tests/native_smoke.core + 14 E2E programs (tests/e2e/programs/*.core)"
$CLEAN_ENV "$STRATA" test "$ROOT/tests/native_smoke.core" | grep -q "PASS Core 4 guard and when expressions"
check_e2e() {
    f="$1"; want_rc="$2"; want_out="${3:-}"
    b="$TMP/e2e_$(basename "$f" .core)"
    $CLEAN_ENV "$STRATAC" "$ROOT/tests/e2e/programs/$f" "$b" >/dev/null
    set +e
    got_out="$("$b")"
    got_rc=$?
    set -e
    [ "$got_rc" -eq "$want_rc" ] || { echo "FAIL $f: rc=$got_rc want=$want_rc" >&2; exit 1; }
    if [ -n "$want_out" ]; then
        [ "$got_out" = "$want_out" ] || { echo "FAIL $f: out='$got_out' want='$want_out'" >&2; exit 1; }
    fi
}
check_e2e arith.core        14
check_e2e exit0.core         0
check_e2e exit255.core     255
check_e2e exit42.core       42
check_e2e fib.core          55
check_e2e fn_add.core       42
check_e2e fn_fact.core     120
check_e2e hello.core         0 "Hello, STRATA!"
check_e2e if_else.core     123
check_e2e inline_core1.core 17
check_e2e multi_print.core   7 "$(printf 'Line 1\nLine 2')"
check_e2e table_simd.core   24
check_e2e table_soa.core    24
check_e2e vars_complex.core  7

echo "[14/18] strata test --all (66 files, X/Y tests passed, deduplicated union cov, 0 untested std, gui_test) + --full + @tag/@skip/--filter"
COV_ALL_OUT="$(cd "$ROOT" && $CLEAN_ENV "$STRATA" test --coverage --all)"
printf '%s\n' "$COV_ALL_OUT" | grep -q "Summary: 66 passed, 0 failed (66 files, 156/156 tests passed, 2 skipped)"
printf '%s\n' "$COV_ALL_OUT" | grep -q "Coverage: 4"
printf '%s\n' "$COV_ALL_OUT" | grep -q "Branches: 2"
printf '%s\n' "$COV_ALL_OUT" | grep -q "Untested std modules (0)"
printf '%s\n' "$COV_ALL_OUT" | grep -q "test_dev.core (305/952 lines 32.0%"
printf '%s\n' "$COV_ALL_OUT" | grep -q "test_math.core (16/16 lines 100.0%, 8/8 br 100.0%)"
printf '%s\n' "$COV_ALL_OUT" | grep -q "test_strata_common.core (154/827 lines"
printf '%s\n' "$COV_ALL_OUT" | grep -q "test_string.core (279/550 lines 50.7%"
printf '%s\n' "$COV_ALL_OUT" | grep -q "test_process.core (91/164 lines 55.4%"
printf '%s\n' "$COV_ALL_OUT" | grep -q "test_gfx.core (234/760 lines 30.7%"
printf '%s\n' "$COV_ALL_OUT" | grep -q "test_net.core (312/719 lines 43.3%"
printf '%s\n' "$COV_ALL_OUT" | grep -q "test_dict.core (209/281 lines 74.3%"
printf '%s\n' "$COV_ALL_OUT" | grep -q "memory_bw/main.core (12/12 lines 100.0%"
printf '%s\n' "$COV_ALL_OUT" | grep -q "soa_vs_aos/main.core (9/9 lines 100.0%"
$CLEAN_ENV "$STRATA" test --tag gui --json "$ROOT/tests/std/test_gfx.core" | grep -q '"passed":1,"failed":0,"skipped":0'
printf 'test "only" {\n  assert(1 == 1)\n}\n' > "$TMP/no_fn.core"
$CLEAN_ENV "$STRATA" test --coverage --json "$TMP/no_fn.core" | grep -q '"percent":null'
$CLEAN_ENV "$STRATA" test --coverage "$TMP/no_fn.core" | grep -q '0/0 lines (n/a)'
FULL_ALL_J="$(cd "$ROOT" && $CLEAN_ENV "$STRATA" test --full --all --json)"
printf '%s\n' "$FULL_ALL_J" | grep -q '"passed":66,"failed":0,"tests":{"total":158,"passed":156,"failed":0,"skipped":2}'
printf '%s\n' "$FULL_ALL_J" | grep -q '"untested_std":{"count":0,"files":\[\]}'
printf '%s\n' "$FULL_ALL_J" | grep -q '"mutations":{"tested":109,"killed":109,"survived":0,"timeouts":0,"percent":100.0,"configured_files":22,"unconfigured_files":44}'
mkdir -p "$TMP/proj2/src" "$TMP/proj2/tests"
printf 'test "u" {\n  assert(1 == 1)\n}\n' > "$TMP/proj2/src/a.core"
printf 'test "i" {\n  assert(2 == 2)\n}\n' > "$TMP/proj2/tests/b.core"
PROJ_J="$(cd "$TMP/proj2" && $CLEAN_ENV "$STRATA" test --all --json)"
printf '%s\n' "$PROJ_J" | grep -q '"total":2,"passed":2,"failed":0'
$CLEAN_ENV "$STRATA" test --full --json "$ROOT/tests/native_smoke.core" | grep -q '"configured":false,"status":"none_configured"'
MUT_SMK="$($CLEAN_ENV "$STRATA" test --full --json "$ROOT/tests/mutation_smoke.core")"
printf '%s\n' "$MUT_SMK" | grep -q '"passed":3,"failed":0,"skipped":1'
printf '%s\n' "$MUT_SMK" | grep -q '"coverage":{"covered":11,"total":11,"percent":100.0'
printf '%s\n' "$MUT_SMK" | grep -q '"branches":{"covered":8,"total":8,"percent":100.0'
printf '%s\n' "$MUT_SMK" | grep -q '"mutation_score": 100.0'
$CLEAN_ENV "$STRATA" test --tag integration --json "$ROOT/tests/mutation_smoke.core" | grep -q '"passed":1,"failed":0,"skipped":0'
$CLEAN_ENV "$STRATA" test --exclude-tag integration --json "$ROOT/tests/mutation_smoke.core" | grep -q '"passed":2,"failed":0,"skipped":1'
$CLEAN_ENV "$STRATA" test --filter boundary --json "$ROOT/tests/mutation_smoke.core" | grep -q '"passed":2,"failed":0,"skipped":0'
printf '@mutate(100)\nfn c(x: i64) -> i64 {\n  if x >= 18 {\n    return 1\n  }\n  return -1\n}\nfn dead() -> i64 {\n  return 0\n}\ntest "pos" {\n  assert(c(25) == 1)\n}\n' > "$TMP/cov_t.core"
FULL_J="$($CLEAN_ENV "$STRATA" test --full --json "$TMP/cov_t.core")"
printf '%s\n' "$FULL_J" | grep -q '"uncovered":\[6,9\]'
printf '%s\n' "$FULL_J" | grep -q '"missed":\["L3:else"\]'
printf '%s\n' "$FULL_J" | grep -q '"survived": 1'
printf '%s\n' "$FULL_J" | grep -q '"mutants_tested": 1'

echo "[15/18] Experimental linux-arm64 (EM_AARCH64=183) W^X ELF64 + AAPCS64 fib + honest reject"
# 15) Experimental minimal linux-arm64 (EM_AARCH64=183) W^X ELF64 cross-emitter check
# (Header, W^X segment flags, and A64 SVC/MOVZ/MOVK encodings only; no qemu-aarch64 in sandbox.)
$CLEAN_ENV "$STRATA" build --target linux-arm64 "$ROOT/examples/hello.core" -o "$TMP/hello_arm64.elf" --json | grep -q '"target":"linux-arm64"'
test -s "$TMP/hello_arm64.elf"
# Verify ELF64 magic (7f 45 4c 46 02 01 01), e_machine=183 (b7 00), PT_LOAD[0] PF_R|PF_X=5, PT_LOAD[1] PF_R=4, e_entry=0x400100
od -An -tx1 -N6 "$TMP/hello_arm64.elf" | tr -d ' \n' | grep -qx '7f454c460201'
od -An -tx1 -j18 -N2 "$TMP/hello_arm64.elf" | tr -d ' \n' | grep -qx 'b700'
od -An -tx1 -j68 -N1 "$TMP/hello_arm64.elf" | tr -d ' \n' | grep -qx '05'
od -An -tx1 -j124 -N1 "$TMP/hello_arm64.elf" | tr -d ' \n' | grep -qx '04'
printf 'table t[4] { x: i64 }\n' > "$TMP/arm64_bad.core"
if $CLEAN_ENV "$ROOT/build/stratac" --arm64 "$TMP/arm64_bad.core" "$TMP/arm64_bad.elf" >/dev/null 2>&1; then
  echo "FAIL: arm64 accepted unsupported table" >&2
  exit 1
fi
printf 'fn fib(n: i64) -> i64 {\n  if n < 2 { return n }\n  return fib(n - 1) + fib(n - 2)\n}\nprint(fib(10))\nexit(0)\n' > "$TMP/arm64_fib.core"
$CLEAN_ENV "$ROOT/build/stratac" --arm64 "$TMP/arm64_fib.core" "$TMP/arm64_fib.elf"
od -An -tx1 -j18 -N2 "$TMP/arm64_fib.elf" | tr -d ' \n' | grep -qx 'b700'
od -An -tx1 -j68 -N1 "$TMP/arm64_fib.elf" | tr -d ' \n' | grep -qx '05'
$CLEAN_ENV "$STRATA" features | grep -q '"linux_arm64_aapcs64_experimental": true'
$CLEAN_ENV "$STRATA" features | grep -q '"repl_v2_jit_functions": true'

echo "[16/18] Native W^X REPL v2 (JIT fns, recursion, multi-arg, div0 unwind, _)"
# 16) Native W^X REPL v2 (persistent JIT functions, recursion, multi-arg order, loop/break/continue, print, div0 trap in fn)
REPL_OUT="$(printf 'fn sub2(a, b) { return a - b }\nsub2(10, 3)\nfn fact(n) { if n <= 1 { return 1 }\n return n * fact(n - 1) }\nfact(6)\nfn bad(x) { return 10 / x }\nbad(0)\n_ + 1\n:fns\nexit\n' | $CLEAN_ENV "$ROOT/build/stratac" --repl)"
printf '%s\n' "$REPL_OUT" | grep -q '=> 7 '
printf '%s\n' "$REPL_OUT" | grep -q '=> 720 '
printf '%s\n' "$REPL_OUT" | grep -q 'repl: division by zero'
printf '%s\n' "$REPL_OUT" | grep -q '=> 721 '
printf '%s\n' "$REPL_OUT" | grep -q 'fact (1 args'

echo "[17/18] Zero-heap fmt(...) + multi-pattern int/str match + std.wayland window helpers"
# 17) Round 32-34: zero-heap fmt(dst, cap, "...{expr}...") + multi-pattern int/string match + std.wayland win_* helpers
cat > "$TMP/r33_test.core" << 'R33EOF'
import std.sys
buf out[128]
buf small[8]
fn check_kw(s: []u8) -> i64 {
    match s {
        case "fn" | "if" | "else" | "for" { return 1 }
        case "build" | "b" { return 2 }
        case "" { return 3 }
        else { return 0 }
    }
    return -1
}
fn check_num(v: i64) -> i64 {
    match v {
        case 1 | 2 | 3 { return 10 }
        case 10 | 20 { return 20 }
        else { return 99 }
    }
    return -1
}
os = out[0..128]
op = sys.slice_ptr(os)
ss = small[0..8]
sp = sys.slice_ptr(ss)
bytes = 2048
neg = -42
tag = "ok"
n = fmt(op, 128, "Copied {bytes} B ({bytes / 1024} KB) neg={neg} tag={tag}!")
if n != 36 or out[0] != 67 or out[n] != 0 { exit(1) }
m = fmt(sp, 8, "ABCDEFGHIJK")
if m != 7 or small[7] != 0 or small[6] != 71 { exit(2) }
if fmt(sp, 0, "XYZ") != 0 { exit(3) }
if check_kw("if") != 1 or check_kw("for") != 1 or check_kw("build") != 2 or check_kw("b") != 2 or check_kw("") != 3 or check_kw("nope") != 0 { exit(4) }
if check_num(2) != 10 or check_num(3) != 10 or check_num(20) != 20 or check_num(77) != 99 { exit(5) }
res = out[0..n]
print(res)
print("\n")
R33EOF
$CLEAN_ENV "$ROOT/build/stratac" "$TMP/r33_test.core" "$TMP/r33_test"
$CLEAN_ENV "$TMP/r33_test" | grep -q 'Copied 2048 B (2 KB) neg=-42 tag=ok!'
cat > "$TMP/r34_wl.core" << 'R34EOF'
import std.wayland
fn touch() -> i64 {
    fd = wayland.win_open("demo", 640, 480, 640 * 480 * 4)
    if fd >= 0 {
        wayland.win_resize(800, 600, 800 * 600 * 4)
        wayland.win_present(0, 800 * 600 * 4)
        wayland.win_close()
    }
    return fd
}
exit(0)
R34EOF
$CLEAN_ENV "$STRATA" check "$TMP/r34_wl.core" >/dev/null

echo "[18/18] Core 4 ergonomics: unwrap_or/unwrap_err/expect + slice == \"lit\" + flist/strlist/strbuf"
cat > "$TMP/r37_erg.core" << 'R37EOF'
fn maybe_val(ok: i64, v: i64) -> Result[i64, i64] {
    if ok == 1 { return Ok(v) }
    return Err(42)
}
fn bad_side() -> i64 {
    exit(99)
    return 0
}
fn is_hello(s: []u8) -> i64 {
    if s == "hello" { return 1 }
    return 0
}
if unwrap_or(maybe_val(1, 77), bad_side()) != 77 { exit(1) }
if unwrap_or(maybe_val(0, 77), 123) != 123 { exit(2) }
if unwrap_err(maybe_val(1, 77)) != 0 { exit(3) }
if unwrap_err(maybe_val(0, 77)) != 42 { exit(4) }
if expect(maybe_val(1, 55), "unreachable") != 55 { exit(5) }
cmd = "hello"
if not (cmd == "hello") { exit(6) }
if cmd != "hello" { exit(7) }
if not (cmd != "world") { exit(8) }
if not ("hello" == cmd) { exit(9) }
if "world" == cmd { exit(10) }
if is_hello("hello") != 1 { exit(11) }
if is_hello("nope") != 0 { exit(12) }
exit(0)
R37EOF
$CLEAN_ENV "$ROOT/build/stratac" "$TMP/r37_erg.core" "$TMP/r37_erg"
$CLEAN_ENV "$TMP/r37_erg"
cat > "$TMP/r37_panic.core" << 'R37PEOF'
fn fail_r() -> Result[i64, i64] { return Err(7) }
x = expect(fail_r(), "boom test")
exit(x)
R37PEOF
$CLEAN_ENV "$ROOT/build/stratac" "$TMP/r37_panic.core" "$TMP/r37_panic"
set +e
R37_PERR="$($CLEAN_ENV "$TMP/r37_panic" 2>&1)"
R37_PRC=$?
set -e
test "$R37_PRC" -eq 101
test "$R37_PERR" = "PANIC: boom test"

echo "PASS: all 18 zero-Python native test groups succeeded!"
