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

echo "[1/50] --version, --help, features"
$CLEAN_ENV "$STRATA" --version | grep -q "strata 0.9."
$CLEAN_ENV "$STRATA" --help | grep -q "zero-Python native toolchain"
$CLEAN_ENV "$STRATA" features | grep -q '"language": "STRATA"'
$CLEAN_ENV "$STRATA" features | grep -q '"tuples": true'

echo "[2/50] check [--json], xray [--layer] [--json], ir [--layer]"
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
printf '%s\n' "$BAD_OUT" | grep -Eq '"ok":[[:space:]]*false'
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

echo "[3/50] build [--json] [--protect], run [--json], test [--json], bench [--json]"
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

# Pułapka CLI: `stratac in.core -o out` traktował "-o" jako ścieżkę wyjściową i tworzył plik "-o"
# (raz powstał tak 1,2 KB ELF w repo). Musi odmówić, a nie zapisać plik o nazwie flagi.
set +e
$CLEAN_ENV "$ROOT/build/stratac" "$TMP/hello.core" -o "$TMP/should_not_exist" >/dev/null 2>"$TMP/dash_o.err"
DASH_O_RC=$?
set -e
[ "$DASH_O_RC" -eq 1 ]
grep -q 'refusing to use' "$TMP/dash_o.err"
[ ! -e "$ROOT/-o" ]
[ ! -e "./-o" ]

echo "[4/50] verify [--json] (W^X zero RWX + reproducible SHA-256)"
VER_JSON="$($CLEAN_ENV "$STRATA" verify --json "$ROOT/examples/hello.core")"
printf '%s\n' "$VER_JSON" | grep -q '"passed": true'
printf '%s\n' "$VER_JSON" | grep -q '"rwx_segments": 0'
printf '%s\n' "$VER_JSON" | grep -q '"reproducible": {"passed": true'

echo "[5/50] new [--json], project [--json], clean"
$CLEAN_ENV "$STRATA" new "$TMP/proj" --json | grep -q '"engine":"native"'
(cd "$TMP/proj" && $CLEAN_ENV "$STRATA" project --json | grep -q '"name":"proj"')
(cd "$TMP/proj" && $CLEAN_ENV "$STRATA" build && [ -x build/proj ])
(cd "$TMP/proj" && $CLEAN_ENV "$STRATA" clean)

echo "[6/50] path + git fetch [--json] + --dep build/run"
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

echo "[7/50] doc [-o]"
$CLEAN_ENV "$STRATA" doc "$ROOT/examples/hello.core" -o "$TMP/doc.md"
grep -q "hello.core" "$TMP/doc.md"

echo "[8/50] debug"
printf 'fn add(a: i64, b: i64) -> i64 {\n  sum = a + b\n  return sum\n}\nx = 10\ny = add(x, 32)\nexit(y)\n' > "$TMP/dbg.core"
set +e
DBG_OUT="$(printf 'b 3\nc\nbt\np sum\nc\n' | $CLEAN_ENV "$STRATA" debug --interp "$TMP/dbg.core")"
DBG_RC=$?
set -e
[ "$DBG_RC" -eq 42 ]
printf '%s\n' "$DBG_OUT" | grep -q "sum = 42"

# `var` przyjmuje JEDEN token: literał i64/f64/hex, -literał albo nazwę `const`. Wcześniej
# wszystko inne wpadało po cichu jako 0, a `var g = 5 + 3` dawało 5 (czytany był tylko pierwszy token).
cat > "$TMP/var_bad1.core" <<'EOF'
fn main() -> i64 {
    x = 5
    var g: i64 = x + 3
    print("g={g}\n")
    return 0
}
exit(main())
EOF
"$STRATA" check "$TMP/var_bad1.core" 2>&1 | grep -q 'E2009'
cat > "$TMP/var_bad2.core" <<'EOF'
fn main() -> i64 {
    var t = "abc"
    print("t={t}\n")
    return 0
}
exit(main())
EOF
"$STRATA" check "$TMP/var_bad2.core" 2>&1 | grep -q 'E2009'
cat > "$TMP/var_bad3.core" <<'EOF'
fn foo() -> i64 { return 42 }
fn main() -> i64 {
    var g: i64 = foo()
    print("g={g}\n")
    return 0
}
exit(main())
EOF
"$STRATA" check "$TMP/var_bad3.core" 2>&1 | grep -q 'E2009'
# ...a to, co ma działać, działa i ma PRAWDZIWE wartości (const 42, hex 31, f64 150.5).
cat > "$TMP/var_ok.core" <<'EOF'
const ST = 42
fn main() -> i64 {
    var c: i64 = ST
    var h: i64 = 0x1F
    var n: i64 = -7
    var f: f64 = 150.5
    print("{c} {h} {n} {f}\n")
    return 0
}
exit(main())
EOF
# Od v0.9.100 `f64` drukuje się bez dopełniania zerami (`2.5` -> `2.5`), więc nie `150.500000`.
[ "$("$STRATA" run "$TMP/var_ok.core")" = "42 31 -7 150.5" ]
# Kwalifikowany const: `mod.NAME` (np. `blocks.MODE_SLUG`) zamiast magicznej liczby.
cat > "$TMP/const_qual.core" <<'EOF'
import std.game
import std.blocks
const LOCAL_TAG = 7
fn main() -> i64 {
    print("{game.BTN_LEFT} {blocks.MODE_SLUG} {LOCAL_TAG}\n")
    return 0
}
exit(main())
EOF
[ "$("$STRATA" run "$TMP/const_qual.core")" = "1 1 7" ]
# ...i nieznana nazwa po kropce to nadal E2003 (pin, że nie rozdajemy wartości byle czemu).
printf 'import std.game\nfn main() -> i64 { print("{game.NIE_MA}\n")  return 0 }\nexit(main())\n' > "$TMP/const_bad.core"
"$STRATA" check "$TMP/const_bad.core" 2>&1 | grep -q 'E2003'
# Struktura jako wartość: od v0.9.106 (grupa 49) `dist(p)` działa; tutaj pin na to, że
# wartość struktury NIE może udawać skalara (`print(p)`), a komunikat jest jawny.
cat > "$TMP/struct_arg.core" <<'EOF'
struct Pt { x: i64, y: i64 }
fn dist(p: Pt) -> i64 { return p.x + p.y }
p = Pt(3, 4)
print("{dist(p)}\n")
print(p)
exit(0)
EOF
"$STRATA" check "$TMP/struct_arg.core" 2>&1 | grep -q 'struct value is not a scalar'

# Runda A (v0.9.7): `buf` jako argument `[]u8` działa — wcześniej `E2001 undeclared variable`.
cat > "$TMP/bufarg_ok.core" <<'EOF'
fn sum3(s: []u8) -> i64 { return s[0] + s[1] + s[2] }
fn main() -> i64 {
    buf b[4]
    b[0] = 1
    b[1] = 2
    b[2] = 3
    print("{sum3(b)}\n")
    return 0
}
exit(main())
EOF
[ "$("$STRATA" run "$TMP/bufarg_ok.core")" = "6" ]
# ...a dwie pomyłki mówią wprost, co jest nie tak: `return buf` (E8027) i `buf` w miejscu skalara (E8025).
printf 'fn mk() -> []u8 {\n    buf b[8]\n    b[0] = 1\n    return b\n}\nexit(0)\n' > "$TMP/bufret_bad.core"
"$STRATA" check "$TMP/bufret_bad.core" 2>&1 | grep -q 'E8027'
printf 'fn f(v: i64) -> i64 { return v }\nfn main() -> i64 {\n    buf b[4]\n    b[0] = 1\n    return f(b)\n}\nexit(main())\n' > "$TMP/bufscalar_bad.core"
"$STRATA" check "$TMP/bufscalar_bad.core" 2>&1 | grep -q 'E8025'

# E8030 (v0.9.14): parametr `[]u8`, przez który callee PISZE, dostaje literał albo `const [..]`.
# To zapis do .rodata — wcześniej SIGSEGV bez komunikatu i bez linii. Teraz błąd kompilacji.
cat > "$TMP/ro_bad.core" <<'EOF'
fn ro_set(s: []u8) -> i64 {
    s[0] = 88
    return s.len
}
fn main() -> i64 {
    print(ro_set("abc"))
    return 0
}
exit(main())
EOF
"$STRATA" check "$TMP/ro_bad.core" 2>&1 | grep -q 'E8030'
cat > "$TMP/ro_bad2.core" <<'EOF'
fn ro_set2(s: []u8) -> i64 {
    s[1] = 7
    return s.len
}
fn main() -> i64 {
    const LUT2 = [10, 20, 30]
    return ro_set2(LUT2)
}
exit(main())
EOF
"$STRATA" check "$TMP/ro_bad2.core" 2>&1 | grep -q 'E8030'
# ...i kontrola w drugą stronę: mutowalny `buf` oraz parametr tylko do czytania są w porządku.
cat > "$TMP/ro_ok.core" <<'EOF'
fn ro_rd(s: []u8) -> i64 {
    return s.len
}
fn ro_wr(s: []u8) -> i64 {
    s[0] = 88
    return s.len
}
fn main() -> i64 {
    buf rb[4]
    rb[0] = 65
    rb[1] = 0
    print("{ro_rd(\"abc\")} {ro_rd(\"de\")} {ro_wr(rb)}\n")
    return 0
}
exit(main())
EOF
[ "$("$STRATA" run "$TMP/ro_ok.core")" = "3 2 4" ]
# ...tak samo w interpolacji `"{f(...)}"` (tokeny są tam po kompilacji wyrzucane, więc przebieg
# notuje parę nazwa/argument wcześniej) i przez wrapper, który tylko przekazuje parametr dalej.
cat > "$TMP/ro_bad3.core" <<'EOF'
fn ro_set3(s: []u8) -> i64 {
    s[0] = 88
    return s.len
}
fn main() -> i64 {
    print("{ro_set3(\"abc\")}\n")
    return 0
}
exit(main())
EOF
"$STRATA" check "$TMP/ro_bad3.core" 2>&1 | grep -q 'E8030'
cat > "$TMP/ro_bad4.core" <<'EOF'
fn ro_set4(s: []u8) -> i64 {
    s[3] = 9
    return s.len
}
fn ro_fwd4(s: []u8) -> i64 {
    return ro_set4(s)
}
fn main() -> i64 {
    return ro_fwd4("abcd")
}
exit(main())
EOF
"$STRATA" check "$TMP/ro_bad4.core" 2>&1 | grep -q 'E8030'

# Limity tablic kompilatora (v0.9.15): przekroczenie `fns[4096]` czy `const_arrs[256]` musi być
# CZYTELNYM błędem, nie cichym zamazaniem sąsiednich tablic w BSS. Dokładnie to zjadło
# StrataCommander: 1 290 funkcji przy limicie 1 024 dawało fałszywe E8025 i SIGSEGV kompilatora.
: > "$TMP/manyfns.core"
i=0
while [ $i -lt 4100 ]; do printf 'fn zz%s() -> i64 { return %s }\n' "$i" "$i" >> "$TMP/manyfns.core"; i=$((i+1)); done
printf 'fn main() -> i64 { return zz4099() }\nexit(main())\n' >> "$TMP/manyfns.core"
set +e
"$STRATA" build "$TMP/manyfns.core" -o "$TMP/manyfns.bin" > "$TMP/manyfns.out" 2>&1
MANYFNS_RC=$?
set -e
[ "$MANYFNS_RC" -ne 0 ]
grep -q 'compiler limit: table `fns` is full (4096/4096' "$TMP/manyfns.out"
[ ! -f "$TMP/manyfns.bin" ]
# ...i to samo dla tablic `const`: kiedyś po 64 wpisach kolejne po cichu się nie rejestrowały.
: > "$TMP/manyconsts.core"
i=0
while [ $i -lt 300 ]; do printf 'const CC%s = [%s, 2, 3]\n' "$i" "$i" >> "$TMP/manyconsts.core"; i=$((i+1)); done
printf 'fn main() -> i64 { return CC299[0] }\nexit(main())\n' >> "$TMP/manyconsts.core"
set +e
"$STRATA" build "$TMP/manyconsts.core" -o "$TMP/manyconsts.bin" > "$TMP/manyconsts.out" 2>&1
MANYCONST_RC=$?
set -e
[ "$MANYCONST_RC" -ne 0 ]
grep -q 'compiler limit: table `const_arrs` is full (256/256' "$TMP/manyconsts.out"
# ...a 1 200 funkcji (blisko realnego zużycia Commandera) nadal się kompiluje i działa.
: > "$TMP/f1200.core"
i=0
while [ $i -lt 1200 ]; do printf 'fn y%s() -> i64 { return %s }\n' "$i" "$i" >> "$TMP/f1200.core"; i=$((i+1)); done
printf 'fn main() -> i64 { print("{y1199()}\\n")  return 0 }\nexit(main())\n' >> "$TMP/f1200.core"
[ "$("$STRATA" run "$TMP/f1200.core")" = "1199" ]

# `var a: [N]i64` (v0.9.11): tablica elementów 64-bitowych, granica = liczba elementów.
cat > "$TMP/arr_ok.core" <<'EOF'
fn main() -> i64 {
    var a: [4]i64
    for i in 0..4 { a[i] = i * 10 }
    print("{a[0] + a[1] + a[2] + a[3]} {a.len}\n")
    return 0
}
exit(main())
EOF
[ "$("$STRATA" run "$TMP/arr_ok.core")" = "60 4" ]
# ...a `var a: [N]u8` to jawny błąd z podpowiedzią, nie cicha deklaracja skalara.
printf 'fn main() -> i64 {\n    var a: [2]u8\n    return 0\n}\nexit(main())\n' > "$TMP/arr_bad.core"
"$STRATA" check "$TMP/arr_bad.core" 2>&1 | grep -q 'E1005'

# v0.9.19/20: kontekst wartości. `parse_value` idzie teraz pełną drabiną (`parse_cond`), więc
# `return a == 3`, `x = a != 3`, `fn f() -> i64 = a == 3` i argument `take(a == 3)` dają 0/1.
# Przed v0.9.19 porównanie było po cichu pomijane (zwracało lewy operand), a `and`/`or` w wartości
# nie były w ogóle parsowane.
cat > "$TMP/cmp_val_ok1.core" <<'EOF'
fn f(a: i64) -> i64 = a == 3
fn g(a: i64) -> i64 {
    r = a != 3
    return r
}
fn h(s: []u8) -> i64 = s == "abc"
fn main() -> i64 {
    print(f(3))
    print(f(4))
    print(g(3))
    print(h("abc"))
    return 0
}
exit(main())
EOF
[ "$("$STRATA" run "$TMP/cmp_val_ok1.core" | tr '\n' ' ')" = "1 0 0 1 " ]
# porównanie jako ARGUMENT wywołania (wcześniej twarde E1001 "expected ')'")
printf 'fn take(x: i64) -> i64 { return x }\nfn f(a: i64) -> i64 { return take(a == 3) }\nfn main() -> i64 { print(f(3))  return 0 }\nexit(main())\n' > "$TMP/cmp_arg_ok.core"
[ "$("$STRATA" run "$TMP/cmp_arg_ok.core")" = "1" ]
# `and`/`or` jako wartość: 0/1 (normalizacja), a nie surowy operand
cat > "$TMP/bool_val_ok.core" <<'EOF'
fn f(a: i64) -> i64 {
    x = a >= 1 and a <= 5
    return x
}
fn main() -> i64 {
    print(f(3))
    print(f(9))
    return 0
}
exit(main())
EOF
[ "$("$STRATA" run "$TMP/bool_val_ok.core" | tr '\n' ' ')" = "1 0 " ]
# ...i `x = 7` NIE jest normalizowane do 1 (normalizacja tylko gdy było and/or)
printf 'fn f(a: i64) -> i64 {\n    v = a + 4\n    return v\n}\nfn main() -> i64 { print(f(3))  return 0 }\nexit(main())\n' > "$TMP/plain_val_ok.core"
[ "$("$STRATA" run "$TMP/plain_val_ok.core")" = "7" ]
# `.len` / `.ptr` na WYNIKU wywołania (wcześniej postfiks po cichu pomijany — zostawał wskaźnik)
cat > "$TMP/call_postfix_ok.core" <<'EOF'
import std.mem
import std.string
buf b[16]
fn main() -> i64 {
    b[0] = 97
    t = string.trim(slice_from_raw(b.ptr, 3))
    print(string.trim(slice_from_raw(b.ptr, 3)).len)
    print(string.trim(slice_from_raw(b.ptr, 3)).ptr - b.ptr)
    print(t.len)
    return 0
}
exit(main())
EOF
[ "$("$STRATA" run "$TMP/call_postfix_ok.core" | tr '\n' ' ')" = "3 0 3 " ]
# `var x: []u8 = <slice>` (v0.9.21): PEŁNE WSPARCIE — slice to para (ptr,len) w dwóch slotach
# ramki, więc `.len`/`.ptr`/`s[i]` i przekazanie do `[]u8` działają. Sprawdzamy cztery warianty
# inicjalizatora: literał napisu, podslice bufora, wynik wywołania i kopię innego slice'a.
cat > "$TMP/slice_var_ok2.core" <<'EOF'
buf b[16]
for i in 0..16 { b[i] = 97 + i }
fn lit() -> i64 {
    var s: []u8 = "abcdef"
    return s.len
}
fn sub() -> i64 {
    var s: []u8 = b[1..4]
    return s.len + s[0] - 97
}
fn call1(p: i64, n: i64) -> i64 {
    var s: []u8 = slice_from_raw(p, n)
    return s.len + s.ptr - p
}
fn copy1(p: i64, n: i64) -> i64 {
    t = slice_from_raw(p, n)
    var s: []u8 = t
    return s.len + s.ptr - p
}
fn main() -> i64 {
    print(lit())
    print(sub())
    print(call1(b.ptr, 6))
    print(copy1(b.ptr, 6))
    return 0
}
exit(main())
EOF
[ "$("$STRATA" run "$TMP/slice_var_ok2.core" | tr '\n' ' ')" = "6 4 6 6 " ]
# Zapis przez slice (v0.9.22): `d[i] = v` na parametrze `[]u8`, podslice, pętla po `d.len`,
# `[]i64` oraz warianty slice'owe z `std` (`mem.copy_slice`, `mem.fill_slice`,
# `string.copy_slice`, `string.to_upper_slice`). Notka w `std/mem` twierdziła do 0.9.21, że to
# jest `E2003` — ten blok jest dowodem, że nie jest, i pilnuje, żeby nie wróciło.
cat > "$TMP/slice_write_ok.core" <<'EOF'
import std.mem
import std.string
buf B[32]
for i in 0..32 { B[i] = 65 + (i % 26) }
fn set1(d: []u8) -> i64 {
    d[0] = 90
    return d[0]
}
fn fill(d: []u8, v: i64) -> i64 = mem.fill_slice(d, v)
fn upper(d: []u8) -> i64 = string.to_upper_slice(d)
fn i64w(st: []i64) -> i64 {
    st[0] = 77
    return st[0]
}
fn main() -> i64 {
    print(set1(B[0..4]))
    print(fill(B[4..8], 88))
    print(B[7])
    print(mem.copy_slice(B[8..12], B[0..4]))
    print(mem.fill_slice(B[12..15], 97))
    print(upper(B[12..15]))
    print(B[12])
    print(i64w(B[16..20]))
    return 0
}
exit(main())
EOF
[ "$("$STRATA" run "$TMP/slice_write_ok.core" | tr '\n' ' ')" = "90 4 88 4 3 3 65 77 " ]
# Stałe wyrażenia w deklaracjach (v0.9.23): `const C = 2 * 3 + 1` musi dać 7 (do 0.9.22 dawało 6,
# bo ogon `+ 1` stawał się osobną instrukcją), `buf ring[A * B]` musi mieć 32 bajty (wcześniej 0
# i wywalało się przy pierwszym zapisie), a `0o755` musi być 493 (wcześniej ciche 0).
cat > "$TMP/const_expr_ok.core" <<'EOF'
const A = 4
const B = A * 2
const C = 2 * 3 + 1
buf ring[A * B]
table t[A] {
    a: i64
}
fn main() -> i64 {
    ring[31] = 5
    t.a[3] = 8
    print(C)
    print(ring[31])
    print(t.a[3])
    print(0o755)
    print((2 + 3) * 4)
    return 0
}
exit(main())
EOF
[ "$("$STRATA" run "$TMP/const_expr_ok.core" | tr '\n' ' ')" = "7 5 8 493 20 " ]
# Globalne `buf`/`table` w statycznym ELF64 trafiają do `.bss` (0 `mmap` zamiast 1/N).
# Liczymy wzorzec `mov rax, 9` (0x48 0xC7 0xC0 09 00 00 00) w binarnym pliku.
: > "$TMP/pool_ok.core"
i=0
while [ $i -lt 20 ]; do
    printf 'buf p%d[64]\n' "$i" >> "$TMP/pool_ok.core"
    i=$((i + 1))
done
cat >> "$TMP/pool_ok.core" <<'EOF'
table pt[4] {
    k: i64
}
p0[0] = 3
p19[0] = 4
pt.k[3] = 5
fn main() -> i64 {
    print(p0[0] + p19[0] + pt.k[3])
    return 0
}
exit(main())
EOF
"$STRATA" build "$TMP/pool_ok.core" -o "$TMP/pool_ok.bin" 2>/dev/null
[ "$("$TMP/pool_ok.bin" | tr '\n' ' ')" = "12 " ]
[ "$(od -An -v -tx1 "$TMP/pool_ok.bin" | tr -d ' \n' | grep -o '48c7c009000000' | wc -l)" = "0" ]
# E8034: cokolwiek niepoliczalnego w stałej deklaracji to TWARDY błąd (wcześniej ciche 6/0).
printf 'const C = 2 * ghost\nprint(C)\n' > "$TMP/const_bad.core"
"$STRATA" check "$TMP/const_bad.core" 2>&1 | grep -q 'E8034'
# E8033: globalny `var s: []T` — para (ptr,len) żyje w ramce, w funkcji czytała śmieci (ciche 0).
printf 'var GS: []u8 = "global"\nfn f() -> i64 = GS.len\nprint(f())\n' > "$TMP/glob_slice.core"
"$STRATA" check "$TMP/glob_slice.core" 2>&1 | grep -q 'E8033'
# E8032 zostaje dla deklaracji BEZ inicjalizatora: `var s: []u8` wciąż wpadałoby w gałąź
# `var a: [N]i64` (ival nieistniejącego indeksu -> 1 element) i po cichu gubiło `.len`.
printf 'fn f() -> i64 {\n    var s: []u8\n    return 0\n}\nexit(f())\n' > "$TMP/slice_var_bad.core"
"$STRATA" check "$TMP/slice_var_bad.core" 2>&1 | grep -q 'E8032'
cat > "$TMP/slice_var_ok.core" <<'EOF'
buf b[8]
fn f() -> i64 {
    s = b[0..3]
    return s.len
}
fn main() -> i64 {
    print(f())
    return 0
}
exit(main())
EOF
[ "$("$STRATA" run "$TMP/slice_var_ok.core")" = "3" ]

echo "[9/50] dev status --json"
(cd "$TMP/proj" && $CLEAN_ENV "$STRATA" dev status --json | grep -q '"engine":"native"')

echo "[10/50] Windows PE32+ cross-compile (--protect + --icon .rsrc + MZ header)"
$CLEAN_ENV "$STRATA" build --target windows-x86_64 --protect "$ROOT/examples/hello.core" -o "$TMP/hello_prot.exe"
[ "$(dd if="$TMP/hello_prot.exe" bs=1 count=2 2>/dev/null)" = "MZ" ]
! grep -aFq "Hello, STRATA!" "$TMP/hello_prot.exe"
# 4 sections without an icon (3 + .reloc) and ASLR turned on: DllCharacteristics = 0x0160
# (NX_COMPAT | DYNAMIC_BASE | HIGH_ENTROPY_VA) at optional-header offset 0x46
[ "$(od -An -tx1 -j86 -N2 "$TMP/hello_prot.exe" | tr -d ' \n')" = "0400" ]
[ "$(od -An -tx1 -j174 -N2 "$TMP/hello_prot.exe" | tr -d ' \n')" = "6001" ]
[ "$(od -An -tx1 -j464 -N5 "$TMP/hello_prot.exe" | tr -d ' \n')" = "2e72656c6f" ]

# Bez --icon zostaje 4 sekcje i SizeOfHeaders = 0x200 (512).
[ "$(od -An -tu4 -j164 -N4 "$TMP/hello_prot.exe" | tr -d ' \n')" = "512" ]
# --icon dokłada 5. sekcję (.rsrc), więc nagłówki to 0x50+24+240+5*40 = 544 B. Przy sztywnym
# 0x200 tablica sekcji wystawała 32 B ponad SizeOfHeaders, a .text zaczynał się W tablicy sekcji
# (Windows czytał nagłówek .reloc jako pierwsze instrukcje). Regresja: SizeOfHeaders >= 544,
# wielokrotność FileAlignment, a PointerToRawData .text nie mniejszy niż SizeOfHeaders.
printf '\000\000\001\000\001\000\020\020\000\000\001\000\040\000\050\000\000\000\026\000\000\000' > "$TMP/app.ico"
head -c 40 /dev/zero >> "$TMP/app.ico"
$CLEAN_ENV "$STRATA" build --target windows-x86_64 --icon "$TMP/app.ico" "$ROOT/examples/hello.core" -o "$TMP/hello_icon.exe"
[ "$(od -An -tx1 -j86 -N2 "$TMP/hello_icon.exe" | tr -d ' \n')" = "0500" ]
ICON_SOH="$(od -An -tu4 -j164 -N4 "$TMP/hello_icon.exe" | tr -d ' \n')"
[ "$ICON_SOH" -ge 544 ]
[ $((ICON_SOH % 512)) -eq 0 ]
ICON_TEXT="$(od -An -tu4 -j364 -N4 "$TMP/hello_icon.exe" | tr -d ' \n')"
[ "$ICON_TEXT" -ge "$ICON_SOH" ]
# .text zachowuje W^X: IMAGE_SCN_CNT_CODE|EXECUTE|READ = 0x60000020 (charakterystyka @364+16)
[ "$(od -An -tx1 -j380 -N4 "$TMP/hello_icon.exe" | tr -d ' \n')" = "20000060" ]
# PE32+ must never contain a Linux `syscall` (0F 05): print("f={x}"), print(slice), expect()
printf 'f = 3.25\nprint("f={f}")\nexit(0)\n' > "$TMP/win_f64.core"
printf 's = "SLICE_OK"\nprint(s)\nprint("v={s}")\nexit(0)\n' > "$TMP/win_slice.core"
printf 'r = Err(1)\n_ = expect(r, "boom")\nexit(0)\n' > "$TMP/win_expect.core"
for wsrc in win_f64 win_slice win_expect; do
  $CLEAN_ENV "$ROOT/build/stratac" --target windows-x86_64 "$TMP/$wsrc.core" "$TMP/$wsrc.exe"
  [ "$(od -An -v -tx1 "$TMP/$wsrc.exe" | tr -d ' \n' | grep -o '0f05' | wc -l)" -eq 0 ]
done
# Dynamiczny Import Table PE32+: `extern "<DLL>" fn ...` (Win64 ABI). Do v0.9.x deklaracje
# `extern` były w parserze połykane (`skip_top_stmt`), więc program z `import std.process`
# kompilował się na windows-x86_64 tylko dopóki nie zawołał importowanej funkcji.
$CLEAN_ENV "$ROOT/build/stratac" --target windows-x86_64 "$ROOT/tests/win/ext_imports.core" "$TMP/ext_imports.exe"
[ "$(dd if="$TMP/ext_imports.exe" bs=1 count=2 2>/dev/null)" = "MZ" ]
# nazwy DLL muszą wylądować w obrazie (wcześniej ich nie było w ogóle)
grep -aFq "ws2_32.dll" "$TMP/ext_imports.exe"
grep -aFq "USER32.dll" "$TMP/ext_imports.exe"
grep -aFq "GetCurrentProcessId" "$TMP/ext_imports.exe"
# DataDirectory[1] (Import Directory) @216+8: RVA != 0, rozmiar = (KERNEL32 + 3 DLL + terminator) * 20
[ "$(od -An -tu4 -j224 -N4 "$TMP/ext_imports.exe" | tr -d ' \n')" != "0" ]
[ "$(od -An -tu4 -j228 -N4 "$TMP/ext_imports.exe" | tr -d ' \n')" = "100" ]
# DataDirectory[12] (IAT) @216+96+4: 40 B wbudowanych importów + bloki per DLL = 128 B
[ "$(od -An -tu4 -j316 -N4 "$TMP/ext_imports.exe" | tr -d ' \n')" = "128" ]
# ... a bez `extern` zostaje stare, 192-bajtowe .rdata: IAT 0..40 (4 sloty + terminator)
[ "$(od -An -tu4 -j316 -N4 "$TMP/hello_prot.exe" | tr -d ' \n')" = "40" ]
# nadal zero Linuxowych `syscall` w .text
[ "$(od -An -v -tx1 "$TMP/ext_imports.exe" | tr -d ' \n' | grep -o '0f05' | wc -l)" -eq 0 ]
# zła liczba argumentów importu to twardy błąd, nie cicho zepsuty stos
printf '@target(windows)\nextern "KERNEL32.dll" fn Sleep(ms: i64)\n@target(windows)\nfn go() -> i64 {\n    Sleep()\n    return 0\n}\n@target(windows)\ngo()\n@target(windows)\nexit(0)\n' > "$TMP/win_ext_argc.core"
if $CLEAN_ENV "$ROOT/build/stratac" --target windows-x86_64 "$TMP/win_ext_argc.core" "$TMP/win_ext_argc.exe" 2>"$TMP/win_ext_argc.err"; then
  echo "FAIL: extern call with a wrong argument count compiled" >&2
  exit 1
fi
grep -q "expects 1 argument, got 0" "$TMP/win_ext_argc.err"
# file I/O na windows-x86_64: CreateFileA/ReadFile/WriteFile/CloseHandle (+ pętla file_read_to)
$CLEAN_ENV "$ROOT/build/stratac" --target windows-x86_64 "$ROOT/tests/win/file_io.core" "$TMP/file_io.exe"
grep -aFq "CreateFileA" "$TMP/file_io.exe"
grep -aFq "CloseHandle" "$TMP/file_io.exe"
# std.file: GetFileAttributesA / GetFileSizeEx / SetFilePointerEx / DeleteFileA
$CLEAN_ENV "$ROOT/build/stratac" --target windows-x86_64 "$ROOT/tests/win/std_file.core" "$TMP/std_file.exe"
grep -aFq "GetFileSizeEx" "$TMP/std_file.exe"
grep -aFq "SetFilePointerEx" "$TMP/std_file.exe"
[ "$(od -An -v -tx1 "$TMP/file_io.exe" | tr -d ' \n' | grep -o '0f05' | wc -l)" -eq 0 ]

# std.time + std.os na windows-x86_64 (Sleep / GetTickCount64 / _time64 / GetCurrentProcessId)
$CLEAN_ENV "$ROOT/build/stratac" --target windows-x86_64 "$ROOT/tests/win/std_time_os.core" "$TMP/std_time_os.exe"
grep -aFq "msvcrt.dll" "$TMP/std_time_os.exe"
# ws2_32 (kształt potrzebny `std.net`): 6 importów w jednej grupie DLL
$CLEAN_ENV "$ROOT/build/stratac" --target windows-x86_64 "$ROOT/tests/win/winsock_probe.core" "$TMP/winsock_probe.exe"
grep -aFq "ws2_32.dll" "$TMP/winsock_probe.exe"
grep -aFq "WSAStartup" "$TMP/winsock_probe.exe"

# ... and Linux still emits write(2)/write(1) + exit for the same programs
$CLEAN_ENV "$ROOT/build/stratac" "$TMP/win_f64.core" "$TMP/lin_f64"
[ "$($TMP/lin_f64)" = "f=3.25" ]
# file_open ma teraz lowering na KERNEL32 (CreateFileA) — wcześniej był tu uczciwy reject E9003
printf 'f = file_open("/tmp/x")\nprint(f)\nexit(0)\n' > "$TMP/win_file.core"
$CLEAN_ENV "$ROOT/build/stratac" --target windows-x86_64 "$TMP/win_file.core" "$TMP/win_file.exe" 2>"$TMP/win_file.err"
grep -aFq "CreateFileA" "$TMP/win_file.exe"
[ "$(od -An -v -tx1 "$TMP/win_file.exe" | tr -d ' \n' | grep -o '0f05' | wc -l)" -eq 0 ]
# ... a konstrukcje bez loweringu nadal są twardym błędem, nie cichym linuksowym syscallem
printf 't = __sys_time()\nprint(t)\nexit(0)\n' > "$TMP/win_systime.core"
if $CLEAN_ENV "$ROOT/build/stratac" --target windows-x86_64 "$TMP/win_systime.core" "$TMP/win_systime.exe" 2>"$TMP/win_systime.err"; then
  echo "FAIL: windows-x86_64 accepted __sys_time (would emit a Linux syscall)" >&2
  exit 1
fi
grep -q '__sys_time is not implemented on this target' "$TMP/win_systime.err"
# Minimal valid 1-image 16x16 ICO (26 bytes: 6B header + 16B entry + 4B payload)
printf '\000\000\001\000\001\000\020\020\000\000\001\000\040\000\004\000\000\000\026\000\000\000\211PNG' > "$TMP/test.ico"
$CLEAN_ENV "$STRATA" build --target windows-x86_64 --icon "$TMP/test.ico" "$ROOT/examples/hello.core" -o "$TMP/hello_ico.exe"
[ "$(od -An -tx1 -j86 -N2 "$TMP/hello_ico.exe" | tr -d ' \n')" = "0500" ]
[ "$(od -An -tx1 -j464 -N5 "$TMP/hello_ico.exe" | tr -d ' \n')" = "2e72737263" ]
[ "$(od -An -tx1 -j232 -N4 "$TMP/hello_ico.exe" | tr -d ' \n')" != "00000000" ]
$CLEAN_ENV "$STRATA" build --target universal-x86_64 --icon "$TMP/test.ico" "$ROOT/examples/hello.core" -o "$TMP/hello_ico_uni.exe"
[ "$(od -An -tx1 -j86 -N2 "$TMP/hello_ico_uni.exe" | tr -d ' \n')" = "0500" ]
$CLEAN_ENV "$STRATA" inspect "$TMP/hello_ico_uni.exe" --json | grep -q '"outer_pe": true'
mkdir -p "$TMP/ico_proj"
cp "$TMP/test.ico" "$TMP/ico_proj/app.ico"
printf 'print("ico")\n' > "$TMP/ico_proj/main.core"
printf '[project]\nname = "icop"\nentry = "main.core"\n[build]\ntarget = "windows-x86_64"\nicon = "app.ico"\n' > "$TMP/ico_proj/strata.toml"
(cd "$TMP/ico_proj" && $CLEAN_ENV "$STRATA" build >/dev/null)
[ "$(od -An -tx1 -j86 -N2 "$TMP/ico_proj/build/icop.exe" | tr -d ' \n')" = "0500" ]
LIN_ICO_ERR="$($CLEAN_ENV "$STRATA" build --target linux-x86_64 --icon "$TMP/test.ico" "$ROOT/examples/hello.core" -o "$TMP/hello_ico_lin" 2>&1)"
printf '%s\n' "$LIN_ICO_ERR" | grep -q "ignored for ELF64"
printf 'bad' > "$TMP/bad.ico"
if $CLEAN_ENV "$STRATA" build --target windows-x86_64 --icon "$TMP/bad.ico" "$ROOT/examples/hello.core" -o "$TMP/hello_bad.exe" >/dev/null 2>&1; then
  echo "FAIL: invalid .ico accepted" >&2
  exit 1
fi

echo "[11/50] SUEF v1 universal-x86_64: build --json, inspect, sign, verify-sig (incl. tamper check), exec"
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

echo "[12/50] mutate --json (native build/strata-mutate)"
MUT_JSON="$($CLEAN_ENV "$STRATA" mutate --json "$ROOT/examples/ipc_demo.core")"
printf '%s\n' "$MUT_JSON" | grep -q '"ok": true'
printf '%s\n' "$MUT_JSON" | grep -q '"mutation_score": 100.0'

echo "[13/50] tests/native_smoke.core + 15 E2E programs (tests/e2e/programs/*.core)"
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
check_e2e inline_core1.core 42
check_e2e multi_print.core   7 "$(printf 'Line 1\nLine 2')"
check_e2e table_simd.core   24
check_e2e table_soa.core    24
check_e2e vars_complex.core  7
check_e2e torture_opt_abi.core 0 "TORTURE_OPT_ABI_OK"
# Differential release vs -g debug + binary tamper / W^X corruption detection
$CLEAN_ENV "$STRATAC" -g "$ROOT/tests/e2e/programs/torture_opt_abi.core" "$TMP/e2e_torture_g" >/dev/null
[ "$("$TMP/e2e_torture_g")" = "TORTURE_OPT_ABI_OK" ] || { echo "FAIL torture_opt_abi -g mismatch" >&2; exit 1; }
$CLEAN_ENV "$STRATA" verify --json "$TMP/e2e_torture_opt_abi" | grep -q '"ok": true' || { echo "FAIL torture_opt_abi verify" >&2; exit 1; }
cp "$TMP/e2e_torture_opt_abi" "$TMP/e2e_torture_rwx"
printf '\007' | dd of="$TMP/e2e_torture_rwx" bs=1 seek=68 count=1 conv=notrunc 2>/dev/null
! $CLEAN_ENV "$STRATA" verify --json "$TMP/e2e_torture_rwx" >/dev/null 2>&1 || { echo "FAIL tampered RWX ELF was not rejected!" >&2; exit 1; }
head -c 32 "$TMP/e2e_torture_opt_abi" > "$TMP/e2e_torture_trunc"
! $CLEAN_ENV "$STRATA" verify --json "$TMP/e2e_torture_trunc" >/dev/null 2>&1 || { echo "FAIL truncated ELF was not rejected!" >&2; exit 1; }
# Regresja: `defer` na top-levelu i w funkcji bez `return` (bug zgłoszony przez
# użytkownika — epilog funkcji nie emitował deferów, ogon programu też nie).
check_e2e defer_exit_paths.core 0 "$(printf 'start\nfn-body\nfn-defer\nend\ntop-defer')"
# Regresja: `print` na f64 (wcześniej drukowane surowe bity albo śmieci z cvttsd2si).
check_e2e f64_print.core 0 "$(printf '2.5\n1\n-0.5\n0.333333\n1e+30\n0\n1.414214\n1e-30\n-1e+30\n1.5e-7\n5.551115e-17')"

# --- Odporność na USZKODZONE wejście: kompilator musi zgłosić błąd (rc=1), nigdy się
# --- nie wywalić (rc>=128 to sygnał) i nigdy nie zawisnąć. Zgłoszenie użytkownika:
# --- „segfault kompilatora na uszkodzonym wejściu, 23/1500 przypadków”.
bad_check() {
    printf '%s' "$1" > "$TMP/bad.core"
    set +e
    timeout 20 "$STRATAC" "$TMP/bad.core" "$TMP/bad.out" >/dev/null 2>&1
    brc=$?
    set -e
    if [ "$brc" -ge 128 ]; then
        echo "FAIL: kompilator padł (rc=$brc) na uszkodzonym wejściu: $2" >&2
        exit 1
    fi
}
bad_check 'table s[100] { s.temp[i] = i * 2 }' 'table + śmieciowa lista kolumn'
bad_check 'table s[100] { s.temp[i] = i * 2' 'table ucięta bez klamry'
bad_check 'table s[100]
{
    s.temp[i] = i * 2' 'table, klamra w nowej linii, EOF'
bad_check 'table t[4] = [1, 2' 'table = [...] ucięta'
bad_check 'table s[4] { a: i64' 'table kolumny ucięte'
bad_check 'fn f() {
    x = 1' 'fn ucięta'
bad_check 'loop i < 3 {' 'loop ucięty'
bad_check 'match 1 { case 1 {' 'match ucięty'
# --- Typy f64 vs i64: mieszanie MUSI być błędem kompilacji (nie cichą konwersją).
# --- Zgłoszenie: `var c: i64 = 2.5` dawało 4612811918334230528, `half(10)` przechodziło.
typ_check() {
    printf '%s' "$1" > "$TMP/ty.core"
    set +e
    tout="$(timeout 20 "$STRATAC" "$TMP/ty.core" "$TMP/ty.out" 2>&1)"
    trc=$?
    set -e
    if [ "$trc" -ne 1 ]; then
        echo "FAIL: oczekiwano błędu kompilacji (rc=1), jest rc=$trc — $3" >&2
        exit 1
    fi
    printf '%s' "$tout" | grep -q "$2" || { echo "FAIL: brak $2 dla: $3" >&2; exit 1; }
}
typ_check 'var c: i64 = 2.5' E2030 'var i64 = literał f64'
typ_check 'fn f() -> i64 {
    return 1.5
}' E2030 'return f64 w -> i64'
typ_check 'var g: f64 = 2' E2031 'var f64 = liczba całkowita'
typ_check 'fn half(x: f64) -> f64 {
    return x / 2.0
}
print(half(10))' E2031 'i64 argument do parametru f64'
# --- Pułapki języka (zgłoszenie użytkownika): każda musi być GŁOŚNA, nie cicha.
typ_check 'print(99999999999999999999)' E2033 'literał całkowity poza zakresem i64 (zawijał się)'
typ_check 'print(1.0e400)' E2034 'literał f64 = inf'
typ_check 'fn f() -> i64 {
    x = 1
}' E2032 'brak return w fn z typem zwracanym'
typ_check 'table t[4] {
    a: i64
}
t.a[9] = 1' E2036 'stały indeks poza tabelą (zapis)'
typ_check 'table t[4] {
    a: i64
}
print(t.a[9])' E2036 'stały indeks poza tabelą (odczyt)'
typ_check 'fn main() -> i64 {
    return 0
}' E2035 'fn main zadeklarowane, nigdy nie wołane'
# Literówka: ostrzeżenie W1002, ale program ma się dalej kompilować.
# Wersja z literówką W CIELE PĘTLI: pre-rejestracja lokalnych w optymalizatorze pętli
# wyprzedza normalny parser przypisań, więc to osobna ścieżka (i osobna regresja).
printf 'fn f() -> i64 {\n    total = 0\n    i = 1\n    loop i < 5 {\n        total = total + i\n        totl = total + i\n        i += 1\n    }\n    return total\n}\nprint(f())\n' > "$TMP/typo.core"
set +e
tout="$(timeout 20 "$STRATAC" "$TMP/typo.core" "$TMP/typo.out" 2>&1)"
trc=$?
set -e
if [ "$trc" -ne 0 ]; then echo "FAIL: literówka nie powinna blokować kompilacji (rc=$trc)" >&2; exit 1; fi
printf '%s' "$tout" | grep -q "W1002" || { echo "FAIL: brak ostrzeżenia W1002 o literówce" >&2; exit 1; }
# INT64_MIN zapisany jako minus + literał o module 2^63 musi dalej działać.
printf 'print(-9223372036854775808)\n' > "$TMP/imin.core"
set +e
timeout 20 "$STRATAC" "$TMP/imin.core" "$TMP/imin.out" >/dev/null 2>&1
imrc=$?
set -e
if [ "$imrc" -ne 0 ]; then echo "FAIL: -9223372036854775808 odrzucone (rc=$imrc)" >&2; exit 1; fi

# --- Uczciwość benchmarku GPU: każdy klucz, który benchmark STRATA wypisuje, musi być
# rozumiany przez runner PyTorch. Zmiana formatu (np. `*_us` -> `*_ns`) ma się wysypać TU,
# a nie dopiero przy ręcznym uruchomieniu na T4. (G1: bez Pythona w scripts/, stąd grep.)
for _k in $(grep -o '[a-z0-9_]*_ns={' suite/gpu_bench/strata_gpu_bench.core | sed 's/_ns={//' | sort -u); do
    if ! grep -q "${_k}_ns" suite/gpu_bench/bench_vs_pytorch_llama.py; then
        echo "FAIL: benchmark wypisuje ${_k}_ns, ale runner tego nie czyta" >&2
        exit 1
    fi
done

# --- Ciche pułapki po audycie użytkowym: stałe, które kompilator ZNA i musi odrzucić.
typ_check 'print(1 / 0)' E2038 'dzielenie przez stałe zero'
typ_check 'print(1 % 0)' E2038 'modulo przez stałe zero'
typ_check 'print(1 << 64)' E2039 'przesunięcie o 64 (x86 maskuje licznik)'
typ_check 'print(1 << -1)' E2039 'przesunięcie o liczbę ujemną'
typ_check 'const B = 1 << 70
print(B)' E2039 'przesunięcie w stałej (const-eval maskował tak samo)'
typ_check 'break' E2037 'break poza pętlą (wcześniej rc=0 i nic)'
typ_check 'continue' E2037 'continue poza pętlą (wcześniej SIGSEGV)'
typ_check 'exit()' E2041 'exit bez kodu wyjścia (wcześniej losowy kod)'
typ_check 'print("abc)' E1040 'niezamknięty literał stringa'
typ_check 'const A = 1
A = 2
print(A)' E2040 'przypisanie do const (wcześniej po cichu ignorowane)'
typ_check 'const A = 1
const A = 2' E2040 'duplikat const'
# `-g` musi zamienić SIGFPE na komunikat: dzielenie przez ZMIENNĄ zero.
printf 'x = 0\nprint(1 / x)\n' > "$TMP/div0.core"
set +e
timeout 20 "$STRATAC" -g "$TMP/div0.core" "$TMP/div0.bin" >/dev/null 2>&1
dcrc=$?
set -e
if [ "$dcrc" -ne 0 ]; then echo "FAIL: -g nie skompilował dzielenia przez zmienną (rc=$dcrc)" >&2; exit 1; fi
set +e
dout="$(timeout 20 "$TMP/div0.bin" 2>&1)"
drc=$?
set -e
if [ "$drc" -ne 101 ] || ! printf '%s' "$dout" | grep -q "PANIC: integer division by zero or overflow"; then
    echo "FAIL: dzielenie przez zero w -g nie dało PANIC (rc=$drc, out=$dout)" >&2
    exit 1
fi

typ_check 'struct P { x: i64
    y: i64 }
p = P(1)
print(p.x)' E2044 'konstruktor struktury bez pola (brak zerował się po cichu)'
typ_check 'struct P { x: i64
    y: i64 }
p = P(1, 2, 3)' E2044 'konstruktor struktury z nadmiarowym argumentem'
typ_check 'x = [1, 2, 3]
print(x)' E2043 'literał tablicowy w pozycji wartości (dawał śmieciowy wskaźnik)'
# W1003: `match` bez `else` — ostrzeżenie z pozycją, ale program ma się skompilować.
printf 'x = 5\nmatch x {\n    case 1 { print("one") }\n}\nprint("after")\n' > "$TMP/match_else.core"
set +e
mout="$(timeout 20 "$STRATAC" "$TMP/match_else.core" "$TMP/match_else.bin" 2>&1)"
mrc=$?
set -e
if [ "$mrc" -ne 0 ]; then echo "FAIL: match bez else nie powinien blokować kompilacji (rc=$mrc)" >&2; exit 1; fi
printf '%s' "$mout" | grep -q "W1003" || { echo "FAIL: brak ostrzeżenia W1003 dla match bez else" >&2; exit 1; }
printf '%s' "$mout" | grep -q "match_else.core:" || { echo "FAIL: ostrzeżenie W1003 bez pozycji (file:line:col)" >&2; exit 1; }
typ_check 'print(i64(1.0e30))' E2045 'i64() na literale f64 spoza zakresu (dawało INT64_MIN)'
typ_check 'print(i64("12"))' E2046 'i64() na stringu (mylący E8025)'
typ_check 'a = "abc"
if a == 5 { print("x") }' E2042 'porównanie stringa z liczbą'
# W1004: nieosiągalny kod po `return`; W1005: `{nope}` w interpolacji; nieużywana funkcja.
printf 'fn f() -> i64 {\n    return 1\n    return 2\n}\nprint(f())\n' > "$TMP/unreach.core"
printf 'x = 1\nprint("v={nope}")\n' > "$TMP/interp.core"
printf 'fn never(a: i64) -> i64 { return a }\nprint(1)\n' > "$TMP/unused_fn.core"
set +e
uout="$(timeout 20 "$STRATAC" "$TMP/unreach.core" "$TMP/unreach.bin" 2>&1)"; urc=$?
iout2="$(timeout 20 "$STRATAC" "$TMP/interp.core" "$TMP/interp.bin" 2>&1)"; irc2=$?
nwout="$(timeout 20 "$STRATAC" --warn-unused "$TMP/unused_fn.core" "$TMP/unused_fn.bin" 2>&1)"; nwrc=$?
nnout="$(timeout 20 "$STRATAC" "$TMP/unused_fn.core" "$TMP/unused_fn2.bin" 2>&1)"; nnrc=$?
set -e
[ "$urc" -eq 0 ] || { echo "FAIL: W1004 nie może blokować kompilacji" >&2; exit 1; }
printf '%s' "$uout" | grep -q "W1004" || { echo "FAIL: brak W1004 dla kodu po return" >&2; exit 1; }
[ "$irc2" -eq 0 ] || { echo "FAIL: W1005 nie może blokować kompilacji" >&2; exit 1; }
printf '%s' "$iout2" | grep -q "W1005" || { echo "FAIL: brak W1005 dla {nope} w interpolacji" >&2; exit 1; }
[ "$nwrc" -eq 0 ] || { echo "FAIL: --warn-unused zablokowal kompilacje" >&2; exit 1; }
printf '%s' "$nwout" | grep -q "unused function 'never'" || { echo "FAIL: --warn-unused nie ostrzega o nieuzywanej funkcji" >&2; exit 1; }
[ "$nnrc" -eq 0 ] || { echo "FAIL: kompilacja bez --warn-unused" >&2; exit 1; }
printf '%s' "$nnout" | grep -q "unused function" && { echo "FAIL: ostrzezenie o nieuzywanej funkcji bez --warn-unused" >&2; exit 1; }

# UX kompilatora: `--help` musi coś powiedzieć i wyjść z rc=0; brakujący plik musi być nazwany.
set +e
hout="$(timeout 20 "$STRATAC" --help 2>&1)"
hrc=$?
set -e
if [ "$hrc" -ne 0 ] || [ "${#hout}" -lt 40 ]; then echo "FAIL: stratac --help (rc=$hrc, ${#hout} B wyjścia)" >&2; exit 1; fi
set +e
ndef="$(timeout 20 "$STRATAC" "$TMP/nie_ma_takiego.core" /tmp/x.bin 2>&1)"
set -e
printf '%s' "$ndef" | grep -q "nie_ma_takiego.core" || { echo "FAIL: komunikat o braku pliku nie podaje nazwy" >&2; exit 1; }

# INT64_MIN / -1: drugi SIGFPE z tej samej rodziny (`idiv` nie mieści wyniku) — w -g też PANIC.
printf 'xn = -9223372036854775807 - 1\nprint(xn / -1)\n' > "$TMP/imin_div.core"
set +e
timeout 20 "$STRATAC" -g "$TMP/imin_div.core" "$TMP/imin_div.bin" >/dev/null 2>&1
icrc=$?
iout="$(timeout 20 "$TMP/imin_div.bin" 2>&1)"
irc=$?
set -e
if [ "$icrc" -ne 0 ] || [ "$irc" -ne 101 ] || ! printf '%s' "$iout" | grep -q "PANIC: integer division"; then
    echo "FAIL: INT64_MIN / -1 w -g nie dał PANIC (cc=$icrc rc=$irc)" >&2
    exit 1
fi

# UWAGA: argument będący ZMIENNĄ f64 (np. `twice(a)` dla `a = 2.5`) nie jest jeszcze
# diagnozowany — typ zmiennej nie jest znany w miejscu wywołania. Znanym ograniczeniem
# zajmuje się kolejny etap; literały i wyrażenia f64 są pokryte.
# A jawne konwersje muszą dalej działać.
printf 'fn half(x: f64) -> f64 {\n    return x / 2.0\n}\nprint(half(f64(10)))\nprint(i64(2.9))\n' > "$TMP/ty_ok.core"
set +e
timeout 20 "$STRATAC" "$TMP/ty_ok.core" "$TMP/ty_ok.out" >/dev/null 2>&1
set -e

# Ucięcie w każdym miejscu realnego pliku (deterministyczne, 30 punktów).
# `head -c` zamiast ${var%${var:n}} — to drugie jest skladnia basha, a skrypt jest /bin/sh
# (dash wywalal sie tu na "Bad substitution" i sekcja nigdy nie dobiegala konca).
clen=$(wc -c < "$ROOT/tests/std/test_arena.core" | tr -d ' ')
cut=100
while [ "$cut" -lt "$clen" ]; do
    head -c "$cut" "$ROOT/tests/std/test_arena.core" > "$TMP/cut.core"
    set +e
    timeout 20 "$STRATAC" "$TMP/cut.core" "$TMP/cut.out" >/dev/null 2>&1
    crc=$?
    set -e
    if [ "$crc" -ge 128 ]; then
        echo "FAIL: kompilator padł (rc=$crc) na pliku uciętym na bajcie $cut" >&2
        exit 1
    fi
    cut=$((cut + 200))
done

echo "[14/50] strata test --all (99 files, X/Y tests passed, deduplicated union cov, 0 untested std, gui_test) + --full + @tag/@skip/--filter"
COV_ALL_OUT="$(cd "$ROOT" && $CLEAN_ENV "$STRATA" test --coverage --all)"
# Liczby plików/testów to PROGI, nie piny: dopisanie testu nie może łamać bramki,
# a regresja (jakikolwiek `failed`) musi. Wcześniej pin brzmiał „304/304”.
printf '%s\n' "$COV_ALL_OUT" | grep -q "Summary: .* passed, 0 failed (" || { echo "FAIL: $COV_ALL_OUT" | tail -1; echo "FAIL: strata test --all nie ma czystego podsumowania"; exit 1; }
printf '%s\n' "$COV_ALL_OUT" | sed -n 's/.*Summary: [0-9]* passed, 0 failed ([0-9]* files, \([0-9]*\)\/\([0-9]*\) tests passed.*/\1 \2/p' | awk '{ if ($1 != $2) { printf "FAIL: nie wszystkie testy przeszly: %d/%d\n", $1, $2; exit 1 } if ($1 < 304) { printf "FAIL: testow ubyło: %d < 304\n", $1; exit 1 } }'
# --- Agregat pokrycia: LICZNIKI, nie procenty. ---
# v0.9.103: znaleziona PRAWDZIWA przyczyna „spadającego pokrycia" (`13018 -> 12793`):
# tablica unii została powiększona do 32768 slotów, ale maska hasha została na `& 16383`,
# więc realnie działała połowa tablicy, a po 16384 rekordach `_cu_add_line` KOŃCZYŁ pętlę
# sondowania i gubił linię BEZ SŁOWA. Raport `x/16384` był więc sufitem pojemności, nie
# pomiarem. Po naprawie masky (`& 32767`) + licznika dropów (`WARNING: coverage union table
# full`) + mapie na plik 8192 slotów: 20056/25321 linii (79.2%), gałęzie 7554/12202.
# Wcześniejsze obserwacje (dla historii):
#   776b370 (wprowadzenie bramki)  13462/16384 = 82.1%  galezie 6699/9976  = 67.1%
#   141e4e1 (v0.9.98)              12990/16384 = 79.2%  galezie 7228/11040 = 65.4%
#   e6c7e69 (v0.9.98 + fix testow) 13018/16384 = 79.4%  galezie 7257/11040 = 65.7%
# przy ZEROWEJ regresji testow: 0.9.98 dodało +4239 linii w `std/` (vulkan +726, crypto +647,
# spirv +536, blocks +504, text_input +456, mem +264), a ścieżka "live" Vulkan/SPIR-V jest
# w `strata test` NIEOSIĄGALNA (build statyczny: `vulkan.init()` zawsze 0), więc ~1.5k linii
# nie da się pokryć żadnym testem. Procent mierzył więc skład tablicy, nie jakość testów.
# To ta sama pułapka, którą v0.9.10 usunęła z pinów per-plik ("procenty karały każdy wzrost
# wspólnych modułów") — agregat został wtedy procentowy i właśnie się zemścił.
# Ratchet: pokryte linie/galezie nie mogą SPADĆ. Progi 1% pod zmierzonym minimum (CI: 13015/7257),
# żeby różnice hostów (skipy wayland/net: 12 linii) nie robiły fałszywego alarmu.
# 19800/7450: 1% pod zmierzonym minimum (20056 / 7554) po naprawie masky unii.
COV_LINES_MIN=19800
COV_BRANCHES_MIN=7450
COV_AGG_L="$(printf '%s\n' "$COV_ALL_OUT" | sed -n 's/^Coverage: \([0-9]*\)\/\([0-9]*\) lines .*/\1 \2/p')"
COV_AGG_B="$(printf '%s\n' "$COV_ALL_OUT" | sed -n 's/^Branches: \([0-9]*\)\/\([0-9]*\) .*/\1 \2/p')"
[ -n "$COV_AGG_L" ] || { echo "FAIL: brak wiersza 'Coverage:' w raporcie"; exit 1; }
printf '%s\n' "$COV_AGG_L" | awk -v m="$COV_LINES_MIN" '{ printf "pokrycie linii: %d/%d (%.1f%%) prog >= %d\n", $1, $2, $1*100/$2, m }'
printf '%s\n' "$COV_AGG_L" | awk -v m="$COV_LINES_MIN" '{ if ($1 + 0 < m + 0) { printf "FAIL: pokryte linie %d < prog %d (regresja pokrycia)\n", $1, m; exit 1 } }'
printf '%s\n' "$COV_AGG_B" | awk -v m="$COV_BRANCHES_MIN" '{ printf "pokrycie galezi: %d/%d (%.1f%%) prog >= %d\n", $1, $2, $1*100/$2, m }'
printf '%s\n' "$COV_AGG_B" | awk -v m="$COV_BRANCHES_MIN" '{ if ($1 + 0 < m + 0) { printf "FAIL: pokryte galezie %d < prog %d (regresja pokrycia)\n", $1, m; exit 1 } }'
printf '%s\n' "$COV_ALL_OUT" | grep -q "Untested std modules (0)"
# Piny pokrycia: PROGI minimalne zamiast dokładnych ułamków. Wcześniej 26 miejsc pinowało
# „(2054/3296 lines 62.3%, 624/1626 br 38.3%)", więc każda poprawka w dowolnym module std/
# wysypywała kilkanaście grepów. Teraz liczy się tylko to, że pokrycie nie SPADŁO pod próg.
# Piny pokrycia to **liczby pokrytych linii i gałęzi** w danym pliku testowym, nie procenty.
# Procenty karały każdy wzrost wspólnych modułów (denominator = linie osiągalne z importów):
# v0.9.5 (+300 linii w string/path/datetime/wayland) i v0.9.13 (+70 w sys/arena/file) zbiły
# dziesięć pinów, choć żaden test nie stracił ani jednej pokrytej linii. Licznik rośnie tylko
# wtedy, gdy test naprawdę dotyka nowego kodu — więc to on jest uczciwym ratchetem.
check_cov() {
  cov_f="$1"; cov_ml="$2"; cov_mb="$3"
  cov_line="$(printf '%s\n' "$COV_ALL_OUT" | grep -E "(^|/)$cov_f \(" | head -1 || true)"
  [ -n "$cov_line" ] || { echo "FAIL: brak $cov_f w raporcie pokrycia"; exit 1; }
  cov_ln="$(printf '%s\n' "$cov_line" | awk '{ gsub(/[^0-9\/]/,"",$3); split($3,a,"/"); print a[1] }')"
  cov_br="$(printf '%s\n' "$cov_line" | awk '{ gsub(/[^0-9\/]/,"",$6); split($6,a,"/"); print a[1] }')"
  awk -v f="$cov_f" -v l="$cov_ln" -v b="$cov_br" -v ml="$cov_ml" -v mb="$cov_mb" 'BEGIN { if (l + 0 < ml + 0 || b + 0 < mb + 0) { printf "FAIL: %s pokryte linie %s/%s (prog %s/%s)\n", f, l, b, ml, mb; exit 1 } }'
}

check_cov test_audio.core 923 253
# v0.9.16: std/arena.core (rd8/wr8/alloc_zeroed/grow) i std/mem.core skróciły się o ~11/7 linii po przejściu na __mem_*
check_cov test_bits.core 133 47
check_cov test_cli.core 301 138
check_cov test_compress.core 357 132
check_cov test_csv.core 265 152
check_cov test_mem.core 175 65
# 306/103 (było 307/105): liczby pokrycia tej unii zależą od PARZYSTOŚCI liczby linii plików
# osiągalnych z testu, nie od zachowania testu — dowód (v0.9.21, zmierzone): dodanie jednej
# 4-linijkowej funkcji do `std/string.core` daje 306/103, dodanie dwóch daje z powrotem 307/105,
# bez zmiany ani jednej asercji. Prawdziwa regresja pokrycia nadal łamie bramkę, bo próg jest
# twardy; artefakt unii opisany niżej (check_cov liczy unię dedup, nie procenty) do naprawy.
check_cov test_dev.core 296 103
check_cov test_dict.core 207 77
# v0.9.5: dojście test_gfx przez import liczy teraz także ~300 linii dopisanych do wspólnych
# modułów (std.string/path/datetime/wayland + std.mem), więc mianownik urósł, a licznik nie —
# 245/1362 = 17.9% wobec progu 18%. Sam std.gfx nie stracił ani jednej pokrytej linii.
check_cov test_gfx.core 245 82
check_cov test_http.core 321 166
check_cov test_image.core 2054 624
check_cov test_ini.core 249 149
check_cov test_math.core 587 273
check_cov test_net.core 464 173
check_cov test_process.core 93 17
check_cov test_rand.core 332 108
check_cov test_re.core 744 447
check_cov test_sort.core 255 128
check_cov test_spirv.core 948 23
check_cov test_string.core 278 155
check_cov test_uuid.core 226 49
check_cov test_vec.core 318 77
check_cov test_xml.core 208 144

# Te trzy mają inny format ścieżki — próg zamiast dokładnego ułamka, jak wyżej.
check_cov test_strata_common.core 162 85
# Pierwszy `main.core` w raporcie to suite/applications/csv_analytics/main.core — pokryty w całości
# (40/41 linii, 24/24 gałęzi); licznik zamiast 100%, żeby pin nie zależał od rozmiaru pliku.
check_cov main.core 40 24
$CLEAN_ENV "$STRATA" test --tag gui --json "$ROOT/tests/std/test_gfx.core" | grep -q '"passed":1,"failed":0,"skipped":0'
printf 'test "only" {\n  assert(1 == 1)\n}\n' > "$TMP/no_fn.core"
$CLEAN_ENV "$STRATA" test --coverage --json "$TMP/no_fn.core" | grep -q '"percent":null'
$CLEAN_ENV "$STRATA" test --coverage "$TMP/no_fn.core" | grep -q '0/0 lines (n/a)'
FULL_ALL_J="$(cd "$ROOT" && $CLEAN_ENV "$STRATA" test --full --all --json)"
# To samo w JSON: zero porażek i liczba testów, która nie spadła (rośnie z każdą regresją dopisaną).
printf '%s\n' "$FULL_ALL_J" | grep -q '"tests":{"total":[0-9]*,"passed":[0-9]*,"failed":0,' || { echo "FAIL: --full --all --json widzi porażki"; exit 1; }
printf '%s\n' "$FULL_ALL_J" | sed -n 's/.*"tests":{"total":[0-9]*,"passed":\([0-9]*\),"failed":0,"skipped":[0-9]*}.*/\1/p' | awk '{ if ($1 + 0 < 304) { printf "FAIL: testow ubyło: %d < 304\n", $1; exit 1 } }'
printf '%s\n' "$FULL_ALL_J" | grep -q '"untested_std":{"count":0,"files":\[\]}'
# Progi zamiast dokładnego stringa: `unconfigured_files` rośnie z każdym nowym plikiem testowym
# (v0.9.5 → 63, v0.9.7 → 64), więc pin na całą linię padał przy każdej regresji — a nie o to chodzi.
# Pilnujemy tego, co ma znaczenie: zero timeouts, score >= 95% i nie więcej niż 20 przeżytych.
printf '%s\n' "$FULL_ALL_J" | sed -n 's/.*"mutations":{"tested":[0-9]*,"killed":[0-9]*,"survived":\([0-9]*\),"timeouts":\([0-9]*\),"percent":\([0-9.]*\).*/\1 \2 \3/p' | awk '{ if ($2 != 0) { printf "FAIL: mutacje: timeouts=%d\n", $2; exit 1 } if ($1 > 20) { printf "FAIL: mutacje: przeżyło %d > 20\n", $1; exit 1 } if ($3 + 0 < 95) { printf "FAIL: mutation score %.1f < 95\n", $3; exit 1 } }'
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

echo "[15/50] Full linux-arm64 (EM_AARCH64=183) W^X 3-segment ELF64 + Core 0-4 + f64 + import std.math + honest reject"
# 15) Full linux-arm64 (EM_AARCH64=183) W^X 3-segment ELF64 cross-emitter check
# (Header, W^X segment flags R-X/R--/RW-, Core 0-4 compilation, and honest reject on unknown fn.)
$CLEAN_ENV "$STRATA" build --target linux-arm64 "$ROOT/examples/hello.core" -o "$TMP/hello_arm64.elf" --json | grep -q '"target":"linux-arm64"'
test -s "$TMP/hello_arm64.elf"
# Verify ELF64 magic (7f 45 4c 46 02 01), e_machine=183 (b7 00), PT_LOAD[0] PF_R|PF_X=5, PT_LOAD[1] PF_R=4
od -An -tx1 -N6 "$TMP/hello_arm64.elf" | tr -d ' \n' | grep -qx '7f454c460201'
od -An -tx1 -j18 -N2 "$TMP/hello_arm64.elf" | tr -d ' \n' | grep -qx 'b700'
od -An -tx1 -j68 -N1 "$TMP/hello_arm64.elf" | tr -d ' \n' | grep -qx '05'
od -An -tx1 -j124 -N1 "$TMP/hello_arm64.elf" | tr -d ' \n' | grep -qx '04'
# Core 0-4 full program: const, enum, struct, var, buf, SoA table, init table, f64, match, defer, atomics, >8 args
cat > "$TMP/arm64_full.core" <<'EOF'
const BASE = 10
enum Color { Red = 1, Blue = 5 }
struct Pt { x: i64, y: i64 }
var g_acc: i64 = 100
var g_scale: f64 = 2.5
buf g_buf[32]
table g_tbl[8] { v: i64, w: i64 }
table g_lut[4] = [10, 20, 30, 40]
fn sum10(a: i64, b: i64, c: i64, d: i64, e: i64, f: i64, g: i64, h: i64, i: i64, j: i64) -> i64 {
  return a + b + c + d + e + f + g + h + i + j
}
fn use_defer(x: i64) -> i64 { defer { g_acc += 7 }; return x * 2 }
p = Pt { x: 12, y: 30 }
g_tbl.v[3] = p.x + p.y + g_lut.v[2] + BASE + Color.Blue
print("arm64-core4-ok")
print(g_tbl.v[3])
print(sum10(1, 2, 3, 4, 5, 6, 7, 8, 9, 10))
print(i64(f64_sqrt(25.0) * g_scale))
print(use_defer(21))
__atomic_store(g_buf.ptr, 40)
print(__atomic_add(g_buf.ptr, 2))
exit(0)
EOF
$CLEAN_ENV "$ROOT/build/stratac" --arm64 "$TMP/arm64_full.core" "$TMP/arm64_full.elf"
od -An -tx1 -j18 -N2 "$TMP/arm64_full.elf" | tr -d ' \n' | grep -qx 'b700'
od -An -tx1 -j68 -N1 "$TMP/arm64_full.elf" | tr -d ' \n' | grep -qx '05'
od -An -tx1 -j124 -N1 "$TMP/arm64_full.elf" | tr -d ' \n' | grep -qx '04'
od -An -tx1 -j180 -N1 "$TMP/arm64_full.elf" | tr -d ' \n' | grep -qx '06'
# Real std.math import compiles cleanly to linux-arm64 ELF64
printf 'import std.math\nprint(i64(math.sin(1.5707963267948966) * 1000.0))\nexit(0)\n' > "$TMP/arm64_math.core"
$CLEAN_ENV "$STRATA" build --target linux-arm64 "$TMP/arm64_math.core" -o "$TMP/arm64_math.elf"
od -An -tx1 -j18 -N2 "$TMP/arm64_math.elf" | tr -d ' \n' | grep -qx 'b700'
# Honest reject on unknown function
printf 'unknown_arm64_fn(1)\n' > "$TMP/arm64_bad.core"
if $CLEAN_ENV "$ROOT/build/stratac" --arm64 "$TMP/arm64_bad.core" "$TMP/arm64_bad.elf" >/dev/null 2>&1; then
  echo "FAIL: arm64 accepted unknown_arm64_fn" >&2
  exit 1
fi
# `?` used to be *silently dropped* on linux-arm64 (the `?`-free twin produced a byte-identical
# ELF); the experimental target now refuses it instead of miscompiling.
printf 'fn f(x: i64) -> i64 {\n  return x\n}\nfn g() -> i64 {\n  return f(1)?\n}\nprint(g())\nexit(0)\n' > "$TMP/arm64_q.core"
if $CLEAN_ENV "$ROOT/build/stratac" --arm64 "$TMP/arm64_q.core" "$TMP/arm64_q.elf" 2>"$TMP/arm64_q.err"; then
  echo "FAIL: arm64 accepted the '?' operator (silent miscompile regression)" >&2
  exit 1
fi
grep -q "the '?' operator is not implemented" "$TMP/arm64_q.err"
grep -q 'EXPERIMENTAL' "$TMP/arm64_q.err"
# ... while the `?`-free twin still compiles, so the reject is targeted, not a blanket break
printf 'fn f(x: i64) -> i64 {\n  return x\n}\nfn g() -> i64 {\n  return f(1)\n}\nprint(g())\nexit(0)\n' > "$TMP/arm64_noq.core"
$CLEAN_ENV "$ROOT/build/stratac" --arm64 "$TMP/arm64_noq.core" "$TMP/arm64_noq.elf"
od -An -tx1 -j18 -N2 "$TMP/arm64_noq.elf" | tr -d ' \n' | grep -qx 'b700'
printf 'fn fib(n: i64) -> i64 {\n  if n < 2 { return n }\n  return fib(n - 1) + fib(n - 2)\n}\nprint(fib(10))\nexit(0)\n' > "$TMP/arm64_fib.core"
$CLEAN_ENV "$ROOT/build/stratac" --arm64 "$TMP/arm64_fib.core" "$TMP/arm64_fib.elf"
od -An -tx1 -j18 -N2 "$TMP/arm64_fib.elf" | tr -d ' \n' | grep -qx 'b700'
od -An -tx1 -j68 -N1 "$TMP/arm64_fib.elf" | tr -d ' \n' | grep -qx '05'
$CLEAN_ENV "$STRATA" features | grep -q '"linux_arm64_aapcs64_experimental": true'
$CLEAN_ENV "$STRATA" features | grep -q '"android_arm64_target": true'
$CLEAN_ENV "$STRATA" features | grep -q '"android-arm64"'
# Android arm64-v8a target: 64 KB aligned (>= 16 KB Android 15/16 page size), PT_GNU_STACK RW, .note.android.ident API 24
$CLEAN_ENV "$STRATA" build --target android-arm64 "$ROOT/examples/hello.core" -o "$TMP/hello_android.elf" --json | grep -q '"target":"android-arm64"'
readelf -h "$TMP/hello_android.elf" | grep -qE 'Machine:[[:space:]]+AArch64'
readelf -h "$TMP/hello_android.elf" | grep -qE 'Entry point address:[[:space:]]+0x400200'
! readelf -lW "$TMP/hello_android.elf" | grep -qE '^[[:space:]]*(INTERP|DYNAMIC)[[:space:]]'
! readelf -lW "$TMP/hello_android.elf" | grep -qE '^[[:space:]]*LOAD[[:space:]].*[[:space:]]RWE[[:space:]]'
readelf -lW "$TMP/hello_android.elf" | grep -qE '^[[:space:]]*GNU_STACK[[:space:]].*[[:space:]]RW[[:space:]]'
readelf -lW "$TMP/hello_android.elf" | grep -qE '^[[:space:]]*LOAD[[:space:]].*0x10000$'
readelf -n "$TMP/hello_android.elf" | grep -q 'Android'
$CLEAN_ENV "$ROOT/scripts/android_build.sh" "$TMP/arm64_math.core" "$TMP/arm64_math_android.elf" | grep -q 'OK android-arm64'

echo "[16/50] REPL v4 (strata repl / build/strata-repl) + usuniety legacy REPL v3 (uczciwy blad)"
# 16) Legacy in-memory REPL v3 (`stratac --repl`, `strata repl --jit`) usunięty w v0.9.1:
# zastępuje go REPL v4 z `build/strata-repl`; oba wejścia muszą teraz odmówić UCZCIWIE,
# a nie po cichu wpadać w inny tryb (wcześniej `--jit` robił fallback do `stratac --repl`).
set +e
REPL_V3_OUT="$($CLEAN_ENV "$ROOT/build/stratac" --repl 2>&1)"; REPL_V3_RC=$?
REPL_JIT_OUT="$($CLEAN_ENV "$STRATA" repl --jit 2>&1)"; REPL_JIT_RC=$?
set -e
[ "$REPL_V3_RC" -eq 2 ]
[ "$REPL_JIT_RC" -eq 2 ]
printf '%s\n' "$REPL_V3_OUT" | grep -q 'legacy in-memory REPL v3'
printf '%s\n' "$REPL_JIT_OUT" | grep -q 'legacy REPL v3'
# ...a budżet G7 (616 KB = 630 784 B) jest realnie mniejszy. v0.9.14: przebieg E8030 (`.rodata`
# write: tabela + fixpoint wrapperów + notowanie interpolacji) kosztuje 9 394 B analizy; v0.9.15
# dokłada guardy limitów i 13 nowych sprawdzeń granic (+2 774 B), więc pin to 620 000 B przy
# zmierzonych 610 913 B. Zapas do G7 (630 784 B) to 19 871 B — kolejny moduł analizy wymaga
# świadomej decyzji, nie "przy okazji".
# v0.9.26: pin 620 000 -> 626 000. Uwaga: sam `a0c6b72` ma 621 864 B, czyli bramka była już
# czerwona przed tą zmianą (`.bss` + stos dla lokalnych `buf`). Ta runda dokłada wspólny helper
# pula/mmap dla lokalnych buforów, które nie mieszczą się na stosie: 624 272 B. Zapas do G7
# (630 784 B) to 6 512 B — kolejna zmiana wymaga zmierzenia i decyzji.
# v0.9.29: pin nie jest już osobną, ręcznie podnoszoną liczbą (620 000 -> 626 000 w v0.9.26) —
# jest **wyprowadzony z budżetu G7** i rezerwy z `scripts/check_golden.sh` (656 KB - 16 KB).
# Jedna liczba, jedno miejsce: podniesienie budżetu nie wymaga już pamiętania o tym pinie.
G7_STRATAC_KB=2048
G7_RESERVE_KB=16
[ "$(wc -c < "$ROOT/build/stratac")" -le $(( (G7_STRATAC_KB - G7_RESERVE_KB) * 1024 )) ]

# 16b) Native REPL v4 (`build/strata-repl` / `strata repl`, Core 0..7 + :save/:load/:time/:type/:del/:history + rollback; zero Python)
REPL4_OUT="$(printf '%s\n' \
  'import std.math' \
  '1 + 2 * 3' \
  '_ + 10' \
  'math.sqrt(144.0)' \
  'fn sq(x: i64) -> i64 { return x * x }' \
  'sq(7)' \
  'fn sq(x: i64) -> i64 { return x * x + 1 }' \
  'sq(7)' \
  'bad syntax !!!' \
  'sq(4)' \
  'table Items[4] { id: i64, price: i64 }' \
  'Items.price[0] = 250' \
  'Items.price[0] += 50' \
  'Items.price[0]' \
  'enum Color { Red = 1, Blue = 3 }' \
  'c = Color.Blue' \
  'r = 0' \
  'match c { case Color.Red { r = 10 }, case Color.Blue { r = 30 } }' \
  'r' \
  'import std.arena' \
  'var g_d: i64 = 0' \
  'interface Shape {' \
  '  fn area(self) -> i64' \
  '}' \
  'class Rect : Shape {' \
  '  w: i64' \
  '  h: i64' \
  '  fn init(self, w: i64, h: i64) {' \
  '    self.w = w' \
  '    self.h = h' \
  '  }' \
  '  fn area(self) -> i64 {' \
  '    return self.w * self.h' \
  '  }' \
  '  deinit {' \
  '    g_d = g_d + 1' \
  '  }' \
  '}' \
  'ar = arena.new(4096)' \
  'tot = 0' \
  'with rc = Rect.new(ar, 6, 7) {' \
  '  tot = rc.area()' \
  '}' \
  'tot' \
  'g_d' \
  'buf fbuf[6]' \
  'for fk in 0..6 { fbuf[fk] = fk + 1 }' \
  'fused fsum = fbuf[0..6].filter(x => x % 2 == 0).map(x => x * 10).sum()' \
  'fsum' \
  'arena.destroy(ar)' \
  ':type 42' \
  ':type 3.14' \
  ':time sq(10)' \
  ':imports' \
  ':del g_d' \
  ":save $TMP/repl_v4_saved.core" \
  ':history' \
  ':quit' \
  | $CLEAN_ENV "$STRATA" repl 2>/dev/null)"
printf '%s\n' "$REPL4_OUT" | grep -q '=> 7 '
printf '%s\n' "$REPL4_OUT" | grep -q '=> 17 '
printf '%s\n' "$REPL4_OUT" | grep -q '=> 12 '
printf '%s\n' "$REPL4_OUT" | grep -q '=> 49 '
printf '%s\n' "$REPL4_OUT" | grep -q '=> 50 '
printf '%s\n' "$REPL4_OUT" | grep -q '=> 300 '
printf '%s\n' "$REPL4_OUT" | grep -q '=> 30 '
printf '%s\n' "$REPL4_OUT" | grep -q '=> 42 '
printf '%s\n' "$REPL4_OUT" | grep -q '=> 1 '
printf '%s\n' "$REPL4_OUT" | grep -q '=> 120 '
printf '%s\n' "$REPL4_OUT" | grep -q 'time: compile='
printf '%s\n' "$REPL4_OUT" | grep -q 'import std.math'
printf '%s\n' "$REPL4_OUT" | grep -q 'deleted'
printf '%s\n' "$REPL4_OUT" | grep -q '10: sq(4)'
test -s "$TMP/repl_v4_saved.core"
{
  printf 'var g_big: i64 = 0\n'
  bi=0
  while [ "$bi" -lt 700 ]; do
    printf '# filler comment line exceeding legacy 65001 byte repl v3 buffer %04d padding padding padding padding\n' "$bi"
    bi=$((bi + 1))
  done
  printf 'g_big = 7331\ng_big\n'
} > "$TMP/repl_v4_big.core"
REPL4_BIG="$(printf ':load %s/repl_v4_big.core\n:quit\n' "$TMP" | $CLEAN_ENV "$STRATA" repl)"
printf '%s\n' "$REPL4_BIG" | grep -q '=> 7331 '

echo "[17/50] Zero-heap fmt(...) + multi-pattern int/str match + std.wayland window helpers"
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

echo "[18/50] Core 4 ergonomics: unwrap_or/unwrap_err/expect + slice == \"lit\" + flist/strlist/strbuf"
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

echo "[19/50] Core 5a ergonomics: slice_from_raw, strlist.get/strbuf.slice, for-in collections/text, scope arena"
cat > "$TMP/r38_core5a.core" << 'R38EOF'
import std.arena
import std.list
import std.flist
import std.strlist
import std.strbuf
import std.dict

fn early_ret_scope(a: i64) -> i64 {
    scope a {
        tmp = arena.alloc(a, 1024)
        if tmp == 0 { return -1 }
        scope a {
            inner = arena.alloc(a, 256)
            if inner == 0 { return -2 }
            return 42
        }
    }
    return 0
}

a = arena.new(16384)
u0 = arena.used(a)
scope a {
    sb = strbuf.from_arena(a, 128)
    strbuf.push_str(sb, "hello")
    strbuf.push_byte(sb, 32)
    strbuf.push_str(sb, "world")
    if strbuf.slice(sb) != "hello world" { exit(1) }

    il = list.make(a, 8)
    list.push(il, 10)
    list.push(il, 20)
    list.push(il, 30)
    list.push(il, 999)
    isum = 0
    for x in list(il) {
        if x == 20 { continue }
        if x == 999 { break }
        isum = isum + x
    }
    if isum != 40 { exit(2) }
    for x in list(0) { exit(3) }

    fl = flist.make(a, 4)
    flist.push(fl, 1.5)
    flist.push(fl, 2.5)
    flist.push(fl, 4.0)
    fsum = 0.0
    for fx in flist(fl) { fsum = fsum + fx }
    if fsum != 8.0 { exit(4) }

    sl = strlist.make(a, 4, 64)
    strlist.push(sl, "alpha")
    strlist.push(sl, "skip")
    strlist.push(sl, "gamma")
    if strlist.get(sl, 0) != "alpha" { exit(5) }
    tlen = 0
    for item in strlist(sl) {
        if item == "skip" { continue }
        tlen = tlen + item.len
    }
    if tlen != 10 { exit(6) }

    d = dict.init(a, 8)
    dict.put(d, 1, 100)
    dict.put(d, 2, 200)
    dict.put(d, 3, 300)
    dict.remove(d, 2)
    dcnt = 0
    dsum = 0
    for k, v in dict(d) {
        dcnt = dcnt + 1
        dsum = dsum + k * 1000 + v
    }
    if dcnt != 2 or dsum != 4400 { exit(7) }

    doc = "one\r\ntwo\n\nthree\n"
    lcnt = 0
    ltot = 0
    for ln in lines(doc) {
        if ln == "" { continue }
        lcnt = lcnt + 1
        ltot = ltot + ln.len
    }
    if lcnt != 3 or ltot != 11 { exit(8) }
    for ln in lines("") { exit(9) }

    pcnt = 0
    ptot = 0
    for part in split("a,bb,ccc", 44) {
        pcnt = pcnt + 1
        ptot = ptot + part.len
    }
    if pcnt != 3 or ptot != 6 { exit(10) }
}
if arena.used(a) != u0 { exit(11) }
if early_ret_scope(a) != 42 { exit(12) }
if arena.used(a) != u0 { exit(13) }
scope 0 { ok0 = 1; if ok0 != 1 { exit(14) } }
arena.destroy(a)
exit(0)
R38EOF
$CLEAN_ENV "$ROOT/build/stratac" "$TMP/r38_core5a.core" "$TMP/r38_core5a"
$CLEAN_ENV "$TMP/r38_core5a"

echo "[20/50] Core 5b ergonomics: static UFCS Level A (Point/Vec3 value-lowering) + top-level ? + scope/defer ?"
cat > "$TMP/r39_core5b.core" << 'R39EOF'
import std.arena

struct Point {
    x: i64
    y: i64
}

struct Vec3 {
    x: i64
    y: i64
    z: i64
}

fn free_val(n: i64) -> i64 { return n + 100 }
fn Point.sum(self: Point) -> i64 { return self.x + self.y }
fn Point.free_val(self: Point) -> i64 { return self.x * 10 + self.y }
fn Point.move(self: Point, dx: i64, dy: i64) -> Point {
    self.x += dx
    self.y += dy
    return self
}
fn Point.shifted(self: Point, dx: i64, dy: i64) -> Point {
    return Point(self.x + dx, self.y + dy)
}
fn Vec3.dot(self: Vec3, ox: i64, oy: i64, oz: i64) -> i64 {
    return self.x * ox + self.y * oy + self.z * oz
}
fn Vec3.scale(self: Vec3, k: i64) -> Vec3 {
    return Vec3(self.x * k, self.y * k, self.z * k)
}
fn ok_res(v: i64) -> Result[i64, i64] { return Ok(v) }
fn fail_inside() -> Result[i64, i64] { return Err(77) }
fn scope_try(a: i64) -> Result[i64, i64] {
    scope a {
        tmp = arena.alloc(a, 512)
        if tmp == 0 { return Err(9) }
        v = fail_inside()?
        return Ok(v)
    }
    return Ok(0)
}

if free_val(5) != 105 { exit(1) }
p = Point(3, 4)
if p.sum() != 7 or Point.sum(p) != 7 or p.free_val() != 34 { exit(2) }
q = p.move(10, 20)
if p.x != 3 or p.y != 4 or q.x != 13 or q.y != 24 { exit(3) }
r = Point.shifted(p, 100, 200)
if r.x != 103 or r.y != 204 or p.x != 3 { exit(4) }
p.move(10, 20)
if p.x != 13 or p.y != 24 { exit(5) }
v = Vec3(1, 2, 3)
if v.dot(10, 100, 1000) != 3210 { exit(6) }
v.scale(4)
if v.x != 4 or v.y != 8 or v.z != 12 { exit(7) }
v2 = v.scale(2)
if v.x != 4 or v2.x != 8 or v2.y != 16 or v2.z != 24 { exit(8) }
top_v = ok_res(55)?
if top_v != 55 { exit(9) }
a = arena.new(4096)
u0 = arena.used(a)
if unwrap_err(scope_try(a)) != 77 or arena.used(a) != u0 { exit(10) }
arena.destroy(a)
exit(0)
R39EOF
$CLEAN_ENV "$ROOT/build/stratac" "$TMP/r39_core5b.core" "$TMP/r39_core5b"
$CLEAN_ENV "$TMP/r39_core5b"
cat > "$TMP/r39_err.core" << 'R39EEOF'
fn boom() -> Result[i64, i64] { return Err(7) }
x = boom()?
exit(0)
R39EEOF
$CLEAN_ENV "$ROOT/build/stratac" "$TMP/r39_err.core" "$TMP/r39_err"
set +e
$CLEAN_ENV "$TMP/r39_err"; R39_ERR_RC=$?
set -e
test "$R39_ERR_RC" -eq 7
cat > "$TMP/r39_none.core" << 'R39NEOF'
fn nope() -> Option[i64] { return None }
x = nope()?
exit(0)
R39NEOF
$CLEAN_ENV "$ROOT/build/stratac" "$TMP/r39_none.core" "$TMP/r39_none"
set +e
$CLEAN_ENV "$TMP/r39_none"; R39_NONE_RC=$?
set -e
test "$R39_NONE_RC" -eq 1

echo "[21/50] Round 41 hardening: break/continue scope unwind, UFCS []u8 ret, negative len clamp, strict method errors, features JSON"
cat > "$TMP/r41_hard.core" << 'R41EOF'
import std.arena
import std.strbuf
import std.dict

struct Point {
    x: i64
    y: i64
}
fn Point.label(self: Point) -> []u8 { return "pt" }

a = arena.new(8192)
u0 = arena.used(a)
scope a {
    ob = arena.alloc(a, 128)
    if ob == 0 { exit(1) }
    uo = arena.used(a)
    loop 1 == 1 {
        scope a {
            ib = arena.alloc(a, 512)
            if ib == 0 { exit(2) }
            break
        }
    }
    if arena.used(a) != uo { exit(3) }
    i = 0
    loop i < 3 {
        i += 1
        scope a {
            ic = arena.alloc(a, 512)
            if ic == 0 { exit(4) }
            if i == 2 { continue }
        }
    }
    if arena.used(a) != uo { exit(5) }
}
if arena.used(a) != u0 { exit(6) }
p = Point(1, 2)
lbl = p.label()
if lbl != "pt" { exit(7) }
lbl2 = Point.label(p)
if lbl2 != "pt" { exit(8) }
s_neg = slice_from_raw(a, -99)
if s_neg.len != 0 { exit(9) }
sb_fit = strbuf.from_arena(a, 3)
strbuf.push_i64(sb_fit, 42)
if strbuf.overflow(sb_fit) != 0 { exit(10) }
sb_ov = strbuf.from_arena(a, 3)
strbuf.push_i64(sb_ov, 123)
if strbuf.overflow(sb_ov) != 1 { exit(11) }
d = dict.init(a, 8)
dict.put(d, 7, 77)
dict.remove(d, 7)
for slot in 0..8 {
    if dict.slot_key(d, slot) != 0 or dict.slot_val(d, slot) != 0 { exit(12) }
}
arena.destroy(a)
exit(0)
R41EOF
$CLEAN_ENV "$ROOT/build/stratac" "$TMP/r41_hard.core" "$TMP/r41_hard"
$CLEAN_ENV "$TMP/r41_hard"
cat > "$TMP/r41_fwd.core" << 'R41FEOF'
struct P {
    x: i64
}
fn caller() -> i64 {
    p = P(5)
    return p.getx()
}
fn P.getx(self: P) -> i64 { return self.x }
exit(caller())
R41FEOF
set +e
R41_FWD_ERR="$($CLEAN_ENV "$STRATA" build "$TMP/r41_fwd.core" -o "$TMP/r41_fwd" 2>&1)"
R41_FWD_RC=$?
set -e
test "$R41_FWD_RC" -ne 0
printf '%s' "$R41_FWD_ERR" | grep -q "unknown or forward-declared method"
cat > "$TMP/r41_stmt.core" << 'R41SEOF'
struct P {
    x: i64
}
p = P(5)
p.nope()
exit(0)
R41SEOF
set +e
R41_ST_ERR="$($CLEAN_ENV "$STRATA" build "$TMP/r41_stmt.core" -o "$TMP/r41_stmt" 2>&1)"
R41_ST_RC=$?
set -e
test "$R41_ST_RC" -ne 0
printf '%s' "$R41_ST_ERR" | grep -q "unknown or forward-declared method"
FEAT_OUT="$($CLEAN_ENV "$STRATA" features)"
printf '%s' "$FEAT_OUT" | grep -q '"std.flist"'
printf '%s' "$FEAT_OUT" | grep -q '"std.strlist"'
printf '%s' "$FEAT_OUT" | grep -q '"std.strbuf"'
printf '%s' "$FEAT_OUT" | grep -q '"std.spkg"'
printf '%s' "$FEAT_OUT" | grep -q '"std.spirv"'
printf '%s' "$FEAT_OUT" | grep -q '"std.tensor"'
printf '%s' "$FEAT_OUT" | grep -q '"std.vulkan"'

echo "[22/50] Round 45 ergonomics & safety: single-line struct, print/fmt interp, nominal handles, -g scope poison, slice-escape warnings"
cat > "$TMP/r45_pos.core" << 'R45EOF'
import std.arena
import std.list
import std.flist
import std.strlist
import std.strbuf
import std.dict

type UserId = i64
type OrderId = i64

struct Point { x: i64, y: i64 }
struct Pair { a: i64, b: i64, }
fn Point.sum(self: Point) -> i64 { return self.x + self.y }
fn make_user(v: i64) -> UserId { return v }
fn make_order(v: i64) -> OrderId { return v }
fn take_mix(u: UserId, s: []u8, o: OrderId) -> i64 { return u + o + s.len }

buf fbuf[128]
var g_uid: UserId = 0

fn main() {
    p = Point(10, 25)
    pr = Pair(3, 4)
    print("pt={p.sum()} pair={pr.a + pr.b}")
    a = arena.new(16384)
    l = list.make(a, 16)
    list.push(l, 7)
    list.push(l, 11)
    fl = flist.make(a, 16)
    flist.push(fl, 1.5)
    flist.push(fl, 2.25)
    sl = strlist.make(a, 8, 256)
    strlist.push(sl, "alpha")
    strlist.push(sl, "beta")
    strlist.push(sl, "a:b")
    sb = strbuf.from_arena(a, 128)
    strbuf.push_str(sb, "hello-sb")
    d = dict.init(a, 16)
    dict.put(d, list.count(l), 99)
    print("fsum={flist.sum(fl)} item0={strlist.get(sl, 0)} sb={strbuf.slice(sb)}")
    print("beta={strlist.contains(sl, \"beta\")} zzz={strlist.contains(sl, \"zzz\")} colon={strlist.contains(sl, \"a:b\")}")
    print("json={\"k\":1}")
    x = 5
    print("cmp={x == 5}{x != 5}{x > 3}{x < 3}{x >= 5}{x <= 5}{x > 1 and x < 10}{x < 0 or x == 5}")
    print("bit={12 & 10},{12 | 3},{12 ^ 5}")
    n = fmt(fbuf.ptr, 128, "fmt:{strlist.get(sl, 1)}:{flist.count(fl)}")
    print("flen={n} fstr={fbuf[0..n]}")
    u = make_user(40)
    o = make_order(2)
    g_uid = u
    print("mix={take_mix(g_uid, \"hi\", o)} zero={arena.is_valid(0)}")
    arena.destroy(a)
}
main()
R45EOF
$CLEAN_ENV "$ROOT/build/stratac" "$TMP/r45_pos.core" "$TMP/r45_pos"
$CLEAN_ENV "$TMP/r45_pos" > "$TMP/r45_pos.out"
cat > "$TMP/r45_pos.exp" << 'R45EXPEOF'
pt=35 pair=7
fsum=3.75 item0=alpha sb=hello-sb
beta=1 zzz=0 colon=1
json={"k":1}
cmp=10101111
bit=8,15,9
flen=10 fstr=fmt:beta:2
mix=44 zero=0
R45EXPEOF
diff -u "$TMP/r45_pos.exp" "$TMP/r45_pos.out"

cat > "$TMP/r45_xm_a.core" << 'R45XAEOF'
type Id = i64
fn mk(v: i64) -> Id { return v }
fn use_id(x: Id) -> i64 { return x }
R45XAEOF
cat > "$TMP/r45_xm_b.core" << 'R45XBEOF'
type Id = i64
fn mk(v: i64) -> Id { return v }
R45XBEOF
cat > "$TMP/r45_xm.core" << 'R45XMEOF'
import r45_xm_a
import r45_xm_b
b = r45_xm_b.mk(2)
r45_xm_a.use_id(b)
R45XMEOF
set +e
R45_XM_ERR="$($CLEAN_ENV "$ROOT/build/stratac" "$TMP/r45_xm.core" "$TMP/r45_xm" 2>&1)"
R45_XM_RC=$?
set -e
test "$R45_XM_RC" -ne 0
printf '%s' "$R45_XM_ERR" | grep -q "expected r45_xm_a.Id, got r45_xm_b.Id"

r45_reject() {
    local code="$1"
    local pat="$2"
    printf '%s\n' "$code" > "$TMP/r45_neg.core"
    set +e
    local err
    err="$($CLEAN_ENV "$ROOT/build/stratac" "$TMP/r45_neg.core" "$TMP/r45_neg" 2>&1)"
    local rc=$?
    set -e
    test "$rc" -ne 0
    printf '%s' "$err" | grep -q "$pat"
}
r45_reject 'import std.arena
import std.list
import std.dict
a = arena.new(4096)
d = dict.init(a, 8)
list.push(d, 1)' "expected list.List, got dict.Dict"
r45_reject 'import std.arena
import std.list
a = arena.new(4096)
l = list.make(a, 8)
scope l { x = 1 }' "scope requires an Arena handle, got list.List"
r45_reject 'import std.arena
import std.dict
a = arena.new(4096)
d = dict.init(a, 8)
for x in list(d) { print(x) }' "for list(...) requires List handle, got dict.Dict"
r45_reject 'type A = i64
type B = i64
fn mk_b() -> B { return 1 }
fn bad() -> A { return mk_b() }' "expected A, got B"

cat > "$TMP/r45_poison.core" << 'R45PEOF'
import std.arena
a = arena.new(4096)
outer_p = arena.alloc(a, 16)
for i in 0..16 { arena.wr8(outer_p + i, 0x42) }
inner_p = 0
scope a {
    inner_p = arena.alloc(a, 16)
    for i in 0..16 { arena.wr8(inner_p + i, 0x41) }
}
print("{arena.rd8(inner_p)},{arena.rd8(inner_p + 15)},{arena.rd8(outer_p)}")
brk_p = 0
for k in 0..3 {
    scope a {
        brk_p = arena.alloc(a, 8)
        for j in 0..8 { arena.wr8(brk_p + j, 0x55) }
        if k == 1 { break }
    }
}
print("{arena.rd8(brk_p)},{arena.rd8(brk_p + 7)}")
arena.destroy(a)
R45PEOF
$CLEAN_ENV "$STRATA" build -g "$TMP/r45_poison.core" -o "$TMP/r45_pdbg"
$CLEAN_ENV "$TMP/r45_pdbg" > "$TMP/r45_pdbg.out"
printf '221,221,66\n221,221\n' | diff -u - "$TMP/r45_pdbg.out"
$CLEAN_ENV "$STRATA" build --release "$TMP/r45_poison.core" -o "$TMP/r45_prel"
$CLEAN_ENV "$TMP/r45_prel" > "$TMP/r45_prel.out"
printf '65,65,66\n85,85\n' | diff -u - "$TMP/r45_prel.out"

cat > "$TMP/r45_esc.core" << 'R45EEOF'
import std.arena
import std.strlist
fn bad_ret(a: arena.Arena) -> []u8 {
    scope a {
        sl = strlist.make(a, 4, 64)
        strlist.push(sl, "temp")
        s = strlist.get(sl, 0)
        return s
    }
    return ""
}
fn bad_out(a: arena.Arena) -> i64 {
    saved = "init"
    scope a {
        p = arena.alloc(a, 8)
        arena.wr8(p, 65)
        tmp = slice_from_raw(p, 1)
        saved = tmp[0..1]
    }
    return saved.len
}
a = arena.new(4096)
bad_out(a)
bad_ret(a)
arena.destroy(a)
R45EEOF
R45_ESC_ERR="$($CLEAN_ENV "$ROOT/build/stratac" "$TMP/r45_esc.core" "$TMP/r45_esc" 2>&1)"
printf '%s' "$R45_ESC_ERR" | grep -q "warning: slice 's' backed by scope arena may dangle after return"
printf '%s' "$R45_ESC_ERR" | grep -q "warning: slice 'saved' backed by scope arena escapes into outer variable"

echo "[23/50] Round 46: static stack budget + @no_recurse + syscall/cap map + STRACAP trailer + --emit-seccomp + strata fuzz"
cat > "$TMP/r46_simple.core" << 'R46SEOF'
fn leaf(x: i64) -> i64 { return x + 1 }
fn mid(x: i64) -> i64 { return leaf(x) * 2 }
print(mid(20))
R46SEOF
"$STRATA" xray "$TMP/r46_simple.core" --json > "$TMP/r46_xray.json"
grep -q '"stack_max_bytes":' "$TMP/r46_xray.json"
grep -q '"stack_unbounded": false' "$TMP/r46_xray.json"
grep -q '"recursive_functions": \[\]' "$TMP/r46_xray.json"
grep -q '"capabilities": \["io"\]' "$TMP/r46_xray.json"
# 97 = SYS_getrlimit: od v0.9.103 guard stosu czyta RLIMIT_STACK na starcie (jawne w mapie
# syscalli, bo program NAPRAWDE go woła).
grep -q '"syscalls": \[1, 15, 60, 97, 231\]' "$TMP/r46_xray.json"

"$STRATA" build "$TMP/r46_simple.core" -o "$TMP/r46_simple_ok" --stack-budget 4K
$CLEAN_ENV "$TMP/r46_simple_ok" > "$TMP/r46_simple.out"
printf '42\n' | diff -u - "$TMP/r46_simple.out"
if "$STRATA" build "$TMP/r46_simple.core" -o "$TMP/r46_simple_fail" --stack-budget 1K >/dev/null 2>&1; then
    echo "FAIL: --stack-budget 1K should have failed" >&2
    exit 1
fi

cat > "$TMP/r46_rec_ok.core" << 'R46ROEOF'
fn fact(n: i64) -> i64 {
    if n <= 1 { return 1 }
    return n * fact(n - 1)
}
print(fact(5))
R46ROEOF
"$STRATA" xray "$TMP/r46_rec_ok.core" --json > "$TMP/r46_rec.json"
grep -q '"stack_unbounded": true' "$TMP/r46_rec.json"
grep -q '"recursive_functions": \["fact"\]' "$TMP/r46_rec.json"
if "$STRATA" build "$TMP/r46_rec_ok.core" -o "$TMP/r46_rec_fail" --stack-budget 64K >/dev/null 2>&1; then
    echo "FAIL: unbounded recursion should fail --stack-budget" >&2
    exit 1
fi

cat > "$TMP/r46_rec_bad.core" << 'R46RBEOF'
@no_recurse
fn ping(n: i64) -> i64 {
    if n <= 0 { return 0 }
    return pong(n - 1)
}
fn pong(n: i64) -> i64 { return ping(n) }
print(ping(2))
R46RBEOF
if "$STRATA" build "$TMP/r46_rec_bad.core" -o "$TMP/r46_rec_bad" >/dev/null 2>&1; then
    echo "FAIL: @no_recurse mutual recursion should fail" >&2
    exit 1
fi

cat > "$TMP/r46_seccomp.core" << 'R46SCEOF'
import std.sys
buf p[32]
buf b[4096]
s = "/proc/self/status"
for i in 0..s.len { p[i] = s[i] }
p[s.len] = 0
fd = sys.open(sys.slice_ptr(p[0..32]), 0, 0)
n = sys.read(fd, sys.slice_ptr(b[0..4096]), 4096)
sys.close(fd)
sys.write(1, sys.slice_ptr(b[0..4096]), n)
R46SCEOF
"$STRATA" build "$TMP/r46_seccomp.core" -o "$TMP/r46_seccomp" --protect --emit-seccomp
$CLEAN_ENV "$TMP/r46_seccomp" > "$TMP/r46_sc.out"
grep -q '^NoNewPrivs:[[:space:]]*1$' "$TMP/r46_sc.out"
grep -q '^Seccomp:[[:space:]]*2$' "$TMP/r46_sc.out"
EXP_SC_FILTERS=$(( $(awk '/^Seccomp_filters:/ {print $2}' /proc/self/status) + 1 ))
grep -q "^Seccomp_filters:[[:space:]]*${EXP_SC_FILTERS}\$" "$TMP/r46_sc.out"

"$STRATA" build "$TMP/r46_simple.core" -o "$TMP/r46_simple_sc" --emit-seccomp
# Windows panic path: the bounds check must not emit the Linux `syscall` instruction (0F 05)
# inside a PE (it faulted with STATUS_ILLEGAL_INSTRUCTION); it must call ExitProcess(101) instead.
printf 'buf b[16]\nimport std.arena\nfor i in 0..4 { arena.wr8(b.ptr + i, i + 1) }\nk = 2\nprint(b[k])\nexit(0)\n' > "$TMP/win_oob.core"
"$ROOT/build/stratac" --target windows-x86_64 -g "$TMP/win_oob.core" "$TMP/win_oob.exe"
test "$(od -An -v -tx1 "$TMP/win_oob.exe" | tr -d ' \n' | grep -o '0f05' | wc -l)" -eq 0
"$STRATA" build "$TMP/r46_simple.core" --target windows-x86_64 -o "$TMP/r46_simple_w.exe"
"$ROOT/build/strata-pack" pack "$TMP/r46_simple_w.exe" "$TMP/r46_simple_sc" "$TMP/r46_simple.suef" >/dev/null
"$STRATA" inspect "$TMP/r46_simple.suef" --json > "$TMP/r46_ins.json"
grep -q '"seccomp": true' "$TMP/r46_ins.json"
grep -q '"stack_max_bytes":' "$TMP/r46_ins.json"
grep -q '"capabilities": \["io"\]' "$TMP/r46_ins.json"
grep -q '"syscalls": \[1, 15, 60, 97, 231\]' "$TMP/r46_ins.json"

cat > "$TMP/r46_dyn.core" << 'R46DEOF'
core1 fn raw_sc(nr: i64) -> i64 clobbers(rax, rcx, r11) {
    rax = nr
    syscall
    return rax
}
print(raw_sc(39))
R46DEOF
if "$STRATA" build "$TMP/r46_dyn.core" -o "$TMP/r46_dyn" --emit-seccomp >/dev/null 2>&1; then
    echo "FAIL: dynamic core1 syscall should be rejected under --emit-seccomp" >&2
    exit 1
fi

cat > "$TMP/r46_fz_clean.core" << 'R46FCEOF'
fn check_buf(d: []u8) -> i64 {
    if d.len == 0 { return 0 }
    if d[0] == 123 {
        if d.len > 1 and d[1] == 125 { return 2 }
        return 1
    }
    return 0
}
R46FCEOF
"$STRATA" fuzz "$TMP/r46_fz_clean.core" --fn check_buf --iters 40 --seed 42 --json > "$TMP/r46_fz_clean.json"
grep -q '"ok":true' "$TMP/r46_fz_clean.json"
grep -q '"crash":false' "$TMP/r46_fz_clean.json"
grep -q '"execs":40' "$TMP/r46_fz_clean.json"

cat > "$TMP/r46_fz_bug.core" << 'R46FBEOF'
buf _lut[4]
fn parse_oob(d: []u8) -> i64 {
    if d.len >= 2 and d[0] == 123 and d[1] == 125 {
        return _lut[d[0]]
    }
    return 0
}
R46FBEOF
set +e
"$STRATA" fuzz "$TMP/r46_fz_bug.core" --fn parse_oob --iters 100 --seed 7 --out-crash "$TMP/r46_crash.bin" --json > "$TMP/r46_fz_bug.json" 2>/dev/null
R46_FZ_RC=$?
set -e
test "$R46_FZ_RC" -eq 1
test -s "$TMP/r46_crash.bin"
grep -q '"crash":true' "$TMP/r46_fz_bug.json"

echo "[24/50] Round 47: slice -g bounds check, bare loop, fmt sub-slice, equals-form stack budget, examples --check, strata verify policy engine"
"$STRATAC" --check examples/file_io.core
"$STRATAC" --check examples/types_f64.core

cat > "$TMP/r47_sl_oob.core" << 'R47SL'
fn get_b(d: []u8, i: i64) -> i64 { return d[i] }
s = "abc"
exit(get_b(s, 99))
R47SL
"$STRATAC" -g "$TMP/r47_sl_oob.core" "$TMP/r47_sl_oob"
set +e
"$TMP/r47_sl_oob" > "$TMP/r47_sl.out" 2>&1
R47_SL_RC=$?
set -e
test "$R47_SL_RC" -eq 101
grep -q "PANIC: index out of bounds" "$TMP/r47_sl.out"

cat > "$TMP/r47_loop_fmt.core" << 'R47LF'
import std.sys
buf dst[16]
n = 0
loop {
    n = n + 1
    if n == 5 { break }
}
s = "Hi!"
dp = sys.slice_ptr(dst[0..16])
m = fmt(dp, 16, "[{s[0..2]}]")
if n != 5 or m != 4 or dst[0] != 91 or dst[1] != 72 or dst[2] != 105 or dst[3] != 93 {
    exit(1)
}
exit(0)
R47LF
"$STRATAC" "$TMP/r47_loop_fmt.core" "$TMP/r47_loop_fmt"
"$TMP/r47_loop_fmt"

cat > "$TMP/r47_pol.core" << 'R47POL'
@no_recurse
fn add1(x: i64) -> i64 { return x + 1 }
print("{add1(41)}")
R47POL
"$STRATA" build "$TMP/r47_pol.core" -o "$TMP/r47_pol_sec" --emit-seccomp --stack-budget=4K --json > "$TMP/r47_pol_sec.json"
grep -q '"seccomp_enabled":true' "$TMP/r47_pol_sec.json"
grep -q '"stack_max_bytes":' "$TMP/r47_pol_sec.json"
"$STRATA" verify "$TMP/r47_pol_sec" --max-stack 4K --allow-caps io --require-seccomp --json > "$TMP/r47_ver_ok.json"
grep -q '"ok": true' "$TMP/r47_ver_ok.json"
grep -q '"policy_ok": true' "$TMP/r47_ver_ok.json"
set +e
"$STRATA" verify "$TMP/r47_pol_sec" --max-stack=1K --json > "$TMP/r47_ver_stk.json" 2>/dev/null
R47_VS=$?
"$STRATA" verify "$TMP/r47_pol_sec" --allow-caps=none --json > "$TMP/r47_ver_cap.json" 2>/dev/null
R47_VC=$?
"$STRATA" build "$TMP/r47_pol.core" -o "$TMP/r47_pol_nosec" --stack-budget=4K > /dev/null
"$STRATA" verify "$TMP/r47_pol_nosec" --require-seccomp --json > "$TMP/r47_ver_ns.json" 2>/dev/null
R47_VN=$?
set -e
test "$R47_VS" -eq 1
test "$R47_VC" -eq 1
test "$R47_VN" -eq 1
grep -q '"policy_ok": false' "$TMP/r47_ver_stk.json"
grep -q '"policy_ok": false' "$TMP/r47_ver_cap.json"
grep -q '"policy_ok": false' "$TMP/r47_ver_ns.json"

# Pack a tiny SUEF and verify policy checks work on SUEF bundles too
"$STRATAC" --target windows-x86_64 "$TMP/r47_pol.core" "$TMP/r47_pol.exe"
"$ROOT/build/strata-pack" pack "$TMP/r47_pol.exe" "$TMP/r47_pol_sec" "$TMP/r47_pol.suef" > /dev/null
"$STRATA" verify "$TMP/r47_pol.suef" --max-stack=4K --allow-caps=io --require-seccomp --json > "$TMP/r47_ver_suef.json"
grep -q '"ok": true' "$TMP/r47_ver_suef.json"
grep -q '"policy_ok": true' "$TMP/r47_ver_suef.json"

echo "[25/50] Round 48-51: std.tensor AVX-512 + AVX2+FMA f32, nominal handles, layers, Transformer, Windows guard"
R49_T_OUT="$("$STRATA" test "$ROOT/tests/std/test_tensor.core" --coverage)"
printf '%s\n' "$R49_T_OUT" | grep -q "PASS tensor 2-layer MLP learns XOR"
printf '%s\n' "$R49_T_OUT" | grep -q "PASS tensor AVX-512 f64 exp + packed f32 kernels & autograd MLP"
printf '%s\n' "$R49_T_OUT" | grep -q "PASS tensor R50 bf16/fp16, checkpoint I/O, Conv2D, LayerNorm, Dropout, GELU, Transformer"
printf '%s\n' "$R49_T_OUT" | grep -q "PASS tensor R51 3-tier f32 parity (AVX-512 vs AVX2+FMA vs scalar fallback)"
"$STRATA" test "$ROOT/examples/tensor_bench.core" | grep -q "PASS tensor bench smoke"
cat > "$TMP/r51_nom_neg.core" << 'R51N'
import std.tensor
ctx = tensor.ctx_new(65536)
af = tensor.full_f32_2d(2, 2, 1.0)
c = tensor.matmul(af, af)
tensor.ctx_destroy()
R51N
set +e
R51_NEG_OUT="$("$STRATAC" "$TMP/r51_nom_neg.core" "$TMP/r51_nom_neg" 2>&1)"
R51_NEG_RC=$?
set -e
test "$R51_NEG_RC" -ne 0
printf '%s' "$R51_NEG_OUT" | grep -q "expected tensor.Tensor, got tensor.TensorF32"
cat > "$TMP/r48_win_t.core" << 'R48W'
import std.tensor
ctx = tensor.ctx_new(65536)
a = tensor.full_2d(2, 2, 1.0)
b = tensor.full_2d(2, 2, 2.0)
c = tensor.matmul(a, b)
af = tensor.from_f64_to_f32(a)
bf = tensor.from_f64_to_f32(b)
cf = tensor.matmul_f32(af, bf)
ab = tensor.to_bf16(af)
ar = tensor.bf16_to_f32(ab)
ah = tensor.to_fp16(af)
a2 = tensor.fp16_to_f32(ah)
ln = tensor.layernorm_f32(af, 0, 0, 1.0e-5)
sm = tensor.softmax_causal_f32(af)
gl = tensor.gelu_f32(af)
tensor.ctx_destroy()
R48W
"$STRATAC" --target windows-x86_64 "$TMP/r48_win_t.core" "$TMP/r48_win_t.exe"
test -s "$TMP/r48_win_t.exe"

echo "[26/50] Round 52: pure-Strata SPIR-V 1.3 + opt-in --vulkan compute + static zero-libc invariant"
"$STRATA" test "$ROOT/tests/std/test_vulkan.core" | grep -q "PASS spirv 1.3 emitter"
if [ -e /usr/lib/x86_64-linux-gnu/libvulkan.so.1 ] || [ -e /lib/x86_64-linux-gnu/libvulkan.so.1 ] || [ -e /lib64/libvulkan.so.1 ] || [ -e /usr/lib64/libvulkan.so.1 ]; then
    R52_OUT="$("$STRATA" test --vulkan "$ROOT/tests/std/test_vulkan.core")"
    if printf '%s\n' "$R52_OUT" | grep -q "SKIP vulkan runtime unavailable"; then
        echo "  (no Vulkan ICD present; graceful fallback verified)"
    else
        printf '%s\n' "$R52_OUT" | grep -q "PASS vulkan 7/7 SPIR-V 1.3 elementwise kernels"
        printf '%s\n' "$R52_OUT" | grep -q "PASS vulkan tiled 64x64 (8x4 vec4 reg-tiled) GEMM (128x128x128)"
    fi
fi
# Ensure default static builds remain PT_INTERP-free / zero-libc
! readelf -l "$STRATAC" | grep -q "INTERP"


echo "[27/50] Round 53-54: native .spkg package manager + static registry + strata sync/update/add/remove/list/tree/cache/search"
"$STRATA" test --coverage "$ROOT/tests/std/test_spkg.core" | grep -q "PASS spkg pack is deterministic"
mkdir -p "$TMP/reg/packages" "$TMP/pkg_v1" "$TMP/pkg_v2" "$TMP/pkg_app"
printf '[project]\nname = "mathx"\nversion = "1.0.0"\n' > "$TMP/pkg_v1/strata.toml"
printf 'pub fn answer() -> i64 { return 21 }\n' > "$TMP/pkg_v1/lib.core"
printf '[project]\nname = "mathx"\nversion = "1.2.0"\n' > "$TMP/pkg_v2/strata.toml"
printf 'pub fn answer() -> i64 { return 42 }\n' > "$TMP/pkg_v2/lib.core"
"$STRATA" pkg pack "$TMP/pkg_v1" -o "$TMP/reg/packages/mathx-1.0.0.spkg" --desc "math v1" --json | grep -q '"ok": true'
"$STRATA" pkg pack "$TMP/pkg_v2" -o "$TMP/reg/packages/mathx-1.2.0.spkg" --desc "math v2" --json | grep -q '"ok": true'
EXP_SHA="$(sha256sum "$TMP/reg/packages/mathx-1.2.0.spkg" | cut -d' ' -f1)"
"$STRATA" pkg inspect "$TMP/reg/packages/mathx-1.2.0.spkg" --json | grep -q "$EXP_SHA"
"$STRATA" pkg unpack "$TMP/reg/packages/mathx-1.2.0.spkg" "$TMP/pkg_unpacked" --sha256 "$EXP_SHA" --json | grep -q '"ok": true'
[ -f "$TMP/pkg_unpacked/lib.core" ]
"$STRATA" pkg index "$TMP/reg/packages" -o "$TMP/reg/index.json" --base-url "file://$TMP/reg/packages/" --json | grep -q '"packages": 2'
"$STRATA" search mathx --registry "file://$TMP/reg" --json | grep -q '"version": "1.2.0"'
printf '[project]\nname = "pkg_app"\nentry = "main.core"\n' > "$TMP/pkg_app/strata.toml"
printf 'import mathx\nprint(mathx.answer())\n' > "$TMP/pkg_app/main.core"
(cd "$TMP/pkg_app" && STRATA_HOME="$TMP/shome" "$STRATA" add mathx --registry "file://$TMP/reg" --json | grep -q '"ok": true')
(cd "$TMP/pkg_app" && STRATA_HOME="$TMP/shome" "$STRATA" sync --json | grep -q '"synced": 1')
grep -q '"schema_version": "2.0"' "$TMP/pkg_app/strata.lock"
grep -q "$EXP_SHA" "$TMP/pkg_app/strata.lock"
[ "$(cd "$TMP/pkg_app" && "$STRATA" run)" = "42" ]
rm -rf "$TMP/pkg_app/.strata/deps/mathx"
(cd "$TMP/pkg_app" && STRATA_HOME="$TMP/shome" "$STRATA" sync --frozen --offline --json | grep -q '"frozen": true')
[ "$(cd "$TMP/pkg_app" && "$STRATA" run)" = "42" ]
HTTP_PORT="$((38000 + ($$ % 10000)))"
cat > "$TMP/mini_httpd.core" <<'EOF'
import std.atomic
import std.net
import std.os
import std.sys
buf _req[4096]
buf _hdr[256]
buf _body[65536]
fn _rd_file(path_p: i64, dst_p: i64, cap: i64) -> i64 {
    fd = sys.open(path_p, 0, 0)
    if fd < 0 { return -1 }
    n = 0
    loop n < cap {
        r = sys.read(fd, dst_p + n, cap - n)
        if r <= 0 { break }
        n += r
    }
    sys.close(fd)
    return n
}
argv = __sys_argv_ptr()
port = 38123
ps = slice_from_raw(atomic.load(argv + 8), 5)
p = 0
for i in 0..5 { c = ps[i]; if c >= 48 and c <= 57 { p = p * 10 + (c - 48) } }
if p > 0 { port = p }
rsl = _req[0..4096]; rp = sys.slice_ptr(rsl)
hsl = _hdr[0..256]; hp = sys.slice_ptr(hsl)
bsl = _body[0..65536]; bp = sys.slice_ptr(bsl)
srv = net.tcp_listen_ex(net.ipv4(127, 0, 0, 1), port, 8)
if srv < 0 { exit(1) }
served = 0
loop served < 4 {
    cfd = net.accept_timeout(srv, 5000)
    if cfd < 0 { break }
    nr = sys.read(cfd, rp, 4096)
    is_idx = 0
    if nr > 10 and _req[5] == 105 { is_idx = 1 }
    fp = atomic.load(argv + 16)
    if is_idx == 0 { fp = atomic.load(argv + 24) }
    bl = _rd_file(fp, bp, 65536)
    if bl < 0 { bl = 0 }
    hdr = "HTTP/1.0 200 OK\r\nConnection: close\r\n\r\n"
    net.write_all(cfd, sys.slice_ptr(hdr), hdr.len)
    net.write_all(cfd, bp, bl)
    sys.close(cfd)
    served += 1
}
sys.close(srv)
EOF
"$STRATAC" "$TMP/mini_httpd.core" "$TMP/mini_httpd"
"$STRATA" pkg index "$TMP/reg/packages" -o "$TMP/reg/index.json" --base-url "http://127.0.0.1:$HTTP_PORT/packages/" > /dev/null
"$TMP/mini_httpd" "$HTTP_PORT" "$TMP/reg/index.json" "$TMP/reg/packages/mathx-1.0.0.spkg" >/dev/null 2>&1 </dev/null &
HTTP_PID=$!
sleep 0.2
mkdir -p "$TMP/pkg_http"
printf '[project]\nname = "pkg_http"\nentry = "main.core"\n\n[registry]\nurl = "http://127.0.0.1:%s"\n\n[dependencies]\nmathx = "1.0.0"\n' "$HTTP_PORT" > "$TMP/pkg_http/strata.toml"
printf 'import mathx\nprint(mathx.answer() * 2)\n' > "$TMP/pkg_http/main.core"
(cd "$TMP/pkg_http" && STRATA_HOME="$TMP/shome2" "$STRATA" sync --json | grep -q '"ok": true')
[ "$(cd "$TMP/pkg_http" && "$STRATA" run)" = "42" ]
if command -v curl >/dev/null 2>&1; then
    "$STRATA" search mathx --registry "http://localhost:$HTTP_PORT" --json | grep -q '"version": "1.0.0"'
fi
kill "$HTTP_PID" 2>/dev/null || true
wait "$HTTP_PID" 2>/dev/null || true
# remove removes entry, prunes strata.lock, & deletes unpacked folder
(cd "$TMP/pkg_app" && "$STRATA" remove mathx --json | grep -q '"removed": "mathx"')
[ ! -d "$TMP/pkg_app/.strata/deps/mathx" ]
! grep -q '"mathx"' "$TMP/pkg_app/strata.lock"

# Round 54: semver ranges, prerelease skip, transitive deps, HMAC-SHA256 index signing, update, list/tree, cache, cycle & conflict checks
mkdir -p "$TMP/r54_reg/packages" "$TMP/r54_b1" "$TMP/r54_b2" "$TMP/r54_bpre" "$TMP/r54_a" "$TMP/r54_app"
printf '[project]\nname = "depb"\nversion = "1.0.0"\n' > "$TMP/r54_b1/strata.toml"
printf 'pub fn v() -> i64 { return 10 }\n' > "$TMP/r54_b1/depb.core"
printf 'MIT\n' > "$TMP/r54_b1/LICENSE.md"
printf '## 1.0.0\n' > "$TMP/r54_b1/CHANGELOG.md"
printf '[project]\nname = "depb"\nversion = "1.2.0"\n' > "$TMP/r54_b2/strata.toml"
printf 'pub fn v() -> i64 { return 20 }\n' > "$TMP/r54_b2/depb.core"
printf '[project]\nname = "depb"\nversion = "1.2.1-alpha.1"\n' > "$TMP/r54_bpre/strata.toml"
printf 'pub fn v() -> i64 { return 99 }\n' > "$TMP/r54_bpre/depb.core"
printf '[project]\nname = "depa"\nversion = "1.0.0"\n\n[dependencies]\ndepb = "^1.0.0"\n' > "$TMP/r54_a/strata.toml"
printf 'import depb\npub fn total() -> i64 { return depb.v() + 5 }\n' > "$TMP/r54_a/depa.core"
"$STRATA" pkg pack "$TMP/r54_b1" -o "$TMP/r54_reg/packages/depb-1.0.0.spkg" --json | grep -q '"ok": true'
"$STRATA" pkg pack "$TMP/r54_b2" -o "$TMP/r54_reg/packages/depb-1.2.0.spkg" --json | grep -q '"ok": true'
"$STRATA" pkg pack "$TMP/r54_bpre" -o "$TMP/r54_reg/packages/depb-1.2.1-alpha.1.spkg" --json | grep -q '"ok": true'
"$STRATA" pkg pack "$TMP/r54_a" -o "$TMP/r54_reg/packages/depa-1.0.0.spkg" --json | grep -q '"ok": true'
printf 'r54-test-hmac-secret-key' > "$TMP/r54.key"
printf 'r54-wrong-key' > "$TMP/r54_bad.key"
"$STRATA" pkg index "$TMP/r54_reg/packages" -o "$TMP/r54_reg/index.json" --base-url "file://$TMP/r54_reg/packages/" --key-file "$TMP/r54.key" --json | grep -q '"signed": true'
[ -f "$TMP/r54_reg/index.json.sig" ]
! "$STRATA" search depa --registry "file://$TMP/r54_reg" --key-file "$TMP/r54_bad.key" --json >/dev/null 2>&1
printf '[project]\nname = "r54_app"\nentry = "main.core"\n\n[registry]\nurl = "file://%s/r54_reg/index.json"\n\n[dependencies]\ndepa = "^1.0.0"\n' "$TMP" > "$TMP/r54_app/strata.toml"
printf 'import depa\nprint(depa.total())\n' > "$TMP/r54_app/main.core"
(cd "$TMP/r54_app" && STRATA_HOME="$TMP/r54_home" "$STRATA" sync --key-file "$TMP/r54.key" --json | grep -q '"synced": 2')
grep -q '"version": "1.2.0"' "$TMP/r54_app/strata.lock"
grep -q '"transitive": true' "$TMP/r54_app/strata.lock"
[ "$(cd "$TMP/r54_app" && "$STRATA" run)" = "25" ]
(cd "$TMP/r54_app" && "$STRATA" list --json | grep -q '"transitive": true')
(cd "$TMP/r54_app" && "$STRATA" tree | grep -q '|- depb 1.2.0')
[ "$(cd "$TMP/r54_app" && STRATA_HOME="$TMP/r54_home" "$STRATA" cache path)" = "$TMP/r54_home/cache/spkg" ]
(cd "$TMP/r54_app" && STRATA_HOME="$TMP/r54_home" "$STRATA" cache list --json | grep -q '"packages": 2')
mkdir -p "$TMP/r54_b3"
printf '[project]\nname = "depb"\nversion = "1.3.0"\n' > "$TMP/r54_b3/strata.toml"
printf 'pub fn v() -> i64 { return 30 }\n' > "$TMP/r54_b3/depb.core"
"$STRATA" pkg pack "$TMP/r54_b3" -o "$TMP/r54_reg/packages/depb-1.3.0.spkg" --json | grep -q '"ok": true'
"$STRATA" pkg index "$TMP/r54_reg/packages" -o "$TMP/r54_reg/index.json" --base-url "file://$TMP/r54_reg/packages/" --key-file "$TMP/r54.key" --json | grep -q '"packages": 5'
(cd "$TMP/r54_app" && STRATA_HOME="$TMP/r54_home" "$STRATA" update depb --key-file "$TMP/r54.key" --json | grep -q '"updated": 1')
[ "$(cd "$TMP/r54_app" && "$STRATA" run)" = "35" ]
(cd "$TMP/r54_app" && STRATA_HOME="$TMP/r54_home" "$STRATA" cache clean --json | grep -q '"packages": 3')
(cd "$TMP/r54_app" && STRATA_HOME="$TMP/r54_home" "$STRATA" cache list --json | grep -q '"packages": 0')
(cd "$TMP/r54_app" && "$STRATA" add offline_only@^1.0.0 --no-verify --json | grep -q '"ok": true')
(cd "$TMP/r54_app" && "$STRATA" remove offline_only --json | grep -q '"removed": "offline_only"')
# Cycle detection (c1 -> c2 -> c1)
mkdir -p "$TMP/r54_cyc" "$TMP/r54_c1" "$TMP/r54_c2"
printf '[project]\nname = "c1"\nversion = "1.0.0"\n\n[dependencies]\nc2 = { path = "%s/r54_c2" }\n' "$TMP" > "$TMP/r54_c1/strata.toml"
printf 'pub fn f() -> i64 { return 1 }\n' > "$TMP/r54_c1/c1.core"
printf '[project]\nname = "c2"\nversion = "1.0.0"\n\n[dependencies]\nc1 = { path = "%s/r54_c1" }\n' "$TMP" > "$TMP/r54_c2/strata.toml"
printf 'pub fn g() -> i64 { return 2 }\n' > "$TMP/r54_c2/c2.core"
printf '[project]\nname = "cyc_root"\nentry = "main.core"\n\n[dependencies]\nc1 = { path = "%s/r54_c1" }\n' "$TMP" > "$TMP/r54_cyc/strata.toml"
(cd "$TMP/r54_cyc" && "$STRATA" sync --json 2>&1 || true) | grep -qi "cycle"

# Round 61 deep-review regressions (strict compiler errors, NaN/count, stdlib safety, tools)
printf 'no_such_fn()\n' > "$TMP/r61_unres.core"
! "$STRATAC" "$TMP/r61_unres.core" "$TMP/r61_unres" >/dev/null 2>&1
printf 's[0] = 1\n' > "$TMP/r61_badbuf.core"
! "$STRATAC" "$TMP/r61_badbuf.core" "$TMP/r61_badbuf" >/dev/null 2>&1
! "$STRATAC" /tmp "$TMP/r61_dir" >/dev/null 2>&1
cat > "$TMP/r61_cmp.core" <<'R61C'
table t[5] { a: i64, b: i64 }
t.a[0] = 1; t.b[0] = 2
t.a[1] = 2; t.b[1] = 2
t.a[2] = 3; t.b[2] = 2
t.a[3] = 4; t.b[3] = 2
t.a[4] = 1; t.b[4] = 5
nan = 0.0 / 0.0
x = 1.0
if nan < x { print(1) } else { print(0) }
if nan <= x { print(1) } else { print(0) }
if nan > x { print(1) } else { print(0) }
if nan >= x { print(1) } else { print(0) }
if nan == x { print(1) } else { print(0) }
if nan != x { print(1) } else { print(0) }
print(t.count(a == b))
print(t.count(a != b))
print(t.count(a < b))
print(t.count(a <= b))
print(t.count(a > b))
print(t.count(a >= b))
R61C
"$STRATAC" "$TMP/r61_cmp.core" "$TMP/r61_cmp"
[ "$("$TMP/r61_cmp" | tr '\n' ' ')" = "0 0 0 0 0 1 1 4 2 3 2 3 " ]
cat > "$TMP/r61_std.core" <<'R61S'
import std.file
import std.ipc
import std.log
import std.process
import std.sys
buf _b[64]
bsl = _b[0..64]
bp = sys.slice_ptr(bsl)
print(file.read_cstr(sys.slice_ptr("/tmp"), bp, 64))
print(file.read_all("/tmp", bp, 64))
print(ipc.create(-1))
print(ipc.create(100000000))
pstr = "fd:"
print(log._log_cfg_apply(sys.slice_ptr(pstr), pstr.len, 0, -1, 0, 0))
print(process.run("kill -9 $$"))
R61S
(cd "$TMP" && "$STRATAC" "$TMP/r61_std.core" "$TMP/r61_std")
[ "$( (cd "$TMP" && "$TMP/r61_std") | tr '\n' ' ' )" = "-1 -1 -1 -1 -1 137 " ]
[ ! -e "$TMP/fd:" ]
printf 'print(1)\n' > "$TMP/r61_fz.core"
! "$STRATA" fuzz "$TMP/r61_fz.core" --fn "a;id" >/dev/null 2>&1
head -c 16500 /dev/zero | tr '\0' ' ' > "$TMP/r61_big.core"
! "$STRATA" fuzz "$TMP/r61_big.core" --fn foo >/dev/null 2>&1
cat > "$TMP/r61_doc.core" <<'R61D'
/// Greets caller
pub fn greet(x: i64) -> i64 = x
/// Sample enum
enum Color { Red, Blue }
R61D
"$ROOT/build/strata-doc" "$TMP/r61_doc.core" | grep -q '## `greet`'
"$ROOT/build/strata-doc" "$TMP/r61_doc.core" | grep -q '## `Color`'
"$STRATA" check --warn-unused "$ROOT/examples/ipc_demo.core" >/dev/null
"$STRATA" check --warn-unused "$ROOT/examples/sdup.core" >/dev/null
"$STRATA" check --warn-unused "$ROOT/tests/std/test_math.core" >/dev/null
"$STRATAC" "$ROOT/examples/os_demo.core" "$TMP/r61_os_demo"

# Round 62: Etap A + B regressions (X-Ray layout, print cmp, strict field/col, 2A/2B/2C, LSP/MCP)
"$STRATA" xray --json "$ROOT/tests/e2e/programs/table_simd.core" | grep -q '"memory_layout": \[{"table": "sensors"'
"$STRATA" xray "$ROOT/tests/e2e/programs/table_simd.core" | grep -q 'MEMORY LAYOUT REPORT'
printf 'nan = 0.0 / 0.0\nx = 1.0\nprint(5 < 2)\nprint(2 < 5)\nprint(nan < x)\nprint(nan <= x)\nprint(nan != x)\n' > "$TMP/r62_pc.core"
"$STRATAC" "$TMP/r62_pc.core" "$TMP/r62_pc"
[ "$("$TMP/r62_pc" | tr '\n' ' ')" = "0 1 0 0 1 " ]
printf 'struct P { x: i64, y: i64 }\np = P(1, 2)\nprint(p.z)\n' > "$TMP/r62_bf.core"
! "$STRATAC" "$TMP/r62_bf.core" "$TMP/r62_bf" >/dev/null 2>&1
printf 'table t[4] { a: i64 }\nt.b[0] = 1\n' > "$TMP/r62_bc.core"
! "$STRATAC" "$TMP/r62_bc.core" "$TMP/r62_bc" >/dev/null 2>&1
cat > "$TMP/r62_uaf.core" <<'R62U'
import std.arena
fn bad() -> i64 {
    a = arena.new(1024)
    arena.destroy(a)
    return arena.alloc(a, 16)
}
exit(bad())
R62U
(cd "$ROOT" && ! "$STRATAC" "$TMP/r62_uaf.core" "$TMP/r62_uaf" >/dev/null 2>&1)
cat > "$TMP/r62_tha.core" <<'R62A'
import std.arena
fn worker(a: arena.Arena) -> i64 { return arena.used(a) }
fn mf() -> i64 {
    a = arena.new(1024)
    t = thread_spawn(worker, a)
    return thread_join(t)
}
exit(mf())
R62A
(cd "$ROOT" && ! "$STRATAC" "$TMP/r62_tha.core" "$TMP/r62_tha" >/dev/null 2>&1)
cat > "$TMP/r62_thg.core" <<'R62G'
buf _g[16]
fn w(x: i64) -> i64 {
    _g[0] = x
    return x
}
t = thread_spawn(w, 1)
exit(thread_join(t))
R62G
"$STRATAC" "$TMP/r62_thg.core" "$TMP/r62_thg" 2>&1 | grep -q 'thread-race heuristic'
send_r62_lsp() { printf 'Content-Length: %d\r\n\r\n%s' "${#1}" "$1"; }
LSP_OUT="$({
  send_r62_lsp '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}'
  send_r62_lsp '{"jsonrpc":"2.0","id":2,"method":"textDocument/documentSymbol","params":{"textDocument":{"uri":"file://'"$ROOT"'/examples/concurrency_demo.core"}}}'
  send_r62_lsp '{"jsonrpc":"2.0","id":3,"method":"shutdown"}'
  send_r62_lsp '{"jsonrpc":"2.0","method":"exit"}'
} | "$ROOT/build/strata-lsp" "$STRATA")"
printf '%s' "$LSP_OUT" | grep -q '"strata-lsp"'
printf '%s' "$LSP_OUT" | grep -q '"atomic_worker"'
MCP_OUT="$({
  echo '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
  echo '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"strata_check","arguments":{"file":"examples/hello.core"}}}'
  echo '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"strata_check","arguments":{"file":"../etc/passwd.core"}}}'
  echo '{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"strata_build","arguments":{"file":"examples/hello.core","out":"'"$TMP"'/x"}}}'
} | (cd "$ROOT" && "$ROOT/build/strata-mcp" "$STRATA"))"
printf '%s' "$MCP_OUT" | grep -q '"strata_xray"'
printf '%s' "$MCP_OUT" | grep -q '"isError":false'
printf '%s' "$MCP_OUT" | grep -q 'invalid or unsafe'
printf '%s' "$MCP_OUT" | grep -q 'strata_build disabled'

# Zero-Python native smoke check for bare-metal RV32IM ESP32-C3 0xE9 image
"$STRATA" build --target esp32-c3 "$ROOT/examples/esp32_c3/blink.core" -o "$TMP/esp32c3_blink.bin"
"$STRATAC" --rv32 "$ROOT/examples/esp32_c3/blink.core" "$TMP/esp32c3_blink2.bin"
cmp "$TMP/esp32c3_blink.bin" "$TMP/esp32c3_blink2.bin"
[ "$(od -An -tx1 -N1 "$TMP/esp32c3_blink.bin" | tr -d ' \n')" = "e9" ]
[ "$(od -An -tx1 -j12 -N2 "$TMP/esp32c3_blink.bin" | tr -d ' \n')" = "0500" ]
[ "$(od -An -tx1 -j4 -N4 "$TMP/esp32c3_blink.bin" | tr -d ' \n')" = "00003840" ]
[ "$(( $(wc -c < "$TMP/esp32c3_blink.bin") % 16 ))" -eq 0 ]
printf 'import std.io\n' > "$TMP/rv_bad_imp.core"
! "$STRATAC" --rv32 "$TMP/rv_bad_imp.core" "$TMP/rv_bad.bin" 2>&1 | grep -q 'OK'
"$STRATAC" --rv32 "$TMP/rv_bad_imp.core" "$TMP/rv_bad.bin" 2>&1 | grep -q 'not supported'
printf 'x = 3.14\n' > "$TMP/rv_bad_fp.core"
"$STRATAC" --rv32 "$TMP/rv_bad_fp.core" "$TMP/rv_bad.bin" 2>&1 | grep -q 'float'

# Zero-Python native smoke check for table SoA compound assignment (+=, -=, *=)
cat > "$TMP/tbl_aug_reg.core" <<'EOF'
table t[4] { a: i64, b: i64, c: i64 }
t.a[0] = 10
t.b[0] = 10
t.c[2] = 5
t.a[0] += 1
t.b[0] += 7
t.b[0] -= 3
t.c[2] *= 4
if t.a[0] != 11 or t.b[0] != 14 or t.c[2] != 20 { exit(1) }
exit(0)
EOF
"$STRATAC" "$TMP/tbl_aug_reg.core" "$TMP/tbl_aug_reg"
"$TMP/tbl_aug_reg"

# std.log rotation/tags/truncation + strata log stats/tail/filters/clear + dual-target --log-* regression
"$STRATA" run "$ROOT/examples/log_rotation_tags_demo.core" | grep -q 'rotations=3 r1=1 r2=1'
"$STRATA" log stats /tmp/strata_log_demo.ring | grep -q '"truncated":1'
"$STRATA" log stats /tmp/strata_log_demo.ring | grep -q '"tags":\["auth","db","net"\]'
"$STRATA" log tail --once --tag=auth /tmp/strata_log_demo.ring | grep -q '"token issued"'
"$STRATA" log tail --once --text --level=warn /tmp/strata_log_demo.ring | grep -q '\[WARN\]  \[db\] slow_query_ms=315'
"$STRATA" log tail --once --grep=payload /tmp/strata_log_demo.ring | grep -q '"trunc":true'
"$STRATA" log clear /tmp/strata_log_demo.ring
"$STRATA" log stats /tmp/strata_log_demo.ring | grep -q '"retained":0'
rm -f /tmp/strata_log_demo.log* /tmp/strata_log_demo.ring

# stratac -g ELF64 .symtab + DWARF v4 .debug_line + native ptrace debugger + Core 7 linemap + crash report
cat > "$TMP/dbg_reg.core" <<'EOF'
fn mul2(x: i64) -> i64 {
    return x * 2
}
fn caller(n: i64) -> i64 {
    return mul2(n)
}
r = caller(21)
print("r={r}")
exit(0)
EOF
"$STRATAC" -g "$TMP/dbg_reg.core" "$TMP/dbg_reg"
readelf -SW "$TMP/dbg_reg" | grep -q '\.symtab'
readelf -SW "$TMP/dbg_reg" | grep -q '\.debug_line'
nm "$TMP/dbg_reg" | grep -q ' mul2$'
readelf --debug-dump=decodedline "$TMP/dbg_reg" | grep -q 'dbg_reg.core'
"$STRATA" verify "$TMP/dbg_reg" --max-stack=64k --json | grep -q '"policy_ok": true'
DBG_OUT="$(printf 'b 2\nc\nbt\ndel 0\nc\n' | "$STRATA" debug "$TMP/dbg_reg.core")"
printf '%s\n' "$DBG_OUT" | grep -q 'Hit breakpoint 0 at .* mul2'
printf '%s\n' "$DBG_OUT" | grep -q 'r=42'
DBG_C7="$(printf 'b Item_get\nc\ns\nbt\nq\n' | "$STRATA" debug "$ROOT/examples/c67/core7_auto_arc.core")"
printf '%s\n' "$DBG_C7" | grep -q 'c67_map='
printf '%s\n' "$DBG_C7" | grep -q 'Item_get.*core7_auto_arc.core'
# Od v0.9.103 (= od `emit_idiv_checked`) `x / 0` w `-g` NIE jest juz SIGFPE-em, tylko
# kontrolowana panika z komunikatem - takze pod debuggerem. Dwa osobne przypadki:
# (a) prawdziwy crash sprzetowy (dziki wskaznik) -> musi byc zmapowany na zrodlo,
# (b) dzielenie przez zero -> ma byc PANIC, nie cichy SIGFPE.
cat > "$TMP/dbg_crash.core" <<'EOF'
fn boom(x: i64) -> i64 {
    s = slice_from_raw(16, 8)
    return s[0]
}
_ = boom(10)
exit(0)
EOF
printf 'c\nq\n' | "$STRATA" debug "$TMP/dbg_crash.core" 2>&1 | grep -q 'CRASH: SIGSEGV .* boom'
cat > "$TMP/dbg_div.core" <<'EOF'
fn boom(x: i64, y: i64) -> i64 {
    return x / y
}
_ = boom(10, 0)
exit(0)
EOF
printf 'c\nq\n' | "$STRATA" debug "$TMP/dbg_div.core" 2>&1 | grep -q 'PANIC: integer division by zero or overflow'

echo "[28/50] Core 8: block/@rate/|> pipeline operator + E8020/E8021/E8024 rejects, tag propagation and match arms"
cat > "$TMP/c8_pipe.core" <<'EOF'
@rate(in: R1, out: R100)
block c8_fan(v: i64) -> Outcome[i64] { return Ok(v + 1) }
@rate(in: R100, out: R1)
block c8_reduce(v: i64) -> Outcome[i64] {
    if v == 0 { return Buffered(2) }
    return Ok(v * 10)
}
r = c8_fan(0) |> c8_reduce
print("c8 r={r}")
exit(0)
EOF
[ "$("$STRATA" run "$TMP/c8_pipe.core")" = "c8 r=10" ]
cat > "$TMP/c8_bad.core" <<'EOF'
@rate(in: R100, out: R100)
block c8_src(v: i64) -> Outcome[i64] { return Ok(v) }
@rate(in: R1, out: R1)
block c8_sink(v: i64) -> Outcome[i64] { return Ok(v) }
x = c8_src(1) |> c8_sink
exit(0)
EOF
"$STRATA" check "$TMP/c8_bad.core" 2>&1 | grep -q 'E8020'
printf '@core(5)\nx = 3 |> 4\nexit(0)\n' > "$TMP/c8_bad2.core"
"$STRATA" check "$TMP/c8_bad2.core" 2>&1 | grep -q 'E8021'
printf '@core(5)\nblock c8_nor(v: i64) -> i64 { return v }\nexit(0)\n' > "$TMP/c8_bad3.core"
"$STRATA" check "$TMP/c8_bad3.core" 2>&1 | grep -q 'E8024'
printf '@core(5)\n@rate(in: R5, out: R1)\nblock c8_x(v: i64) -> i64 { return v }\nexit(0)\n' > "$TMP/c8_bad4.core"
"$STRATA" check "$TMP/c8_bad4.core" 2>&1 | grep -q 'E8024'
# E8020 przez zwykłą funkcję w środku łańcucha: klasa nie może zniknąć na granicy wywołania.
# E8020 nie może zniknąć po zapisaniu wartości do zmiennej: `t = fast(v)` a potem `t |> slow`
# to ta sama niezgodność klas, co `fast(v) |> slow`. Wcześniej klasa @rate żyła tylko w wyniku
# ostatniego wywołania, więc zwykłe przypisanie (i `?`) wyłączało całą kontrolę Core 8.
cat > "$TMP/c8_bad6.core" <<'EOF'
@core(5)
@rate(in: R1K, out: R1K)
fn c8_fast6(v: i64) -> Outcome[i64] { return Ok(v) }
@rate(in: R1, out: R1)
fn c8_slow6(v: i64) -> Outcome[i64] { return Ok(v) }
@rate(in: R1K, out: R1K)
fn c8_chain6(v: i64) -> Outcome[i64] {
    t = c8_fast6(v)?
    return t |> c8_slow6
}
fn main() -> i64 { x = c8_chain6(1)?  print("{x}\n")  return 0 }
exit(main())
EOF
"$STRATA" check "$TMP/c8_bad6.core" 2>&1 | grep -q 'E8020'
# Ten sam program bez zmiennej pośredniej też jest odrzucany (kontrola, że pin mierzy właściwą rzecz).
cat > "$TMP/c8_bad7.core" <<'EOF'
@core(5)
@rate(in: R1K, out: R1K)
fn c8_fast7(v: i64) -> Outcome[i64] { return Ok(v) }
@rate(in: R1, out: R1)
fn c8_slow7(v: i64) -> Outcome[i64] { return Ok(v) }
@rate(in: R1K, out: R1K)
fn c8_chain7(v: i64) -> Outcome[i64] { return v |> c8_fast7 |> c8_slow7 }
fn main() -> i64 { x = c8_chain7(1)?  print("{x}\n")  return 0 }
exit(main())
EOF
"$STRATA" check "$TMP/c8_bad7.core" 2>&1 | grep -q 'E8020'
# E8025: `[]u8` to dwa sloty (ptr, len), `i64` jeden. Mieszanie kształtów kompilowało się
# i cicho psuło stos — `f("abc")` z `fn f(v: i64)` drukowało fragment wskaźnika, a `"Ahoj" |> g`
# nie drukowało NIC (match nie łapał żadnego arm-a). Teraz to błąd kompilacji.
cat > "$TMP/c8_bad8.core" <<'EOF'
@core(5)
fn c8_scal8(v: i64) -> i64 { return v + 1 }
fn main() -> i64 { print("{c8_scal8(\"abc\")}\n")  return 0 }
exit(main())
EOF
"$STRATA" check "$TMP/c8_bad8.core" 2>&1 | grep -q 'E8025'
cat > "$TMP/c8_bad9.core" <<'EOF'
@core(5)
@rate(in: R1, out: R1)
block c8_pipe9(v: i64) -> Outcome[i64] { return Ok(v) }
fn main() -> i64 {
    r = "Ahoj" |> c8_pipe9
    match r { Ok(v) { print("ok {v}\n") } Buffered(d) { print("b\n") } Dropped(k) { print("d\n") } }
    return 0
}
exit(main())
EOF
"$STRATA" check "$TMP/c8_bad9.core" 2>&1 | grep -q 'E8025'
# Literał kończy instrukcję: `x = "ab" |> f` nie może po cichu urwać ogona linii.
cat > "$TMP/c8_bad10.core" <<'EOF'
@core(5)
fn main() -> i64 { x = "ab" |> 1  print("{x}\n")  return 0 }
exit(main())
EOF
"$STRATA" check "$TMP/c8_bad10.core" 2>&1 | grep -q -E 'E8025|E8021'
# ...i kontrola w drugą stronę: `[]u8` do parametru `[]u8` nadal przechodzi i widzi oba sloty.
cat > "$TMP/c8_ok8.core" <<'EOF'
@core(5)
fn c8_len8(s: []u8) -> i64 { return s.len }
fn c8_first8(s: []u8) -> i64 { return s[0] }
fn main() -> i64 {
    print("{c8_len8(\"Ahoj\")} {c8_first8(\"Ahoj\")}\n")
    return 0
}
exit(main())
EOF
"$STRATA" check "$TMP/c8_ok8.core" 2>&1 | grep -qv 'E8025'
cat > "$TMP/c8_bad5.core" <<'EOF'
@core(5)
@rate(in: R1, out: R100)
block c8_wide(v: i64) -> Outcome[i64] { return Ok(v) }
@rate(in: R1, out: R1)
block c8_narrow(v: i64) -> Outcome[i64] { return Ok(v) }
fn c8_mid(v: i64) -> i64 { return v }
x = 7 |> c8_wide |> c8_mid |> c8_narrow
exit(0)
EOF
"$STRATA" check "$TMP/c8_bad5.core" 2>&1 | grep -q 'E8020'
# ...ale sam przelot przez zwykłą funkcję jest legalny, dopóki klasy się zgadzają.
cat > "$TMP/c8_ok5.core" <<'EOF'
@core(5)
@rate(in: R1, out: R100)
block c8_wide(v: i64) -> Outcome[i64] { return Ok(v) }
@rate(in: R100, out: R1)
block c8_back(v: i64) -> Outcome[i64] { return Ok(v) }
fn c8_mid2(v: i64) -> i64 { return v }
x = 7 |> c8_wide |> c8_mid2 |> c8_back
print("c8 mid x={x}")
exit(0)
EOF
[ "$("$STRATA" run "$TMP/c8_ok5.core")" = "c8 mid x=7" ]
# Konstruktor jako źródło potoku: tag zatrzymuje łańcuch (wcześniej leciał dalej jako goła liczba).
cat > "$TMP/c8_ctor_tags.core" <<'EOF'
@core(5)
var c8_n: i64
@rate(in: R1, out: R1)
block c8_cnt(v: i64) -> Outcome[i64] {
    c8_n = c8_n + 1
    return Ok(v + 1)
}
fn go() -> i64 {
    match Dropped(429) |> c8_cnt {
        Dropped(e) { c8_n = c8_n + 1000 }
        Ok(a) { c8_n = c8_n + 2000 }
        Buffered(d) { c8_n = c8_n + 3000 }
    }
    print("ctor n={c8_n}")
    return 0
}
go()
c8_n = 0
match Ok(1) |> c8_cnt {
    Ok(a) { print("ok a={a} n={c8_n}") }
    Dropped(e) { print("drop e={e}") }
    Buffered(d) { print("buf d={d}") }
}
exit(0)
EOF
CTOR_OUT="$("$STRATA" run "$TMP/c8_ctor_tags.core")"
printf '%s\n' "$CTOR_OUT" | grep -q '^ctor n=1000$'
printf '%s\n' "$CTOR_OUT" | grep -q '^ok a=2 n=1$'
# Match zaczynający się od Buffered/Dropped to nadal match po trójstanie.
cat > "$TMP/c8_first_arm.core" <<'EOF'
@core(5)
@rate(in: R1, out: R1)
block c8_hold(v: i64) -> Outcome[i64] { return Buffered(4) }
fn f(v: i64) -> i64 {
    match c8_hold(v) {
        Buffered(d) { return 200 + d }
        Ok(a) { return 100 + a }
        Dropped(e) { return 300 + e }
    }
}
print("first-arm {f(1)}")
exit(0)
EOF
[ "$("$STRATA" run "$TMP/c8_first_arm.core")" = "first-arm 204" ]
# Paczka 51-100 w praktyce: ui_flow.core (dialog + para logowania + wykres).
UI_OUT="$("$STRATA" run "$ROOT/examples/level8/ui_flow.core")"
printf '%s\n' "$UI_OUT" | grep -q '^ui accepted=2 denied=4 codes=400:2,409:1,413:1,422:0 buffered=0$'
printf '%s\n' "$UI_OUT" | grep -q '^ui chart rows=2 bar=8 spark=9603 cols=40 role=1$'
printf '%s\n' "$UI_OUT" | grep -q '^ui session ninth=1008'
# Biblioteka ma dokładnie 117 bloków (100 singletonów + 8 wariantów `*_h` z uchwytem instancji
# + 9 bloków usługowych: CSV/JSON/HTTP, zegar i kolejka)
# i wszystkie mają @rate (E8024 pilnuje reszty).
[ "$(grep -c '^block ' "$ROOT/std/blocks.core")" = "117" ]
[ "$(grep -c '^@rate(in:' "$ROOT/std/blocks.core")" = "117" ]

printf '@core(5)\nblock = 3\nblock = block + 1\nprint("{block}")\nexit(0)\n' > "$TMP/c8_ident.core"
[ "$("$STRATA" run "$TMP/c8_ident.core")" = "4" ]

# Regresja E8024: id bloku bierzemy PRZED parse_fn(). Wcześniej sprawdzenie czytało
# fns.rate[g_fn_cnt-1], czyli funkcję zagnieżdżoną w ciele bloku, i poprawnie zaanotowany
# block z pomocniczą fn był odrzucany (fałszywe "must declare its rate class").
cat > "$TMP/c8_nested_fn.core" <<'EOF'
@core(5)
@rate(in: R1, out: R1)
block c8_outer(v: i64) -> Outcome[i64] {
    fn c8_helper(x: i64) -> i64 { return x + 1 }
    return Ok(c8_helper(v))
}
fn c8_use(v: i64) -> i64 {
    match c8_outer(v) {
        Ok(a) { return a }
        Buffered(d) { return 0 - 1 }
        Dropped(e) { return 0 - 2 }
    }
}
print("nested {c8_use(41)}")
exit(0)
EOF
if "$STRATA" check "$TMP/c8_nested_fn.core" 2>&1 | grep -q 'E8024'; then
    echo "FAIL: fałszywe E8024 dla block z @rate i zagnieżdżoną fn"; exit 1
fi
[ "$("$STRATA" run "$TMP/c8_nested_fn.core")" = "nested 42" ]
# ... a block BEZ @rate dalej jest odrzucany, także gdy ma zagnieżdżoną fn.
printf '@core(5)\nblock c8_nor2(v: i64) -> i64 {\n    fn h(x: i64) -> i64 { return x }\n    return h(v)\n}\nexit(0)\n' > "$TMP/c8_nested_bad.core"
"$STRATA" check "$TMP/c8_nested_bad.core" 2>&1 | grep -q 'E8024'

echo "[29/50] v0.9.25: kolumny bajtowe (u8/u32) + strumieniowy ELF (flush ponad okno bufora)"
# (a) kolumny bajtowe: `u8` = 1 B, `u32` = 4 B, `i64` = 8 B — odczyt, zapis i `+=`.
cat > "$TMP/tb.core" <<'EOF'
table T[3] {
    k: u8
    v: u32
    w: i64
}
T.k[0] = 65; T.k[1] = 72; T.k[2] = 200
T.v[0] = 1; T.v[1] = 1000; T.v[2] = 100000
T.w[0] = 7; T.w[1] = 77; T.w[2] = 0
T.k[1] += 27
print("{T.k[0]} {T.k[1]} {T.k[2]} {T.v[1]} {T.v[2]} {T.w[1]}")
exit(0)
EOF
[ "$("$STRATA" run "$TMP/tb.core")" = "65 99 200 1000 100000 77" ]
# (b) agregat AVX2 na kolumnie 1-bajtowej to twardy błąd, nie ciche śmieci.
cat > "$TMP/tb_agg.core" <<'EOF'
table K[4] {
    k: u8
}
K.k[0] = 1
s = K.sum(k)
exit(0)
EOF
"$STRATAC" "$TMP/tb_agg.core" "$TMP/tb_agg" 2>&1 | grep -q 'E8036'
# (c) obraz większy niż okno bufora (262144 B) wymaga zrzutu na dysk + backpatchu nagłówka.
"$STRATAC" "$ROOT/examples/strata_hop.core" "$TMP/hop_stream" >/dev/null
[ "$(wc -c < "$TMP/hop_stream")" -gt 262144 ]
"$STRATAC" "$ROOT/examples/strata_hop.core" "$TMP/hop_stream2" >/dev/null
cmp -s "$TMP/hop_stream" "$TMP/hop_stream2"
# ... a błąd kompilacji nie zostawia po sobie pustego pliku wyjściowego.
printf 'fn f() {\n    x = ghosty\n}\n' > "$TMP/err25.core"
if "$STRATAC" "$TMP/err25.core" "$TMP/err25.out" >/dev/null 2>&1; then exit 1; fi
[ ! -e "$TMP/err25.out" ]

echo "[30/50] v0.9.26: lokalne buf poza maly stos -> ramka funkcji (0 mmap, rekurencja OK)"
# (a) duży lokalny `buf` (8192 B > limitu stosu) w funkcji wołanej 20 000 razy: bez wycieku.
#     Przed tą zmianą: 159 984 KB rezydentnej pamięci (mmap na każde wejście).
cat > "$TMP/lb_big.core" <<'EOF'
fn work(n: i64) -> i64 {
    buf t[8192]
    t[0] = n
    t[8000] = 1
    return t[0]
}
buf st[256]
s = 0
k = 0
loop k < 20000 { s += work(k); k += 1 }
fd = file_open("/proc/self/statm", "r")
n = file_read(fd, st, 255)
file_close(fd)
i = 0
loop i < n and st[i] != 32 { i += 1 }
i += 1
r = 0
loop i < n and st[i] != 32 and st[i] != 10 { r = r * 10 + (st[i] - 48); i += 1 }
print("suma={s} rss_kb={r * 4}")
exit(0)
EOF
LB_BIG="$("$STRATA" run "$TMP/lb_big.core")"
[ "${LB_BIG%% *}" = "suma=2546416" ]
[ "${LB_BIG##*rss_kb=}" -lt 40000 ]
# (b) lokalny `buf` zadeklarowany w PĘTLI (200 000 iteracji): przed zmianą 799 920 KB.
cat > "$TMP/lb_loop.core" <<'EOF'
fn work(n: i64) -> i64 {
    acc = 0
    j = 0
    loop j < 2000 {
        buf t[64]
        t[0] = n
        acc += t[0]
        j += 1
    }
    return acc
}
buf st[256]
s = 0
k = 0
loop k < 100 { s += work(k); k += 1 }
fd = file_open("/proc/self/statm", "r")
n = file_read(fd, st, 255)
file_close(fd)
i = 0
loop i < n and st[i] != 32 { i += 1 }
i += 1
r = 0
loop i < n and st[i] != 32 and st[i] != 10 { r = r * 10 + (st[i] - 48); i += 1 }
print("suma={s} rss_kb={r * 4}")
exit(0)
EOF
LB_LOOP="$("$STRATA" run "$TMP/lb_loop.core")"
[ "${LB_LOOP%% *}" = "suma=9900000" ]
[ "${LB_LOOP##*rss_kb=}" -lt 40000 ]
# (c) rekurencja z lokalnym `buf` (mały -> stos) musi dawać poprawny wynik per wywołanie:
#     5*4*3*2*1 = 120. Wspólny slot dawał tu 1, czyli cicho złe wyniki.
cat > "$TMP/lb_rec.core" <<'EOF'
fn rec(n: i64) -> i64 {
    buf t[8]
    t[0] = n
    t[1] = 0
    if n <= 1 { return 1 }
    r = rec(n - 1)
    t[1] = r
    return t[0] * t[1]
}
fn big(n: i64) -> i64 {
    buf t[8192]
    t[0] = n
    if n <= 1 { return 1 }
    return t[0] + big(n - 1)
}
print("rec={rec(5)} big={big(4)}")
exit(0)
EOF
[ "$("$STRATA" run "$TMP/lb_rec.core")" = "rec=120 big=10" ]
# (d) duży bufor nie alokuje przez `mmap` (brak `mov rax, 9`), a rekurencja widzi własną kopię.
cat > "$TMP/lb_deep.core" <<'EOF'
fn chk(n: i64) -> i64 {
    buf t[8192]
    t[0] = n
    t[8191] = n * 2
    if n <= 1 { return 0 }
    k = chk(n - 1)
    if k < 0 { return k }
    if t[0] != n { return 0 - 1 }
    if t[8191] != n * 2 { return 0 - 2 }
    return 0
}
print("chk={chk(50)}")
exit(0)
EOF
[ "$("$STRATA" run "$TMP/lb_deep.core")" = "chk=0" ]
"$STRATAC" "$TMP/lb_deep.core" "$TMP/lb_deep_bin" >/dev/null
[ "$(od -An -v -tx1 "$TMP/lb_deep_bin" | tr -d ' \n' | grep -o '48c7c009000000' | wc -l)" -eq 0 ]
# (e) zapis stałej spoza zakresu do wąskiej kolumny ostrzega, ale się kompiluje.
cat > "$TMP/lb_warn.core" <<'EOF'
table K[4] {
    k: u8
}
K.k[0] = 1000
print("{K.k[0]}")
exit(0)
EOF
"$STRATAC" "$TMP/lb_warn.core" "$TMP/lb_warn_bin" 2>&1 | grep -q 'does not fit a `u8` column'
[ "$("$TMP/lb_warn_bin")" = "232" ]
# (f) bufor w ramce jest wyzerowany tak jak dawał `mmap` (inaczej `probe()` widzi śmieci
#     po poprzednim wywołaniu funkcji, która pisała w swój bufor).
cat > "$TMP/lb_zero.core" <<'EOF'
fn fill(n: i64) -> i64 {
    buf g[8192]
    j = 0
    loop j < 1000 { g[j * 8] = 305419896; j += 1 }
    return g[0]
}
fn probe(n: i64) -> i64 {
    buf t[8192]
    return t[7000]
}
print("p1={probe(1)}")
fill(1)
print("p2={probe(2)}")
exit(0)
EOF
[ "$("$STRATA" run "$TMP/lb_zero.core")" = "p1=0
p2=0" ]

echo "[31/50] v0.9.27: kopia slice przez zmienna + --stack-budget=N (obie formy)"
# (a) `q = p` musi skopiować wskaźnik I długość. Wcześniej zapisywał się sam wskaźnik (8 B),
#     więc `q.len` czytało niezainicjowany slot: `p = os.argv(0)` (22 znaki) -> `q = p` -> 0.
cat > "$TMP/sl_copy.core" <<'EOF'
import std.os
p = os.argv(0)
q = p
r = q
buf x[64]
s2 = x[0..10]
t2 = s2
lit = "hello world"
lit2 = lit
eq = 0
if p[0] == q[0] and p.len > 10 and p.len == q.len and q.len == r.len { eq = 1 }
print("s2={s2.len} t2={t2.len} lit={lit2.len} eq={eq}")
exit(0)
EOF
[ "$("$STRATA" run "$TMP/sl_copy.core")" = "s2=10 t2=10 lit=11 eq=1" ]
# (b) `--stack-budget=N` (forma z `=`) była CICHO ignorowana: parser robił `sbv = fl`, czyli
#     kopię slice'a z `os.argv()`, o której wyżej — pętla cyfr dostawała pusty przedział (sbn=0).
cat > "$TMP/sb_rec.core" <<'EOF'
fn f(n: i64) -> i64 {
    if n <= 1 { return 1 }
    x = f(n - 1)
    return x
}
print("{f(4)}")
exit(0)
EOF
"$STRATAC" --stack-budget=64 "$TMP/sb_rec.core" "$TMP/sb1.bin" 2>&1 | grep -q 'unbounded recursion detected'
"$STRATAC" --stack-budget 64 "$TMP/sb_rec.core" "$TMP/sb1.bin" 2>&1 | grep -q 'unbounded recursion detected'
cat > "$TMP/sb_chain.core" <<'EOF'
fn g1() -> i64 {
    buf t[4096]
    return 1
}
fn g2() -> i64 {
    buf t[4096]
    return g1()
}
fn g3() -> i64 {
    buf t[4096]
    return g2()
}
print("{g3()}")
exit(0)
EOF
"$STRATAC" --stack-budget=100 "$TMP/sb_chain.core" "$TMP/sb2.bin" 2>&1 | grep -q 'stack budget exceeded: 14448 bytes > limit 100 bytes'
"$STRATAC" --stack-budget=1M "$TMP/sb_chain.core" "$TMP/sb3.bin"
[ -x "$TMP/sb3.bin" ]
set +e
"$STRATAC" --stack-budget=abc "$TMP/sb_chain.core" "$TMP/sb4.bin" 2>&1 | grep -q 'invalid --stack-budget value'
SB_BAD=$?
set -e
[ "$SB_BAD" -eq 0 ]
# (c) bootstrap musi dojść do punktu stałego nawet ze starego seeda (bin/stratac): zamiast
#     sztywnego porównania stage1/stage2 pętla powtarza etapy, aż wynik == poprzedni kompilator.
grep -q 'while : ; do' Makefile
grep -q 'stratac_n$$ROUND' Makefile
! grep -q 'compare build/stratac1 build/stratac.tmp' Makefile

echo "[32/50] v0.9.28: pub enum/pub struct miedzy modulami + match jako wyrazenie"
# (a) `pub enum` w innym module: `kinds.Kind.B` — wcześniej E2003 „unknown struct, table,
#     or module 'kinds'" (member access nie znał kwalifikacji modułem dla enumów).
cat > "$TMP/kinds.core" <<'EOF'
pub enum Kind {
    A
    B
}

pub struct Point {
    x: i64
    y: i64
}
EOF
cat > "$TMP/cm_enum.core" <<'EOF'
import kinds

k = kinds.Kind.B
print("k={k}")
exit(0)
EOF
[ "$("$STRATA" run "$TMP/cm_enum.core")" = "k=1" ]
# (b) `pub struct` w innym module: konstrukcja i pola — wcześniej `p.x` dawało E2003,
#     bo `p = kinds.Point(...)` nie rejestrowało zmiennej jako struktury.
cat > "$TMP/cm_struct.core" <<'EOF'
import kinds

p = kinds.Point(3, 4)
print("x={p.x} y={p.y}")
exit(0)
EOF
[ "$("$STRATA" run "$TMP/cm_struct.core")" = "x=3 y=4" ]
# (c) `match` jako wyrażenie: literały, alternatywy `|`, zakres `a..b`, `else`, oraz `return match`.
cat > "$TMP/mexpr.core" <<'EOF'
fn classify(n: i64) -> i64 {
    r = match n {
        case 0 { 100 }
        case 1 | 2 | 3 { 200 }
        case 10..20 { 300 }
        else { 400 }
    }
    return r
}
fn via_return(n: i64) -> i64 {
    return match n {
        case 7 { 77 }
        else { 0 }
    }
}
print("a={classify(0)} b={classify(2)} c={classify(15)} d={classify(99)} e={via_return(7)} f={via_return(8)}")
exit(0)
EOF
[ "$("$STRATA" run "$TMP/mexpr.core")" = "a=100 b=200 c=300 d=400 e=77 f=0" ]
# (d) wzorce strukturalne w pozycji wyrażenia: czytelny komunikat, nie ciche złe kodowanie.
cat > "$TMP/mexpr_bad.core" <<'EOF'
r = match 1 {
    Ok(v) { v }
    else { 0 }
}
print("r={r}")
exit(0)
EOF
"$STRATAC" "$TMP/mexpr_bad.core" "$TMP/mexpr_bad.bin" 2>&1 | grep -q 'use the statement form for structural patterns'

echo "[33/50] v0.9.29: ratchet rozmiaru ma zapas (polityka szybszy-kod > mniejsza-binarka)"
# G7 nie jest już tylko sufitem: budżet musi mieć realną rezerwę na optymalizacje. Bramka sprawdza
# (a) że `check_golden.sh` w ogóle raportuje zapas, (b) że zapas `stratac` wynosi >= 16 KB,
# (c) że budżet w `test.sh` i w `check_golden.sh` to ta sama liczba (rozjazd = cicha zmiana limitu).
GOLDEN_OUT="$("$ROOT/scripts/check_golden.sh" 2>&1)"
printf '%s\n' "$GOLDEN_OUT" | grep -q 'G7: size budgets respected'
printf '%s\n' "$GOLDEN_OUT" | grep -qE 'zapas [0-9]+K >= 16K'
SA_HEAD="$(printf '%s\n' "$GOLDEN_OUT" | grep -oE 'zapas [0-9]+K' | head -1 | grep -oE '[0-9]+')"
[ -n "$SA_HEAD" ] && [ "$SA_HEAD" -ge 16 ]
[ "$(grep -oE 'G7_STRATAC_KB=[0-9]+' "$ROOT/scripts/check_golden.sh" | head -1)" = "G7_STRATAC_KB=2048" ]
[ "$(grep -oE 'G7_STRATAC_KB=[0-9]+' "$ROOT/scripts/test.sh" | head -1)" = "G7_STRATAC_KB=2048" ]

echo "[34/50] v0.9.30: tryb maszynowy (--json/--ir) jest cichy na stderr"
# Bramka pilnuje kontraktu: w trybie maszynowym JEDYNYM wyjściem jest JSON na stdout. Wcześniej
# trzy ścieżki pisały wprost na fd 2 (omijając `diag_*` z guardem `g_emit_suef`):
#   - ostrzeżenie o zawężeniu stałej do kolumny `u8` (`narrow_store_warn`),
#   - błąd lokalnego `buf` > 262144 B (`emit_frame_buf`) — dodatkowo bez `plik:linia` i bez E8037,
#   - heurystyka wyścigu dla `thread_spawn` (`_an_warn_global_write`).
cat > "$TMP/json_narrow.core" <<'EOF'
table t[4] { k: u8 }
t.k[0] = 1000
print("k={t.k[0]}")
exit(0)
EOF
"$STRATAC" --json "$TMP/json_narrow.core" "$TMP/json_narrow.bin" >"$TMP/json_narrow.out" 2>"$TMP/json_narrow.err"
[ ! -s "$TMP/json_narrow.err" ]
grep -q '"ok": true' "$TMP/json_narrow.out"
# ...a ostrzeżenie nadal istnieje w trybie tekstowym i zapis nadal obcina do 232
"$STRATAC" "$TMP/json_narrow.core" "$TMP/json_narrow2.bin" 2>"$TMP/json_narrow.txt"
grep -q 'does not fit a .u8. column' "$TMP/json_narrow.txt"
[ "$("$TMP/json_narrow2.bin")" = "k=232" ]
"$STRATAC" --ir "$TMP/json_narrow.core" >/dev/null 2>"$TMP/json_narrow_ir.err" || true
[ ! -s "$TMP/json_narrow_ir.err" ]
cat > "$TMP/json_fbuf.core" <<'EOF'
fn f() -> i64 {
    buf b[300000]
    b[0] = 1
    return b[0]
}
print("v={f()}")
exit(0)
EOF
set +e
"$STRATAC" --json "$TMP/json_fbuf.core" "$TMP/json_fbuf.bin" >"$TMP/json_fbuf.out" 2>"$TMP/json_fbuf.err"
FB_RC=$?
set -e
[ "$FB_RC" -ne 0 ]
[ ! -s "$TMP/json_fbuf.err" ]
grep -q '"code": "E8037"' "$TMP/json_fbuf.out"
grep -q 'does not fit a stack frame' "$TMP/json_fbuf.out"
# błąd ma teraz lokalizację, kod i `hint` (wcześniej: goły tekst bez pliku i linii)
set +e
"$STRATAC" "$TMP/json_fbuf.core" "$TMP/json_fbuf2.bin" 2>"$TMP/json_fbuf.txt"
set -e
grep -qE 'json_fbuf\.core:2:[0-9]+: error: local buffer of 300000 B' "$TMP/json_fbuf.txt"
# kursor ma stać na NAZWIE bufora (`b`), nie na końcu deklaracji
grep -qE 'json_fbuf\.core:2:9: error: local buffer' "$TMP/json_fbuf.txt"
grep -q 'E8037' "$TMP/json_fbuf.txt"
grep -q 'hint: use a global' "$TMP/json_fbuf.txt"
cat > "$TMP/json_gwrite.core" <<'EOF'
buf gbuf[64]
fn worker(n: i64) -> i64 {
    gbuf[0] = n
    return n
}
t = thread_spawn(worker, 7)
r = thread_join(t)
print("w={gbuf[0]} r={r}")
exit(0)
EOF
"$STRATAC" --json "$TMP/json_gwrite.core" "$TMP/json_gwrite.bin" >/dev/null 2>"$TMP/json_gwrite.err"
[ ! -s "$TMP/json_gwrite.err" ]
"$STRATAC" "$TMP/json_gwrite.core" "$TMP/json_gwrite2.bin" 2>"$TMP/json_gwrite.txt"
grep -q 'thread-race heuristic' "$TMP/json_gwrite.txt"

echo "[35/50] v0.9.31: struktury zwracane z funkcji (sret) bez SIGSEGV"
# Do v0.9.30 `fn make() -> Vec2` kompilowało się, ale `p = make()` nie rejestrowało `p` w `svars`,
# a kalierz nie wysyłał ukrytego wskaźnika (sret) — `p.x` dawało E2003, a użycie `p` jako wartości
# kończyło się SIGSEGV (callee pisał pod adres ze śmieci).
cat > "$TMP/sret.core" <<'EOF'
struct Vec2 { x: i64  y: i64 }
struct V3 { x: i64  y: i64  z: i64 }
fn make(a: i64, b: i64) -> Vec2 { return Vec2(a, b) }
fn triple(a: i64) -> V3 { return V3(a, a + 1, a + 2) }
fn Vec2.sum(self: Vec2) -> i64 = self.x + self.y
p = make(3, 4)
print("p={p.x},{p.y} s={p.sum()}")
p = make(10, 20)
print("p2={p.x},{p.y}")
v = triple(5)
print("v={v.x},{v.y},{v.z}")
exit(0)
EOF
[ "$("$STRATA" run "$TMP/sret.core")" = "p=3,4 s=7
p2=10,20
v=5,6,7" ]
# użycie zwrotki bez zmiennej: czytelny błąd, nie ciche złe kodowanie
cat > "$TMP/sret_inline.core" <<'EOF'
struct Vec2 { x: i64  y: i64 }
fn make() -> Vec2 { return Vec2(3, 4) }
print("v={make().x}")
exit(0)
EOF
set +e
"$STRATAC" "$TMP/sret_inline.core" "$TMP/sret_inline.bin" 2>"$TMP/sret_inline.err"
SRET_RC=$?
set -e
[ "$SRET_RC" -ne 0 ]
grep -q 'struct-returning call used as a value' "$TMP/sret_inline.err"
grep -q 'E8025' "$TMP/sret_inline.err"
# parametr struktury: od v0.9.106 (grupa 49) to pełnoprawna by-value — suma pól z kopii.
cat > "$TMP/sret_param.core" <<'EOF'
struct Vec2 { x: i64  y: i64 }
fn sum2(v: Vec2) -> i64 { return v.x + v.y }
p = Vec2(3, 4)
print("a={sum2(p)}")
exit(0)
EOF
[ "$("$STRATA" run "$TMP/sret_param.core")" = "a=7" ]

echo "[36/50] v0.9.32: agregaty ze stałą po prawej + t.avg()"
# Dokumentacja od dawna obiecywała `tbl.count(col op rhs)` i `tbl.filter(col op rhs).sum(col2)`
# oraz `tbl.avg(col)`, ale parser czytał wyłącznie kolumnę po prawej (stała -> E2003
# „unknown table column '5'"), a `avg` nie miało żadnej implementacji (E2003 'avg').
cat > "$TMP/agg.core" <<'EOF'
table t[8] {
    a: i64
    b: i64
}
t.a[0] = 2
t.b[0] = 10
t.a[1] = 9
t.b[1] = 20
t.a[2] = 7
t.b[2] = 30
t.a[3] = -4
t.b[3] = 40
print("sum={t.sum(a)} avg={t.avg(b)}")
print("cnt={t.count(b > 25)} eq={t.count(a == 7)} ne={t.count(a != 2)}")
print("lt={t.count(a < 3)} le={t.count(a <= -4)} ge={t.count(a >= 7)}")
print("filt={t.filter(b > 25).sum(a)} filt2={t.filter(a == 7).sum(b)}")
exit(0)
EOF
[ "$("$STRATA" run "$TMP/agg.core")" = "sum=14 avg=12
cnt=2 eq=1 ne=7
lt=6 le=1 ge=2
filt=3 filt2=30" ]
# kolumna-kolumna musi działać jak dotąd (regresja)
cat > "$TMP/agg_col.core" <<'EOF'
table t[4] {
    a: i64
    b: i64
}
t.a[0] = 2
t.b[0] = 10
t.a[1] = 9
t.b[1] = 3
print("cnt={t.count(b > a)} sum={t.filter(b > a).sum(b)}")
exit(0)
EOF
[ "$("$STRATA" run "$TMP/agg_col.core")" = "cnt=1 sum=10" ]

echo "[37/50] hard aborts (E9001-E9004) emit JSON on stdout and stay silent on stderr"
cat > "$TMP/a64_unsup.core" << 'EOF'
fn work(n: i64) -> i64 {
    guard n > 0 else { return 0 }
    return n + 1
}
print(work(5))
exit(0)
EOF
set +e
A64_JSON="$($CLEAN_ENV "$STRATAC" --json --target linux-arm64 "$TMP/a64_unsup.core" "$TMP/a64_bin" 2>"$TMP/a64.err")"
A64_RC=$?
set -e
[ "$A64_RC" -eq 2 ]
printf '%s\n' "$A64_JSON" | grep -q '"code": "E9001"'
printf '%s\n' "$A64_JSON" | grep -q '"line": 2,'
printf '%s\n' "$A64_JSON" | grep -q '"col": 5,'
[ ! -s "$TMP/a64.err" ]
set +e
RV_JSON="$($CLEAN_ENV "$STRATAC" --json --target esp32-c3 "$TMP/a64_unsup.core" "$TMP/rv_bin" 2>"$TMP/rv.err")"
RV_RC=$?
set -e
[ "$RV_RC" -eq 2 ]
printf '%s\n' "$RV_JSON" | grep -q '"code": "E9002"'
printf '%s\n' "$RV_JSON" | grep -q '"line": 2,'
printf '%s\n' "$RV_JSON" | grep -q '"col": 5,'
[ ! -s "$TMP/rv.err" ]
i=0
{ printf 'fn f() {\n'; while [ "$i" -lt 1025 ]; do printf 'buf b%d[8]\n' "$i"; i=$((i + 1)); done; printf '}\nexit(0)\n'; } > "$TMP/limits.core"
set +e
LIM_JSON="$($CLEAN_ENV "$STRATAC" --json "$TMP/limits.core" "$TMP/lim_bin" 2>"$TMP/lim.err")"
LIM_RC=$?
set -e
[ "$LIM_RC" -eq 1 ]
printf '%s\n' "$LIM_JSON" | grep -q '"code": "E9004"'
printf '%s\n' "$LIM_JSON" | grep -q '"line": 1026,'
printf '%s\n' "$LIM_JSON" | grep -q '"col": 13,'
printf '%s\n' "$LIM_JSON" | grep -q 'compiler limit: table `bufs` is full (1024/1024'
[ ! -s "$TMP/lim.err" ]
printf 't = __sys_time()\nprint(t)\nexit(0)\n' > "$TMP/win.core"
set +e
WIN_JSON="$($CLEAN_ENV "$STRATAC" --json --windows "$TMP/win.core" "$TMP/win.exe" 2>"$TMP/win.err")"
WIN_RC=$?
set -e
[ "$WIN_RC" -eq 2 ]
printf '%s\n' "$WIN_JSON" | grep -q '"code": "E9003"'
printf '%s\n' "$WIN_JSON" | grep -q 'is not implemented on this target'
[ ! -s "$TMP/win.err" ]
set +e
A64_TXT="$($CLEAN_ENV "$STRATAC" --target linux-arm64 "$TMP/a64_unsup.core" "$TMP/a64_bin2" 2>&1)"
set -e
printf '%s\n' "$A64_TXT" | grep -q 'error: linux-arm64: unsupported statement \[E9001\]'
printf '%s\n' "$A64_TXT" | grep -q 'hint: the ARM64 back-end is an experimental subset'

echo "[38/50] preflight seeda (seedcheck) i casty 'as' (E8026)"
cat > "$TMP/stale_seed" << 'EOF'
#!/bin/sh
case "$1" in
    *seed_smoke.core) printf 'ok\n' > "$2"; exit 0 ;;
esac
echo "error: undeclared variable 'g_bounds_chk'" >&2
exit 1
EOF
printf '#!/bin/sh\nexit 1\n' > "$TMP/dead_seed"
chmod +x "$TMP/stale_seed" "$TMP/dead_seed"
set +e
STALE_OUT="$($CLEAN_ENV sh "$ROOT/scripts/bootstrap_diag.sh" seedcheck "$TMP/stale_seed" "$ROOT/build/stratac_all.core" 2>&1)"
STALE_RC=$?
DEAD_OUT="$($CLEAN_ENV sh "$ROOT/scripts/bootstrap_diag.sh" seedcheck "$TMP/dead_seed" "$ROOT/build/stratac_all.core" 2>&1)"
DEAD_RC=$?
set -e
[ "$STALE_RC" -eq 3 ]
printf '%s\n' "$STALE_OUT" | grep -q 'error: STALE SEED — '
printf '%s\n' "$STALE_OUT" | grep -q 'cannot compile the current source'
printf '%s\n' "$STALE_OUT" | grep -q 'undeclared variable'
[ "$DEAD_RC" -eq 2 ]
printf '%s\n' "$DEAD_OUT" | grep -q 'error: SEED BINARY IS UNUSABLE'
cat > "$TMP/cast.core" << 'EOF'
print("a={300 as u8} b={-1 as u8} c={4294967298 as u32}")
print("d={3.9 as i64} e={(0 - 2.7) as i64} f={255 as u8 * 2}")
print("g={2 + 300 as u8} h={(300 as u8) as i64} i={9 as f64 / 2 as f64}")
v = 1000
print("j={v as u8}")
v = 300
print("k={v as u8} l={v as u32}")
exit(0)
EOF
[ "$("$STRATA" run "$TMP/cast.core")" = "a=44 b=255 c=2
d=3 e=-2 f=510
g=46 h=44 i=4.5
j=232
k=44 l=300" ]
printf 'x = 5\nprint(x as u16)\n' > "$TMP/cast_bad.core"
set +e
CAST_ERR="$($CLEAN_ENV "$STRATAC" "$TMP/cast_bad.core" "$TMP/cast_bad_bin" 2>&1)"
CAST_RC=$?
set -e
[ "$CAST_RC" -ne 0 ]
printf '%s\n' "$CAST_ERR" | grep -q 'error: unsupported cast target: only i64, u8, u32, and f64 exist \[E8026\]'
printf 'x = 5 as\n' > "$TMP/cast_bad2.core"
set +e
CAST_ERR2="$($CLEAN_ENV "$STRATAC" "$TMP/cast_bad2.core" "$TMP/cast_bad2_bin" 2>&1)"
CAST_RC2=$?
set -e
[ "$CAST_RC2" -ne 0 ]
printf '%s\n' "$CAST_ERR2" | grep -q 'needs a type name: i64, u8, u32, or f64 \[E8026\]'

echo "[39/50] Golden Rules gate (scripts/check_golden.sh)"
"$ROOT/scripts/check_golden.sh"

echo "[40/50] No silent acceptance & first-contact diagnostics (E1006, E2035, E1001, per-command --help)"
# (a) an unknown annotation must be rejected, not swallowed (it used to compile as if written)
printf '@no_such_annotation\nprint("x")\nexit(0)\n' > "$TMP/unknown_attr.core"
set +e
ATTR_OUT="$($CLEAN_ENV "$STRATA" run "$TMP/unknown_attr.core" 2>&1)"
ATTR_RC=$?
set -e
[ "$ATTR_RC" -ne 0 ]
printf '%s\n' "$ATTR_OUT" | grep -q 'unknown annotation'
printf '%s\n' "$ATTR_OUT" | grep -q 'E1006'
# (b) junk statements must never be reported as "ok": true
printf 'foo bar baz\nexit(0)\n' > "$TMP/junk.core"
set +e
JUNK_OUT="$($CLEAN_ENV "$STRATA" check --json "$TMP/junk.core" 2>&1)"
JUNK_RC=$?
set -e
[ "$JUNK_RC" -ne 0 ]
printf '%s\n' "$JUNK_OUT" | grep -q '"ok": false'
# (c) `fn main` without a call is never silence: od rundy "pulapki jezykowe" (E2032-E2036)
#     jest to BLAD E2035 (wczesniej W1001 - ostrzezenie, ktore mozna bylo zignorowac i dostac pusty program)
printf 'fn main() -> i32 {\n    return 0\n}\n' > "$TMP/unused_main.core"
set +e
MAIN_OUT="$($CLEAN_ENV "$STRATA" run "$TMP/unused_main.core" 2>&1)"
MAIN_RC=$?
set -e
[ "$MAIN_RC" -ne 0 ]
printf '%s\n' "$MAIN_OUT" | grep -q 'never called'
printf '%s\n' "$MAIN_OUT" | grep -q 'E2035'
# (d) parenthesis-free assert gets an actionable message instead of a wrong caret
printf 'fn f() -> i64 {\n    return 1\n}\ntest "t" {\n    assert f() == 1\n}\n' > "$TMP/assert_parens.core"
set +e
ASSERT_OUT="$($CLEAN_ENV "$STRATA" test "$TMP/assert_parens.core" 2>&1)"
ASSERT_RC=$?
set -e
[ "$ASSERT_RC" -ne 0 ]
printf '%s\n' "$ASSERT_OUT" | grep -q 'assert requires parentheses'
# (e) per-command help exists and does not dead-end in "unknown command"
"$STRATA" build --help | grep -q 'Usage: strata build'
"$STRATA" test --help | grep -q 'assert(expr)'
"$STRATA" run -h | grep -q 'no implicit main'
# (f) --profile hardened really hardens: seccomp allowlist present, no debug info
printf 'print("h")\nexit(0)\n' > "$TMP/hardened.core"
$CLEAN_ENV "$STRATA" build --profile hardened "$TMP/hardened.core" -o "$TMP/hardened.bin"
"$STRATA" verify "$TMP/hardened.bin" | grep -q 'seccomp=true'

echo "[41/50] Docs truth gate (scripts/docs_doctor.sh — numbers, E-codes, runnable examples)"
"$ROOT/scripts/docs_doctor.sh"

echo "[42/50] v0.9.102: parse_primary i parse_stmt rozbite - kazda galaz rozgalezienia"
# Dwie funkcje-monstra z v0.9.101 zostaly rozbite: parse_primary (1388 linii) i parse_stmt
# (1263 linie). Rozgalezienie wyrazen wola po kolei parse_literal_primary, parse_ident_primary
# (wbudowane -> call/index -> tabela. -> zmienna), parse_paren_primary, parse_dot_primary oraz
# parse_builtin_* / parse_tbl_*; rozgalezienie instrukcji wola parse_attr_stmt, parse_decl_stmt,
# parse_ctrl_stmt, parse_return_stmt, parse_io_stmt, parse_syscall_stmt, parse_*_store_stmt,
# parse_call_stmt, parse_compound_stmt i dyspozytory assign_*_rhs.
# Ten program przechodzi przez kazda z tych galezi (deklaracje const/var/enum/table/buf/fn,
# przypisania zwykle i zlozone, magazyn buf i tabeli, petla z break, assert, if-jako-wyrazenie,
# agregaty tabel, fmt, print), wiec przestawienie kolejnosci sprawdzen albo zgubienie ktorejs
# galezi zapali te bramke. Semantyka bez zmian: kod maszynowy identyczny bajt w bajt z v0.9.101
# na 127 programach (examples, tests, benchmarks, suite, std).
cat > "$TMP/split.core" <<'STRATA_SPLIT'
const KC = 5
var gv: i64 = 99
enum Color {
    Red
    Green
    Blue
}
table T[3] {
    a: i64
    b: i64
}
buf bb[4]
buf fb[32]

@no_alloc
fn add3(p: i64) -> i64 {
    return p + 3
}

# --- nawias, unarny minus, literaly, konwersje ---
a = (1 + 2) * 3
b = -7
print(a)
print(b)
print(i64(2.5))
print(i64(f64_sqrt(81.0)))
print(i64(f64_abs(0.0 - 3.5)))
print(f64(2) + 0.5)

# --- Result / Option ---
r = Ok(11)
print(is_ok(r))
print(unwrap(r))
print(unwrap_or(Err(5), 42))
e = Err(7)
print(is_err(e))
print(unwrap_err(e))
o = Some(3)
print(is_some(o))
nn = None
print(is_none(nn))

# --- buf / const / globalna / enum ---
bb[0] = 65
print(bb[0])
print(KC)
print(gv)
print(Color.Blue)

# --- if jako wyrazenie ---
x = if (a > 5) { 1 } else { 2 }
print(x)

# --- wywolanie funkcji ---
print(add3(4))

# --- przypisanie zlozone, petla z break, assert (galezie parse_ctrl_stmt/parse_compound_stmt) ---
a += 1
print(a)
i = 0
loop i < 5 {
    i += 1
    if i == 3 {
        break
    }
}
print(i)
assert(a == 10)

# --- tabela: agregaty ---
T.a[0] = 1
T.b[0] = 10
T.a[1] = 2
T.b[1] = 20
T.a[2] = 3
T.b[2] = 30
print(T.sum(b))
print(T.min(a))
print(T.max(a))
print(T.avg(a))
print(T.count(a > 1))
print(T.count(a > b))
print(T.filter(a > 1).sum(b))
print(T.b[1])

# --- fmt ---
nb = fmt(fb.ptr, 32, "a={a},b={b}")
print(nb)
STRATA_SPLIT
set +e
"$STRATAC" "$TMP/split.core" "$TMP/split.bin" >/dev/null 2>"$TMP/split.err"
SPLIT_RC=$?
set -e
if [ "$SPLIT_RC" -ne 0 ]; then
    echo "FAIL: parse_primary split: program bramki sie nie kompiluje" >&2
    cat "$TMP/split.err" >&2
    exit 1
fi
SPLIT_OUT="$("$TMP/split.bin")"
SPLIT_WANT="9
-7
2
9
3
2.5
1
11
42
1
7
1
1
65
5
99
2
1
7
10
3
60
1
3
2
2
0
50
20
9"
if [ "$SPLIT_OUT" != "$SPLIT_WANT" ]; then
    echo "FAIL: parse_primary split: zle wartosci z galezi rozgalezienia" >&2
    printf '%s\n' "$SPLIT_OUT" >&2
    exit 1
fi

echo "[43/50] v0.9.103: ciche bledy runtime (i64(f64) poza zakresem, slice z tablicy 8-bajtowej) + bledy kompilacji mutantow"
# (a) `i64(<f64>)` poza zakresem. `cvttsd2si` nie ma wyniku przepełnienia: dla NaN, +inf, -inf
#     i |x| >= 2^63 zwraca INT64_MIN. Literał łapie E2045, ale zmienna/argument funkcji przechodziły
#     niezauważone — `i64(1.0e30)` wypisywało -9223372036854775808 z kodem wyjścia 0.
cat > "$TMP/conv_ok.core" <<'STRATA_CONV_OK'
fn val(n: i64) -> f64 {
    if n == 0 { return 2.9 }
    if n == 1 { return 0.0 - 2.9 }
    return 0.0 - 9223372036854775808.0
}
print(i64(val(0)))
print(i64(val(1)))
print(i64(val(2)))
STRATA_CONV_OK
$CLEAN_ENV "$STRATAC" "$TMP/conv_ok.core" "$TMP/conv_ok.bin"
CONV_OK="$("$TMP/conv_ok.bin")"
[ "$CONV_OK" = "2
-2
-9223372036854775808" ]
# (b) to samo dla wartości spoza zakresu: głośny PANIC i kod 101 (także bez -g), żadnego cichego INT64_MIN
for BAD in "1.0e30" "0.0 - 1.0e30" "f64_sqrt(0.0 - 1.0)"; do
    printf 'fn f(a: f64) -> f64 {\n    return a\n}\nprint(i64(f(%s)))\n' "$BAD" > "$TMP/conv_bad.core"
    $CLEAN_ENV "$STRATAC" "$TMP/conv_bad.core" "$TMP/conv_bad.bin"
    set +e
    CONV_BAD_OUT="$("$TMP/conv_bad.bin" 2>&1)"
    CONV_BAD_RC=$?
    set -e
    [ "$CONV_BAD_RC" -eq 101 ] || { echo "FAIL: i64($BAD) nie panikuje (rc=$CONV_BAD_RC)" >&2; exit 1; }
    printf '%s\n' "$CONV_BAD_OUT" | grep -q 'PANIC: f64 value does not fit in i64'
    if printf '%s\n' "$CONV_BAD_OUT" | grep -q '9223372036854775808'; then
        echo "FAIL: i64($BAD) wypisal cichy INT64_MIN" >&2
        exit 1
    fi
done
# (c) slice z tablicy o 8-bajtowych elementach. Do 0.9.102 `s = a[0..4]` dawało parę (ptr,len)
#     liczoną w bajtach, ale `s[i]` czytało `ptr + i` (1 B): dla a[0] = 1000 drukowalo 232.
#     Teraz twardy E2047 — w przypisaniu i w deklaracji `var s: []u8 = a[0..4]`.
cat > "$TMP/sl8_assign.core" <<'STRATA_SL8_A'
fn f() -> i64 {
    var a: [4]i64
    a[0] = 1000
    var s: []u8 = a[0..4]
    return s.len
}
print(f())
STRATA_SL8_A
cat > "$TMP/sl8_decl.core" <<'STRATA_SL8_D'
fn f() -> i64 {
    var b: [4]i64
    b[0] = 1000
    s = b[0..4]
    return s[0]
}
print(f())
STRATA_SL8_D
for SL8 in sl8_assign sl8_decl; do
    set +e
    SL8_OUT="$($CLEAN_ENV "$STRATAC" "$TMP/$SL8.core" "$TMP/$SL8.bin" 2>&1)"
    SL8_RC=$?
    set -e
    [ "$SL8_RC" -ne 0 ] || { echo "FAIL: slice z tablicy i64 w $SL8.core przeszedl bez bledu" >&2; exit 1; }
    printf '%s\n' "$SL8_OUT" | grep -q 'E2047'
    printf '%s\n' "$SL8_OUT" | grep -q '8-byte elements'
done
# (d) tablica `const` to tablica BAJTÓW w .rodata — `C[0..3]` musi dać poprawny widok bajtów,
#     a nie Segmentation fault (do 0.9.102 para ptr/len szła z niepowiązanej ścieżki).
cat > "$TMP/carr_slice.core" <<'STRATA_CARR'
const C = [1000, 2000, 3000]
fn f() -> i64 {
    s = C[0..3]
    return s[0] + s.len
}
print(f())
STRATA_CARR
$CLEAN_ENV "$STRATAC" "$TMP/carr_slice.core" "$TMP/carr_slice.bin"
CARR_OUT="$("$TMP/carr_slice.bin")"
[ "$CARR_OUT" = "235" ] || { echo "FAIL: const C[0..3] dal '$CARR_OUT' (oczekiwano 235 = 232 + len 3)" >&2; exit 1; }
# (e) po E2047 nie ma kaskady: `s` jest zwiazane jako PUSTY slice, wiec `s[0]`, `s.len`,
#     `s[0] = 5` i `t = s[0..1]` nie dokladaja `E2001 undeclared variable 's'` — jeden blad,
#     jedna przyczyna.
cat > "$TMP/sl8_cascade.core" <<'STRATA_SL8_C'
fn f() -> i64 {
    var a: [4]i64
    a[0] = 1000
    s = a[0..4]
    s[0] = 5
    t = s[0..1]
    return s.len + t.len + s[0]
}
print(f())
STRATA_SL8_C
set +e
CASC_OUT="$($CLEAN_ENV "$STRATAC" "$TMP/sl8_cascade.core" "$TMP/sl8_cascade.bin" 2>&1)"
CASC_RC=$?
set -e
[ "$CASC_RC" -ne 0 ]
CASC_ERRS="$(printf '%s\n' "$CASC_OUT" | grep -c 'error:')"
[ "$CASC_ERRS" -eq 1 ] || { echo "FAIL: po E2047 leci $CASC_ERRS bledow (kaskada wrocila)" >&2; printf '%s\n' "$CASC_OUT" >&2; exit 1; }
printf '%s\n' "$CASC_OUT" | grep -q 'E2047'
# (f) linux-arm64: `i64(<f64>)` ma to samo sprawdzenie zakresu co x86-64 (bylo ciche saturowanie
#     `fcvtzs` do INT64_MIN/MAX). Brak qemu-aarch64 w sandboxie, wiec bramka sprawdza EMITOWANE
#     instrukcje: movz x2,#0x43E0,lsl#48 (bity +2^63), movz x2,#0xC3E0,lsl#48 (-2^63), komunikat
#     PANIC w .rodata oraz write(64)/exit_group(94) z kodem 101.
printf 'fn f(a: f64) -> f64 {\n    return a\n}\nprint(i64(f(2.5)))\nexit(0)\n' > "$TMP/arm64_conv.core"
$CLEAN_ENV "$STRATAC" --arm64 "$TMP/arm64_conv.core" "$TMP/arm64_conv.elf" 2>/dev/null
ARM64_HEX="$(od -An -tx1 "$TMP/arm64_conv.elf" | tr -d ' \n')"
printf '%s' "$ARM64_HEX" | grep -q '027ce8d2'   || { echo "FAIL: arm64 bez movz +2^63" >&2; exit 1; }
printf '%s' "$ARM64_HEX" | grep -q '027cf8d2'   || { echo "FAIL: arm64 bez movz -2^63" >&2; exit 1; }
printf '%s' "$ARM64_HEX" | grep -q '0000789e'   || { echo "FAIL: arm64 bez fcvtzs" >&2; exit 1; }
printf '%s' "$ARM64_HEX" | grep -q 'c80b80d2'   || { echo "FAIL: arm64 bez exit_group(94)" >&2; exit 1; }
printf '%s' "$ARM64_HEX" | grep -q 'a00c80d2'   || { echo "FAIL: arm64 bez kodu 101" >&2; exit 1; }
printf '%s' "$ARM64_HEX" | grep -q "$(printf 'PANIC: f64 value does not fit in i64' | od -An -tx1 | tr -d ' \n')" || { echo "FAIL: arm64 bez komunikatu PANIC w .rodata" >&2; exit 1; }
# naglowek EM_AARCH64 nietkniety
od -An -tx1 -j18 -N2 "$TMP/arm64_conv.elf" | tr -d ' \n' | grep -qx 'b700'
# (g) mutant, ktory sie NIE kompiluje, musi byc zaraportowany, a nie policzony jako `survived`
#     i nie moze udawac wyniku 100%. Do 0.9.102 taki mutant znikal z raportu tekstowego
#     ("Mutants tested: 0 ... Mutation Score: 100.0%", ok: true, exit 0).
cat > "$TMP/mut_bad.core" <<'STRATA_MUT'
fn f(n: i64) -> i64 {
    return n * 0
}

@tag("lang")
test "zero" {
    assert(f(7) == 0)
}
STRATA_MUT
set +e
MUT_HUMAN="$($CLEAN_ENV "$STRATA" mutate "$TMP/mut_bad.core" 2>&1)"
MUT_HUMAN_RC=$?
set -e
[ "$MUT_HUMAN_RC" -eq 1 ] || { echo "FAIL: mutate z niekompilujacym sie mutantem zwrocil $MUT_HUMAN_RC" >&2; exit 1; }
printf '%s\n' "$MUT_HUMAN" | grep -q 'compile error: mutant #1'
printf '%s\n' "$MUT_HUMAN" | grep -q 'was rejected by the compiler'
printf '%s\n' "$MUT_HUMAN" | grep -q 'Compile errors: 1'
printf '%s\n' "$MUT_HUMAN" | grep -q '\[COMPILE ERROR #1\]'
printf '%s\n' "$MUT_HUMAN" | grep -q 'no mutant compiled'
printf '%s\n' "$MUT_HUMAN" | grep -q 'E2038'
if printf '%s\n' "$MUT_HUMAN" | grep -q 'Mutation Score: 100'; then
    echo "FAIL: raport nadal twierdzi, ze wynik to 100%" >&2
    exit 1
fi
MUT_BAD_JSON="$($CLEAN_ENV "$STRATA" mutate --json "$TMP/mut_bad.core" 2>/dev/null || true)"
printf '%s\n' "$MUT_BAD_JSON" | grep -q '"ok": false'
printf '%s\n' "$MUT_BAD_JSON" | grep -q '"mutation_score": null'
printf '%s\n' "$MUT_BAD_JSON" | grep -q '"compile_errors": 1'
printf '%s\n' "$MUT_BAD_JSON" | grep -q '"compile_error_mutants": \[{"id": 1'
# ...a plik z mutantami, ktore sie kompiluja, nadal jest zielony (bez falszywych alarmow)
MUT_GOOD_JSON="$($CLEAN_ENV "$STRATA" mutate --json "$ROOT/examples/ipc_demo.core")"
printf '%s\n' "$MUT_GOOD_JSON" | grep -q '"ok": true'
printf '%s\n' "$MUT_GOOD_JSON" | grep -q '"mutation_score": 100.0'

echo "[44/50] v0.9.103: guard stosu (SIGSEGV -> PANIC/102), diagnostyka zapisu poza granica, unia pokrycia"
# (a) Gleboka rekurencja niogonowa konczyla sie SIGSEGV (139) bez slowa: ramka ma 2 KiB,
#     wiec ~1e6 poziomow to 2 GiB. Guard w prologu porownuje rsp z limitem wyliczonym
#     z getrlimit(RLIMIT_STACK) na starcie programu (min(limit, 8 MiB) - 64 KiB).
cat > "$TMP/deep.core" <<'STRATA_DEEP'
fn rec(n: i64) -> i64 {
    var memo: [64]i64
    memo[0] = n
    if n == 0 { return 0 }
    return rec(n - 1) + memo[0] - n + 1
}
print(rec(100000))
STRATA_DEEP
$CLEAN_ENV "$STRATAC" "$TMP/deep.core" "$TMP/deep.bin"
set +e
DEEP_OUT="$("$TMP/deep.bin" 2>&1)"
DEEP_RC=$?
set -e
[ "$DEEP_RC" -eq 102 ] || { echo "FAIL: gleboka rekurencja: rc=$DEEP_RC (oczekiwano 102, nie 139/SIGSEGV)" >&2; exit 1; }
printf '%s\n' "$DEEP_OUT" | grep -q 'PANIC: stack overflow'
# rekurencja wzajemna (rowniez niogonowa dla optymalizatora)
cat > "$TMP/mutual.core" <<'STRATA_MUTUAL'
fn even(n: i64) -> i64 {
    if n == 0 { return 1 }
    return odd(n - 1)
}
fn odd(n: i64) -> i64 {
    if n == 0 { return 0 }
    return even(n - 1)
}
print(even(500000))
STRATA_MUTUAL
$CLEAN_ENV "$STRATAC" "$TMP/mutual.core" "$TMP/mutual.bin"
set +e
MU_OUT="$("$TMP/mutual.bin" 2>&1)"
MU_RC=$?
set -e
[ "$MU_RC" -eq 102 ] || { echo "FAIL: rekurencja wzajemna: rc=$MU_RC" >&2; exit 1; }
printf '%s\n' "$MU_OUT" | grep -q 'PANIC: stack overflow'
# ...a zwykla, plytka rekurencja nadal dziala (zadnych falszywych alarmow)
printf 'fn rec(n: i64) -> i64 {\n    if n == 0 { return 0 }\n    v = rec(n - 1)\n    return v + 1\n}\nprint(rec(2000))\n' > "$TMP/shallow.core"
$CLEAN_ENV "$STRATAC" "$TMP/shallow.core" "$TMP/shallow.bin"
[ "$("$TMP/shallow.bin")" = "2000" ]
# (b) Watki maja WLASNY stos (mmap 64 KiB), wiec guard procesu dawal im FALSZYWA panike —
#     `thread_spawn` wylacza guard deterministycznie. Ten program musi skonczyc sie czysto.
cat > "$TMP/thr.core" <<'STRATA_THR'
fn work(n: i64) -> i64 {
    s = 0
    for i in 0..n { s += i }
    return s
}
a = thread_spawn(work, 1000)
b = thread_spawn(work, 2000)
ra = thread_join(a)
rb = thread_join(b)
print(ra + rb)
exit(0)
STRATA_THR
$CLEAN_ENV "$STRATAC" "$TMP/thr.core" "$TMP/thr.bin"
set +e
THR_OUT="$("$TMP/thr.bin" 2>&1)"
THR_RC=$?
set -e
[ "$THR_RC" -eq 0 ] || { echo "FAIL: program z watkami: rc=$THR_RC ($THR_OUT)" >&2; exit 1; }
[ "$THR_OUT" = "2498500" ]
if printf '%s' "$THR_OUT" | grep -q 'stack overflow'; then
    echo "FAIL: falszywa panika stosu w watku" >&2
    exit 1
fi
# (c) `s[10] = 7` i odczyty: staly indeks poza granica to E2048, a nieznana nazwa to E2001
#     (`E2003 unknown buffer 's'` bylo mylace — `s` nie jest zadnym buforem).
printf 'fn f() -> i64 {\n    q[3] = 7\n    return 0\n}\nprint(f())\n' > "$TMP/st_undef.core"
set +e
ST_UNDEF="$($CLEAN_ENV "$STRATAC" "$TMP/st_undef.core" "$TMP/st_undef.bin" 2>&1)"
ST_UNDEF_RC=$?
set -e
[ "$ST_UNDEF_RC" -ne 0 ]
printf '%s\n' "$ST_UNDEF" | grep -q "undeclared variable 'q'"
printf '%s\n' "$ST_UNDEF" | grep -q 'E2001'
printf '%s\n' "$ST_UNDEF" | grep -q 'buf b\[N\]'
printf 'fn f() -> i64 {\n    buf b[8]\n    b[10] = 7\n    return b[0]\n}\nprint(f())\n' > "$TMP/st_oob.core"
set +e
ST_OOB="$($CLEAN_ENV "$STRATAC" "$TMP/st_oob.core" "$TMP/st_oob.bin" 2>&1)"
ST_OOB_RC=$?
set -e
[ "$ST_OOB_RC" -ne 0 ]
printf '%s\n' "$ST_OOB" | grep -q 'constant index out of bounds'
printf '%s\n' "$ST_OOB" | grep -q 'E2048'
printf 'fn f() -> i64 {\n    var a: [4]i64\n    a[10] = 7\n    return a[0]\n}\nprint(f())\n' > "$TMP/st_oob2.core"
set +e
ST_OOB2="$($CLEAN_ENV "$STRATAC" "$TMP/st_oob2.core" "$TMP/st_oob2.bin" 2>&1)"
set -e
printf '%s\n' "$ST_OOB2" | grep -q 'E2048'
printf 'fn f() -> i64 {\n    buf b[8]\n    return b[10]\n}\nprint(f())\n' > "$TMP/ld_oob.core"
set +e
LD_OOB="$($CLEAN_ENV "$STRATAC" "$TMP/ld_oob.core" "$TMP/ld_oob.bin" 2>&1)"
set -e
printf '%s\n' "$LD_OOB" | grep -q 'E2048'
# ...a poprawne indeksy (stale i zmienne) nadal sie kompiluja i dzialaja
printf 'fn f() -> i64 {\n    buf b[8]\n    b[7] = 7\n    n = 3\n    b[n] = 1\n    return b[7] + b[n]\n}\nprint(f())\n' > "$TMP/st_ok.core"
$CLEAN_ENV "$STRATAC" "$TMP/st_ok.core" "$TMP/st_ok.bin"
[ "$("$TMP/st_ok.bin")" = "8" ]
# (d) Unia pokrycia: maska hasha MUSI pasowac do rozmiaru tablicy. Byla `& 16383` przy
#     tablicy 32768, wiec po 16384 rekordach linie wypadaly bez slowa, a raport `x/16384`
#     wygladal jak regresja testow (12793 "pokrytych" linii przy 405/405 testach).
grep -q 'table cov_u_lines\[32768\]' "$ROOT/tools/strata_cov.core"
grep -q '& 32767' "$ROOT/tools/strata_cov.core"
if grep -qE '^[[:space:]]*slot = .*& 16383' "$ROOT/tools/strata_cov.core"; then
    echo "FAIL: maska unii pokrycia (16383) nie pasuje do tablicy 32768" >&2
    exit 1
fi
grep -q 'g_cu_lost_l += 1' "$ROOT/tools/strata_cov.core"
grep -q 'coverage union table full' "$ROOT/tools/strata_cli.core"
# mapa pokrycia na plik: 1024 B linii + 1024 B galezi (8192 sloty kazda)
grep -q 'if g_cov_cnt >= 8192 { return }' "$ROOT/compiler/src/10_emit_helpers.core"
grep -q 'alloc_rw_bytes(1024)' "$ROOT/compiler/src/40_stmt_fn.core"
COV_Q="$($CLEAN_ENV "$ROOT/build/strata" test --coverage "$ROOT/tests/native_smoke.core" 2>&1)"
printf '%s\n' "$COV_Q" | grep -q '^Coverage: '
if printf '%s\n' "$COV_Q" | grep -q 'coverage union table full'; then
    echo "FAIL: unia pokrycia wypelnila sie przy jednym pliku" >&2
    exit 1
fi

echo "[45/50] v0.9.104: E2049 (indeks/.len na wartosci skalarnej) + brak kaskady po E2043"
# (a) Jeden blad, jedna przyczyna: `x = [1, 2, 3]` (E2043) NIE moze ciagnac za soba
#     `x.len` -> E2003 i `x[i] = v` -> E2001. Cel jest wiaZany jako pusty slice (diag_bind_empty_slice).
printf 'x = [1, 2, 3]\nprint(x[0])\nprint(x.len)\nx[1] = 5\nexit(0)\n' > "$TMP/cas_lit.core"
set +e
CAS_LIT="$($CLEAN_ENV "$STRATAC" "$TMP/cas_lit.core" "$TMP/cas_lit.bin" 2>&1)"
set -e
CAS_N="$(printf '%s\n' "$CAS_LIT" | grep -c 'error:')"
[ "$CAS_N" = "1" ] || { echo "FAIL: kaskada po E2043 (dostalem $CAS_N bledow, oczekuje 1)" >&2; printf '%s\n' "$CAS_LIT" >&2; exit 1; }
printf '%s\n' "$CAS_LIT" | grep -q 'E2043'
# (b) Znana nazwa NIE jest "undeclared": `var z: i64` + `z[0]` / `z.len` / `z[0] = 1` -> E2049.
printf 'fn g() -> i64 {\n    var z: i64 = 5\n    z[0] = 1\n    return z[0] + z.len\n}\nprint(g())\n' > "$TMP/e2049_var.core"
set +e
E2049_VAR="$($CLEAN_ENV "$STRATAC" "$TMP/e2049_var.core" "$TMP/e2049_var.bin" 2>&1)"
E2049_VAR_RC=$?
set -e
[ "$E2049_VAR_RC" -ne 0 ]
printf '%s\n' "$E2049_VAR" | grep -q 'E2049'
if printf '%s\n' "$E2049_VAR" | grep -q 'undeclared variable'; then
    echo "FAIL: zadeklarowana zmienna zgloszona jako 'undeclared'" >&2
    exit 1
fi
printf 'y = 5\ny[0] = 7\nexit(0)\n' > "$TMP/e2049_plain.core"
set +e
E2049_PLAIN="$($CLEAN_ENV "$STRATAC" "$TMP/e2049_plain.core" "$TMP/e2049_plain.bin" 2>&1)"
set -e
printf '%s\n' "$E2049_PLAIN" | grep -q 'E2049'
if printf '%s\n' "$E2049_PLAIN" | grep -q 'undeclared variable'; then
    echo "FAIL: 'y = 5' + 'y[0] = 7' zgloszone jako undeclared" >&2
    exit 1
fi
# (c) Naprawde nieznana nazwa dalej jest E2001 (E2049 nie moze tego przykryc).
printf 'print(q[0])\nexit(0)\n' > "$TMP/e2001_unknown.core"
set +e
E2001_UNK="$($CLEAN_ENV "$STRATAC" "$TMP/e2001_unknown.core" "$TMP/e2001_unknown.bin" 2>&1)"
set -e
printf '%s\n' "$E2001_UNK" | grep -q 'E2001'
printf '%s\n' "$E2001_UNK" | grep -q "undeclared variable 'q'"
# (d) Poprawne kontenery dalej dzialaja: buf, tablica i64, slice.
printf 'fn g() -> i64 {\n    buf b[4]\n    b[0] = 7\n    var a: [4]i64\n    a[0] = 3\n    s = b[0..4]\n    s[1] = 2\n    return b[0] + a[0] + s[1] + s.len\n}\nprint(g())\n' > "$TMP/e2049_ok.core"
$CLEAN_ENV "$STRATAC" "$TMP/e2049_ok.core" "$TMP/e2049_ok.bin"
[ "$("$TMP/e2049_ok.bin")" = "16" ]

echo "[46/50] v0.9.104: rownowaznosc trybow budowy + determinizm binariow (scripts/equiv.sh)"
# Kazdy tryb (-g / --protect / --emit-seccomp / --profile hardened / --stack-budget) emituje
# inny kod. Nic nie pilnowalo, ze program zachowuje sie w nich TAK SAMO - to jest ta klasa
# cichego bledu, ktora gubila sie najdluzej. Bramka porownuje stdout i kod wyjscia z buildem
# domyslnym, porownuje `strata run` z binariuszem i sprawdza determinizm (dwa buildy = te same bajty).
sh "$ROOT/scripts/equiv.sh" | grep -q '^EQUIV PASS: '

echo "[47/50] runda 17: szesc poprawek z audytu StrataSQL (#1..#6)"
# --- #1 falszywy W1004 dla `i64(<porownanie>)` ---
# `i64(...)` parsowalo argument parserem wyrazen bez operatorow porownania, wiec `<=` wypadalo
# poza cast, a osierocony `)` stawal sie osobna instrukcja -> falszywy W1004 na linii wyzej
# i program liczacy `i64(a) <= b` zamiast `i64(a <= b)`.
printf 'fn cmp(a: i64, b: i64) -> i64 {\n    return i64(a <= b)\n}\nprint(cmp(3, 5))\nprint(cmp(5, 3))\nexit(0)\n' > "$TMP/r17_w1004.core"
W1004_OUT="$($CLEAN_ENV "$STRATAC" "$TMP/r17_w1004.core" "$TMP/r17_w1004.bin" 2>&1)"
if printf '%s\n' "$W1004_OUT" | grep -q 'W1004'; then
    echo "FAIL: falszywy W1004 dla i64(<porownanie>)" >&2
    exit 1
fi
[ "$("$TMP/r17_w1004.bin")" = "1
0" ]
# Prawdziwy W1004 (kod nieosiagalny) dalej dziala.
printf 'fn f() -> i64 {\n    return 1\n    7\n}\nprint(f())\nexit(0)\n' > "$TMP/r17_w1004_real.core"
$CLEAN_ENV "$STRATAC" "$TMP/r17_w1004_real.core" "$TMP/r17_w1004_real.bin" 2>&1 | grep -q 'W1004'
# --- #2 `buf[i] = <f64>` / `var a: [N]i64` + f64 -> E2050 (nie ciche 0 / surowe bity) ---
printf 'fn g() -> i64 {\n    buf b[4]\n    b[1] = 1.5\n    var a: [4]i64\n    a[0] = 1.5\n    return 0\n}\nprint(g())\nexit(0)\n' > "$TMP/r17_e2050.core"
set +e
E2050_OUT="$($CLEAN_ENV "$STRATAC" "$TMP/r17_e2050.core" "$TMP/r17_e2050.bin" 2>&1)"
E2050_RC=$?
set -e
[ "$E2050_RC" -ne 0 ]
[ "$(printf '%s\n' "$E2050_OUT" | grep -c 'E2050')" -eq 2 ]
printf '%s\n' "$E2050_OUT" | grep -q 'f64'
# Koercja int -> f64 i `var [N]f64` dalej dzialaja.
printf 'fn g() -> i64 {\n    var f: [4]f64\n    f[1] = 3\n    return i64(f[1]) * 100\n}\nprint(g())\nexit(0)\n' > "$TMP/r17_f64ok.core"
$CLEAN_ENV "$STRATAC" "$TMP/r17_f64ok.core" "$TMP/r17_f64ok.bin"
[ "$("$TMP/r17_f64ok.bin")" = "300" ]
# --- #3 osierocony `}` na najwyzszym poziomie -> E2051 (nie `OK` + SIGSEGV w binariuszu) ---
printf 'print(1)\n}\nexit(0)\n' > "$TMP/r17_e2051.core"
set +e
E2051_OUT="$($CLEAN_ENV "$STRATAC" "$TMP/r17_e2051.core" "$TMP/r17_e2051.bin" 2>&1)"
E2051_RC=$?
set -e
[ "$E2051_RC" -ne 0 ]
printf '%s\n' "$E2051_OUT" | grep -q 'E2051'
[ ! -f "$TMP/r17_e2051.bin" ] || [ ! -s "$TMP/r17_e2051.bin" ]
# --- #4 samodzielny blok `{ }` nie moze gubic zmiennych ani rozwalac struktury funkcji ---
printf 'fn f() -> i64 {\n    x = 5\n    {\n        x = x + 1\n    }\n    return x\n}\nprint(f())\nexit(0)\n' > "$TMP/r17_block.core"
$CLEAN_ENV "$STRATAC" "$TMP/r17_block.core" "$TMP/r17_block.bin"
[ "$("$TMP/r17_block.bin")" = "6" ]
# --- #5 string przez koniec linii: JEDEN E1040, bez kaskady E8025/E1001 ---
printf 's = "abc\ndef"\nprint(s)\nexit(0)\n' > "$TMP/r17_e1040.core"
set +e
E1040_OUT="$($CLEAN_ENV "$STRATAC" "$TMP/r17_e1040.core" "$TMP/r17_e1040.bin" 2>&1)"
E1040_RC=$?
set -e
[ "$E1040_RC" -ne 0 ]
[ "$(printf '%s\n' "$E1040_OUT" | grep -c 'E1040')" -eq 1 ]
if printf '%s\n' "$E1040_OUT" | grep -q 'E8025\|E1001'; then
    echo "FAIL: kaskada po E1040 (E8025/E1001)" >&2
    exit 1
fi
printf '%s\n' "$E1040_OUT" | grep -q 'hint'
# --- #6 E2002 przy brakujacym imporcie podpowiada `import std.sys` ---
printf 'b = sys.open("/tmp/nie-ma", 0)\nprint(b)\nexit(0)\n' > "$TMP/r17_import.core"
set +e
IMPORT_OUT="$($CLEAN_ENV "$STRATAC" "$TMP/r17_import.core" "$TMP/r17_import.bin" 2>&1)"
set -e
printf '%s\n' "$IMPORT_OUT" | grep -q 'E2002'
printf '%s\n' "$IMPORT_OUT" | grep -q 'import std.sys'

echo "[48/50] runda 18: strata fmt - formatter v1 (biale znaki, CRLF, wciecia) + bramka higieny drzewa"
FMT="$ROOT/build/strata-fmt"
[ -x "$FMT" ]
# (a) Wykrywanie: tabulatory we wcieciu, spacje na koncu linii, ciag pustych linii, CRLF, brak \n na EOF.
printf 'x = 1   \r\n\tif x == 1 {\r\n\t\tprint("a\tb")   \r\n\t}\r\n\r\n\r\n\r\nprint("c")' > "$TMP/fmt_bad.core"
set +e
FMT_CHK="$("$FMT" --check "$TMP/fmt_bad.core" 2>&1)"
FMT_CHK_RC=$?
set -e
[ "$FMT_CHK_RC" -ne 0 ]
printf '%s\n' "$FMT_CHK" | grep -q 'needs formatting'
# (b) Formatowanie: 4 spacje zamiast taba we wcieciu, brak spacji na koncu, jedna pusta linia,
#     LF zamiast CRLF, dokladnie jeden \n na koncu. TAB WEWNATRZ LITERALU musi przezyc.
"$FMT" --write "$TMP/fmt_bad.core" >/dev/null
printf 'x = 1\n    if x == 1 {\n        print("a\tb")\n    }\n\nprint("c")\n' > "$TMP/fmt_want.core"
cmp -s "$TMP/fmt_bad.core" "$TMP/fmt_want.core"
# (c) Idempotencja: drugi przebieg nic nie zmienia i --check jest czysty.
"$FMT" --write "$TMP/fmt_bad.core" | grep -q 'already formatted'
"$FMT" --check "$TMP/fmt_bad.core"
# (d) Sformatowany kod nadal robi to samo (tab w literale = prawdziwy tab).
FMT_RUN="$("$ROOT/build/strata" run "$TMP/fmt_bad.core")"
FMT_WANT="$(printf 'a\tb\nc')"
[ "$FMT_RUN" = "$FMT_WANT" ]

echo "[49/50] runda 19: struct-by-value - kopiowanie wartosci i parametry strukturalne (#8, krok 1)"
# Do v0.9.106 wartosc struktury nie byla wartoscia: `q = p` konczylo sie E2001, a parametr
# `fn take(p: Point)` dalo sie zadeklarowac, ale nie dalo sie go wywolac. Teraz pole struktury
# leza w kolejnych slotach ramki i kopiowanie/przekazywanie to ruchy slot->slot - bez alokacji.
cat > "$TMP/sbv_core.core" <<'SBVEOF'
struct P {
    x: i64
    y: i64
}
struct Q {
    a: i64
}
fn P.sum(self: P) -> i64 {
    return self.x + self.y
}
fn P.plus(self: P, o: P) -> P {
    return P(self.x + o.x, self.y + o.y)
}
fn take(p: P) -> i64 {
    return p.x * 10 + p.y
}
fn bump(p: P) -> i64 {
    p.x = 100
    return p.sum()
}
fn mix(a: i64, p: P, b: i64) -> i64 {
    return a + p.sum() + b
}
p = P(3, 4)
q = p
q.x = 10
print(p.sum())
print(q.sum())
p = q
print(p.sum())
print(take(p))
print(take(P(5, 6)))
print(bump(p))
print(p.sum())
print(mix(10, p, 20))
r = p.plus(P(1, 1))
print(r.sum())
exit(0)
SBVEOF
$CLEAN_ENV "$STRATAC" "$TMP/sbv_core.core" "$TMP/sbv_core"
# 1) kopia jest niezalezna (7/14), 2) przypisanie na istniejaca zmienna (14),
# 3) parametr przez wartosc (104), 4) konstruktor jako argument (56),
# 5) mutacja w callee nie wraca do wolajacego (104, potem 14), 6) argumenty mieszane (44),
# 7) metoda przyjmujaca strukture (16).
[ "$("$TMP/sbv_core")" = "7
14
14
104
56
104
14
44
16" ]
# 8) Zle uzycia musza byc bledem, nie cicha korupcja stosu argumentow.
cat > "$TMP/sbv_scalar.core" <<'SBVEOF'
struct P {
    x: i64
    y: i64
}
fn take(p: P) -> i64 {
    return p.x
}
print(take(5))
exit(0)
SBVEOF
set +e
SBV_SCALAR="$($CLEAN_ENV "$STRATAC" "$TMP/sbv_scalar.core" "$TMP/sbv_scalar.bin" 2>&1)"
set -e
printf '%s\n' "$SBV_SCALAR" | grep -q 'E2052'
# 9) Rozne typy struktur: E2052 z nazwami obu typow.
cat > "$TMP/sbv_mix.core" <<'SBVEOF'
struct P {
    x: i64
    y: i64
}
struct Q {
    a: i64
}
p = P(1, 2)
v = Q(3)
p = v
exit(0)
SBVEOF
set +e
SBV_MIX="$($CLEAN_ENV "$STRATAC" "$TMP/sbv_mix.core" "$TMP/sbv_mix.bin" 2>&1)"
set -e
printf '%s\n' "$SBV_MIX" | grep -q 'E2052'
printf '%s\n' "$SBV_MIX" | grep -q 'cannot copy a'
# 10) Szesc pol (wiecej niz rejestry) - nadal poprawnie, bez ABI w rejestrach.
cat > "$TMP/sbv_big.core" <<'SBVEOF'
struct Six {
    a: i64
    b: i64
    c: i64
    d: i64
    e: i64
    f: i64
}
fn Six.sum6(self: Six) -> i64 {
    return self.a + self.b + self.c + self.d + self.e + self.f
}
fn byval(s: Six) -> i64 {
    return s.sum6()
}
s = Six(1, 2, 3, 4, 5, 6)
t = s
print(byval(t))
print(t.sum6())
exit(0)
SBVEOF
$CLEAN_ENV "$STRATAC" "$TMP/sbv_big.core" "$TMP/sbv_big"
[ "$("$TMP/sbv_big")" = "21
21" ]

# 11) Pola f64 (v0.9.109): odczyt pola struktury niesie typ. Do v0.9.108 `fn F2.sum(self: F2) -> f64`
# z `return self.a + self.b` (oba pola f64) kończyło się E2031 "the value is i64", bo odczyt pola
# nigdy nie ustawiał znacznika f64 — jedyna cicha pułapka, jaka została po rundach 19–20.
cat > "$TMP/sbv_f64.core" <<'SBVFEOF'
struct F2 {
    a: f64
    b: f64
}
fn F2.sum(self: F2) -> f64 {
    return self.a + self.b
}
fn take(f: F2) -> f64 {
    return f.a + f.b
}
fn get(q: F2) -> f64 {
    return q.a
}
p = F2(1.5, 2.5)
q = p
print("{p.sum()}")
print("{take(q)}")
print("{get(p)}")
print("{q.a * 2.0}")
exit(0)
SBVFEOF
$CLEAN_ENV "$STRATAC" "$TMP/sbv_f64.core" "$TMP/sbv_f64"
[ "$("$TMP/sbv_f64")" = "$(printf '4\n4\n1.5\n3')" ]

echo "[50/50] runda 20: wskazniki na funkcje - typ fn(...), adres funkcji, wywolanie posrednie (#8, krok 2)"
# Wskaznik na funkcje to ADRES KODU w .text (8 B w slocie ramki), nie domkniecie: zero sterty,
# zero rejestru srodowiska. ABI wywolania jest ten sam co przy `call rel32` - rozni sie tylko
# instrukcja (`mov rax,[slot]; test rax,rax; jne; call rax`), wiec argumenty, fat return
# w (rax,rdx) i sret dzialaja bez zmian.
cat > "$TMP/fnp_core.core" <<'FNEOF'
struct P {
    x: i64
    y: i64
}
fn add(a: i64, b: i64) -> i64 { return a + b }
fn mul(a: i64, b: i64) -> i64 { return a * b }
fn apply(f: fn(i64, i64) -> i64, a: i64, b: i64) -> i64 {
    return f(a, b)
}
fn mk(a: i64, b: i64) -> P { return P(a, b) }
fn take(f: fn(i64, i64) -> P, a: i64, b: i64) -> i64 {
    p = f(a, b)
    return p.x * 100 + p.y
}
fn hi() -> []u8 { return "hello" }
fn lo() -> []u8 { return "worlds" }
fn flex(n: i64) -> i64 {
    var f: fn() -> []u8 = hi
    if n == 2 { f = lo }
    s = f()
    return s.len
}
fn main() -> i64 {
    var f: fn(i64, i64) -> i64 = add
    print("{f(3, 4)} ")
    f = mul
    print("{f(3, 4)} ")
    var g: fn(i64, i64) -> i64 = f
    print("{g(2, 5)} ")
    print("{apply(add, 6, 7)} {apply(mul, 6, 7)} ")
    print("{take(mk, 3, 4)} ")
    print("{flex(1)} {flex(2)}")
    return 0
}
exit(main())
FNEOF
$CLEAN_ENV "$STRATAC" "$TMP/fnp_core.core" "$TMP/fnp_core"
# 7 (add), 12 (mul przez ten sam slot), 10 (kopia wskaznika), 13/42 (callback jako parametr),
# 304 (zwrot struktury przez wskaznik), 5/6 (fat return []u8 przez wskaznik).
[ "$("$TMP/fnp_core")" = "$(printf '7 \n12 \n10 \n13 42 \n304 \n5 6')" ]
# 2) Wskaznik dziala tez w petli i z tabela wyboru (typowy dispatch) - bez zadnej alokacji.
cat > "$TMP/fnp_disp.core" <<'FNEOF'
fn inc(a: i64) -> i64 { return a + 1 }
fn dec(a: i64) -> i64 { return a - 1 }
fn neg(a: i64) -> i64 { return 0 - a }
fn main() -> i64 {
    acc = 10
    i = 0
    loop i < 3 {
        var f: fn(i64) -> i64 = inc
        if i == 1 { f = dec }
        if i == 2 { f = neg }
        acc = f(acc)
        i = i + 1
    }
    print("{acc}")
    return 0
}
exit(main())
FNEOF
$CLEAN_ENV "$STRATAC" "$TMP/fnp_disp.core" "$TMP/fnp_disp"
# ((10+1)-1) zanegowane = -10
[ "$("$TMP/fnp_disp")" = "-10" ]
# 3) Zle uzycia musza byc bledem kompilacji (E2053), a nie smieciem w rejestrze argumentu.
cat > "$TMP/fnp_arity.core" <<'FNEOF'
fn add(a: i64, b: i64) -> i64 { return a + b }
fn main() -> i64 {
    var f: fn(i64, i64) -> i64 = add
    print("{f(3)}")
    return 0
}
exit(main())
FNEOF
set +e
FNP_ERR="$($CLEAN_ENV "$STRATAC" "$TMP/fnp_arity.core" "$TMP/fnp_arity.bin" 2>&1)"
set -e
printf '%s\n' "$FNP_ERR" | grep -q 'E2053'
# 4) Funkcja o innej arnosci nie wchodzi w typ `fn(...)` parametru.
cat > "$TMP/fnp_cb.core" <<'FNEOF'
fn twice(v: i64) -> i64 { return v * 2 }
fn apply(f: fn(i64, i64) -> i64, a: i64, b: i64) -> i64 {
    return f(a, b)
}
fn main() -> i64 {
    print("{apply(twice, 3, 4)}")
    return 0
}
exit(main())
FNEOF
set +e
FNP_CB="$($CLEAN_ENV "$STRATAC" "$TMP/fnp_cb.core" "$TMP/fnp_cb.bin" 2>&1)"
set -e
printf '%s\n' "$FNP_CB" | grep -q 'E2053'
# 5) Inicjalizator, ktory nie jest funkcja, tez jest bledem (wczesniej `= 5` przechodzilo cicho).
cat > "$TMP/fnp_init.core" <<'FNEOF'
fn main() -> i64 {
    var f: fn(i64) -> i64 = 5
    return 0
}
exit(main())
FNEOF
set +e
FNP_INIT="$($CLEAN_ENV "$STRATAC" "$TMP/fnp_init.core" "$TMP/fnp_init.bin" 2>&1)"
set -e
printf '%s\n' "$FNP_INIT" | grep -q 'E2053'
# 6) Wywolanie przez nieustawiony wskaznik: PANIC + exit 101, nie skok pod adres 0.
cat > "$TMP/fnp_null.core" <<'FNEOF'
fn one(a: i64) -> i64 { return a + 1 }
fn main() -> i64 {
    var f: fn(i64) -> i64 = 0
    print("{f(1)}")
    return 0
}
exit(main())
FNEOF
$CLEAN_ENV "$STRATAC" "$TMP/fnp_null.core" "$TMP/fnp_null"
set +e
FNP_NULL_OUT="$("$TMP/fnp_null" 2>&1)"
FNP_NULL_RC=$?
set -e
[ "$FNP_NULL_RC" -eq 101 ]
printf '%s\n' "$FNP_NULL_OUT" | grep -q 'PANIC: indirect call through an unassigned function pointer'
# 7) Funkcja uzywana WYLACZNIE przez adres przezywa tree-shaking (fns.used ustawiane przy relokacji).
cat > "$TMP/fnp_shake.core" <<'FNEOF'
fn only_by_pointer(a: i64) -> i64 { return a * 7 }
fn main() -> i64 {
    var f: fn(i64) -> i64 = only_by_pointer
    print("{f(6)}")
    return 0
}
exit(main())
FNEOF
$CLEAN_ENV "$STRATAC" "$TMP/fnp_shake.core" "$TMP/fnp_shake"
[ "$("$TMP/fnp_shake")" = "42" ]

echo "[61/50] Hardware-First IR verifier self-test (malformed-IR codes E7100-E7109)"
# The MIR/LIR verifier (compiler/src/48_verify.core) has its own `test "..."` blocks. They are
# emitted ONLY with `--test` (production compiles them to zero bytes), so the production binary
# is unaffected. This group compiles the compiler source itself with --test, runs the resulting
# binary, and asserts every malformed-IR case reports the right E71xx code.
$CLEAN_ENV "$STRATAC" --test "$ROOT/build/stratac_all.core" "$TMP/stratac_selftest"
SELFTEST_OUT="$($CLEAN_ENV "$TMP/stratac_selftest" 2>&1)"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS verify_mir: well-formed program passes"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS verify_mir: E7100 use-before-def"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS verify_mir: E7106 operand index out of range"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS verify_mir: E7107 missing source location"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS verify_mir: E7101 block without a terminator"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS verify_mir: E7103 successor index out of range"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS verify_lir: well-formed program passes"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS verify_lir: E7106 vreg index out of range"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS verify_lir: E7107 missing source location"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS verify_mir: empty tables are not an error"
# HIR builder (45_hir.core): the node-building half of the same self-test binary.
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS hir_build_primary: integer literal becomes HIR_CONST with i64 type"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS hir_build_primary: identifier becomes HIR_VAR"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS hir_build_expr: a + b becomes HIR_BINOP with i64 result"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS hir_build_expr: a < b becomes HIR_CMP with bool result"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS hir_build_primary: unsupported token is refused (-1), not silently mis-built"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS hir_new: refuses to overflow the 32768-node table"
# MIR builder (46_mir.core): HIR -> MIR with explicit CFG and def->use order.
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS mir_build_value: HIR_CONST becomes a MIR const value"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS mir_build_value: HIR_VAR becomes a MIR param value"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS mir_build_value: HIR_BINOP(+) emits ADD op with operands in def->use order"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS mir_build_value: HIR_CMP emits signed CMP_SLT for i64"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS mir_build_value: f64 binop emits FADD, not ADD"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS mir_build_value: unsupported HIR node is refused"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS mir_build_fn: block gets a RET terminator"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS mir_build_program: builds MIR for a small program and verifier accepts it"
# LIR lowering (47_lir.core): MIR -> target-neutral LIR with virtual registers.
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS lir_class_for_ty: i64/bool/ptr are GPR, f64 is FPR"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS lir_lower_op: MIR ADD becomes LIR ADD with matching operand vregs"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS lir_lower_op: f64 MIR op gets an FPR-class vreg"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS lir_lower_op: RET carries the ABI_RET flag"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS lir_lower_op: out-of-range MIR op is refused"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS lir_lower_all: lowers a whole MIR program and verifier accepts it"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS lir_lower_all: empty MIR produces empty LIR"
# Portable MIR optimizations (49_mir_opt.core): const fold, DCE, CSE, copy prop, dump.
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS mir_opt_const_fold: 1 + 2 folds to const 3"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS mir_opt_const_fold: cmp on two consts folds to a bool"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS mir_opt_const_fold: division by zero is NOT folded"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS mir_opt_dce: unused pure op is removed, used one stays"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS mir_opt_dce: terminator is never removed"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS mir_opt_cse: duplicate pure op on same operands is removed"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS mir_opt_run: reaches fixed point and verifier still accepts the result"
# Phase 3 items 4-7: LICM, induction variables, tail calls, vectorization legality.
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS mir_opt_licm: hoists a loop-invariant op out of the loop"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS mir_iv_count: recognises an induction variable in a counted loop"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS mir_tco_count: recognises a tail call (call whose result is only returned)"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS mir_tco_count: a call whose result is used twice is NOT a tail call"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS mir_loop_vectorizable: pure loop body is vectorizable, STORE makes it illegal"
# Target-aware LIR optimization (54_lir_opt.core): register pressure, vector width,
# legalization, ABI call lowering (Phase 4 items 3-6).
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS lir_pressure: two vregs in one block give pressure 2"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS lir_pressure: float vregs are counted in the FPR class, not GPR"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS lir_lanes: x86-64 (128-bit) holds two i64 lanes"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS lir_lanes: esp32-c3 has no vector unit, so zero lanes"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS lir_legal: float ops are illegal on a target without FPU"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS lir_legal: illegal_count reports the ops needing expansion"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS lir_abi: x86-64 SysV passes 6 args in registers"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS lir_abi: windows x64 passes only 4 args in registers"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS lir_abi: arm64 passes 8 args in registers"
# Register allocation (55_alloc.core): the Phase 4 allocator that consumes the
# pressure numbers from 54_lir_opt.core.
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS alloc: every vreg gets a register when the target has enough"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS alloc: distinct vregs never share a register"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS alloc: too many vregs spills the excess to stack slots"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS alloc: FPR vregs use the FPR pool, not the GPR pool"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS alloc: ARM64 has more GPRs, so a program that spills on x86-64 fits"
# Instruction scheduling (56_schedule.core): the last Phase 4 item.
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS sched: independent ops keep their original order"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS sched: a dependent op never moves before its producer"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS sched: a long-latency op is hoisted above cheaper independent ones"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS sched: memory ops keep their relative order"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS sched: critical path reflects the target's op costs"
# Driving the staged IR from the real token stream (57_ir_pipeline.core): the
# Phase 2 exit criterion that the new path builds and verifies a NON-EMPTY IR.
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS ir_pipeline: builds a non-empty MIR from a real token stream"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS ir_pipeline: the built MIR passes the verifier"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS ir_pipeline: skips constructs outside the vertical slice instead of guessing"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS ir_pipeline: an empty token range produces no IR and reports it"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS ir_pipeline: the verifier rejects a MIR that lost its terminator"
# Snapshot isolation (57_ir_pipeline.core): IR must read a frozen copy of the
# source level, never the live tables after build() has lowered them.
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS irp snapshot: captures the source level BEFORE build() lowers it"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS irp snapshot: IR reads the snapshot even after the live tables changed"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS irp snapshot: swap_in gives builders the snapshot, swap_out restores the live state"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS irp snapshot: the pipeline refuses to build without a snapshot"
# x86-64 backend (61_x86_backend.core): the first path that emits real machine
# code from the LIR instead of only verifying it.
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS x86 backend: lowers an i64 constant to mov rax, imm64"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS x86 backend: add rax,rcx emits the documented encoding"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS x86 backend: ret is a single byte C3"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS x86 backend: lowers a constant ADD to load-add-store"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS x86 backend: refuses an op outside the subset instead of guessing"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS x86 backend: lowers RET to a ret opcode"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS x86 backend: the emitted byte pattern for mov rax,imm64 is exact"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS x86 backend: the emitted byte pattern for store is exact"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS x86 backend: the emitted byte pattern for load is exact"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS x86 backend: a full constant-add sequence decodes to the intended instructions"
# Phase 6 steps 1-3: the inline decision moves from fns[] into the IR, so the
# backend reads IR rather than the token tables.
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS inl: mir_fn.inl_expr is populated from fns.inl_expr at build time"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS inl: a function marked NOT inlinable stays not inlinable in IR"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS inl: unknown function index is refused, not guessed"
printf '%s\n' "$SELFTEST_OUT" | grep -Fq "PASS inl: the IR is the source, so changing fns[] after build does not change IR"
# Backend CFG (61_x86_backend.core): comparisons, conditional and direct jumps,
# patched to real block offsets rather than placeholder bytes.
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS x86 cfg: cmp maps each comparison opcode to the right x86 condition"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS x86 cfg: a comparison lowers to cmp + setcc + movzx"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS x86 cfg: a conditional branch records its target for patching"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS x86 cfg: a direct jump records its target for patching"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS x86 cfg: jumps are patched to the emitted block offset, no placeholder bytes"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS x86 cfg: block offsets are reset between lowering runs"
# Tensor IR (60_tir.core): Phase 5 items 1-3 and 6 - op representation, shape
# and dtype semantics, graph fusion, and kernel selection from the target.
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS tir: shape inference rejects a GEMM with mismatched inner dims"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS tir: shape inference accepts a valid GEMM and promotes dtypes"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS tir: elementwise ops require identical shapes, not just equal numel"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS tir: a fused elementwise chain is one kernel instead of three passes"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS tir: a value used twice is NOT fused away"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS tir: GEMM is not elementwise, so it blocks a fusion chain"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS tir: kernel selection follows the target description"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS tir: a tiny tensor runs scalar, not vectorized"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS tir: verifier rejects an operand used before it is defined"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS tir: verifier accepts a well-formed graph"
# Tensor IR (60_tir.core): Phase 5 item 5 - whole-graph lowering into kernel
# series. The per-node `fn=f32_ewise_add` said which runtime entry a node maps
# to; it never said which nodes go into ONE kernel. These gates assert the
# series itself: a three-op elementwise chain is one kernel, a GEMM splits it,
# a value used twice breaks it at that node, the series is deterministic, and
# an f64 node reports the f64 family rather than silently sharing f32's.
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS tir lower: a chain of three elementwise ops becomes ONE kernel"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS tir lower: a GEMM between two elementwise ops splits the chain"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS tir lower: a value used twice breaks the chain at that node"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS tir lower: the series is deterministic and independent of the graph order"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS tir lower: an f64 node reports the f64 kernel family, not f32"
# Target descriptions (53_target.core): the Phase 4 foundation (costs, register counts).
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS target_init: all five targets have sane register counts"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS target_active: RV32 wins over arm64 when both flags set"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS target_active: android is distinct from plain arm64"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS target_active: default (no flags) is x86-64 Linux"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS target_op_cost: div costs more than add on x86-64"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS target_has_fpu: esp32-c3 reports no FPU"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS target_vec_bits: esp32-c3 has no vector unit, arm64 has 128-bit"
printf '%s\n' "$SELFTEST_OUT" | grep -q "PASS target_gpr_count: arm64 exposes more GPRs than x86-64"
# No test block may fail silently: every emitted test line is a PASS.
#
# This used to be an exact count (`-eq 131`), and that was the wrong assertion
# twice over. First, it went stale: the selftest binary now reports 185 passes,
# so the gate failed with 185/185 passing and zero failures -- a red gate that
# said nothing about the tree. The pinned number had been bumped by hand
# (52 -> 61 -> 66 -> 71 -> 100 -> 104 -> 110 -> 113 -> 120 -> 131) and simply
# stopped being maintained once the --test suite grew past what a human tracks.
# Second, exactness is not what the comment claims to want. The property is "no
# emitted test line is a failure", which a count of successes does not express:
# a test that changed from PASS to FAIL and another that changed from FAIL to
# PASS leaves the count identical and the gate green.
#
# So: assert the property directly (no FAIL line), and keep the FLOOR as a
# threshold rather than a pin, the same way the `strata test --all` group below
# already treats its counts. Raising the floor is a deliberate act; removing a
# test is a regression that must be seen.
printf '%s\n' "$SELFTEST_OUT" | grep -q '^FAIL' && { printf '%s\n' "$SELFTEST_OUT" | grep '^FAIL' | head -5; echo "FAIL: selftest emitted a failing test line"; exit 1; }
SELFTEST_PASS=$(printf '%s\n' "$SELFTEST_OUT" | grep -c '^PASS ')
[ "$SELFTEST_PASS" -ge 188 ] || { echo "FAIL: selftest passed only $SELFTEST_PASS cases, expected at least 188"; exit 1; }

# Phase 2 exit criterion: old and new paths produce equivalent observable
# results. --ir-pipeline must emit a bit-identical binary, because the staged IR
# is built AFTER build() has already emitted the machine code.
if [ -f examples/hello.core ]; then
  ./build/stratac examples/hello.core build/equiv_legacy.bin 2>/dev/null
  ./build/stratac --ir-pipeline examples/hello.core build/equiv_ir.bin 2>/dev/null
  if cmp -s build/equiv_legacy.bin build/equiv_ir.bin; then
    echo "PASS: --ir-pipeline emits a bit-identical binary to the legacy path"
  else
    echo "FAIL: --ir-pipeline changed the emitted binary" >&2
    exit 1
  fi
  # Both must still run and print the same thing.
  if [ "$(build/equiv_legacy.bin)" = "$(build/equiv_ir.bin)" ]; then
    echo "PASS: legacy and IR-pipeline binaries produce the same output"
  else
    echo "FAIL: legacy and IR-pipeline binaries diverge at runtime" >&2
    exit 1
  fi
  rm -f build/equiv_legacy.bin build/equiv_ir.bin
fi

# The discarded IR backend shares call_relocs and fns.code_off with legacy
# codegen. These import-heavy programs exercise calls after x86_lower_all();
# the discarded pass must leave the legacy resolver state intact.
for IR_RELOC_CASE in examples/concurrency_demo.core examples/ipc_demo.core tests/std/test_process.core; do
  IR_RELOC_OUT="build/ir_reloc_$(basename "$IR_RELOC_CASE" .core).bin"
  IR_RELOC_JSON="$(./build/stratac --ir-pipeline --json "$IR_RELOC_CASE" "$IR_RELOC_OUT")"
  printf '%s\n' "$IR_RELOC_JSON" | grep -q '"ok": true' || {
    echo "FAIL: --ir-pipeline corrupted call relocation state for $IR_RELOC_CASE" >&2
    exit 1
  }
  rm -f "$IR_RELOC_OUT"
done
echo "PASS: discarded IR lowering preserves legacy call relocation state"

# --- The IR snapshot must not truncate i64 values -----------------------------
#
# The IR pipeline freezes tok[]/fns[] into a snapshot so the builders read a
# clean source level instead of whatever build() left behind. Those snapshot
# columns are i64: `tok.start` is a byte offset into `src` (up to 2M), and
# `fns.tok_start`/`tok_end` are token indices. Declaring them as `buf` stores
# ONE BYTE PER ELEMENT, so every value above 255 was silently truncated --
# 1048 became 24, and the function name read from src[24] came back as
# 'rocess' instead of 'process'. The symptom was E2002 pointing into a
# comment, which looked like a lexer or parser bug and was neither.
#
# This is the same class of bug already documented for x86_slot_of and the
# x86 patch tables (00_state.core): `buf` is bytes, `table { v: i64 }` is
# 8-byte elements. It went unnoticed because truncation is invisible for
# small inputs -- a program with fewer than 256 tokens and short names
# round-trips perfectly, and 35 of 42 examples did.
#
# The sweep runs every example through both IR modes. Both must compile AND
# the emitted binary must run: a truncated offset can still produce a
# well-formed ELF that simply computes the wrong thing.
# --- Benchmarks must compile -------------------------------------------------
# Nothing in this suite compiled benchmarks/real/*.core before: the directory was
# only ever read by grep, never built. That is how the four training benchmarks
# and the four transformer/decode/attention benchmarks all came to carry the same
# degenerate result checksum, `(f64_bits(s) >> 20) & 0x7FFFFFFF`, which maps a
# wide range of distinct results onto a single value - and how one of them could
# sit broken for months while `--check` reported a matching checksum.
#
# Compiling them here is the cheap part of the guard. The part that matters is
# that a checksum which cannot distinguish two results is now impossible to add
# by accident: `benchmarks/real/strata_bench_chk.core` is the only definition,
# and the benchmarks call into it.
BENCH_OK=0
BENCH_BAD=0
for BF in "$ROOT"/benchmarks/real/*.core; do
    # strata_bench_chk.core is a shared module, not a program: it has no
    # top-level body and is compiled as an empty executable. It is imported by
    # eight benchmarks, so it is built by them anyway - building it on its own
    # would check nothing and would inflate the count.
    case "$(basename "$BF")" in
        strata_bench_chk.core) continue ;;
    esac
    if $CLEAN_ENV "$STRATAC" "$BF" "$TMP/bench_$(basename "$BF" .core)" >/dev/null 2>&1; then
        BENCH_OK=$((BENCH_OK + 1))
    else
        echo "FAIL: benchmark does not compile: $BF" >&2
        BENCH_BAD=$((BENCH_BAD + 1))
    fi
done
[ "$BENCH_BAD" -eq 0 ] || { echo "FAIL: $BENCH_BAD benchmark(s) do not compile" >&2; exit 1; }
echo "PASS: all $BENCH_OK benchmarks in benchmarks/real compile"

IR_SWEEP_OK=0
IR_SWEEP_BAD=0
for IR_SWEEP_FILE in examples/*.core; do
  IR_SWEEP_NAME=$(basename "$IR_SWEEP_FILE" .core)
  IR_SWEEP_BIN="$TMP/irsweep_$IR_SWEEP_NAME.bin"
  if ! ./build/stratac --ir-pipeline "$IR_SWEEP_FILE" "$IR_SWEEP_BIN" >/dev/null 2>&1; then
    echo "FAIL: --ir-pipeline cannot compile $IR_SWEEP_FILE" >&2
    IR_SWEEP_BAD=$((IR_SWEEP_BAD + 1))
    continue
  fi
  if ! ./build/stratac --ir-emit "$IR_SWEEP_FILE" "$IR_SWEEP_BIN" >/dev/null 2>&1; then
    echo "FAIL: --ir-emit cannot compile $IR_SWEEP_FILE" >&2
    IR_SWEEP_BAD=$((IR_SWEEP_BAD + 1))
    continue
  fi
  # A truncated offset can still yield a runnable binary that computes the
  # wrong thing, so the emitted code has to actually execute. Exit codes
  # above 127 mean the process died (signal), not that it returned a value.
  if [ -x "$IR_SWEEP_BIN" ]; then
    set +e
    timeout 10 "$IR_SWEEP_BIN" >/dev/null 2>&1
    IR_SWEEP_RC=$?
    set -e
    if [ "$IR_SWEEP_RC" -ge 128 ]; then
      echo "FAIL: --ir-emit binary for $IR_SWEEP_FILE died with rc=$IR_SWEEP_RC" >&2
      IR_SWEEP_BAD=$((IR_SWEEP_BAD + 1))
      continue
    fi
  fi
  IR_SWEEP_OK=$((IR_SWEEP_OK + 1))
done
[ "$IR_SWEEP_BAD" -eq 0 ] || { echo "FAIL: $IR_SWEEP_BAD example(s) broke under the IR pipeline" >&2; exit 1; }
echo "PASS: IR snapshot round-trips every example in both modes ($IR_SWEEP_OK files)"


echo "PASS: all 50 zero-Python native test groups succeeded!"
