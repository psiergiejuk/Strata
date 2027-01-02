#!/bin/sh
# Differential execution of the legacy and staged-IR backends.
#
# The question this answers is not "does the IR pipeline run" (check_ir_sweep
# answers that) but "does the code it produces DO THE SAME THING". The two
# differ by more than the byte stream: an ELF that assembles and exits 0 can
# still compute the wrong answer.
#
#   legacy   : stratac FILE OUT          -> OUT is the production artifact
#   ir-emit  : stratac --ir-emit FILE OUT-> OUT comes from 61_x86_backend.core
#
# Compares stdout and the exit status. Exit status is compared first because it
# is the part that survives when stdout is empty.
#
# Exit 0 = every case agrees. Non-zero = a case diverged, with the two outputs
# printed so the difference is visible without re-running anything.

set -u

STRATAC=${STRATAC:-./build/stratac}
TMP=${TMPDIR:-/tmp}/ir_diff.$$
mkdir -p "$TMP"
trap 'rm -rf "$TMP"' EXIT INT TERM

if [ ! -x "$STRATAC" ]; then
    echo "ir_diff_exec: missing $STRATAC — run 'make bootstrap' first" >&2
    exit 1
fi

pass=0
fail=0
skip=0
gap=0

# run_case NAME SOURCE
#   SOURCE is a here-document body. The case passes when both paths produce the
#   same stdout AND the same exit status.
run_case() {
    name=$1
    cat > "$TMP/in.core"

    # Legacy path.
    if ! "$STRATAC" "$TMP/in.core" "$TMP/legacy.bin" >"$TMP/l.log" 2>&1; then
        # A program the production compiler rejects is not an IR defect. Report
        # it as skipped rather than as a pass, so a fixture that stopped
        # compiling is visible instead of silently counting as success.
        skip=$((skip + 1))
        echo "SKIP $name (production compiler rejects it: $(head -1 "$TMP/l.log"))"
        return
    fi
    chmod +x "$TMP/legacy.bin" 2>/dev/null
    timeout 30 "$TMP/legacy.bin" >"$TMP/l.out" 2>"$TMP/l.err"
    lexit=$?

    # Staged-IR path with the backend actually emitting.
    if ! "$STRATAC" --ir-emit "$TMP/in.core" "$TMP/ir.bin" >"$TMP/i.log" 2>&1; then
        fail=$((fail + 1))
        echo "FAIL $name (IR path failed to compile)"
        head -3 "$TMP/i.log" | sed 's/^/       /'
        return
    fi
    chmod +x "$TMP/ir.bin" 2>/dev/null
    timeout 30 "$TMP/ir.bin" >"$TMP/i.out" 2>"$TMP/i.err"
    iexit=$?

    if [ "$lexit" != "$iexit" ]; then
        fail=$((fail + 1))
        echo "FAIL $name (exit: legacy=$lexit ir=$iexit)"
        return
    fi
    if ! cmp -s "$TMP/l.out" "$TMP/i.out"; then
        fail=$((fail + 1))
        echo "FAIL $name (stdout differs)"
        echo "       legacy: $(head -1 "$TMP/l.out")"
        echo "       ir    : $(head -1 "$TMP/i.out")"
        return
    fi
    pass=$((pass + 1))
    echo "PASS $name (exit=$lexit)"
}

# run_case_gap NAME SOURCE REASON
#   Like run_case, but a divergence is reported as GAP instead of FAIL: the
#   case still runs and still prints both outputs, so the gap is visible in
#   every run, but it does not mask a regression in a construct that is
#   supposed to work.
#
#   A gap is not a pass. It is a known hole with a name, and the reason string
#   is the thing to fix. When the reason stops being true, move the case back
#   to run_case so it becomes a real gate.
run_case_gap() {
    name=$1
    reason=$2
    cat > "$TMP/in.core"

    if ! "$STRATAC" "$TMP/in.core" "$TMP/legacy.bin" >"$TMP/l.log" 2>&1; then
        skip=$((skip + 1))
        echo "SKIP $name (production compiler rejects it: $(head -1 "$TMP/l.log"))"
        return
    fi
    chmod +x "$TMP/legacy.bin" 2>/dev/null
    timeout 30 "$TMP/legacy.bin" >"$TMP/l.out" 2>"$TMP/l.err"
    lexit=$?

    if ! "$STRATAC" --ir-emit "$TMP/in.core" "$TMP/ir.bin" >"$TMP/i.log" 2>&1; then
        gap=$((gap + 1))
        echo "GAP  $name ($reason: IR failed to compile)"
        return
    fi
    chmod +x "$TMP/ir.bin" 2>/dev/null
    timeout 30 "$TMP/ir.bin" >"$TMP/i.out" 2>"$TMP/i.err"
    iexit=$?

    if [ "$lexit" != "$iexit" ]; then
        gap=$((gap + 1))
        echo "GAP  $name ($reason: exit legacy=$lexit ir=$iexit)"
        return
    fi
    if ! cmp -s "$TMP/l.out" "$TMP/i.out"; then
        gap=$((gap + 1))
        echo "GAP  $name ($reason: stdout differs)"
        return
    fi
    # It passes after all — that means the reason is stale. Say so loudly,
    # because a stale gap hides a construct that now works.
    pass=$((pass + 1))
    echo "PASS $name (gap reason is now stale: $reason)"
}

# ---------------------------------------------------------------------------
# Cases. Ordered from "the shape every function has" upward, so the first
# failure points at the smallest construct that broke.
# ---------------------------------------------------------------------------

run_case "empty function returns zero" <<'CORE'
fn main() {
    return 0
}
exit(main())
CORE

run_case "constant return" <<'CORE'
fn main() {
    return 42
}
exit(main())
CORE

run_case "two arguments, one function" <<'CORE'
fn f(x: i64, y: i64) -> i64 {
    return x + y
}
fn main() {
    return f(3, 4)
}
exit(main())
CORE

run_case "local assignment then return" <<'CORE'
fn main() {
    a = 3
    b = 4
    return a + b
}
exit(main())
CORE

run_case "argument is doubled" <<'CORE'
fn f(x: i64) -> i64 {
    return x * 2
}
fn main() {
    return f(21)
}
exit(main())
CORE

run_case "comparison in an if" <<'CORE'
fn main() {
    r = 0
    if 5 < 3 {
        r = 1
    } else {
        r = 2
    }
    return r
}
exit(main())
CORE

run_case "loop with accumulator" <<'CORE'
fn main() {
    s = 0
    for i in 0..10 {
        s = s + i
    }
    return s
}
exit(main())
CORE

run_case "subtraction" <<'CORE'
fn main() {
    return 10 - 3
}
exit(main())
CORE

run_case "multiplication" <<'CORE'
fn main() {
    return 6 * 7
}
exit(main())
CORE

run_case "division" <<'CORE'
fn main() {
    return 100 / 5
}
exit(main())
CORE

run_case "comparison less-than, true branch" <<'CORE'
fn main() {
    if 1 < 2 { return 1 }
    return 0
}
exit(main())
CORE

run_case "comparison less-than, false branch" <<'CORE'
fn main() {
    if 2 < 1 { return 1 }
    return 0
}
exit(main())
CORE

run_case "comparison equality" <<'CORE'
fn main() {
    if 5 == 5 { return 1 }
    return 0
}
exit(main())
CORE

run_case "comparison inequality" <<'CORE'
fn main() {
    if 5 != 5 { return 1 }
    return 0
}
exit(main())
CORE

run_case "loop counts to five" <<'CORE'
fn main() {
    s = 0
    for i in 0..5 { s = s + 1 }
    return s
}
exit(main())
CORE

# Recursion is the case that proves the backend got the calling convention
# right: the frame is reused, arguments are read from the right places, and the
# return value survives the call. fib(10) = 55.
run_case "recursion, fib(10)" <<'CORE'
fn fib(n: i64) -> i64 {
    if n <= 1 { return n }
    return fib(n - 1) + fib(n - 2)
}
exit(fib(10))
CORE

run_case "three arguments" <<'CORE'
fn f(a: i64, b: i64, c: i64) -> i64 {
    return a + b + c
}
exit(f(10, 12, 20))
CORE

run_case "nested calls" <<'CORE'
fn g(x: i64) -> i64 { return x * 2 }
fn f(x: i64) -> i64 { return g(x) + 1 }
exit(f(20))
CORE

run_case "two functions, one calls the other" <<'CORE'
fn twice(x: i64) -> i64 {
    return x + x
}
fn main() {
    return twice(21)
}
exit(main())
CORE

# The cases below are the ones that break a backend that got the control flow
# or the frame layout wrong but happens to agree on straight-line code.

run_case "nested loops" <<'CORE'
fn main() {
    s = 0
    for i in 0..3 {
        for j in 0..3 { s = s + 1 }
    }
    return s
}
exit(main())
CORE

run_case "else-if chain" <<'CORE'
fn main() {
    if 1 == 1 { return 10 }
    else if 2 == 2 { return 20 }
    return 30
}
exit(main())
CORE

run_case "loop containing a conditional" <<'CORE'
fn main() {
    s = 0
    for i in 0..10 {
        if i % 2 == 0 { s = s + 1 }
    }
    return s
}
exit(main())
CORE

run_case "two accumulators in one loop" <<'CORE'
fn main() {
    a = 0
    b = 0
    for i in 0..5 {
        a = a + i
        b = b + i
    }
    return a + b
}
exit(main())
CORE

run_case "a call inside a loop" <<'CORE'
fn double(x: i64) -> i64 { return x * 2 }
fn main() {
    s = 0
    for i in 0..5 { s = s + double(i) }
    return s
}
exit(main())
CORE

run_case "recursive countdown" <<'CORE'
fn cd(n: i64) -> i64 {
    if n == 0 { return 0 }
    return cd(n - 1) + 1
}
exit(cd(20))
CORE

run_case "recursive summation" <<'CORE'
fn sum(n: i64) -> i64 {
    if n == 0 { return 0 }
    return n + sum(n - 1)
}
exit(sum(20))
CORE

run_case "function with two return paths" <<'CORE'
fn abs(x: i64) -> i64 {
    if x < 0 { return 0 - x }
    return x
}
exit(abs(42))
CORE

run_case "return from inside a conditional" <<'CORE'
fn main() {
    if 3 > 2 { return 7 }
    return 8
}
exit(main())
CORE

run_case "negative result" <<'CORE'
fn main() {
    return 3 - 10
}
exit(main())
CORE

# Constructs outside the IR vertical slice (`print`, `core1 fn`, stack arrays /
# `HIR_INDEX`) are now explicitly refused by `x86_lower_all` via
# `irp_fn_incomplete`, so `fns.code_off` stays on the legacy copy instead of
# pointing at a broken partial IR stub. Keeping these as `run_case` guarantees
# `--ir-emit` never silently miscompiles them again; lowering them directly in
# IR remains a Phase 6 coverage task.
run_case "print a string literal (refused cleanly to legacy)" <<'CORE'
fn main() {
    print("hi")
    return 0
}
exit(main())
CORE

run_case "print a number (refused cleanly to legacy)" <<'CORE'
fn main() {
    print(42)
    return 0
}
exit(main())
CORE

run_case "core1 fn returning its argument (refused cleanly to legacy)" <<'CORE'
@arch(x86_64)
core1 fn ident(x: i64) -> i64 clobbers(rax) {
    rax = rdi
    ret
}
exit(ident(42))
CORE

run_case "stack array with indexed assignment (refused cleanly to legacy)" <<'CORE'
fn main() {
    var a: [8]i64
    a[0] = 1234
    return a[0]
}
exit(main())
CORE

run_case "loop increment is a constant" <<'CORE'
fn main() {
    s = 0
    for i in 0..7 { s = s + 2 }
    return s
}
exit(main())
CORE

# --- Wycinek `buf[a..b]` (krok 21) -------------------------------------------
# `..` nie mial zadnego wezla HIR, wiec kazdy wycinek odmawial cala funkcje.
# Te przypadki sprawdzaja, ze wskaznik wycinka, jego dlugosc i offset sa
# IDENTYCZNE w obu sciezkach - nie tylko ze program sie skonczy.

run_case "slice pointer, store and load through it" <<'CORE'
import std.sys
buf _b[64]
fn main() {
    s = _b[0..64]
    p = sys.slice_ptr(s)
    __mem_st64(p, 42)
    return __mem_ld64(p)
}
exit(main())
CORE

run_case "slice length is the element count, not the byte count" <<'CORE'
buf _b[64]
fn main() {
    s = _b[0..64]
    t = _b[8..24]
    a = s.len * 100
    b = t.len
    return a + b
}
exit(main())
CORE

run_case "slice offset selects the right element" <<'CORE'
import std.sys
buf _b[64]
fn main() {
    base = sys.slice_ptr(_b[0..64])
    __mem_st64(base + 8 * 3, 7)
    s = _b[3..10]
    p = sys.slice_ptr(s)
    return __mem_ld64(p)
}
exit(main())
CORE

run_case "slice length drives a loop bound" <<'CORE'
import std.sys
buf _b[64]
fn main() {
    s = _b[0..5]
    acc = 0
    i = 0
    loop i < s.len {
        acc = acc + i
        i = i + 1
    }
    return acc
}
exit(main())
CORE

run_case "two slices of one buffer keep separate pointers" <<'CORE'
import std.sys
buf _b[64]
fn main() {
    p = sys.slice_ptr(_b[0..8])
    q = sys.slice_ptr(_b[8..16])
    __mem_st64(p, 1)
    __mem_st64(q, 2)
    return __mem_ld64(p) * 10 + __mem_ld64(q)
}
exit(main())
CORE

# --- Parametr-slica przy wiecej niz jednym parametrze (krok 24) --------------
# Sciezka IR nie obsluguje tlustych wskaznikow: wywolujacy przepycha slica jako
# JEDEN slot, a wywolywany czyta sloty po indeksie parametru. Przy jednym
# parametrze to sie zgadza, przy dwoch odczyt trafia w obcy slot i funkcja
# EMITUJE ZLY KOD - bez zadnej odmowy, bez diagnozy. Te przypadki sa tu po to,
# zeby taki blad nie wrócil jako "dziala, tylko licz zle".

run_case "two slice params: a.len" <<'CORE'
fn g(a: []u8, b: []u8) -> i64 {
    return a.len
}
exit(g("abcdefghij", "xy"))
CORE

run_case "two slice params: b.len" <<'CORE'
fn g(a: []u8, b: []u8) -> i64 {
    return b.len
}
exit(g("abcdefghij", "xy"))
CORE

run_case "int param beside a slice param keeps its value" <<'CORE'
fn g(n: i64, s: []u8) -> i64 {
    return n
}
exit(g(7, "abcdefghij"))
CORE

run_case "slice param beside an int param keeps its length" <<'CORE'
fn g(s: []u8, n: i64) -> i64 {
    return s.len
}
exit(g("abcdefghij", 7))
CORE

run_case "a single slice param still works on the IR path" <<'CORE'
fn f(s: []u8) -> i64 {
    return s.len
}
exit(f("abcdef"))
CORE

# --- Granica IR <-> legacy: kolejność argumentów (krok 25) -------------------
# Funkcja odmowiona przez IR dostaje kopię legacy, a jej wywołujący jest
# emitowany przez IR. IR i legacy używały PRZECIWNYCH kolejności argumentów
# (`16 + i*8` wobec `16 + (nparams-1-pi)*8`), więc na tej granicy argumenty
# wychodziły zamienione: `helper(3,4)` zwracało 403 zamiast 304. Program
# startował, drukował i liczył źle - bez żadnej diagnozy. `print` w ciele
# wymusza odmowę, więc te przypadki dokładnie przechodzą przez granicę.

run_case "mixed boundary: IR caller to legacy callee, two args" <<'CORE'
fn helper(a: i64, b: i64) -> i64 {
    print("x")
    return a * 100 + b
}
fn main() {
    exit(helper(3, 4))
}
main()
CORE

run_case "mixed boundary: IR caller to legacy callee, three args" <<'CORE'
fn helper(a: i64, b: i64, c: i64) -> i64 {
    print("x")
    return a * 10000 + b * 100 + c
}
fn main() {
    exit(helper(1, 2, 3))
}
main()
CORE

run_case "mixed boundary: IR caller to legacy callee, four args" <<'CORE'
fn helper(a: i64, b: i64, c: i64, d: i64) -> i64 {
    print("x")
    return a * 1000000 + b * 10000 + c * 100 + d
}
fn main() {
    exit(helper(1, 2, 3, 4))
}
main()
CORE

run_case "mixed boundary: legacy caller to IR callee, two args" <<'CORE'
fn calc(a: i64, b: i64) -> i64 {
    return a * 100 + b
}
fn driver() -> i64 {
    print("x")
    return calc(5, 6)
}
exit(driver())
CORE

# --- Argument-slica pushowany jako DWA sloty (krok 27) ----------------------
# Krok 24 odmawial funkcje z parametrem-slica, ale odmowa wywolywanego NIE
# wystarcza: to WYWOLUJACY pushuje argument. Sciezka IR pushuje dla argumentu-
# slicy JEDEN slot ze WSKAZNIKIEM, a legacy pushuje DWA (ptr, len). Wywolywany
# czyta wtedy niski bajt adresu zamiast dlugosci.
#
#   buf _b[64]
#   fn f(s: []u8) -> i64 { return s.len }
#   fn g() -> i64 { return f(_b[0..32]) }   legacy 32,  IR 192
#   fn g() -> i64 { return f(_b[8..24]) }   legacy 16,  IR 200
#
# 192 i 200 roznia sie o 8 - dokladnie o przesuniecie wewnatrz bufora, czyli
# odczytuje sie WSKAZNIK. Wariant z wywolujacym legacy (kod na poziomie skryptu)
# dzialal i maskowal blad.
#
# Pelna naprawa wymaga propagacji (ptr, len) przez MIR -> LIR -> backend:
# wywolujacy pushuje dwa sloty, wywolywany liczy slice jako dwa parametry
# (x86_param_count) i indeksuje sloty z uwzglednieniem szerokosci
# (x86_param_index), a `s.len` czyta slot+1. Do tego czasu to GAP, nie FAIL.

run_case "slice argument: caller pushes only the pointer" <<'CORE'
buf _b[64]
fn f(s: []u8) -> i64 { return s.len }
fn g() -> i64 { return f(_b[0..32]) }
exit(g())
CORE

run_case "slice argument at an offset: caller pushes only the pointer" <<'CORE'
buf _b[64]
fn f(s: []u8) -> i64 { return s.len }
fn g() -> i64 { return f(_b[8..24]) }
exit(g())
CORE

# --- Krok 31: osierocony wezel HIR (`s.len` + `s[0]` w jednej funkcji) ---------
# `s.len` i `s` mialy ten sam klucz w mapie nazwa->wartosc MIR, wiec `s[0]`
# dostawalo slot dlugosci i czytalo pamiec pod adresem 3 -> SIGSEGV.
run_case "s.len and s[i] in the same function" <<'CORE'
fn f(a: i64, s: []u8) -> i64 {
    L = s.len
    return a + s[0] + L
}
fn main() -> i64 { return f(10, "abc") }
exit(main())
CORE

run_case "for loop indexing a slice parameter" <<'CORE'
fn f(s: []u8) -> i64 {
    n = 0
    for i in 0..s.len { n = n + s[i] }
    return n
}
fn main() -> i64 { return f("hello") }
exit(main())
CORE

run_case "loop indexing a slice parameter" <<'CORE'
fn f(s: []u8) -> i64 {
    n = 0
    i = 0
    loop i < s.len { n = n + s[i]; i += 1 }
    return n
}
fn main() -> i64 { return f("abc") }
exit(main())
CORE

# --- Krok 31: zapis do bufora/kolumny o elem 8 --------------------------------
# `48 89 04 D1` to `mov [rcx + rdx*8], rax`, czyli zapis INDEKSU pod adres
# obliczony z WARTOŚCI. Poprawne zlecenie to `48 89 14 C1` =
# `mov [rcx + rax*8], rdx`. Kod sie kompilowal i liczyc zle BEZ diagnozy.
run_case "write to an 8-byte buffer element" <<'CORE'
buf _b[8]
fn main() -> i64 {
    _b[0] = 42
    _b[1] = 7
    return _b[0] + _b[1]
}
exit(main())
CORE

run_case "write to a table column, 8-byte elements" <<'CORE'
table t[8] {
    a: i64
}
fn setv(i: i64, v: i64) -> i64 {
    t.a[i] = v
    return t.a[i]
}
fn main() -> i64 {
    x = setv(0, 42)
    return x
}
exit(main())
CORE

run_case "tail recursion with swapped args (TCO, gcd)" <<'CORE'
fn gcd(a: i64, b: i64) -> i64 {
    if b == 0 { return a }
    return gcd(b, a % b)
}
exit(gcd(1071, 462))
CORE

run_case "deep tail recursion (TCO, 50000 steps)" <<'CORE'
fn tail_acc(n: i64, acc: i64) -> i64 {
    if n == 0 { return acc }
    return tail_acc(n - 1, acc + 1)
}
exit(tail_acc(50000, 0) % 127)
CORE

echo "---"
echo "ir_diff_exec: PASS=$pass FAIL=$fail GAP=$gap SKIP=$skip"
[ "$fail" -eq 0 ]
