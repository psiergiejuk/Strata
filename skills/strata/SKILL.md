---
name: strata
description: Write, verify, test, and inspect STRATA (.core) native programs using the STRATA compiler CLI. Use whenever creating, editing, debugging, or benchmarking .core files in a STRATA workspace.
---

# STRATA Programming Skill

## 1. Always Check Live Capabilities First

Before writing `.core` code, run:

```bash
./strata features
```

Only use features marked `true` in that JSON output (`0.9.110`, **35** CLI commands incl. `core-level`, `fuzz`, `fmt`, `project`, **72** `std.*` modules (incl. `std.blocks`, 117 blocks)). Notably:
- **Supported:** `fn`, `fn f(...) -> T = expr` (single-expression functions), `pub fn` (module exports + whole-program BFS tree-shaking), `type Name = i64` (zero-cost module-scoped nominal handle types: `arena.Arena`, `list.List`, `flist.FList`, `strlist.StrList`, `strbuf.StrBuf`, `dict.Dict`), `var name: i64 [= init]` & `var a, b, c: i64 [= init]`, bare `return`, parenthesized boolean conditions `(a and b) or c` in `if`/`loop`, `guard cond else { ... }`, `when { cond => expr, else => expr }`, `struct` (multi-line or single-line, SROA) + **static UFCS Level A** (`fn Type.method(self: Type, ...) [-> Type]`, value-lowering `p.move(...)` and `Type.sum(p)`), `enum`, `Option<T>` (`Some`/`None`), `Result<T, E>`, `Ok`/`Err`, `?` (standalone `foo()?` **and top-level `?`** with `scope`/`defer` unwind), lazy `unwrap_or(r, fb)`, `unwrap_err(r)`, `expect(r, "msg")` (stderr + exit `101`), `match` (including **multi-pattern** `case 1 | 2 | 3` and `case "a" | "b"`), `%` modulo (integer C/x86 `idiv` semantics), `if ... { ... } else { ... }` expressions (including `else if`), `table` (SoA/AoS) + static `table T[N] = [c0, c1, ...]` initializers (1-column `v: i64`), `buf` (with built-in `buf.ptr`), `[]u8` slices (`s == "lit"`, `s != "lit"`, `"lit" == s`, `slice_from_raw(ptr, len)` clamping negative `len` to `0`), **`for i in a..b` and Core 5a collection/text loops** (`for x in list(l)`, `for fx in flist(l)`, `for s in strlist(l)`, `for k, v in dict(d)`, `for ln in lines(doc)`, `for part in split(s, delim)`), **`scope a { ... }`** deterministic arena rewind (fall-through, nested scopes, early `return`, `break`/`continue`, `?`; max nesting `< 32`; `-g` `0xDD` payload poison + compile-time slice-escape warnings), **`arena.alloc_local(a, size)`** (non-atomic Core 6 bump, zero `mfence`), `loop`, `defer`, implicit `exit(0)`, `print("{expr}")` (supports `f64`, `[]u8`, calls with string literals, comparisons, bitwise ops while preserving JSON braces), zero-heap `fmt(dst, cap, "...{expr}...")`, `@no_alloc`, `@no_io`, `@no_syscall`, `@pure`, `@must_close`, `@target(linux|windows)`, `extern "<DLL>" fn ...`, `strata.toml` (`[dependencies]` + `[registry]` + `strata sync`/`update`/`add`/`remove`/`list`/`tree`/`cache`/`search`/`pkg` + `strata fetch` / `strata.lock`, see `docs/PACKAGES.md`), **`strata core-level` / `build/strata-core-level`** (`@core(N)`, strict onion `--check-imports`, `--explain-core`, `--max-core=N`, `--json`, `E6000`–`E6010`/`E6900`, see `docs/CORE_LEVELS.md`), native `test`/`assert`/`with mock`/`gui_test`, `@mutate` / `@mutate(N)` + `strata mutate`, `///`/`//!` doc-comments + doctests, `table.count`/`sum`/`min`/`max`/`filter().sum()`, inline `@arch(x86_64) core1 fn` (incl. `rax += rdi|rsi|rdx|rcx`), OS threads (`thread_spawn`/`thread_join`), hardware atomics (`std.atomic`), subprocess/fork (`std.process`), zero-libc GUI + headless UI tests + JSON `ui.dump()` (`std.ui` + `std.wayland`), atomic W^X `__sys_wx_exec` + native `strata repl` / `stratac --repl` (Linux x86-64 REPL v3), structured compiler diagnostics (55 stable codes `E1001`–`E9006`, one row each in `docs/ERRORS.md`, + hints/snippets/JSON/LSP + live `strata-core-level` diagnostics), zero-Python native toolchain (**13 core binaries + 2 adapters = 15 binaries** in `build/`, all G2-checked; compiler source split under `compiler/src/*.core` → `build/stratac_all.core`), 1-file Linux+Windows SUEF v1 (`--target universal-x86_64`), **experimental** `linux-arm64`, `android-arm64`, and `esp32-c3` targets, and `strata log` / `strata dev`.
- **All 72 `std.*` modules (0 `E6010` under `--check-imports`):** `arena`, `atomic`, `audio`, `bits`, `blocks`, `channel`, `cli`, `codec`, `collections`, `compress`, `crypto`, `csv`, `cuda`, `datetime`, `dev`, `dict`, `env`, `file`, `flist`, `fmt`, `fs`, `game`, `gfx`, `gif`, `http`, `image`, `ini`, `io`, `ipc`, `jpeg`, `json`, `json_scan`, `list`, `log`, `math`, `mem`, `net`, `os`, `particles`, `path`, `physics2d`, `png`, `process`, `rand`, `re`, `sha256`, `sho`, `sort`, `spirv`, `spkg`, `strbuf`, `string`, `strlist`, `sync`, `sys`, `tensor`, `tensor_core`, `tensor_gpu`, `tensor_nn`, `text_input`, `time`, `toml`, `tween`, `ui`, `ui_render`, `uuid`, `vec`, `vulkan`, `wayland`, `window`, `xla`, `xml` (0 B overhead when unused; `std.string` has zero imports; `tensor_core`/`tensor_nn` back `std.tensor`, `tensor_gpu` bridges `std.tensor` + `std.cuda` + `std.vulkan`, and `ui_render` backs `std.ui`; `std.cuda`/`std.vulkan` activate under opt-in `--cuda`/`--vulkan` while default builds remain strictly static zero-`libc`).
- **Function pointers (`v0.9.107`):** `var f: fn(i64, i64) -> i64 = add`, `f = mul`, `f(3, 4)`, and
  callback parameters `fn apply(f: fn(i64, i64) -> i64, a: i64, b: i64)`. The value is a code
  address in a frame slot (no closure, no heap); fat returns (`[]u8`/`Option`/`Result`) and struct
  returns work through a pointer. The declared type fixes the arity (`E2053` on mismatch), a null
  pointer panics with `exit 101`, and `@no_recurse` cannot see an indirect call (documented in
  `docs/COMPATIBILITY.md` §10). Not available on `linux-arm64` (`E9001`) / `esp32-c3` (`E9002`).
- **Not yet supported natively in `stratac` (do NOT generate):** `generics`, `tuples`, `closures`, `async`/`await`, semicolons `;`, `scope arena(N) as a { ... }` / `with arena { ... }` (use explicit `a = arena.new(N)` + `scope a { ... }` + `arena.destroy(a)`), Core 6/7 prototype keywords (`class`, `value class`, `soa class`, `interface`, `dyn`, `deinit`, `weak`, `@shared`, `borrow` — recognized by `strata-core-level` and prototyped in `exp/core67/`, not yet lowered by `stratac`), garbage collection, implicit `malloc`.

See [docs/CORE4_CORE5.md](../../docs/CORE4_CORE5.md) and [docs/CORE_LEVELS.md](../../docs/CORE_LEVELS.md) for Core 0–7 rules, API tables, and side-by-side comparisons vs Python, Java, and Rust.

### Common Syntax Traps

- `match` arms take **no `=>` and no commas**: write `Ok(v) { ... }`, `Some(v) { ... }`, `case 1 | 2 { ... }`, `case "build" | "b" { ... }`, `else { ... }`.
- `print(...)` already appends `\n` (omit trailing `\n`); `print("{expr}")` and `fmt(...)` support `f64`, `[]u8`, calls with string literals, comparisons, and bitwise ops while preserving JSON braces (`{"k":1}`).
- Nominal handle types (`type Name = i64`) are module-scoped and distinct (`arena.Arena`, `list.List`, `flist.FList`, `strlist.StrList`, `strbuf.StrBuf`, `dict.Dict`); passing the wrong handle type to a function, `scope`, or `for ... in` is a compile-time error (`0` literal remains valid).
- `%` modulo is integer-only (`i64`, C/x86 `idiv` truncation toward zero); `f64 % ...` and constant `% 0` are compile-time errors.
- `table.count(col op rhs)` supports only `>`, `<`, and `==` (not `>=`, `<=`, or `!=`), with signed `i64` constant RHS.
- `?` only wraps calls (`foo()?` / `mod.foo()?`), not variables, and cannot mix `Option<T>` with `Result<T, E>`.
- `for ... in list(l)` / `flist(l)` / `strlist(l)` / `dict(d)` requires the explicit collection wrapper because handles share `i64` (no hidden RTTI or boxing).
- `break`/`continue` unwinds `scope` arenas opened inside the loop, **not** `defer` blocks.
- When invoking `stratac` directly, pass `--windows` (not `--win`) or `--arm64` before `<input.core> <output_bin>`, or use `./strata build`.
- `error: compiler limit: table `fns` is full (...)` means the *compiler* ran out of a static table (since `v0.9.15` never silent): split the program into more `import` modules — each module gets its own budget — or raise the size in `compiler/src/00_state.core`. Measured reference: a 22-module, 12k-line GUI app needs 1 290 of 4 096 functions and 178 423 of 524 288 tokens.

## 2. Syntax Quick Reference

```strata
import std.arena
import std.list

enum AppErr {
    BadInput
    NotFound
}

struct Point {
    x: i64
    y: i64
}

fn Point.sum(self: Point) -> i64 { return self.x + self.y }

@pure
@no_alloc
@mutate(100)
fn safe_double(x: i64) -> Result<i64, AppErr> {
    if x < 0 {
        return Err(AppErr.BadInput)
    }
    return Ok(x * 2)
}

fn compute(x: i64) -> Result<i64, AppErr> {
    v = safe_double(x)?
    return Ok(v + 1)
}

table sensors[16] {
    temp: i64
    limit: i64
    weight: i64
}

for i in 0..16 {
    sensors.temp[i] = i * 10
    sensors.limit[i] = 80
    sensors.weight[i] = i + 1
}

hot = sensors.count(temp > limit)                 # AVX2 4x i64 SIMD
hot_w = sensors.filter(temp > limit).sum(weight)  # zero-alloc fused pass
hi = sensors.max(temp)
p = Point(3, 4)
ps = p.sum()

a = arena.new(4096)
total = 0
scope a {
    nums = list.make(a, 8)
    list.push(nums, 10)
    list.push(nums, 20)
    for x in list(nums) {
        total += x
    }
}
arena.destroy(a)

v = expect(compute(20), "compute failed")
print("ok={v} hot={hot} hot_w={hot_w} max={hi} p={ps} total={total}")

test "compute works" {
    assert(unwrap_or(compute(20), -1) == 41)
    assert(unwrap_err(compute(-1)) == AppErr.BadInput)
}
```

## 3. Memory & Resource Rules

- **`table name[N] { col: i64 ... }`**: fixed-row columnar SoA arena (`@layout(AoS)` optional). Prefer `table` for numeric batches and aggregations.
- **`buf name[N]`**: raw byte arena (`u8`). Use for file I/O, parsing, and byte streams (`buf.ptr` gives raw address).
- **Opt-in `std.arena` + collections**: explicit bump arena (`a = arena.new(N)` / `scope a { ... }` / `arena.mark` / `reset_to` / `arena.destroy(a)`) backing `std.list` (`i64`), `std.flist` (`f64`), `std.strlist` (`[]u8`), `std.strbuf`, and `std.dict` (`i64 -> i64`) — 0 B overhead when not imported.
- **`[]u8` slice**: borrowed `(ptr, len)` view passed downward into functions; never return a slice to dead local memory.
- **`.rodata` is read-only**: a string literal or `const [..]` array (mapped `RX`) passed to a parameter the callee writes through is `E8030` — pass a `buf` instead. Covered: direct calls, forwarding wrappers, and `"{...}"` interpolation. Not covered: `sl = "abc"` then `wr(sl)` (dataflow gap) and `mod.fn("abc")` across modules — those still SIGSEGV.
- **`defer`**: schedule cleanup (`defer file_close(fd)`, `defer ipc.destroy(ring)`) immediately after acquiring a resource. Works in `fn`, top-level, and `test "..."` blocks; runs LIFO on `return` and `exit`.
- **`@must_close`**: annotate handle-producing functions (`@must_close fn open_res() -> i64`); the compiler enforces at compile time (`E2002`) that every acquired handle is closed (`defer`/cleanup) or returned.
- **`Option<T>` & `Result<T, E>`**: zero-cost dual-register `(rax, rdx)` ABI (`Some(v)`/`None` and `Ok(v)`/`Err(e)`), `match`, `?`, `unwrap_or`, `unwrap_err`, `expect` (`must_use` enforced at compile time, 0 B heap).
- **`strata.toml` projects**: run `strata fetch --json`, `strata check --json`, `strata test --json`, `strata verify --json`, `strata build --json`, `strata clean --json` with zero file arguments. See the 15 verified reference projects in `suite/`.

## 4. Verification Loop (Mandatory)

1. **Fast machine-readable check:**
   ```bash
   ./strata check --json path/to/file.core
   ```
   On error, fix the exact `file`, `line`, `column`, `layer`, and `message` reported in JSON.
2. **Run built-in tests and doctests:**
   ```bash
   ./strata test path/to/file.core
   ./strata test --coverage --all
   ```
3. **Run built-in Mutation Testing (verify tests actually catch bugs):**
   ```bash
   ./strata mutate --json path/to/file.core
   ```
   Fix any reported `survivors` by adding boundary/edge-case `assert(...)` tests.
4. **Full verification (W^X, contracts, reproducible SHA-256, tests):**
   ```bash
   ./strata verify --json path/to/file.core
   ```
5. **Run program or build Linux / Windows / Universal SUEF / experimental ARM64 binary:**
   ```bash
   ./strata run path/to/file.core
   ./strata build -g path/to/file.core -o /tmp/app && /tmp/app
   ./strata build --target universal-x86_64 path/to/file.core -o /tmp/app.exe
   ./strata inspect --json /tmp/app.exe
   ./strata exec /tmp/app.exe
   ```
6. **Inspect compiler guarantees (SIMD vectorization & Error Flow):**
   ```bash
   ./strata xray path/to/file.core
   ```
7. **Core 8 pipelines (`block` / `@rate` / `|>`):**
   - Declare rate-checked stages with `@rate(in: R1, out: R100) block name(v: i64) -> Outcome[i64]` returning `Ok(v)` / `Buffered(d)` / `Dropped(e)`, compose with `|>`, or reuse the 117 blocks in `import std.blocks` (`docs/CORE8.md`, `docs/BLOCKS_REFERENCE.md`).
   - Compiler enforces `E8020`–`E8024` (rates/blocks), `E8025`/`E8027` (slice shape / `return buf`), and `E8030` (`.rodata` write).
