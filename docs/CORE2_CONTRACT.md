# STRATA Core 2 Memory & Execution Contract (v1.1 — Frozen)

**Core 2** is the portable architectural anchor of STRATA. Every high-level feature in Core 4 lowers into Core 2, and every backend (Python bootstrap or self-hosted Stage 2 `stratac`) must honor this exact contract.

---

## 1. Value Representation, Numeric Semantics & ABI

| Core 4 / Core 3 Type | Core 2 Representation | x86-64 Machine Representation |
|---|---|---|
| `i8..i64`, `u8..u64`, `bool` | 64-bit integer register / slot | `i64` (two's complement; `u8` loads zero-extended via `movzbq`) |
| `f64` | IEEE-754 binary64 double | 64-bit bit-pattern in GPR for internal calls; SSE2 `xmm0`–`xmm1` for arithmetic |
| `enum E { ... }` | 64-bit integer discriminant | `i64` (`0, 1, 2, ...` in declaration order) |
| `[]u8` (slice) | Fat pair `(ptr: i64, len: i64)` | Passed as 2 consecutive args (`ptr`, `len`); returned in `(rax, rdx)` |
| `Result<T, E>` | Tagged pair `(val_or_err: i64, tag: i64)` | Returned in `(rax, rdx)`: `rdx == 0` is `Ok(rax)`, `rdx == 1` is `Err(rax)` |
| `struct S { ... }` | Scalar Replacement of Aggregates (SROA) | Expanded to individual scalar fields in Core 3 (0 heap cost) |

### Numeric & Overflow Semantics
- **Machine width:** All integer arithmetic (`+`, `-`, `*`, `/`, `%`, `&`, `|`, `^`, `<<`, `>>`) executes in 64-bit two's-complement arithmetic (modulo $2^{64}$ wrapping on `+`, `-`, `*`). Narrow types (`i8`, `i16`, `i32`, `u8`, `u16`, `u32`) are widened to 64-bit registers during evaluation and truncated on narrow stores (`buf[i] = v` stores `v & 0xFF`).
- **Bitwise shifts:** Shift counts are masked by the hardware (`count & 63` on x86-64). Right shift `>>` is arithmetic (`sar`).
- **Division & modulo (`/` and `%`):** Signed 64-bit `idiv`, truncating toward zero (so `-7 % 3 == -1`). `%` is integer-only (`f64` disallowed); constant `% 0` is rejected at compile time. Runtime division/modulo by zero raises hardware `#DE` (`SIGFPE`) unless guarded by user code or `Result` (the native `stratac --repl` guards both `/` and `%` by zero).
- **Floating-point (`f64`):** IEEE-754 round-to-nearest-even via SSE2 scalar instructions (`addsd`, `subsd`, `mulsd`, `divsd`, `ucomisd`).

### Calling Convention (Internal STRATA ABI vs System V AMD64)
- **Internal STRATA calls:**
  - Arguments 1..6 (integers, pointers, `enum`, slice components, and `f64` 64-bit patterns): `rdi`, `rsi`, `rdx`, `rcx`, `r8`, `r9`.
  - Arguments 7+: pushed right-to-left on stack (`[rbp + 16 + (i - 6) * 8]`), cleaned by caller.
  - Scalar return value: `rax`. Fat return (`[]u8` or `Result<T, E>`): `(rax, rdx)`.
  - Callee-saved registers: `rbx`, `rbp`, `r12`, `r13`, `r14`, `r15`.
- **Note on C FFI:** Standard System V AMD64 passes `f64` arguments in `xmm0`–`xmm7` and returns `f64` in `xmm0`. STRATA's internal ABI intentionally passes `f64` bit-patterns in GPRs to keep Core 2 uniform and zero-libc; any future `extern "C"` FFI boundary must explicitly marshal `f64` through `xmm0`–`xmm7`.

---

## 2. Memory Model, Safety Rules & Scoped Arenas

STRATA has **no implicit `malloc` and no garbage collector**. All bulk memory is explicit, deterministic, and governed by three rules:

1. **Scoped Arenas (`table` and `buf`):**
   - Lowered to `ArenaAlloc` (`sys_mmap(MAP_PRIVATE | MAP_ANONYMOUS)`) on scope entry and `ArenaFree` (`sys_munmap`) before exit.
   - Expressions in `exit(expr)` referencing arenas are hoisted into locals before `ArenaFree` (preventing use-after-free).
2. **Slice Lifetime Rule (Borrowed View Downwards):**
   - A `[]u8` slice is a non-owning `(ptr, len)` view into `.rodata`, `argv`, or a caller-owned `buf`/arena.
   - Slices may be passed *downward* into callees (`fn parse(s: []u8)`), but must never outlive the `buf`/arena that backs them. Functions that produce new byte data accept a destination `buf`/arena as a parameter (*memory as a parameter*).
3. **Explicit Layouts & Unconditional W^X ELF64:**
   - `@layout(SoA)` (default): column `c` starts at `c * rows * 8`, stride `8` bytes. Eligible for 256-bit AVX2 `count`/`sum`/`min`/`max` and fused `filter(...).sum(...)` pipelines.
   - `@layout(AoS)`: column `c` starts at `c * 8`, stride `num_fields * 8` bytes. SIMD pipelines explicitly report `vectorized: false` in `strata xray`.
   - `Buf`: contiguous byte arena (`stride = 1`), zero-initialized by kernel `mmap`.
   - **Unconditional W^X:** `emit_elf64` has **no** `RWX` code path. `PT_LOAD #1` is always `PF_R | PF_X` (`.text` + `.rodata`); mutable globals (`.global.*`) always live in a separate `PT_LOAD #2` (`PF_R | PF_W`, mapped `+0x1000` higher in virtual memory).
   - **Atomic W^X Dynamic Execution (`__sys_wx_exec`):** `__sys_wx_exec(code_ptr, size, arg0) -> i64` validates `code_ptr > 0`, `size > 0`, and 4096-byte page alignment on both; on Linux x86-64 it performs `mprotect(PROT_READ | PROT_EXEC) → call code_ptr(arg0) → mprotect(PROT_READ | PROT_WRITE)` while preserving `r12..r15` (never `RWX`), returning `-1` on validation/`mprotect` failure. On Windows x86-64 it returns `-1`.

---

## 3. Compile-Time Contracts & Effects

Contracts are verified transitively across the call graph at `Core 4 → Core 3` and carry **0 bytes** of runtime cost:

| Contract | Compile-Time Guarantee |
|---|---|
| `@no_alloc` | Forbids `TableDecl` and `BufDecl` allocations inside the function. |
| `@no_io` | Forbids `print`, `file_*`, `os.*` path syscalls, `net.*` sockets, `sleep_ms`, and transitive calls to I/O functions. |
| `@no_syscall` | Forbids **all** Linux syscalls (I/O, `exit`, `mmap`, `time`, `getpid`, `getcwd`, `chdir`, `stat`) directly or transitively. |
| `@pure` | Enforces `@no_syscall` + `@no_alloc` + no mutations to global `buf`/`table` state (directly or transitively). |
| `@readonly` | String literals and static slices reside in `R+X` `.rodata`. |
| `@mutate` / `@mutate(N)` | Test-strength contract enforced automatically during `strata test` (mutates function AST in RAM via `memfd_create` and fails if mutation score < `N%`; 0 bytes in production). |
| `clobbers(...)` | Every register modified by an inline `@arch(x86_64) core1 fn` must be explicitly declared. |

- **Native Tests (`test` / `assert` / `with mock`)**: strictly Core 4 only. Type-checked in all builds, lowered only in `test_mode=True`, and **0 bytes** in production Core 3/2/1/0/ELF64.

---

## 4. Error Model (`enum` + `Result<T, E>` + `?`)

- **Zero-cost production lowering:** `Result<T, E>` lowers to `(rax, rdx)` (`rdx = 0` for `Ok`, `rdx = 1` for `Err`). No heap allocation, no exception tables (`.eh_frame`), no stack unwinding.
- **Must-use enforcement:** Ignoring a `Result<T, E>` return value without `match` or `?` is a compile-time `TypeCheckError`.
- **Static Error Flow (`strata xray`):** Reports every function that can return `Err`, its error enum type, `?` propagation chains, and error-handling `match` boundaries.

---

## 5. Debug Safety (`-g` / `--debug`)

- **Bounds checks:** `LoadByte(buf)`, `BufStore`, `SoALoad`, `SoAStore` carry `"bound": rows` in Core 2 when `debug=True`. Lowered to a single unsigned `cmp + jb` check; out-of-bounds prints `PANIC: index out of bounds at <file>:<line>` to `stderr` and exits `101`.
- **Error Return Trace:** When compiled with `-g`, `return Err(...)` and `?` propagation record `(fn_name, file:line, reason)` into a fixed-size static ring buffer in `.rwdata` (zero heap allocation, zero `libc`, 0 bytes in production builds).
- **ELF64 Symbols:** `-g` appends `.symtab`, `.strtab`, and `.shstrtab` for `gdb`/`nm`/`readelf` without modifying runtime `PT_LOAD` mappings.
