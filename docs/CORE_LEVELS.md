# STRATA Core Levels (`Core 0` – `Core 8`): Architecture, Rules & Enforcement

Every STRATA source file uses the **same `.core` extension** and compiles inside one **strict onion model**:

> **Strict Onion Invariant:** Every layer `N` sits strictly on and lowers only into `N - 1`.
> Higher layers may import and call lower layers (`Core 8 → Core 7 → … → Core 0`).
> Lower layers **never** know about, depend on, or import higher layers.

STRATA now ships on **`main`** a **zero-libc, zero-Python native classifier and enforcer** (`build/strata-core-level`, `87 KB`), **43 runnable per-level examples** (`examples/levels/core0..core7_*.core`: `2` each for `Core 0–1`, `6` each for `Core 2–4`, and `7` each for `Core 5–7`), a **6-layer multi-file project** (`examples/levels/onion_app/`), **23 `@mutate(100)` rule functions** (`tests/core_levels_mutate.core`), and a **287-assertion E2E + 8×8 matrix + deep-review regression + 20-meta-mutant suite** (`tests/test_core_levels.sh`). See [CORE_LEVELS_REVIEW.md](CORE_LEVELS_REVIEW.md) for the full adversarial security & code review report.

---

## Onion Diagram & Layer Rules

```text
+------------------------------------------------------------------------------+
| Core 8  Pipelines & Blocks   block, @rate(in:, out:), a |> f, Outcome[T]     |
|  lowers -> Core 5 (native)   Ok / Buffered / Dropped, E8020-E8024, std.blocks|
|  +------------------------------------------------------------------------+  |
|  | Core 7  ARC & Ergonomics  weak, @shared, @cyclic, borrow, @no_rc, CoW, |  |
|  |  lowers -> Core 6         SSO, fused .filter().map().sum(), slab ARC   |  |
|  +------------------------------------------------------------------------+  |
|  | Core 6  Zero-GC OOP       class / value class / soa class, interface,  |  |
|  |  lowers -> Core 5         dyn, deinit, with, val, pub(get), ?./??,     |  |
|  |                           arena.alloc_local() (no mfence)              |  |
|  |  +------------------------------------------------------------------+  |  |
|  |  | Core 5  Ergonomics     scope ar {}, for..in, zero-copy slice(),  |  |  |
|  |  |  lowers -> Core 4      static UFCS Type.method(), top-level '?'  |  |  |
|  |  |  +------------------------------------------------------------+  |  |  |
|  |  |  | Core 4  Arena/Std   std.arena, list/flist/strlist/strbuf/  |  |  |  |
|  |  |  |  lowers -> Core 3   dict, Result/Option, unwrap_or/expect  |  |  |  |
|  |  |  |  +------------------------------------------------------+  |  |  |  |
|  |  |  |  | Core 3  Quality  @pure, @no_alloc, @no_io, @target,  |  |  |  |  |
|  |  |  |  |  lowers -> Core2 @no_syscall, @must_close, @mutate,  |  |  |  |  |
|  |  |  |  |                  defer, test, assert, with mock      |  |  |  |  |
|  |  |  |  |  +------------------------------------------------+  |  |  |  |  |
|  |  |  |  |  | Core 2  Core  fn, var, const, struct, enum,    |  |  |  |  |  |
|  |  |  |  |  |  -> Core 1    table, buf, type, if/loop/match  |  |  |  |  |  |
|  |  |  |  |  |  +------------------------------------------+  |  |  |  |  |  |
|  |  |  |  |  |  | Core 1     core1 fn, @arch, clobbers(),  |  |  |  |  |  |  |
|  |  |  |  |  |  | -> Core 0  __mem_ld/st, __syscall        |  |  |  |  |  |  |
|  |  |  |  |  |  |  +------------------------------------+  |  |  |  |  |  |  |
|  |  |  |  |  |  |  | Core 0  raw exit / bytes / emitter |  |  |  |  |  |  |  |
|  |  |  |  |  |  |  +------------------------------------+  |  |  |  |  |  |  |
|  |  |  |  |  |  +------------------------------------------+  |  |  |  |  |  |
|  |  |  |  |  +------------------------------------------------+  |  |  |  |  |
|  |  |  |  +------------------------------------------------------+  |  |  |  |
|  |  |  +------------------------------------------------------------+  |  |  |
|  |  +------------------------------------------------------------------+  |  |
|  +------------------------------------------------------------------------+  |
+------------------------------------------------------------------------------+
         Imports only flow INWARD (caller_layer >= dep_layer).
         Outward imports trigger [E6010] Onion Violation.
```

*(Non-goals forbidden at **every** layer `0..7` → `[E6900]`: global tracing GC/STW, `try`/`catch` exceptions, `extends` class inheritance, runtime `eval("...")`.)*

---

## Rule Matrix per Layer

| Layer | Name | Memory Model | Adds | Must **NOT** Contain | Allowed Imports | Lowers To |
| :---: | --- | --- | --- | --- | :---: | :---: |
| **`0`** | `raw` | Static / regs | Raw `exit(...)`, literals, emitter substrate | `core1`, `fn`, loops, stdlib | `0` | Machine bytes / ELF64 / PE32+ |
| **`1`** | `asm` | Manual raw addr | `core1 fn`, `@arch(...)`, `clobbers(...)`, `__mem_ld/st`, `__syscall` | `fn`, `struct`, loops, contracts | `0..1` | `Core 0` |
| **`2`** | `imperative` | Static `buf`/`table`/stack | `fn`, `var`, `const`, `struct`, `enum`, `table`, `buf`, `type`, `if`, `loop`, `while`, `match` | `@pure`, `defer`, `test`, `std.arena`, `scope` | `0..2` | `Core 1` |
| **`3`** | `contracts` | Zero hidden heap | `@pure`, `@no_alloc`, `@no_io`, `@no_syscall`, `@must_close`, `@target`, `@mutate`, `defer`, `test`, `assert`, `with mock`, `fuzz` | `std.arena`, collections, `scope`, OOP, ARC | `0..3` | `Core 2` |
| **`4`** | `arena` | Explicit `std.arena` | `import std.arena`, `list`/`flist`/`strlist`/`strbuf`/`dict`, `Result`/`Option`, `unwrap_or`/`unwrap_err`/`expect` | `scope`, `for..in`, `slice()`, UFCS `Type.method`, top-level `?` | `0..4` | `Core 3` |
| **`5`** | `ergonomics` | Scoped explicit arena | `scope ar {}`, `for..in`, `slice()`/`slice_from_raw`, static UFCS `fn Type.method()`, top-level `?` | `class`, `dyn`, `deinit`, `with`, `?.`/`??`, ARC | `0..5` | `Core 4` |
| **`6`** | `oop` | Explicit arena + `deinit` | `class`, `value class`, `soa class`, `interface`, `dyn`, `deinit`, `with`, `val x`, `pub(get)`, `@derive`, `?.`/`??`, `arena.alloc_local()` | `weak`, `@shared`, `@cyclic`, `borrow`, `@no_rc`, CoW/SSO, fused pipelines | `0..6` | `Core 5` |
| **`7`** | `arc` | Zero-libc slab ARC + Perceus | `weak`, `@shared`, `@cyclic`, `borrow`, `@no_rc`, `@no_heap`, `core7_mem`, `rc_alloc`/`rc_reuse_or_alloc`, CoW, SSO, fused `.filter().map().sum()` | Global tracing GC/STW, `try`/`catch`, `extends`, runtime `eval("...")` | `0..7` | `Core 6` |
| **`8`** | `pipes` | Zero-alloc static pipelines | `block`, `@rate(in:, out:)`, `a |> f`, `Outcome[T]` (`Ok`/`Buffered`/`Dropped`), `std.blocks` (117 blocks), static `E8020`–`E8024` checks | Unchecked rate mismatches, implicit queues/allocations | `0..8` | `Core 5` (native `stratac`) |

*(See [CORE8.md](CORE8.md) and [BLOCKS_REFERENCE.md](BLOCKS_REFERENCE.md) for the full `Core 8` specification and all 117 starter blocks.)*

*(GC note: **no GC exists in `Core 0–5`** (100% explicit memory) and **no GC or hidden ARC exists in `Core 6`** (explicit arena + `deinit`). **`Core 7`** adds deterministic zero-`libc` slab ARC + Perceus reuse-in-place, still with **zero tracing GC and zero stop-the-world pauses**. Tooling note: on `0.9.0`, `Core 6/7` syntax (`class`, `value class`, `soa class`, `interface`, `with`, `@shared`, `weak`, `borrow`, `@no_rc`, `fused` pipelines, `??`) compiles through the dedicated **`build/strata-c67`** lowering pass (`tools/strata_c67.core`, `Core 7 → Core 6 → Core 5`) without exceeding `stratac <= 656K`; `examples/levels/core6_*.core` and `core7_*.core` also run directly via `exp.core67.*`. See [CORE6_CORE7.md](CORE6_CORE7.md).)*

---

## How to Tell (and Enforce) Which Layer a Program Uses

Four complementary mechanisms — **no new file extensions** (`.core` everywhere):

1. **In code (explicit cap):** place `@core(N)` (`0..7`) at the top of a file.
   - `stratac 0.9.0` already parses `@core(N)` cleanly without syntax errors.
   - Duplicate identical `@core(N)` is allowed; conflicting duplicates trigger `[E6000]`.
2. **In project config (`strata.toml`):** set `core = N` under `[project]` or `[build]`.
   - Combined cap rule (`effective_cap`): the **strictest (lowest)** explicitly set cap across `file @core(N)`, `strata.toml`, and CLI `--max-core=N` wins.
   - If a file's `@core(N)` tries to raise the ceiling above `strata.toml` or `--max-core`, `[E6000]` is emitted.
3. **In CLI / CI (`build/strata-core-level`):**
   ```bash
   ./build/strata-core-level examples/levels/core5_ergonomics.core
   ./build/strata-core-level --explain-core --check-imports -I . examples/levels/core7_arc.core
   ./build/strata-core-level --max-core=4 --json my_driver.core
   ./build/strata-core-level --no-toml examples/levels/core6_oop.core
   ```
   - Exit codes: **`0`** (OK), **`1`** (layer/onion/non-goal violation), **`2`** (usage or unreadable file).
4. **In `--json` (`schema_version: "1.0"`):**
   Emits `effective_core`, `effective_name`, `file_cap`, `toml_cap`, `cli_cap`, `effective_cap`, `features[]`, `imports[]`, and `violations[]` so editors (`strata-lsp`), AI agents, and CI gates can inspect the exact line and reason.

---

## Diagnostic Codes

| Code | Meaning |
| :---: | --- |
| **`E6000`** | Malformed/out-of-range `@core(...)`, trailing token after `@core(N)`, conflicting duplicate `@core(N)`, invalid `strata.toml` `core` value, file/dep scan-limit overflow (`>256 KiB` / `>64 KiB` / `>64` deps), or file `@core(N)` exceeding stricter `strata.toml` / `--max-core` cap |
| **`E6001`–`E6007`** | Source line uses a feature from `Core 1`–`Core 7` while the active cap is lower |
| **`E6010`** | **Strict onion violation:** module capped (or classified) at layer `M` imports a dependency whose effective layer is `> M` |
| **`E6900`** | Forbidden non-goal syntax (`try {` / `catch`, `extends`, runtime `eval("...")`) |

---

## Verification, False-Positive Immunity & Mutation Results

Run the full zero-Python verification suite:

```bash
# Linux
make core-level
./tests/test_core_levels.sh
```
```bat
:: Windows
tests\test_core_levels.bat
```

Verified results on `main` (`fbdc4cb`):

| Check | Result | Notes |
| --- | --- | --- |
| Binary safety (`readelf -lW build/strata-core-level`) | **PASS** (`87 KB`) | Static zero-`libc` ELF64 (`R E` + `RW`, strict W^X) |
| Rule mirror drift (`23` `@mutate(100)` functions) | **0 diff lines** | Exact 1:1 mirror between `tools/strata_core_level_rules.core` and `tests/core_levels_mutate.core` |
| Unit tests (`./build/strata test tests/core_levels_mutate.core`) | **6/6 PASS** | Digit/alpha/ident/ws, range, conflict, severity, brace, TOML, clamp, onion checks |
| Native mutation testing (`./build/strata-mutate --min-score 95`) | **`96/100` (`96.0%`)** | 4 textbook equivalent mutants (`min` `x < cap` ↔ `<=` in `effective_cap`, `n < 0` ↔ `<=` and `n > limit` ↔ `>=` in `clamp_buf_len`); **100% of non-equivalent mutants killed** |
| Single-file examples (`examples/levels/core0..core7_*.core`) | **43/43 `run=0`, 43/43 `classify=0`** | `2` each for `Core 0..1`, `6` each for `Core 2..4`, and `7` each for `Core 5..7`, verified with `--check-imports -I .` |
| Multi-file project (`examples/levels/onion_app/`) | **`Core 7 → 6 → 5 → 4 → 3 → 2`** | Builds & runs (`onion_app_result=36 deinits=2`), classifies 6/6, broken middle link triggers `[E6010]` |
| Full `8×8` `(cap × feature)` matrix | **`64/64` PASS** | Every `feat <= cap` passes; every `feat > cap` exits `1` with exact `[E600<feat>]` |
| Stdlib false-positive audit (`std/*.core`) | **61/61 clean** | Fixed false positives for `val =`, `list`/`dict`/`with` variable names, `p.sum()`, `tween.eval()`, and `fn eval(...)` |
| E2E + deep-review regressions (adversarial probes `A1..A18`, CLI/LSP/`alloc_local`/`core1`/ABA/SSO, TOML, BFS transitive onion, streaming JSON >16 KiB, `exp/core67` safety) | **287/287 passed, 0 failed** | Covers transitive onion BFS, >256-feature overflow guard, >256 KiB / >64 KiB limits, >4 KiB long lines, `;` splits, `try{`, `fn ... eval()`, `@core(4) class`, `strata.toml` strictness & no cwd leak |
| Meta-mutation of `strata-core-level` itself | **`20/20` killed** | Includes `M16..M20` targeting overflow guard, transitive BFS, `;` split, TOML validation, and oversized-file guard |
| Golden Rules gate (`./scripts/check_golden.sh`) | **`9/9 PASS`** | Zero Python (G1), zero-`libc`/W^X (G2), G3 `64` modules, G5 clean, G8 links valid, G9 release coverage |

### Examples Index (`examples/levels/`)

- **Core 0:** `core0_raw.core`, `core0_const_exit.core`
- **Core 1:** `core1_asm.core`, `core1_mfence_imm.core`
- **Core 2:** `core2_imperative.core`, `core2_ring_buffer.core`, `core2_bitflags_fsm.core`, `core2_soa_stats.core`, `core2_gcd_lcm.core`, `core2_lut_crc.core` (enum FSM + bitflags, SoA weighted stats, Euclid GCD/LCM/primes, static LUT checksum)
- **Core 3:** `core3_contracts.core`, `core3_checksum_contract.core`, `core3_range_clamp.core`, `core3_stack_guard.core`, `core3_rate_limiter.core`, `core3_fixed_parser.core` (`@pure`/`@no_alloc`/`@no_io`/`@no_recurse`, LIFO `defer`, token bucket, ASCII hex byte parser, `assert`)
- **Core 4:** `core4_arena.core`, `core4_arena_collections.core`, `core4_option_lookup.core`, `core4_arena_reset_loop.core`, `core4_flist_stats.core`, `core4_dual_arena.core` (`std.arena` `mark`/`reset_to`/dual-arena, `std.list`, `std.flist`, `Option`/`Result`, `unwrap_or` — `std.dict`/`std.strbuf` use `Core 5` internally)
- **Core 5:** `core5_ergonomics.core`, `core5_scoped_vec2.core`, `core5_strlist_slice_report.core`, `core5_rect_ufcs_bounds.core`, `core5_nested_scope_pipeline.core`, `core5_strbuf_csv_row.core`, `core5_matrix2x2_ufcs.core` (`scope`, nested `scope`, `for..in`, `strbuf.slice()`, `strlist`, `list`, `dict`, static UFCS `Vec2`/`Rect`/`Mat2`, top-level `?`)
- **Core 6:** `core6_oop.core`, `core6_scene_oop.core`, `core6_rect_area_table.core`, `core6_soa_batch.core`, `core6_scoped_raii.core`, `core6_scale_transform.core`, `core6_arena_checkpoint_oop.core` (prototype via `exp.core67.core6_oop` + `arena.alloc_local`: polymorphic table, SoA vs AoS batch, scale transforms, two-phase arena checkpoint, scoped RAII, null/unknown-tag guards, LIFO `deinit`)
- **Core 7:** `core7_arc.core`, `core7_cow_sso_reuse.core`, `core7_perceus_reuse.core`, `core7_atomic_arc_lifecycle.core`, `core7_cow_borrow_chain.core`, `core7_sso_hash_collision.core`, `core7_rc_reuse_chain.core` (prototype via `exp.core67.core7_mem` + `core7_extras`: Perceus reuse-in-place & shared/unique chain, `@shared` atomic ARC + CAS freelist push, chained CoW snapshots, `sso_hash_full`, zero-cost `borrow_sum`, bounds/OOM/double-free guards)
- **Multi-file onion app:** `onion_app/` (`strata.toml`, `low_math.core` `C2`, `checked_guard.core` `C3`, `arena_store.core` `C4`, `scope_report.core` `C5`, `oop_shape.core` `C6`, `app_main.core` `C7`)

### Compiler, Stdlib & Tooling Integrations (Merged on `main`)
- **`tools/strata_core_level.core` modularized (`1366` → `797` L):** stateless lexical sanitizers & pattern detectors extracted to `tools/strata_core_level_patterns.core` (`290` L); `tools/strata_core_level_rules.core` (`266` L) remains 1:1 mirrored with `tests/core_levels_mutate.core`.
- **CLI & LSP integration:** `strata core-level [args...]` delegates to `build/strata-core-level` (listed in `strata features`), and `build/strata-lsp` appends live `source: "strata-core-level"` (`E600x`/`E6010`/`E6900`) diagnostics on `didOpen`/`didChange`.
- **CI integration:** `make test-core-levels` runs `make core-level && ./tests/test_core_levels.sh` and is wired into `.github/workflows/ci.yml`.
- **Non-atomic local arena (`std/arena.core`):** added `arena.alloc_local(a, size)` (zero `mfence` single-threaded fast path, classified as `Core 6`).
- **`parse_core1_fn` fix (`compiler/src/40_stmt_fn.core`):** implemented `rax += rdi|rsi|rdx|rcx` (`4801F8/F0/D0/C8`); updated `scripts/test.sh` `inline_core1.core` expected exit code from the old buggy `17` to `42`. Dedicated `Core 7 → Core 6 → Core 5` lowering now lives in `tools/strata_c67.core` (`build/strata-c67`, `make test-c67`; see [CORE6_CORE7.md](CORE6_CORE7.md)).
