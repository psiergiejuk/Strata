#!/usr/bin/env python3
"""STRATA TPU runner — kompiluje moduły StableHLO wyemitowane przez `std.xla` i mierzy je przez PJRT/XLA.

Uruchomienie na Kaggle (Accelerator: TPU v5e-8):

    python3 suite/tpu_bench/tpu_run.py --strata ./build/strata --selftest

albo w dwóch krokach (np. żeby zajrzeć do .mlir):

    ./build/strata run suite/tpu_bench/strata_tpu_bench.core > /tmp/modules.txt
    python3 suite/tpu_bench/tpu_run.py --modules /tmp/modules.txt

Co robi:
  1. woła STRATA (albo czyta plik) i rozbija wyjście na moduły StableHLO (separator `@@@`),
  2. kompiluje KAŻDY moduł przez XLA (`jax._src.compiler.backend_compile_and_load`) — ten sam kod
     działa na CPU, GPU i TPU, bo to jest dokładnie ścieżka, której używa `jax.jit`,
  3. opcjonalnie sprawdza wyniki numerycznie względem numpy (`--selftest`),
  4. mierzy czas (3 rozgrzewki, potem `iters` uruchomień i JEDEN sync — jak runner PyTorch),
  5. wypisuje linię `STRATA_TPU_RESULT ...` oraz, dla porównania, `JAX_TPU_RESULT ...`
     z równoważnego programu w JAX (czyli „kolumna PyTorch" dla TPU).
"""
import argparse
import subprocess
import sys
import time

import numpy as np


def peak_tflops(device_kind: str):
    """Przybliżony szczyt bf16 na chip (TFLOP/s) — do kolumny „% szczytu"."""
    k = device_kind.lower()
    table = [
        ("v5 lite", 197.0), ("v5e", 197.0), ("v5p", 459.0), ("v4", 275.0),
        ("tpu v3", 123.0), ("tpu v2", 45.0),
    ]
    for key, val in table:
        if key in k:
            return val
    return None


def parse_modules(text: str):
    out = []
    for chunk in text.split("@@@"):
        if "module @" not in chunk:
            continue
        start = chunk.index("module @")
        body = chunk[start:]
        end = body.find("\n}\n")
        if end < 0:
            continue
        body = body[: end + 3]
        name = body.split("module @")[1].split()[0].strip("{")
        # rozmiar i liczba argumentów z sygnatury
        sig = body.split("func.func @main(")[1].split(") ->")[0]
        nargs = sig.count(":") if sig.strip() else 0
        n = 0
        for tok in body.split("tensor<")[1:]:
            dim = tok.split("x")[0]
            if dim.isdigit():
                n = int(dim)
                break
        out.append({"name": name, "n": n, "nargs": nargs, "text": body})
    return out


def build_executable(text):
    from jaxlib.mlir import ir
    from jax._src.compiler import backend_compile_and_load, get_compile_options
    from jax._src.lib import xla_client as xc
    import jax._src.interpreters.mlir as mlir
    import jax._src.xla_bridge as xb

    backend = xb.get_backend()
    devices = backend.devices()
    dl = xc.DeviceList(tuple(devices))
    opts = get_compile_options(num_replicas=1, num_partitions=1)
    with mlir.make_ir_context():
        module = ir.Module.parse(text)
    return backend, backend_compile_and_load(backend, module, dl, opts, [])


def time_executable(exe, args, iters, warmup=3):
    import jax

    dargs = [jax.device_put(a) for a in args]
    for _ in range(warmup):
        exe.execute(dargs)[0].block_until_ready()
    t0 = time.perf_counter()
    for _ in range(iters):
        res = exe.execute(dargs)
    res[0].block_until_ready()
    return (time.perf_counter() - t0) * 1e6 / iters, res


def numpy_ref(name, n, args):
    a, b, w2 = (list(args) + [None, None, None])[:3]

    def ln(x):
        mu = x.mean(axis=1, keepdims=True)
        var = ((x - mu) ** 2).mean(axis=1, keepdims=True)
        return (x - mu) / np.sqrt(var + 1e-5)

    def sm(x):
        e = np.exp(x - x.max(axis=1, keepdims=True))
        return e / e.sum(axis=1, keepdims=True)

    def gelu(x):
        return 0.5 * x * (1.0 + np.tanh(0.7978845608 * (x + 0.044715 * x ** 3)))

    b32 = lambda t: t.astype(np.float32)
    if name == "gemm_f32":
        return a @ b, 1e-3
    if name == "gemm_bf16":
        # referencja: mnożenie po konwersji do bf16 (jak w grafie)
        def tobf(x):
            u = x.astype(np.float32).view(np.uint32)
            r = ((u + 0x8000) & 0xFFFF0000).view(np.float32)
            return r
        return tobf(tobf(a) @ tobf(b)), None
    if name == "gelu_gemm_f32":
        return gelu(a @ b), 1e-3
    if name == "softmax_f32":
        return sm(a), 1e-5
    if name == "layernorm_f32":
        return ln(a), 1e-4
    if name == "ffn_f32":
        return sm(gelu(ln(a) @ b) @ w2), 1e-3
    raise SystemExit("nieznany moduł: " + name)


def jax_baseline(name, n, iters):
    """Równoważny program w JAX — „kolumna PyTorch" na TPU (XLA dostaje ten sam graf)."""
    import jax
    import jax.numpy as jnp

    def ln(x):
        mu = x.mean(axis=1, keepdims=True)
        var = ((x - mu) ** 2).mean(axis=1, keepdims=True)
        return (x - mu) / jnp.sqrt(var + 1e-5)

    def gelu(x):
        return 0.5 * x * (1.0 + jnp.tanh(0.7978845608 * (x + 0.044715 * x ** 3)))

    fns = {
        "gemm_f32": (lambda a, b: a @ b, 2),
        "gemm_bf16": (lambda a, b: (a.astype(jnp.bfloat16) @ b.astype(jnp.bfloat16)), 2),
        "gelu_gemm_f32": (lambda a, b: gelu(a @ b), 2),
        "softmax_f32": (lambda a: jax.nn.softmax(a, axis=1), 1),
        "layernorm_f32": (lambda a: ln(a), 1),
        "ffn_f32": (lambda a, b, w2: jax.nn.softmax(gelu(ln(a) @ b) @ w2, axis=1), 3),
    }
    if name not in fns:
        return None
    fn, k = fns[name]
    return fn, k


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--strata", default="./build/strata", help="ścieżka do toolchainu STRATA")
    ap.add_argument("--gen", default="suite/tpu_bench/strata_tpu_bench.core", help="program .core")
    ap.add_argument("--modules", default=None, help="zamiast wołać STRATA: plik z wyjściem")
    ap.add_argument("--selftest", action="store_true", help="sprawdź wyniki względem numpy")
    ap.add_argument("--jax-baseline", dest="jax_baseline", action="store_true", default=True)
    ap.add_argument("--no-jax-baseline", dest="jax_baseline", action="store_false")
    ap.add_argument("--sizes", default="512,1024")
    ap.add_argument("--iters-512", type=int, default=20)
    ap.add_argument("--iters-1024", type=int, default=10)
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--save-dir", default=None, help="zapisz wyemitowane moduły .mlir do katalogu")
    args = ap.parse_args()

    import jax
    import jax.numpy as jnp

    dev = jax.devices()[0]
    kind = getattr(dev, "device_kind", str(dev))
    peak = peak_tflops(kind)
    print("# STRATA TPU runner")
    print("# backend: %s | device: %s | urządzeń: %d | szczyt bf16/chip: %s" % (
        jax.default_backend(), kind, len(jax.devices()),
        ("%.0f TFLOP/s" % peak) if peak else "nieznany (brak w tabeli)"))

    if args.modules:
        text = open(args.modules, encoding="utf-8").read()
    else:
        out = subprocess.run([args.strata, "run", args.gen], capture_output=True, text=True)
        if out.returncode != 0:
            sys.exit("STRATA padła: " + out.stderr[:500])
        text = out.stdout

    mods = parse_modules(text)
    if args.save_dir:
        import os
        os.makedirs(args.save_dir, exist_ok=True)
        for m in mods:
            path = os.path.join(args.save_dir, "%s_%d.mlir" % (m["name"], m["n"]))
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(m["text"])
        print("# zapisano %d modułów do %s" % (len(mods), args.save_dir))
    sizes = [int(s) for s in args.sizes.split(",") if s.strip()]
    print("# modułów: %d (rozmiary: %s)" % (len(mods), sizes))

    rng = np.random.default_rng(args.seed)
    data = {}
    for n in sizes:
        data[n] = [rng.random((n, n), dtype=np.float32) * 0.5 for _ in range(3)]

    for m in mods:
        n, name = m["n"], m["name"]
        if n not in sizes:
            continue
        iters = args.iters_512 if n <= 512 else args.iters_1024
        ins = data[n][: m["nargs"]]
        try:
            backend, exe = build_executable(m["text"])
        except Exception as e:
            print("STRATA_TPU_FAIL size=%d op=%s err=%s" % (n, name, str(e)[:200].replace("\n", " ")))
            continue
        us, res = time_executable(exe, ins, iters)
        tflops = (2.0 * n ** 3) / (us * 1e-6) / 1e12 if name.startswith("gemm") or name in ("gelu_gemm_f32", "ffn_f32") else 0.0
        extra = ""
        if args.selftest:
            ref, tol = numpy_ref(name, n, ins)
            got = np.asarray(res[0], dtype=np.float32) if np.asarray(res[0]).dtype != np.dtype("float32") else np.asarray(res[0])
            got = np.asarray(got, dtype=np.float32)
            err = float(np.abs(got - np.asarray(ref, dtype=np.float32)).max())
            scale = max(1.0, float(np.abs(np.asarray(ref, dtype=np.float32)).max()))
            ok = "OK" if (tol is None or err < tol * scale) else "ROZJAZD"
            extra = " check=%s maxerr=%.3e" % (ok, err)
        pct = ""
        if peak and tflops:
            pct = " pct_peak=%.1f" % (100.0 * tflops / peak)
        print("STRATA_TPU_RESULT size=%d op=%s iters=%d us=%.1f tflops=%.3f%s%s" % (
            n, name, iters, us, tflops, pct, extra))

        if args.jax_baseline:
            got = jax_baseline(name, n, iters)
            if got:
                fn, k = got
                jit = jax.jit(fn)
                dargs = [jnp.asarray(x) for x in data[n][:k]]
                for _ in range(3):
                    jax.block_until_ready(jit(*dargs))
                t0 = time.perf_counter()
                for _ in range(iters):
                    r = jit(*dargs)
                jax.block_until_ready(r)
                jus = (time.perf_counter() - t0) * 1e6 / iters
                jtf = (2.0 * n ** 3) / (jus * 1e-6) / 1e12 if (name.startswith("gemm") or name in ("gelu_gemm_f32", "ffn_f32")) else 0.0
                jpct = (" pct_peak=%.1f" % (100.0 * jtf / peak)) if (peak and jtf) else ""
                print("JAX_TPU_RESULT size=%d op=%s iters=%d us=%.1f tflops=%.3f%s" % (
                    n, name, iters, jus, jtf, jpct))

    print("# koniec")


if __name__ == "__main__":
    main()
