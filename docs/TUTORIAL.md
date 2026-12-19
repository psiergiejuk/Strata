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

## 11. Self-Hosting Roadmap (Stage 1 Subset → Stage 2)

STRATA currently ships with a **Stage 1 self-hosted compiler** ([compiler/stratac.core](../compiler/stratac.core)) written in 100% pure STRATA (`51 KB`, zero `libc`):

```bash
./strata build compiler/stratac.core -o /tmp/stratac0
/tmp/stratac0 compiler/stratac.core /tmp/stratac1
/tmp/stratac1 compiler/stratac.core /tmp/stratac2
sha256sum /tmp/stratac1 /tmp/stratac2   # bit-for-bit identical!
```

**Important distinction:**
- **Stage 1 (`stratac.core`)** compiles a self-sufficient language subset (`fn`, recursion, `if`/`else`, `loop`/`break`/`continue`, `buf`, `table`, `const`, char/hex literals, bitwise ops, `+=`/`-=`/`*=`, `os.argc`/`argv`, `file_*`, `print`, `exit`) — enough to compile itself to a bit-identical fixed point.
- **Stage 2 (Roadmap)** migrates the full layered cascade (`Core 4 → Core 3 → Core 2 → Core 1 → Core 0`, `import`, `test`/`with mock`, `struct`, `defer`, AVX2 SIMD, `xray`) into pure STRATA against the frozen [Core 2 Memory Contract](CORE2_CONTRACT.md), allowing Python to be retired completely.
