# STRATA Language Tutorial

Welcome to **STRATA** — a layered native programming system (`Core 4 → Core 3 → Core 2 → Core 1 → Core 0 → Linux ELF64`) that compiles `.core` files directly to standalone x86-64 binaries with **zero `libc` dependency**.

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
pi: f64 = 3.14159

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

## 11. Self-Hosting Compiler (Stage 2 `stratac.core`)

STRATA ships with a **Stage 2 self-hosted compiler** ([compiler/stratac.core](../compiler/stratac.core)) written in 100% pure STRATA (`~107 KB`, zero `libc`, unconditional W^X ELF64):

```bash
./strata build compiler/stratac.core -o /tmp/stratac0
/tmp/stratac0 compiler/stratac.core /tmp/stratac1
/tmp/stratac1 compiler/stratac.core /tmp/stratac2
sha256sum /tmp/stratac1 /tmp/stratac2   # bit-for-bit identical fixed point!
```

`stratac.core` compiles itself in ~5 ms and supports W^X ELF64, `for`, `not`, `struct` (SROA), `defer`, `test`/`assert`/`with mock` (`--test`), `import`, `match`/`case`, `[]u8` slices, `-g` bounds checks, AVX2 SIMD `table.count`/`sum`, string interpolation, and `--xray`.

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
```

Any **surviving mutant** pinpoints an exact `file:line:col` boundary condition that your tests did not cover yet — with **0 bytes** added to production binaries.
