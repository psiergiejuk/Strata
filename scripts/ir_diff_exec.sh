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

run_case "two functions, one calls the other" <<'CORE'
fn twice(x: i64) -> i64 {
    return x + x
}
fn main() {
    return twice(21)
}
exit(main())
CORE

echo "---"
echo "ir_diff_exec: PASS=$pass FAIL=$fail SKIP=$skip"
[ "$fail" -eq 0 ]
