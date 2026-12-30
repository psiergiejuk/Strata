#!/bin/sh
# End-to-end test suite for tools/strata_c67.core (Core 7 -> Core 6 -> Core 5 lowering pass)
set -eu

ROOT="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
C67="$ROOT/build/strata-c67"
STRATAC="$ROOT/build/stratac"
CLEVEL="$ROOT/build/strata-core-level"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

PASS=0
FAIL=0
ok() { PASS=$((PASS + 1)); echo "  [OK] $1"; }
bad() { FAIL=$((FAIL + 1)); echo "  [FAIL] $1" >&2; }

echo "=== [1/13] Core 6 OOP + interface dyn dispatch + with LIFO deinit + ??"
cat > "$TMP/c6_oop.core" <<'EOF'
@core(6)
import std.arena

var g_deinit_log: i64 = 0

interface Shape {
    fn area(self) -> i64
    fn scale(self, f: i64)
}

class Rect : Shape {
    w: i64
    h: i64
    fn init(self, w: i64, h: i64) {
        self.w = w
        self.h = h
    }
    fn area(self) -> i64 {
        return self.w * self.h
    }
    fn scale(self, f: i64) {
        self.w = self.w * f
        self.h = self.h * f
    }
    deinit {
        g_deinit_log = g_deinit_log * 10 + 1
    }
}

class Square : Shape {
    side: i64
    fn init(self, s: i64) {
        self.side = s
    }
    fn area(self) -> i64 {
        return self.side * self.side
    }
    fn scale(self, f: i64) {
        self.side = self.side * f
    }
    deinit {
        g_deinit_log = g_deinit_log * 10 + 2
    }
}

fn measure(s: Shape) -> i64 {
    s.scale(2)
    return s.area()
}

ar = arena.new(4096)
total = 0
with r = Rect.new(ar, 3, 4) {
    with q = Square.new(ar, 5) {
        total = measure(r) + measure(q)
    }
}
fallback = 0 ?? 77
present = 19 ?? 77
arena.destroy(ar)
if total != 148 { exit(10) }
if g_deinit_log != 21 { exit(11) }
if fallback != 77 { exit(12) }
if present != 19 { exit(13) }
exit(0)
EOF

if "$C67" "$TMP/c6_oop.core" -o "$TMP/c6_oop.c5.core" \
    && "$CLEVEL" --max-core=5 "$TMP/c6_oop.c5.core" >/dev/null \
    && "$STRATAC" "$TMP/c6_oop.c5.core" "$TMP/c6_oop_bin" \
    && "$TMP/c6_oop_bin"; then
    ok "Core 6 class/interface/with LIFO deinit/?? lowered to Core 5 and ran cleanly (total=148, LIFO=21)"
else
    bad "Core 6 OOP test failed"
fi

echo "=== [2/13] Core 6 value class & soa class ==="
cat > "$TMP/c6_val_soa.core" <<'EOF'
@core(6)

value class Vec2 {
    x: i64
    y: i64
    fn dot(self, ox: i64, oy: i64) -> i64 {
        return self.x * ox + self.y * oy
    }
}

soa class Particle {
    px: i64
    py: i64
}

buf vmem[32]
vp = 0
Vec2_set_x(vmem_ptr, 3)
i0 = Particle_push(100000, -200000)
i1 = Particle_push(300000, 400000)
if i0 != 0 or i1 != 1 { exit(20) }
if Particle_count() != 2 { exit(21) }
if Particle_get_px(0) + Particle_get_py(1) != 500000 { exit(22) }
if Particle_get_py(0) != -200000 { exit(23) }
Particle_set_px(1, 123456789)
if Particle_get_px(1) != 123456789 { exit(24) }
exit(0)
EOF
# Use real buf pointer via std.sys.slice_ptr
cat > "$TMP/c6_val_soa.core" <<'EOF'
@core(6)
import std.sys

value class Vec2 {
    x: i64
    y: i64
    fn init(self, x: i64, y: i64) {
        self.x = x
        self.y = y
    }
    fn dot(self, ox: i64, oy: i64) -> i64 {
        return self.x * ox + self.y * oy
    }
}

soa class Particle {
    px: i64
    py: i64
}

buf vmem[32]
vp: Vec2 = sys.slice_ptr(vmem[0..32])
Vec2_init(vp, 3, 4)
d = vp.dot(5, 6)
i0 = Particle_push(10, 20)
i1 = Particle_push(30, 40)
if d != 39 { exit(20) }
if i0 != 0 or i1 != 1 or Particle_count() != 2 { exit(21) }
if Particle_get_px(0) + Particle_get_py(1) != 50 { exit(22) }
exit(0)
EOF

if "$C67" "$TMP/c6_val_soa.core" -o "$TMP/c6_val_soa.c5.core" \
    && "$CLEVEL" --max-core=5 "$TMP/c6_val_soa.c5.core" >/dev/null \
    && "$STRATAC" "$TMP/c6_val_soa.c5.core" "$TMP/c6_val_soa_bin" \
    && "$TMP/c6_val_soa_bin"; then
    ok "Core 6 value class + soa class lowered and ran cleanly (dot=39, soa_sum=50)"
else
    bad "Core 6 value/soa test failed"
fi

echo "=== [3/13] Core 7 @shared class (ABA-safe slab ARC), weak, borrow, @no_rc, with arc ==="
cat > "$TMP/c7_arc.core" <<'EOF'
@core(7)

var g_deinits: i64 = 0

@shared class Node {
    val: i64
    fn init(self, v: i64) {
        self.val = v
    }
    fn get_val(self) -> i64 {
        return self.val
    }
    deinit {
        g_deinits += 1
    }
}

@no_rc
fn read_borrowed(borrow n: Node) -> i64 {
    return n.get_val() * 2
}

pool = __c7_pool_new(8, Node_SIZE)
if pool == 0 { exit(30) }
kept = 0
with n = arc Node.new(pool, 21) {
    kept = n
    if read_borrowed(n) != 42 { exit(31) }
    if weak(kept) == 0 { exit(32) }
    _ = Node_retain(n)
    _ = Node_release(pool, n, 0)
    if weak(kept) == 0 { exit(33) }
}
if g_deinits != 1 { exit(34) }
if weak(kept) != 0 { exit(35) }
_ = __c7_pool_destroy(pool)
exit(0)
EOF

if "$C67" "$TMP/c7_arc.core" -o "$TMP/c7_arc.c5.core" \
    && "$CLEVEL" --max-core=5 "$TMP/c7_arc.c5.core" >/dev/null \
    && "$STRATAC" "$TMP/c7_arc.c5.core" "$TMP/c7_arc_bin" \
    && "$TMP/c7_arc_bin"; then
    ok "Core 7 @shared ARC + weak + borrow + @no_rc + with arc ran cleanly"
else
    bad "Core 7 ARC test failed"
fi

echo "=== [4/13] Core 7 fused zero-alloc pipeline ==="
cat > "$TMP/c7_fused.core" <<'EOF'
@core(7)

buf data[10]
for i in 0..10 { data[i] = i + 1 }
fused total = data[0..10].filter(x => x % 2 == 0).map(x => x * 3 + 1).filter(x => x % 5 != 0).sum()
# even: 2,4,6,8,10 -> 3x+1: 7,13,19,25,31 -> %5!=0: 7,13,19,31 -> sum = 70
if total != 70 { exit(40) }
exit(0)
EOF

if "$C67" "$TMP/c7_fused.core" -o "$TMP/c7_fused.c5.core" \
    && "$CLEVEL" --max-core=5 "$TMP/c7_fused.c5.core" >/dev/null \
    && "$STRATAC" "$TMP/c7_fused.c5.core" "$TMP/c7_fused_bin" \
    && "$TMP/c7_fused_bin"; then
    ok "Core 7 fused pipeline lowered to single loop and produced 70"
else
    bad "Core 7 fused pipeline test failed"
fi

echo "=== [5/13] Intermediate --target=core6 preserves strict onion step ==="
if "$C67" --target=core6 "$TMP/c7_fused.core" -o "$TMP/c7_fused.c6.core" \
    && grep -q '^@core(6)$' "$TMP/c7_fused.c6.core" \
    && grep -q 'for _fi in 0..10' "$TMP/c7_fused.c6.core"; then
    ok "--target=core6 emits @core(6) with lowered Core 7 pipeline"
else
    bad "--target=core6 test failed"
fi

echo "=== [6/13] Error enforcement: E7001 (@no_rc violation) and E6702 (missing interface method) ==="
cat > "$TMP/bad_norc.core" <<'EOF'
@core(7)
@no_rc
fn oops(p: i64) -> i64 {
    return rc_retain(p)
}
EOF
if "$C67" --check "$TMP/bad_norc.core" 2>&1 | grep -q '\[E7001\]'; then
    ok "E7001 rejects retain/release inside @no_rc"
else
    bad "E7001 was not triggered"
fi

cat > "$TMP/bad_iface.core" <<'EOF'
@core(6)
interface Drawable {
    fn draw(self) -> i64
}
class Empty : Drawable {
    x: i64
}
EOF
if "$C67" --check "$TMP/bad_iface.core" 2>&1 | grep -q '\[E6702\]'; then
    ok "E6702 rejects class missing interface method"
else
    bad "E6702 was not triggered"
fi

echo "=== [7/13] JSON output protocol ==="
JOUT="$("$C67" --json --check "$TMP/c6_oop.core")"
if printf '%s\n' "$JOUT" | grep -q '"ok":true' \
    && printf '%s\n' "$JOUT" | grep -q '"classes":2' \
    && printf '%s\n' "$JOUT" | grep -q '"interfaces":1' \
    && printf '%s\n' "$JOUT" | grep -q '"with_blocks":2'; then
    ok "--json reports classes=2, interfaces=1, with_blocks=2"
else
    bad "--json unexpected output: $JOUT"
fi

echo "=== [8/13] Runnable examples/c67/*.core ==="
EX_OK=1
EX_CNT=0
for ex_path in "$ROOT"/examples/c67/*.core; do
    ex="$(basename "$ex_path" .core)"
    EX_CNT=$((EX_CNT + 1))
    if "$C67" "$ex_path" -o "$TMP/${ex}.c5.core" 2>"$TMP/${ex}.c67.err" \
        && ! grep -q '\[W1004\]' "$TMP/${ex}.c67.err" \
        && "$CLEVEL" --max-core=5 "$TMP/${ex}.c5.core" >/dev/null \
        && "$STRATAC" "$TMP/${ex}.c5.core" "$TMP/${ex}_bin" \
        && "$TMP/${ex}_bin" >/dev/null; then
        :
    else
        bad "examples/c67/${ex}.core failed"
        EX_OK=0
    fi
done
if [ "$EX_OK" -eq 1 ]; then
    ok "All $EX_CNT examples/c67/*.core lower, pass --max-core=5, compile, and run"
fi

echo "=== [9/13] Transparent strata CLI auto-lowering (check/run/build, no temp leftovers) ==="
STRATA_BIN="$ROOT/build/strata"
if [ -x "$STRATA_BIN" ]; then
    if "$STRATA_BIN" check "$ROOT/examples/c67/core6_classes.core" >/dev/null \
        && "$STRATA_BIN" check "$ROOT/examples/c67/core7_auto_arc.core" >/dev/null \
        && "$STRATA_BIN" run "$ROOT/examples/c67/core6_classes.core" | grep -q 'total=148' \
        && "$STRATA_BIN" run "$ROOT/examples/c67/core7_auto_arc.core" | grep -q 'deinits=204' \
        && "$STRATA_BIN" run "$ROOT/examples/c67/core7_multi_shared.core" | grep -q 'core7_multi_shared a=81 b=81 c=0' \
        && "$STRATA_BIN" build "$ROOT/examples/c67/core7_auto_arc.core" -o "$TMP/auto_cli_bin" \
        && "$TMP/auto_cli_bin" | grep -q 'core7_auto_arc deinits=204'; then
        ok "Transparent strata check/run/build auto-lowers Core 6 & Core 7 via strata-c67"
    else
        bad "Transparent strata CLI Core 6/7 auto-lowering failed"
    fi
fi

echo "=== [10/13] Dual-target (all) & universal-x86_64 builds on Core 6/7 ==="
EXEC_BIN="$ROOT/build/strata-exec"
if [ -x "$STRATA_BIN" ] && [ -x "$EXEC_BIN" ] && [ -x "$ROOT/build/strata-pack" ]; then
    if "$STRATA_BIN" build --target all "$ROOT/examples/c67/core7_auto_arc.core" -o "$TMP/c7_all" >/dev/null \
        && "$TMP/c7_all" | grep -q 'deinits=204' \
        && test -s "$TMP/c7_all.exe" \
        && "$STRATA_BIN" build --target universal-x86_64 "$ROOT/examples/c67/core7_multi_shared.core" -o "$TMP/c7_univ.exe" >/dev/null \
        && "$EXEC_BIN" "$TMP/c7_univ.exe" | grep -q 'core7_multi_shared a=81 b=81 c=0'; then
        ok "Transparent strata build --target all & universal-x86_64 work on Core 7"
    else
        bad "Dual-target / universal-x86_64 build on Core 7 failed"
    fi
fi

echo "=== [11/13] P0 regression: weak handle generation check prevents ABA / use-after-reuse ==="
cat > "$TMP/c7_weak_aba.core" <<'EOF'
@core(7)

@shared class Node {
    val: i64
    weak ref: Node
    fn init(self, v: i64) {
        self.val = v
        self.ref = 0
    }
}

pool = __c7_pool_new(2, 24)
saved_target = 0
with holder = Node.arc_new(pool, 1) {
    with target = Node.arc_new(pool, 42) {
        saved_target = target
        holder.ref = target
        if holder.ref != target { exit(1) }
    }
    # target was released on `with` exit (slot returned to LIFO freelist with bumped generation)
    if holder.ref != 0 { exit(2) }
    # Reallocate from the 2-slot pool: guaranteed to reuse target's exact slot address!
    with reused = Node.arc_new(pool, 99) {
        if reused != saved_target { exit(3) }
        # Stale weak handle MUST still resolve to 0 (generation mismatch), NOT `reused`!
        if holder.ref != 0 { exit(4) }
        # Assigning the new object refreshes the weak handle with the new generation
        holder.ref = reused
        if holder.ref != reused { exit(5) }
    }
    if holder.ref != 0 { exit(6) }
}
_ = __c7_pool_destroy(pool)
exit(0)
EOF
if "$C67" "$TMP/c7_weak_aba.core" -o "$TMP/c7_weak_aba.c5.core" \
    && "$CLEVEL" --max-core=5 "$TMP/c7_weak_aba.c5.core" >/dev/null \
    && "$STRATAC" "$TMP/c7_weak_aba.c5.core" "$TMP/c7_weak_aba_bin" \
    && "$TMP/c7_weak_aba_bin"; then
    ok "Core 7 weak field generation check rejects reallocated slab slot (ABA-safe)"
else
    bad "Core 7 weak ABA / use-after-reuse regression test failed"
fi

echo "=== [12/13] P0 regression: strata-c67 rejects oversized input/buffer overflow (E7099) ==="
{
    printf '@core(6)\n'
    # > 132 KB of valid comments to exceed the 128 KiB input buffer
    i=0
    while [ "$i" -lt 2200 ]; do
        printf '# 0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef\n'
        i=$((i + 1))
    done
    printf 'exit(0)\n'
} > "$TMP/c67_huge.core"
rm -f "$TMP/c67_huge.out.core"
if "$C67" "$TMP/c67_huge.core" -o "$TMP/c67_huge.out.core" 2>"$TMP/c67_huge.err"; then
    bad "strata-c67 silently succeeded on >128 KiB input"
elif grep -q '\[E7099\]' "$TMP/c67_huge.err" && [ ! -e "$TMP/c67_huge.out.core" ]; then
    ok "strata-c67 fails cleanly with E7099 on buffer overflow and writes no truncated file"
else
    bad "strata-c67 overflow error/output unexpected: $(cat "$TMP/c67_huge.err")"
fi

echo "=== [13/13] P0 regression: field assignments stop before single-line block braces ==="
cat > "$TMP/c67_field_assignment_blocks.core" <<'EOF'
@core(7)

@shared class Node {
    hp: i64
    weak link: Node
    fn init(self, hp: i64) {
        self.hp = hp
        self.link = 0
    }
    fn take_damage(self, dmg: i64) {
        self.hp = self.hp - dmg
        if self.hp < 0 { self.hp = 0 }
    }
    fn set_link(self, other: Node) {
        self.link = other
    }
    fn apply(self, value: i64) {
        if value > 0 {
            if value > 10 { self.hp = 10 } else { self.hp = value }
        } else { self.hp = 0 }
    }
}

pool = __c7_pool_new(2, 32)
with a = Node.arc_new(pool, 20) {
    with b = Node.arc_new(pool, 7) {
        a.set_link(b)
        if a.link != b { exit(40) }
        a.take_damage(23)
        if a.hp != 0 { exit(41) }
        a.apply(15)
        if a.hp != 10 { exit(42) }
        a.apply(4)
        if a.hp != 4 { exit(43) }
        a.apply(-1)
        if a.hp != 0 { exit(44) }
    }
    if a.link != 0 { exit(45) }
}
_ = __c7_pool_destroy(pool)
exit(0)
EOF
if "$C67" "$TMP/c67_field_assignment_blocks.core" -o "$TMP/c67_field_assignment_blocks.c5.core" \
    && "$CLEVEL" --max-core=5 "$TMP/c67_field_assignment_blocks.c5.core" >/dev/null \
    && "$STRATAC" "$TMP/c67_field_assignment_blocks.c5.core" "$TMP/c67_field_assignment_blocks_bin" \
    && "$TMP/c67_field_assignment_blocks_bin"; then
    ok "single-line if, nested if, else, and weak field assignments lower and run cleanly"
else
    bad "single-line block field-assignment regression failed"
fi

echo "=== SUMMARY: $PASS passed, $FAIL failed ==="
test "$FAIL" -eq 0
