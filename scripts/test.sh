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

echo "[1/14] --version, --help, features"
$CLEAN_ENV "$STRATA" --version | grep -q "strata 0.8.0"
$CLEAN_ENV "$STRATA" --help | grep -q "zero-Python native toolchain"
$CLEAN_ENV "$STRATA" features | grep -q '"language": "STRATA"'

echo "[2/14] check [--json], xray [--layer] [--json], ir [--layer]"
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

echo "[3/14] build [--json] [--protect], run [--json], test [--json], bench [--json]"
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

echo "[4/14] verify [--json] (W^X zero RWX + reproducible SHA-256)"
VER_JSON="$($CLEAN_ENV "$STRATA" verify --json "$ROOT/examples/hello.core")"
printf '%s\n' "$VER_JSON" | grep -q '"passed": true'
printf '%s\n' "$VER_JSON" | grep -q '"rwx_segments": 0'
printf '%s\n' "$VER_JSON" | grep -q '"reproducible": {"passed": true'

echo "[5/14] new [--json], project [--json], clean"
$CLEAN_ENV "$STRATA" new "$TMP/proj" --json | grep -q '"engine":"native"'
(cd "$TMP/proj" && $CLEAN_ENV "$STRATA" project --json | grep -q '"name":"proj"')
(cd "$TMP/proj" && $CLEAN_ENV "$STRATA" build && [ -x build/proj ])
(cd "$TMP/proj" && $CLEAN_ENV "$STRATA" clean)

echo "[6/14] path + git fetch [--json] + --dep build/run"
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

echo "[7/14] doc [-o]"
$CLEAN_ENV "$STRATA" doc "$ROOT/examples/hello.core" -o "$TMP/doc.md"
grep -q "hello.core" "$TMP/doc.md"

echo "[8/14] debug"
printf 'fn add(a: i64, b: i64) -> i64 {\n  sum = a + b\n  return sum\n}\nx = 10\ny = add(x, 32)\nexit(y)\n' > "$TMP/dbg.core"
set +e
DBG_OUT="$(printf 'b 3\nc\nbt\np sum\nc\n' | $CLEAN_ENV "$STRATA" debug "$TMP/dbg.core")"
DBG_RC=$?
set -e
[ "$DBG_RC" -eq 42 ]
printf '%s\n' "$DBG_OUT" | grep -q "sum = 42"

echo "[9/14] dev status --json"
(cd "$TMP/proj" && $CLEAN_ENV "$STRATA" dev status --json | grep -q '"engine":"native"')

echo "[10/14] Windows PE32+ cross-compile (--protect + MZ header)"
$CLEAN_ENV "$STRATA" build --target windows-x86_64 --protect "$ROOT/examples/hello.core" -o "$TMP/hello_prot.exe"
[ "$(dd if="$TMP/hello_prot.exe" bs=1 count=2 2>/dev/null)" = "MZ" ]
! grep -aFq "Hello, STRATA!" "$TMP/hello_prot.exe"

echo "[11/14] SUEF v1 universal-x86_64: build --json, inspect, sign, verify-sig (incl. tamper check), exec"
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

echo "[12/14] mutate --json (native build/strata-mutate)"
MUT_JSON="$($CLEAN_ENV "$STRATA" mutate --json "$ROOT/examples/ipc_demo.core")"
printf '%s\n' "$MUT_JSON" | grep -q '"ok": true'
printf '%s\n' "$MUT_JSON" | grep -q '"mutation_score": 100.0'

echo "[13/14] tests/native_smoke.core + 14 E2E programs (tests/e2e/programs/*.core)"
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

echo "[14/14] strata test --all --coverage (25 *.core suites + line coverage, zero pytest/python)"
COV_ALL_OUT="$(cd "$ROOT" && $CLEAN_ENV "$STRATA" test --coverage --all)"
printf '%s\n' "$COV_ALL_OUT" | grep -q "Summary: 25 passed, 0 failed"
printf '%s\n' "$COV_ALL_OUT" | grep -q "Coverage: "
$CLEAN_ENV "$STRATA" test --coverage --json "$ROOT/tests/native_smoke.core" | grep -q '"coverage":{"covered":'
printf 'fn c(x: i64) -> i64 {\n  if x > 0 {\n    return 1\n  }\n  return -1\n}\ntest "pos" {\n  assert(c(1) == 1)\n}\n' > "$TMP/cov_t.core"
$CLEAN_ENV "$STRATA" test --coverage --json "$TMP/cov_t.core" | grep -q '"percent":75.0,"uncovered":\[5\]'

echo "PASS: all 14 zero-Python native test groups succeeded!"
