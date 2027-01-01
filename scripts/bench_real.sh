#!/bin/sh
# =============================================================================
# STRATA Real-World Benchmark Suite Runner & Regression Gate (Zero-Python, G1)
# =============================================================================
# Usage:
#   ./scripts/bench_real.sh                    # run all 8 & append to benchmark_log.jsonl
#   ./scripts/bench_real.sh --print-jsonl      # run all 8 & print JSONL to stdout (for copy-paste from Kaggle/remote)
#   ./scripts/bench_real.sh --import [file]    # import pasted JSONL or REAL_BENCH lines into benchmark_log.jsonl
#   ./scripts/bench_real.sh --check [--strict] # verify against last baseline (--strict fails on NEW/missing baseline)
#   ./scripts/bench_real.sh --gpu cuda|vulkan|none --max-regress 20 --host "Tesla T4" --commit abc1234
# =============================================================================
set -eu

ROOT="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
LOG="$ROOT/benchmark_log.jsonl"
STRATA="$ROOT/strata"
MODE="record"
GPU_MODE="auto"
MAX_REGRESS=20
STRICT=0
PRINT_JSONL=0
IMPORT_FILE=""
HOST_OVERRIDE=""
COMMIT_OVERRIDE=""

while [ $# -gt 0 ]; do
    case "$1" in
        --check) MODE="check" ;;
        --strict) STRICT=1 ;;
        --print-jsonl) PRINT_JSONL=1 ;;
        --import)
            MODE="import"
            if [ $# -ge 2 ] && [ "${2#--}" = "$2" ]; then
                IMPORT_FILE="$2"; shift
            fi
            ;;
        --gpu) GPU_MODE="$2"; shift ;;
        --max-regress) MAX_REGRESS="$2"; shift ;;
        --host) HOST_OVERRIDE="$2"; shift ;;
        --commit) COMMIT_OVERRIDE="$2"; shift ;;
        *) echo "usage: $0 [--check] [--strict] [--print-jsonl|--import [file]] [--gpu auto|cuda|vulkan|none] [--max-regress PCT] [--host NAME] [--commit SHA]" >&2; exit 2 ;;
    esac
    shift
done

# Host identity: the raw /proc/cpuinfo string is the default, but Kaggle reports
# "Intel(R) Xeon(R) CPU @ 2.00GHz" there while the GPU rows in benchmark_log.jsonl
# are recorded as "Kaggle-Tesla-T4" (set with --host). Two names for one machine
# split the history: --check would treat the new rows as a different host and
# compare them against nothing, and the log would read as two machines.
#
# When the machine has an NVIDIA GPU and no explicit --host was given, prefer the
# stable label that already exists in the log. This is a naming choice, not a
# measurement: the timing fields are untouched.
# Which label does this machine already use in the log?
#
# It is looked up ONCE, before any backend is known, because the label must not
# depend on the backend. The previous version looked up only cuda rows and then
# applied the result only to cuda rows: on a machine with an NVIDIA GPU and no
# --host, the `cpu` and `vulkan` rows got "nvidia-gpu-host" while the `cuda`
# rows kept "Kaggle-Tesla-T4". That is the same machine under two names, which
# is exactly the split this lookup exists to prevent - and --check then compares
# each backend against nothing, because no baseline shares its label.
#
# The lookup covers every GPU backend (`cuda`, `vulkan`), so whichever one has
# been recorded first supplies the name, and every row from this machine then
# agrees on it.
log_host_label() {
    awk '
        /"backend":"cuda"/ || /"backend":"vulkan"/ {
            if (match($0, /"host":"[^"]*"/)) {
                h = substr($0, RSTART + 8, RLENGTH - 9)
                print h
            }
        }
    ' "$LOG" 2>/dev/null | tail -1
}

if [ -n "$HOST_OVERRIDE" ]; then
    HOST_CPU="$HOST_OVERRIDE"
else
    HOST_CPU="$(awk -F: '/model name/{gsub(/^[ \t]+|[ \t]+$/, "", $2); gsub(/[ \t]+/, " ", $2); print $2; exit}' /proc/cpuinfo 2>/dev/null || uname -m)"
    if [ -e /dev/nvidiactl ] || [ -e /dev/nvidia0 ]; then
        EXISTING_GPU_HOST="$(log_host_label)"
        if [ -n "$EXISTING_GPU_HOST" ]; then
            HOST_CPU="$EXISTING_GPU_HOST"
        else
            HOST_CPU="nvidia-gpu-host"
        fi
    fi
fi
COMMIT="${COMMIT_OVERRIDE:-$(git -C "$ROOT" rev-parse --short HEAD 2>/dev/null || echo unknown)}"
TS="$(date -u +%Y-%m-%dT%H:%M:%SZ)"

if [ "$MODE" = "import" ]; then
    ADDED=0
    SKIPPED=0
    import_stream() {
        while IFS= read -r raw || [ -n "$raw" ]; do
            line="$(printf '%s' "$raw" | tr -d '\r')"
            case "$line" in
                '{"ts":'*'"bench":'*'}')
                    if [ -f "$LOG" ] && grep -Fqx "$line" "$LOG"; then
                        SKIPPED=$((SKIPPED + 1))
                    else
                        printf '%s\n' "$line" >> "$LOG"
                        ADDED=$((ADDED + 1))
                    fi
                    ;;
                'REAL_BENCH '*)
                    bn="$(printf '%s\n' "$line" | awk '{for(i=1;i<=NF;i++) if($i~/^name=/){sub(/^name=/,"",$i); print $i}}')"
                    bk="$(printf '%s\n' "$line" | awk '{for(i=1;i<=NF;i++) if($i~/^backend=/){sub(/^backend=/,"",$i); print $i}}')"
                    mu="$(printf '%s\n' "$line" | awk '{for(i=1;i<=NF;i++) if($i~/^median_us=/){sub(/^median_us=/,"",$i); print $i}}')"
                    pu="$(printf '%s\n' "$line" | awk '{for(i=1;i<=NF;i++) if($i~/^p95_us=/){sub(/^p95_us=/,"",$i); print $i}}')"
                    mt="$(printf '%s\n' "$line" | awk '{for(i=1;i<=NF;i++) if($i~/^metric=/){sub(/^metric=/,"",$i); print $i}}')"
                    un="$(printf '%s\n' "$line" | awk '{for(i=1;i<=NF;i++) if($i~/^unit=/){sub(/^unit=/,"",$i); print $i}}')"
                    ck="$(printf '%s\n' "$line" | awk '{for(i=1;i<=NF;i++) if($i~/^checksum=/){sub(/^checksum=/,"",$i); print $i}}')"
                    if [ -n "$bn" ] && [ -n "$bk" ] && [ "$bk" != "none" ] && [ -n "$mu" ]; then
                        jline="$(printf '{"ts":"%s","commit":"%s","host":"%s","backend":"%s","bench":"%s","median_us":%s,"p95_us":%s,"metric":%s,"unit":"%s","checksum":"%s"}' \
                            "$TS" "$COMMIT" "$HOST_CPU" "$bk" "$bn" "$mu" "${pu:-$mu}" "${mt:-0}" "${un:-ops/s}" "${ck:-0}")"
                        printf '%s\n' "$jline" >> "$LOG"
                        ADDED=$((ADDED + 1))
                    fi
                    ;;
            esac
        done
        echo "Imported $ADDED entry/entries into $LOG (skipped $SKIPPED duplicate(s))."
    }
    if [ -n "$IMPORT_FILE" ]; then
        import_stream < "$IMPORT_FILE"
    else
        import_stream
    fi
    exit 0
fi

if [ ! -x "$ROOT/build/strata" ]; then
    echo "bench_real: build/strata missing — run 'make bootstrap' first" >&2
    exit 1
fi

GPU_FLAG=""
if [ "$GPU_MODE" = "auto" ]; then
    if [ -e /dev/nvidiactl ] || [ -e /dev/nvidia0 ]; then
        GPU_FLAG="--cuda"
    else
        GPU_FLAG="--vulkan"
    fi
elif [ "$GPU_MODE" = "cuda" ]; then
    GPU_FLAG="--cuda"
elif [ "$GPU_MODE" = "vulkan" ]; then
    GPU_FLAG="--vulkan"
else
    GPU_FLAG=""
fi

CPU_BENCHES="cpu_csv_etl cpu_kv_engine cpu_json_stream cpu_db_engine cpu_db_olap_join cpu_transformer_block"
GPU_BENCHES="gpu_transformer_prefill gpu_llm_decode gpu_mlp_train gpu_sho_ingest gpu_deep_net_train gpu_large_net_train gpu_xlarge_net_train gpu_flash_attention"

TMP_BIN="$ROOT/build/real_bench_bin"
mkdir -p "$TMP_BIN"

FAILS=0
CHECKED=0
NEW_COUNT=0
SW_GPU=0
printf "\n=== STRATA Real-World Benchmark Suite (commit=%s, host=%s, gpu=%s, mode=%s) ===\n" "$COMMIT" "$HOST_CPU" "${GPU_FLAG:-none}" "$MODE"
printf "%-25s %-10s %10s %10s %14s %12s %s\n" "Benchmark" "Backend" "Median" "p95" "Throughput" "Checksum" "Status"
printf "%-25s %-10s %10s %10s %14s %12s %s\n" "-------------------------" "----------" "----------" "----------" "--------------" "------------" "------"

run_one() {
    bname="$1"
    extra_flag="$2"
    src="$ROOT/benchmarks/real/${bname}.core"
    bin="$TMP_BIN/${bname}"
    if [ -n "$extra_flag" ]; then
        "$STRATA" build "$extra_flag" "$src" -o "$bin" >/dev/null
    else
        "$STRATA" build "$src" -o "$bin" >/dev/null
    fi
    line="$("$bin" | grep '^REAL_BENCH ' | tail -n 1 || true)"
    if [ -z "$line" ]; then
        printf "%-25s %-8s %s\n" "$bname" "ERR" "no REAL_BENCH output"
        FAILS=$((FAILS + 1))
        return
    fi

    # Parse key=value fields via awk (zero Python)
    backend="$(printf '%s\n' "$line" | awk '{for(i=1;i<=NF;i++) if($i~/^backend=/){sub(/^backend=/,"",$i); print $i}}')"
    med_us="$(printf '%s\n' "$line" | awk '{for(i=1;i<=NF;i++) if($i~/^median_us=/){sub(/^median_us=/,"",$i); print $i}}')"
    p95_us="$(printf '%s\n' "$line" | awk '{for(i=1;i<=NF;i++) if($i~/^p95_us=/){sub(/^p95_us=/,"",$i); print $i}}')"
    metric="$(printf '%s\n' "$line" | awk '{for(i=1;i<=NF;i++) if($i~/^metric=/){sub(/^metric=/,"",$i); print $i}}')"
    unit="$(printf '%s\n' "$line" | awk '{for(i=1;i<=NF;i++) if($i~/^unit=/){sub(/^unit=/,"",$i); print $i}}')"
    chk="$(printf '%s\n' "$line" | awk '{for(i=1;i<=NF;i++) if($i~/^checksum=/){sub(/^checksum=/,"",$i); print $i}}')"

    if [ "$backend" = "none" ]; then
        printf "%-25s %-8s %10s %10s %14s %12s %s\n" "$bname" "skip" "-" "-" "-" "-" "SKIP"
        return
    fi

    if [ "$backend" = "vulkan-sw" ]; then
        SW_GPU=1
    fi

    med_ms="$(awk -v u="$med_us" 'BEGIN{printf "%.2f ms", u/1000.0}')"
    p95_ms="$(awk -v u="$p95_us" 'BEGIN{printf "%.2f ms", u/1000.0}')"
    status="OK"

    if [ "$MODE" = "check" ] && [ -f "$LOG" ]; then
        # External comparators (torch/tf) are NOT our own regression baseline.
        # They are third-party timings recorded next to ours for reference; a
        # change in them says nothing about STRATA. Comparing them against their
        # own previous run would flag a PyTorch release as a "STRATA regression".
        base_line=""
        case "$backend" in
            torch|tf) : ;;
            *) base_line="$(awk -v h="$HOST_CPU" -v bk="$backend" -v bn="$bname" '
            index($0, "\"host\":\"" h "\"") && index($0, "\"backend\":\"" bk "\"") && index($0, "\"bench\":\"" bn "\"") { last = $0 }
            END { print last }
        ' "$LOG")" ;;
        esac
        if [ -n "$base_line" ]; then
            CHECKED=$((CHECKED + 1))
            base_med="$(printf '%s\n' "$base_line" | sed -n 's/.*"median_us":\([0-9]*\).*/\1/p')"
            base_chk="$(printf '%s\n' "$base_line" | sed -n 's/.*"checksum":"\([^"]*\)".*/\1/p')"
            if [ -n "$base_chk" ] && [ "$base_chk" != "$chk" ] && [ "$bname" != "gpu_mlp_train" ] && [ "$bname" != "gpu_deep_net_train" ] && [ "$bname" != "gpu_large_net_train" ] && [ "$bname" != "gpu_xlarge_net_train" ]; then
                status="FAIL(chk)"
                FAILS=$((FAILS + 1))
            elif [ -n "$base_med" ] && [ "$base_med" -gt 0 ]; then
                pct="$(awk -v cur="$med_us" -v b="$base_med" 'BEGIN{printf "%.1f", ((cur - b) * 100.0) / b}')"
                bad="$(awk -v cur="$med_us" -v b="$base_med" -v lim="$MAX_REGRESS" 'BEGIN{print (cur > b * (1.0 + lim/100.0)) ? 1 : 0}')"
                if [ "$bad" -eq 1 ]; then
                    status="REGRESS(+${pct}%)"
                    FAILS=$((FAILS + 1))
                else
                    status="OK(${pct}%)"
                fi
            fi
        else
            NEW_COUNT=$((NEW_COUNT + 1))
            status="NEW"
            # Even on a new host, cross-host exact-int CPU checksums must still match!
            case "$bname" in
                cpu_csv_etl|cpu_kv_engine|cpu_json_stream|cpu_db_engine|cpu_db_olap_join)
                    any_line="$(awk -v bn="$bname" 'index($0, "\"bench\":\"" bn "\"") { last = $0 } END { print last }' "$LOG")"
                    any_chk="$(printf '%s\n' "$any_line" | sed -n 's/.*"checksum":"\([^"]*\)".*/\1/p')"
                    if [ -n "$any_chk" ] && [ "$any_chk" != "$chk" ]; then
                        status="FAIL(chk)"
                        FAILS=$((FAILS + 1))
                    elif [ -n "$any_chk" ]; then
                        status="NEW(chk=OK)"
                    fi
                    ;;
            esac
            if [ "$STRICT" -eq 1 ] && [ "$status" != "FAIL(chk)" ]; then
                status="FAIL(no-base)"
                FAILS=$((FAILS + 1))
            fi
        fi
    fi

    printf "%-25s %-10s %10s %10s %9s %-4s %12s %s\n" "$bname" "$backend" "$med_ms" "$p95_ms" "$metric" "$unit" "$chk" "$status"

    if [ "$MODE" = "record" ]; then
        jline="$(printf '{"ts":"%s","commit":"%s","host":"%s","backend":"%s","bench":"%s","median_us":%s,"p95_us":%s,"metric":%s,"unit":"%s","checksum":"%s"}' \
            "$TS" "$COMMIT" "$HOST_CPU" "$backend" "$bname" "$med_us" "$p95_us" "$metric" "$unit" "$chk")"
        if [ "$PRINT_JSONL" -eq 1 ]; then
            printf '%s\n' "$jline"
        else
            printf '%s\n' "$jline" >> "$LOG"
        fi
    fi
}

for b in $CPU_BENCHES; do
    run_one "$b" ""
done

if [ -n "$GPU_FLAG" ]; then
    for b in $GPU_BENCHES; do
        run_one "$b" "$GPU_FLAG"
    done
fi

if [ "$SW_GPU" -eq 1 ]; then
    printf "\nNOTE: software Vulkan (lavapipe/llvmpipe) detected — GPU timings are CPU-emulated (backend=vulkan-sw).\n" >&2
fi

if [ "$MODE" = "check" ]; then
    printf "\nBaseline check: matched %d, new %d (host='%s', max_regress=%d%%, strict=%d)\n" "$CHECKED" "$NEW_COUNT" "$HOST_CPU" "$MAX_REGRESS" "$STRICT"
    if [ "$CHECKED" -eq 0 ]; then
        printf "WARNING: 0 baselines matched host='%s' — no latency regression was checked (pass --strict to fail on missing baselines).\n" "$HOST_CPU" >&2
    fi
fi

if [ "$MODE" = "record" ] && [ "$PRINT_JSONL" -eq 0 ]; then
    printf "\nAppended results to %s\n" "$LOG"
fi

if [ "$FAILS" -gt 0 ]; then
    echo "FAIL: $FAILS benchmark(s) failed regression or checksum check!" >&2
    exit 1
fi
exit 0
