# STRATA Compatibility Matrix (`0.9.0`)

Honest matrix of targets, compiler features, standard library modules, CLI commands, and what has been **verified live** versus **structurally/simulator-checked**.

Legend:
- **Yes** — implemented and verified
- **Partial** — subset implemented (see note)
- **Stub / Fallback** — compiles cleanly with safe runtime fallback or no-op
- **Note** — validated/ignored with diagnostic
- **No** — not implemented

---

## 1. Targets & Binary Formats

| Target | Arch / Format | W^X | Zero `libc` | Status & Verification |
| --- | --- | --- | --- | --- |
| **`linux-x86_64`** | x86-64 / ELF64 (`PT_LOAD` RX + RW) | Yes | Yes (default) | **Primary target.** Verified live across all 39 `scripts/test.sh` groups, **111** test files (`392` passed, `0` failed, `3` skipped), `suite/`, `tests/test_core_levels.sh`, `tests/test_c67.sh`, and self-hosted Stage 2 fixed point. Optional `--vulkan` links `libvulkan.so.1` dynamically. |
| **`windows-x86_64`** | x86-64 / PE32+ (`.text`/`.rdata`/`.data` + optional `.rsrc`) | Yes | Yes (`KERNEL32` + any declared `extern "<DLL>"`) | **Cross-compiled natively** (zero LLVM/MinGW). Verified structurally (`file(1)`, MZ/PE32+/W^X/IDT/ILT/IAT parser checks in `tests/win/check_pe_imports.py`), executed under Wine 12 during development, and run on real Windows in the `windows-stage2-verify` CI job (`hello`, `--protect`, `std.tensor`, dynamic-IAT and `std.time` smoke tests). |
| **`universal-x86_64`** | SUEF v1 (PE32+ outer + ELF64 overlay + SHA-256 TOC) | Yes | Yes | **Verified live** on Linux (`strata-pack`, `strata-exec`, `inspect`, `sign`/`verify-sig`, `exec`, `--icon` `.rsrc`). Windows side uses the PE32+ outer header directly. |
| **`linux-arm64`** | AArch64 / ELF64 (`EM_AARCH64=183`, 64 KB align) | Yes | Yes | **Experimental subset** — every ARM64 compile prints an `EXPERIMENTAL` warning on stderr, and anything the subset cannot lower is a **hard error with exit `2`**, never a silent no-op (see [§1.1](#11-linux-arm64-what-the-experimental-subset-refuses)). Supports functions (recursion, ≤8 params, 32 locals), control flow, scalar ops, `print`, `exit`. Verified by ELF64/W^X header checks and independent A64 simulator (**no `qemu-aarch64` in CI/sandbox**). |
| **`android-arm64`** | AArch64 / ELF64 (static Termux CLI & PIC `NativeActivity` `.so`) | Yes | Yes (NDK-free) | **Experimental.** See [ANDROID.md](ANDROID.md) & [ANDROID_VULKAN.md](ANDROID_VULKAN.md). Structurally verified on Linux host; **no Android device/`aapt2`/`spirv-val` in CI sandbox**. |
| **`esp32-c3`** | RV32IM / `0xE9` firmware image (`chip_id=5`) | N/A | Yes (bare-metal) | **Experimental.** See [ESP32.md](ESP32.md). Binary header/checksum verified; **no ESP32-C3 hardware/QEMU in CI sandbox**. |
| **macOS (`darwin-*`)** | Mach-O | — | — | **No** |
| **BSD / RISC-V / WASM** | — | — | — | **No** |

### 1.1 `linux-arm64`: what the experimental subset refuses

The AArch64 front-end is an **independent, still-incomplete second back-end** (~2.6 kLOC vs ~7.4 kLOC for
x86-64), so it is declared experimental: since `0.9.0` every ARM64 build emits

```
warning: linux-arm64 is EXPERIMENTAL: unsupported constructs are rejected, not lowered silently (see docs/COMPATIBILITY.md)
```

and the constructs below abort with `error: linux-arm64: …` + exit code `2`. The rule the compiler enforces:
**no construct may be dropped on the floor** — a construct that produces no code must produce a diagnostic.
(`0.9.0` fixed the one place that broke this rule: `?` was accepted and emitted **nothing**, so a `?`-free
twin and its `?` version produced *byte-identical* binaries.)

| Construct | `linux-arm64` behaviour |
| --- | --- |
| `expr?` (try propagation) | **Error** — *"the '?' operator is not implemented on this experimental target"* |
| `[]u8` slice element/`.len` access | **Error** — *"unsupported statement"* (exit `2`) |
| `match` alternative patterns (`\|`) | **Error** — rejected by the ARM64 statement pass |
| `table` / `struct` / `enum` / `const` / `buf` / `import` | **Error** (exit `2`) |
| unknown function call | **Error** (exit `2`) |
| functions, recursion, `if`/`loop`, scalar + `f64` math, `print`, `exit` | **Supported** (Core 0–4, validated by header/simulator checks) |

Every ARM64 refusal is also machine-readable: with `--json` the diagnostic goes to **stdout** as one
JSON object (`"code": "E9001"`, `file`/`line`/`col`, `error`, `snippet`, `hint`) and the process exits
`2` with an **empty stderr** — the `EXPERIMENTAL` warning is suppressed in machine mode too
(`v0.9.33`).

Detect it programmatically: `strata features` reports `"linux_arm64_aapcs64_experimental": true`.
Use `linux-x86_64` / `windows-x86_64` for anything production; treat `linux-arm64` output as
"structurally verified only" (`android-arm64` builds on the same encoder and carries the same caveat).


### 1.2 `windows-x86_64`: what is lowered, degraded and refused

Every PE32+ image carries four built-in KERNEL32 imports (`ExitProcess`, `GetStdHandle`, `WriteFile`,
`VirtualAlloc`) in a fixed 192-byte `.rdata` prefix; on top of that, `extern "<DLL>" fn ...` declares any
number of additional imports (any number of DLLs, grouped by DLL name) in a **dynamically generated
Import Directory**: `.rdata` is laid out by `pe_ext_layout()` before the headers are written, so
`DataDirectory[1]` (IDT) and `DataDirectory[12]` (IAT) always cover exactly the symbols the program uses.
Calls go through `call qword ptr [rip + IAT slot]` with the **Win64 ABI** (args 0–3 in `rcx`/`rdx`/`r8`/`r9`,
further args on the stack above the 32-byte shadow space, `rsp` 16-byte aligned, shadow space reserved).
Every runtime feature is classified:

| Feature | Behaviour on `windows-x86_64` |
| --- | --- |
| `print("lit")`, `print(i64)`, `print(f64)`, `print([]u8)`, `print("{expr}")` | **Lowered** to `GetStdHandle(-11)` + `WriteFile` (identical output to Linux) |
| `expect(r, "msg")`, `-g` bounds check, top-level `?` | **Lowered** — message via `WriteFile`, then `ExitProcess(101)` (never a Linux `syscall`) |
| `std.arena` / `std.tensor` allocation | **Lowered** — `__sys_shm_alloc` → `VirtualAlloc(MEM_COMMIT\|MEM_RESERVE, PAGE_READWRITE)`, free is a no-op (pages go at `ExitProcess`) |
| `std.tensor` f32 (`TensorF32`, `matmul_f32`, `layernorm_f32`, `gelu_f32`, `bf16`/`fp16`) | **Works** via the scalar fallback: `__f32_get_at`/`__f32_set_at` are baseline SSE2 (`cvtss2sd`/`cvtsd2ss`), not AVX and not a stub |
| AVX2 / AVX-512 kernels (`__f64_dot`, `__f32_gemm_avx2`, `__f32_softmax_ce`, …) | **Not reachable** — `__cpu_has_avx2_fma()`/`__cpu_has_avx512()` return `0`, so the scalar path is always taken |
| `thread_spawn` / `thread_join` | **Degraded** — `thread_spawn` returns `0` (no thread is created), `thread_join` is a no-op; kernel splits that depend on a worker (e.g. parallel GEMM) run **both** halves inline |
| `std.time` (`unix`, `monotonic_ns`, `monotonic_ms`, `sleep_ms`) | **Lowered** — `_time64` (msvcrt), `GetTickCount64` (1 ms resolution), `Sleep`. The raw builtins `__sys_time`/`__sys_monotonic_ns`/`__sys_sleep_ms` still answer `E9003` |
| `file_open`, `file_read`, `file_read_to`, `file_write`, `file_write_buf`, `file_close` | **Lowered** to `CreateFileA`/`ReadFile`/`WriteFile`/`CloseHandle` (dynamic IAT, Win64 ABI). Modes `"r"`/`"w"`/`"a"`/`"wx"` and integer modes 0–3 map to `OPEN_EXISTING`/`CREATE_ALWAYS`/`OPEN_ALWAYS` + `GENERIC_READ`/`GENERIC_WRITE`/`FILE_APPEND_DATA`; a failed open returns `-1` (as on Linux), and `file_read_to` streams in 2048-byte chunks with short-write handling |
| `std.file` (`exists`, `is_reg`, `is_dir`, `file_size`, `unlink`, `seek`, `size_of_fd`, `copy_file`, `write_text`, …) | **Works** — `GetFileAttributesA`, `DeleteFileA`, `GetFileSizeEx`, `SetFilePointerEx` via `extern`, the rest on top of the lowered builtins |
| `__sys_wx_exec` / REPL | **Returns `-1`** (no JIT pages on Windows) |
| ASLR / NX | `DllCharacteristics = 0x0160` (`NX_COMPAT | DYNAMIC_BASE | HIGH_ENTROPY_VA`) with a 12-byte `.reloc` section, so the loader can pick a random base (all code/data references were already RIP-relative) |

The rule is the same as for ARM64: a construct either gets a correct PE32+ lowering, a documented
degradation, or a **hard error** — never a Linux `syscall` byte pair (`0F 05`) smuggled into a `.exe`
(that used to happen for `print(f64)` ×5, `print([]u8)` ×3 and `expect`; `scripts/test.sh` group 10 now
pins `0F 05` count = 0 for all three).


### 1.3 Hard aborts are diagnostics, not silence (`E9001`–`E9004`, `v0.9.33`)

A construct the compiler cannot lower used to kill the process with a bare message that machine
consumers could not read — and, with `--json`, with **nothing at all on stdout** (0 bytes). Since
`v0.9.33` all four hard aborts go through the same `diag_*` path as ordinary errors: location
(`file:line:col`), one-line message, `hint`, and a complete JSON object under `--json`.

| Code | Abort | Exit | Text mode | `--json` stdout |
| --- | --- | --- | --- | --- |
| `E9001` | `linux-arm64`: construct outside the experimental subset | `2` | `error: linux-arm64: unsupported statement [E9001]` + hint | JSON object, stderr **0 B** |
| `E9002` | `esp32-c3` (RV32): undefined identifier in a bare-metal program | `2` | `error: stratac --rv32: … [E9002]` + hint | JSON object, stderr **0 B** |
| `E9003` | `windows-x86_64`: builtin bez loweringu na tym celu (`__sys_time`, `__sys_monotonic_ns`, `__sys_sleep_ms`; `file_*` i `std.time` mają już lowering) | `2` | `error: <fn> is not implemented on this target [E9003]` | `stratac --json`: JSON object, stderr **0 B**. **Known gap in the `strata build --json` wrapper:** the rejection happens at *emission* time, so the CLI forwards `stratac`'s human diagnostic on stderr (`~212 B`) and reports the generic `"code":"E1001"` — tracked in [ROADMAP.md](ROADMAP.md) |
| `E9004` | compiler table full (`lim_need`, e.g. `relocs`, `bufs`, `gvars`, `rodata`) | `1` | ``error: compiler limit: table `X` is full (N/M entries in one compilation) [E9004]`` | JSON object, stderr **0 B** |

`E9004` keeps the historical phrase ``table `X` is full`` so existing log greps keep working; the
`hint` tells you whether to raise the table in `compiler/src/00_state.core` or split the program into
`import` modules.

---

## 2. Language & Toolchain Features × Target

| Feature | `linux-x86_64` | `windows-x86_64` | `universal-x86_64` | `linux-arm64` |
| --- | --- | --- | --- | --- |
| Core 4 / Core 5 ergonomics (`for-in`, `scope`, UFCS, `?`, nominal handles) | Yes | Yes | Yes | No |
| Core 6 / Core 7 (`class`, `interface`, `soa class`, `with`/`deinit`, `@shared` auto-ARC, `weak`, `fused`) via `strata-c67` | Yes | Yes | Yes | No |
| `struct` (SROA), `enum`, `Option<T>`, `Result<T, E>` | Yes | Yes | Yes | No |
| `table` (`SoA` / `AoS`), `buf`, `std.arena` | Yes | Yes | Yes | No |
| `f64` SSE2 (0-ULP literals) | Yes | Yes | Yes | No |
| AVX2 / AVX-512 runtime-dispatched SIMD (`table`, `std.tensor`) | Yes (CPUID fallback) | Yes — scalar fallback only (baseline SSE2; the AVX/AVX-512 kernels stay Linux-only and `__cpu_has_avx2_fma` reports `0`) | Yes on Linux slice | No |
| Opt-in `--vulkan` SPIR-V 1.3 GPU compute | Yes (graceful fallback) | No | No (Linux-only flag) | No |
| `--protect` W^X XOR string obfuscation | Yes | Yes | Yes | No |
| `--icon <file.ico>` / `strata.toml icon =` (`.rsrc`) | Note (validates `.ico`, stderr note: use `.desktop`) | Yes (`RT_ICON` + `RT_GROUP_ICON`, ≤512 KB, 1–32 imgs) | Yes (outer PE32+ `.rsrc`) | Note |
| `--stack-budget` / `@no_recurse` / `STRACAP` trailer | Yes | No | Yes (Linux slice) | No |
| `--emit-seccomp` (BPF filter emission) | Yes | No | Yes (Linux slice) | No |
| `strata verify` policy (`--max-stack`, `--allow-caps`, `--require-seccomp`) | Yes | No | Yes (Linux slice) | No |
| Native W^X REPL v4 (`build/strata-repl`, full Core 0..7) & legacy JIT v3 (`--jit`) | Yes | No (falls back to `strata run`) | — | No |
| Inline `core1 fn` + `clobbers(...)` | Yes (`x86_64`) | Yes (`x86_64`, `@target(windows)`) | Per slice | No |
| `extern "<DLL>" fn ...` (PE32+ dynamic IAT) | No | Yes — any DLL (`KERNEL32`, `ws2_32`, `USER32`, `msvcrt`, ...), any number of symbols; scalar args only, up to 12 params, `-> f64` refused (`E9006`) | Windows slice | No |
| `std.time` (`unix`, `monotonic_ns`, `monotonic_ms`, `sleep_ms`) | Yes (syscalls) | Yes — `_time64`, `GetTickCount64`, `Sleep` (1 ms resolution) | Windows slice | No |
| `std.os` (`getpid`, `time`) | Yes (syscalls) | Yes — `GetCurrentProcessId`, `_time64` | Windows slice | No |
| Native `test`, `gui_test`, `with mock`, `@mutate(N)`, `--coverage` | Yes | Compile-time only on Linux host | — | No |
| `-g` ELF64 `.symtab` + DWARF v4 `.debug_line`, bounds check, `0xDD` scope poison, Error Return Trace | Yes | Partial (no ELF DWARF) | Per slice | No |
| `strata debug` (native `ptrace` + Core 6/7 `--linemap`, plus `--interp`) | Yes | No | No | No |
| `strata fuzz` | Yes | No | No | No |
| `sign` / `verify-sig` (symmetric HMAC-SHA256, RFC 4231) | Yes | Yes (file-level) | Yes | Yes (file-level) |
| Structured diagnostics (`E1001`, `E2001`–`E2006`, `E2008`, `E2009`, hints, JSON) | Yes | Compile-time (host) | Yes | Partial (`E2003`/span) |
| Adapters (`strata-lsp`, `strata-mcp`) | Yes | No (Linux host) | No | No |

---

## 3. Standard Library Matrix (All **62** `std.*` Modules)

| Module | `linux-x86_64` | `windows-x86_64` | Notes |
| --- | --- | --- | --- |
| `arena`, `list`, `flist`, `strlist`, `strbuf`, `dict` | Yes | Yes* | Zero-GC arena containers (*requires `std.arena` mmap backend) |
| `bits`, `cli`, `collections`, `compress`, `csv`, `ini`, `math`, `rand`, `re`, `sort`, `json`, `json_scan`, `toml`, `xml`, `codec`, `sha256`, `uuid`, `path`, `string`, `fmt`, `vec` | Yes | Yes | Pure compute / slice / data-format helpers (0 OS deps; `std.string` has 0 imports) |
| `audio`, `image`, `jpeg`, `png` | Yes | Yes | Pure-STRATA PCM/WAV synthesis, RGBA image buffers, Baseline/Sequential JPEG decoder & PNG encoder/decoder (zero deps) |
| `game`, `physics2d`, `particles`, `tween` | Yes | Yes | Zero-alloc 2D game loop, AABB/tile physics, particle pool & easing curves |
| `http` | Yes | Partial | Minimal HTTP request/response helpers (network transport depends on `std.net`) |
| `crypto` | Yes | Partial | Pure hashes & `const_time_eq` portable; `random_i64` OS-backed |
| `atomic` | Yes | Yes (`x86_64`) | Hardware `lock xadd` / `lock cmpxchg` / `mfence` |
| `sync`, `channel` | Yes | Partial | `futex`-backed blocking paths are Linux-specific |
| `time`, `datetime` | Yes | Rejected at compile time | `datetime` math is pure; `time`/`sleep_ms` are built on `__sys_time`/`__sys_sleep_ms`, which have **no windows-x86_64 lowering** and are a hard error there |
| `os` | Yes (`core1` syscalls) | Yes (`GetCurrentProcessId`) | Explicit `@target(linux)` / `@target(windows)` |
| `process` | Yes (`fork`/`wait`/`run`/`run_capture`) | Partial (`pid`, `run`) | `fork`/`spawn_detached`/`run_capture` are `@target(linux)` |
| `sys` | Yes (51 syscalls) | No | Linux `x86_64` raw syscalls (`@target(linux)`) |
| `file`, `fs`, `io` | Yes | Partial | Linux `openat`/`lstat`/`getdents64` helpers in `fs` |
| `ipc` | Yes (`MAP_SHARED`) | Yes (`CreateFileMappingA` design) | 64 B cache-line-padded lock-free ring buffer |
| `net` (v2) | Yes (`@target(linux)`) | No (no Winsock yet) | IPv4 TCP/UDP, `AF_UNIX`, `poll_many`, `epoll`, sockopts, `MSG_NOSIGNAL`, DNS `A`, HTTP/1.0-1.1 GET (no IPv6/TLS) |
| `log`, `dev` | Yes | Partial | Shared `*.ring` flight recorder uses Linux `mmap` |
| `gfx` | Yes | Yes | Headless XRGB8888 software framebuffer + 8×16 font + PPM |
| `wayland` | Yes (Wayland compositor) | No | Pure-STRATA `wl_shm` client (zero `libwayland`) |
| `ui`, `ui_render` | Yes (Wayland + headless) | Yes (Win32 `USER32`/`GDI32` + headless) | Headless layout/pixel tests & JSON `ui.dump()` work without display |
| `tensor`, `tensor_core`, `tensor_nn` | Yes (AVX-512 / AVX2+FMA / scalar) | Partial (scalar fallback; SIMD builtins stubbed) | `f64`/`f32`/`bf16`/`fp16`, autograd, `.stw`, Conv2D, Transformer |
| `spirv` | Yes | Yes | Pure-STRATA SPIR-V 1.3 binary emitter (zero deps) |
| `vulkan` | Yes (opt-in `--vulkan` + ICD) | No | Verified live on Intel UHD Graphics 620 / Mesa ANV; static fallback without `--vulkan` |
| `spkg` | Yes | No (uses `std.fs`/`std.sys`) | Streaming `.spkg` archive, SemVer 2.0.0, SHA-256 |

*None of the 71 `std.*` modules support experimental `linux-arm64` yet (since `import` is rejected by the ARM64 subset).*

---

## 4. `std.net` v2 Feature Status

| Capability | Status |
| --- | --- |
| IPv4 TCP (`listen`, `accept`, `accept_peer`, `accept_timeout`, `connect`, `connect_timeout`) | Yes |
| `MSG_NOSIGNAL` send (`send_nosig`), `recv`, `write_all`, `write_all_timeout`, `read_timeout` | Yes |
| `shutdown`, `get_peer`/`peer_ip`/`peer_port`, `set_nonblock`, `set_nodelay`, `set_reuseport`, `set_keepalive`, `set/get_sockopt_i32` | Yes |
| Multiplexing: `poll_fd`, `poll_many`, `epoll_create`/`add`/`mod`/`del`/`wait` | Yes |
| `AF_UNIX`: `make_sockaddr_un`, `unix_listen`, `unix_connect` | Yes |
| Thread-safe 32-slot `atomic.cas` scratch pool (socket ops) | Yes |
| UDP (`udp_socket`, `udp_bind`, `udp_sendto`, `udp_recvfrom_timeout`, `udp_recvfrom_peer`) | Yes |
| DNS `A` query/decode (compression pointers) + `/etc/resolv.conf` | Yes |
| HTTP GET client (`http_format_get`, `http_status_code`, `http_header_end`, `http_get_ip`) | Yes (minimal) |
| Pooled DNS/HTTP/`resolv.conf` buffers | No (still global) |
| `unix_connect_timeout`, `accept4`, `sendmsg`/`recvmsg`, `socketpair`, `format_ipv4` | No |
| IPv6 (`AF_INET6`/dual-stack), TLS/HTTPS, DNS `AAAA`/TCP fallback/multi-NS, HTTP chunked/redirects/POST, Winsock | No |

---

## 5. CLI Commands (`32` + `project` alias)

All commands run natively via `build/strata` with zero Python:
- **Core build/run:** `check`, `build`, `run`, `clean`, `new`, `project` (alias), `features`, `--version`
- **Quality & security:** `test`, `mutate`, `core-level`, `bench`, `verify`, `fuzz`, `debug`, `xray`, `ir`, `doc`
- **Packages:** `fetch`, `sync`, `update`, `add`, `remove`, `list`, `tree`, `cache`, `search`, `pkg`
- **Universal & integrity:** `sign`, `verify-sig`, `inspect`, `exec`
- **Interactive & observability:** `repl`, `log`, `dev`

---

## 6. Protocol & Format Stability

| Format / Contract | Version | Guaranteed Invariants |
| --- | --- | --- |
| Core 2 ABI & execution | `v1.1` (frozen) | `(rax, rdx)` fat returns, unconditional W^X, effect contracts ([CORE2_CONTRACT.md](CORE2_CONTRACT.md)) |
| CLI JSON protocol | `schema_version: "1.0"` | Unified JSON across CLI commands with stable error codes (`E1001`–`E9004`) |
| Universal binary | `SUEF v1` | PE32+ outer header with `STRATA\x01\x00` at `0x40`, SHA-256 slice table |
| Package archive / lockfile | `STRSPKG\x01` / `strata.lock` `2.0` | Deterministic packing, traversal protection, SemVer 2.0.0, optional HMAC-SHA256 index `.sig` |
| Golden Rules gate | `scripts/check_golden.sh` G1–G9 | Zero Python, zero `libc`/W^X (14 binaries incl. `strata-core-level`, `strata-c67`, `strata-repl`), `features` sync (71 modules, `0 E6010`), no `malloc`/`free`/`extern "C"` in `std/`, size ratchets, shared helpers, budgets (`stratac<=656K`, zapas >= 16K), doc link integrity |
| IDE / Agent adapters | `strata-lsp` `0.9.100` / `strata-mcp` `0.9.100` | JSON-RPC 2.0 LSP (diagnostics + hints + live `strata-core-level` `E6000`–`E6010`/`E6900`, `documentSymbol`, `hover`) and MCP `2024-11-05` (`strata_features`/`check`/`xray`/`test`, opt-in `strata_build`) |

---

## 7. Security Claims (What Features Are — and Are Not)

- **`--protect`** is W^X-safe per-string **XOR obfuscation + stack decode** (deters `strings`, **not** cryptographic protection against reverse engineering).
- **`sign` / `verify-sig`** (and index `.sig`) use symmetric **HMAC-SHA256** (RFC 4231 / RFC 2104) for trusted CI/registries sharing a secret key (**not** asymmetric Ed25519 signing for untrusted public keys).
- **`--icon`** embeds `.ico` files into Windows PE32+ `.rsrc` (`1..32` images, `<= 512 KB`); it does **not** convert PNGs or embed icons into Linux ELF64.
