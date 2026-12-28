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
    if not backend.startswith("CUDA"):
        notes.append(f"backend to „{info['backend'] or '?'}”, nie CUDA")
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
    if not check_runtime(parse_runtime(p.stdout), allow_software):
        return {}
    results = {}
    for line in p.stdout.splitlines():
        if line.startswith("STRATA_GPU_RESULT"):
            kv = dict(re.findall(r"(\w+)=([\d.]+)", line))
            n = int(kv["size"])
            results[n] = {
                "gemm_ms": float(kv["gemm_us"]) / 1000.0,
                "fgelu_ms": float(kv["fgelu_us"]) / 1000.0,
                "softmax_ms": float(kv["softmax_us"]) / 1000.0,
                "layernorm_ms": float(kv["layernorm_us"]) / 1000.0,
                "ffn_ms": float(kv["ffn_us"]) / 1000.0,
                "fp16_ms": float(kv.get("fp16_us", 0.0)) / 1000.0,
                "gflops": float(kv["gemm_gflops"]),
                "fp16_gflops": float(kv.get("fp16_gflops", 0.0)),
            }
    return results


def run_pytorch():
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
        A = torch.randn(n, n, device=dev, dtype=torch.float32) * 0.05
        B = torch.randn(n, n, device=dev, dtype=torch.float32) * 0.05
        W2 = torch.randn(n, n, device=dev, dtype=torch.float32) * 0.05
        gamma = torch.ones(n, device=dev, dtype=torch.float32)
        beta = torch.zeros(n, device=dev, dtype=torch.float32)

        # Warmup
        for _ in range(3):
            c = A @ B
            h = F.gelu(c, approximate="tanh")
            _ = F.softmax(c, dim=-1)
            _ = F.layer_norm(A, (n,), gamma, beta, eps=1e-5)
        sync()

        def bench(fn):
            t0 = time.perf_counter()
            for _ in range(iters):
                fn()
            sync()
            return (time.perf_counter() - t0) * 1000.0 / iters

        gemm_ms = bench(lambda: A @ B)
        fgelu_ms = bench(lambda: F.gelu(A @ B, approximate="tanh"))
        sm_ms = bench(lambda: F.softmax(A, dim=-1))
        ln_ms = bench(lambda: F.layer_norm(A, (n,), gamma, beta, eps=1e-5))
        ffn_ms = bench(
            lambda: F.softmax(
                F.gelu(F.layer_norm(A, (n,), gamma, beta, eps=1e-5) @ B, approximate="tanh") @ W2,
                dim=-1,
            )
        )
        A16 = A.half() if use_cuda else A
        B16 = B.half() if use_cuda else B
        if use_cuda:
            for _ in range(3):
                _ = A16 @ B16
            sync()
        fp16_ms = bench(lambda: A16 @ B16) if use_cuda else 0.0
        fp16_gflops = ((2.0 * n * n * n) / (fp16_ms * 1e-3) / 1e9) if fp16_ms > 0 else 0.0
        gflops = (2.0 * n * n * n) / (gemm_ms * 1e-3) / 1e9
        results[n] = {
            "gemm_ms": gemm_ms,
            "fgelu_ms": fgelu_ms,
            "softmax_ms": sm_ms,
            "layernorm_ms": ln_ms,
            "ffn_ms": ffn_ms,
            "fp16_ms": fp16_ms,
            "gflops": gflops,
            "fp16_gflops": fp16_gflops,
        }
        print(
            f"PYTORCH_RESULT size={n} gemm={gemm_ms:.3f}ms ({gflops:.1f} GFLOP/s) "
            f"fp16={fp16_ms:.3f}ms ({fp16_gflops:.1f} GFLOP/s) "
            f"fgelu={fgelu_ms:.3f}ms softmax={sm_ms:.3f}ms layernorm={ln_ms:.3f}ms ffn={ffn_ms:.3f}ms"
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
            kv = dict(re.findall(r"(\w+)=([\d.]+)", line))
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


def print_table(strata_res, torch_res, torch_label, llama_res, llama_label):
    print("\n================ COMPARISON TABLE (lower ms is better) ================")
    for n in (512, 1024):
        print(f"\n### {n}x{n} f32")
        print(f"| Op | STRATA GPU | {torch_label} | {llama_label} |")
        print("|---|---:|---:|---:|")
        for label, key in [
            ("GEMM", "gemm_ms"),
            ("Fused GEMM+GELU", "fgelu_ms"),
            ("Softmax", "softmax_ms"),
            ("LayerNorm", "layernorm_ms"),
            ("Full FFN Block (4 ops)", "ffn_ms"),
        ]:
            s = f"{strata_res[n][key]:.3f} ms" if n in strata_res else "—"
            t = f"{torch_res[n][key]:.3f} ms" if n in torch_res else "—"
            l = f"{llama_res[n][key]:.3f} ms" if n in llama_res else "—"
            print(f"| {label} | {s} | {t} | {l} |")
        sg = f"{strata_res[n]['gflops']:.1f} GFLOP/s" if n in strata_res else "—"
        tg = f"{torch_res[n]['gflops']:.1f} GFLOP/s" if n in torch_res else "—"
        lg = f"{llama_res[n]['gflops']:.1f} GFLOP/s" if n in llama_res else "—"
        print(f"| **FP32 GEMM throughput** | **{sg}** | **{tg}** | **{lg}** |")
        s16 = f"{strata_res[n]['fp16_ms']:.3f} ms ({strata_res[n]['fp16_gflops']:.1f} GF/s)" if n in strata_res and strata_res[n].get("fp16_ms", 0) > 0 else "—"
        t16 = f"{torch_res[n]['fp16_ms']:.3f} ms ({torch_res[n]['fp16_gflops']:.1f} GF/s)" if n in torch_res and torch_res[n].get("fp16_ms", 0) > 0 else "—"
        print(f"| **FP16 Tensor Core GEMM** | **{s16}** | **{t16}** | — |")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--build-llama", action="store_true", help="Clone & build llama.cpp ggml in /tmp")
    ap.add_argument("--allow-software", action="store_true",
                     help="nie odrzucaj liczb STRATA z fallbacku software (Vulkan/llvmpipe)")
    args = ap.parse_args()
    s_res = run_strata(args.allow_software)
    t_res, t_lbl = run_pytorch()
    l_res, l_lbl = run_llama(args.build_llama)
    print_table(s_res, t_res, t_lbl, l_res, l_lbl)


if __name__ == "__main__":
    main()
