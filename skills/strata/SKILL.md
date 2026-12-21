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

Only use features marked `true` in that JSON output. Notably:
- **Supported:** `fn`, `fn f(...) -> T = expr` (single-expression functions), `pub fn` (module exports + whole-program BFS tree-shaking), `var name: i64 [= init]` & `var a, b, c: i64 [= init]` (named global scalars), bare `return`, parenthesized boolean conditions `(a and b) or c` in `if`/`loop`, `guard cond else { ... }`, `when { cond => expr, else => expr }`, `struct` (SROA), `enum`, `Option<T>` (`Some`/`None`), `Result<T, E>`, `Ok`/`Err`, `?` (including standalone `foo()?`), `match`, `%` modulo (integer C/x86 `idiv` semantics), `if ... { ... } else { ... }` expressions (including `else if`), `table` (SoA/AoS) + static `table T[N] = [c0, c1, ...]` initializers (1-column `v: i64`), `buf`, opt-in `std.arena` / `std.list` / `std.dict` / `std.file` / `std.fs` / `std.io` / `std.codec` / `std.log` (JSONL/text/syslog Flight Recorder + `strata log tail`) / `std.string` / `std.sys` / `std.sync` / `std.channel` / `std.toml` / `std.json_scan` / `std.sha256` (0 B when unused), `[]u8` slices, `for i in a..b`, `loop`, `defer`, implicit `exit(0)`, `print("{expr}")` expression interpolation, `@no_alloc`, `@no_io`, `@no_syscall`, `@pure`, `@must_close`, `@target(linux|windows)`, `extern "<DLL>" fn ...`, `strata.toml` (`[dependencies]` + `strata fetch` / `strata.lock`), native `test`/`assert`/`with mock`, language-level `@mutate` / `@mutate(N)` contracts + `strata mutate`, `///`/`//!` doc-comments + doctests, `table.count`/`sum`/`min`/`max`/`filter().sum()`, inline `@arch(x86_64) core1 fn`, OS threads (`thread_spawn`/`thread_join`), hardware atomics (`std.atomic`), subprocess/fork (`std.process`), zero-libc GUI + headless UI testing + JSON `ui.dump()` (`std.ui`), atomic W^X `__sys_wx_exec` + native `strata repl` / `stratac --repl` (Linux x86-64, zero VM), 7-binary zero-Python native toolchain (`build/strata`, `build/stratac`, `build/strata-exec`, `build/strata-pack`, `build/strata-doc`, `build/strata-mutate`, `build/strata-fetch`, W^X `--protect`), and 1-file Linux+Windows SUEF v1 universal binaries (`--target universal-x86_64`).
- **Not yet supported (do NOT generate):** `generics`, `tuples`, `closures`, `async`/`await`, semicolons `;`, `for x in collection`, `with arena { ... }`, garbage collection, implicit `malloc`.

### Common Syntax Traps

- `match` arms take **no `=>` and no commas**: write `Ok(v) { ... }`, `Some(v) { ... }`, `case 25 { ... }`, `else { ... }`.
- `%` modulo is integer-only (`i64`, C/x86 `idiv` truncation toward zero); `f64 % ...` and constant `% 0` are compile-time errors.
- `table.count(col op rhs)` supports only `>`, `<`, and `==` (not `>=`, `<=`, or `!=`), with signed `i64` constant RHS.
- `?` only wraps calls (`foo()?` / `mod.foo()?`), not variables, and cannot mix `Option<T>` with `Result<T, E>`.
- `stratac` (Stage 2) passes `15/15` `suite/` parity (`run` + `--test`), includes `--repl` (Linux x86-64), supports `[]u8` fat returns from functions (`std.string.trim`/`trim_left`/`trim_right`/`split_nth`), module-scoped `mod_id` function dispatch, standalone `__atomic_*`/`__sys_*` call statements, and accurate `INT64_MIN` printing. Pass `--windows` (not `--win`) before `<input.core> <output_bin>`, or invoke `./strata build --native`.

## 2. Syntax Quick Reference

```strata
import std.math

enum AppErr {
    BadInput
    NotFound
}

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

hot = sensors.count(temp > limit)          # AVX2 4x i64 SIMD
hot_w = sensors.filter(temp > limit).sum(weight)  # zero-alloc fused pass
hi = sensors.max(temp)

match compute(20) {
    Ok(v) { print("ok={v} hot={hot} hot_w={hot_w} max={hi}") }
    Err(e) { exit(e + 1) }
}

test "compute works" {
    got = 0
    match compute(20) {
        Ok(v) { got = v }
        Err(e) { got = -1 }
    }
    assert(got == 41)
}
```

## 3. Memory & Resource Rules

- **`table name[N] { col: i64 ... }`**: fixed-row columnar SoA arena (`@layout(AoS)` optional). Prefer `table` for numeric batches and aggregations.
- **`buf name[N]`**: raw byte arena (`u8`). Use for file I/O, parsing, and byte streams.
- **Opt-in `std.arena` + `std.list` + `std.dict`**: explicit bump arena (`arena.new`/`mark`/`reset_to`/`destroy`) backing contiguous `i64` lists and open-addressing hash maps — 0 B overhead when not imported.
- **`[]u8` slice**: borrowed `(ptr, len)` view passed downward into functions; never return a slice to dead local memory.
- **`defer`**: schedule cleanup (`defer file_close(fd)`, `defer ipc.destroy(ring)`) immediately after acquiring a resource. Works in `fn`, top-level, and `test "..."` blocks; runs LIFO on `return` and `exit`.
- **`@must_close`**: annotate handle-producing functions (`@must_close fn open_res() -> i64`); the compiler enforces at compile time (`E2002`) that every acquired handle is closed (`defer`/cleanup) or returned.
- **`Option<T>` & `Result<T, E>`**: zero-cost dual-register `(rax, rdx)` ABI (`Some(v)`/`None` and `Ok(v)`/`Err(e)`), `match`, and `?` propagation (`must_use` enforced at compile time, 0 B heap).
- **`strata.toml` projects**: run `strata fetch --json`, `strata check --json`, `strata test --json`, `strata verify --json`, `strata build --json`, `strata clean --json` with zero file arguments. See the 15 verified reference projects in `suite/` (`performance/`, `applications/`, `concurrency/`, `platform/`, `quality/`, `gui/`, `toolchain/`).

## 4. Verification Loop (Mandatory)

1. **Fast machine-readable check:**
   ```bash
   ./strata check --json path/to/file.core
   ```
   On error, fix the exact `file`, `line`, `column`, `layer`, and `message` reported in JSON.
2. **Run built-in tests and doctests:**
   ```bash
   ./strata test path/to/file.core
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
5. **Run program or build Linux / Windows / Universal SUEF binary:**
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
