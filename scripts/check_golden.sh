#!/bin/sh
# STRATA Golden Rules Gate (zero-Python pure POSIX sh + awk + grep + readelf).
# Enforces non-negotiable architectural, security, hygiene, and anti-monster invariants.
set -eu

ROOT="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
cd "$ROOT"

FAIL=0
fail() {
    printf 'GOLDEN FAIL: %s\n' "$1" >&2
    FAIL=1
}
pass() {
    printf '  [OK] %s\n' "$1"
}

echo "=== STRATA Golden Rules Gate ==="

# ---------------------------------------------------------------------------
# G1) Zero Python runtime/fallback in toolchain, Makefile, CI, scripts, std
# ---------------------------------------------------------------------------
PY_HITS="$(
    grep -rnE '(^|[;&|[:space:]])python3?([[:space:]]|$)' \
        Makefile strata scripts/*.sh .github/workflows/*.yml \
        compiler/src/*.core tools/*.core std/*.core 2>/dev/null \
    | grep -vE ':[0-9]+:[[:space:]]*(#|//)' \
    | grep -vE 'scripts/check_golden\.sh:' \
    || true
)"
if [ -n "$PY_HITS" ]; then
    printf '%s\n' "$PY_HITS" >&2
    fail "G1: Python invocation found in runtime/CI/scripts/toolchain"
else
    pass "G1: zero Python invocations in runtime, Makefile, CI, scripts, compiler, tools, std"
fi

# ---------------------------------------------------------------------------
# G2) Zero libc (no PT_INTERP, no PT_DYNAMIC) & Unconditional W^X (no RWE/RWX)
#     on all 14 built toolchain binaries + a fresh default user binary
# ---------------------------------------------------------------------------
BINS="strata stratac strata-exec strata-pack strata-doc strata-mutate strata-fetch strata-pkg strata-debug strata-lsp strata-mcp strata-core-level strata-c67 strata-repl"
BIN_COUNT=0
for b in $BINS; do
    BIN_PATH="$ROOT/build/$b"
    if [ ! -x "$BIN_PATH" ]; then
        fail "G2: missing built binary build/$b (run 'make bootstrap')"
        continue
    fi
    BIN_COUNT=$((BIN_COUNT + 1))
    PH="$(readelf -lW "$BIN_PATH" 2>/dev/null || true)"
    if [ -z "$PH" ]; then
        fail "G2: readelf failed on build/$b"
        continue
    fi
    if printf '%s\n' "$PH" | grep -qE '^[[:space:]]*(INTERP|DYNAMIC)[[:space:]]'; then
        fail "G2: build/$b is dynamically linked (PT_INTERP/PT_DYNAMIC forbidden)"
    fi
    if printf '%s\n' "$PH" | grep -qE '^[[:space:]]*LOAD[[:space:]].*[[:space:]]RWE[[:space:]]'; then
        fail "G2: build/$b violates W^X (RWE/RWX PT_LOAD segment found)"
    fi
done
TMPG="$(mktemp -d)"
trap 'rm -rf "$TMPG"' EXIT
"$ROOT/build/strata" build "$ROOT/examples/exit42.core" -o "$TMPG/exit42" >/dev/null 2>&1 || fail "G2: failed to build examples/exit42.core"
if [ -x "$TMPG/exit42" ]; then
    UPH="$(readelf -lW "$TMPG/exit42" 2>/dev/null || true)"
    if printf '%s\n' "$UPH" | grep -qE '^[[:space:]]*(INTERP|DYNAMIC)[[:space:]]'; then
        fail "G2: default user binary exit42 is not static zero-libc"
    fi
    if printf '%s\n' "$UPH" | grep -qE '^[[:space:]]*LOAD[[:space:]].*[[:space:]]RWE[[:space:]]'; then
        fail "G2: default user binary exit42 violates W^X"
    fi
fi
if [ "$FAIL" -eq 0 ]; then
    pass "G2: all $BIN_COUNT toolchain binaries + user ELF64 are static zero-libc and strictly W^X"
fi

# ---------------------------------------------------------------------------
# G3) `strata features` JSON matches std/*.core on disk (no drift/dupes)
# ---------------------------------------------------------------------------
FEAT="$("$ROOT/build/strata" features)"
STD_DISK="$(ls -1 "$ROOT"/std/*.core | wc -l | tr -d ' ')"
STD_JSON="$(printf '%s\n' "$FEAT" | grep -cE '"std\.[a-z0-9_]+"' | tr -d ' ')"
if [ "$STD_DISK" != "$STD_JSON" ]; then
    fail "G3: std/*.core count ($STD_DISK) != features stdlib count ($STD_JSON)"
else
    DUP_STD="$(printf '%s\n' "$FEAT" | grep -oE '"std\.[a-z0-9_]+"' | sort | uniq -d || true)"
    if [ -n "$DUP_STD" ]; then
        fail "G3: duplicate stdlib entries in features: $DUP_STD"
    else
        for f in "$ROOT"/std/*.core; do
            m="$(basename "$f" .core)"
            if ! printf '%s\n' "$FEAT" | grep -q "\"std\.$m\""; then
                fail "G3: std/$m.core missing from './strata features'"
            fi
        done
        pass "G3: features JSON matches all $STD_DISK std/*.core modules with 0 duplicates"
    fi
fi
DUP_CMD="$(printf '%s\n' "$FEAT" | awk '/"commands": \[/{flag=1; next} /\]/{flag=0} flag{print}' | grep -oE '"[a-z0-9_-]+"' | sort | uniq -d || true)"
if [ -n "$DUP_CMD" ]; then
    fail "G3: duplicate commands in features JSON: $DUP_CMD"
fi

# ---------------------------------------------------------------------------
# G4) No forbidden implicit heap / C FFI calls in std/*.core
# ---------------------------------------------------------------------------
STD_BAD="$(
    grep -rnE 'extern[[:space:]]+"C"|\bmalloc[[:space:]]*\(|\bfree[[:space:]]*\(' std/*.core 2>/dev/null \
    | grep -vE ':[0-9]+:[[:space:]]*(#|//)' \
    || true
)"
if [ -n "$STD_BAD" ]; then
    printf '%s\n' "$STD_BAD" >&2
    fail "G4: forbidden extern \"C\" / malloc / free found in std/"
else
    pass "G4: std/ is free of extern \"C\", malloc(), and free()"
fi

# ---------------------------------------------------------------------------
# G5) Anti-Monster Ratchet (files & functions cannot silently bloat)
#     New files <= 1500 lines; new functions <= 320 lines.
#     Legacy exceptions are strictly ratcheted (lower them when refactoring).
# ---------------------------------------------------------------------------
awk '
function file_limit(p) {
    # 4900 (było 4800): +100 zapasu na optymalizacje CLI (v0.9.29); plik ma 4680 linii.
    if (p == "tools/strata_cli.core") return 4900
    # 4760 (było 4640): v0.9.29 podnosi ratchet świadomie — priorytetem są optymalizacje (unrolling,
    # inline, szybszy kod) kosztem większego źródła i binarki, patrz komentarz przy G7. Plik ma 4646
    # linii, zapas 114. To nadal NIE zaproszenie do wzrostu bez powodu: przy okazji każdej większej
    # zmiany w tym pliku `parse_buf_decl` i parsing tablic `const` powinny wyjść do osobnego modułu.
    # 4790 (było 4760): v0.9.99 dodaje 14 linii w parse_stmt (E1006 wołanie, guard `assert(`,
    # hook W1001). Sama logika obu strażników siedzi w nowym, małym `39_parse_guards.core`,
    # więc wzrost jest minimalny — a kolejna większa zmiana tutaj nadal powinna wynieść
    # `parse_buf_decl` i parsing tablic `const` do osobnego modułu.
    if (p == "compiler/src/40_stmt_fn.core") return 4790
    # 3160 (było 3060): +100 zapasu na optymalizacje w ścieżce wyrażeń (v0.9.29).
    # 3060: Core 8 pipeline lowering lives here: rate_class, pipe_step and the parse_expr chain
    # hook, plus tag_clear/g_last_tagged and the per-operator tag resets. v0.9.2 adds the
    # per-value Outcome tag and the @rate class carried by a variable, so "t = fast(v)?" then
    # "t |> slow" still raises E8020. File is 3050 lines.
    if (p == "compiler/src/30_symbols_expr.core") return 3160
    # 1600 (było 1500): std/blocks.core to katalog bloków — 117 bloków plus pomocniki na `[]u8`
    # (§16.5: word_map/word_count/word_pack/word_unpack/word_eq/word_has), które tymi blokami
    # sterują. Wydzielenie ich do osobnego pliku wymagałoby albo zduplikowania logiki znaków,
    # albo 65. modułu `std.*` + zmian w manifeście features. Plik ma 1550 linii.
    if (p == "std/blocks.core") return 1650
    if (p == "tools/strata_pkg.core") return 2760
    # 1600 (było 1550): `tensor_core.softmax` (f64) dostał podział wierszy na wątki
    # (`_sm64_rows_exec`/`_sm64_tramp` + blok jobów) — 41 linii za 1,5–1,8× na CPU.
    # Plik ma 1591 linii, zapas 9. To NIE zaproszenie do wzrostu: przy następnej
    # większej zmianie operacje wierszowe f64 (softmax, mse_loss) powinny wyjść do
    # własnego modułu `std/tensor_row64.core`, tak jak f32 siedzi w `tensor_nn`.
    if (p == "std/tensor_core.core") return 1600
    # 1550 (było 1500): zapas dla modułów `std/*` stojących pod sufitem (tensor_core 1495,
    # wayland 1493, image 1477) — v0.9.29.
    return 1550
}
function fn_limit(name) {
    # 1550 (było 1465): zapas na optymalizacje emiterów SIMD; funkcja ma 1452 linie.
    if (name == "try_emit_simd_intrinsic") return 1550
    # 1290: the Core 8 tag-state transitions (tag_clear() + the six tag constructors) live here.
    # 1370 (było 1290): 1288 linii przy starym limicie (2 linie zapasu) — v0.9.29 dokłada 80.
    if (name == "parse_primary") return 1370
    # 1260 (było 1190): 1158 linii + zapas na optymalizacje rozwijania pętli (v0.9.29).
    if (name == "parse_stmt") return 1260
    # 566: std/spirv.core emit_matmul_f32 ma 514 linii + ~10% zapasu.
    if (name == "emit_matmul_f32") return 566
    # 340 (było 320): `parse_fn` ma 309 linii, `lex_range` 305 — 11 linii zapasu to za mało,
    # żeby cokolwiek zoptymalizować bez fałszywego alarmu (v0.9.29).
    return 340
}
function count_braces(s,   t, o, c) {
    sub(/#.*/, "", s)
    t = s; o = gsub(/\{/, "{", t)
    t = s; c = gsub(/\}/, "}", t)
    return o - c
}
BEGIN { bad = 0 }
FNR == 1 {
    if (prev_file != "") {
        lim = file_limit(prev_file)
        if (prev_lines > lim) {
            printf "GOLDEN FAIL: G5 file bloat: %s has %d lines (ratchet limit %d)\n", prev_file, prev_lines, lim > "/dev/stderr"
            bad = 1
        }
    }
    prev_file = FILENAME
    prev_lines = 0
    in_fn = 0
    depth = 0
    started = 0
}
{
    prev_lines = FNR
    line = $0
    stripped = line
    sub(/^[[:space:]]+/, "", stripped)
    code = line
    sub(/#.*/, "", code)
    if (!in_fn) {
        if (stripped ~ /^(pub[[:space:]]+|core1[[:space:]]+)?fn[[:space:]]+[A-Za-z0-9_.]+\(/ && code !~ /\)[[:space:]]*(->[[:space:]]*[^={]+)?=/) {
            nm = stripped
            sub(/^(pub[[:space:]]+|core1[[:space:]]+)?fn[[:space:]]+/, "", nm)
            sub(/\(.*/, "", nm)
            in_fn = 1
            fn_name = nm
            fn_start = FNR
            depth = count_braces(line)
            started = (code ~ /\{/)
            if (started && depth <= 0) in_fn = 0
        }
    } else {
        if (code ~ /\{/) started = 1
        depth += count_braces(line)
        if (started && depth <= 0) {
            flen = FNR - fn_start + 1
            flim = fn_limit(fn_name)
            if (flen > flim) {
                printf "GOLDEN FAIL: G5 function bloat: %s:%d %s() has %d lines (ratchet limit %d)\n", FILENAME, fn_start, fn_name, flen, flim > "/dev/stderr"
                bad = 1
            }
            in_fn = 0
        }
    }
}
END {
    if (prev_file != "") {
        lim = file_limit(prev_file)
        if (prev_lines > lim) {
            printf "GOLDEN FAIL: G5 file bloat: %s has %d lines (ratchet limit %d)\n", prev_file, prev_lines, lim > "/dev/stderr"
            bad = 1
        }
    }
    exit bad
}
' compiler/src/*.core tools/*.core std/*.core examples/android_ui/*.core || FAIL=1
if [ "$FAIL" -eq 0 ]; then
    pass "G5: all files and functions respect anti-monster ratchet limits"
fi

# ---------------------------------------------------------------------------
# G6) No re-implemented raw byte helpers in tools/ & no stray sdup_report.json
# ---------------------------------------------------------------------------
RAW_DUP="$(grep -rnE '^(pub[[:space:]]+)?fn[[:space:]]+_?(rd8|wr8)[[:space:]]*\(' tools/*.core 2>/dev/null || true)"
if [ -n "$RAW_DUP" ]; then
    printf '%s\n' "$RAW_DUP" >&2
    fail "G6: duplicated _rd8/_wr8 helper in tools/ (use strata_common.rd_u8/wr_u8)"
else
    pass "G6: tools/ reuses strata_common.rd_u8/wr_u8 (no raw _rd8/_wr8 clones)"
fi
if [ -e "$ROOT/sdup_report.json" ]; then
    fail "G6: stray sdup_report.json left in repo root"
fi

# ---------------------------------------------------------------------------
# G7) Binary & asset size budgets
# ---------------------------------------------------------------------------
check_max_kb() {
    f="$1"
    max_kb="$2"
    sz_b="$(wc -c < "$f" | tr -d ' ')"
    sz_kb=$(( (sz_b + 1023) / 1024 ))
    if [ "$sz_kb" -gt "$max_kb" ]; then
        fail "G7: $f is ${sz_kb} KB (budget <= ${max_kb} KB)"
    fi
}
# 612 KB: 608 KB was the round-5 ceiling (+1.1 KB for the __mem_copy emitters), and round 8
# added ~1.2 KB: one target-aware write helper shared by the f64/[]u8 printers, the Windows
# `expect` panic path, honest `win_unsupported()` rejects (file I/O + syscall builtins that
# would otherwise emit a Linux `syscall` into a PE) and the PE32+ `.reloc` section that makes
# DYNAMIC_BASE/HIGH_ENTROPY_VA effective. Kept tight on purpose: bump only with a justification.
# v0.9.1: 630 654 B (616 KB, 87 B headroom) after Core 8 + review fixes; legacy in-memory
# REPL v3 (compiler/src/60_repl.core, 1 502 L) removed -> 588 406 B / 575 KB. The ceiling stays
# at 616 KB on purpose: the next work (silent-wrong-code fixes in 40_stmt_fn) needs room, and a
# ratchet nobody can move is not a ratchet. Bump only with a justification, as before.
# Core 8 (superblocks) on top of 612 KB: the `|>` chain lowering + implicit Outcome-tag
# propagation, `@rate` parsing with the E8020/E8021/E8024 checks, the Buffered/Dropped
# constructors, the tri-state `match` arms, the review fixes (mend stack, tag state machine,
# `fns.ret_tagged`) and `std.blocks`. Measured 630 654 B = 616 KB. Kept tight on purpose.
# v0.9.29 — świadoma zmiana polityki: **szybszy kod > mniejsza binarka**. Poprzednie rundy
# trzymały budżet `stratac` tak ciasno (616 KB przy 604 KB zmierzonych, 2 % zapasu), że każda
# optymalizacja (rozwijanie pętli, inline, szybszy dispatcher) zapalała G7 i zmuszała do wyboru
# „kod albo bramka". Budżet rośnie o 40 KB (616 -> 656 KB) i od teraz obowiązuje **reguła zapasu**:
# budżet musi mieć co najmniej 16 KB nad zmierzonym rozmiarem, inaczej G7 pada i trzeba podnieść
# budżet świadomie (albo zmniejszyć kod). Jedna liczba, jedno miejsce — patrz też `scripts/test.sh`.
# v0.9.100: +16 KB (656 -> 672 KB) na auto-wektoryzator pętli AVX2 (i64 AXPY + stream-sum:
# `matmul` 13.6 -> 8.6 ms, `memory_bw` 17.1 -> 10.8 ms); zapas 29 KB >= 16 KB.
# v0.9.x (win64-iat): +16 KB (672 -> 688 KB). Dynamiczny PE32+ Import Table (`extern "<DLL>" fn`,
# pe_ext_layout/pe_emit_ext, Win64 ABI lowering) + lowering file I/O na KERNEL32
# (CreateFileA/ReadFile/WriteFile/CloseHandle, pętla file_read_to) + parser importów w osobnym
# module 26_ext_imports.core. Zmierzone 678 616 B = 663 KB, zapas 25 KB >= 16 KB.
G7_STRATAC_KB=756
G7_STRATA_KB=368
G7_STRATA_PKG_KB=344
G7_RESERVE_KB=16
check_max_kb "$ROOT/build/stratac" "$G7_STRATAC_KB"
check_max_kb "$ROOT/build/strata" "$G7_STRATA_KB"
check_max_kb "$ROOT/build/strata-pkg" "$G7_STRATA_PKG_KB"
if [ -f "$ROOT/docs/assets/logo.png" ]; then
    check_max_kb "$ROOT/docs/assets/logo.png" 150
fi
# Reguła zapasu: budżet bez rezerwy to budżet, który pęknie przy następnej optymalizacji.
if [ -f "$ROOT/build/stratac" ]; then
    SA_B="$(wc -c < "$ROOT/build/stratac" | tr -d ' ')"
    SA_KB=$(( (SA_B + 1023) / 1024 ))
    SA_HEAD=$(( G7_STRATAC_KB - SA_KB ))
    if [ "$SA_HEAD" -lt "$G7_RESERVE_KB" ]; then
        fail "G7: stratac ma ${SA_KB} KB przy budżecie ${G7_STRATAC_KB} KB (zapas ${SA_HEAD} KB < ${G7_RESERVE_KB} KB) — podnieś budżet świadomie albo zmniejsz kod"
    fi
fi
if [ "$FAIL" -eq 0 ]; then
    pass "G7: size budgets respected (stratac ${SA_KB}K/${G7_STRATAC_KB}K, zapas ${SA_HEAD}K >= ${G7_RESERVE_KB}K; strata<=${G7_STRATA_KB}K, strata-pkg<=${G7_STRATA_PKG_KB}K, logo<=150K)"
fi

# ---------------------------------------------------------------------------
# G8) Doc internal link check (docs/*.md referenced from README.md & AGENTS.md)
# ---------------------------------------------------------------------------
for doc in $(grep -ohE 'docs/[A-Za-z0-9_/-]+\.md' README.md AGENTS.md 2>/dev/null | sort -u); do
    if [ ! -f "$ROOT/$doc" ]; then
        fail "G8: broken doc link '$doc' in README.md/AGENTS.md"
    fi
done
if [ "$FAIL" -eq 0 ]; then
    pass "G8: all docs/*.md links in README.md and AGENTS.md resolve"
fi

# ---------------------------------------------------------------------------
# G9) Release coverage: every binary `make bootstrap` produces must be packaged by
# .github/workflows/release.yml (it shipped 9 of 14 before round 8: strata-c67,
# strata-core-level, strata-lsp, strata-mcp and strata-repl never reached a release).
# ---------------------------------------------------------------------------
REL_YML="$ROOT/.github/workflows/release.yml"
if [ -f "$REL_YML" ]; then
    g9_bad=0
    for b in $(grep -oE 'build/strata[a-z0-9-]*' "$ROOT/Makefile" | sed 's|build/||' | sort -u); do
        case "$b" in
            strata-lsp|strata-mcp) ;;   # adapters, shipped as build/* only
        esac
        if [ ! -f "$ROOT/build/$b" ]; then continue; fi
        # must be in the packaging loop *and* in the published asset list
        loop_ok=0; asset_ok=0
        if grep -E "^ *for b in .*" "$REL_YML" | grep -qE "(^| )${b}( |;|$)"; then loop_ok=1; fi
        if grep -qxE " *dist/release/${b}-linux-x86_64" "$REL_YML"; then asset_ok=1; fi
        if [ "$loop_ok" -eq 0 ] || [ "$asset_ok" -eq 0 ]; then
            fail "G9: $b is built but not packaged in release.yml"
            g9_bad=1
        fi
    done
    if [ "$g9_bad" -eq 0 ]; then
        pass "G9: every built binary is packaged by release.yml"
    fi
fi

if [ "$FAIL" -ne 0 ]; then
    echo "=== GOLDEN RULES FAILED ===" >&2
    exit 1
fi
echo "=== GOLDEN RULES PASSED (9/9) ==="
