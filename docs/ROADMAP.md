# STRATA System Design & Roadmap (TODO)

This document defines the architectural boundaries of STRATA so the system stays **small, verifiable, and coherent** — never bloated.

---

## Architectural Boundaries

| Layer / Component | Responsibility | Lives In |
|---|---|---|
| **Core Language (`Core 4 → Core 0`)** | Types, arenas (`table`/`buf`), `struct` (SROA), `enum`, `Result<T, E>`, `?`, effects (`@pure`, `@no_alloc`, `@no_io`, `@no_syscall`), W^X ELF64 | Compiler core (`src/strata`, `compiler/stratac.core`) |
| **Quality Engine** | Native `test`, `assert`, `with mock`, doctests, `benchmark "..."` — **0 bytes** in production ELF64 | Core 4 → stripped before Core 3 |
| **Verification & X-Ray** | `strata xray` (layer lowering, SIMD proofs, Error Flow), `strata verify` (static proofs + tests + reproducible SHA-256) | Compiler CLI |
| **STRATA Shield** | Optional `--protect` pass (W^X-safe string obfuscation, symbol stripping), `strata sign` / `strata verify-sig` | Backend / Toolchain |
| **Agent Support** | `AGENTS.md`, `skills/strata/SKILL.md`, `strata features`, `strata check --json` | Repo + CLI |

---

## Roadmap & TODO

### v0.5 (Current)
- [x] Unconditional W^X ELF64 (zero `RWX` code paths)
- [x] Stage 2 self-hosted `stratac.core` (W^X, `for`, `not`, `struct`, `defer`, `test`/`mock`, `import`, `match`, `[]u8` slices, `-g` bounds checks, AVX2 SIMD, `print("x={x}")`, `--xray`, bit-for-bit fixed point)
- [x] Transitive effect contracts: `@no_alloc`, `@no_io`, `@no_syscall`, `@pure`
- [x] Zero-cost error model: `enum`, `Result<T, E>` in `(rax, rdx)`, `?`, `must_use`, `xray` Error Flow, `-g` Error Return Trace
- [x] Data-Oriented SoA: `table.min()`, `table.max()`, zero-alloc `table.filter(...).sum(...)` fusion
- [x] Agent-Ready Kit: `AGENTS.md`, `skills/strata/SKILL.md`, `strata features`, `strata check --json`
- [x] `strata verify` (Verification Report)
- [x] Native `benchmark "..."` blocks + `strata bench`
- [x] STRATA Shield v1 (`build --protect` W^X string encryption + `sign` / `verify-sig`)
- [x] Native Windows x64 PE32+ cross-compilation (`build --target windows-x86_64`, zero LLVM/MinGW, `KERNEL32.dll` IAT, W^X)

### v0.6 — Type System, Modules & Linux+Windows Platform TODO
- [ ] `Option<T>` (`Some(v)` / `None`) and tuples `(T1, T2)`
- [ ] Explicit numeric casts (`as i64`, `as f64`, `as u8`)
- [ ] Project manifest (`strata.toml`), explicit symbol exports (`pub fn`), module privacy
- [ ] **Platform Abstraction (Linux + Windows x86-64)**:
  - [ ] Multi-DLL PE32+ IAT (`KERNEL32.dll`, plus `USER32.dll`/`GDI32.dll` for `std.ui`)
  - [ ] Full Windows x64 runtime parity (`VirtualFree`, string interpolation, `SysWriteSlice`, `SysSleepMs`, `SysMonotonicNs`, file I/O)
  - [ ] Multi-target CLI (`strata build --target linux-x86_64 --target windows-x86_64` / `--target universal-x86_64`)
- [ ] **SUEF v1 (STRATA Universal Executable Format)**:
  - [ ] 1-file native Linux + Windows x86-64 binary: valid W^X PE32+ (`STRATA\x01\x00` at offset `0x40`) + indexed ELF64 overlay + SHA-256 slice table
  - [ ] Extensible slice table (future `linux-arm64`, `freebsd-x86_64`, `macos-arm64`)
  - [ ] Linux `binfmt_misc` + `memfd_create`/`execveat` zero-temp-file launcher (`strata-exec`)
- [ ] **`std.ui` v1 (Tkinter-style GUI + Built-in Headless Tests)**:
  - [ ] Arena-backed widget tree (`Window`, `Label`, `Button`, `TextInput`, `VBox`, `HBox`) + pure-STRATA 2D software renderer (`buf` ARGB framebuffer)
  - [ ] Built-in Headless backend in `strata test` (clicks, typing, visibility, overlap/bounds assertions, pixel snapshots — 0 external libs)
  - [ ] Native display bridges: Windows `USER32.dll`/`GDI32.dll` + Linux X11 Unix socket (`/tmp/.X11-unix/X0`, zero `libc`)
- [x] Standard library expansion:
  - [x] `std.string` (zero-alloc `trim`, `starts_with`, `ends_with`, `contains`, `index_of_byte`, `parse_i64`, ASCII helpers)
  - [x] `std.collections` (zero-alloc primitives for arena-backed hash maps, ring buffers, 64-bit bitsets, `popcount64`)
  - [x] `std.path` (zero-copy `is_abs`, `basename`, `dirname`, `ext`, `has_ext`)
  - [x] `std.process` (direct Linux `pid`, `ppid`, `uid`, `euid`, `gid` via inline `core1`)
  - [x] `std.crypto` (`const_time_eq`, `fnv1a_64`, `djb2`, `xor_checksum`, kernel CSPRNG `random_i64` via `/dev/urandom`; audited FFI for AEAD/Ed25519 still planned)

### v0.7 — Concurrency Engine TODO
- [x] OS Threads (`thread_spawn` / `thread_join`: Linux `clone` + `futex`, Windows `CreateThread` + `WaitForSingleObject` — zero libc)
- [x] `std.atomic` (hardware lock-free `lock xadd`, `lock cmpxchg`, `mfence` on Linux + Windows)
- [x] Subprocess & Multiprocessing (`process.run` on Linux+Windows, `process.fork` / `process.wait`)
- [ ] Arena ownership rules for safe sharing across threads (no data races on mutable `table`/`buf`)
- [ ] `parallel for i in a..b` over disjoint SoA table chunks
- [ ] Channels / thread pool built on explicit arenas

### v0.8 — Optimizer, Hardware Awareness, Shield v2 & Ecosystem TODO
- [ ] Register allocator + constant folding + dead code elimination + inlining + tail-call optimization (close the `fib(35)` gap vs `gcc -O2`)
- [ ] Runtime `CPUID` auto-dispatch (AVX2 fast path with automatic scalar fallback on older x86-64 CPUs)
- [ ] Memory Layout Report in `strata xray` (struct/table byte size, stride, 64 B cache-line estimate, padding diagnostics)
- [ ] Hardware security hardening: Intel CET (`endbr64` landing pads) alongside unconditional W^X / `NX_COMPAT`
- [ ] STRATA Shield v2: `@protect("vm")` Core 2 bytecode micro-VM for selected commercial functions (100% W^X)
- [ ] Quality Engine v2: `property "..."` (deterministic PRNG + shrinking) and `fuzz "..."`
- [ ] Thin MCP Server & LSP wrapping `strata check --json`, `strata features`, and `strata xray`
- [ ] Full Stage 2 migration (retire Python bootstrap once `stratac.core` covers 100% of Core 4)
