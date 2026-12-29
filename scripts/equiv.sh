#!/bin/sh
# scripts/equiv.sh - rownowaznosc zachowania miedzy trybami budowy + determinizm binariow.
#
# Po co: kazdy tryb (`-g`, `--protect`, `--emit-seccomp`, `--profile hardened`,
# `--stack-budget`) wlacza inny kod wyjściowy - bounds checki, obfuskacje stringow,
# PR_SET_DUMPABLE, seccomp, statyczna analiza stosu. Nic nie pilnowalo, ze program
# w kazdym z tych trybow DZIALA TAK SAMO. Rozjazd = cichy blad kompilatora,
# dokladnie ta klasa, ktora gubila sie najdluzej.
#
# Bramka sprawdza trzy rzeczy:
#   1) rownowaznosc: ten sam program w kazdym trybie -> identyczne stdout i kod wyjscia
#      co build domyslny (baseline),
#   2) sterownik: `strata run plik.core` daje to samo co zbudowany binariusz,
#   3) determinizm: dwa buildy tego samego pliku sa bit w bit takie same.
#
# Uczciwe granice: x86-64 Linux/ELF only (PE i arm64 wymagaja windows/qemu, ktorych
# w sandboxie nie ma - patrz docs/COMPATIBILITY.md). Nie sprawdza tez programow,
# ktore z zalozenia roznia sie miedzy trybami (np. `x / 0` w `-g` panikuje z kodem
# 101, a bez `-g` konczy sie SIGFPE).
set -eu

ROOT=$(cd "$(dirname "$0")/.." && pwd)
STRATA="$ROOT/build/strata"
STRATAC="$ROOT/build/stratac"
CLEAN_ENV="env -i PATH=/usr/bin:/bin HOME=${HOME:-/tmp}"

[ -x "$STRATA" ] || { echo "equiv: brak $STRATA (uruchom make bootstrap)" >&2; exit 1; }
[ -x "$STRATAC" ] || { echo "equiv: brak $STRATAC (uruchom make bootstrap)" >&2; exit 1; }

TMP=$(mktemp -d "${TMPDIR:-/tmp}/strata_equiv.XXXXXX")
trap 'rm -rf "$TMP"' EXIT INT TERM

FAILS=0
CHECKS=0
fail() {
    echo "EQUIV FAIL: $*" >&2
    FAILS=$((FAILS + 1))
}

# --- programy kontrolne ------------------------------------------------------------------
# Self-contained, deterministyczne, bez argv/stdin/sieci i bez zegara. Pokrywaja to, co
# tryby budowy naprawde zmieniaja: struktury + UFCS, rekurencja, tablice `[N]i64`,
# `buf` + slice, formatowanie f64, dzielenie/mnozenie modulo, stringi (obfuskacja).
cat > "$TMP/eq_a.core" <<'CORE_A'
struct Pt {
    x: i64
    y: i64
}
fn fib(n: i64) -> i64 {
    if n < 2 { return n }
    return fib(n - 1) + fib(n - 2)
}
fn Pt.sum(self: Pt) -> i64 = self.x + self.y
p = Pt(3, 4)
print("sum={p.sum()}")
print(fib(15))
var t: [4]i64
i = 0
loop i < 4 { t[i] = i * i; i += 1 }
print(t[0] + t[1] + t[2] + t[3])
buf b[16]
s = "abc"
for j in 0..s.len { b[j] = s[j] }
print("len={b[0] + b[1] + b[2]}")
exit(3)
CORE_A

cat > "$TMP/eq_b.core" <<'CORE_B'
fn clamp_v(v: i64, lo: i64, hi: i64) -> i64 {
    if v < lo { return lo }
    if v > hi { return hi }
    return v
}
a = 1.5
b = 0.25
print(a * 2.0)
print(a + b)
print(clamp_v(7, 0, 5))
print(clamp_v(0 - 7, 0 - 5, 5))
print(7 / 2)
print(0 - 9 % 4)
print(1 << 10)
print(1234 * 5678)
buf ring[8]
n = 0
loop n < 8 { ring[n] = n * 3; n += 1 }
s = ring[0..8]
print(s.len)
print(s[7])
exit(0)
CORE_B

# baseline: build domyslny
build() { # $1=src $2=out, reszta = flagi
    src=$1; out=$2; shift 2
    $CLEAN_ENV "$STRATAC" "$@" "$src" "$out" > "$out.buildlog" 2>&1 || {
        cat "$out.buildlog" >&2
        return 1
    }
}

run_prog() { # $1=bin -> "stdout" + kod wyjscia w $RC
    CLEAN_ENV=$CLEAN_ENV
    set +e
    RC_OUT=$($CLEAN_ENV "$1" 2>/dev/null)
    RC=$?
    set -e
}

for prog in eq_a eq_b; do
    src="$TMP/$prog.core"
    if ! build "$src" "$TMP/$prog.base"; then
        fail "$prog: nie kompiluje sie w trybie domyslnym"
        continue
    fi
    run_prog "$TMP/$prog.base"
    BASE_OUT=$RC_OUT
    BASE_RC=$RC
    CHECKS=$((CHECKS + 1))

    # (1) ten sam stdout i kod wyjscia w kazdym trybie.
    # `--stack-budget` to polityka statyczna (odrzuca NIEOGRANICZONA rekurencje), a nie
    # tryb kodu - dlatego leci tylko na programie bez rekurencji. To nie rozjazd.
    MODES="-g|--protect|--emit-seccomp"
    if [ "$prog" = "eq_b" ]; then MODES="$MODES|--stack-budget 64K"; fi
    old_ifs=$IFS; IFS='|'
    for mode in $MODES; do
        IFS=$old_ifs
        bin="$TMP/$prog.$(echo "$mode" | tr -d ' -')"
        if ! build "$src" "$bin" $mode; then
            fail "$prog ($mode): nie kompiluje sie, a tryb domyslny tak"
            continue
        fi
        run_prog "$bin"
        CHECKS=$((CHECKS + 1))
        [ "$RC_OUT" = "$BASE_OUT" ] || fail "$prog ($mode): inny stdout
  baseline: $(printf '%s' "$BASE_OUT" | tr '\n' '|')
  $mode: $(printf '%s' "$RC_OUT" | tr '\n' '|')"
        [ "$RC" = "$BASE_RC" ] || fail "$prog ($mode): inny kod wyjscia ($RC vs $BASE_RC)"
        IFS='|'
    done
    IFS=$old_ifs

    # (2) `strata build --profile hardened` (protect + seccomp + brak debug info)
    if $CLEAN_ENV "$STRATA" build "$src" -o "$TMP/$prog.hard" --profile hardened >/dev/null 2>&1; then
        run_prog "$TMP/$prog.hard"
        CHECKS=$((CHECKS + 1))
        [ "$RC_OUT" = "$BASE_OUT" ] || fail "$prog (--profile hardened): inny stdout"
        [ "$RC" = "$BASE_RC" ] || fail "$prog (--profile hardened): inny kod wyjscia ($RC vs $BASE_RC)"
    else
        fail "$prog: --profile hardened nie kompiluje sie"
    fi

    # (3) `strata run` (inny sterownik, ten sam backend) == zbudowany binariusz
    set +e
    RUN_OUT=$($CLEAN_ENV "$STRATA" run "$src" 2>/dev/null)
    RUN_RC=$?
    set -e
    CHECKS=$((CHECKS + 1))
    [ "$RUN_OUT" = "$BASE_OUT" ] || fail "$prog (strata run): inny stdout niz binariusz"
    [ "$RUN_RC" = "$BASE_RC" ] || fail "$prog (strata run): inny kod wyjscia ($RUN_RC vs $BASE_RC)"

    # (4) determinizm: drugi build jest bit w bit taki sam
    build "$src" "$TMP/$prog.again"
    CHECKS=$((CHECKS + 1))
    sum1=$(sha256sum "$TMP/$prog.base" | cut -d' ' -f1)
    sum2=$(sha256sum "$TMP/$prog.again" | cut -d' ' -f1)
    [ "$sum1" = "$sum2" ] || fail "$prog: niedeterministyczny build ($sum1 vs $sum2)"
done

# (5) arm64: tylko jesli w systemie jest qemu-aarch64 - inaczej uczciwie pomijamy.
if command -v qemu-aarch64 >/dev/null 2>&1; then
    if build "$TMP/eq_a.core" "$TMP/eq_a.a64" --arm64; then
        set +e
        A64_OUT=$($CLEAN_ENV qemu-aarch64 "$TMP/eq_a.a64" 2>/dev/null)
        A64_RC=$?
        set -e
        CHECKS=$((CHECKS + 1))
        run_prog "$TMP/eq_a.base"
        [ "$A64_OUT" = "$RC_OUT" ] || fail "eq_a (--arm64 / qemu): inny stdout niz x86-64"
        [ "$A64_RC" = "$RC" ] || fail "eq_a (--arm64 / qemu): inny kod wyjscia ($A64_RC vs $RC)"
    else
        fail "eq_a: --arm64 nie kompiluje sie"
    fi
else
    echo "equiv: SKIP arm64 (brak qemu-aarch64; backend eksperymentalny, patrz docs/COMPATIBILITY.md)"
fi

if [ "$FAILS" -ne 0 ]; then
    echo "EQUIV: $FAILS rozjazd(ow) na $CHECKS sprawdzen" >&2
    exit 1
fi
echo "EQUIV PASS: $CHECKS sprawdzen (tryby buildow, strata run vs binariusz, determinizm)"
