<p align="center">
  <img src="docs/assets/logo.png" alt="STRATA Logo" width="180" />
</p>

<h1 align="center">STRATA</h1>

<p align="center">
  <strong>Layered native programming system:</strong> <code>Core 4 → Core 0</code> → Linux ELF64 · Windows PE32+ · 1-File SUEF Universal Binaries.<br/>
  Zero <code>libc</code> · Zero GC · Zero VM · Zero internal FFI.
</p>

<p align="center">
  <a href="docs/TUTORIAL.md">Tutorial</a> ·
  <a href="docs/CORE2_CONTRACT.md">Core 2 Contract</a> ·
  <a href="docs/ROADMAP.md">Roadmap</a> ·
  <a href="AGENTS.md">AI Agents</a> ·
  <a href="suite/">15-Project Suite</a>
</p>

---

## Golden Rules

- **Zero `libc`, zero GC, zero VM** — direct Linux/Windows syscalls and 100% explicit memory (`table`, `buf`, `defer`, `@must_close`).
- **One layered compiler (`Core 4 → Core 0`)** — progressive lowering with no FFI boundary; write high-level logic and drop to `core1` assembly in the same `.core` file.
- **Hardware-first data & errors** — columnar `SoA` + 256-bit AVX2 SIMD, zero-cost `Option<T>` / `Result<T, E>` in `(rax, rdx)`, unconditional W^X.
- **Quality is part of the language** — built-in `test`, `with mock`, `@mutate(100)`, `benchmark`, and Headless GUI testing (`ui.dump()`) — **0 bytes** in production binaries.
- **One binary, native everywhere** — compile to Linux ELF64, Windows PE32+, or a **1-file SUEF v1 Universal Binary** with zero overhead after dispatch.
- **Agent-native by design** — unified JSON Protocol (`--json`, `schema_version: "1.0"`), `./strata features`, and bit-for-bit reproducible builds.

---

## Code at a Glance

### Data-Oriented SoA + AVX2 SIMD + Zero-Cost `Result` + Built-in `@mutate(100)` Test

```core
enum SensorErr { InvalidId }

@pure
@mutate(100)
fn read_threshold(id: i64) -> Result<i64, SensorErr> {
    if id < 0 { return Err(SensorErr.InvalidId) }
    return Ok(id * 10)
}

table sensors[1024] {
    temp: i64
    limit: i64
}

fn evaluate(id: i64) -> Result<i64, SensorErr> {
    lim = read_threshold(id)?
    i = 0
    loop i < 1024 {
        sensors.temp[i] = i
        sensors.limit[i] = lim
        i = i + 1
    }
    return Ok(sensors.count(temp > limit))   # auto-vectorized 256-bit AVX2
}

test "threshold and SIMD count" {
    bad = 0
    match read_threshold(-1) {
        Ok(v) { bad = 0 }
        Err(e) { bad = 1 }
    }
    assert(bad == 1)

    z = -1
    match read_threshold(0) {
        Ok(v) { z = v }
        Err(e) { z = -1 }
    }
    assert(z == 0)

    cnt = -1
    match evaluate(50) {
        Ok(v) { cnt = v }
        Err(e) { cnt = -1 }
    }
    assert(cnt == 523)
}
```

### 1-File Universal Binary (Linux Wayland + Windows Win32 + Headless UI Tests)

```bash
# Run built-in tests + @mutate(100) mutation gate (0 bytes in production binary)
./strata test examples/ui_notes_app.core

# Build ONE native executable for both Linux (ELF64) and Windows (PE32+)
./strata build --target universal-x86_64 examples/ui_notes_app.core -o strata_notes.exe
```

---

## Benchmarks (v0.8.0)

### 1. STRATA Performance Suite (`suite/performance/`, Wave 1)

Measured on Linux `x86_64` via `python3 suite/run_suite.py` (2 warmups + 7 measured runs, median time, identical checksums verified across all languages; C with `gcc 14.2.0`, Rust with `rustc 1.85.1 -O -C strip=symbols`; C and Rust dynamically link `libc` while STRATA emits static zero-`libc` ELF64; full report in [suite/reports/latest.json](suite/reports/latest.json)):

| Workload | STRATA | C (`gcc -O0`) | C (`gcc -O2`) | Rust (`rustc -O`) | Binary Size (STRATA static / C `-O2` / Rust stripped) |
|---|---:|---:|---:|---:|---:|
| **`hash_table`** (open addressing + `Option<i64>`) | **5.12 ms** | 7.81 ms | 4.78 ms | 4.20 ms | **957 B** / 15.7 KB / 382.5 KB |
| **`soa_vs_aos`** (2M rows, AVX2 `SIMD=2`) | **31.88 ms** | 40.01 ms | 33.97 ms | 34.93 ms | **752 B** / 15.7 KB / 386.5 KB |
| **`memory_bw`** (L1/L2/RAM throughput) | **7.05 ms** | 24.86 ms | 7.12 ms | 7.61 ms | **679 B** / 15.6 KB / 382.5 KB |
| **`sorting`** (200K Heapsort) | **24.85 ms** | 49.06 ms | 14.93 ms | 25.89 ms | **1019 B** / 15.6 KB / 386.5 KB |
| **`matmul`** (192×192 tiled 16×16) | **10.03 ms** | 19.67 ms | 5.82 ms | 3.76 ms | **1370 B** / 15.7 KB / 386.5 KB |

All 5 workloads pass `@mutate(100)` mutation testing, unconditional W^X, and bit-for-bit reproducible ELF64 verification.

### 2. Core Micro-Benchmarks (`benchmarks/run_benchmarks.py`)

| Benchmark | STRATA (ELF64) | C (`gcc -O2`) | Rust (`rustc -O`) | Java (OpenJDK 21) | Node.js (V8 20) | Python 3.13 | STRATA Binary |
|---|---:|---:|---:|---:|---:|---:|---:|
| **SoA Table** (`10M` rows, AVX2) | **79.3 ms** | 88.9 ms | 75.5 ms | 193.4 ms | 149.0 ms | 2896.1 ms | **509 B** |
| **File I/O** (`50K` writes + `1.6 MB` copy) | **17.0 ms** | 18.1 ms | 19.9 ms | 74.9 ms | 66.6 ms | 44.7 ms | **540 B** |
| **Recursive `fib(35)`** | **19.3 ms** | 19.0 ms | 26.5 ms | 91.2 ms | 121.1 ms | 1313.9 ms | **535 B** |

---

## Quickstart

Install the standalone native compiler (`stratac`, Linux `x86_64`, zero dependencies):

```bash
curl -fsSL https://raw.githubusercontent.com/psiergiejuk/Strata/main/install.sh | sh
```

Or run the full toolchain from source (Linux `x86_64`, Python 3.11+):

```bash
# Scaffold a strata.toml project & run its built-in tests
./strata new my_app && cd my_app && ../strata test

# Run any .core program natively
./strata run examples/hello.core
./strata test examples/testing_demo.core

# Cross-compile from Linux to Windows x64 (.exe) or 1-file Universal Binary (SUEF v1)
./strata build --target windows-x86_64 examples/hello.core -o /tmp/hello.exe
./strata build --target universal-x86_64 examples/hello.core -o /tmp/hello_universal.exe

# Inspect all 5 lowering layers + SIMD & Error Flow, or run full Verification Report
./strata xray examples/telemetry_engine.core
./strata verify examples/telemetry_engine.core
```

---

## Deep Dive: Architecture & Capabilities (v0.8.0)

Instead of a monolithic compiler making a single leap from abstract syntax to machine code, STRATA lowers `.core` programs through a canonical 5-layer cascade:

```text
Core 4 (Ergonomics & Tests) → Core 3 (Scoped Arenas) → Core 2 (Portable Anchor) → Core 1 (Structured Assembly) → Core 0 (x86-64 Machine Code) → ELF64 / PE32+ / SUEF v1
```

### Compiler, Toolchain & Targets

- **Stage 2 Self-Hosting Compiler (`compiler/stratac.core`) + Zero-Python Native Toolchain (`tools/`, `make bootstrap`):** a standalone compiler written in 100% pure STRATA (zero `libc`, unconditional W^X) that compiles itself to a **bit-for-bit identical fixed point** (`stratac1 == stratac2`, `173,230 B`), reaches **`15/15` `suite/` parity** (`run` + `--test`), emits **both Linux ELF64 and Windows PE32+ (`--target windows-x86_64` / `./strata build`)**, supports **W^X-safe `--protect` per-string XOR + stack decode** and a multi-flag CLI loop, diamond-import deduplication, and includes a built-in native W^X REPL (`--repl`, `8,192 B` line buffer). Supports `core1 fn`, `enum`, `Option<T>`, `Result<T, E>` + `?`, `struct` (SROA), `%` modulo, `if ... else ...` expressions, parenthesized boolean conditions `(a and b) or c`, named global scalars `var a, b: i64 [= init]`, single-expression functions `fn f(...) -> T = expr`, static table initializers `table T[N] = [c0, c1, ...]`, bare `return`, `print("{expr}")`, `defer`, `test`/`assert`/`with mock` (`--test`), `benchmark` (`--bench`, 0-byte stripped in production), `import` with **module-scoped `mod_id` dispatch** (collision-free across modules), **`[]u8` fat returns from functions** (full `std.string.trim`/`trim_left`/`trim_right`/`split_nth` parity), `file_write` on `[]u8` variables, checked `file_read_to` error handling (`-1` on read/write error), standalone `__atomic_*`/`__sys_*` statements, accurate `INT64_MIN` printing, `@target(linux|windows)`, `pub fn`, `match`/`case`, `[]u8` slices, `-g` bounds checks, AVX2 SIMD `table.count`/`sum`/`min`/`max`, hardware atomics, OS threads, SHM IPC, `--check`, `--xray`, and `--json`. Paired with shared `std.sys` (incl. `r10 = rcx` ABI fix in `wait4`) + `std.sha256` + `tools/strata_common.core` and pure-STRATA [tools/strata_cli.core](tools/strata_cli.core) (`build/strata`, native-first launcher behind POSIX `./strata`, **`0.15 ms`** `--version`, **`0.21 ms`** `features`, **`1.74 ms`** `verify --native --json` — **88.7× faster**), [tools/strata_mutate.core](tools/strata_mutate.core) (`build/strata-mutate`, **`5.1× faster`** zero-Python mutation tester with WNOHANG+SIGKILL timeouts), [tools/strata_doc.core](tools/strata_doc.core) (`build/strata-doc`, byte-identical Markdown generator), [tools/strata_exec.core](tools/strata_exec.core) (`build/strata-exec`, **50.6× faster** SUEF v1 loader/inspector), and [tools/strata_pack.core](tools/strata_pack.core) (`build/strata-pack`, byte-identical SUEF v1 packer + RFC 4231 HMAC-SHA256 signer/strict-JSON verifier), `--version`, `features`, `exec`, `inspect --json`, `doc`, `repl`, `new`, `clean`, `sign --json`, `verify-sig --json`, `mutate [--json]`, `build`/`run`/`test` (native-first; auto-fallback for `-g`/`--json`/`[dependencies]`/doctests/`@mutate`), and `--native` `check`/`xray`/`verify`/`bench` (including `--protect`) execute natively with **zero Python** once bootstrapped (`make bootstrap`, `make repl`; set `STRATA_PYTHON=1` to force Stage 0).
- **Native W^X In-Memory REPL (`./strata repl` / `stratac --repl`, Linux x86-64):** compiles each line directly into an anonymous x86-64 code page and executes it via the atomic **`__sys_wx_exec(code_ptr, size, arg0)`** primitive (strict `mprotect(RX) → call → mprotect(RW)`, page-aligned validation, **never `RWX`**, zero VM, zero `libc`). Supports up to 511 named variables (`=`, `+=`, `-=`, `*=`), `+ - * / %` (with div/mod-by-zero guard), shifts/bitwise ops, comparisons, short-circuit `and`/`or`, `not`, `if ... { ... } else { ... }`, and `:help` / `:vars` / `:reset` / `exit` (`./strata run` remains the fallback off Linux). See [examples/wx_exec_demo.core](examples/wx_exec_demo.core).
- **M2–M3 Ergonomics & Opt-In Arena Stdlib (0 B Overhead When Unused):** Core 4 adds integer `%` modulo (C/x86 `idiv` semantics), `if ... { ... } else { ... }` expressions (including `else if`), arbitrary `{expr}` interpolation inside `print(...)`, and implicit `exit(0)`. Optional stdlib modules provide explicit bump-arena memory (`std.arena`), contiguous `i64` lists (`std.list`), open-addressing hash maps (`std.dict`), file helpers (`std.file`: `can_read`, `write_text`, `append_text`, `write_exec`), and zero-copy string helpers (`std.string`: `eq`, `index_of`, `trim_left`, `trim_right`, `count_parts`, `split_nth` — full Stage 0 and Stage 2 parity). See [examples/ergonomics_demo.core](examples/ergonomics_demo.core).
- **1-File SUEF v1 Universal Binaries (Linux + Windows):** `--target universal-x86_64` produces a single file that is a valid W^X PE32+ executable on Windows and runs natively from RAM on Linux via `memfd_create` + `execveat` (`/usr/local/bin/strata-exec` installed by `./scripts/install-binfmt.sh`), with SHA-256 slice integrity (`./strata inspect --json`).
- **Optimizer v1.2 (`src/strata/passes/optimizer.py` + `core2_to_core1.py`):** Core 2 Function Inlining (pure straight-line `i64` helpers), Constant Folding/Propagation, Algebraic Simplification, Strength Reduction (`* 2^k → << k`), Dead Code Elimination, Direct & Additive Tail Call Optimization (TCO), Global Arena Base Hoisting (LICM) + leaf-function caller-saved register allocation (`rdi`/`rsi`), and Core 1 peepholes (`CmpImm`, `CmpReg`/`AddReg` move folding, `push/pop` folding, frame-pointer omission, base-case shrink-wrapping) — automatically disabled in `-g` debug builds and `strata debug`.

### Native GUI, Concurrency & Lock-Free IPC

- **Zero-Libc Native GUI (`std.ui`) + Headless Testing + JSON `ui.dump()`:** arena-backed widget tree (`Window`, `VBox`, `HBox`, `Label`, `Button`, `Input` with mid-text cursor/key-repeat, `Checkbox`, `List`, modal `Dialog`) rendering via native Linux **Wayland** (`wl_shm`, zero `libwayland`/GTK/Qt) and native Windows **Win32** (`USER32`/`GDI32 StretchDIBits`) — with built-in headless layout assertions, visual snapshot hashing, and Android-style JSON `ui.dump()`.
- **OS Threads, Hardware Atomics, Subprocess & Hardened Shared Memory IPC (`std.ipc`):** native OS threads (`thread_spawn` / `thread_join`: Linux `clone`+`futex`, Windows `CreateThread`), lock-free x86-64 hardware atomics (`std.atomic`: `lock xadd`, `lock cmpxchg`, `mfence`), subprocess execution (`process.run`), multiprocessing (`process.fork` / `process.wait`), and a 64 B cache-line-padded lock-free Shared Memory Ring Buffer (`std.ipc`: Linux `MAP_SHARED`, Windows `CreateFileMappingA`/`MapViewOfFile`, handle/magic validation, hybrid spin+sleep ~0% idle CPU, `pop_timeout`, and `close` wakeup).

### Safety, Quality Engine & AI Agent Support

- **Zero-Cost `Option<T>`, `Result<T, E>` & `@must_close` Resource Safety:** `Option<T>` (`Some`/`None`) and `Result<T, E>` lowered to `(rax, rdx)` (0 B heap, 0 `.eh_frame`), `?` propagation, `must_use`, compile-time `@must_close` handle leak prevention (`E2002`), static `[Error Flow Diagnostics]` in `xray`, and chronological Error Return Trace in `-g` debug builds.
- **Unconditional W^X & Transitive Effect Contracts:** zero `RWX` code paths in `elf64.py` and `pe64.py`; transitive `@no_alloc`, `@no_io`, `@no_syscall`, and `@pure` contracts checked at `Core 4 → Core 3`.
- **Language-Level Mutation Testing (`@mutate(100)`), Verification & STRATA Shield:** annotate functions with `@mutate(100)` to enforce mutation coverage inside `./strata test`, run whole-file analysis via `./strata mutate --json`, generate Verification Reports via `./strata verify --json`, obfuscate strings with W^X-safe `./strata build --protect`, and sign/verify binaries with `HMAC-SHA256` (`./strata sign` / `verify-sig`).
- **Project Workflow (`strata.toml`), Registry-Free Packages & Unified JSON Protocol:** `strata new` scaffolds a `strata.toml` project; `[dependencies]` supports local `path` and pinned `git` (`rev` + deterministic `sha256` verification + `strata.lock` via `./strata fetch --json`), paired with whole-program BFS tree-shaking (0 bytes / 0 `mmap` for unused imported functions and buffers), `pub fn` visibility, `@target(linux|windows)` conditional compilation, and explicit Win32 `extern "<DLL>" fn ...` dynamic IAT imports. All CLI commands speak the unified JSON schema (`schema_version: "1.0"`, `ok`, `command`, stable error codes `E1001`–`E4001`). See [AGENTS.md](AGENTS.md) and [skills/strata/SKILL.md](skills/strata/SKILL.md).

### 15-Project STRATA Suite (`suite/`)

Every project in `suite/` is a standalone `strata.toml` application verified in CI (`@mutate(100)`, W^X, reproducible SHA-256):

- **Performance (`suite/performance/`):** `matmul` (16×16 cache-tiled), `soa_vs_aos` (AVX2 SIMD), `hash_table` (`Option<i64>`), `sorting` (200K Heapsort), `memory_bw` (L1/L2/RAM).
- **Applications & Concurrency (`suite/applications/`, `suite/concurrency/`):** `csv_analytics`, `log_analyzer`, `mini_kv_db` (`@must_close` + `Option<i64>`), `thread_pool` (4 OS threads + `std.atomic`), `ipc_pipeline` (`fork` + `std.ipc`).
- **Platform, Quality, GUI & Agent (`suite/platform/`, `suite/quality/`, `suite/gui/`, `suite/toolchain/`):** `universal_cli` (SUEF v1), `json_fuzz` (200 fuzz cases), `contract_fortress`, `notes_app` (GUI + Headless + `ui.dump()`), `agent_challenge`.

### Self-Hosting Verification & Test Suite

```bash
# Run all 474 tests (unit, golden, E2E ELF64/PE64/SUEF, W^X, M1-M4, v0.8.0 Stage 2 & native tools, S1-S3 syntax, 15-project Suite)
pytest -q

# Bootstrap the 5-binary zero-Python native toolchain (build/strata, build/stratac, build/strata-exec, build/strata-pack, build/strata-doc)
make bootstrap

# Build & run zero-Python native commands (including STRATA Shield --protect and doc extraction)
./strata --version
./strata build --native --protect examples/hello.core -o /tmp/hello_prot && /tmp/hello_prot
./strata doc examples/telemetry_engine.core

# Launch the native W^X in-memory x86-64 REPL (zero Python, zero VM, zero libc)
make repl

# Verify Stage 2 self-hosted compiler bit-for-bit fixed point
./strata build compiler/stratac.core -o /tmp/stratac0
/tmp/stratac0 compiler/stratac.core /tmp/stratac1
/tmp/stratac1 compiler/stratac.core /tmp/stratac2
sha256sum /tmp/stratac1 /tmp/stratac2

# Launch interactive source-level debugger (breakpoints, step, print, backtrace)
./strata debug examples/fib.core
```

### Editor Support (Vim & VS Code)

- **Vim:** syntax highlighting, `.core` filetype detection, and `:make` integration in `editors/vim/`:
  ```bash
  mkdir -p ~/.vim/pack/local/start
  ln -sf "$(pwd)/editors/vim" ~/.vim/pack/local/start/strata
  ```
- **VS Code:** TextMate grammar and language configuration in `editors/vscode/`:
  ```bash
  ln -sf "$(pwd)/editors/vscode" ~/.vscode/extensions/strata-lang
  ```
