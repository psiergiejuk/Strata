# STRATA Language Tutorial

Welcome to **STRATA** — a layered native programming system (`Core 4 → Core 3 → Core 2 → Core 1 → Core 0 → Linux ELF64 / Windows PE32+ / SUEF v1`) that compiles `.core` files directly to standalone x86-64 binaries with **zero `libc` dependency**.

### Contents

- **Basics & Control Flow:** [1. Hello World](#1-hello-world--running-programs) · [2. Variables & Types](#2-variables-constants-and-types) · [3. Control Flow](#3-control-flow-if-match-loop) · [4. Functions & `@no_alloc`](#4-functions-recursion--no_alloc-contracts)
- **Data, Memory & Stdlib:** [5. Tables & AVX2 SIMD](#5-data-oriented-tables-soa--aos--avx2-simd) · [6. Arenas, `defer` & File I/O](#6-memory-model-arenas-defer--error-handling) · [7. Strings & Stdlib](#7-strings-u8-cli-arguments--standard-library)
- **Errors & Resource Safety:** [12. `enum`, `Result<T, E>`, `?`](#12-zero-cost-error-handling-enum-resultt-e-) · [18. `Option<T>` & `@must_close`](#18-zero-cost-optiont--must_close-resource-ownership)
- **Testing & Verification:** [8. Tests & Mocking](#8-built-in-testing-static-di--safe-mocking) · [10. Debugging](#10-debugging-strata-debug--elf64--g-symbols) · [16. Mutation Testing & Verify](#16-built-in-mutation-testing-mutate--strata-mutate--verification-strata-verify)
- **Systems, Platform & GUI:** [9. `core1 fn`](#9-single-module-descent-core1-fn) · [13. SUEF v1 Universal Binaries](#13-universal-native-binaries-suef-v1--1-file-for-linux--windows) · [14. Native GUI (`std.ui`)](#14-zero-libc-native-gui-stdui--headless-ui-tests--json-uidump) · [15. Concurrency & Atomics](#15-concurrency-hardware-atomics--subprocess) · [19. Shared-Memory IPC](#19-hardened-lock-free-shared-memory-ipc-stdipc)
- **Tooling, Modules & Suite:** [11. Stage 2 `stratac`](#11-self-hosting-compiler-stage-2-stratac) · [17. `strata.toml` & JSON Protocol](#17-project-workflow-stratatoml--unified-json-protocol) · [20. Zero-Python Toolchain & Optimizer v1.2](#20-zero-python-native-toolchain--optimizer-v12) · [21. 15-Project Suite](#21-the-15-project-strata-suite-suite) · [22. Modularity, `@target` & Packages (v0.7.0)](#22-modularity-target-extern--packages-v070) · [24. Core 4 & Core 5 Ergonomics (`0.8.0`/`0.9.0`)](#24-core-4--core-5-ergonomics-080090)
- **Production Features (R46–R58):** [25. Networking (`std.net` v2)](#25-networking-with-stdnet-v2-tcp-af_unix-epoll) · [26. `.spkg` Packages & Registries](#26-packages--static-registries-spkg-strata-pkg) · [27. Windows `.exe` Icons & SUEF v1](#27-windows-pe32-icons---icon--universal-suef-v1) · [28. Stack Budgets, Seccomp & Fuzzing](#28-static-stack-budgets-stracap-seccomp--fuzzing) · [29. Tensors & Opt-In Vulkan](#29-zero-gc-tensors-autograd--opt-in-vulkan-compute) · [30. REPL v4 & Golden Rules](#30-native-wx-repl-v3--golden-rules-gate)

> New to STRATA? Start with [GETTING_STARTED.md](GETTING_STARTED.md). Need exact grammar or API lookup? See [LANGUAGE_REFERENCE.md](LANGUAGE_REFERENCE.md), [STDLIB_REFERENCE.md](STDLIB_REFERENCE.md), and [COMPATIBILITY.md](COMPATIBILITY.md).

---

## 1. Hello World & Running Programs

Create `hello.core`:

```strata
print("Hello, STRATA!")
exit(0)
```

Run it directly, build a standalone binary, or inspect every compiler layer with `xray`:

```bash
./strata run hello.core
./strata build hello.core -o hello && ./hello
./strata xray hello.core --all
```

---

## 2. Variables, Constants, and Types

STRATA supports full scalar types (`i8..i64`, `u8..u64`, `bool`, `f64`), string slices (`[]u8`), char literals (`'a'`, `'\n'`), hex literals (`0xFF`), and compile-time `const`:

```strata
const LIMIT = 100
const NEWLINE = '\n'

x = 10
x += 5
x *= 2
mask = (0x1234 >> 8) & 0xFF
var var var pi: f64 = 3.14159

print(x)
print(mask)
exit(0)
```

---

## 3. Control Flow (`if`, `match`, `loop`)

```strata
i = 0
total = 0
loop i < 20 {
    i += 1
    if (i & 1) == 0 {
        continue
    }
    if i > 10 {
        break
    }
    total += i
}

match total {
    case 25 { print("Sum of odd numbers <= 10 is 25") }
    else { print("Unexpected") }
}
exit(total)
```

---

## 4. Functions, Recursion & `@no_alloc` Contracts

```strata
@no_alloc
fn fib(n: i64) -> i64 {
    if n <= 1 {
        return n
    }
    return fib(n - 1) + fib(n - 2)
}

print(fib(10))
exit(0)
```

Functions support arbitrary argument counts (System V AMD64 ABI registers + stack arguments) and `@no_alloc` contracts verified statically at `Core 4 → Core 3`.

---

## 5. Data-Oriented Tables (`SoA` / `AoS`) & AVX2 SIMD

Tables are backed by deterministic scoped `mmap`/`munmap` arenas (zero `malloc`, zero GC):

```strata
table sensors[1000000] {
    temp: i64
    limit: i64
}

i = 0
loop i < 1000000 {
    sensors.temp[i] = i
    sensors.limit[i] = 500000
    i += 1
}

# Automatically lowered to AVX2 4x i64 SIMD on SoA tables!
over = sensors.count(temp > limit)
print(over)
exit(0)
```

Use `@layout(AoS)` when you explicitly want row-major layout (`table sensors[100] @layout(AoS) { ... }`), and inspect SIMD vectorization diagnostics via `./strata xray file.core --layer core1`.

---

## 6. Memory Model, Arenas, `defer` & Error Handling

STRATA has **no `malloc` and no garbage collector**. Instead, memory is explicit and scoped:
- `table` and `buf` allocate deterministic `mmap` arenas and free them automatically via `munmap` on scope exit.
- Use `defer` to guarantee cleanup (files, sockets) in LIFO order on every exit path.
- Always check file/socket descriptors (`fd < 0` indicates a Linux errno failure):

```strata
buf data[4096]

rfd = file_open("input.txt", "r")
if rfd < 0 {
    print("Failed to open input.txt")
    exit(1)
}
defer file_close(rfd)

n = file_read(rfd, data, 4096)
data[0] = 'H'

# "wx" creates an executable file (0o755)
wfd = file_open("output.bin", "wx")
if wfd < 0 {
    exit(2)
}
defer file_close(wfd)

file_write_buf(wfd, data, n)
print("Wrote {n} bytes!")
exit(0)
```

For the full frozen ABI, W^X segment layout, and effect contracts (`@no_alloc`, `@no_io`), see [CORE2_CONTRACT.md](CORE2_CONTRACT.md).

---

## 7. Strings (`[]u8`), CLI Arguments & Standard Library

```strata
import std.math
import std.os
import std.time
import std.datetime
import std.re

s = "exit(42)"
print(s)
print(s.len)
print(s[0])

# Pure @no_alloc STRATA regex engine
if re.match("^\\w+\\(\\d+\\)$", s) == 1 {
    print("Valid exit call!")
}

# CLI arguments directly from Linux kernel stack
if os.argc() >= 2 {
    arg1 = os.argv(1)
    print(arg1)
}
exit(0)
```

---

## 8. Built-in Testing, Static DI & Safe Mocking

Tests are a **first-class part of STRATA** — no external test framework needed:

```strata
fn current_hour() -> i64 {
    return 22
}

fn is_business_hours() -> i64 {
    h = current_hour()
    if h >= 9 and h < 17 { return 1 }
    return 0
}

fn fake_noon() -> i64 { return 12 }

test "outside business hours by default" {
    assert(is_business_hours() == 0)
}

test "inside business hours with mocked clock" {
    with mock current_hour = fake_noon {
        assert(is_business_hours() == 1)
    }
}
```

Run tests natively with:
```bash
./strata test my_app.core
```

**Why this is safe and zero-cost:**
- `with mock` is **forbidden outside `test` blocks** (enforced at compile time with `ContractError`).
- Mock replacements are **signature-checked** at compile time (`TypeCheckError` on mismatch).
- `with mock` uses **isolated static call-graph specialization** — mocks work transitively across nested calls, never leak between tests, and add zero runtime indirection.
- In production builds (`./strata build` / `./strata run`), `test` blocks are type-checked (so tests never rot) and then **completely stripped before Core 3** — **0 bytes** of test or mock code exist in production binaries.

---

## 9. Single-Module Descent (`core1 fn`)

When you need exact hardware control without leaving STRATA, descend directly to Core 1 with checked `clobbers(...)`:

```strata
@arch(x86_64)
core1 fn get_pid() -> i64 clobbers(rax, rcx, r11) {
    rax = 39
    syscall
    ret
}
```

---

## 10. Debugging (`./strata debug` & ELF64 `-g` Symbols)

STRATA provides two complementary ways to debug `.core` programs:

1. **Interactive source-level debugger (`./strata debug`):**
   ```bash
   ./strata debug examples/fib.core
   ```
   Supports `b <line>` (breakpoints), `c` (continue), `s`/`n` (step), `p <var>` (print variable), `vars` (all locals), `bt` (backtrace), and `l` (list source).

2. **Native ELF64 symbol tables for `gdb` / `nm` / `readelf` (`-g`):**
   ```bash
   ./strata build -g examples/fib.core -o /tmp/fib
   readelf -s /tmp/fib
   gdb /tmp/fib
   ```
   Normal builds without `-g` emit minimal stripped ELF64 binaries with zero symbol overhead.

---

## 11. Self-Hosting Compiler (Stage 2 `stratac`)

STRATA ships with a **Stage 2 self-hosted compiler** split into 9 cohesive files under [`compiler/src/`](../compiler/src/) (deterministically assembled by `Makefile` into `build/stratac_all.core`, `324K` binary, zero `libc`, unconditional W^X ELF64):

```bash
make bootstrap
./build/stratac build/stratac_all.core /tmp/stratac1
/tmp/stratac1 build/stratac_all.core /tmp/stratac2
sha256sum /tmp/stratac1 /tmp/stratac2   # bit-for-bit identical fixed point!
```

`stratac` compiles itself in milliseconds and supports W^X ELF64, Windows PE32+, experimental `linux-arm64` AAPCS64 ELF64, native REPL v4 (`./strata repl`), `for`, `not`, `struct` (SROA) + static UFCS Level A, `scope a { ... }`, `defer`, `test`/`assert`/`with mock`/`gui_test` (`--test`), `import`, `match`/`case` (incl. multi-pattern), `[]u8` slices, `-g` bounds checks, AVX2 SIMD `table.count`/`sum`/`min`/`max`, string interpolation, zero-heap `fmt(...)`, and `--xray`.

---

## 12. Zero-Cost Error Handling (`enum`, `Result<T, E>`, `?`)

`Result<T, E>` lowers directly to the register pair `(rax, rdx)` (`rdx == 0` for `Ok`, `rdx == 1` for `Err`) — zero heap allocation and zero `.eh_frame` unwind tables. Ignoring a `Result` is a compile-time error (`must_use`).

```strata
enum MathErr {
    DivByZero
    Negative
}

@pure
@no_alloc
fn safe_div(a: i64, b: i64) -> Result<i64, MathErr> {
    if b == 0 {
        return Err(MathErr.DivByZero)
    }
    return Ok(a / b)
}

fn calc(a: i64, b: i64) -> Result<i64, MathErr> {
    q = safe_div(a, b)?
    return Ok(q * 10)
}

match calc(100, 5) {
    Ok(v) { print("Result: {v}") }
    Err(e) { print("Error code: {e}") }
}
exit(0)
```

Use `./strata xray file.core` to inspect static `[Error Flow Diagnostics]`, and `./strata build -g` to enable chronological Error Return Traces on `stderr`.

---

## 13. Universal Native Binaries (SUEF v1 — 1 File for Linux + Windows)

STRATA compiles the same `.core` source to Linux ELF64, Windows PE32+ (zero LLVM/MinGW), or a **single 1-file SUEF v1 Universal Executable** containing both native W^X binaries:

```bash
# Single targets
./strata build app.core -o app                                    # Linux x86-64 ELF64
./strata build --target windows-x86_64 app.core -o app.exe        # Windows x86-64 PE32+
./strata build --target all app.core -o app                       # Emits both app + app.exe

# 1-file Universal Native Binary (Windows PE32+ + SHA-256 verified Linux ELF64 overlay)
./strata build --target universal-x86_64 examples/ui_notes_app.core -o strata_notes.exe
./strata inspect strata_notes.exe
./strata exec strata_notes.exe
```

On Windows 10/11, `strata_notes.exe` runs directly with zero installation. On Linux, register the one-time `binfmt_misc` handler (without affecting Wine or regular `.exe` files) to run universal binaries directly with `./`:

```bash
./scripts/install-binfmt.sh
./strata_notes.exe
```

---

## 14. Zero-Libc Native GUI (`std.ui`) + Headless UI Tests + JSON `ui.dump()`

`std.ui` provides an arena-backed, zero-dependency UI toolkit (`Window`, `VBox`, `HBox`, `Label`, `Button`, `Input`, `Checkbox`, `List`, modal `Dialog`) with:
- **Native Linux Wayland** (`wl_shm` + `xdg_wm_base` + `wl_pointer` + `wl_keyboard` with 40 ms key repeat, zero `libc`/GTK/Qt)
- **Native Windows Win32** (`USER32.dll` + `GDI32.dll StretchDIBits`)
- **Built-in Headless UI Testing** (`assert_in_bounds`, `assert_no_overlap`, `click_at`, `type_text`, `render` visual snapshot hashing)
- **Android-style JSON UI Hierarchy Dump** (`ui.dump()`, schema `strata.ui.dump.v1`)

```strata
import std.ui

win = ui.window(800, 600)
box = ui.vbox(win, 24, 48, 420, 12)
lbl = ui.label(box, "STRATA UI", 420, 28)
inp = ui.input(box, "TYPE HERE...", 420, 36)
btn = ui.button(box, "SAVE", 140, 38)
lst = ui.list(box, 420, 96)
ui.list_add(lst, "ITEM ONE")
ui.list_add(lst, "ITEM TWO")
dlg = ui.dialog("SAVED", "DONE!", 320, 130)
ui.layout()

if ui.open("My STRATA App") == 0 {
    loop ui.is_open() == 1 {
        ev = ui.poll_event()
        if ev == btn {
            ui.dialog_open(dlg)
            ui.redraw()
        }
    }
    ui.close()
}
ui.dump()
exit(0)
```

See full runnable examples with 10–12 built-in UI tests in [examples/ui_notes_app.core](../examples/ui_notes_app.core) and [examples/ui_dashboard_app.core](../examples/ui_dashboard_app.core).

---

## 15. Concurrency, Hardware Atomics & Subprocess

STRATA provides zero-libc concurrency primitives for both Linux and Windows:
- **OS Threads**: `thread_spawn(worker_fn, arg)` / `thread_join(handle)` (Linux `clone` + `futex`, Windows `CreateThread` + `WaitForSingleObject`, 0% CPU wait)
- **Hardware Atomics (`std.atomic`)**: `atomic.add` (`lock xadd`), `atomic.cas` (`lock cmpxchg`), `atomic.load`, `atomic.store`, `atomic.fence` (`mfence`)
- **Subprocess & Multiprocessing (`std.process`)**: `process.run(cmd)` (Linux `fork`+`execve`+`wait4`, Windows `CreateProcessA`), `process.fork()`, `process.wait(pid)`
- **Zero-Copy Shared Memory IPC (`std.ipc`)**: 64 B cache-line-padded lock-free ring buffer (`ipc.create`, `ipc.try_push`, `ipc.push`, `ipc.pop`, `ipc.destroy`) backed by Linux `MAP_SHARED` and Windows `CreateFileMappingA`/`MapViewOfFile` (see [examples/ipc_demo.core](../examples/ipc_demo.core))

```strata
import std.atomic
import std.process

buf counter[8]

fn worker(n: i64) -> i64 {
    sl = counter[0..8]
    ptr = atomic.slice_ptr(sl)
    for i in 0..n {
        atomic.add(ptr, 1)
    }
    return n
}

t1 = thread_spawn(worker, 10000)
t2 = thread_spawn(worker, 10000)
r1 = thread_join(t1)
r2 = thread_join(t2)
rc = process.run("exit 0")
print("r1={r1} r2={r2} rc={rc}")
exit(0)
```

See [examples/concurrency_demo.core](../examples/concurrency_demo.core) for full tests including 4 concurrent threads performing 40,000 lock-free atomic increments.

---

## 16. Built-in Mutation Testing (`@mutate` & `strata mutate`) & Verification (`strata verify`)

Just like unit tests (`test "..."`) are a first-class part of STRATA, **mutation testing is built directly into the language** via `@mutate` / `@mutate(N)` contracts:

```strata
@mutate(100)
fn is_adult(age: i64) -> i64 {
    if age >= 18 {
        return 1
    }
    return 0
}

test "exact boundary 18 kills every mutant" {
    assert(is_adult(17) == 0)
    assert(is_adult(18) == 1)
}
```

When you run `./strata test my_app.core`, STRATA automatically mutates every `@mutate`-annotated function (`<`↔`<=`, `==`↔`!=`, `+`↔`-`, `*`↔`/`, `and`↔`or`), runs your native tests in RAM (`memfd_create`), and fails the test run if any function drops below its required mutation score — while adding **0 bytes** to production binaries!

You can also run mutation testing across an entire file from the CLI:

```bash
# Human-readable mutation report
./strata mutate examples/testing_demo.core

# Machine-readable JSON report for CI & AI agents (fail if score < 100%)
./strata mutate --json --min-score 100 my_app.core

# Full Verification Report (W^X, effect contracts, SIMD, reproducible SHA-256, tests)
./strata verify --json examples/telemetry_engine.core

# Zero-Python native toolchain equivalents (uses build/ or official bin/)
./strata mutate --json --min-score 100 my_app.core
./strata verify --json examples/telemetry_engine.core
./strata bench --json my_app.core
./strata check --json examples/telemetry_engine.core
./strata xray --native examples/telemetry_engine.core
```

Any **surviving mutant** pinpoints an exact `file:line:col` boundary condition that your tests did not cover yet — with **0 bytes** added to production binaries.


---

## 17. Project Workflow (`strata.toml`) & Unified JSON Protocol

Instead of passing file paths and target flags on every command, STRATA supports a zero-dependency project manifest (`strata.toml`):

```bash
./strata new my_app
cd my_app
strata test --json
strata build --json
strata run
strata verify --json
strata clean --json
```

A generated `strata.toml`:

```toml
[project]
name = "my_app"
version = "0.1.0"
entry = "main.core"

[build]
target = "universal-x86_64"   # linux-x86_64 | windows-x86_64 | universal-x86_64 | all
output_dir = "build"
protect = false
debug = false

[quality]
min_mutate_score = 100
```

Every CLI command (`check`, `build`, `test`, `verify`, `mutate`, `bench`, `xray`, `inspect`, `sign`, `verify-sig`, `clean`) supports `--json` and emits the unified **STRATA JSON Protocol** (`schema_version: "1.0"`, `ok`, `command`, and stable error codes `E1001`–`E9004`).

---

## 18. Zero-Cost `Option<T>` & `@must_close` Resource Ownership

STRATA distinguishes **absence of a value** (`Option<T>`) from **typed errors** (`Result<T, E>`), both using the same zero-cost dual-register ABI `(rax, rdx)` with 0 bytes of heap allocation:

```strata
fn find_even(x: i64) -> Option<i64> {
    if (x & 1) == 0 {
        return Some(x / 2)
    }
    return None
}

fn double_even(x: i64) -> Option<i64> {
    half = find_even(x)?
    return Some(half * 4)
}

match double_even(10) {
    Some(v) { print("found={v}") }
    None { print("missing") }
}
```

For OS/memory handles (shared memory rings, database handles, file descriptors), annotate the producer with **`@must_close`**. The compiler verifies at compile time (0 bytes runtime overhead) that every acquired handle is either closed (via `defer` or a cleanup call) or returned to the caller — otherwise compilation fails with `E2002`:

```strata
@must_close
@no_alloc
fn db_open() -> i64 {
    return 1
}

fn db_close(handle: i64) -> i64 {
    return 0
}

fn use_db() -> i64 {
    db = db_open()
    defer db_close(db)   # Required! Omitting this fails at compile time with E2002.
    return 0
}
```

See [suite/applications/mini_kv_db/main.core](../suite/applications/mini_kv_db/main.core) and [suite/quality/contract_fortress/main.core](../suite/quality/contract_fortress/main.core) for full verified examples.

---

## 19. Hardened Lock-Free Shared Memory IPC (`std.ipc`)

`std.ipc` provides a 64-byte cache-line-padded lock-free ring buffer (`MAP_SHARED` on Linux, `CreateFileMappingA`/`MapViewOfFile` on Windows) with zero kernel copies on the fast path, `@must_close` leak checking, hybrid spin+sleep (~0% idle CPU), `pop_timeout`, and `close` wakeup:

```strata
import std.ipc
import std.process

ring = ipc.create(128)
defer ipc.destroy(ring)

pid = process.fork()
if pid == 0 {
    for i in 1..2001 {
        ipc.push(ring, i)
    }
    exit(0)
}
total = 0
for i in 1..2001 {
    total = total + ipc.pop_timeout(ring, 5000, 0)
}
process.wait(pid)
print("total={total}")
exit(0)
```

See [examples/ipc_demo.core](../examples/ipc_demo.core) and [suite/concurrency/ipc_pipeline/main.core](../suite/concurrency/ipc_pipeline/main.core).

---

## 20. Zero-Python Native Toolchain & Optimizer v1.2

STRATA ships a **100% pure-STRATA, zero-Python binary toolchain** compiled by the self-hosting Stage 2 compiler:

| Tool | Source | Size | Capability |
|---|---|---:|---|
| `stratac` | [`compiler/src/`](../compiler/src/) → `build/stratac_all.core` | 1002K | Self-hosting Stage 2 compiler (`Stage 2 == Stage 3` bit-for-bit): W^X Linux ELF64 + W^X Windows PE32+ (`--windows`) + experimental `--arm64`/`--android`/`--rv32`, structured diagnostics (57 codes `E1001`–`E9006`, see [ERRORS.md](ERRORS.md)), `core1 fn`, `enum`, `Option`/`Result`/`?`, AVX2 SIMD, SHM IPC, OS threads, `scope`, `for ... in`, static UFCS Level A, `--xray`, `--json` (pass flags before `<input.core> <output_bin>`) |
| `strata-exec` | [tools/strata_exec.core](../tools/strata_exec.core) | 80K | Zero-Python SUEF v1 loader (`memfd_create` + `execveat`, **50.6× faster** than Python) + FIPS 180-4 SHA-256 + `--inspect` JSON |
| `strata-pack` | [tools/strata_pack.core](../tools/strata_pack.core) | 87K | Streaming SUEF v1 packer (byte-identical to Python) + RFC 4231 HMAC-SHA256 `sign` / `verify-sig` |

The historical Stage 0 compiler (preserved in git tag `legacy-python-stage0`) also introduced **Optimizer v1.2** (automatically disabled under `-g` debug and `strata debug`):
- **Core 2 → Core 2:** pure `i64` function inlining, Constant Folding & Propagation, Algebraic Simplification, Strength Reduction (`* 2^k → << k`), Dead Code Elimination, and Direct + Additive Tail Call Optimization (TCO).
- **Register Allocation & Core 1 → Core 1:** loop-depth weighted register allocation, Global Arena Base Hoisting (LICM), leaf caller-saved `rdi`/`rsi` allocation, `push/pop` folding, `CmpImm` (`cmp reg, imm8`), `CmpReg`/`AddReg` move folding (skipping `@raw_asm` user blocks), frame-pointer omission, and base-case shrink-wrapping.

---

## 21. The 15-Project STRATA Suite (`suite/`)

The repository includes a **15-project verified suite** organized in 3 waves — every single project has a `strata.toml`, `@mutate(100)` contracts, W^X verification, reproducible SHA-256, and CI coverage:

### Wave 1 — Performance & Memory (`suite/performance/`, with C `-O0/-O2` & Rust `-O` references)
Run all 5 benchmarks and regenerate `suite/reports/latest.json`:
```bash
python3 suite/run_suite.py
```
1. **[matmul](../suite/performance/matmul/main.core)** — 192×192 cache-tiled (16×16) matrix multiplication.
2. **[soa_vs_aos](../suite/performance/soa_vs_aos/main.core)** — 2M-row columnar SoA with AVX2 SIMD (`count` + `sum`).
3. **[hash_table](../suite/performance/hash_table/main.core)** — zero-malloc 131K-slot open-addressing hash table returning `Option<i64>`.
4. **[sorting](../suite/performance/sorting/main.core)** — iterative in-place Heapsort on 200K `i64` elements (`35.36 ms` vs `gcc -O0` `45.86 ms` / stripped `rustc -O` `27.86 ms` in `suite/reports/latest.json`).
5. **[memory_bw](../suite/performance/memory_bw/main.core)** — L1 (16 KB) vs L2 (256 KB) vs RAM (8 MB) streaming throughput.

### Wave 2 — Applications & Concurrency (`suite/applications/`, `suite/concurrency/`)
6. **[csv_analytics](../suite/applications/csv_analytics/main.core)** — zero-malloc CSV parser + SoA AVX2 aggregations + category grouping.
7. **[log_analyzer](../suite/applications/log_analyzer/main.core)** — structured log severity classifier (`enum Level`).
8. **[mini_kv_db](../suite/applications/mini_kv_db/main.core)** — arena KV engine with `Option<i64>`, `@must_close`, `defer`, and tombstone deletes.
9. **[thread_pool](../suite/concurrency/thread_pool/main.core)** — 4 OS threads + lock-free `std.atomic` fan-out over 40,000 items.
10. **[ipc_pipeline](../suite/concurrency/ipc_pipeline/main.core)** — 2-process `fork`/`wait` + `@must_close` `std.ipc` ring buffer pipeline.

### Wave 3 — Platform, Quality, GUI & Agent (`suite/platform/`, `suite/quality/`, `suite/gui/`, `suite/toolchain/`)
11. **[universal_cli](../suite/platform/universal_cli/main.core)** — 1-file SUEF v1 Linux+Windows CLI built via `strata.toml`.
12. **[json_fuzz](../suite/quality/json_fuzz/main.core)** — zero-malloc JSON structural validator + 200 deterministic fuzz inputs.
13. **[contract_fortress](../suite/quality/contract_fortress/main.core)** — `@pure`, `@no_alloc`, `@no_io`, `@no_syscall`, `@must_close`, `defer`, `Result`/`?`, `with mock`, `@mutate(100)`.
14. **[notes_app](../suite/gui/notes_app/main.core)** — universal GUI project with headless UI layout/input/pixel tests + JSON `ui.dump()`.
15. **[agent_challenge](../suite/toolchain/agent_challenge/main.core)** — full end-to-end AI agent JSON Protocol verification (`check` → `test` → `verify` → `xray` → `build` SUEF → `inspect` → `exec` → `clean`).

---

## 22. Modularity, `@target`, `extern` & Packages (v0.7.0)

v0.7.0 adds explicit module visibility, zero-bloat dead-code elimination, OS-conditional compilation, direct Win32 DLL imports, and registry-free dependencies:

- **`pub fn` & whole-program BFS tree-shaking:** mark exported module functions with `pub fn`; unreachable functions and unused global `buf`/`table` arenas are stripped before codegen (0 bytes and 0 `mmap` overhead).
- **`@target(linux)` / `@target(windows)` & `extern "<DLL>" fn ...`:** write cross-platform modules in one file without preprocessor macros (Windows calls emit Win64 ABI thunks and dynamic PE32+ IAT entries):

```strata
@target(linux)
@arch(x86_64)
core1 fn current_pid() -> i64 clobbers(rax, rcx, r11) {
    rax = 39
    syscall
    ret
}

@target(windows)
extern "KERNEL32.dll" fn GetCurrentProcessId() -> i64

@target(windows)
pub fn current_pid() -> i64 {
    return GetCurrentProcessId()
}

print(current_pid())
exit(0)
```

- **Registry-free packages (`strata.toml` `[dependencies]` + `strata fetch`):** pin local `path` or `git` dependencies with `rev` and deterministic `sha256` digests, locked in `strata.lock`:

```toml
[dependencies]
mymath = { path = "../mymath", sha256 = "<hex64>" }
gitpkg = { git = "https://example.com/repo.git", rev = "<commit>", sha256 = "<hex64>" }
```

```bash
./strata fetch --json
```

---

## Ergonomics, Opt-In Arena Stdlib & Native W^X REPL (M1–M4)

Without adding a GC, hidden `malloc`, or VM, M1–M4 deliver everyday ergonomics in Core 4 and opt-in `std/*` modules (**0 bytes** emitted when unused):

- **`%` modulo** (integer-only C/x86 `idiv` truncation toward zero; constant `% 0` and `f64 % ...` are compile-time errors).
- **`if ... { ... } else { ... }` expressions** (including `else if` chains and nested expressions, short-circuiting).
- **Expression interpolation `{expr}` inside `print(...)`** (JSON braces and unknown identifiers stay literal).
- **Implicit `exit(0)`** at program end when omitted (works with `./strata run <file.core>`).
- **Opt-in arena stdlib:** `std.arena` (bump arena with `mark`/`reset_to`/`destroy`), `std.list` (contiguous `i64` list), `std.dict` (open-addressing hash map), `std.file` (`can_read`, `write_text`, `append_text`, `write_exec`), and `std.string` (`eq`, `index_of`, `trim_left`, `trim_right`, `count_parts`, `split_nth`).

```strata
import std.arena
import std.list
import std.dict

a = arena.new(65536)
defer arena.destroy(a)

xs = list.make(a, 16)
list.push(xs, 10)
list.push(xs, 32)

m = dict.init(a, 8)
dict.put(m, 1, list.total(xs))

v = dict.fetch(m, 1, 0)
label = if v > 40 { 1 } else { 0 }
print("sum={v} mod={v % 10} flag={label} next={if v == 42 { v + 1 } else { 0 }}")
```

Run the native REPL on Linux (zero `libc`, static W^X, zero VM):

```bash
./strata repl                      # REPL v4 — build/strata-repl, incremental stratac
./strata repl examples/fib.core    # preload a script
```

The legacy in-memory W^X **REPL v3** (`./strata repl --jit`, `./build/stratac --repl`) was removed in
`v0.9.1` — it cost 42.6 KB of the G7 compiler budget and REPL v4 covers the same ground. Both entry
points now print an explicit error and exit `2`. The `__sys_wx_exec` primitive itself is still there
(strict `RW → RX → call → RW`, never `RWX`): see [examples/wx_exec_demo.core](../examples/wx_exec_demo.core).

Inside the REPL, evaluate expressions (`+ - * / %`, `<< >> & ^ |`, comparisons, short-circuit `and`/`or`, `not`, `if ... { ... } else { ... }`), assign named variables (`=`, `+=`, `-=`, `*=`), and run `:vars`, `:reset`, `:help`, or `exit`. See runnable examples: [examples/ergonomics_demo.core](../examples/ergonomics_demo.core) and [examples/wx_exec_demo.core](../examples/wx_exec_demo.core).

> **Quick note on syntax traps:** `match` arms omit `=>` and commas (`Ok(v) { ... }`), `%` modulo is integer-only (C/x86 `idiv` semantics; constant `% 0` rejected), `table.count(...)` supports only `>`, `<`, and `==` (with signed `i64` constants), and `?` only wraps calls (`foo()?`) without mixing `Option<T>` and `Result<T, E>`. Stage 2 `stratac` now supports `[]u8` fat returns from functions (full parity for `std.string.trim`, `trim_left`, `trim_right`, `split_nth`) and module-scoped `mod_id` dispatch. See [AGENTS.md](../AGENTS.md) and [skills/strata/SKILL.md](../skills/strata/SKILL.md).

---

## 23. Ergonomic Core 4 Syntax, `std.sys` & Zero-Python Native Toolchain (S0–S3)

STRATA keeps zero GC, zero hidden allocations, and an unchanged Core 0–2 anchor while trimming boilerplate across the compiler (`compiler/src/*.core`):

- **Named global scalars & grouped declarations:** `var counter: i64 = 10` and `var a, b, c: i64` / `var x, y: i64 = 7` (supports `+=`, `-=`, `*=`, hex/negative initializers, and `{name}` interpolation in `print(...)`; lowered to static `rwdata` slots in Stage 2 and `__gv_<stem>` SoA table in Stage 0).
- **Bare `return`:** omit `0` inside void helpers (`return`).
- **Parenthesized boolean conditions:** `(a and b) or c` and `((a or b) and c)` in `if` and `loop`.
- **Single-expression functions:** `fn add3(a: i64, b: i64, c: i64) -> i64 = a + b + c` and `fn abs_v(v: i64) -> i64 = if v < 0 { 0 - v } else { v }`.
- **Static table initializers:** `table k[4] = [0x428a2f98, -7, 0, 123456]` creates a 1-column `v: i64` SoA table (accessed as `k.v[i]`); supports multi-line lists, optional trailing comma, hex/negative integers, and preserves values in imported modules and `strata test`.
- **Hardware-friendly control flow (`guard` / `when`):** `guard cond else { return -1 }` (early-exit desugar) and `when { cond => expr, ..., else => expr }` (multi-branch expression, 0 B overhead in Core 0–2).
- **Zero-libc stdlib batteries:** `std.sys` (Linux x86-64 `core1` syscalls), `std.sync` (`Mutex`, `Once`, `WaitGroup`, `RwLock`, `Semaphore`, `Condvar`, `Barrier`), `std.channel` (bounded MPMC ring buffer), `std.fs`, `std.io` (`BufReader`/`BufWriter`), `std.codec` (endian/hex/Base64/UTF-8), `std.log` (thread-safe JSONL/text/syslog Flight Recorder + shared `*.ring` + `strata log tail`), `std.toml`, `std.json_scan`, and `std.sha256` — 0 B overhead when unused.
- **Zero-Python native toolchain (`build/` + `make bootstrap` — 13 core binaries + 2 adapters = 15 binaries):** `strata` (`./strata` launcher), `stratac` (self-hosted compiler with diamond-import deduplication, W^X `--protect`, `--icon`, and `--log-*` build flags), `strata-core-level` (Core 0–7 enforcer), `strata-c67` (Core 6/7 lowering), `strata-repl` (REPL v4), `strata-fmt` (source formatter v1), `strata-pkg` (`.spkg` package manager), `strata-exec`, `strata-pack`, `strata-doc`, `strata-mutate`, `strata-fetch`, and `strata-debug`, plus editor/agent adapters **`strata-lsp`** and **`strata-mcp`** (shared `tools/strata_common.core` & `std/sha256.core`). Official frozen seed binaries live in `bin/` (no Python runtime required).

```strata
import std.sys

var calls: i64
var x, y: i64 = 7
table lut[4] = [0x428a2f98, -7, 0, 123456]

fn abs_v(v: i64) -> i64 = if v < 0 { 0 - v } else { v }
fn bump() {
    calls += 1
    if calls < 0 { return }
}

bump()
if (calls == 1 and x == 7) or y == 0 {
    print("{calls} {abs_v(lut.v[1])} {lut.v[3]}")
}
```

---

## 24. Core 4 & Core 5 Ergonomics (`0.8.0`/`0.9.0`)

Rounds 37–41 add everyday collections, zero-copy iteration, scoped arena rewind, static value methods, and ergonomic error helpers with **zero GC and zero hidden heap allocation**. See the full guide with API tables and side-by-side comparisons vs Python, Java, and Rust in [docs/CORE4_CORE5.md](CORE4_CORE5.md).

- **Core 4 (`examples/core4_demo.core`):** `std.list` (`i64`), `std.flist` (`f64`), `std.strlist` (`[]u8`), `std.strbuf`, `std.dict` iteration (`next_slot`/`slot_key`/`slot_val`), `O(n)` `std.string` cursors (zero imports), `unwrap_or(r, fallback)`, `unwrap_err(r)`, `expect(r, "msg")`, and `s == "lit"` / `s != "lit"`.
- **Core 5 (`examples/core5_demo.core`):** `slice_from_raw(ptr, len)`, zero-copy `strlist.get` / `strbuf.slice`, `for ... in list(l) / flist(l) / strlist(l) / dict(d) / lines(doc) / split(s, delim)`, deterministic `scope a { ... }` rewind (incl. `break`/`continue` unwind, max nesting `< 32`), static UFCS Level A (`fn Type.method(self: Type, ...) [-> Type]`), and top-level `?`.

```bash
./build/strata run examples/core4_demo.core
./build/strata run examples/core5_demo.core
```

---

## 25. Networking with `std.net` v2 (TCP, `AF_UNIX`, `epoll`)

`std.net` v2 (`@target(linux)`, zero `libc`) uses a **32-slot lock-free `atomic.cas` scratch pool** for socket operations (no lock held across blocking syscalls), `MSG_NOSIGNAL` writes (no `SIGPIPE`), half-close `shutdown`, socket options, peer address lookup, `poll_many`, `epoll`, and `AF_UNIX` helpers.

*(Remember: `stratac` does not yet read `const` values across modules, so pass integer literals such as `IPPROTO_TCP=6`, `TCP_NODELAY=1`, `SHUT_WR=1`, `EPOLLIN=1`.)*

```strata
import std.net
import std.sys

buf rx[128]
buf ev[24]

sfd = net.tcp_listen(0)           # port 0 = OS-assigned ephemeral port
defer net.close(sfd)
port = net.sock_port(sfd)

cfd = net.tcp_connect_timeout(net.ipv4(127, 0, 0, 1), port, 2000)
defer net.close(cfd)
net.set_nodelay(cfd, 1)           # IPPROTO_TCP=6, TCP_NODELAY=1

afd = net.accept_timeout(sfd, 2000)
defer net.close(afd)

ep = net.epoll_create()
defer net.close(ep)
net.epoll_add(ep, afd, 1, 42)     # EPOLLIN=1, arbitrary u64 tag=42

net.write_str(cfd, "ping")
net.shutdown(cfd, 1)              # SHUT_WR=1 half-close

ready = net.epoll_wait(ep, ev.ptr, 2, 1000)
if ready == 1 and net.epoll_ev_data(ev.ptr, 0) == 42 {
    n = net.read_timeout(afd, rx.ptr, 128, 1000)
    print("received {n} bytes from peer port {net.peer_port(afd)}")
}
```

For full HTTP/TCP server usage, see [examples/http_server.core](../examples/http_server.core) and [tests/std/test_net.core](../tests/std/test_net.core).

---

## 26. Packages & Static Registries (`.spkg`, `strata-pkg`)

STRATA ships a pure-STRATA package manager (`build/strata-pkg`) with **SemVer 2.0.0** ranges (`^`, `~`, `>=`, `<=`, conjunctions), transitive BFS dependency resolution (depth `<= 8`, max `64` deps), cycle/conflict checks, deterministic `strata.lock` (`2.0`), caching, and optional **HMAC-SHA256** index signing:

```bash
# Consume packages from a static HTTP(S) or file:// registry
./strata search mathx --registry https://packages.example.com
./strata add mathx@^1.2.0 --registry https://packages.example.com
./strata sync --frozen --offline   # offline reproducible restore from cache + strata.lock
./strata update mathx
./strata list
./strata tree
./strata cache list
./strata remove mathx

# Publish your own package & signed index
./strata pkg pack ./my_lib -o ./reg/packages/my_lib-1.0.0.spkg --desc "helper lib"
./strata pkg index ./reg/packages -o ./reg/index.json \
    --base-url "https://packages.example.com/packages/" \
    --key-file ./index.key
```

See [PACKAGES.md](PACKAGES.md) for deployment (including Alwaysdata static hosting), security notes, and archive format details.

---

## 27. Windows PE32+ Icons (`--icon`) & Universal SUEF v1

Embed a real Windows **`.rsrc`** icon section (`RT_ICON = 3`, `RT_GROUP_ICON = 14`, strictly read-only `0x40000040`, W^X) directly from any valid **`.ico`** file (`1..32` images, `<= 512 KB`, BMP/DIB or PNG 256×256):

```bash
# Standalone Windows x86-64 .exe with icon
./strata build --target windows-x86_64 --icon app.ico examples/hello.core -o app.exe

# 1-file Universal Linux + Windows SUEF v1 binary (icon embedded in outer PE32+)
./strata build --target universal-x86_64 --icon app.ico examples/hello.core -o app_uni.exe
./strata inspect app_uni.exe --json

# Build both Linux ELF64 and Windows PE32+ (icon applied to .exe only)
./strata build --target all --icon app.ico examples/hello.core -o app
```

Or configure it declaratively in `strata.toml` (path resolved relative to `strata.toml`):

```toml
[build]
target = "windows-x86_64"
icon = "assets/app.ico"
```

On Linux `x86_64`, `--icon` still validates the `.ico` and prints a note to `stderr` explaining that ELF64 requires a `.desktop` file for desktop icons (`--json` stdout stays pure JSON).

---

## 28. Static Stack Budgets, `STRACAP`, Seccomp & Fuzzing

Every default Linux ELF64 binary appends a non-loaded 72-byte **`STRACAP\x01`** trailer encoding its static stack upper bound, capability bitmask, and 384-bit syscall reachability bitmap:

```strata
@no_recurse
fn safe_add(a: i64, b: i64) -> i64 = a + b
```

Enforce budgets, emit BPF seccomp policies, verify compiled artifacts, and run built-in fuzzing:

```bash
./strata build --stack-budget 16384 --emit-seccomp app.core -o app
./strata verify app --max-stack 16384 --allow-caps io,mem --require-seccomp --json
./strata fuzz app.core --fn parse_input --iters 1000
```

See [TOOLS_REFERENCE.md](TOOLS_REFERENCE.md) for the complete reference covering `strata test`, `strata log tail` + `--log-*` Flight Recorder, `strata dev` (all 7 endpoints & 11 `dev proc` ops), `strata xray`/`ir`, `strata verify`, `strata fuzz`, `strata mutate`, and `strata debug`.

---

## 29. Zero-GC Tensors, Autograd & Opt-In Vulkan Compute

`std.tensor` provides nominal handle types (`Tensor` for `f64`, `TensorF32` for `f32`, `TensorBF16`, `TensorFP16`), 3-tier runtime-dispatched SIMD (**AVX-512 → AVX2+FMA → SSE2 scalar**), reverse-mode autograd, `.stw` checkpoints, `Conv2D`, `LayerNorm`, `Multi-Head Attention`, and a Pre-LN `Transformer` block:

```strata
import std.tensor

tensor.ctx_new(16 * 1024 * 1024)
defer tensor.ctx_destroy()

a = tensor.full_f32_2d(64, 64, 1.0)
b = tensor.full_f32_2d(64, 64, 2.0)
c = tensor.matmul_f32(a, b)
print("c[0,0]={tensor.get2_f32(c, 0, 0)} avx2_fma={tensor.has_avx2_fma()}")
```

Run the CPU and opt-in GPU benchmarks (default builds stay strictly static; `--vulkan` opts into dynamic `libvulkan.so.1` + pure-STRATA SPIR-V 1.3 shaders):

```bash
./strata run examples/tensor_bench.core
./strata run --vulkan examples/vulkan_bench.core
./strata test --vulkan tests/std/test_vulkan.core
```

---

## 30. Native REPL v4 & Golden Rules Gate

REPL **v4** (`./strata repl` / `build/strata-repl`) compiles each entry incrementally through `stratac`, keeps transactional rollback, supports `import std.*`, `f64`, `struct`, `enum`, `table`, `buf`, `match` and Core 6/7 syntax through automatic `strata-c67` lowering, and offers `:help`, `:vars`, `:fns`, `:decls`, `:imports`, `:history`, `:save`, `:time`, `:type`, `:del`, `:clear`, `:reset` plus chunked `:load <file>`, a `termios` TTY editor and script preload. The in-memory JIT REPL v3 was removed in `v0.9.1`:

```bash
./strata repl
# Inside REPL v4:
# sq = fn(x: i64) -> i64 = x * x
# sq(7)         => 49
# :fns
# :load examples/fib.core
# :reset
# :quit

# Or preload a file directly:
./strata repl examples/fib.core
```

Before submitting changes, run the zero-Python Golden Rules gate (enforces zero Python runtime/scripts, static zero-`libc`/W^X binaries, `features` JSON synced with all **64** `std/*.core` modules, no `malloc`/`free`/`extern "C"` in `std/`, file/function size ratchets, shared helpers, size budgets, and valid doc links):

```bash
./scripts/check_golden.sh
./scripts/test.sh          # all 29 groups including Golden Rules (9/9)
```
