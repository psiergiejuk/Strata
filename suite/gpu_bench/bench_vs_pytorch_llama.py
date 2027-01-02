#!/usr/bin/env python3
"""
Optional external benchmark runner: STRATA (--cuda / --vulkan) vs PyTorch vs llama.cpp (ggml).
Designed for Kaggle NVIDIA Tesla T4 (where PyTorch CUDA is preinstalled) and local Linux GPUs.

Usage:
  python3 suite/gpu_bench/bench_vs_pytorch_llama.py
  python3 suite/gpu_bench/bench_vs_pytorch_llama.py --build-llama   # also clones & builds llama.cpp ggml
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
STRATA_BIN = os.path.join(ROOT, "build", "strata")
BENCH_CORE = os.path.join(ROOT, "suite", "gpu_bench", "strata_gpu_bench.core")


def strata_exe():
    """`build/strata`, a jeśli go nie ma — toolchain z repo (`bin/strata`), żeby kolumna STRATA nie
    wychodziła pusta tylko dlatego, że nikt nie zrobił `make bootstrap` na świeżym klonie."""
    if os.path.exists(STRATA_BIN) and os.access(STRATA_BIN, os.X_OK):
        return STRATA_BIN
    fallback = os.path.join(ROOT, "bin", "strata")
    if os.path.exists(fallback) and os.access(fallback, os.X_OK):
        print(f"[STRATA] {STRATA_BIN} brak — używam toolchainu z repo: {fallback} "
              f"(pełny toolchain: make bootstrap)", flush=True)
        return fallback
    print(f"ERROR: {STRATA_BIN} not found and {fallback} is not executable. Run 'make bootstrap' first.",
          file=sys.stderr)
    return None


def parse_runtime(stdout):
    """Wyciągnij z banera runtime STRATA to, co decyduje o sensowności liczb.

    Baner wygląda tak (CUDA):
        STRATA GPU Runtime / Backend: CUDA (PTX 7.0 JIT) / Device: Tesla T4
        Device Type: DISCRETE_GPU (SM=40, CC=7.5) / Execution: HARDWARE
    a przy braku CUDA potrafi po cichu wybrać Vulkan na llvmpipe:
        STRATA Vulkan Runtime / Backend: Vulkan / Device: llvmpipe (LLVM 20.1.2, 256 bits)
        Device Type: CPU_FALLBACK / Execution: SOFTWARE_FALLBACK
    """
    info = {"runtime": None, "backend": None, "device": None, "device_type": None,
            "execution": None, "seen": False, "diag": []}
    for line in stdout.splitlines():
        line = line.strip()
        if line.startswith("CUDA_DIAG"):
            info["diag"].append(line)
            continue
        m = re.match(r"^(STRATA \w+ Runtime)$", line)
        if m:
            info["runtime"] = m.group(1)
            info["seen"] = True
            continue
        for key, pat in (("backend", r"^Backend:\s*(.+)$"), ("device", r"^Device:\s*(.+)$"),
                         ("device_type", r"^Device Type:\s*(.+)$"), ("execution", r"^Execution:\s*(.+)$")):
            m = re.match(pat, line)
            if m:
                info[key] = m.group(1).strip()
    return info


def check_runtime(info, allow_software):
    """Czy liczby z tego przebiegu wolno włożyć do tabeli? Zwraca True/False.

    Sens jest jeden: kolumna STRATA ma być mierzona na tym samym sprzęcie co kolumny PyTorch/llama.cpp.
    Vulkan na llvmpipe (SOFTWARE_FALLBACK) daje ~8 GFLOP/s i wygląda jak katastrofa wydajności,
    a jest tylko software'owym rasteryzerem — takie liczby nie mogą wejść do tabeli po cichu.
    """
    ok = True
    notes = []
    if not info["seen"]:
        notes.append("nie znalazłem banera runtime (STRATA ... Runtime) w wyjściu")
        ok = False
    backend = (info["backend"] or "").upper()
    execution = (info["execution"] or "").upper()
    dtype = (info["device_type"] or "").upper()
    if not (backend.startswith("CUDA") or "DISCRETE_GPU" in backend or "VULKAN" in backend):
        notes.append(f"backend to „{info['backend'] or '?'}”, nie CUDA/DISCRETE_GPU/Vulkan")
        ok = False
    if execution != "HARDWARE":
        notes.append(f"tryb wykonania to „{info['execution'] or '?'}”, nie HARDWARE")
        ok = False
    if "SOFTWARE" in dtype or "CPU" in dtype:
        notes.append(f"Device Type to „{info['device_type']}”")
        ok = False
    if ok:
        return True
    print("[STRATA] " + "=" * 72, file=sys.stderr)
    print("[STRATA] UWAGA: ten przebieg NIE jest na CUDA — liczby są nieporównywalne:", file=sys.stderr)
    for n in notes:
        print(f"[STRATA]   - {n}", file=sys.stderr)
    print("[STRATA]   Runtime: %s | Backend: %s | Device: %s | Device Type: %s | Execution: %s"
          % (info["runtime"], info["backend"], info["device"], info["device_type"], info["execution"]),
          file=sys.stderr)
    if allow_software:
        print("[STRATA] --allow-software: zostawiam liczby w tabeli, ale oznaczam je jako software.",
              file=sys.stderr)
        print("[STRATA] " + "=" * 72, file=sys.stderr)
        return True
    if info["diag"]:
        print("[STRATA] Strata sama mówi, gdzie utknął CUDA:", file=sys.stderr)
        for d in info["diag"][:4]:
            print(f"[STRATA]   {d}", file=sys.stderr)
    else:
        print("[STRATA] (uruchom `strata run --cuda suite/gpu_bench/cuda_diag.core` — wypisze etap initu)",
              file=sys.stderr)
    print("[STRATA] Kolumna STRATA zostanie pominięta (—). Co sprawdzić:", file=sys.stderr)
    print("[STRATA]   1) czy polecenie ma `--cuda` (ten skrypt je dodaje: strata run --cuda …)",
          file=sys.stderr)
    print("[STRATA]   2) czy proces widzi sterownik: `nvidia-smi` oraz `ldconfig -p | grep libcuda`",
          file=sys.stderr)
    print("[STRATA]   3) czy `STRATA_GPU`/`VK_ICD_FILENAMES` nie wymuszają Vulkanu", file=sys.stderr)
    print("[STRATA]   4) świeży toolchain: `make bootstrap`", file=sys.stderr)
    print("[STRATA]   5) `strata run --cuda suite/gpu_bench/cuda_diag.core` — etap initu + kod błędu", file=sys.stderr)
    print("[STRATA] Liczby z softwarowego fallbacku można obejrzeć: `--allow-software`.", file=sys.stderr)
    print("[STRATA] " + "=" * 72, file=sys.stderr)
    return False


def parse_strata_line(kv):
    """`klucz=wartość ...` z linii STRATA_GPU_RESULT -> (n, słownik z milisekundami).

    Wydzielone z `run_strata`, żeby self-test mógł sprawdzić przelicznik ns -> ms bez GPU.
    STRATA raportuje SUROWE nanosekundy na całą pętlę; na ms dzielimy dopiero tutaj
    (wcześniej STRATA dzieliła do µs liczbami całkowitymi i ucinała wynik).
    """
    n = int(kv["size"])
    it = int(kv["iters"])

    def ms(key):
        return float(kv.get(key, 0)) / 1e6 / it

    return n, {
        "iters": it,
        "warmup": int(kv.get("warmup", 0)),
        "gemm_ms": ms("gemm_into_ns"),
        "gemm_alloc_ms": ms("gemm_alloc_ns"),
        "fgelu_ms": ms("fgelu_into_ns"),
        "softmax_ms": ms("softmax_into_ns"),
        "softmax_alloc_ms": ms("softmax_alloc_ns"),
        "layernorm_ms": ms("layernorm_into_ns"),
        "ffn_ms": ms("ffn_into_ns"),
        "ffn_alloc_ms": ms("ffn_alloc_ns"),
        "fp16_ms": ms("fp16_into_ns"),
        "ewise_ms": ms("ewise_into_ns"),
        "upload_ms": ms("upload_ns"),
        "alloc_ms": ms("alloc_ns"),
        "gflops": float(kv.get("gemm_gflops_x10", 0)) / 10.0,
        "fp16_gflops": float(kv.get("fp16_gflops_x10", 0)) / 10.0,
        # These are read with .get() rather than kv[...] because a key can be
        # absent for two different reasons, and only one of them is an error:
        # the benchmark did not compute that checksum at all, or it computed a
        # value the regex could not parse. Indexing a missing key used to raise
        # KeyError out of the whole loop, which silently discarded BOTH result
        # sizes - the table showed a blank STRATA column for 512 and 1024 while
        # PyTorch and llama.cpp reported numbers, and the only clue was a
        # "BRAK WYNIKU" line that looked like a benchmark failure.
        "chk": {k[:-9]: int(v) for k, v in kv.items() if k.endswith("_chk_x1e3")},
        "err": {k[:-9]: int(v) for k, v in kv.items() if k.endswith("_err_x1e6")},
    }


def run_strata(allow_software=False):
    exe = strata_exe()
    if not exe:
        return {}
    cmd = [exe, "run", "--cuda", BENCH_CORE]
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    print(p.stdout, end="")
    if p.returncode != 0:
        print(p.stderr, file=sys.stderr)
        return {}
    runtime_info = parse_runtime(p.stdout)
    if not check_runtime(runtime_info, allow_software):
        # The rejection was printed to stderr, but this function captures stderr
        # into `p.stderr` and never prints it - so a rejected run produced an
        # empty result set and a table full of "BRAK WYNIKU", with the reason
        # for the rejection nowhere in the output. Print it here, where the
        # reader is looking.
        msg = (f"[STRATA] RUN ODRZUCONY — tabela będzie pusta dla STRATY: "
               f"backend={runtime_info.get('backend')!r} "
               f"execution={runtime_info.get('execution')!r} "
               f"device_type={runtime_info.get('device_type')!r} "
               f"device={runtime_info.get('device')!r} "
               f"(pass --allow-software to include it anyway)")
        print(msg, file=sys.stderr)
        print(msg)
        return {}
    results = {}
    for line in p.stdout.splitlines():
        if line.startswith("STRATA_GPU_RESULT"):
            kv = dict(re.findall(r"(\w+)=(-?[\d.]+)", line))
            n, parsed = parse_strata_line(kv)
            results[n] = parsed
        elif line.startswith("STRATA_GPU_ALLOC_FAIL"):
            # A missing row used to be indistinguishable from a missing
            # measurement: the table printed "—" and the reader had no way to
            # know whether STRATA was slow or never ran. These lines say which
            # size failed and on which allocation, so the table can say it too.
            kv = dict(re.findall(r"(\w+)=(-?[\d.]+)", line))
            n_raw = kv.get("size", "?")
            n = int(n_raw) if n_raw.lstrip("-").isdigit() else n_raw
            results.setdefault(n, {"alloc_fail": True, "detail": line})
    # Report the missing sizes explicitly, before the table, because a blank
    # column is otherwise read as a slow one.
    for n in (512, 1024):
        if n not in results:
            print(f"[STRATA] size={n}: NO RESULT LINE — benchmark did not report "
                  f"this size (see STRATA_GPU_ALLOC_FAIL / ALLOC_WARN above)")
    return results


def run_pytorch(warmup=32):
    try:
        import torch
        import torch.nn.functional as F
    except ImportError:
        print("\n[PyTorch] not installed (pip install torch — preinstalled on Kaggle).")
        return {}, "N/A"

    use_cuda = torch.cuda.is_available()
    dev = torch.device("cuda" if use_cuda else "cpu")
    dev_name = torch.cuda.get_device_name(0) if use_cuda else f"CPU ({torch.get_num_threads()}T)"
    print(f"\n--- PyTorch {torch.__version__} ({dev_name}) ---")

    def sync():
        if use_cuda:
            torch.cuda.synchronize()

    results = {}
    for n, iters in [(512, 20), (1024, 10)]:
        torch.manual_seed(11 + n)
        # Ta sama skala i rozkład co STRATA (`rand_uniform_2d(n, n, seed, 0.5)`), żeby softmaxy
        # i błędy numeryczne były porównywalne między backendami.
        A = torch.rand(n, n, device=dev, dtype=torch.float32) * 0.5
        B = torch.rand(n, n, device=dev, dtype=torch.float32) * 0.5
        W2 = torch.rand(n, n, device=dev, dtype=torch.float32) * 0.5
        gamma = torch.ones(n, device=dev, dtype=torch.float32)
        beta = torch.zeros(n, device=dev, dtype=torch.float32)

        # Warmup — TA SAMA liczba iteracji co STRATA (BENCH_WARMUP=32 w strata_gpu_bench.core).
        # Trzy iteracje nie podnoszą zegara T4 z P8 do P0, więc wcześniej PyTorch mierzył
        # na wolniejszym taktowaniu, a STRATA na rozgrzanym.
        for _ in range(warmup):
            c = A @ B
            h = F.gelu(c, approximate="tanh")
            _ = F.softmax(c, dim=-1)
            _ = F.layer_norm(A, (n,), gamma, beta, eps=1e-5)
        sync()

        C_out = torch.empty(n, n, device=dev, dtype=torch.float32)
        E_out = torch.empty(n, n, device=dev, dtype=torch.float32)

        def bench(fn):
            t0 = time.perf_counter()
            for _ in range(iters):
                fn()
            sync()
            return (time.perf_counter() - t0) * 1000.0 / iters

        # Tryb "alloc" = domyślny PyTorch (nowy tensor na każdą iterację).
        # Tryb "into" = zapis do prealokowanego bufora (`out=`), czyli to, co STRATA robi w `*_into`.
        # Bez tego porównania tabela zestawiała jabłka z gruszkami.
        gemm_ms = bench(lambda: A @ B)
        gemm_into_ms = bench(lambda: torch.matmul(A, B, out=C_out))
        fgelu_ms = bench(lambda: F.gelu(A @ B, approximate="tanh"))
        sm_ms = bench(lambda: F.softmax(A, dim=-1))
        ln_ms = bench(lambda: F.layer_norm(A, (n,), gamma, beta, eps=1e-5))
        ffn_ms = bench(
            lambda: F.softmax(
                F.gelu(F.layer_norm(A, (n,), gamma, beta, eps=1e-5) @ B, approximate="tanh") @ W2,
                dim=-1,
            )
        )
        ewise_ms = bench(lambda: torch.add(A, B, out=E_out))
        alloc_ms = bench(lambda: torch.empty(n, n, device=dev, dtype=torch.float32).fill_(0.0))

        # Weryfikacja: GEMM kontra referencja f64 na CPU (ten sam fragment 128x128 co STRATA,
        # z pełnym wymiarem wewnętrznym k=0..n) + suma wiersza softmaxu = 1 + sumy kontrolne.
        sub = 128
        ref = (A[:sub, :].double().cpu() @ B[:, :sub].double().cpu()).float()
        got = (A @ B)[:sub, :sub].float().cpu()
        err_gemm = int(round(float((got - ref).abs().max()) * 1e6))
        sm_full = F.softmax(A, dim=-1)
        err_sm = int(round(float((sm_full.sum(dim=-1) - 1.0).abs().max()) * 1e6))
        ffn_out = F.softmax(
            F.gelu(F.layer_norm(A, (n,), gamma, beta, eps=1e-5) @ B, approximate="tanh") @ W2, dim=-1
        )
        err_ffn = int(round(float((ffn_out.sum(dim=-1) - 1.0).abs().max()) * 1e6))
        chk = {
            "gemm": int(round(float((A @ B).double().sum()) * 1000.0)),
            "softmax": int(round(float(sm_full.double().sum()) * 1000.0)),
            "ffn": int(round(float(ffn_out.double().sum()) * 1000.0)),
        }
        A16 = A.half() if use_cuda else A
        B16 = B.half() if use_cuda else B
        if use_cuda:
            for _ in range(warmup):
                _ = A16 @ B16
            sync()
        fp16_ms = bench(lambda: A16 @ B16) if use_cuda else 0.0
        fp16_gflops = ((2.0 * n * n * n) / (fp16_ms * 1e-3) / 1e9) if fp16_ms > 0 else 0.0
        gflops = (2.0 * n * n * n) / (gemm_ms * 1e-3) / 1e9
        results[n] = {
            "iters": iters,
            "warmup": warmup,
            "gemm_ms": gemm_ms,
            "gemm_alloc_ms": gemm_ms,
            "gemm_into_ms": gemm_into_ms,
            "fgelu_ms": fgelu_ms,
            "softmax_ms": sm_ms,
            "softmax_alloc_ms": sm_ms,
            "layernorm_ms": ln_ms,
            "ffn_ms": ffn_ms,
            "ffn_alloc_ms": ffn_ms,
            "ewise_ms": ewise_ms,
            "alloc_ms": alloc_ms,
            "fp16_ms": fp16_ms,
            "gflops": gflops,
            "fp16_gflops": fp16_gflops,
            "chk": chk,
            "err": {"gemm": err_gemm, "softmax": err_sm, "ffn": err_ffn},
        }
        print(
            f"PYTORCH_RESULT size={n} gemm={gemm_ms:.3f}ms ({gflops:.1f} GFLOP/s) "
            f"fp16={fp16_ms:.3f}ms ({fp16_gflops:.1f} GFLOP/s) "
            f"gemm_into={gemm_into_ms:.3f}ms fgelu={fgelu_ms:.3f}ms softmax={sm_ms:.3f}ms "
            f"layernorm={ln_ms:.3f}ms ffn={ffn_ms:.3f}ms ewise={ewise_ms:.3f}ms alloc={alloc_ms:.3f}ms "
            f"warmup={warmup} chk_gemm={chk['gemm']} err_gemm_x1e6={err_gemm} err_sm_x1e6={err_sm} err_ffn_x1e6={err_ffn}"
        )
    return results, f"PyTorch ({'CUDA' if use_cuda else 'CPU'})"


GGML_BENCH_CPP = r"""
#include "ggml.h"
#include "ggml-backend.h"
#include "ggml-cpu.h"
#ifdef GGML_USE_CUDA
#include "ggml-cuda.h"
#endif
#include <chrono>
#include <cstdio>
#include <vector>

static double bench_graph(ggml_backend_t backend, ggml_cgraph * gf, int iters) {
    ggml_backend_graph_compute(backend, gf);
    ggml_backend_synchronize(backend);
    auto t0 = std::chrono::steady_clock::now();
    for (int i = 0; i < iters; ++i) ggml_backend_graph_compute(backend, gf);
    ggml_backend_synchronize(backend);
    auto t1 = std::chrono::steady_clock::now();
    return std::chrono::duration<double, std::milli>(t1 - t0).count() / iters;
}

static void run_size(ggml_backend_t backend, int n, int iters) {
    auto run_op = [&](int mode) -> double {
        struct ggml_init_params p = { 64 * 1024 * 1024, nullptr, true };
        ggml_context * ctx = ggml_init(p);
        ggml_tensor * a = ggml_new_tensor_2d(ctx, GGML_TYPE_F32, n, n);
        ggml_tensor * b = ggml_new_tensor_2d(ctx, GGML_TYPE_F32, n, n);
        ggml_tensor * w2 = ggml_new_tensor_2d(ctx, GGML_TYPE_F32, n, n);
        ggml_tensor * out = nullptr;
        if (mode == 0) out = ggml_mul_mat(ctx, b, a);
        else if (mode == 1) out = ggml_gelu(ctx, ggml_mul_mat(ctx, b, a));
        else if (mode == 2) out = ggml_soft_max(ctx, a);
        else if (mode == 3) out = ggml_norm(ctx, a, 1e-5f);
        else {
            ggml_tensor * ln = ggml_norm(ctx, a, 1e-5f);
            ggml_tensor * h = ggml_gelu(ctx, ggml_mul_mat(ctx, b, ln));
            ggml_tensor * c = ggml_mul_mat(ctx, w2, h);
            out = ggml_soft_max(ctx, c);
        }
        ggml_cgraph * gf = ggml_new_graph(ctx);
        ggml_build_forward_expand(gf, out);
        ggml_backend_buffer_t buf = ggml_backend_alloc_ctx_tensors(ctx, backend);
        std::vector<float> z(n * n, 0.01f);
        ggml_backend_tensor_set(a, z.data(), 0, z.size() * sizeof(float));
        ggml_backend_tensor_set(b, z.data(), 0, z.size() * sizeof(float));
        ggml_backend_tensor_set(w2, z.data(), 0, z.size() * sizeof(float));
        double ms = bench_graph(backend, gf, iters);
        ggml_backend_buffer_free(buf);
        ggml_free(ctx);
        return ms;
    };
    double gemm = run_op(0), fgelu = run_op(1), sm = run_op(2), ln = run_op(3), ffn = run_op(4);
    double gflops = (2.0 * n * n * n) / (gemm * 1e-3) / 1e9;
    std::printf("LLAMA_RESULT size=%d gemm=%.3f fgelu=%.3f softmax=%.3f layernorm=%.3f ffn=%.3f gflops=%.1f\n",
                n, gemm, fgelu, sm, ln, ffn, gflops);
}

int main() {
    ggml_backend_t backend = nullptr;
#ifdef GGML_USE_CUDA
    backend = ggml_backend_cuda_init(0);
#endif
    if (!backend) backend = ggml_backend_cpu_init();
    std::printf("--- llama.cpp ggml (%s) ---\n", ggml_backend_name(backend));
    run_size(backend, 512, 20);
    run_size(backend, 1024, 10);
    ggml_backend_free(backend);
    return 0;
}
"""


def run_llama(build_llama: bool):
    if not build_llama:
        print("\n[llama.cpp] skipped (pass --build-llama to clone & benchmark llama.cpp ggml).")
        return {}, "llama.cpp (skipped)"
    work = os.path.join(tempfile.gettempdir(), "strata_llama_bench")
    repo = os.path.join(work, "llama.cpp")
    bdir = os.path.join(work, "build")
    os.makedirs(work, exist_ok=True)
    if not os.path.exists(repo):
        print("\n[llama.cpp] cloning shallow copy into /tmp/strata_llama_bench ...")
        subprocess.run(
            ["git", "clone", "--depth", "1", "https://github.com/ggml-org/llama.cpp.git", repo],
            check=True,
        )
    has_nvcc = shutil.which("nvcc") is not None
    cmake_args = [
        "cmake", "-S", repo, "-B", bdir, "-DCMAKE_BUILD_TYPE=Release",
        "-DLLAMA_BUILD_TESTS=OFF", "-DLLAMA_BUILD_EXAMPLES=OFF", "-DBUILD_SHARED_LIBS=OFF",
    ]
    cuda_drv_lib = None
    if has_nvcc:
        cmake_args += [
            "-DGGML_CUDA=ON",
            "-DGGML_CUDA_FA=OFF",
            "-DCMAKE_CUDA_ARCHITECTURES=75",
        ]
        for cand in [
            "/usr/local/nvidia/lib64/libcuda.so.1",
            "/usr/lib/x86_64-linux-gnu/libcuda.so.1",
            "/usr/local/cuda/lib64/stubs/libcuda.so",
            "/usr/local/cuda/targets/x86_64-linux/lib/stubs/libcuda.so",
        ]:
            if os.path.exists(cand):
                cuda_drv_lib = cand
                cmake_args.append(f"-DCUDA_cuda_driver_LIBRARY={cand}")
                break
    subprocess.run(cmake_args, check=True)
    subprocess.run(["cmake", "--build", bdir, "--target", "ggml", "-j", "2"], check=True)

    src = os.path.join(work, "bench_ggml.cpp")
    exe = os.path.join(work, "bench_ggml")
    with open(src, "w") as f:
        f.write(GGML_BENCH_CPP)

    inc = [f"-I{repo}/ggml/include", f"-I{repo}/ggml/src"]
    libs = []
    for root_d, _, files in os.walk(bdir):
        for fn in files:
            if fn.startswith("libggml") and fn.endswith(".a"):
                libs.append(os.path.join(root_d, fn))
    cxx = ["g++", "-O3", "-fopenmp", "-std=c++17", src, "-o", exe] + inc + ["-Wl,--start-group"] + libs + ["-Wl,--end-group", "-lpthread", "-lm", "-ldl"]
    if has_nvcc:
        cxx.insert(1, "-DGGML_USE_CUDA")
        cxx += ["-L/usr/local/cuda/lib64", "-lcudart", "-lcublas", "-lcublasLt"]
        if os.path.exists("/usr/lib/x86_64-linux-gnu/libnccl.so"):
            cxx.append("-lnccl")
        cxx.append(cuda_drv_lib if cuda_drv_lib else "-lcuda")
    subprocess.run(cxx, check=True)
    p = subprocess.run([exe], capture_output=True, text=True, check=True)
    print(p.stdout, end="")
    results = {}
    for line in p.stdout.splitlines():
        if line.startswith("LLAMA_RESULT"):
            kv = dict(re.findall(r"(\w+)=(-?[\d.]+)", line))
            n = int(kv["size"])
            results[n] = {
                "gemm_ms": float(kv["gemm"]),
                "fgelu_ms": float(kv["fgelu"]),
                "softmax_ms": float(kv["softmax"]),
                "layernorm_ms": float(kv["layernorm"]),
                "ffn_ms": float(kv["ffn"]),
                "gflops": float(kv["gflops"]),
            }
    return results, f"llama.cpp ({'CUDA' if has_nvcc else 'CPU'})"


def _ms(res, n, key):
    if n not in res or key not in res[n] or not res[n][key]:
        return "—"
    return f"{res[n][key]:.3f} ms"


def print_table(strata_res, torch_res, torch_label, llama_res, llama_label):
    print("\n================ COMPARISON TABLE (lower ms is better) ================")
    print("Każdy wiersz porównuje TEN SAM tryb alokacji po obu stronach:")
    print("  into = zapis do prealokowanego bufora (`*_into` / `out=` w PyTorch)")
    print("  alloc = nowy tensor na każdą iterację (domyślne PyTorch)")
    print("  †     = PyTorch nie ma wariantu `out=` dla tej operacji; po jego stronie jest alloc,")
    print("          po stronie STRATY into — różnicę widać w wierszu „allocation overhead”.")
    for n in (512, 1024):
        print(f"\n### {n}x{n} f32")
        _s = strata_res.get(n, {})
        if _s.get("alloc_fail"):
            print("  STRATA: ALKACJA NIE POWIODŁA SIĘ — ten rozmiar nie został zmierzony")
            print(f"  {_s.get('detail', '')}")
        elif not _s:
            print("  STRATA: BRAK WYNIKU — benchmark nie wydrukował tego rozmiaru")
        it_s = _s.get("iters", "?")
        it_t = torch_res.get(n, {}).get("iters", "?")
        print(f"_iters: STRATA {it_s}, PyTorch {it_t}; warmup: "
              f"STRATA {strata_res.get(n, {}).get('warmup', '?')}, PyTorch {torch_res.get(n, {}).get('warmup', '?')}_")
        print(f"| Op (tryb) | STRATA GPU | {torch_label} | {llama_label} |")
        print("|---|---:|---:|---:|")
        rows = [
            ("GEMM (alloc)", "gemm_alloc_ms", "gemm_alloc_ms", "gemm_ms"),
            ("GEMM (into)", "gemm_ms", "gemm_into_ms", "gemm_ms"),
            ("Fused GEMM+GELU (into †)", "fgelu_ms", "fgelu_ms", "fgelu_ms"),
            ("Softmax (alloc)", "softmax_alloc_ms", "softmax_alloc_ms", "softmax_ms"),
            ("Softmax (into †)", "softmax_ms", "softmax_alloc_ms", "softmax_ms"),
            ("LayerNorm (into †)", "layernorm_ms", "layernorm_ms", "layernorm_ms"),
            ("Full FFN Block, 4 ops (alloc)", "ffn_alloc_ms", "ffn_alloc_ms", "ffn_ms"),
            ("Full FFN Block, 4 ops (into †)", "ffn_ms", "ffn_alloc_ms", "ffn_ms"),
            ("Elementwise add (into)", "ewise_ms", "ewise_ms", "ewise_ms"),
            ("allocation overhead (empty+free, 1 bufor)", "alloc_ms", "alloc_ms", "alloc_ms"),
        ]
        for label, sk, tk, lk in rows:
            s = _ms(strata_res, n, sk)
            t = _ms(torch_res, n, tk)
            l = _ms(llama_res, n, lk) if lk else "—"
            print(f"| {label} | {s} | {t} | {l} |")
        sg = f"{strata_res[n]['gflops']:.1f} GFLOP/s" if n in strata_res else "—"
        tg = f"{torch_res[n]['gflops']:.1f} GFLOP/s" if n in torch_res else "—"
        lg = f"{llama_res[n]['gflops']:.1f} GFLOP/s" if n in llama_res else "—"
        print(f"| **FP32 GEMM throughput** | **{sg}** | **{tg}** | **{lg}** |")
        s16 = f"{strata_res[n]['fp16_ms']:.3f} ms ({strata_res[n]['fp16_gflops']:.1f} GF/s)" if n in strata_res and strata_res[n].get("fp16_ms", 0) > 0 else "—"
        t16 = f"{torch_res[n]['fp16_ms']:.3f} ms ({torch_res[n]['fp16_gflops']:.1f} GF/s)" if n in torch_res and torch_res[n].get("fp16_ms", 0) > 0 else "—"
        print(f"| **FP16 Tensor Core GEMM** | **{s16}** | **{t16}** | — |")

    # --- Weryfikacja poprawności: bez tego "szybciej" mogło znaczyć "liczy śmieci".
    print("\n================ CORRECTNESS VERIFICATION (max error * 1e6) ================")
    print("GEMM: |GPU - referencja f64 na CPU| na fragmencie 128x128. Softmax/FFN: |suma wiersza - 1|.")
    print("| Op | STRATA | PyTorch | werdykt |")
    print("|---|---:|---:|---|")
    for n in (512, 1024):
        for op, label in [("gemm", "GEMM"), ("softmax", "Softmax"), ("ffn", "Full FFN")]:
            s = strata_res.get(n, {}).get("err", {}).get(op)
            t = torch_res.get(n, {}).get("err", {}).get(op)
            if s is None and t is None:
                continue
            worst = max([v for v in (s, t) if v is not None])
            verdict = "OK" if worst <= 1000 else "PODEJRZANE — sprawdź jądro"
            sv = "—" if s is None else str(s)
            tv = "—" if t is None else str(t)
            print(f"| {n}x{n} {label} | {sv} | {tv} | {verdict} |")
    print("\nSumy kontrolne (`*_chk_x1e3`, suma elementów * 1000) są liczone PER BACKEND — STRATA")
    print("i PyTorch generują dane z różnych RNG, więc ich równość nie jest wymagana; służą do")
    print("wykrycia, że któraś strona policzyła inny rozmiar/inną liczbę iteracji.")
    for n in (512, 1024):
        s = strata_res.get(n, {}).get("chk")
        t = torch_res.get(n, {}).get("chk")
        if s and t:
            print(f"  {n}x{n}: STRATA gemm={s.get('gemm')} softmax={s.get('softmax')} ffn={s.get('ffn')} | "
                  f"PyTorch gemm={t.get('gemm')} softmax={t.get('softmax')} ffn={t.get('ffn')}")


SAMPLE_LINE = (
    "STRATA_GPU_RESULT size=512 iters=20 warmup=32 gemm_into_ns=40000000 gemm_alloc_ns=60000000 "
    "fgelu_into_ns=50000000 softmax_into_ns=8000000 softmax_alloc_ns=12000000 layernorm_into_ns=9000000 "
    "ffn_into_ns=120000000 ffn_alloc_ns=180000000 fp16_into_ns=20000000 ewise_into_ns=4000000 "
    "upload_ns=1000000 alloc_ns=2000000 gemm_chk_x1e3=123456789 softmax_chk_x1e3=512123 "
    "ffn_chk_x1e3=512456 gemm_err_x1e6=3 softmax_err_x1e6=1 ffn_err_x1e6=2 gemm_gflops_x10=67 "
    "fp16_gflops_x10=134"
)


def self_test():
    """Bramka bez GPU: parser i tabela muszą działać, a ns -> ms musi się zgadzać.

    Uruchamiane z `scripts/test.sh`, żeby zmiana formatu linii STRATA_GPU_RESULT nie
    rozjechała po cichu runnera (wcześniej parser czytał `*_us`, więc każda zmiana
    jednostek przechodziła niezauważona do momentu ręcznego uruchomienia na GPU).
    """
    import re as _re
    # The same pattern run_strata uses, including the optional minus. A checksum
    # is a sum of the result buffer, so it can be negative; the earlier pattern
    # here and in the runner was `[\d.]+`, which dropped the sign and then lost
    # the key entirely, so `kv["gemm_chk_x1e3"]` raised KeyError out of the
    # parsing loop and both result sizes disappeared from the table.
    kv = dict(_re.findall(r"(\w+)=(-?[\d.]+)", SAMPLE_LINE))
    n, r = parse_strata_line(kv)
    assert n == 512, n
    assert r["iters"] == 20 and r["warmup"] == 32, r
    assert abs(r["gemm_ms"] - 2.0) < 1e-9, r["gemm_ms"]        # 40 ms / 20 iteracji
    assert abs(r["gemm_alloc_ms"] - 3.0) < 1e-9, r["gemm_alloc_ms"]
    assert abs(r["gflops"] - 6.7) < 1e-9, r["gflops"]
    assert r["chk"]["gemm"] == 123456789 and r["err"]["gemm"] == 3, (r["chk"], r["err"])
    # A negative checksum must survive parsing. The real T4 output had
    # gemm_chk_x1e3=-344100944, and a pattern without the minus sign dropped the
    # key, which took the whole STRATA column with it.
    kv_neg = dict(_re.findall(r"(\w+)=(-?[\d.]+)",
                              "STRATA_GPU_RESULT size=512 iters=20 gemm_chk_x1e3=-344100944"))
    _, r_neg = parse_strata_line(kv_neg)
    assert r_neg["chk"]["gemm"] == -344100944, r_neg["chk"]
    # Kolejność kluczy w linii nie ma znaczenia (dict), ale brak `iters` musi być głośny.
    try:
        parse_strata_line({"size": "512"})
        raise SystemExit("FAIL: brak `iters` przeszedł bez błędu")
    except KeyError:
        pass
    torch_res = {512: dict(r)}
    torch_res[512].update({"gemm_into_ms": 2.5, "gemm_alloc_ms": 3.2, "wise": 0})
    print("self-test: parser + tabela")
    print_table({512: r}, torch_res, "PyTorch (fake)", {}, "llama.cpp (fake)")
    print("SELF-TEST OK")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--build-llama", action="store_true", help="Clone & build llama.cpp ggml in /tmp")
    ap.add_argument("--allow-software", action="store_true",
                     help="nie odrzucaj liczb STRATA z fallbacku software (Vulkan/llvmpipe)")
    ap.add_argument("--self-test", action="store_true",
                     help="sprawdź parser i tabelę bez GPU (bramka w scripts/test.sh)")
    args = ap.parse_args()
    if args.self_test:
        self_test()
        return
    s_res = run_strata(args.allow_software)
    # Liczbę rozgrzewek bierzemy Z WYNIKU STRATY, żeby oba pomiary nie mogły się rozjechać
    # (wcześniej: STRATA 32, PyTorch 3).
    warmup = 32
    for r in s_res.values():
        if r.get("warmup"):
            warmup = r["warmup"]
            break
    t_res, t_lbl = run_pytorch(warmup)
    l_res, l_lbl = run_llama(args.build_llama)
    print_table(s_res, t_res, t_lbl, l_res, l_lbl)


if __name__ == "__main__":
    main()
