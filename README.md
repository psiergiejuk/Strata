<p align="center">
  <img src="docs/assets/logo.png" alt="STRATA Logo" width="180" />
</p>

<h1 align="center">STRATA</h1>

<p align="center">
  <strong>Layered native programming system:</strong> <code>Core 4 → Core 0</code> → Linux ELF64 · Windows PE32+ · 1-File Linux + Windows <code>x86_64</code> SUEF v1 Binaries.<br/>
  Zero <code>libc</code> · Zero GC · Zero VM · Zero internal FFI.
</p>

<p align="center">
  <a href="docs/TUTORIAL.md">Tutorial</a> ·
  <a href="docs/CORE2_CONTRACT.md">Core 2 Contract</a> ·
  <a href="docs/ROADMAP.md">Roadmap</a> ·
  <a href="CHANGELOG.md">Changelog</a> ·
  <a href="AGENTS.md">AI Agents</a> ·
  <a href="suite/">15-Project Suite</a>
</p>

---

## Golden Rules

- **Zero `libc`, zero GC, zero VM** — direct Linux/Windows syscalls and 100% explicit memory (`table`, `buf`, `defer`, `@must_close`).
- **One layered compiler (`Core 4 → Core 0`)** — progressive lowering with no FFI boundary; write high-level logic and drop to `core1` assembly in the same `.core` file.
- **Hardware-first data & errors** — columnar `SoA` + runtime-dispatched 256-bit AVX2 SIMD (with scalar fallback), zero-cost `Option<T>` / `Result<T, E>` in `(rax, rdx)`, unconditional W^X.
- **Quality is part of the language** — built-in `test`, `with mock`, `@mutate(100)`, `benchmark`, and Headless GUI testing (`ui.dump()`) — **0 bytes** in production binaries.
- **Linux + Windows `x86_64` from one source** — emit Linux ELF64, Windows PE32+, or a **1-file SUEF v1 binary** (native PE32+ on Windows, `binfmt_misc` loader `strata-exec` on Linux).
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
    for i in 0..1024 {
        sensors.temp[i] = i
        sensors.limit[i] = lim
    }
    return Ok(sensors.count(temp > limit))   # auto-vectorized 256-bit AVX2
}

test "threshold and SIMD count" {
    bad = 0
    match read_threshold(-1) { Ok(v) { bad = 0 } Err(e) { bad = 1 } }
    assert(bad == 1)
    z = -1
    match read_threshold(0)  { Ok(v) { z = v } Err(e) { z = -1 } }
    assert(z == 0)
    cnt = -1
    match evaluate(50)       { Ok(v) { cnt = v } Err(e) { cnt = -1 } }
    assert(cnt == 523)
}
```

### 1-File Linux + Windows `x86_64` Binary (Wayland + Win32 + Headless UI Tests)

```bash
# Run built-in tests + @mutate(100) mutation gate (0 bytes in production binary)
./strata test examples/ui_notes_app.core

# Build 1-file SUEF v1 binary (PE32+ on Windows, binfmt_misc loader strata-exec on Linux)
./strata build --target universal-x86_64 examples/ui_notes_app.core -o strata_notes.exe
```

---

## Benchmarks (v0.8.0 + Post-v0.8.0 Native Toolchain)

Default `gcc -O2` and `rustc -O` target baseline `x86_64` (SSE2), whereas STRATA emits runtime-dispatched **AVX2** for SoA queries. Both tables therefore include **`gcc -O3 -march=native`** and **`rustc -C opt-level=3 -C target-cpu=native`** for symmetric AVX2 comparison.

### 1. STRATA Performance Suite (`suite/performance/`, Wave 1)

Measured on Linux `x86_64` (Intel Xeon AVX2) via `PYTHONPATH=src python3 suite/run_suite.py` (2 warmups + 7 measured runs, median wall time, identical checksums verified across all compilers; `gcc 14.2.0`, `rustc 1.85.1 -C strip=symbols`; C and Rust dynamically link `libc`, while STRATA emits static zero-`libc` ELF64; full report in [suite/reports/latest.json](suite/reports/latest.json)):

| Workload | STRATA | C (`-O0`) | C (`-O2`) | C (`-O3 -march=native`) | Rust (`-O`) | Rust (`opt=3 native`) | Size (STRATA / C `-O2` / Rust) |
|---|---:|---:|---:|---:|---:|---:|---:|
| **`hash_table`** (open addressing + `Option<i64>`) | **5.43 ms** | 7.73 ms | 5.23 ms | 5.14 ms | 4.20 ms | 4.53 ms | **957 B** / 15.7 KB / 382.5 KB |
| **`soa_vs_aos`** (2M rows, AVX2 `SIMD=2`) | **36.64 ms** | 41.75 ms | 37.07 ms | 34.45 ms | 36.67 ms | 36.03 ms | **1,065 B** / 15.7 KB / 386.5 KB |
| **`memory_bw`** (L1/L2/RAM throughput) | **9.01 ms** | 26.36 ms | 7.91 ms | 7.42 ms | 5.74 ms | 5.82 ms | **679 B** / 15.6 KB / 382.5 KB |
| **`sorting`** (200K Heapsort) | **25.70 ms** | 51.15 ms | 15.50 ms | 23.29 ms | 26.47 ms | 26.37 ms | **1,019 B** / 15.6 KB / 386.5 KB |
| **`matmul`** (192×192 tiled 16×16) | **10.80 ms** | 19.61 ms | 6.03 ms | 2.65 ms | 3.90 ms | 23.10 ms | **1,370 B** / 15.7 KB / 386.5 KB |

All 5 workloads pass `@mutate(100)` mutation testing, unconditional W^X, and bit-for-bit reproducible ELF64 verification. (`soa_vs_aos` grew from 752 B to 1,065 B after adding runtime CPUID AVX2 detection + scalar fallback.)

### 2. Core Micro-Benchmarks (`benchmarks/run_benchmarks.py`)

STRATA, C, and Rust measured on the same Linux `x86_64` host (2 warmups + 7 runs, median, `gcc 14.2.0`, `rustc 1.85.1`). Java, Node.js, and Python 3.13 reference figures are retained from the earlier baseline `benchmarks/run_benchmarks.py` run:

| Benchmark | STRATA | C (`-O2`) | C (`-O3 -march=native`) | Rust (`-O`) | Rust (`opt=3 native`) | Java 21 | Node 20 | Python 3.13 | STRATA Size |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **SoA Table** (`10M` rows, AVX2) | **87.7 ms** | 83.1 ms | 87.6 ms | 81.2 ms | 87.5 ms | 193.4 ms | 149.0 ms | 2896.1 ms | **509 B** |
| **File I/O** (`50K` writes + `1.6 MB` copy) | **17.4 ms** | 18.2 ms | 18.7 ms | 20.1 ms | 20.4 ms | 74.9 ms | 66.6 ms | 44.7 ms | **615 B** |
| **Recursive `fib(35)`** | **19.2 ms** | 19.9 ms | 19.3 ms | 28.0 ms | 27.4 ms | 91.2 ms | 121.1 ms | 1313.9 ms | **535 B** |

---

## Quickstart

Install the standalone native compiler (`stratac`, Linux `x86_64`, zero dependencies):

```bash
curl -fsSL https://raw.githubusercontent.com/psiergiejuk/Strata/main/install.sh | sh
```

Or run the full zero-Python native toolchain from source (Linux `x86_64`, no Python runtime required):

```bash
# Bootstrap the 8-binary zero-Python native toolchain (bit-exact Stage 2 fixed point)
make bootstrap

# Scaffold a strata.toml project & run its built-in tests
./strata new my_app && cd my_app && ../strata test

# Run any .core program natively, or run all 25 example & suite files
./strata run examples/hello.core
./strata test examples/testing_demo.core
./strata test --all

# Cross-compile from Linux to Windows x64 (.exe) or 1-file SUEF v1 (Linux + Windows x86_64)
./strata build --target windows-x86_64 examples/hello.core -o /tmp/hello.exe
./strata build --target universal-x86_64 examples/hello.core -o /tmp/hello_universal.exe

# Inspect all 5 lowering layers + SIMD & Error Flow, or run full Verification Report
./strata xray examples/telemetry_engine.core
./strata verify examples/telemetry_engine.core
```

---

## Deep Dive: Architecture & Capabilities

STRATA lowers `.core` programs through a canonical 5-layer cascade:

```text
Core 4 (Ergonomics & Tests) → Core 3 (Scoped Arenas) → Core 2 (Portable Anchor) → Core 1 (Structured Assembly) → Core 0 (x86-64 Machine Code) → ELF64 / PE32+ / SUEF v1
```

### Compiler, Toolchain & Targets

- **Stage 2 Self-Hosting Compiler (`compiler/stratac.core`):** pure STRATA, zero `libc`, unconditional W^X. Compiles itself to a **bit-for-bit identical fixed point** (`stratac1 == stratac2`, `180,844 B`), reaches **`15/15` `suite/` parity** (`run` + `--test`), emits **Linux ELF64 and Windows PE32+** (`--target windows-x86_64`), supports W^X-safe `--protect`, diamond-import deduplication, module-scoped `mod_id` dispatch, `[]u8` fat returns, and runtime CPUID AVX2 dispatch. Detailed syntax and bugfix history lives in [CHANGELOG.md](CHANGELOG.md).
- **8-Binary Zero-Python Native Toolchain (`tools/`, `make bootstrap`):**
  - `build/stratac` (`189K`) — self-hosted compiler + native W^X REPL (`--repl`).
  - `build/strata` (`188K`) — zero-Python native CLI launcher (`tools/strata_cli.core`, behind POSIX `./strata`).
  - `build/strata-fetch` (`74K`) — zero-Python `path` + `git` dependency fetcher & deterministic SHA-256 `strata.lock` verifier (**171.2× faster** than Stage 0; skips `.git` and symlinks).
  - `build/strata-debug` (`59K`) — zero-Python native debugger / inspector (`strata debug`).
  - `build/strata-pack` (`50K`) — byte-identical SUEF v1 packer + RFC 4231 `HMAC-SHA256` signer/verifier.
  - `build/strata-mutate` (`46K`) — zero-Python mutation tester (`WNOHANG` + `SIGKILL` timeout, **5.1× faster** than Stage 0).
  - `build/strata-exec` (`39K`) — SUEF v1 Linux `binfmt_misc` loader & inspector (**50.6× faster** than Stage 0).
  - `build/strata-doc` (`30K`) — Markdown doc generator.
- **Native CLI Coverage (Zero Python Runtime):**
  - All 21 CLI subcommands (plus `project` and `dev`) execute natively via `build/strata` (or the checked-in official `bin/` toolchain right after `git clone`) and its 7 companion binaries — no Python runtime or fallback is used anywhere in the CLI, launcher, `Makefile`, or CI.
  - Official self-hosted Linux `x86_64` binaries are checked into `bin/` (`672K` total), so `make bootstrap` builds a bit-exact Stage 2 fixed point straight from `bin/stratac` (and `make promote` updates `bin/` after passing `./scripts/test.sh`). The historical Stage 0 Python compiler remains preserved in git tag `legacy-python-stage0` (`c4704a6`).
  - `--version` / `-v`, `features`, `new`, `project`, `clean`, `build [--json] [--protect] [--target ...]`, `run [--json]`, `test [--all] [<dir>] [--coverage] [--json]`, `bench [--json]`, `check [--json]`, `xray [--layer] [--json]`, `ir [--layer]`, `verify [--json]`, `fetch [--json]`, `mutate [--json]`, `doc [-o]`, `debug`, `dev`, `repl`, `exec`, `inspect [--json]`, `sign [--json]`, `verify-sig [--json]`.

- **Native W^X In-Memory REPL (`./strata repl` / `stratac --repl`, Linux `x86_64`):** compiles each line into an anonymous page executed via `__sys_wx_exec(code_ptr, size, arg0)` (`mprotect(RX) → call → mprotect(RW)`, **never `RWX`**, zero VM, zero `libc`). Supports up to 511 named variables, arithmetic/bitwise/short-circuit ops, `if/else`, and `:help` / `:vars` / `:reset` / `exit`. See [examples/wx_exec_demo.core](examples/wx_exec_demo.core).
- **1-File SUEF v1 Binary (`Linux + Windows x86_64`):** `--target universal-x86_64` produces a single file containing a valid W^X **PE32+** executable for Windows `x86_64` and an embedded Linux `x86_64` ELF64 slice launched from RAM via `memfd_create` + `execveat` using the **`binfmt_misc` loader `strata-exec`** (`/usr/local/bin/strata-exec`, installed by `./scripts/install-binfmt.sh`), with SHA-256 slice integrity (`./strata inspect --json`).
- **Opt-In Arena Stdlib & Optimizer v1.2:** zero-cost modules (`std.arena`, `std.list`, `std.dict`, `std.file`, `std.fs`, `std.io`, `std.codec`, `std.log` with JSONL default + `--log-path`/`--log-level`/`--log-cmd`/`--log-size`/`--log-format` + `strata log tail` + automatic `strata test` / `--json` failure capture & `strata debug` `logs` command, `std.string`, `std.sys`, `std.sync`, `std.channel`, `std.toml`, `std.json_scan`, `std.sha256` — 0 B overhead when unused) paired with Core 4 ergonomics (`guard cond else { ... }`, `when { cond => expr, else => expr }` — 0 B overhead in Core 0–2), Core 2 inlining, constant folding, strength reduction, TCO (Stage 0 + Stage 2 Additive TCO), LICM, caller-saved leaf regalloc, and Core 1 peepholes (disabled automatically in `-g` and `strata debug`). See [examples/ergonomics_demo.core](examples/ergonomics_demo.core).

### Native GUI, Concurrency & Lock-Free IPC

- **Zero-Libc Native GUI (`std.ui`) + Headless Testing + JSON `ui.dump()`:** arena-backed widget tree (`Window`, `VBox`, `HBox`, `Label`, `Button`, `Input`, `Checkbox`, `List`, modal `Dialog`) rendering via native Linux **Wayland** (`wl_shm`, zero `libwayland`/GTK/Qt) and native Windows **Win32** (`USER32`/`GDI32 StretchDIBits`) — with built-in headless layout assertions, visual snapshot hashing, and JSON `ui.dump()`.
- **OS Threads, Hardware Atomics, Subprocess & Shared Memory IPC (`std.ipc`):** native OS threads (`clone`+`futex` on Linux, `CreateThread` on Windows), lock-free `x86_64` atomics (`lock xadd`, `lock cmpxchg`, `mfence`), subprocess execution (`process.run`), `process.fork`/`wait`, and a 64 B cache-line-padded lock-free ring buffer (`MAP_SHARED` / `CreateFileMappingA`).

### Safety, Quality Engine & Integrity Tooling

- **Zero-Cost `Option<T>`, `Result<T, E>` & `@must_close`:** lowered to `(rax, rdx)` (0 B heap, 0 `.eh_frame`), `?` propagation, `must_use`, compile-time `@must_close` handle leak prevention (`E2002`), static `[Error Flow Diagnostics]` in `xray`, and Error Return Trace in `-g` debug builds.
- **Unconditional W^X & Transitive Effect Contracts:** zero `RWX` code paths in `elf64.py` and `pe64.py`; transitive `@no_alloc`, `@no_io`, `@no_syscall`, and `@pure` contracts checked at `Core 4 → Core 3`.
- **Mutation Testing (`@mutate(100)`) & Verification:** annotate functions with `@mutate(100)` inside `./strata test`, run whole-file analysis via `./strata mutate --json` (native `build/strata-mutate`), and generate SHA-256 verification reports via `./strata verify --json`.
- **Obfuscation & CI Integrity (`--protect`, `sign` / `verify-sig`):**
  - `./strata build --protect` applies W^X-safe per-string **XOR literal obfuscation + stack decode** to deter casual `strings` inspection (it is **not** cryptographic protection against reverse engineering or dynamic debugging).
  - `./strata sign` / `verify-sig` implements **symmetric `HMAC-SHA256` (RFC 4231)** integrity verification for **trusted CI pipelines** sharing a secret key (it is **not** asymmetric Ed25519 signing for untrusted public distribution).
- **Project Workflow (`strata.toml`), Registry-Free Packages & JSON Protocol:** `strata new` scaffolds `strata.toml`; `[dependencies]` supports local `path` and pinned `git` (`rev`) via native `build/strata-fetch` with deterministic `sha256` verification + `strata.lock`. Whole-program BFS tree-shaking drops unused imported functions/buffers (0 B / 0 `mmap`). All CLI commands emit unified JSON (`schema_version: "1.0"`, `E1001`–`E4001`). See [AGENTS.md](AGENTS.md) and [skills/strata/SKILL.md](skills/strata/SKILL.md).

### 15-Project STRATA Suite (`suite/`)

- **Performance (`suite/performance/`):** `matmul`, `soa_vs_aos`, `hash_table`, `sorting`, `memory_bw`.
- **Applications & Concurrency (`suite/applications/`, `suite/concurrency/`):** `csv_analytics`, `log_analyzer`, `mini_kv_db`, `thread_pool`, `ipc_pipeline`.
- **Platform, Quality, GUI & Agent (`suite/platform/`, `suite/quality/`, `suite/gui/`, `suite/toolchain/`):** `universal_cli` (SUEF v1), `json_fuzz` (200 fuzz cases), `contract_fortress`, `notes_app` (GUI + Headless + `ui.dump()`), `agent_challenge`.

### Self-Hosting Verification & Test Suite

```bash
# Run the zero-Python native test suite (14 groups: 21/21 CLI, SUEF, mutate, native_smoke.core, 14 E2E programs, 25 *.core suites)
./scripts/test.sh

# Bootstrap all 8 zero-Python native binaries
make bootstrap

# Exercise zero-Python native commands (including --protect, doc extraction, and test --all)
./strata --version
./strata build --protect examples/hello.core -o /tmp/hello_prot && /tmp/hello_prot
./strata doc examples/telemetry_engine.core
./strata test --all

# Launch the native W^X in-memory x86-64 REPL
make repl

# Verify Stage 2 self-hosted compiler bit-for-bit fixed point
./build/stratac compiler/stratac.core /tmp/stratac1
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
