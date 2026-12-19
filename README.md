# STRATA

**STRATA** is a layered native programming system uniting a single hardware-aligned memory foundation with progressive lowering from concise high-level logic down to raw x86-64 silicon—with **zero `libc` dependency** and zero internal FFI.

Instead of a monolithic compiler making a single leap from abstract syntax to machine code, STRATA lowers `.core` programs step-by-step through a canonical 5-layer cascade:

```text
Core 4 (Ergonomics & Tests) → Core 3 (Scoped Arenas) → Core 2 (Portable Anchor) → Core 1 (Structured Assembly) → Core 0 (x86-64 Machine Code) → ELF64
```

👉 **New to STRATA?** Read the [Language Tutorial](docs/TUTORIAL.md) and the frozen [Core 2 Memory & Execution Contract](docs/CORE2_CONTRACT.md).

## Highlights (v0.4.0)

- **Stage 1 Self-Hosting Subset (`compiler/stratac.core`):** a standalone Linux x86-64 compiler written in 100% pure STRATA (`51 KB`, zero `libc`) that compiles its own language subset (`fn`, `if`/`loop`, `buf`/`table`, `const`, bitwise, CLI/file I/O) to a **bit-for-bit identical fixed point** (`stratac1 == stratac2`). *Stage 2* migrates the full 5-layer cascade into STRATA against `CORE2_CONTRACT.md` to retire the Python bootstrap.
- **Strict W^X ELF64 Binaries:** zero `libc`, zero `RWE` pages (`PT_LOAD` split into `R+X` code/rodata and `R+W` globals); `hello.core` compiles to **176 bytes**, and a standalone TCP HTTP server compiles to **824 bytes**.
- **Built-in Testing, Doctests & Safe Static DI:** first-class `test`, `assert` (with `file:line`), `///` doctests (`./strata doc` + `./strata test`), and compile-time `with mock` (including imported `std.*` modules, reachable-only specialization, forbidden outside `test`, **0 bytes** in production builds).
- **Effect & Safety Contracts:** `@no_alloc`, `@no_io` (checked transitively at `Core 4 → Core 3`), `clobbers(...)` for `core1 fn`, `defer` scope-exit cleanup, and `-g` debug builds with ELF64 `.symtab` + runtime bounds checks (`PANIC: index out of bounds`).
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

## Benchmarks (v0.4.0)

Measured on Linux `x86_64` via `python3 benchmarks/run_benchmarks.py` (median of 3 runs, identical results verified across all languages):

### 1. Columnar SoA Table (`10,000,000` rows, `160 MB`)

| Language / Compiler | Median Time | Binary Size | vs STRATA AVX2 |
|---|---:|---:|---:|
| **STRATA (AVX2 SIMD)** | **75.5 ms** | **391 B** | **1.00x** |
| C (`gcc -O2`) | 67.3 ms | 12.3 KB | 0.89x |
| Rust (`rustc -O`) | 69.8 ms | 9.82 MB | 0.93x |
| STRATA (scalar loop) | 89.4 ms | 399 B | 1.18x |
| C (`gcc -O0`) | 95.3 ms | 12.3 KB | 1.26x |
| Java (OpenJDK) | 135.7 ms | 568 B | 1.80x |
| Node.js (V8) | 212.9 ms | — | 2.82x |
| Python 3.14 | 2827.5 ms | — | 37.46x |

### 2. File I/O (`50,000` writes + `1.6 MB` stream copy)

| Language / Compiler | Median Time | Binary Size | vs STRATA |
|---|---:|---:|---:|
| **STRATA (x86-64 ELF64)** | **16.2 ms** | **557 B** | **1.00x** |
| C (`gcc -O2`) | 17.0 ms | 12.4 KB | 1.05x |
| Rust (`rustc -O`) | 17.5 ms | 9.83 MB | 1.08x |
| Python 3.14 | 45.1 ms | — | 2.79x |
| Java (OpenJDK) | 59.4 ms | 1.6 KB | 3.67x |
| Node.js (V8) | 146.9 ms | — | 9.07x |

### 3. Recursive `fib(35)`

| Language / Compiler | Median Time | Binary Size | vs STRATA |
|---|---:|---:|---:|
| **STRATA (x86-64 ELF64)** | **58.1 ms** | **233 B** | **1.00x** |
| C (`gcc -O2`) | 19.0 ms | 12.1 KB | 0.33x |
| Rust (`rustc -O`) | 27.6 ms | 9.82 MB | 0.47x |
| C (`gcc -O0`) | 68.0 ms | 12.1 KB | 1.17x |
| Java (OpenJDK) | 70.2 ms | 460 B | 1.21x |
| Node.js (V8) | 249.1 ms | — | 4.29x |
| Python 3.14 | 1499.4 ms | — | 25.80x |

## Testing & Verification

```bash
# Run all 265 tests (unit, layer boundaries, golden snapshots, E2E ELF64, W^X, differential, Stage 1 bootstrap)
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
