# STRATA — Architecture, Toolchain & Capabilities

STRATA organizes `.core` programs in a **strict onion** (`Core 0..7`, enforced by `build/strata-core-level`; see [CORE_LEVELS.md](CORE_LEVELS.md)), with **Level 8** on top: **`Core 8` (pipelines)** is *not* a `@core` layer — `block`, mandatory `@rate(in:, out:)` and `a |> f` are checked and lowered by `stratac` itself (`E8020`–`E8024`), so the native path is `Core 8 → Core 5 → Core 0` (plus `std.arena.alloc_local` and `core1 fn +=`). `Core 6/7` syntax is enforced by `strata-core-level`, lowered by `build/strata-c67` (`Core 7 → Core 6 → Core 5`) and prototyped in `exp/core67/` — see [CORE8.md](CORE8.md):

```text
[Core 8 (block/@rate/|> pipelines)] → [Core 7 (ARC/CoW/SSO) → Core 6 (Zero-GC OOP)] → Core 5 (Ergonomics) → Core 4 (Arenas/Std) → Core 3 (Contracts/Tests) → Core 2 (Portable Anchor) → Core 1 (Structured Assembly) → Core 0 (x86-64 Machine Code) → ELF64 / PE32+ / SUEF v1
```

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

## Compiler, Toolchain & Targets

- **Stage 2 Self-Hosting Compiler (`compiler/src/*.core` → `build/stratac_all.core`):** pure STRATA, zero `libc`, unconditional W^X, split into **22** cohesive source files (`00_state`..`05_limits`..`26_ext_imports`..`32_decls`..`37_inline_tco`..`39_parse_guards`..`81_arm64_stmt`). Compiles itself to a **bit-for-bit identical fixed point** (`stratac1 == stratac`), reaches **`15/15` `suite/` parity** (`run` + `--test`), emits **Linux ELF64, Windows PE32+** (`--target windows-x86_64`), and experimental `linux-arm64`, `android-arm64`, and `esp32-c3` targets, supports structured diagnostics (`E1001`, `E2001`–`E2006`, `E2008` + Levenshtein hints + JSON), W^X-safe `--protect`, `--warn-unused`, `--emit-seccomp`, `--stack-budget`, opt-in `--vulkan` (`libvulkan.so.1`), nominal handle types (`type Name = i64`), `-g` arena `0xDD` scope poison + slice-escape warnings, `f64` SSE2 + 3-tier SIMD microkernels (AVX-512 / AVX2+FMA / scalar), `const [...]` `.rodata` byte arrays, `gui_test`, diamond-import deduplication, module-scoped `mod_id` dispatch, `[]u8` fat returns, explicit `openat` `errno` diagnostics, and runtime CPUID dispatch. Detailed history lives in [CHANGELOG.md](../CHANGELOG.md).
- **Zero-Python Native Toolchain (`tools/`, `make bootstrap` — 13 core binaries + 2 adapters = 15 binaries, atomic `.tmp` + `mv -f`):**
  - `build/stratac` — self-hosted compiler + structured diagnostics (`31_diag.core`) + Windows PE32+ `.rsrc` icon embedding (`--icon`) + experimental `--arm64`/`--android`/`--rv32` backends + opt-in `--vulkan` SPIR-V 1.3.
  - `build/strata-repl` — standalone interactive **REPL v4** (`tools/strata_repl.core`, `1,351` L, `95 KB`): full Core 0..7 via incremental `stratac` + auto `strata-c67`, raw `termios` TTY line editor (`↑/↓`, `←/→`, Home/End, Ctrl shortcuts, Tab completion), transactional rollback, 256 KB `:load`, `:save`/`:time`/`:type`/`:del`/`:history`/`:imports`/`:decls`.
  - `build/strata` — zero-Python native CLI launcher (`tools/strata_cli.core`, modularized with `tools/strata_cov.core` and `tools/strata_dev.core`, behind POSIX `./strata`).
  - `build/strata-core-level` — modular strict-onion `Core 0..7` classifier & enforcer (`tools/strata_core_level.core` + `_patterns.core` + `_rules.core`, `87 KB`, `E6000`–`E6010` / `E6900`).
  - `build/strata-pkg` — pure-STRATA `.spkg` package manager & static registry client (SemVer 2.0.0 ranges, transitive BFS resolution, HMAC-SHA256 index signing, cache management; see [docs/PACKAGES.md](PACKAGES.md)).
  - `build/strata-fetch` — zero-Python `path` + `git` dependency fetcher & deterministic SHA-256 `strata.lock` verifier (**171.2× faster** than Stage 0; skips `.git` and symlinks).
  - `build/strata-debug` — zero-Python native debugger / inspector (`strata debug`).
  - `build/strata-pack` — byte-identical SUEF v1 packer + RFC 4231 `HMAC-SHA256` signer/verifier.
  - `build/strata-mutate` — zero-Python mutation tester (`WNOHANG` + `SIGKILL` timeout, **5.1× faster** than Stage 0).
  - `build/strata-exec` — SUEF v1 Linux `binfmt_misc` loader & inspector (**50.6× faster** than Stage 0).
  - `build/strata-doc` — Markdown doc generator.
  - **Adapters (built in `build/`, see [TOOLS_REFERENCE.md](TOOLS_REFERENCE.md)):** `build/strata-lsp` (JSON-RPC 2.0 LSP server with diagnostic hint + live `strata-core-level` forwarding) and `build/strata-mcp` (MCP `2024-11-05` server with opt-in `--allow-build`).
- **Native CLI Coverage (Zero Python Runtime):**
  - All 35 CLI subcommands (listed in `./strata features`, incl. `core-level`, `fuzz`; plus `project` alias) execute natively via `build/strata` and its companion binaries. The checked-in `bin/` seed is a **frozen last-release** snapshot (`bin/strata --version` reports `0.9.0` and has neither `fuzz` nor `project`, and `bin/` carries no `strata-core-level`/`strata-c67`/`strata-repl`), so run `make bootstrap` before you rely on the full CLI — no Python runtime or fallback is used anywhere in the CLI, launcher, `Makefile`, or CI.
  - Official self-hosted Linux `x86_64` binaries are checked into `bin/` as the **frozen last-release seed**. Daily development builds into `build/`; `make bootstrap` runs a 3-stage self-hosted build (`seed -> stratac0 -> stratac1 -> stratac.tmp`, bit-exact `cmp`, atomic `mv -f`, `[ -s ]` empty-file fallback to `bin/stratac`), and `bin/` is updated **only when cutting a release** (`make promote RELEASE=1`). The historical Stage 0 Python compiler remains preserved in git tag `legacy-python-stage0` (`c4704a6`).
  - `--version` / `-v`, `features`, `new`, `project`, `clean`, `build [--json] [--protect] [--icon app.ico] [--vulkan] [--emit-seccomp] [--stack-budget N] [--target ...]`, `run [--json] [--vulkan]`, `test [--all] [<dir>] [--vulkan] [--coverage] [--mutate] [--full] [--tag T] [--exclude-tag T] [--filter S] [--json]`, `bench [--json]`, `check [--warn-unused] [--json]`, `xray [--layer] [--json]`, `ir [--layer]`, `verify [--max-stack N] [--allow-caps ...] [--require-seccomp] [--json]`, `fuzz`, `fetch [--json]`, `sync [--frozen] [--offline] [--registry URL] [--key-file F] [--json]`, `update [pkg]`, `add <name>[@<req>]`, `remove <name>`, `list` / `tree`, `cache [path|list|clean]`, `search [query]`, `pkg <pack|unpack|inspect|index>`, `mutate [--only-annotated] [--json]`, `doc [-o]`, `debug`, `dev`, `repl`, `exec`, `inspect [--json]`, `sign [--json]`, `verify-sig [--json]`, `log`.
- **Native REPL v4 (`./strata repl` / `build/strata-repl`):** REPL v4 compiles incrementally via `stratac` (+ automatic `strata-c67` lowering for Core 6/7 `class`, `interface`, `@shared`, `with`/`deinit`, `fused`), supports `import std.*`, `f64`, `struct`, `enum`, `table`, `buf`, `match`, raw `termios` line editing (`↑/↓`, `←/→`, Home/End, Ctrl+A/E/U/K/L/D, Delete, Tab completion, pipe fallback), transactional rollback, delta output (`__STR_REPL_MARK__`), `_` last value, 256 KB `:load`, and `:save`/`:time`/`:type`/`:del`/`:clear`/`:imports`/`:decls`/`:history`/`:reset`/`:quit`. The legacy in-memory W^X **REPL v3** (`strata repl --jit`, `stratac --repl`) was **removed in v0.9.1**: it cost 42.6 KB of the G7 compiler budget (`stratac` 630 654 → 588 111 B) while REPL v4 covers the same ground; both entry points now print an explicit error and exit `2` instead of silently falling back. The `__sys_wx_exec` primitive itself stays (see [examples/wx_exec_demo.core](../examples/wx_exec_demo.core)).
- **1-File SUEF v1 Binary (`Linux + Windows x86_64`):** `--target universal-x86_64` produces a single file containing a valid W^X **PE32+** executable for Windows `x86_64` (optionally with an embedded `.rsrc` icon section via `--icon app.ico`) and an embedded Linux `x86_64` ELF64 slice launched from RAM via `memfd_create` + `execveat` using the **`binfmt_misc` loader `strata-exec`** (`/usr/local/bin/strata-exec`, installed by `./scripts/install-binfmt.sh`), with SHA-256 slice integrity (`./strata inspect --json`).
- **Experimental `linux-arm64` Backend (`--target linux-arm64` / `--arm64`):** emits 64 KB-aligned W^X `EM_AARCH64` (`183`) ELF64 binaries. The backend has expanded beyond the original Core 0–4 subset: the changelog records full compiler cross-compilation, native ARM64 self-hosting, and execution on Android ARM64 hardware. Unsupported lowering is rejected with `E9001`. The x86-64 CI checks ELF structure and selected instruction encodings; `linux-arm64-native` runs the compiler on a native ARM64 runner and checks the fixed point plus a generated executable. See [COMPATIBILITY.md](COMPATIBILITY.md#11-linux-arm64-verification-levels) for the distinction between these guarantees.
- **Opt-In Arena Stdlib & Optimizer v1.2:** **72** zero-cost `std.*` modules (0 B overhead when unused; all `72/72` pass `strata core-level --check-imports`; see [STDLIB_REFERENCE.md](STDLIB_REFERENCE.md)) paired with Core 4/5 ergonomics (`guard`, `when`, zero-heap `fmt`, multi-pattern `match`, `scope a { ... }`, nominal handle types `type Name = i64`, `for ... in` iterators, static UFCS Level A, top-level `?`, non-atomic `arena.alloc_local`), Core 2 inlining, constant folding, strength reduction, TCO (Direct + Additive), LICM, caller-saved leaf regalloc, and Core 1 peepholes (`rax += rdi|rsi|rdx|rcx`; disabled automatically in `-g` and `strata debug`). See [examples/ergonomics_demo.core](../examples/ergonomics_demo.core) and [docs/CORE4_CORE5.md](CORE4_CORE5.md).

---

## Compiler & Tooling Source Map

### Compiler (`compiler/src/*.core` → `build/stratac_all.core`, `21,936` L)

| File | Lines | Responsibility |
| --- | ---: | --- |
| `00_state.core` | 1,096 | Global buffers (`src` 1M, `code` 1M, `rodata` 128K, `rwdata` 16K, `elf` 2M, `g_icon_buf` 512K), symbol/AST tables |
| `05_limits.core` | 33 | Hard internal limits (`fns`, `tok`, …) with a check before every write — overflow used to corrupt neighbouring tables silently (`v0.9.14`) |
| `10_emit_helpers.core` | 1,306 | x86-64 byte/reloc/jump/ELF emission helpers, dual-entry register calls, Granlund-Montgomery `/const` & `%const` magic div/mod, zero-`push/pop` `__mem_st64` LEA fusion, Windows `GetCommandLineA` argv / `WriteFile` / `ExitProcess` & file I/O stubs, `E9003` rejection of syscall builtins without a PE32+ lowering |
| `20_lexer.core` | 591 | Tokenizer (comments, hex/char/0-ULP `f64`/strings, operators) |
| `26_ext_imports.core` | 201 | Dynamic PE32+ `extern "<DLL>" fn` parser, import table layout, and Win64 ABI call lowering |
| `30_symbols_expr.core` | 3,458 | Symbol tables, expression codegen, `Result`/`Option`, slices, `fmt`, Core 8 tag/`@rate` bookkeeping |
| `31_diag.core` | 1,125 | Structured diagnostics (`E1001`, `E2001`–`E2006`, `E2008`, `E2009`, `E2030`–`E2036` type/literal/return traps, `E2048` constant index, `E2049` container operation on a scalar), Levenshtein hints, W1002 typo warning, JSON escaper & snippets |
| `32_decls.core` | 1,480 | Global declarations `var`/`enum`/`struct`/`type`, static `table` initializers, constant-expression evaluation (`E2010`, `E8024`, `E8032`–`E8034`) |
| `34_rodata_write.core` | 245 | `.rodata` write diagnostic (`E8030`): a literal/`const [..]`/`buf` passed to a writing `[]u8` parameter is rejected at the call site |
| `35_simd_kernels.core` | 1,532 | 3-tier SIMD microkernels (AVX-512 / AVX2+FMA / SSE2 byte-scan / scalar) |
| `36_fnptr.core` | 406 | Function pointers (`v0.9.107`, issue #8 step 2): parsing `fn(...) -> T`, `lea rax,[rip+disp32]` with `fnaddr_relocs` patched together with `call_relocs`, indirect call, null-pointer panic, `E2053` arity/shape checks |
| `36_loop_opt.core` | 1,557 | Intra-function loop & addressing optimizations (`.bss` column folding, SIB addressing, `cmp`+`jcc` fusion, re-entrant `cj_or` stack, hot locals in `r12..r15`) |
| `37_inline_tco.core` | 1,548 | Leaf/block inlining, direct TCO, 3-op/scaled-LEA peephole, AVX2 loop auto-vectorizer, and safe global-`var` LICM |
| `39_parse_guards.core` | 80 | First-contact parse guards: `E1006` (unknown annotation is rejected instead of swallowed) and `E2035` (`fn main` declared but never called is now an error, was `W1001`) |
| `40_stmt_fn.core` | 3,846 | Statements, control flow, `match`, `scope`/`defer`, `fn`/UFCS, tests, contracts — the dispatch only, the per-kind parsers live in `41_stmt_parts.core` |
| `41_stmt_parts.core` | 1,421 | One parser per statement kind, split out of `parse_stmt()` in v0.9.102: attributes, declarations, control flow, `return`, I/O, `__sys_*`/`__atomic_*`, `buf`/table/UFCS stores, calls, compound, and the assignment RHS dispatchers (`assign_*_rhs`) |
| `45_hir.core` | 2,585 | Hardware-First HIR builder (experimental `--ir-pipeline`): second pass over `tok[]` building the source-faithful HIR tree (vertical-slice subset) |
| `46_mir.core` | 1,802 | Hardware-First MIR builder (experimental `--ir-pipeline`): HIR → MIR with explicit CFG, basic blocks and SSA single-def values; `phi` only at loop headers |
| `47_lir.core` | 476 | Hardware-First LIR builder (experimental `--ir-pipeline`): MIR → target-neutral LIR with virtual registers, explicit loads/stores and ABI constraints as flag bits (no x86/ARM names) |
| `48_verify.core` | 294 | Hardware-First IR verifier (experimental `--ir-pipeline`): MIR/LIR table checks, codes `E7100`–`E7109` (dormant unless the flag is on) |
| `49_mir_opt.core` | 1,127 | Hardware-First portable MIR optimizations (Phase 3, experimental `--ir-pipeline`): constant folding/propagation, dead-code and unreachable-block elimination, CSE, copy propagation, plus the deterministic MIR dump used as the A/B oracle |
| `50_emitters.core` | 1,149 | W^X ELF64 (+ `STRACAP` trailer), `--vulkan` dynamic ELF64, Windows PE32+ (+ dynamic IAT & optional `.rsrc` `.ico`) |
| `53_target.core` | 362 | Hardware-First target descriptions (Phase 4, experimental `--ir-pipeline`): per-target register counts, vector width, FPU presence and operation costs used by the Phase 4 cost/legalization hooks |
| `54_lir_opt.core` | 309 | Target-aware LIR optimization (Phase 4): register pressure per class, vector width selection, instruction legalization, ABI call lowering |
| `55_alloc.core` | 448 | Register allocation (Phase 4 item 7): per-function linear-scan allocator over the LIR (`0..3` → `r12..r15` in `61_x86_backend.core`), separate free lists per register class, spills vregs that do not fit to numbered stack slots |
| `56_schedule.core` | 605 | Instruction scheduling (Phase 4 item 8): list scheduler over one basic block at a time, orders ops by target-cost dependency height, preserves terminators/memory/call/copy barriers, persists `g_sched_all` for `61_x86_backend.core` |
| `57_ir_pipeline.core` | 1,604 | Drives the staged IR from the real token stream: HIR -> MIR -> LIR per recorded function, so --ir-pipeline verifies a NON-EMPTY IR instead of empty tables |
| `58_tir_bridge.core` | 310 | HIR→TIR bridge (Phase 5, item 4): builds the tensor graph from the same HIR nodes MIR reads, plus the per-function pipeline stage 4 and the HIR→TIR map kept in `tir_op.hir_n`; sorted BEFORE `57_ir_pipeline.core` because the compiler has no forward references across files |
| `60_tir.core` | 1,880 | Tensor IR (Phase 5): graph of tensor ops with shape/dtype/layout semantics, fusion legality, kernel selection that consults the Phase 4 target description, and the `E7201`–`E7204` verifier diagnostics |
| `61_x86_backend.core` | 3,524 | LIR to x86-64 machine code (Phase 4/6): consumes `55_alloc` physical registers (`r12..r15`, selective 0/2/4 callee-saved, per-function frames, direct reg-reg ALU/CMP/COPY, `cmp+jcc` fusion, compact imm, `push r12..r15`, direct self-TCO, leaf-function inlining, per-function `mod_id`/`req_mod` call relocs) and `56_schedule` order (`g_sched_all`); i64/f64 constants, ADD/SUB/MUL/DIV/MOD, bit ops (`&`/`|`/`^`/`<<`/`>>`), unary (`-x`/`!x`), logic and/or with short-circuit, signed compares, RET; compiler intrinsics (`__atomic_*`, `__sys_*`, `__mem_*`) lowered from the frame instead of a call; refuses incomplete functions and ops outside the subset |
| `70_main.core` | 458 | CLI flag parser (`--icon`, `--target`, `--stack-budget`, `--log-*`) & entry |
| `75_analysis.core` | 470 | Static analysis helpers (arena lifetime, thread-spawn heuristics, transitive effect contract enforcement `E2011` for `@no_alloc`/`@no_io`/`@no_syscall`/`@pure`) |
| `77_rv32.core` | 400 | Experimental `esp32-c3` RV32IM bare-metal emitter |
| `78_arm64_enc.core` | 406 | ARM64 A64 instruction encoders & raw `i64` print helper |
| `79_arm64_state.core` | 479 | ARM64 compiler state, syscall table (`memfd_create`/`execveat`) & helpers |
| `80_arm64.core` | 1,136 | Self-hosting `linux-arm64` / `android-arm64` expression/call/slice/file/os/`__mem_*`/`__sys_*`/`__dl_*`/`__ccall_arr`/`__f32_*`/`elf_lseek` lowering |
| `81_arm64_stmt.core` | 1,446 | ARM64 statement, `var a: [N]i64`, `{var}` print interpolation, local `buf`, fat `[]u8` params, Pass 0–4 & W^X static / `--vulkan` PIE `ET_DYN` ELF64 emitter |
| **Total** | **35972** | **37 files** (`stratac_all.core` is generated by concatenation) |

### Native Tools (`tools/*.core` → 13 core binaries + 2 adapters = 15 binaries)

`strata_cli.core` (`4,796` L, driver) · `strata_common.core` (shared JSON/byte helpers) · `strata_repl.core` (`1,351` L, REPL v4) · `strata_cov.core` (union line/branch coverage) · `strata_dev.core` (`STR_DEV1` inspector) · `strata_core_level.core` (`797` L) + `strata_core_level_patterns.core` (`290` L) + `strata_core_level_rules.core` (`266` L, strict-onion `Core 0..7` classifier) · `strata_pkg.core` (`.spkg` manager) · `strata_fetch.core` (`path`/`git` fetcher) · `strata_pack.core` (SUEF v1 packer + HMAC-SHA256) · `strata_exec.core` (SUEF v1 loader/inspector) · `strata_mutate.core` (mutation runner) · `strata_debug.core` (native debugger) · `strata_doc.core` (Markdown generator) · `strata_lsp.core` (`842` L) + `strata_lsp_{io,sym,ws}.core` (LSP adapter w/ live `strata-core-level` diagnostics) · `strata_mcp.core` (MCP adapter).

---

## Compiler Internal Limits (hard, and no longer silent)

Tabele kompilatora to statyczne BSS (zero `malloc`). Do `v0.9.14` przekroczenie rozmiaru tabeli
**nie było sprawdzane** — zapis szedł w sąsiednią tablicę i kompilator albo kłamał (fałszywe
`E8025`/`E2002` w niepowiązanym kodzie), albo kończył SIGSEGV. Zmierzone na StrataCommander
(22 moduły, 12 417 linii): potrzebuje **1 290** funkcji i **178 423** tokenów, przy ówczesnych
limitach **1 024** i **131 072** — oba pękły i to była przyczyna „niewyjaśnianych” błędów.

Od `v0.9.15` każdy zapis do tabeli jest poprzedzony `lim_need(nazwa, użyte, max)`
(`compiler/src/05_limits.core`), a rozmiary mają zapas 2–3x nad zmierzonym zużyciem:

| Tabela | Limit | Zmierzone (StrataCommander) | Kto sprawdza |
| --- | ---: | ---: | --- |
| `tok` | 524 288 | 178 423 | `push_tok` (lexer) |
| `fns` | 4 096 | 1 290 | `parse_fn` (2 ścieżki) |
| `relocs` | 65 536 | 4 111 | `add_ro_reloc`/`add_rw_reloc`/`add_iat_reloc` |
| `call_relocs` | 65 536 | 6 973 | 4 miejsca wywołań |
| `bufs` | 1 024 | 193 (75% starego 256!) | `parse_buf_decl`, globalny `buf` |
| `gvars` | 2 048 | 280 | `parse_var_decl` |
| `consts` | 2 048 | 211 | `parse_const_decl` |
| `tbls` | 512 | 33 | `table` (2 ścieżki) |
| `const_arrs` | 256 | — | `const NAME = [..]` (był twardy `caid < 64`, który po cichu gubił wpisy) |
| `rw_prm` / `rw_calls` | 512 / 256 | 0 w standardzie | przebieg `E8030` |
| `rodata` | 1 MiB | — | `ro_put_str`, `emit_str_assign`, tablice `const` |

Komunikat jest celowo „miękki”, bo to limit **kompilatora**, nie błąd w kodzie użytkownika:

```
error: compiler limit: table `fns` is full (4096/4096 entries in one compilation)
  hint: split the program into more `import` modules (each module is compiled on its own),
        or raise this table's size in compiler/src/00_state.core
```

**Co nadal nie jest w 100% pokryte (uczciwie):** pojedyncze zapisy bajtów do `.rodata`
w wyrażeniach (`rodata[i] = b` w kilku miejscach `parse_expr`) nie mają sprawdzenia przed
zapisem — chroni je rozmiar bufora 1 MiB i guardy w helperach znających długość
(`ro_put_str`, `emit_str_assign`, pętla tablic `const`). Przy ponad 1 MiB literałów w jednym
pliku granica może zostać przekroczona, zanim ktokolwiek to zauważy — to następny kandydat
na `lim_need` w każdym z tych miejsc.

### Size ratchet policy (`v0.9.29`)

Budżety z G7 (rozmiar binarek) i ratchety z G5 (linie plików/funkcji) mają **jeden cel**: nie
pozwolić, żeby kompilator rósł bez decyzji. Do `v0.9.28` były przy tym tak ciasne, że każda
optymalizacja (rozwijanie pętli, inline, szybszy dispatcher) zapalała bramkę i stawiała wybór
„kod albo CI”. Od `v0.9.29` obowiązuje jawne pierwszeństwo:

> **Szybszy kod > mniejsza binarka.** Budżet `stratac` to **2048 KB** (`v0.9.105`; wcześniej
> 756 KB), a bramka wymaga **co najmniej 16 KB zapasu** nad zmierzonym rozmiarem
> (`G7: size budgets respected (stratac 739K/768K, zapas 28K >= 16K)`). Budżet bez rezerwy
> jest błędem, nie sukcesem.

> **Wyjątek: faza GPU (`arena/1d8641da-strata`).** Rozmiar binarki jest tu **odłożony**,
> nie zaniedbany. Budżet `stratac` wynosi **2 MB**, a ratchety G5 na plikach GPU
> (`std/spirv.core`, `compiler/src/60_tir.core`) są podniesione z wyprzedzeniem, żeby praca
> nad emiterem shaderów i warstwą TIR nie zatrzymywała się na każdym kroku na bramce rozmiaru.
> **Redukcja robi się później, na jednym stabilnym obrazie**, a nie przy każdej zmianie —
> wtedy optymalizacje mają jeden punkt odniesienia, a nie dryfują wraz z każdym commitem.
> Do tego czasu bramka nadal łapie przypadkowy wzrost (rezerwa 16 KB) i nie pozwala, żeby
> limit był cichą zmianą: podniesienie musi mieć wpis w komentarzu przy liczbie.

Konsekwencje w praktyce:

- liczby żyją w **jednym miejscu** — `scripts/check_golden.sh` (`G7_STRATAC_KB`, `G7_RESERVE_KB`),
  a `scripts/test.sh` wyprowadza z nich swój pin (wcześniej pin 626 000 B był osobną, ręcznie
  podnoszoną stałą i rozjeżdżał się z G7), i sprawdza w grupie `[34/35]`, że oba pliki mają tę
  samą liczbę;
- podniesienie budżetu jest **dozwolone i oczekiwane**, jeśli kupuje szybkość — ale musi być
  świadome (wpis w CHANGELOG + uzasadnienie w komentarzu przy liczbie), nie „przy okazji”;
- ratchety G5 dostały ten sam zapas (+100–120 linii na plikach, które są pod sufitem), bo
  optymalizacje dopisują kod również w źródłach.

## Binary Layouts (W^X & Zero `libc`)

- **Default Linux ELF64 (`build_elf64`):** 2 `PT_LOAD` segments — `#1` `PF_R|PF_X` (`.text` + `.rodata`), `#2` `PF_R|PF_W` (`.rwdata`, mapped `+0x1000` higher) — plus a non-loaded 72-byte **`STRACAP\x01`** trailer (`stack_max_bytes`, `cap_flags`, `cap_bits`, 384-bit syscall reachability bitmap).
- **Opt-In `--vulkan` ELF64 (`build_elf64_dl`):** adds `PT_PHDR`, `PT_INTERP`, and minimal dynamic tables to `dlopen("libvulkan.so.1")` while keeping code/data strictly W^X.
- **Windows PE32+ (`build_pe64`):** DOS header (`STRATA\x01\x00` universal magic at `0x40`, `e_lfanew = 0x50`), `.text` (`0x60000020` R-X), `.rdata` (`0x40000040` R--, `KERNEL32.dll` IAT/IDT + rodata), `.data` (`0xC0000040` RW-), and when `--icon <file.ico>` is passed, a 4th read-only **`.rsrc`** section (`0x40000040`, `DataDirectory[2]`, 3-level tree: `RT_ICON=3`, `RT_GROUP_ICON=14`, language `0x0409`, 8-byte aligned DIB/PNG payloads).
- **Networking v2 (`std.net`, `938` L):** `@target(linux)`, zero-libc, backed by a 32-slot lock-free `atomic.cas` scratch pool (no lock held across blocking syscalls), `MSG_NOSIGNAL` send with `ENOTSOCK` fallback, `shutdown`, sockopts, peer address helpers, `poll_many`, `epoll_*`, and `AF_UNIX` helpers (DNS/HTTP/`resolv.conf` scratch buffers remain global).

---

## Golden Rules Gate (`scripts/check_golden.sh`, G1–G9)

Every `./scripts/test.sh` run enforces 9 zero-Python architectural invariants:
1. **G1:** zero Python invocations in runtime, `Makefile`, CI, scripts, `compiler/`, `tools/`, `std/`.
2. **G2:** all 14 toolchain binaries (12 core incl. `strata-core-level`, `strata-c67`, `strata-repl` + `strata-lsp`/`strata-mcp`) + default user ELF64 are static zero-`libc` (`PT_INTERP`/`PT_DYNAMIC`-free) and strictly W^X.
3. **G3:** `./strata features` JSON matches all `65` `std/*.core` modules with 0 duplicates.
4. **G4:** `std/` contains no `extern "C"`, `malloc()`, or `free()`.
5. **G5:** anti-monster file/function line-count ratchets (new files `<= 1500` L, new fns `<= 320` L).
6. **G6:** `tools/` reuses `strata_common.rd_u8`/`wr_u8` (no cloned `_rd8`/`_wr8` helpers).
7. **G7:** binary & asset size budgets (`stratac <= 2048K`, `strata <= 368K`, `strata-pkg <= 344K`, `logo.png <= 150K`), with a **mandatory reserve** — the budget must sit at least 16 KB above the measured size (see §*Size ratchet policy*).
8. **G8:** all `docs/*.md` links in `README.md` and `AGENTS.md` resolve.
9. **G9:** every binary `make bootstrap` produces is packaged by `.github/workflows/release.yml` (a built-but-unshipped tool is a release bug, not an optional extra).

See also [GETTING_STARTED.md](GETTING_STARTED.md), [LANGUAGE_REFERENCE.md](LANGUAGE_REFERENCE.md), [STDLIB_REFERENCE.md](STDLIB_REFERENCE.md), [TOOLS_REFERENCE.md](TOOLS_REFERENCE.md), and [COMPATIBILITY.md](COMPATIBILITY.md).

---

## Zero-GC Tensor, Autograd & Opt-In Vulkan Compute

- **`std.tensor`:** arena-backed 32 B/64 B-aligned `f64`/`f32`/`bf16`/`fp16` tensors with zero-cost nominal handles (`Tensor`, `TensorF32`, `TensorBF16`, `TensorFP16`), 3-tier runtime-dispatched SIMD microkernels (**AVX-512 → AVX2+FMA → SSE2 scalar**, 2-thread row-split GEMM), reverse-mode tape autograd (`backward`, SGD, Adam), `.stw` binary checkpoints with FNV-1a integrity verification, `Conv2D`, `LayerNorm`, `Dropout`, `GELU`, `Causal Softmax`, `Multi-Head Attention`, and a Pre-LN `Transformer` block. See [examples/tensor_bench.core](../examples/tensor_bench.core).
- **`std.spirv` + `std.vulkan`:** pure-STRATA **SPIR-V 1.3** binary shader emitter (7 elementwise kernels + 16×16 shared-memory tiled GEMM) and opt-in `--vulkan` in-process Vulkan compute runtime (verified live on Intel UHD Graphics 620 / Mesa ANV; gracefully falls back when compiled without `--vulkan` so default binaries stay strictly static and `PT_INTERP`-free). See [examples/vulkan_bench.core](../examples/vulkan_bench.core) and [tests/std/test_vulkan.core](../tests/std/test_vulkan.core).

---

## Native GUI, Concurrency & Lock-Free IPC

- **Zero-Libc Native GUI (`std.ui`) + Headless Testing + JSON `ui.dump()`:** arena-backed widget tree (`Window`, `VBox`, `HBox`, `Label`, `Button`, `Input`, `Checkbox`, `List`, modal `Dialog`) rendering via native Linux **Wayland** (`wl_shm`, zero `libwayland`/GTK/Qt) and native Windows **Win32** (`USER32`/`GDI32 StretchDIBits`) — with built-in headless layout assertions, visual snapshot hashing, and JSON `ui.dump()`.
- **OS Threads, Hardware Atomics, Subprocess & Shared Memory IPC (`std.ipc`):** native OS threads (`clone`+`futex` on Linux, `CreateThread` on Windows), lock-free `x86_64` atomics (`lock xadd`, `lock cmpxchg`, `mfence`), subprocess execution (`process.run`), `process.fork`/`wait`, and a 64 B cache-line-padded lock-free ring buffer (`MAP_SHARED` / `CreateFileMappingA`).

---

## Safety, Quality Engine & Integrity Tooling

- **Zero-Cost `Option<T>`, `Result<T, E>` & `@must_close`:** lowered to `(rax, rdx)` (0 B heap, 0 `.eh_frame`), `?` propagation, `must_use`, `@must_close` handle annotation (**declarative in `0.9.0` — leak detection is planned, not implemented**; there is no `E2002` must-close diagnostic), static `[Error Flow Diagnostics]` in `xray`, and Error Return Trace in `-g` debug builds.
- **Unconditional W^X, Stack Budgets, Seccomp & Effect Contracts:** zero `RWX` code paths in `compiler/src/*.core`; `@no_recurse` (enforced) plus `@no_alloc`, `@no_io`, `@no_syscall`, `@pure` (**annotations only on `0.9.100` — parsed, recorded in
  `strata xray`, never enforced**; an *unknown* annotation is a hard `E1006` since `v0.9.99`); static `--stack-budget`, `STRACAP` syscall/capability binary trailer, `--emit-seccomp`, `strata fuzz`, and `strata verify` policy enforcement (`--max-stack`, `--allow-caps`, `--require-seccomp`).
- **Mutation Testing (`@mutate(100)`) & Verification:** annotate functions with `@mutate(100)` inside `./strata test`, run whole-file analysis via `./strata mutate --json` (native `build/strata-mutate`), and generate SHA-256 verification reports via `./strata verify --json`.
- **Obfuscation & CI Integrity (`--protect`, `sign` / `verify-sig`):**
  - `./strata build --protect` applies W^X-safe per-string **XOR literal obfuscation + stack decode** to deter casual `strings` inspection (not cryptographic protection against reverse engineering or dynamic debugging).
  - `./strata sign` / `verify-sig` implements **symmetric `HMAC-SHA256` (RFC 4231)** integrity verification for **trusted CI pipelines** sharing a secret key (not asymmetric Ed25519 signing for untrusted public distribution).
- **Project Workflow (`strata.toml`), Registry-Free Packages & JSON Protocol:** `strata new` scaffolds `strata.toml`; `[dependencies]` supports local `path` and pinned `git` (`rev`) via native `build/strata-fetch` with deterministic `sha256` verification + `strata.lock`. Whole-program BFS tree-shaking drops unused imported functions/buffers (0 B / 0 `mmap`). All CLI commands emit unified JSON (`schema_version: "1.0"`, machine-readable codes `E1001`–`E9004`;
  the only documented exception is `strata build --json` when the rejection happens at **emission**
  time — e.g. `file_open` for `windows-x86_64` — where the CLI forwards `stratac`'s human diagnostic
  on stderr and reports the generic `E1001` in JSON; see [COMPATIBILITY.md](COMPATIBILITY.md)). See [AGENTS.md](../AGENTS.md) and [skills/strata/SKILL.md](../skills/strata/SKILL.md).

---

## 15-Project STRATA Suite (`suite/`)

- **Performance (`suite/performance/`):** `matmul`, `soa_vs_aos`, `hash_table`, `sorting`, `memory_bw`.
- **Applications & Concurrency (`suite/applications/`, `suite/concurrency/`):** `csv_analytics`, `log_analyzer`, `mini_kv_db`, `thread_pool`, `ipc_pipeline`.
- **Platform, Quality, GUI & Agent (`suite/platform/`, `suite/quality/`, `suite/gui/`, `suite/toolchain/`):** `universal_cli` (SUEF v1), `json_fuzz` (200 fuzz cases), `contract_fortress`, `notes_app` (GUI + Headless + `ui.dump()`), `agent_challenge`.

---

## Self-Hosting Verification & Test Suite

```bash
# Run the full zero-Python native test suite (29 groups incl. Golden Rules 9/9)
./scripts/test.sh

# Bootstrap all 9 zero-Python native binaries (bit-exact Stage 2 fixed point)
make bootstrap

# Verify Stage 2 self-hosted compiler bit-for-bit fixed point manually
./build/stratac build/stratac_all.core /tmp/stratac1
/tmp/stratac1 build/stratac_all.core /tmp/stratac2
sha256sum /tmp/stratac1 /tmp/stratac2

# Launch native W^X in-memory x86-64 REPL or source-level debugger
make repl
./strata debug examples/fib.core
```

---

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
