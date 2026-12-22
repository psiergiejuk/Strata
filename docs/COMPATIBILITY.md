# STRATA Compatibility Matrix (`0.8.0`)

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
| **`linux-x86_64`** | x86-64 / ELF64 (`PT_LOAD` RX + RW) | Yes | Yes (default) | **Primary target.** Verified live across all 28 `scripts/test.sh` groups, 73 test files (180/180 tests), `suite/`, and self-hosted Stage 2 fixed point. Optional `--vulkan` links `libvulkan.so.1` dynamically. |
| **`windows-x86_64`** | x86-64 / PE32+ (`.text`/`.rdata`/`.data` + optional `.rsrc`) | Yes | Yes (`KERNEL32`/`USER32`/`GDI32` only) | **Cross-compiled natively** (zero LLVM/MinGW). Verified structurally (`file(1)`, MZ/PE32+/W^X/IAT/`.rsrc` parser checks). Not executed live on Windows Explorer in the Linux CI sandbox. |
| **`universal-x86_64`** | SUEF v1 (PE32+ outer + ELF64 overlay + SHA-256 TOC) | Yes | Yes | **Verified live** on Linux (`strata-pack`, `strata-exec`, `inspect`, `sign`/`verify-sig`, `exec`, `--icon` `.rsrc`). Windows side uses the PE32+ outer header directly. |
| **`linux-arm64`** | AArch64 / ELF64 (`EM_AARCH64=183`, 64 KB align) | Yes | Yes | **Experimental subset.** Supports functions (recursion, ≤8 params, 32 locals), control flow, scalar ops, `print`, `exit`. Rejects `table`/`struct`/`buf`/`import`/`enum`/`const` with exit `2`. Verified by ELF64/W^X header checks and independent A64 simulator (**no `qemu-aarch64` in CI/sandbox**). |
| **macOS (`darwin-*`)** | Mach-O | — | — | **No** |
| **BSD / RISC-V / WASM** | — | — | — | **No** |

---

## 2. Language & Toolchain Features × Target

| Feature | `linux-x86_64` | `windows-x86_64` | `universal-x86_64` | `linux-arm64` |
| --- | --- | --- | --- | --- |
| Core 4 / Core 5 ergonomics (`for-in`, `scope`, UFCS, `?`, nominal handles) | Yes | Yes | Yes | No |
| `struct` (SROA), `enum`, `Option<T>`, `Result<T, E>` | Yes | Yes | Yes | No |
| `table` (`SoA` / `AoS`), `buf`, `std.arena` | Yes | Yes | Yes | No |
| `f64` SSE2 (0-ULP literals) | Yes | Yes | Yes | No |
| AVX2 / AVX-512 runtime-dispatched SIMD (`table`, `std.tensor`) | Yes (CPUID fallback) | Partial (Win64 stubs for SIMD builtins) | Yes on Linux slice | No |
| Opt-in `--vulkan` SPIR-V 1.3 GPU compute | Yes (graceful fallback) | No | No (Linux-only flag) | No |
| `--protect` W^X XOR string obfuscation | Yes | Yes | Yes | No |
| `--icon <file.ico>` / `strata.toml icon =` (`.rsrc`) | Note (validates `.ico`, stderr note: use `.desktop`) | Yes (`RT_ICON` + `RT_GROUP_ICON`, ≤512 KB, 1–32 imgs) | Yes (outer PE32+ `.rsrc`) | Note |
| `--stack-budget` / `@no_recurse` / `STRACAP` trailer | Yes | No | Yes (Linux slice) | No |
| `--emit-seccomp` (BPF filter emission) | Yes | No | Yes (Linux slice) | No |
| `strata verify` policy (`--max-stack`, `--allow-caps`, `--require-seccomp`) | Yes | No | Yes (Linux slice) | No |
| Native W^X REPL v3 (`--repl`, `__sys_wx_exec`) | Yes | No (returns `-1`; CLI falls back) | — | No |
| Inline `core1 fn` + `clobbers(...)` | Yes (`x86_64`) | Yes (`x86_64`, `@target(windows)`) | Per slice | No |
| `extern "<DLL>" fn ...` (PE32+ IAT) | No | Yes (`KERNEL32`, `USER32`, `GDI32`, ...) | Windows slice | No |
| Native `test`, `gui_test`, `with mock`, `@mutate(N)`, `--coverage` | Yes | Compile-time only on Linux host | — | No |
| `-g` bounds check, `0xDD` scope poison, Error Return Trace | Yes | Partial | Per slice | No |
| `strata debug` (interactive debugger) | Yes | No | No | No |
| `strata fuzz` | Yes | No | No | No |
| `sign` / `verify-sig` (symmetric HMAC-SHA256, RFC 4231) | Yes | Yes (file-level) | Yes | Yes (file-level) |

---

## 3. Standard Library Matrix (All 40 `std.*` Modules)

| Module | `linux-x86_64` | `windows-x86_64` | Notes |
| --- | --- | --- | --- |
| `arena`, `list`, `flist`, `strlist`, `strbuf`, `dict` | Yes | Yes* | Zero-GC arena containers (*requires `std.arena` mmap backend) |
| `collections`, `math`, `re`, `json`, `json_scan`, `toml`, `codec`, `sha256`, `path`, `string`, `fmt` | Yes | Yes | Pure compute / slice helpers (0 OS deps; `std.string` has 0 imports) |
| `crypto` | Yes | Partial | Pure hashes & `const_time_eq` portable; `random_i64` OS-backed |
| `atomic` | Yes | Yes (`x86_64`) | Hardware `lock xadd` / `lock cmpxchg` / `mfence` |
| `sync`, `channel` | Yes | Partial | `futex`-backed blocking paths are Linux-specific |
| `time`, `datetime` | Yes | Partial | `datetime` math is pure; `time` uses OS clock/sleep |
| `os` | Yes (`core1` syscalls) | Yes (`GetCurrentProcessId`) | Explicit `@target(linux)` / `@target(windows)` |
| `process` | Yes (`fork`/`wait`/`run`/`run_capture`) | Partial (`pid`, `run`) | `fork`/`spawn_detached`/`run_capture` are `@target(linux)` |
| `sys` | Yes (51 syscalls) | No | Linux `x86_64` raw syscalls (`@target(linux)`) |
| `file`, `fs`, `io` | Yes | Partial | Linux `openat`/`lstat`/`getdents64` helpers in `fs` |
| `ipc` | Yes (`MAP_SHARED`) | Yes (`CreateFileMappingA` design) | 64 B cache-line-padded lock-free ring buffer |
| `net` (v2) | Yes (`@target(linux)`) | No (no Winsock yet) | IPv4 TCP/UDP, `AF_UNIX`, `poll_many`, `epoll`, sockopts, `MSG_NOSIGNAL`, DNS `A`, HTTP/1.0-1.1 GET (no IPv6/TLS) |
| `log`, `dev` | Yes | Partial | Shared `*.ring` flight recorder uses Linux `mmap` |
| `gfx` | Yes | Yes | Headless XRGB8888 software framebuffer + 8×16 font + PPM |
| `wayland` | Yes (Wayland compositor) | No | Pure-STRATA `wl_shm` client (zero `libwayland`) |
| `ui` | Yes (Wayland + headless) | Yes (Win32 `USER32`/`GDI32` + headless) | Headless layout/pixel tests & JSON `ui.dump()` work without display |
| `tensor` | Yes (AVX-512 / AVX2+FMA / scalar) | Partial (scalar fallback; SIMD builtins stubbed) | `f64`/`f32`/`bf16`/`fp16`, autograd, `.stw`, Conv2D, Transformer |
| `spirv` | Yes | Yes | Pure-STRATA SPIR-V 1.3 binary emitter (zero deps) |
| `vulkan` | Yes (opt-in `--vulkan` + ICD) | No | Verified live on Intel UHD Graphics 620 / Mesa ANV; static fallback without `--vulkan` |
| `spkg` | Yes | No (uses `std.fs`/`std.sys`) | Streaming `.spkg` archive, SemVer 2.0.0, SHA-256 |

*None of the 40 `std.*` modules support experimental `linux-arm64` yet (since `import` is rejected by the ARM64 subset).*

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

## 5. CLI Commands (`31` + `project` alias)

All commands run natively via `build/strata` with zero Python:
- **Core build/run:** `check`, `build`, `run`, `clean`, `new`, `project` (alias), `features`, `--version`
- **Quality & security:** `test`, `mutate`, `bench`, `verify`, `fuzz`, `debug`, `xray`, `ir`, `doc`
- **Packages:** `fetch`, `sync`, `update`, `add`, `remove`, `list`, `tree`, `cache`, `search`, `pkg`
- **Universal & integrity:** `sign`, `verify-sig`, `inspect`, `exec`
- **Interactive & observability:** `repl`, `log`, `dev`

---

## 6. Protocol & Format Stability

| Format / Contract | Version | Guaranteed Invariants |
| --- | --- | --- |
| Core 2 ABI & execution | `v1.1` (frozen) | `(rax, rdx)` fat returns, unconditional W^X, effect contracts ([CORE2_CONTRACT.md](CORE2_CONTRACT.md)) |
| CLI JSON protocol | `schema_version: "1.0"` | Unified JSON across CLI commands with stable error codes (`E1001`–`E4001`) |
| Universal binary | `SUEF v1` | PE32+ outer header with `STRATA\x01\x00` at `0x40`, SHA-256 slice table |
| Package archive / lockfile | `STRSPKG\x01` / `strata.lock` `2.0` | Deterministic packing, traversal protection, SemVer 2.0.0, optional HMAC-SHA256 index `.sig` |
| Golden Rules gate | `scripts/check_golden.sh` G1–G8 | Zero Python, zero `libc`/W^X, `features` sync, no `malloc`/`free`/`extern "C"` in `std/`, size ratchets, shared helpers, doc link integrity |

---

## 7. Security Claims (What Features Are — and Are Not)

- **`--protect`** is W^X-safe per-string **XOR obfuscation + stack decode** (deters `strings`, **not** cryptographic protection against reverse engineering).
- **`sign` / `verify-sig`** (and index `.sig`) use symmetric **HMAC-SHA256** (RFC 4231 / RFC 2104) for trusted CI/registries sharing a secret key (**not** asymmetric Ed25519 signing for untrusted public keys).
- **`--icon`** embeds `.ico` files into Windows PE32+ `.rsrc` (`1..32` images, `<= 512 KB`); it does **not** convert PNGs or embed icons into Linux ELF64.
