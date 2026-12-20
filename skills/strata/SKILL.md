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
- **Supported:** `fn`, `struct` (SROA), `enum`, `Result<T, E>`, `Ok`/`Err`, `?`, `match`, `table` (SoA/AoS), `buf`, `[]u8` slices, `for i in a..b`, `loop`, `defer`, `print("x={x}")`, `@no_alloc`, `@no_io`, `@no_syscall`, `@pure`, native `test`/`assert`/`with mock`, `///`/`//!` doc-comments + doctests, `table.count`/`sum`/`min`/`max`/`filter().sum()`, inline `@arch(x86_64) core1 fn`.
- **Not yet supported (do NOT generate):** `generics`, `Option<T>`, `tuples`, `closures`, `async`/`await`, semicolons `;`, garbage collection, implicit `malloc`.

## 2. Syntax Quick Reference

```strata
import std.math

enum AppErr {
    BadInput
    NotFound
}

@pure
@no_alloc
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
- **`[]u8` slice**: borrowed `(ptr, len)` view passed downward into functions; never return a slice to dead local memory.
- **`defer`**: schedule cleanup (`defer file_close(fd)`) immediately after acquiring a resource. Runs LIFO on `return` and `exit`.
- **`Result<T, E>`**: must be handled via `match` or `?` (`must_use` is enforced at compile time). Zero heap allocation (`(rax, rdx)` in Core 2).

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
3. **Run program (or debug build with bounds checks & Error Return Trace):**
   ```bash
   ./strata run path/to/file.core
   ./strata build -g path/to/file.core -o /tmp/app && /tmp/app
   ```
4. **Inspect compiler guarantees (SIMD vectorization & Error Flow):**
   ```bash
   ./strata xray path/to/file.core
   ```
