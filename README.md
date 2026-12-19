# STRATA

**STRATA** is a layered native programming system uniting a single hardware-aligned memory foundation with progressive lowering from concise high-level logic down to raw x86-64 silicon—with **zero `libc` dependency** and zero internal FFI.

Instead of a monolithic compiler making a single leap from abstract syntax to machine code, STRATA lowers `.core` programs step-by-step through a canonical 5-layer cascade:

```text
Core 4 (Ergonomics & Tests) → Core 3 (Scoped Arenas) → Core 2 (Portable Anchor) → Core 1 (Structured Assembly) → Core 0 (x86-64 Machine Code) → ELF64
```

👉 **New to STRATA?** Read the complete [Language Tutorial](docs/TUTORIAL.md).

## Highlights (v0.3.0)

- **Stage 1 Self-Hosting (`compiler/stratac.core`):** a standalone Linux x86-64 compiler written in 100% pure STRATA (`51 KB`, zero `libc`) that compiles itself to a **bit-for-bit identical fixed point** (`stratac1 == stratac2`).
- **Built-in Testing, Static DI & Safe Mocking:** first-class `test "name" { ... }`, `assert(...)`, and compile-time `with mock f = fake_f { ... }` run via `./strata test`. Mocks are forbidden outside `test`, signature-checked at compile time, isolated via call-graph specialization, and **completely stripped (0 bytes)** from production builds.
- **Standalone Linux x86-64 ELF64 Binaries:** `hello.core` compiles to a **176-byte** native executable with zero external linker or `libc`.
- **Columnar SoA / AoS Tables + AVX2 SIMD:** `table sensors[N]` with `@layout(SoA)` / `@layout(AoS)`, scoped `mmap`/`munmap` arenas, mutable byte buffers (`buf`), and 256-bit AVX2 `count`/`sum` pipelines.
- **Standard Library & Systems I/O:** static `import` modules, `std.math`, `std.os` (`argc`/`argv`, `mkdir`/`rmdir`/`remove`/`rename`/`exists`, `getpid`), `std.time`, `std.datetime`, pure `@no_alloc` regex engine `std.re`, pure `@no_alloc` JSON parser `std.json`, native TCP sockets `std.net` (`examples/http_server.core`), and native `file_open`/`file_read`/`file_write`/`file_write_buf`/`file_close`.
- **Ergonomics, Safety & Debugging:** zero-cost SROA `struct`, first-class `[]u8` string slices, char literals (`'a'`, `'\n'`), hex literals (`0xFF`), `const`, `+=`/`-=`/`*=`, bitwise ops, `break`/`continue`, stack spilling, >6-parameter System V ABI, interactive `./strata debug`, and `-g` ELF64 `.symtab` symbols + runtime bounds checks (`PANIC: index out of bounds`).
- **Full-Stack Observability (`./strata xray`):** inspect every lowering pass from Core 4 to raw machine bytes with source `Span` propagation and `[SIMD Diagnostics]`.

## Quickstart

Install the standalone native compiler (`stratac`, Linux `x86_64`, zero dependencies):

```bash
curl -fsSL https://raw.githubusercontent.com/psiergiejuk/Strata/main/install.sh | sh
```

Or run the full toolchain from source (Linux `x86_64`, Python 3.11+):

```bash
# Scaffold a new project with built-in tests
./strata new my_app && ./strata test my_app/main.core

# Run any .core program natively (compiles to ELF64 & executes)
./strata run examples/hello.core
./strata run examples/re_demo.core

# Run native built-in tests with safe compile-time mocking
./strata test examples/testing_demo.core

# Launch interactive source-level debugger (breakpoints, step, print, backtrace)
./strata debug examples/fib.core

# Compile to a standalone ELF64 binary (add -g for .symtab symbols in gdb/readelf)
./strata build -g examples/fib.core -o /tmp/fib && /tmp/fib

# Build & verify Stage 1 self-hosted compiler (bit-for-bit fixed point)
./strata build compiler/stratac.core -o /tmp/stratac0
/tmp/stratac0 compiler/stratac.core /tmp/stratac1
/tmp/stratac1 compiler/stratac.core /tmp/stratac2
sha256sum /tmp/stratac1 /tmp/stratac2

# Inspect all 5 lowering layers + SIMD diagnostics
./strata xray examples/table_simd.core
```

## Benchmarks (v0.2.0)

Measured on Linux `x86_64` via `python3 benchmarks/run_benchmarks.py` (median of 3 runs, identical results verified across all languages):

### 1. Columnar SoA Table (`10,000,000` rows, `160 MB`)

| Language / Compiler | Median Time | Binary Size | vs STRATA AVX2 |
|---|---:|---:|---:|
| **STRATA (AVX2 SIMD)** | **148.2 ms** | **391 B** | **1.00x** |
| C (`gcc -O2`) | 153.5 ms | 12.3 KB | 1.04x |
| Rust (`rustc -O`) | 136.6 ms | 9.82 MB | 0.92x |
| C (`gcc -O0`) | 188.6 ms | 12.3 KB | 1.27x |
| STRATA (scalar loop) | 192.4 ms | 399 B | 1.30x |
| Java (OpenJDK) | 264.5 ms | 568 B | 1.79x |
| Node.js (V8) | 409.0 ms | — | 2.76x |
| Python 3.14 | 5072.7 ms | — | 34.23x |

### 2. File I/O (`50,000` writes + `1.6 MB` stream copy)

| Language / Compiler | Median Time | Binary Size | vs STRATA |
|---|---:|---:|---:|
| **STRATA (x86-64 ELF64)** | **30.2 ms** | **557 B** | **1.00x** |
| C (`gcc -O2`) | 31.9 ms | 12.4 KB | 1.06x |
| Rust (`rustc -O`) | 40.2 ms | 9.83 MB | 1.33x |
| Python 3.14 | 125.4 ms | — | 4.16x |
| Java (OpenJDK) | 126.6 ms | 1.6 KB | 4.20x |
| Node.js (V8) | 288.8 ms | — | 9.57x |

### 3. Recursive `fib(35)`

| Language / Compiler | Median Time | Binary Size | vs STRATA |
|---|---:|---:|---:|
| **STRATA (x86-64 ELF64)** | **111.8 ms** | **233 B** | **1.00x** |
| C (`gcc -O2`) | 39.5 ms | 12.1 KB | 0.35x |
| Rust (`rustc -O`) | 55.5 ms | 9.82 MB | 0.50x |
| Java (OpenJDK) | 144.0 ms | 460 B | 1.29x |
| C (`gcc -O0`) | 144.9 ms | 12.1 KB | 1.30x |
| Node.js (V8) | 471.9 ms | — | 4.22x |
| Python 3.14 | 2638.7 ms | — | 23.59x |

## Testing & Verification

```bash
# Run all 244 tests (unit, layer boundaries, golden snapshots, E2E ELF64, differential, Stage 1 bootstrap)
pytest -q

# Run mutation testing on compiler passes
mutmut run "strata.passes.*"
```

## Editor Support (Vim & VS Code)

- **Vim:** syntax highlighting, `.core` filetype detection, and `:make` integration in `editors/vim/`:
  ```bash
  mkdir -p ~/.vim/pack/local/start
  ln -sf "$(pwd)/editors/vim" ~/.vim/pack/local/start/strata
  ```
- **VS Code:** TextMate grammar and language configuration in `editors/vscode/`:
  ```bash
  ln -sf "$(pwd)/editors/vscode" ~/.vscode/extensions/strata-lang
  ```
