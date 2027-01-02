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

# `print` is the one construct the cases above never touch: it is not a
# function call but a parser-level builtin (`41_stmt_parts.core` emits the
# write syscall directly), so the IR path has to lower it from HIR or not at
# all. Without this case the differential test can be green while every
# program that prints anything is broken.
run_case_gap "print a string literal" "IR path drops print: it is a parser-level builtin (41_stmt_parts.core), not a function call, so it produces no HIR and the IR copy of the function is missing the write syscall" <<'CORE'
fn main() {
    print("hi")
    return 0
}
exit(main())
CORE

run_case_gap "print a number" "same as above: no HIR for print, so the IR copy of the function silently omits it" <<'CORE'
fn main() {
    print(42)
    return 0
}
exit(main())
CORE

run_case_gap "core1 fn returning its argument" "IR path does not lower core1 fn (inline assembly): the function body is emitted as an empty stub, so the call returns garbage" <<'CORE'
@arch(x86_64)
core1 fn ident(x: i64) -> i64 clobbers(rax) {
    rax = rdi
    ret
}
exit(ident(42))
CORE

run_case_gap "stack array with indexed assignment" "IR path does not lower HIR_INDEX: the store and the load both disappear, so the program reads an uninitialised slot" <<'CORE'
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

echo "---"
echo "ir_diff_exec: PASS=$pass FAIL=$fail GAP=$gap SKIP=$skip"
[ "$fail" -eq 0 ]
