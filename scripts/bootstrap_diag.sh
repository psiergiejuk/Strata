#!/bin/sh
# Pure POSIX bootstrap runner & X-Ray failure diagnostics (G1: zero Python).
set -eu

LOG_DIR="build/bootstrap_logs"
mkdir -p "$LOG_DIR"

summary_append() {
    if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
        printf '%s\n' "$1" >> "$GITHUB_STEP_SUMMARY" 2>/dev/null || true
    fi
}

file_size() {
    if [ -f "$1" ]; then wc -c < "$1" | tr -d ' '; else echo "MISSING"; fi
}

file_sha256() {
    if [ ! -f "$1" ]; then
        echo "MISSING"
    elif command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$1" | awk '{print $1}'
    elif command -v shasum >/dev/null 2>&1; then
        shasum -a 256 "$1" | awk '{print $1}'
    else
        echo "unavailable"
    fi
}

elf_brief() {
    if [ ! -f "$1" ]; then
        echo "missing"
    elif command -v readelf >/dev/null 2>&1; then
        readelf -h "$1" 2>/dev/null | awk '/Class:|Machine:|Type:|Entry point/{gsub(/^[[:space:]]+/,""); printf "%s; ", $0}' || echo "non-ELF"
    else
        echo "readelf unavailable"
    fi
}

now_s() {
    date +%s 2>/dev/null || echo 0
}

dump_file() {
    label="$1"
    path="$2"
    max_lines="${3:-120}"
    if [ -s "$path" ]; then
        printf '%s\n' "--- $label ($(file_size "$path") B) ---" >&2
        head -n "$max_lines" "$path" >&2
        total_l="$(wc -l < "$path" | tr -d ' ')"
        if [ "$total_l" -gt "$max_lines" ]; then
            printf '%s\n' "... ($((total_l - max_lines)) more lines in $path)" >&2
        fi
    else
        printf '%s\n' "--- $label (empty) ---" >&2
    fi
}

run_diag_bundle() {
    stage="$1"
    compiler="$2"
    src="$3"
    out="$4"
    rc="$5"
    elapsed="$6"
    out_log="$7"
    err_log="$8"

    src_sz="$(file_size "$src")"
    comp_sz="$(file_size "$compiler")"
    out_sz="$(file_size "$out")"
    comp_sha="$(file_sha256 "$compiler")"
    src_sha="$(file_sha256 "$src")"

    {
        echo ""
        echo "=================================================================="
        echo "STRATA BOOTSTRAP DIAGNOSTIC REPORT — STAGE FAILED: $stage"
        echo "=================================================================="
        echo "Command : $compiler $src $out"
        echo "Exit    : $rc (elapsed: ${elapsed}s)"
        echo "Compiler: $compiler (size=${comp_sz} B, sha256=${comp_sha})"
        echo "          ELF: $(elf_brief "$compiler")"
        echo "Source  : $src (size=${src_sz} B, sha256=${src_sha})"
        echo "Output  : $out (size=${out_sz} B, exec=$( [ -x "$out" ] && echo yes || echo no ))"
        if [ -f "$out" ]; then
            echo "          ELF: $(elf_brief "$out")"
        fi
        if [ "$rc" -eq 0 ] && { [ "$out_sz" = "MISSING" ] || [ "$out_sz" = "0" ]; }; then
            echo "HINT    : Compiler exited 0 WITHOUT producing '$out'!"
            echo "          Check for silent source truncation (legacy bin/stratac caps src at 524288 B)"
            echo "          or early exit before file_open(out_path, \"wx\")."
        fi
        if [ "$src_sz" != "MISSING" ] && [ "$src_sz" -gt 524288 ]; then
            echo "WARN    : Source exceeds 524288 B (512 KiB) — legacy seed bin/stratac cannot read it untruncated!"
        fi
    } >&2

    dump_file "stdout ($out_log)" "$out_log" 80
    dump_file "stderr ($err_log)" "$err_log" 120

    if [ -x "$compiler" ]; then
        if [ -f "examples/exit42.core" ]; then
            echo "--- compiler self-probe: $compiler --check examples/exit42.core ---" >&2
            "$compiler" --check examples/exit42.core >"$LOG_DIR/${stage}_probe.out" 2>"$LOG_DIR/${stage}_probe.err" || true
            dump_file "probe stdout" "$LOG_DIR/${stage}_probe.out" 20
            dump_file "probe stderr" "$LOG_DIR/${stage}_probe.err" 20

            echo "--- compiler X-Ray: $compiler --xray examples/exit42.core ---" >&2
            "$compiler" --xray examples/exit42.core >"$LOG_DIR/${stage}_probe.xray" 2>&1 || true
            dump_file "probe xray" "$LOG_DIR/${stage}_probe.xray" 45
        fi

        if [ -f "$src" ]; then
            echo "--- source check: $compiler --check $src ---" >&2
            "$compiler" --check "$src" >"$LOG_DIR/${stage}_src_check.out" 2>"$LOG_DIR/${stage}_src_check.err" || true
            dump_file "src check stdout" "$LOG_DIR/${stage}_src_check.out" 40
            dump_file "src check stderr" "$LOG_DIR/${stage}_src_check.err" 80

            echo "--- source X-Ray: $compiler --xray $src ---" >&2
            "$compiler" --xray "$src" >"$LOG_DIR/${stage}_src.xray" 2>&1 || true
            dump_file "src xray" "$LOG_DIR/${stage}_src.xray" 60
        fi
    fi

    if command -v readelf >/dev/null 2>&1 && [ -f "$compiler" ]; then
        echo "--- readelf -lW $compiler ---" >&2
        readelf -lW "$compiler" 2>&1 | head -n 24 >&2 || true
    fi

    echo "--- workspace snapshot (build/) ---" >&2
    ls -lh build/ 2>&1 >&2 || true
    echo "==================================================================" >&2
    echo "Full logs saved under: $LOG_DIR/" >&2
    echo "==================================================================" >&2

    summary_append "### STRATA bootstrap failed at \`$stage\`"
    summary_append "- Command: \`$compiler $src $out\`"
    summary_append "- Exit code: \`$rc\` (${elapsed}s)"
    summary_append "- Compiler: \`$compiler\` (\`${comp_sz} B\`, sha256 \`${comp_sha}\`)"
    summary_append "- Source: \`$src\` (\`${src_sz} B\`, sha256 \`${src_sha}\`)"
    summary_append "- Output: \`$out\` (\`${out_sz} B\`)"
    if [ "$rc" -eq 0 ] && { [ "$out_sz" = "MISSING" ] || [ "$out_sz" = "0" ]; }; then
        summary_append "- **Hint:** exited \`0\` without writing output (possible silent input truncation or early exit)."
    fi
}

# Klasyfikacja awarii stage1 (v0.9.33): stary seed nie mówi „jestem za stary", tylko sypie
# kaskadą fałszywych `undeclared variable` — kompilatory sprzed v0.9.15 nie mają guardów tabel
# i po cichu rozjeżdżają pamięć. Zmierzone: 453 772 B źródła przechodzi, 462 253 B już nie.
# 0 = brak diagnozy, 2 = seed nie umie skompilować nawet 3 linii, 3 = seed za stary na to źródło.
classify_seed_failure() {
    seed="$1"
    src="$2"
    err_log="$3"
    smoke_src="$LOG_DIR/seed_smoke.core"
    printf 'fn smoke_fn() -> i64 { return 1 }\nprint("smoke={smoke_fn()}")\nexit(0)\n' > "$smoke_src"
    if ! "$seed" "$smoke_src" "$LOG_DIR/seed_smoke.bin" >"$LOG_DIR/seed_smoke.out" 2>"$LOG_DIR/seed_smoke.err"; then
        {
            echo ""
            echo "=================================================================="
            echo "error: SEED BINARY IS UNUSABLE — $seed cannot compile a 3-line program."
            echo "       seed: $(file_size "$seed") B  sha256=$(file_sha256 "$seed")"
            echo "       Rebuild or restore the compiler seed; nothing else can be diagnosed."
            echo "=================================================================="
        } >&2
        return 2
    fi
    if grep -q "undeclared variable" "$err_log" 2>/dev/null; then
        {
            echo ""
            echo "=================================================================="
            echo "error: STALE SEED — $seed cannot compile the current source."
            echo "       seed:   $(file_size "$seed") B  sha256=$(file_sha256 "$seed")"
            echo "       source: $(file_size "$src") B  sha256=$(file_sha256 "$src")"
            echo ""
            echo "       This is the seed's capacity, not a bug in the source: pre-v0.9.15 seeds"
            echo "       overflow their tables on sources above ~460 KB and then report a cascade"
            echo "       of bogus 'undeclared variable' errors. The same source compiles fine with"
            echo "       a compiler built one round earlier."
            echo ""
            echo "       Fix: refresh the seed with a newer build, e.g."
            echo "           ./build/stratac   ->   bin/stratac"
            echo "       (or 'make promote RELEASE=1' when cutting a release)."
            echo "=================================================================="
        } >&2
        return 3
    fi
    return 0
}

cmd="${1:-}"
shift || true

case "$cmd" in
    probe)
        src="$1"
        seed="$2"
        src_sz="$(file_size "$src")"
        src_l="$(wc -l < "$src" | tr -d ' ')"
        seed_sz="$(file_size "$seed")"
        echo "Seeding from $seed (size=${seed_sz} B, sha256=$(file_sha256 "$seed"))"
        echo "  source: $src (size=${src_sz} B, lines=${src_l}, sha256=$(file_sha256 "$src"))"
        echo "  seed ELF: $(elf_brief "$seed")"
        if [ "$src_sz" != "MISSING" ] && [ "$src_sz" -gt 524288 ]; then
            echo "WARNING: $src is ${src_sz} B (> 524288 B); legacy bin/stratac silently truncates above 512 KiB!" >&2
        fi
        if [ -x "$seed" ] && [ -f "examples/exit42.core" ]; then
            if ! "$seed" --check examples/exit42.core >"$LOG_DIR/seed_probe.out" 2>"$LOG_DIR/seed_probe.err"; then
                echo "ERROR: seed compiler failed --check on examples/exit42.core" >&2
                dump_file "seed probe stdout" "$LOG_DIR/seed_probe.out" 20
                dump_file "seed probe stderr" "$LOG_DIR/seed_probe.err" 40
                exit 1
            fi
            echo "  seed probe: $(head -n 1 "$LOG_DIR/seed_probe.out")"
        fi
        ;;

    stage)
        stage="$1"
        compiler="$2"
        src="$3"
        out="$4"
        out_log="$LOG_DIR/${stage}.out"
        err_log="$LOG_DIR/${stage}.err"
        rm -f "$out" "$out_log" "$err_log"
        t0="$(now_s)"
        set +e
        "$compiler" "$src" "$out" >"$out_log" 2>"$err_log"
        rc=$?
        set -e
        t1="$(now_s)"
        elapsed="$((t1 - t0))"

        if [ "$rc" -ne 0 ]; then
            run_diag_bundle "$stage" "$compiler" "$src" "$out" "$rc" "$elapsed" "$out_log" "$err_log"
            if [ "$stage" = "stage1" ]; then
                set +e
                classify_seed_failure "$compiler" "$src" "$err_log"
                cls=$?
                set -e
                if [ "$cls" -eq 2 ] || [ "$cls" -eq 3 ]; then exit 3; fi
            fi
            exit "$rc"
        fi
        if [ ! -s "$out" ]; then
            run_diag_bundle "$stage" "$compiler" "$src" "$out" "$rc" "$elapsed" "$out_log" "$err_log"
            echo "error: stage '$stage' exited 0 but did not produce non-empty '$out'" >&2
            exit 1
        fi
        if [ ! -x "$out" ]; then
            chmod +x "$out" 2>/dev/null || true
        fi
        if command -v readelf >/dev/null 2>&1; then
            if ! readelf -h "$out" >/dev/null 2>&1; then
                run_diag_bundle "$stage" "$compiler" "$src" "$out" "$rc" "$elapsed" "$out_log" "$err_log"
                echo "error: stage '$stage' produced non-ELF output '$out'" >&2
                exit 1
            fi
        fi
        printf '  [OK] %-14s %7s B  sha256=%.12s  (%ss)\n' "$stage" "$(file_size "$out")" "$(file_sha256 "$out")" "$elapsed"
        ;;

    seedcheck)
        # `bootstrap_diag.sh seedcheck <seed> <src>` — preflight seeda bez bootstrapu (używa test.sh):
        # najpierw realnie kompiluje <src> seedem, potem klasyfikuje porażkę (2 = seed martwy,
        # 3 = seed przestarzały / za mały na dzisiejsze źródło, 1 = inna przyczyna).
        seed_c="$1"
        src_c="$2"
        set +e
        "$seed_c" "$src_c" "$LOG_DIR/seedcheck.bin" >"$LOG_DIR/seedcheck.out" 2>"$LOG_DIR/seedcheck.err"
        sc_rc=$?
        set -e
        rm -f "$LOG_DIR/seedcheck.bin"
        if [ "$sc_rc" -eq 0 ]; then
            echo "seed check: $seed_c compiled $src_c — the seed is current"
            exit 0
        fi
        set +e
        classify_seed_failure "$seed_c" "$src_c" "$LOG_DIR/seedcheck.err"
        cls_c=$?
        set -e
        case "$cls_c" in
            2) exit 2 ;;
            3) exit 3 ;;
            *) echo "seed check: $seed_c failed (rc=$sc_rc) but is not a stale seed — see $LOG_DIR/seedcheck.err" >&2 ; exit 1 ;;
        esac
        ;;

    compare)
        bin_a="$1"
        bin_b="$2"
        if ! cmp -s "$bin_a" "$bin_b"; then
            {
                echo "=================================================================="
                echo "STRATA BOOTSTRAP FIXED-POINT MISMATCH"
                echo "=================================================================="
                echo "A: $bin_a (size=$(file_size "$bin_a") B, sha256=$(file_sha256 "$bin_a"))"
                echo "   ELF: $(elf_brief "$bin_a")"
                echo "B: $bin_b (size=$(file_size "$bin_b") B, sha256=$(file_sha256 "$bin_b"))"
                echo "   ELF: $(elf_brief "$bin_b")"
                echo "First 10 differing bytes (1-based offset, octal A, octal B):"
                cmp -l "$bin_a" "$bin_b" 2>&1 | head -n 10 || true
                echo "=================================================================="
            } >&2
            summary_append "### STRATA bootstrap fixed-point mismatch: \`$bin_a\` != \`$bin_b\`"
            exit 1
        fi
        printf '  [OK] %-14s byte-for-byte identical (%s B, sha256=%.12s)\n' "fixed-point" "$(file_size "$bin_b")" "$(file_sha256 "$bin_b")"
        ;;

    clean)
        rm -rf "$LOG_DIR"
        ;;

    *)
        echo "usage: $0 {probe|stage|compare|seedcheck|clean} ..." >&2
        exit 2
        ;;
esac
