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
import os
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
        dt = "f32"
        if name.endswith("_bf16"):
            dt = "bf16"
        out.append({"name": name, "n": n, "nargs": nargs, "dtype": dt, "text": body})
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


def tobf(x):
    """Zaokrąglenie do bf16 (jak `stablehlo.convert`), trzymane w f32."""
    u = np.asarray(x, dtype=np.float32).view(np.uint32)
    return ((u + 0x8000) & 0xFFFF0000).view(np.float32)


def numpy_ref(name, n, args):
    """Referencja numpy dla modułu; dla `_bf16` emuluje zaokrąglanie po KAŻDEJ operacji."""
    is16 = name.endswith("_bf16")
    base = name[:-5] if is16 else name[:-4]
    R = tobf if is16 else (lambda x: x)
    a, b, w2 = (list(args) + [None, None, None])[:3]

    def ln(x):
        mu = x.mean(axis=1, keepdims=True)
        var = ((x - mu) ** 2).mean(axis=1, keepdims=True)
        return (x - mu) / np.sqrt(var + 1e-5)

    def sm(x):
        e = np.exp(x - x.max(axis=1, keepdims=True))
        return e / e.sum(axis=1, keepdims=True)

    def gelu(x):
        t1 = R(x * x)
        t2 = R(t1 * x)
        t3 = R(np.float32(4.471500e-02) * t2)
        t4 = R(x + t3)
        t5 = R(np.float32(7.978846e-01) * t4)
        t6 = R(np.tanh(t5))
        t7 = R(np.float32(1.0) + t6)
        t8 = R(np.float32(0.5) * x)
        return R(t8 * t7)

    if base == "gemm":
        return R(np.matmul(R(a), R(b))), (1e-2 if is16 else 1e-3)
    if base == "gelu_gemm":
        return gelu(R(np.matmul(R(a), R(b)))), (1e-2 if is16 else 1e-3)
    if base == "softmax":
        return R(sm(R(a))), (1e-2 if is16 else 1e-5)
    if base == "layernorm":
        return R(ln(R(a))), (1e-2 if is16 else 1e-4)
    if base == "ffn":
        y = R(ln(R(a)))
        h = gelu(R(np.matmul(y, R(b))))
        c = R(np.matmul(h, R(w2)))
        return R(sm(c)), (1e-2 if is16 else 1e-3)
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

    B = jnp.bfloat16
    F = jnp.float32

    def ffn_bf16(a, b, w2):
        y = ln(a.astype(F)).astype(B)
        h = gelu(y @ b)
        return jax.nn.softmax((h @ w2).astype(F), axis=1).astype(B)

    fns = {
        "gemm_f32": (lambda a, b: a @ b, 2),
        "gemm_bf16": (lambda a, b: a @ b, 2),
        "gelu_gemm_f32": (lambda a, b: gelu(a @ b), 2),
        "gelu_gemm_bf16": (lambda a, b: gelu(a @ b), 2),
        "softmax_f32": (lambda a: jax.nn.softmax(a, axis=1), 1),
        "softmax_bf16": (lambda a: jax.nn.softmax(a.astype(F), axis=1).astype(B), 1),
        "layernorm_f32": (lambda a: ln(a), 1),
        "layernorm_bf16": (lambda a: ln(a.astype(F)).astype(B), 1),
        "ffn_f32": (lambda a, b, w2: jax.nn.softmax(gelu(ln(a) @ b) @ w2, axis=1), 3),
        "ffn_bf16": (ffn_bf16, 3),
    }
    if name not in fns:
        return None
    fn, k = fns[name]
    return fn, k


def resolve_strata(exe: str, do_bootstrap: bool) -> str:
    """Znajdź działający toolchain: `--strata` → `./bin/strata` (jest w repo) → `make bootstrap`."""
    if os.path.isfile(exe) and os.access(exe, os.X_OK):
        return exe
    fallback = "./bin/strata"
    if do_bootstrap:
        print("# %s nie istnieje — wołam `make bootstrap` (to trwa kilka minut)" % exe, flush=True)
        p = subprocess.run(["make", "bootstrap"], capture_output=True, text=True)
        if p.returncode == 0 and os.path.isfile(exe) and os.access(exe, os.X_OK):
            return exe
        sys.exit("make bootstrap nie zbudował %s (rc=%d):\n%s\n%s"
                 % (exe, p.returncode, p.stdout[-1200:], p.stderr[-1200:]))
    if os.path.isfile(fallback) and os.access(fallback, os.X_OK):
        print("# UWAGA: %s nie istnieje — używam toolchainu z repo: %s" % (exe, fallback), flush=True)
        return fallback
    sys.exit("brak toolchainu STRATA: %s nie istnieje, a ./bin/strata nie jest wykonywalny.\n"
             "  Zbuduj go raz:              make bootstrap\n"
             "  albo pozwól runnerowi:      --bootstrap\n"
             "(`bin/stratac` i `bin/strata` są w repo, więc do samej emisji modułów bootstrap nie jest\n"
             " potrzebny — bywa potrzebny do pełnego toolchainu i najświeższych poprawek.)" % exe)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--strata", default="./build/strata", help="ścieżka do toolchainu STRATA")
    ap.add_argument("--gen", default="suite/tpu_bench/strata_tpu_bench.core", help="program .core")
    ap.add_argument("--modules", default=None, help="zamiast wołać STRATA: plik z wyjściem")
    ap.add_argument("--selftest", action="store_true", help="sprawdź wyniki względem numpy")
    ap.add_argument("--jax-baseline", dest="jax_baseline", action="store_true", default=True)
    ap.add_argument("--no-jax-baseline", dest="jax_baseline", action="store_false")
    ap.add_argument("--sizes", default="512,1024,2048")
    ap.add_argument("--iters-512", type=int, default=20)
    ap.add_argument("--iters-1024", type=int, default=10)
    ap.add_argument("--iters-2048", type=int, default=5)
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--save-dir", default=None, help="zapisz wyemitowane moduły .mlir do katalogu")
    ap.add_argument("--bootstrap", action="store_true",
                    help="jeśli brak toolchainu: woła `make bootstrap` (zamiast użyć bin/strata lub paść)")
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
    if jax.default_backend() != "tpu":
        print("# UWAGA: backend to „%s”, nie TPU — to liczby XLA na %s, nie na MXU; kolumna pct_peak będzie pusta.\n"
              "# Na Kaggle: Settings → Accelerator → TPU v5e-8 (osobna pula od GPU)."
              % (jax.default_backend(), kind))

    if args.modules:
        if not os.path.isfile(args.modules):
            sys.exit("brak pliku z modułami: %s" % args.modules)
        text = open(args.modules, encoding="utf-8").read()
    else:
        exe = resolve_strata(args.strata, args.bootstrap)
        if not os.path.isfile(args.gen):
            sys.exit("brak programu do emisji: %s (podaj inny przez --gen)" % args.gen)
        out = subprocess.run([exe, "run", args.gen], capture_output=True, text=True)
        if out.returncode != 0:
            sys.exit("STRATA padła (`%s run %s`):\n%s" % (exe, args.gen, out.stderr[:800]))
        text = out.stdout

    mods = parse_modules(text)
    if not mods:
        sys.exit("nie wyemitowano żadnego modułu z %s — sprawdź, czy `%s run %s` wypisuje sekcje\n"
                 "rozpoczynające się od `module @` (separator @@@), albo podaj gotowy plik przez --modules."
                 % (args.gen, args.strata, args.gen))
    if args.save_dir:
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
        sc = 0.5 / np.sqrt(float(n))
        data[n] = [(rng.standard_normal((n, n)) * sc).astype(np.float32) for _ in range(3)]
    import jax.numpy as _jnp

    def inputs_for(n, m):
        """Wejścia w typie modułu — konwersja poza pomiarem (jak `to_fp16` w benczu CUDA)."""
        base = data[n][: m["nargs"]]
        if m.get("dtype") == "bf16":
            return [np.asarray(_jnp.asarray(x).astype(_jnp.bfloat16)) for x in base]
        return base

    for m in mods:
        n, name = m["n"], m["name"]
        if n not in sizes:
            continue
        iters = args.iters_512 if n <= 512 else (args.iters_1024 if n <= 1024 else args.iters_2048)
        ins = inputs_for(n, m)
        try:
            backend, exe = build_executable(m["text"])
        except Exception as e:
            print("STRATA_TPU_FAIL size=%d op=%s err=%s" % (n, name, str(e)[:200].replace("\n", " ")))
            continue
        us, res = time_executable(exe, ins, iters)
        base = name[:-5] if name.endswith("_bf16") else name[:-4]
        is_gemm_like = base in ("gemm", "gelu_gemm", "ffn")
        tflops = (2.0 * n ** 3) / (us * 1e-6) / 1e12 if is_gemm_like else 0.0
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
        if peak and tflops and m.get("dtype") == "bf16":
            pct = " pct_peak=%.1f" % (100.0 * tflops / peak)
        print("STRATA_TPU_RESULT size=%d op=%s dtype=%s iters=%d us=%.1f tflops=%.3f%s%s" % (
            n, name, m.get("dtype", "f32"), iters, us, tflops, pct, extra))

        if args.jax_baseline:
            got = jax_baseline(name, n, iters)
            if got:
                fn, k = got
                jit = jax.jit(fn)
                dargs = [jnp.asarray(x) for x in inputs_for(n, {"nargs": k, "dtype": m.get("dtype")})]
                for _ in range(3):
                    jax.block_until_ready(jit(*dargs))
                t0 = time.perf_counter()
                for _ in range(iters):
                    r = jit(*dargs)
                jax.block_until_ready(r)
                jus = (time.perf_counter() - t0) * 1e6 / iters
                jtf = (2.0 * n ** 3) / (jus * 1e-6) / 1e12 if is_gemm_like else 0.0
                jpct = (" pct_peak=%.1f" % (100.0 * jtf / peak)) if (peak and jtf and m.get("dtype") == "bf16") else ""
                print("JAX_TPU_RESULT size=%d op=%s dtype=%s iters=%d us=%.1f tflops=%.3f%s" % (
                    n, name, m.get("dtype", "f32"), iters, jus, jtf, jpct))

    print("# koniec")


if __name__ == "__main__":
    main()
