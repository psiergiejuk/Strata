# STRATA

**STRATA** is a layered native programming system uniting a single hardware-aligned memory foundation with progressive lowering from concise high-level logic down to raw x86-64 silicon—with zero `libc` dependency and zero internal FFI.

Instead of a monolithic compiler making a single leap from abstract syntax to machine code, STRATA lowers `.core` programs step-by-step through a canonical 5-layer cascade:

```text
Core 4 (Ergonomics) → Core 3 (Scoped Arenas) → Core 2 (Portable Anchor) → Core 1 (Structured Assembly) → Core 0 (x86-64 Machine Code) → ELF64
```

## Highlights (v0.1.0)

- **Standalone Linux x86-64 ELF64 binaries** emitted directly in pure Python (no `libc`, no external linker; `hello.core` compiles to a **176-byte** native executable).
- **Columnar SoA Tables + AVX2 SIMD:** `table sensors[N] { temp: i64; limit: i64 }` with Core 3 scoped `mmap`/`munmap` arenas and 256-bit AVX2 `sensors.count(temp > limit)` / `sensors.sum(temp)` pipelines.
- **Single-Module Descent:** write portable Core 4 `fn` functions alongside `@arch(x86_64) core1 fn ... clobbers(...)` inline assembly overrides in the same `.core` file, with compile-time `clobbers(...)` and `@no_alloc` contract verification.
- **Full-Stack Observability (`./strata xray`):** inspect every lowering pass from Core 4 to raw machine bytes with source `Span` propagation and `[SIMD Diagnostics]`.
- **5-Tier Verification:** unit + semantic/AST layer-boundary tests, golden `xray` snapshots, E2E native ELF64 execution, differential tests (Core 2 reference interpreter + byte-for-byte GNU `as` oracle), and `mutmut` mutation testing.

## Quickstart

Requirements: Linux `x86_64`, Python 3.11+ (no third-party runtime dependencies).

```bash
# Run any .core program natively (compiles to ELF64 & executes)
./strata run examples/hello.core
./strata run examples/table_simd.core; echo "Alarms: $?"

# Compile to a standalone ELF64 binary
./strata build examples/fib.core -o /tmp/fib
/tmp/fib; echo "Fib(10) = $?"

# Inspect all 5 lowering layers + SIMD diagnostics
./strata xray examples/table_simd.core

# Dump JSON IR for any layer
./strata ir examples/arith.core --layer core2
```

### Example (`examples/table_simd.core`)

```strata
table sensors[100] {
    temp: i64
    limit: i64
}

i = 0
loop i < 100 {
    sensors.temp[i] = i * 2
    sensors.limit[i] = 150
    i = i + 1
}

alarms = sensors.count(temp > limit)
exit(alarms)
```

## Benchmarks

Measured on Linux `x86_64` via `python3 benchmarks/run_benchmarks.py` (median of 3 runs, identical results verified across all languages):

### Columnar SoA Table (`10,000,000` rows, `160 MB`)

| Language / Compiler | Median Time | Binary Size | vs STRATA AVX2 |
|---|---:|---:|---:|
| **STRATA (AVX2 SIMD)** | **129.9 ms** | **391 B** | **1.00x** |
| C (`gcc -O2`) | 120.7 ms | 12.3 KB | 0.93x |
| Rust (`rustc -O`) | 136.4 ms | 9.82 MB | 1.05x |
| STRATA (scalar loop) | 164.6 ms | 399 B | 1.27x |
| C (`gcc -O0`) | 181.4 ms | 12.3 KB | 1.40x |
| Java (OpenJDK) | 274.8 ms | 568 B (`.class`) | 2.12x |
| Node.js (V8) | 435.4 ms | — | 3.35x |
| Python 3.14 | 5154.2 ms | — | 39.69x |

## Testing & Verification

```bash
# Run all test tiers (unit, layer boundaries, golden snapshots, E2E ELF64, differential)
pytest -v

# Run mutation testing on compiler passes
mutmut run "strata.passes.*"
```

## Vim Support

Syntax highlighting, `.core` filetype detection, and `:make` integration are included in `editors/vim/`:

```bash
mkdir -p ~/.vim/pack/local/start
ln -sf "$(pwd)/editors/vim" ~/.vim/pack/local/start/strata
```
