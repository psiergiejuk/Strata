# Real-world benchmarks — how to run them and how to read them

This directory holds the benchmarks that are meant to answer one question: on
real hardware, how does STRATA compare against what people actually use?

It is not a micro-benchmark suite. The workloads are `cpu_csv_etl` (parse and
aggregate a CSV stream), `cpu_kv_engine`, `cpu_json_stream`, `cpu_db_engine`,
`cpu_db_olap_join`, `cpu_transformer_block`, and eight GPU workloads
(`gpu_mlp_train`, `gpu_llm_decode`, `gpu_flash_attention`,
`gpu_transformer_prefill`, `gpu_sho_ingest`, `gpu_deep_net_train`,
`gpu_xlarge_net_train`, `gpu_large_net_train`). Every one of them prints a
checksum, and the comparators assert that the checksum matches STRATA's before
comparing any timing. A timing against a different result is not a comparison.

## Running

```sh
make bootstrap                                     # build/strata must exist
./scripts/bench_real.sh --print-jsonl > run.jsonl  # STRATA only, machine-readable
./scripts/bench_real.sh --check                    # compare against the log, fail on regression
```

`--print-jsonl` exists because the interesting machine is usually not the one
you are typing on. Run it there, copy the file back, and:

```sh
./scripts/bench_real.sh --import run.jsonl
```

Import accepts either the JSONL produced by `--print-jsonl` or the
`REAL_BENCH name=… backend=…` lines printed by `compare_external.py`.

## The three external baselines

`compare_external.py` runs STRATA against three sets of baselines. All three are
optional and all three degrade to `n/a` rather than failing the run.

| baseline | what it is | when it is skipped |
|---|---|---|
| C / Rust / Go | `-O2`, `-O3 -march=native`, `-O`, `go build` | toolchain missing |
| PyTorch | eager, plus `CUDAGraph` where the workload supports it | `import torch` fails |
| TensorFlow | eager and `tf.function` | `import tensorflow` fails |
| llama.cpp | `ggml` backend, CPU and CUDA variants | `/tmp/strata_llama_bench` absent or `g++` missing |

The llama.cpp harness is compiled from source embedded in
`compare_external.py` (`LLAMA_CPP_HARNESS`), linked against a prebuilt
`ggml` tree in `/tmp/strata_llama_bench`. That tree is not in this repository
and is not downloaded by any script here — it has to be built by hand.

The harness links three or four static libraries out of `build/ggml/src/`, and
**the CUDA one is optional**: `libggml.a`, `libggml-cpu.a` and `libggml-base.a`
are enough for it to run (three is the minimum it accepts). `libggml-cuda.a` is
only present when the build had `GGML_CUDA=ON`, which needs the CUDA toolkit's
`nvcc` — not just the driver. Kaggle has the driver and the runtime libraries
but no `nvcc`, so a CPU-only build is the one that works there.

Use **absolute paths** for every cmake call. A relative `-B build` resolves
against the current directory, and if the `cd` did not take effect — a shell
snippet pasted into a notebook cell, a `&&` chain that broke, a different
working directory than the prompt shows — cmake looks for `CMakeLists.txt`
where you are, not where the clone went, and reports:

```
CMake Error: The source directory "/kaggle/working/Strata" does not appear to
contain CMakeLists.txt.
```

That error says nothing about llama.cpp; it means the clone is not where the
build is looking. Check with `ls /tmp/strata_llama_bench/CMakeLists.txt` before
building.

CPU-only, which is what works on Kaggle:

```sh
git clone --depth 1 https://github.com/ggml-org/llama.cpp /tmp/strata_llama_bench
test -f /tmp/strata_llama_bench/CMakeLists.txt || echo "clone failed"
cmake -S /tmp/strata_llama_bench -B /tmp/strata_llama_bench/build -DCMAKE_BUILD_TYPE=Release
cmake --build /tmp/strata_llama_bench/build -j --target ggml ggml-base ggml-cpu
```

With CUDA, on a machine that has `nvcc`:

```sh
cmake -S /tmp/strata_llama_bench -B /tmp/strata_llama_bench/build \
      -DGGML_CUDA=ON -DCMAKE_BUILD_TYPE=Release
cmake --build /tmp/strata_llama_bench/build -j --target ggml ggml-base ggml-cpu ggml-cuda
```

The explicit `--target` list matters: building everything compiles the `llama-*`
example binaries too, which take considerably longer and are not what the
harness links against.

After the build, `ls /tmp/strata_llama_bench/build/ggml/src/` should show the
three libraries. Without them `bench_ml_llamacpp()` returns `None` and the
llama.cpp column stays `n/a` — which is a skip, not a failure.

The three workloads llama.cpp measures are the ones it can express:
`gpu_transformer_prefill`, `gpu_llm_decode`, `gpu_sho_ingest`. It does not do
training, so the six training workloads have no llama.cpp row.

## Reading the results: the host label is the whole game

Every row in `benchmark_log.jsonl` carries a `host` field, and `--check`
compares a new row only against rows with **the same host label**. That is what
makes a comparison meaningful, and it is also the easiest thing to get wrong:
two runs on one machine recorded under two different labels produce a log that
reads like two machines, and `--check` then compares each against nothing while
reporting success.

`bench_real.sh` derives the label as follows:

1. `--host NAME` if given.
2. otherwise, on a machine with an NVIDIA GPU, the label already used by any
   `cuda` or `vulkan` row in the log — so one machine keeps one name across runs.
3. otherwise, on such a machine with no prior GPU rows, `nvidia-gpu-host`.
4. otherwise, the raw `model name` string from `/proc/cpuinfo`.

Point 2 covers both GPU backends on purpose. It used to look only at `cuda`
rows, so on a machine with a GPU and no `--host`, `cpu` and `vulkan` rows got
`nvidia-gpu-host` while `cuda` rows kept the real label. Same machine, two
names — the exact split the lookup exists to prevent.

When importing `compare_external.py` output, the host label must match the one
the STRATA run used. `compare_external.py` prints the label it assumes:

```
HOST_LABEL Intel(R) Xeon(R) CPU @ 2.00GHz
IMPORT with: ./scripts/bench_real.sh --import <this-file> --host 'Intel(R) Xeon(R) CPU @ 2.00GHz'
```

Set `STRATA_BENCH_HOST` if the machine's label in the log differs from
`/proc/cpuinfo` (for example `Kaggle-Tesla-T4`):

```sh
STRATA_BENCH_HOST='Kaggle-Tesla-T4' python3 benchmarks/real/compare_external.py \
    | tee compare.txt
grep '^REAL_BENCH ' compare.txt > ext.txt
./scripts/bench_real.sh --import ext.txt --host 'Kaggle-Tesla-T4'
```

If `HOST_LABEL unknown` is printed, the label was not derivable and the imported
rows will not share a name with the STRATA rows. Pass `--host` explicitly to
both the STRATA run and the import.

## What the log can and cannot tell you

`benchmark_log.jsonl` mixes machines, and that is by design: it is an append-only
history, not a single measurement. To read a number out of it, filter by host
first, then by backend:

```sh
python3 - <<'PY'
import json
HOST = "Kaggle-Tesla-T4"
for line in open("benchmark_log.jsonl"):
    d = json.loads(line)
    if d["host"] == HOST and d["bench"] == "gpu_mlp_train":
        print(d["backend"], d["metric"], d["commit"])
PY
```

Comparing a `vulkan` row from one machine against a `cuda` row from another is
comparing two machines. The ratios in the README are all within one host label
for that reason.

Baselines in this tree are recorded from real runs, not synthesised. When a
number in the README disagrees with a fresh run, the fresh run is right and the
README is stale — `docs/CODE_REVIEW.md` tracks which numbers are known to need a
refresh.
