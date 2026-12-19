# STRATA Core 2 Memory & Execution Contract (v1.0 — Frozen)

**Core 2** is the portable architectural anchor of STRATA. Every high-level feature in Core 4 lowers into Core 2, and every backend (Python bootstrap or self-hosted Stage 2 `stratac`) must honor this exact contract.

---

## 1. Value Representation & ABI

| Core 4 / Core 3 Type | Core 2 Representation | x86-64 Machine Representation |
|---|---|---|
| `i8..i64`, `u8..u64`, `bool` | 64-bit integer register / slot | `i64` (zero-extended on `u8` load via `movzbq`) |
| `f64` | IEEE-754 double | 64-bit bit-pattern in GPR / `xmm0`–`xmm1` |
| `[]u8` (slice) | Fat pair `(ptr: i64, len: i64)` | Passed as 2 consecutive args (`ptr`, `len`); returned in `(rax, rdx)` |
| `struct S { ... }` | Scalar Replacement of Aggregates (SROA) | Expanded to individual scalar fields in Core 3 (0 heap cost) |

### Calling Convention (System V AMD64)
- Arguments 1..6: `rdi`, `rsi`, `rdx`, `rcx`, `r8`, `r9`.
- Arguments 7+: pushed right-to-left on stack (`[rbp + 16 + (i - 6) * 8]`), cleaned by caller.
- Scalar return value: `rax`. Slice `[]u8` return value: `rax` (`ptr`) + `rdx` (`len`).
- Callee-saved registers: `rbx`, `rbp`, `r12`, `r13`, `r14`, `r15`.

---

## 2. Memory Model & Scoped Arenas

STRATA has **no implicit `malloc` and no garbage collector**. All bulk memory is explicit and deterministic:

1. **Scoped Arenas (`table` and `buf`):**
   - Lowered to `ArenaAlloc` (`sys_mmap(MAP_PRIVATE | MAP_ANONYMOUS)`) on scope entry and `ArenaFree` (`sys_munmap`) before exit.
   - Expressions in `exit(expr)` referencing arenas are hoisted into locals before `ArenaFree` (preventing use-after-free).
2. **Explicit Layouts:**
   - `@layout(SoA)` (default): column `c` starts at `c * rows * 8`, stride `8` bytes. Eligible for 256-bit AVX2 `count`/`sum` pipelines.
   - `@layout(AoS)`: column `c` starts at `c * 8`, stride `num_fields * 8` bytes. SIMD pipelines explicitly report `vectorized: false` in `strata xray`.
   - `Buf`: contiguous byte arena (`stride = 1`), zero-initialized by kernel `mmap`.
3. **W^X ELF64 Segment Layout:**
   - Programs without mutable global slots emit 1 `PT_LOAD` (`PF_R | PF_X`).
   - Programs with global arena/argv slots (`.global.*`) emit 2 `PT_LOAD` segments:
     - Segment 1: `PF_R | PF_X` (`.text` + read-only `.rodata`)
     - Segment 2: `PF_R | PF_W` (`.global.*`, mapped `+0x1000` higher in virtual memory — strictly non-executable, **no `RWE` pages**).

---

## 3. Compile-Time Contracts & Effects

Contracts are verified at `Core 4 → Core 3` and carry zero runtime cost:

- **`@no_alloc`**: forbids `TableDecl` and `BufDecl` allocations inside the annotated function.
- **`@no_io`**: forbids `print`, `file_*`, `os.*` path syscalls, `net.*` sockets, `sleep_ms`, and transitive calls to any I/O-performing function.
- **`@readonly`**: string literals and static slices reside in `R+X` `.rodata`.
- **`clobbers(...)`**: every register modified by an inline `@arch(x86_64) core1 fn` must be explicitly declared.
- **Native Tests (`test` / `assert` / `with mock`)**: strictly Core 4 only. Type-checked in all builds, lowered only in `test_mode=True`, and **0 bytes** in production Core 3/2/1/0/ELF64.

---

## 4. Debug Safety (`-g` / `--debug`)

- **Bounds checks**: `LoadByte(buf)`, `BufStore`, `SoALoad`, `SoAStore` carry `"bound": rows` in Core 2 when `debug=True`. Lowered to a single unsigned `cmp + jb` check; out-of-bounds prints `PANIC: index out of bounds at <file>:<line>` to `stderr` and exits `101`.
- **ELF64 Symbols**: `-g` appends `.symtab`, `.strtab`, and `.shstrtab` for `gdb`/`nm`/`readelf` without modifying runtime `PT_LOAD` mappings.
