# STRATA Standard Library Reference (72 Modules)

Complete reference for all **72** `std.*` modules (`72/72` pass `strata core-level --check-imports` with zero `E6010` / `E6900`). Every module is opt-in and **tree-shaken to 0 bytes** when unused. Zero `extern "C"`, zero `malloc()`, zero `free()` (enforced by Golden Rule G4).

Import syntax: `import std.<name>` — called via `<name>.<fn>(...)`.

---

## Quick Index

| Category | Modules |
| --- | --- |
| **Memory & Containers** | `arena`, `mem`, `list`, `flist`, `strlist`, `strbuf`, `dict`, `collections`, `sort` |
| **Text, Parsing & Codecs** | `string`, `fmt`, `re`, `codec`, `json`, `json_scan`, `toml`, `ini`, `csv`, `xml`, `cli`, `compress` |
| **System, Files, Process & Time** | `sys`, `os`, `env`, `file`, `fs`, `io`, `path`, `process`, `time`, `datetime` |
| **Concurrency & IPC** | `atomic`, `sync`, `channel`, `ipc` |
| **Networking** | `net` (v2), `http` |
| **Crypto, Integrity & Packages** | `crypto`, `sha256`, `spkg`, `uuid`, `rand`, `bits` |
| **Graphics, Media, GUI & Compute** | `gfx`, `wayland`, `window`, `ui`, `text_input`, `image`, `png`, `audio`, `tensor`, `spirv`, `vulkan`, `cuda`, `xla` |
| **2D Games, Math & Geometry** | `game`, `physics2d`, `particles`, `tween`, `vec`, `math` |
| **Observability** | `log`, `dev` |
| **Core 8 Blocks** | `blocks` |

*(`const` values **are** readable across modules since `v0.9.3` — `net.POLLIN`, `wayland.KEY_ESC` and
`blocks.MODE_SLUG` are ordinary expressions; before that they needed a duplicated literal, which is
why this note used to say otherwise.)*

---

## 1. Memory & Containers

### `std.mem` (`264` L) — byte primitives (`@no_alloc`, zero-import)
- **Why it exists:** `std.arena` has `rd8/wr8`, `std.string` has text semantics; nothing in between.
  This is the module that removes hand-rolled `_slen`/`_copy`/`_join`/`_rd32` duplicates.
- **Copy / compare:** `copy_into(dst, cap, src) -> n`, `cstr_copy_into(dst, cap, src) -> n` (`-1` when
  `cap` cannot hold the text **and** the NUL), `zero(dst, cap) -> n`, `eq(a, b) -> 0|1`,
  `cmp(a, b) -> -1|0|1`, `cstr_len(s) -> n`.
- **Raw byte primitives (pointer + length, no slices):** `eq_bytes(a, b, n) -> 0|1`,
  `copy_bytes(dst, src, n) -> n`, `move_bytes(dst, src, n) -> n`, `fill_bytes(dst, v, n) -> n`,
  `find_byte(p, n, ch) -> idx|-1`, `copy_slice(dst: []u8, src: []u8) -> n`,
  `fill_slice(dst: []u8, v) -> n`.
- **Little-endian:** `rd16_le(s)`, `rd32_le(s)`, `rd64_le(s)`, `wr16_le(dst, cap, v)`,
  `wr32_le(dst, cap, v)`, `wr64_le(dst, cap, v)` — the writers return `2/4/8` or `-1` when `cap`
  is too small; the readers return `0` when the slice is too short.
- **Slice variants (since `v0.9.9`):** `copy(dst: []u8, src: []u8)`, `fill(dst: []u8, v)`,
  `zero_slice(dst: []u8)`, `cstr_copy_to(dst: []u8, src: []u8)` — these use ordinary slice writes
  (`dst[i] = v`), which work now that a `[]u8` parameter is writable.
- **Signature shape:** the `(dst: i64, cap: i64)` writers stay for raw pointers (`sys.slice_ptr`,
  `arena.alloc`) and for callers that only have an address. Prefer the slice variants when you have
  a `buf` or a slice.


### `std.arena` (`227` L) — Deterministic Bump Arena
- **Type:** `type Arena = i64`
- **Functions:**
  - `[@must_close] new(capacity: i64) -> Arena`
  - `is_valid(a: Arena) -> i64`
  - `destroy(a: Arena) -> i64`
  - `cap(a: Arena) -> i64`, `used(a: Arena) -> i64`, `remaining(a: Arena) -> i64`
  - `mark(a: Arena) -> i64`, `reset_to(a: Arena, saved_mark: i64) -> i64`, `reset(a: Arena) -> i64`
  - `grow(a: Arena, new_capacity: i64) -> Arena` — new mapping + copy of the live payload + `destroy` of the old one; returns the **new** handle (old pointers die). Explicit: cost O(used), no hidden realloc.
  - `alloc(a: Arena, size: i64) -> i64`, `alloc_zeroed(a: Arena, size: i64) -> i64`, `alloc_local(a: Arena, size: i64) -> i64` (Core 6 non-atomic fast bump, zero `mfence`)
  - `wr64(ptr: i64, idx: i64, val: i64) -> i64`, `rd64(ptr: i64, idx: i64) -> i64`
  - `rd8(addr: i64) -> i64`, `wr8(addr: i64, val: i64) -> i64`

> **Container memory model (`0.9.0`).** `list`, `flist`, `strlist`, `strbuf` and `dict` are arena-backed and
> **single-owner**: since round 8 their element accesses use plain 8-byte loads/stores (`arena.ld64`/`arena.st64`)
> instead of the fence-carrying `arena.rd64`/`arena.wr64`, because the compiler already rejects handing an
> unsynchronised `Arena` handle to `thread_spawn` (*"cannot pass unsynchronized Arena handle to thread_spawn"*).
> Measured on 200 k elements: `list.push` 135 → 20 ns, `strbuf.push_byte` 100 → 15 ns, `dict.put` 900 → 365 ns,
> `list.get` 74 → 33 ns. Do **not** share one container between threads; hand data over through `std.sync` /
> `std.channel`, or keep the explicit `arena.rd64`/`arena.wr64` helpers (still public) for hand-written shared state.

### `std.list` (`265` L) — Contiguous `i64` List
- **Type:** `type List = i64` (iterable via `for x in list(l)`)
- **Functions:** `make(a: arena.Arena, max_items: i64) -> List`, `count(l: List) -> i64`, `max_len(l: List) -> i64`, `empty(l: List) -> i64`, `push(l: List, val: i64) -> i64`, `pop(l: List, fallback: i64) -> i64`, `get(l: List, idx: i64, fallback: i64) -> i64`, `set(l: List, idx: i64, val: i64) -> i64`, `clear(l: List) -> i64`, `find(l: List, val: i64) -> i64`, `has_val(l: List, val: i64) -> i64`, `total(l: List) -> i64`, `remove_at(l: List, idx: i64) -> i64`, `swap_remove(l: List, idx: i64) -> i64`, `insert_at(l: List, idx: i64, val: i64) -> i64`, `reverse(l: List) -> i64`, `sort(l: List) -> i64`.

### `std.flist` (`122` L) — Contiguous `f64` List
- **Type:** `type FList = i64` (iterable via `for fx in flist(l)`)
- **Functions:** `make(a: arena.Arena, max_items: i64) -> FList`, `count(l: FList) -> i64`, `max_len(l: FList) -> i64`, `empty(l: FList) -> i64`, `push(l: FList, val: f64) -> i64`, `pop(l: FList, fallback: f64) -> f64`, `get(l: FList, idx: i64, fallback: f64) -> f64`, `set(l: FList, idx: i64, val: f64) -> i64`, `clear(l: FList) -> i64`, `reverse(l: FList) -> i64`, `sum(l: FList) -> f64`.

### `std.strlist` (`163` L) — Arena-Backed String List
- **Type:** `type StrList = i64` (iterable via `for s in strlist(l)`)
- **Functions:** `make(a: arena.Arena, max_items: i64, data_cap: i64) -> StrList`, `count(l: StrList) -> i64`, `max_len(l: StrList) -> i64`, `empty(l: StrList) -> i64`, `used_bytes(l: StrList) -> i64`, `push(l: StrList, s: []u8) -> i64`, `get_ptr(l: StrList, idx: i64) -> i64`, `get_len(l: StrList, idx: i64) -> i64`, `get(l: StrList, idx: i64) -> []u8`, `get_eq(l: StrList, idx: i64, s: []u8) -> i64`, `copy_out(l: StrList, idx: i64, dst: i64, cap: i64) -> i64`, `write_fd(l: StrList, idx: i64, fd: i64) -> i64`, `find(l: StrList, s: []u8) -> i64`, `contains(l: StrList, s: []u8) -> i64`, `clear(l: StrList) -> i64`.

### `std.strbuf` (`188` L) — Grow-Checked String Builder
- **Type:** `type StrBuf = i64`
- **Functions:** `from_arena(a: arena.Arena, cap: i64) -> StrBuf`, `from_buf(hdr: i64, dst_ptr: i64, cap: i64) -> StrBuf`, `ptr(sb: StrBuf) -> i64`, `len(sb: StrBuf) -> i64`, `cap(sb: StrBuf) -> i64`, `overflow(sb: StrBuf) -> i64`, `clear(sb: StrBuf) -> i64`, `push_byte(sb: StrBuf, b: i64) -> i64`, `push_str(sb: StrBuf, s: []u8) -> i64`, `push_cstr(sb: StrBuf, src_ptr: i64) -> i64`, `push_i64(sb: StrBuf, val: i64) -> i64`, `push_hex(sb: StrBuf, val: i64) -> i64`, `push_line(sb: StrBuf, s: []u8) -> i64`, `slice(sb: StrBuf) -> []u8`, `cstr(sb: StrBuf) -> i64`, `eq_str(sb: StrBuf, s: []u8) -> i64`, `write_fd(sb: StrBuf, fd: i64) -> i64`.

### `std.dict` (`326` L) — Open-Addressing `i64 -> i64` Hash Map
- **Type:** `type Dict = i64` (auto-rehash; iterable via `for k, v in dict(d)`)
- **Functions:** `init(a: arena.Arena, min_cap: i64) -> Dict`, `rehash(d: Dict) -> i64`, `entries(d: Dict) -> i64`, `buckets(d: Dict) -> i64`, `put(d: Dict, key: i64, val: i64) -> i64`, `fetch(d: Dict, key: i64, fallback: i64) -> i64`, `contains_key(d: Dict, key: i64) -> i64`, `remove(d: Dict, key: i64) -> i64`, `wipe(d: Dict) -> i64`, `next_slot(d: Dict, prev: i64) -> i64`, `slot_key(d: Dict, slot: i64) -> i64`, `slot_val(d: Dict, slot: i64) -> i64`.

### `std.collections` (`82` L) — Pure Hashing, Ring & Bitset Helpers
- All `@pure @no_alloc`: `hash_bytes(data: []u8) -> i64`, `next_pow2(n: i64) -> i64`, `ring_next(idx: i64, cap: i64) -> i64`, `ring_prev(idx: i64, cap: i64) -> i64`, `bitset_test(bits: i64, pos: i64) -> i64`, `bitset_set(bits: i64, pos: i64) -> i64`, `bitset_clear(bits: i64, pos: i64) -> i64`, `popcount64(x: i64) -> i64`.

---

## 2. Text, Formatting, Parsing & Codecs

### `std.string` (`781` L) — Zero-Import String & Cursor Operations
- Character checks/case: `is_digit(c: i64) -> i64`, `is_alpha(c: i64) -> i64`, `is_space(c: i64) -> i64`, `to_upper_byte(c: i64) -> i64`, `to_lower_byte(c: i64) -> i64`.
- Comparison/search: `eq(a: []u8, b: []u8) -> i64`, `eq_ignore_case(a: []u8, b: []u8) -> i64`, `starts_with(s: []u8, prefix: []u8) -> i64`, `ends_with(s: []u8, suffix: []u8) -> i64`, `contains(haystack: []u8, needle: []u8) -> i64`, `index_of_byte(s: []u8, target: i64) -> i64`, `last_index_of_byte(s: []u8, target: i64) -> i64`, `index_of(haystack: []u8, needle: []u8) -> i64`, `last_index_of(haystack: []u8, needle: []u8) -> i64`, `count_byte(s: []u8, target: i64) -> i64`.
- Slicing/splitting/parsing: `parse_i64(s: []u8) -> i64`, `trim(s: []u8) -> []u8`, `trim_left(s: []u8) -> []u8`, `trim_right(s: []u8) -> []u8`, `strip_prefix(s: []u8, prefix: []u8) -> []u8`, `strip_suffix(s: []u8, suffix: []u8) -> []u8`, `count_parts(s: []u8, delim: i64) -> i64`, `split_nth(s: []u8, delim: i64, n: i64) -> []u8`, `path_basename(p: []u8) -> []u8`, `path_dirname(p: []u8) -> []u8`.
- `O(n)` zero-copy cursors: `next_line_end(s: []u8, start: i64) -> i64`, `next_line(s: []u8, start: i64) -> []u8`, `next_split_end(s: []u8, delim: i64, start: i64) -> i64`, `next_split(s: []u8, delim: i64, start: i64) -> []u8`.
- Buffer transforms: `to_lower_into(dst: i64, cap: i64, s: []u8) -> i64`, `to_upper_into(dst: i64, cap: i64, s: []u8) -> i64`, `replace_into(dst: i64, cap: i64, s: []u8, from: []u8, to: []u8) -> i64`.
- Slice-native / raw-byte variants (pointer + length, zero allocations, added `v0.9.21`–`v0.9.22`):
  `parse_i64_bytes(ptr: i64, length: i64, ok_ptr: i64) -> i64`,
  `parse_f64_bytes(ptr: i64, length: i64, ok_ptr: i64) -> f64`,
  `ends_with_ci(s: []u8, suffix: []u8) -> i64`, `eq_bytes(ptr: i64, length: i64, s: []u8) -> i64`,
  `contains_bytes(ptr: i64, length: i64, needle: []u8) -> i64`,
  `find_byte(ptr: i64, length: i64, target: i64) -> idx|-1`, `trim_bytes(ptr: i64, length: i64) -> i64`,
  `to_upper_slice(s: []u8) -> i64`, `to_lower_slice(s: []u8) -> i64`,
  `copy_slice(dst: []u8, src: []u8) -> i64`.

### `std.fmt` (`294` L) — Low-Level Formatting & C-String Helpers
- `put_byte(dst, cap, pos, b) -> i64`, `put_str(dst, cap, pos, s: []u8) -> i64`, `put_cstr(dst, cap, pos, src_ptr) -> i64`, `put_i64(dst, cap, pos, val) -> i64`, `put_hex(dst, cap, pos, val) -> i64`, `put_size(dst, cap, pos, bytes) -> i64`, `join_path(dst, cap, dir_ptr, dir_len, name_ptr, name_len) -> i64`, `parse_i64_cstr(ptr, max_len) -> i64`, `finish_cstr(dst, cap, pos) -> i64`, `cstr_len(ptr, max_len) -> i64`, `cstr_eq(a, b, max_len) -> i64`, `cstr_eq_str(ptr, s: []u8) -> i64`, `read_env(name: []u8, dst, cap) -> i64`.

### `std.re` (`1,407` L) — `@no_alloc` Regex Engine
- Supports literals, `.`, `^`, `$`, `*`, `+`, `?`, `\d`, `\w`, `\s`, escapes (`\(`, `\)`, `\.`, `\\`).
- `match(pat: []u8, text: []u8) -> i64`, `search(pat: []u8, text: []u8) -> i64`.

### `std.codec` (`262` L) — Endianness, Hex, Base64 & UTF-8
- Endian reads/writes: `rd_u16_le`, `rd_u16_be`, `rd_u32_le`, `rd_u32_be`, `rd_u64_le`, `rd_u64_be`, `wr_u16_le`, `wr_u16_be`, `wr_u32_le`, `wr_u32_be`, `wr_u64_le`, `wr_u64_be`.
- Encoders/validators: `hex_encode(src_ptr, src_len, dst_ptr) -> i64`, `hex_decode(src_ptr, src_len, dst_ptr) -> i64`, `b64_encode(src_ptr, src_len, dst_ptr) -> i64`, `b64_decode(src_ptr, src_len, dst_ptr) -> i64`, `utf8_is_valid(ptr, n) -> i64`.

### `std.json` (`166` L) — Lightweight Slice JSON Reader
- `has_key(doc: []u8, key: []u8) -> i64`, `get_int(doc: []u8, key: []u8) -> i64`, `get_str(doc: []u8, key: []u8) -> []u8`, `needs_escape(ch: i64) -> i64`, `escape_code(ch: i64) -> i64`.

### `std.json_scan` (`97` L) — Pointer-Based JSON Scanner
- `find_key(base, blen, key: []u8, start_pos) -> i64`, `extract_int(base, blen, key: []u8, start_pos) -> i64`, `extract_bool(base, blen, key: []u8, start_pos) -> i64`, `str_val_start(base, blen, key: []u8, start_pos) -> i64`, `str_val_end(base, blen, val_start) -> i64`. (`find_key` strictly requires `:` after optional whitespace.)

### `std.toml` (`94` L) — Minimal TOML Line Scanner
- `trim_left(base, a, b) -> i64`, `trim_right(base, a, b) -> i64`, `match_lit(base, pos, limit, lit: []u8) -> i64`, `match_key(base, a, b, key: []u8) -> i64`, `quoted_end(base, start, limit) -> i64`, `find_quoted_val(base, a, b, key: []u8) -> i64`, `read_file_ptr(path_ptr, dst_ptr, max_len) -> i64`.

---

## 3. System, Files, Process & Time

### `std.sys` (`727` L, `@target(linux)` + `@target(windows)`) — Linux `x86_64` Syscalls & Windows `KERNEL32.dll` Core I/O
- Helper: `slice_ptr(s: []u8) -> i64`.
- I/O & files: `read` (0), `write` (1), `open` (2), `close` (3), `lseek` (8), `access` (21), `pipe` (22), `dup2` (33), `mkdir` (83), `unlink` (87), `chmod` (90), `lstat` (6), `getcwd` (79), `rename` (82), `rmdir` (84), `getdents64` (217), `ftruncate` (77), `readlink` (89), `statfs` (137), `fcntl` (72).
- Memory & exec: `mmap` (9), `munmap` (11), `mremap` (25) — resize/move a mapping without copying, `copy_file_range` (326) — kernel-side file copy, `memfd_create` (319), `execveat` (322), `execve` (59), `fork` (57), `wait4` (61), `getpid` (39), `kill` (62), `setpgid` (109), `setsid` (112), `prctl` (157), `nanosleep` (35), `futex` (202).
- Sockets & multiplexing: `socket` (41), `connect` (42), `accept` (43), `sendto` (44), `recvfrom` (45), `shutdown` (48), `bind` (49), `listen` (50), `getsockname` (51), `getpeername` (52), `setsockopt` (54), `getsockopt` (55), `poll` (7), `epoll_wait` (232), `epoll_ctl` (233), `epoll_create1` (291).

### `std.os` (`31` L, `@target(linux|windows)`)
- `getpid() -> i64`, `time() -> i64`, `envp() -> i64` (Windows uses `extern "KERNEL32.dll" fn GetCurrentProcessId()`).

### `std.env` (`65` L, `@target(linux|windows)`) — Cross-Platform Process Environment
- `envp_ptr() -> i64`, `get_raw(key: []u8) -> (i64, i64)`, `get(key: []u8) -> []u8`. Linux reads kernel `envp` directly (no `/proc/self/environ`, safe under `--protect` and `--emit-seccomp`); Windows uses `KERNEL32.dll!GetEnvironmentVariableA`.

### `std.file` (`287` L) — Slice-Path File Utilities
- `exists(p: []u8) -> i64`, `is_dir(p: []u8) -> i64`, `is_reg(p: []u8) -> i64`, `file_size(p: []u8) -> i64`, `stat_mtime(p: []u8) -> i64`, `mkdir_p(p: []u8, mode: i64) -> i64`, `unlink(p: []u8) -> i64`, `can_read(p: []u8) -> i64`, `write_text(p: []u8, data: []u8) -> i64`, `append_text(p: []u8, data: []u8) -> i64`, `write_exec(p: []u8, data: []u8) -> i64`, `copy_file(src_path: []u8, dst_path: []u8) -> i64`, `read_cstr(path_ptr: i64, dst: i64, cap: i64) -> i64`, `read_all(path: []u8, dst: i64, cap: i64) -> i64`.
- `copy_fast(src: []u8, dst: []u8) -> i64` — `copy_file_range` in 1 MiB chunks, falling back to `copy_file` on `EOPNOTSUPP`/`ENOSYS`/`EXDEV`/`EINVAL`; data never enters user space on the fast path.

### `std.fs` (`411` L, `@target(linux|windows)`) — Cross-Platform Filesystem & Directory Helpers
- `rd_u8(addr)`, `rd_u16(addr)`, `rd_u32(addr)`, `stat_mode(path_ptr)`, `exists(path_ptr)`, `is_dir(path_ptr)`, `is_reg(path_ptr)`, `is_symlink(path_ptr)`, `file_size(path_ptr)`, `stat_mtime(path_ptr)`, `mkdir_p(path_ptr, mode)`, `rm_rf(path_ptr)`, `list_dir(path_ptr, dst, cap)`. Linux uses `lstat`/`getdents64`; Windows uses `KERNEL32.dll` (`GetFileAttributesExA`, `FindFirstFileA`/`FindNextFileA`, `CreateDirectoryA`, `RemoveDirectoryA`, `DeleteFileA`).

### `std.io` (`169` L) — Buffered Reader & Writer
- `writer_init(ctx_ptr, fd, buf_ptr, cap) -> i64`, `writer_flush(ctx_ptr) -> i64`, `write_byte(ctx_ptr, b) -> i64`, `write_mem(ctx_ptr, src_ptr, n) -> i64`, `write_str(ctx_ptr, s: []u8) -> i64`, `write_i64(ctx_ptr, val) -> i64`.
- `reader_init(ctx_ptr, fd, buf_ptr, cap) -> i64`, `read_byte(ctx_ptr) -> i64`, `read_line(ctx_ptr, dst_ptr, dst_cap) -> i64`.

### `std.path` (`131` L) — Pure Path Helpers
- `is_abs(p: []u8) -> i64`, `basename(p: []u8) -> []u8`, `dirname(p: []u8) -> []u8`, `ext(p: []u8) -> []u8`, `has_ext(p: []u8, e: []u8) -> i64`.

### `std.process` (`431` L, `@target(linux|windows)`)
- Cross-target: `pid() -> i64`, `ppid()`, `uid()`, `euid()`, `gid()`, `run(cmd: []u8) -> i64`, `run_capture(cmd: []u8, dst: i64, cap: i64) -> i64`, `spawn_detached(cmd: []u8) -> i64`, `wait(pid: i64) -> i64`, `kill(pid: i64) -> i64` (Linux: `fork`/`execve`/`pipe`/`wait4`; Windows: `CreateProcessA` + `CreatePipe` + `ReadFile` + `WaitForSingleObject`).
- Linux-only: `fork() -> i64`.

### `std.time` (`54` L)
- `unix() -> i64`, `monotonic_ns() -> i64`, `monotonic_ms() -> i64`, `sleep_ms(ms: i64) -> i64`.

### `std.datetime` (`189` L) — Pure UTC Calendar Conversion
- `is_leap_year(y)`, `days_in_month(y, m)`, `year(ts)`, `month(ts)`, `day(ts)`, `hour(ts)`, `minute(ts)`, `second(ts)`, `weekday(ts)`, `to_unix(y, m, d, hh, mm, ss)`.

---

## 4. Concurrency & IPC

### `std.atomic` (`39` L) — Hardware Atomics (`x86_64`)
- `core1 slice_ptr(s: []u8) -> i64`, `add(ptr, delta) -> i64`, `cas(ptr, expected, desired) -> i64`, `load(ptr) -> i64`, `store(ptr, value) -> i64`, `fence() -> i64`.

### `std.sync` (`293` L) — Futex-Backed Sync Primitives
- **Mutex:** `mutex_init(addr)`, `mutex_try_lock(addr)`, `mutex_lock(addr)`, `mutex_unlock(addr)`.
- **Once:** `once_init(addr)`, `once_is_done(addr)`, `once_begin(addr)`, `once_done(addr)`.
- **WaitGroup:** `wg_init(addr)`, `wg_add(addr, delta)`, `wg_done(addr)`, `wg_wait(addr)`.
- **RwLock:** `rw_init(addr)`, `rw_try_read_lock(addr)`, `rw_read_lock(addr)`, `rw_read_unlock(addr)`, `rw_try_write_lock(addr)`, `rw_write_lock(addr)`, `rw_write_unlock(addr)`.
- **Semaphore:** `sem_init(addr, count)`, `sem_try_acquire(addr)`, `sem_acquire(addr)`, `sem_release(addr)`.
- **Condvar:** `cond_init(addr)`, `cond_wait(cond_addr, mtx_addr)`, `cond_signal(cond_addr)`, `cond_broadcast(cond_addr)`.
- **Barrier:** `barrier_init(addr, parties)`, `barrier_wait(addr)`.

### `std.channel` (`138` L) — Bounded MPMC Ring Channel
- `chan_init(hdr_ptr, slots_ptr, cap_pow2)`, `chan_try_send(hdr_ptr, val)`, `chan_send(hdr_ptr, val)`, `chan_try_recv(hdr_ptr, out_ptr)`, `chan_recv(hdr_ptr, out_ptr)`, `chan_close(hdr_ptr)`, `chan_is_closed(hdr_ptr)`, `chan_len(hdr_ptr)`.

### `std.ipc` (`233` L) — Shared-Memory Lock-Free Ring Buffer
- 64 B cache-line padded (`MAP_SHARED` / `CreateFileMappingA`).
- `create(capacity) -> i64`, `destroy(ring)`, `is_valid(ring)`, `capacity(ring)`, `len(ring)`, `is_empty(ring)`, `is_full(ring)`, `try_push(ring, val)`, `push(ring, val)`, `pop_timeout(ring, max_ms, fallback)`, `pop(ring)`, `close(ring)`, `is_closed(ring)`.

---

## 5. Networking

### `std.net` v2 (`938` L, `@target(linux)`)
Zero-libc networking with a **32-slot lock-free `atomic.cas` scratch pool** for socket ops (no lock held across blocking syscalls).

- **Constants (44 defined internally — pass integer literals from external modules until cross-module `const` access lands):**
  - Families/types: `AF_UNIX=1`, `AF_INET=2`, `AF_INET6=10`, `SOCK_STREAM=1`, `SOCK_DGRAM=2`, `SOCK_NONBLOCK=2048`, `SOCK_CLOEXEC=524288`.
  - Options/shutdown/msg: `SOL_SOCKET=1`, `IPPROTO_TCP=6`, `TCP_NODELAY=1`, `SO_REUSEADDR=2`, `SO_ERROR=4`, `SO_SNDBUF=7`, `SO_RCVBUF=8`, `SO_KEEPALIVE=9`, `SO_REUSEPORT=15`, `SHUT_RD=0`, `SHUT_WR=1`, `SHUT_RDWR=2`, `MSG_DONTWAIT=64`, `MSG_NOSIGNAL=16384`.
  - Poll/epoll/fcntl/errno: `POLLIN=1`, `POLLOUT=4`, `POLLERR=8`, `POLLHUP=16`, `POLLNVAL=32`, `EPOLLIN=1`, `EPOLLOUT=4`, `EPOLLERR=8`, `EPOLLHUP=16`, `EPOLLET=2147483648`, `EPOLL_CLOEXEC=524288`, `EPOLL_CTL_ADD=1`, `EPOLL_CTL_DEL=2`, `EPOLL_CTL_MOD=3`, `F_GETFL=3`, `F_SETFL=4`, `O_NONBLOCK=2048`, `EAGAIN=-11`, `EPIPE=-32`, `ENOTSOCK=-88`, `ECONNRESET=-104`, `ETIMEDOUT=-110`, `EINPROGRESS=-115`.
- **Addressing:** `ipv4(a, b, c, d) -> i64`, `parse_ipv4(ip: []u8) -> i64`, `make_sockaddr_in(dst_ptr, ipv4_nbo, port) -> i64`, `make_sockaddr_un(dst_ptr, path: []u8) -> i64`.
- **Options, shutdown & peer address:** `set_sockopt_i32(fd, level, optname, val)`, `get_sockopt_i32(fd, level, optname)`, `set_nonblock(fd, enable)`, `set_nodelay(fd, enable)`, `set_reuseport(fd, enable)`, `set_keepalive(fd, enable)`, `shutdown(fd, how)`, `sock_port(fd)`, `get_peer(fd, out_ip_ptr, out_port_ptr)`, `peer_ip(fd)`, `peer_port(fd)`.
- **Multiplexing (`poll` & `epoll`):** `pack_pollfd(base_ptr, idx, fd, events)`, `pollfd_revents(base_ptr, idx)`, `poll_many(fds_ptr, nfds, timeout_ms)`, `poll_fd(fd, events, timeout_ms)`, `poll_read(fd, timeout_ms)`, `poll_write(fd, timeout_ms)`, `epoll_create()`, `epoll_add(epfd, fd, events, tag)`, `epoll_mod(epfd, fd, events, tag)`, `epoll_del(epfd, fd)`, `epoll_wait(epfd, ev_buf_ptr, maxevents, timeout_ms)`, `epoll_ev_flags(ev_buf_ptr, idx)`, `epoll_ev_data(ev_buf_ptr, idx)`.
- **TCP & safe I/O:** `tcp_listen_ex(ipv4_nbo, port, backlog)`, `tcp_listen(port)`, `accept(server_fd)`, `accept_peer(server_fd, out_ip_ptr, out_port_ptr)`, `accept_timeout(server_fd, timeout_ms)`, `accept_timeout_peer(server_fd, timeout_ms, out_ip_ptr, out_port_ptr)`, `tcp_connect(ipv4_nbo, port)`, `tcp_connect_timeout(ipv4_nbo, port, timeout_ms)`, `send_nosig(fd, ptr, n, flags)` (falls back to `sys.write` on `ENOTSOCK`), `recv(fd, ptr, max_len, flags)`, `read_timeout(fd, buf_ptr, max_len, timeout_ms)`, `write_all(fd, ptr, n)`, `write_all_timeout(fd, ptr, n, timeout_ms)`, `write_str(fd, data: []u8)`, `close(fd)`.
- **`AF_UNIX`:** `unix_listen(path: []u8, backlog)`, `unix_connect(path: []u8)`.
- **UDP:** `udp_socket()`, `udp_bind(ipv4_nbo, port)`, `udp_sendto(fd, buf_ptr, n, ipv4_nbo, port)`, `udp_recvfrom_timeout(fd, buf_ptr, max_len, timeout_ms)`, `udp_recvfrom_peer(fd, buf_ptr, max_len, timeout_ms, out_ip_ptr, out_port_ptr)`.
- **DNS `A` & HTTP GET (global scratch buffers, not yet pooled):** `dns_encode_query(buf_ptr, max_len, txid, host: []u8)`, `dns_decode_a(pkt_ptr, pkt_len, expect_txid)`, `dns_parse_resolv_conf(data: []u8)`, `dns_resolve_server(host, server_ip_nbo, server_port, timeout_ms)`, `dns_resolve(host, timeout_ms)`, `http_format_get(dst_ptr, max_len, host, path)`, `http_status_code(resp: []u8)`, `http_header_end(resp: []u8)`, `http_get_ip(ipv4_nbo, port, host, path, dst_ptr, max_len, timeout_ms)`.

---

## 6. Crypto, Integrity & Packages

### `std.crypto` (`751` L) — Constant-Time Utils, FIPS 180-4 SHA-512 & RFC 8032 Ed25519
- `const_time_eq(a: []u8, b: []u8)`, `fnv1a_64(data: []u8)`, `djb2(data: []u8)`, `xor_checksum(data: []u8)`, `random_i64()`, `hex_nibble(n)`, `hex_val(c)`, `hex_encode(src_p, nbytes, out_hex_p)`, `hex_decode(hex_p, nbytes, out_p) -> i64`.
- **SHA-512 (streaming, `@no_alloc`):** `sha512_reset()`, `sha512_update_mem(ptr, len)`, `sha512_finish_mem(out64_p)`, `sha512_mem(msg_p, msg_l, out64_p)`.
- **Ed25519 (RFC 8032, `@no_alloc`, constant-time scalar mult):** `ed25519_pubkey(seed32_p, pk32_p)`, `ed25519_sign(msg_p, msg_l, seed32_p, sig64_p)`, `ed25519_verify(msg_p, msg_l, pk32_p, sig64_p) -> i64`.

### `std.sha256` (`157` L) — FIPS 180-4 SHA-256
- `reset()`, `compress()`, `finish_mem(base, length, prefix_bytes) -> i64`, `sha256_mem(base, length) -> i64`, `set_blk(i, v)`, `out_byte(i) -> i64`, `set_out(i, v)`.

### `std.spkg` (`1,101` L) — `.spkg` Archives & SemVer 2.0.0
- Status constants (12): `SPKG_OK`, `SPKG_ERR_IO`, `SPKG_ERR_BAD_NAME`, `SPKG_ERR_BAD_VER`, `SPKG_ERR_BAD_PATH`, `SPKG_ERR_MAGIC`, `SPKG_ERR_VERSION`, `SPKG_ERR_TRUNCATED`, `SPKG_ERR_INTEGRITY`, `SPKG_ERR_SHA_MISMATCH`, `SPKG_ERR_TOO_MANY`, `SPKG_ERR_SYMLINK`.
- Functions: `valid_sha256_hex`, `valid_pkg_name`, `valid_version`, `valid_rel_path`, `cmp_semver`, `valid_ver_req`, `match_semver`, `sha256_file_hex`, `pack_dir`, `inspect_file`, `unpack_file`. See [PACKAGES.md](PACKAGES.md).

---

## 7. Graphics, GUI & Compute

### `std.gfx` (`447` L) — Headless XRGB8888 Framebuffer + 8×16 Font
- `init(w, h, scale)`, `shutdown()`, `resize(w, h, scale)`, `ptr()`, `width()`, `height()`, `scale()`, `bytes()`, `clip_set(x, y, w, h)`, `clip_reset()`, `clear(col)`, `hline(x, y, w, col)`, `vline(x, y, h, col)`, `fill_rect(x, y, w, h, col)`, `stroke_rect(x, y, w, h, col)`, `font_row(ch, y)`, `draw_char(x, y, ch, col, sc)`, `draw_str(x, y, s: []u8, col, sc)`, `save_ppm(path: []u8)`, `read_px(x, y)`, `count_color(col)`, `fnv1a_hash()`, `assert_px(x, y, want_col)`, `assert_rect(x, y, w, h, want_col)`, `assert_hash(want_hash)`.
- **Ownership:** `init` reserves the canvas with `mmap` (up to `3840*2160*4` ≈ **33 MB**) — it is *not* arena
  memory, so arena/`scope` teardown cannot reclaim it. `shutdown()` munmaps it and resets the module to its
  pre-`init` state (idempotent, returns `0`), after which `init` can be called again.

### `std.wayland` (`1,545` L) — Zero-`libwayland` `wl_shm` Client
- Wire helpers: `tx_reset`, `tx_put_u32`, `tx_put_str`, `tx_len`, `tx_byte`, `rx_get_u32`, `encode_header`.
- Protocol senders: `send_get_registry`, `send_sync`, `send_bind`, `send_create_surface`, `send_get_xdg_surface`, `send_get_toplevel`, `send_set_title`, `send_set_maximized`/`unset_maximized`, `send_set_fullscreen`/`unset_fullscreen`, `send_set_minimized`, `send_buffer_destroy`, `send_pool_destroy`, `send_get_pointer`, `send_get_keyboard`, `send_pong`, `send_ack_configure`, `send_create_buffer`, `send_attach_damage_commit`, `send_commit`, `send_create_pool`.
- Connection & events: `resolve_socket_path`, `connect`, `create_shm_fd`, `process_events`, `poll_once`, `poll_wait`, `bind_globals_sequential`, `is_sync_done`, `is_configured`, `is_closed`, `has_seat`, `is_maximized`, `toggle_maximize`, `cfg_w`, `cfg_h`, `clear_cfg`, `take_click`, `click_x`, `click_y`, `take_key`, `key_code`, `held_key`, `last_key_shift`, `shift_down`, `ctrl_down`, `alt_down`, `super_down`, `evdev_to_ascii`, `evdev_to_ascii_shifted`, `take_motion`, `take_release`, `mouse_x`, `mouse_y`, `pointer_inside`, `take_axis`, `axis_val`, `last_button`, `request_close`.
- Clipboard: `has_data_manager`, `bind_data_manager`, `send_create_data_source`, `send_get_data_device`, `send_offer_mime`, `send_set_selection`, `send_offer_receive`, `data_offer_id`, `set_data_offer_id`, `clip_set_out(ptr, n)`, `clip_announce(fd)`, `clip_offer_available()`, `clip_request(fd, timeout_ms)`, `clip_in_ptr()`, `clip_is_uri()`.
- High-level window helpers: `win_open(title, w, h, byte_size)`, `win_resize(new_w, new_h, byte_size)`, `win_present(fb_ptr, byte_size)`, `win_close()`.

### `std.window` (`363` L, `@target(linux|windows)`) — Cross-Platform Window, Input & Clipboard
- Lifecycle & XRGB8888 presentation: `open(w, h, title) -> i64`, `present(xrgb_ptr, w, h) -> i64`, `close() -> i64`, `is_open() -> i64`, `width() -> i64`, `height() -> i64`.
- Event loop & input: `poll() -> i64`, `wait() -> i64`, `take_key()`, `key_code()`, `key_char()`, `take_click()`, `click_x()`, `click_y()`, `mouse_x()`, `mouse_y()`, `mod_shift()`, `mod_ctrl()`, `mod_alt()`.
- System clipboard: `clipboard_get(dst, cap) -> i64`, `clipboard_set(src, len) -> i64` (Linux: Wayland + `wl-paste`/`xclip`; Windows: `USER32.dll`/`GDI32.dll`/`KERNEL32.dll` `CreateWindowExA`, `StretchDIBits`, `PeekMessageA`, `OpenClipboard`/`GetClipboardData`/`SetClipboardData`).

### `std.ui` (`1,468` L) & `std.ui_render` (`318` L) — Cross-Platform Widget Toolkit + Headless Testing
- Internal split: `std.ui_render` holds software/XRGB rendering helpers backing `std.ui` (re-exported via `import std.ui`).
- Tree & widgets: `reset`, `window(w, h)`, `set_resolution(w, h)`, `vbox`, `hbox`, `label`, `button`, `input`, `checkbox`, `list`, `list_add`, `list_count`, `list_selected`, `list_select`, `dialog`, `dialog_open`, `dialog_close`, `dialog_is_open`, `layout`.
- Input & state: `click`, `hit_test`, `click_at`, `get_cursor`, `set_cursor`, `hover_id`, `pressed_id`, `type_text`, `append_char`, `backspace`, `delete_char`, `clear_input`, `value_eq`, `text_eq`, `set_visible`, `set_enabled`, `is_visible`, `is_enabled`, `was_clicked`, `click_count`, `is_checked`, `is_focused`, `widget_count`, `get_x`, `get_y`, `get_w`, `get_h`.
- Verification & rendering: `assert_in_bounds`, `assert_no_overlap`, `render`, `framebuffer_hash`, `dump`, `render_xrgb`, `xrgb_pixel`, `open(title)`, `is_open`, `redraw`, `poll_event`, `close`, `show(title)`.

### `std.text_input` (`456` L) — Single-Line Text Input Editing, Selection & Clipboard
- Cursor & selection: `ti_reset`, `ti_clear`, `ti_set`, `ti_has_sel`, `ti_sel_start`, `ti_sel_end`, `ti_select_all`, `ti_del_sel`, `ti_move`, `ti_move_word`, `ti_home`, `ti_end`.
- Editing & clipboard: `ti_insert_ch`, `ti_insert_mem`, `ti_backspace`, `ti_delete`, `ti_clear_to_end`, `ti_del_word_back`, `ti_clip_set`, `ti_copy`, `ti_cut`, `ti_paste`, `ti_handle_key`.

### `std.tensor` (`445` L), `std.tensor_core` (`1,488` L) & `std.tensor_nn` (`1,340` L) — Zero-GC Tensors, Autograd & Transformer
- Internal splits (`@core(4)` facade in `std.tensor`): `std.tensor_core` implements aligned arena buffers, CPUID dispatch, `f64` ops & autograd tape; `std.tensor_nn` implements `f32`/`bf16`/`fp16` kernels, `Conv2D`, `LayerNorm`, `Dropout`, `GELU`, `MHA`, `Transformer`, and `.stw` checkpoint I/O. Prefer `import std.tensor` for nominal types and the full API.
- **Nominal handle types:** `Tensor = i64`, `TensorF32 = i64`, `TensorBF16 = i64`, `TensorFP16 = i64`, `AdamState = i64`.
- **Context & dispatch:** `ctx_new(cap_bytes)`, `ctx_destroy()`, `ctx_mark()`, `ctx_reset(saved)`, `ctx_tape_mark()`, `ctx_tape_reset(mark)`, `has_avx2_fma()`, `has_avx512()`, `set_simd_mode(mode)`, `set_threads(n)`, `get_threads()`, `set_no_grad(flag)`, `tape_len()`.
- **Math scalars:** `m_exp`, `m_log`, `m_tanh`, `m_sigmoid`.
- **`f64` (`Tensor`) creation/access:** `zeros_1d`, `zeros_2d`, `zeros_3d`, `zeros_4d`, `empty_2d`, `ones_2d`, `full_2d`, `rand_uniform_2d`, `ndim`, `numel`, `data_ptr`, `grad_ptr`, `requires_grad`, `shape`, `stride`, `set_requires_grad`, `zero_grad`, `zero_all_grads`, `get`, `set`, `get2`, `set2`, `get_grad`, `get_grad2`, `reshape_2d`, `transpose_view_2d`, `transpose_copy_raw`, `transpose_2d`.
- **`f64` ops, losses & optimizers:** `dot`, `gemm_raw`, `matmul_into`, `matmul`, `add`, `sub`, `mul`, `div`, `scale`, `relu`, `exp`, `log`, `tanh`, `add_bias`, `linear_relu_into`, `linear_relu`, `sum`, `mean`, `max_val`, `argmax`, `softmax`, `mse_loss`, `softmax_ce_loss`, `backward(loss)`, `sgd_step(param, lr)`, `adam_state_new(param)`, `adam_step(param, state, lr, beta1, beta2, eps, step)`.
- **`f32` (`TensorF32`), `bf16` & `fp16`:** `is_f32`, `zeros_f32_2d`, `empty_f32_2d`, `full_f32_2d`, `zeros_f32_4d`, `empty_f32_4d`, `from_f64_to_f32`, `to_f64`, `get_f32`, `set_f32`, `get2_f32`, `set2_f32`, `get4_f32`, `set4_f32`, `set_requires_grad_f32`, `get_grad_f32`, `get_grad2_f32`, `transpose_copy_f32_raw`, `transpose_f32_2d`, `dot_f32`, `gemm_f32_raw`, `matmul_f32_into`, `matmul_f32`, `add_f32`, `sub_f32`, `mul_f32`, `relu_f32`, `exp_f32`, `scale_f32`, `add_bias_f32`, `linear_relu_f32`, `softmax_ce_loss_f32`, `sgd_step_f32`, `is_bf16`, `is_fp16`, `elem_bytes`, `storage_bytes`, `to_bf16`, `bf16_to_f32`, `to_fp16`, `fp16_to_f32`.
- **NN layers & checkpoints (`.stw` w/ FNV-1a):** `save_checkpoint`, `load_checkpoint`, `save_tensor`, `load_tensor`, `conv2d_f32`, `layernorm_f32`, `dropout_f32`, `softmax_f32`, `softmax_causal_f32`, `gelu_f32`, `linear_f32`, `multi_head_attention_f32`, `transformer_block_f32`.

### `std.spirv` (`1,686` L) — Pure-STRATA SPIR-V 1.3 Compute & Graphics Shader Emitter
- Ops: `SPV_OP_ADD` (`0`), `SPV_OP_SUB` (`1`), `SPV_OP_MUL` (`2`), `SPV_OP_DIV` (`3`), `SPV_OP_RELU` (`4`), `SPV_OP_SCALE` (`5`), `SPV_OP_GELU` (`6`).
- Compute emitters: `emit_ewise_f32(dst_ptr: i64, op: i64) -> i64`, `emit_matmul_f32(dst_ptr: i64) -> i64`.
- Single-quad UI SDF emitters: `emit_ui_vert(dst_ptr: i64) -> i64` (`752 B`), `emit_ui_sdf_frag(dst_ptr: i64) -> i64` (`2,064 B`, push `32 B`).
- Instanced 2D SDF batch emitters (`0 VBO`, `TRIANGLE_STRIP`, 4 verts/widget, push `8 B [res_x, res_y]`, `set=0 binding=0` `64 B/widget`): `emit_ui_batch_vert(dst_ptr: i64) -> i64` (`1,744 B`), `emit_ui_batch_frag(dst_ptr: i64) -> i64` (`2,340 B`).
- Instanced textured/rotated sprite emitters (`0 VBO`, `TRIANGLE_STRIP`, `set=0 binding=0` `64 B/sprite` w/ `angle_rad` rotation & `flags` `bit0=flip_x`/`bit1=flip_y`, `set=0 binding=1` `OpTypeSampledImage` 2D): `emit_sprite_uv_vert(dst_ptr: i64) -> i64` (`2,932 B`), `emit_sprite_uv_frag(dst_ptr: i64) -> i64` (`540 B`).
- **Structural validator (no GPU / no Vulkan ICD needed):** `validate_module(ptr: i64, nwords: i64) -> i64` checks header (magic `0x07230203`, version `1.3`, schema `0`), per-instruction word count and bounds, ID bound, and section order (`OpCapability`/`OpMemoryModel`). Returns `0` (`SPV_V_OK`) or one of `SPV_V_MAGIC` (`1`), `SPV_V_VERSION` (`2`), `SPV_V_TRUNCATED` (`3`), `SPV_V_WORDCOUNT` (`4`), `SPV_V_BOUND` (`5`), `SPV_V_ORDER` (`6`), `SPV_V_EMPTY` (`7`); `validate_error_name(code) -> []u8` maps a code to its name. This is what makes the emitter testable in CI on a machine with no GPU — see [tests/std/test_spirv.core](../tests/std/test_spirv.core).

### `std.vulkan` (`1,547` L) — Opt-In Vulkan Compute Runtime (`--vulkan`)

### `std.sho` (`851` L) — STRATA Hardware Orchestrator (CPU Prep Cache + Worker Pool + FP16 TC + Dual-Stream + Profiler)
- **Prep kinds:** `PREP_IDENTITY` (64B-aligned pinned copy), `PREP_NORMALIZE` (z-score), `PREP_SCALE_BIAS` (`x*p0+p1`), `PREP_TRANSPOSE` (16×16 L1-blocked), `PREP_PACK_FP16` (IEEE-754 f32→f16 bit-packing)
- **Cache & safety:** `prep_set_budget`, `prep_get`, `prep_pin`, `prep_unpin`, `prep_is_cuda_pinned`, `prep_invalidate`, `prep_clear`, `prep_reset_stats`
- **Persistent Worker Pool & Prefetch:** `auto_workers`, `prefetch_init`, `prefetch_submit`, `prefetch_wait_all`, `prefetch_shutdown`, `prefetch_submitted`, `prefetch_hits`, `prefetch_workers`
- **Unified GPU Execution:** `matmul_prepared_into`, `matmul_prepared_fp16_into` (cached FP16 VRAM + `cuda.matmul_fp16_mma` Tensor Cores with FP32 fallback), `stream_matmul_batches` (3-stage CPU Workers + CUDA Copy Stream + Compute Stream)
- **Telemetry & Profiler:** `prep_hits`, `prep_misses`, `prep_evictions`, `prep_bytes_saved`, `prep_used_bytes`, `prep_reuses`, `wait_cpu_us`, `wait_gpu_us`, `fp16_vram_hits`, `fp16_vram_misses`, `fp16_bytes_saved`, `stream_batches_total`, `stats_print`

### `std.tensor_gpu` (`1,591` L) — Unified GPU Tensor Backend (CUDA → Vulkan fallback, autotuner, graph compiler)
- **Selection:** `init()` tries CUDA first, then Vulkan; `backend()` returns `0` (CPU only), `1` (Vulkan) or `2` (CUDA). `available()`, `vendor_id()`, `is_software()`, `print_runtime_info()`.
- **Nominal handles:** 64 slots × 32 B in `buf _gt_meta[2048]`; `GpuTensor` is a nominal type, so a raw `i64` cannot be passed where a handle is expected.
- **Ops:** `matmul*_into` (+ ReLU/GELU/add epilogues), `ewise` (`add`/`sub`/`mul`/`div`/`relu`/`scale`/`gelu`), row ops (`add_bias`/`softmax`/`softmax_causal`/`layernorm`/`transpose`), autograd (`relu_backward_into`, `sgd_step`, `mse_grad_into`, `linear_backward_into`).
- **Graph compiler:** `graph_begin`/`graph_matmul`/`graph_relu`/`graph_gelu`/`graph_add`/`graph_scale`/`graph_add_bias`/`graph_softmax`/`graph_layernorm`/`graph_run`, with DCE, `MATMUL → RELU/GELU` epilogue fusion, liveness-based VRAM recycling, and counters `graph_fused_count`/`graph_dce_count`/`graph_reused_count`.
- **Residency cache:** `rcache_set_budget`, `rcache_get`, `rcache_pin`/`rcache_unpin`, `rcache_invalidate`, `rcache_matmul_into` — keeps host tensors resident in VRAM across calls.
- **Cost gate (currently unreached from production):** `should_use_gpu_matmul(m,n,k)` and `should_use_gpu_ewise(n)` decide whether an op belongs on the GPU. Both **reject `is_software()` outright** (llvmpipe), because the measured cost of the host→device transfer exceeds the whole CPU computation there. See [HardwareFirst.md](HardwareFirst.md) §Phase 5 for the measured table and why `tir_pick_kernel` must use the same rule.

### `std.cuda` (`1,548` L) — Opt-In NVIDIA CUDA Driver API Runtime (`--cuda`, PTX 7.0 / `sm_75` JIT)
- Direct in-process `libcuda.so.1` via `__dl_open`/`__dl_sym`/`__ccall_arr` (zero `nvcc`, zero CUDA Toolkit, zero `cuda.h` — runs out-of-the-box on Kaggle/Colab Tesla T4, P100, V100, L4, A100, H100).
- Embedded PTX 6.5 compute kernels (`ewise_f32` 0..6, 16x16 tiled `matmul_f32` + ReLU/GELU epilogue, 64-thread WG-coalesced `rowop_f32` for `add_bias`/`softmax`/`softmax_causal`/`layernorm`/`transpose`/`relu_backward`/`sgd_step`), VRAM memory pool + pressure limits, and async `CUstream`/`CUevent` synchronization. Auto-detected first by `std.tensor_gpu.init()`.
- `available()`, `device_type()`, `device_name(dst_ptr, max_len)`, `init()`, `ewise_f32(op, a_ptr, b_ptr, out_ptr, n, alpha)`, `add_f32`, `sub_f32`, `mul_f32`, `div_f32`, `relu_f32`, `scale_f32`, `gelu_f32`, `matmul_f32(a_ptr, b_ptr, out_ptr, m, n, k)`, `shutdown()`.

---

## 8. Observability & Math

### `std.log` (`1,007` L) — Thread-Safe Flight Recorder (`*.ring`), Rotation & Tags
- Core & sinks: `set_level(lvl)`, `set_cmd_level(lvl)`, `set_format(fmt)`, `set_json(enabled)`, `set_capture(enabled)`, `set_fd(fd)`, `open_file(path: []u8)`, `attach_ring(path: []u8, ring_bytes)` (non-destructive re-attach + release fence), `close()`, `clear()`, `count()`, `dropped()`, `dump(fd)`, `debug`/`info`/`warn`/`error(msg: []u8)`, `debug_i64`/`info_i64`/`warn_i64`/`error_i64(label: []u8, val)`, `test_begin()`, `test_end(passed)`.
- File rotation: `set_rotation(max_bytes, keep)` (`1..16` archives), `rotate_now()`, `rotations()`.
- Tags & filters (max `24` B, `STR_LOG1`-compatible): `set_tag(tag)`, `clear_tag()`, `debug_tag`/`info_tag`/`warn_tag`/`error_tag`, `debug_tag_i64`/`info_tag_i64`/`warn_tag_i64`/`error_tag_i64`, `allow_tag(tag)`, `mute_tag(tag)`, `reset_tag_filters()`.

### `std.dev` (`493` L) — Structured Execution Ring (`STR_DEV1`)
- `init(build_id)`, `set_enabled(on)`, `set_coverage(on)`, `attach_ring(path: []u8, ring_bytes)`, `emit(kind, line, val_a, val_b, label)`, `prog_start`, `prog_exit`, `fn_enter`, `fn_exit`, `var_write`, `log_event`, `checkpoint`, `error_event`, `mem_alloc`, `mem_free`, `branch`, `count()`, `total_emitted()`, `dropped()`, `checkpoints()`, `build_id()`, `branches_seen()`, `branches_both()`, `reset()`, `dump_jsonl(fd)`, `fnv1a_bytes(ptr, n)`.

### `std.math` (`1,184` L, `115` fns) — Zero-libc `@no_alloc` Integer & IEEE-754 `f64` Math
- Constants (getter fns): `pi()`, `tau()`, `half_pi()`, `e()`, `ln2()`, `ln10()`, `log2e()`, `log10e()`, `sqrt2()`, `sqrt1_2()`, `eps()`, `inf()`, `neg_inf()`, `nan()`, `max_f64()`, `min_normal()`.
- Integer (`i64`): `abs`, `min`, `max`, `clamp`, `pow`, plus number-theory/bit helpers.
- IEEE-754 `f64`: `fabs`, `fmin`, `fmax`, `fclamp`, `floor`, `ceil`, `round`, `trunc`, `fmod`, `hypot`, `fma`, `sqrt`, `cbrt`, `exp`, `exp2`, `expm1`, `ln`, `log1p`, `log2`, `log10`, `log_base`, `fpow`, `sin`, `cos`, `tan`, `cot`, `atan`, `atan2`, `asin`, `acos`, hyperbolic, `erf`/`erfc`, gamma/beta, `deg_to_rad`, `rad_to_deg`, `approx_eq`, `lerp`, `inv_lerp`, `remap`, `smoothstep`, and array statistics.

---

## 9. 2D Games & Geometry (Zero-libc, `@no_alloc`)

See [GAME_TUTORIAL.md](GAME_TUTORIAL.md) for a step-by-step platformer guide using all four game modules.

### `std.tween` (`210` L) — Interpolation, Damping & Easing Curves
- Curve getters: `curve_linear()` (`0`), `curve_quad_in()` (`1`), `curve_quad_out()` (`2`), `curve_quad_in_out()` (`3`), `curve_cubic_in()` (`4`), `curve_cubic_out()` (`5`), `curve_cubic_in_out()` (`6`), `curve_sine_in()` (`7`), `curve_sine_out()` (`8`), `curve_sine_in_out()` (`9`), `curve_back_out()` (`10`), `curve_bounce_out()` (`11`), `curve_elastic_out()` (`12`).
- Functions: `clamp01(t)`, `lerp(a, b, t)`, `inv_lerp(a, b, v)`, `remap(in_lo, in_hi, out_lo, out_hi, v)`, `smoothstep(t)`, `smootherstep(t)`, `damp(cur, target, lambda, dt)`, `repeat(t, length)`, `ping_pong(t, length)`, `linear`, `quad_in`/`out`/`in_out`, `cubic_in`/`out`/`in_out`, `sine_in`/`out`/`in_out`, `back_out`, `bounce_out`, `elastic_out`, `eval(curve, t)`.

### `std.physics2d` (`313` L) — Collision Primitives, Raycasts & Platformer Controller
- Contact mask getters: `hit_ground()` (`1`), `hit_ceil()` (`2`), `hit_wall_l()` (`4`), `hit_wall_r()` (`8`).
- Primitives: `point_in_aabb`, `point_in_circle`, `aabb_overlap`, `aabb_mtv_x`, `aabb_mtv_y`, `circle_overlap`, `circle_aabb_overlap`, `ray_aabb_t` (slab method, `-1.0` on miss).
- Tilemap & kinematic body (`64 B` `PlatBody` + `64 B` `PlatCfg`): `tile_at`, `tile_solid`, `plat_cfg_default(cfg_ptr)`, `plat_init(body_ptr, x, y, w, h)`, `plat_step(body_ptr, cfg_ptr, map_ptr, map_w, map_h, tile_sz, dt, move_dir, jump_held, jump_pressed) -> i64` (separate X/Y sweep, coyote time, jump buffering, variable jump height).

### `std.particles` (`175` L) — Caller-Backed Ring-Buffer Particle Pool
- Layouts: header `16 B` (`[cap, cursor]`), pool `cap × 96 B` (`12 × f64` per slot: `x, y, vx, vy, life, max_life, size, grav_scale, r, g, b, a`).
- Functions: `init(hdr_ptr, pool_ptr, cap)`, `clear(hdr_ptr, pool_ptr)`, `spawn(...) -> i64`, `burst(hdr_ptr, pool_ptr, count, x, y, speed_min, speed_max, life, size, grav_scale, r, g, b)`, `alive_count(hdr_ptr, pool_ptr) -> i64`, `step(hdr_ptr, pool_ptr, dt, gravity, drag) -> i64`, `emit_batch_instances(hdr_ptr, pool_ptr, cam_x, cam_y, dst_ssbo_ptr, max_out) -> i64` (packs directly into `std.spirv.emit_ui_batch_*` `64 B` SSBO layout).

### `std.game` (`280` L) — Fixed Timestep, Input, 2D Camera, Slot Pool & GPU Packers
- Button getters: `btn_left()` (`1`), `btn_right()` (`2`), `btn_up()` (`4`), `btn_down()` (`8`), `btn_jump()` (`16`), `btn_action()` (`32`), `btn_pause()` (`64`).
- Clock (`32 B`): `clock_init(clk_ptr, fixed_dt, max_dt)`, `clock_push(clk_ptr, raw_dt)`, `clock_step(clk_ptr) -> i64`, `clock_alpha(clk_ptr) -> f64`.
- Input (`16 B`): `input_init(in_ptr)`, `input_update(in_ptr, curr_mask)`, `input_held`, `input_pressed`, `input_released`.
- Camera (`88 B`): `cam_init(cam_ptr, view_w, view_h, world_w, world_h)`, `cam_shake(cam_ptr, mag, decay)`, `cam_follow(cam_ptr, target_x, target_y, lambda, dt)`, `cam_screen_x`, `cam_screen_y`.
- Bitmask entity pool (up to 64 slots): `pool_alloc(mask_ptr, max_slots) -> i64`, `pool_free(mask_ptr, slot)`, `pool_alive(mask_ptr, slot) -> i64`.
- Direct `64 B` GPU SSBO packers: `pack_ui_rect(dst_ptr, idx, cx, cy, hw, hh, radius, border_w, fr, fg, fb, fa, br, bg, bb, ba)`, `pack_sprite_uv(dst_ptr, idx, cx, cy, hw, hh, u0, v0, u1, v1, r, g, b, a, angle_rad, flags)`.

### `std.vec` (`665` L) — 2D/3D/4D Linear Algebra, Quaternions & Column-Major `Mat4`
- Contiguous little-endian `f64` arrays: `rd`, `wr`, `v2_set`/`add`/`sub`/`scale`/`dot`/`cross`/`len_sq`/`len`/`dist`/`norm`, plus `Vec3`, `Vec4`, unit quaternions, column-major `Mat4` (Vulkan/GL-ready), and 3D intersection geometry.

---

## 10. Media, Data Formats & Utilities

### `std.audio` (`1,273` L) — PCM Audio Buffers & WAV I/O
- `create(nframes, nch, sr)`, `free_snd`, `frames`, `channels`, `sample_rate`, `samples_ptr`, `duration_sec`, `get_s`, `set_s`, `clone`, `save_wav`, `save_wav24`, plus synthesis/mixing helpers.

### `std.image` (`1,477` L) — RGBA Pixel Buffers & Drawing
- `rgba`, `rgb`, `ch_r`/`g`/`b`/`a`, `luma_u8`, `create(w, h)`, `free_img`, `width`, `height`, `pixels_ptr`, plus blit/filter/compositing helpers.

### `std.png` (`545` L) — Pure-STRATA PNG Encoder & Decoder
- `crc32`, `adler32`, `zlib_decompress`, `last_width()`, `last_height()`, `last_err()`, `write_rgba_png(fd, w, h, rgba_ptr)`, `decode_rgba_png(file_ptr, file_len, out_rgba_ptr_box)` — supports DEFLATE stored/fixed/dynamic, all 5 filters, color types `0`/`2`/`3`/`4`/`6`, bit depths `1`/`2`/`4`/`8`/`16`, `PLTE` indexed palettes, `tRNS` transparency (types `0`/`2`/`3`), and Adam7 interlacing.

### `std.gif` — Pure-STRATA GIF87a/GIF89a Decoder
- `decode_rgba_gif(file_ptr, file_len, out_rgba_ptr_box)`, `last_width()`, `last_height()`, `last_frames()`, `last_delay_ms()`, `last_err()` — supports `GIF87a`/`GIF89a`, GCT/LCT, GCE (`0xF9`) transparency & frame delay, 4-pass interlacing, variable-width LZW (up to 12-bit codes with clear/EOI & deferred clear), and animated GIF frame counting (decodes frame 0 via `std.image.load()`).

### `std.jpeg` — Pure-STRATA Baseline/Sequential JPEG Decoder
- `decode_rgba_jpeg(file_ptr, file_len, out_rgba_ptr_box)`, `free_rgba(ptr, w, h)`, `last_width()`, `last_height()`, `last_err()`, `last_sof()` — decodes 8-bit grayscale and YCbCr `4:4:4`/`4:2:2`/`4:2:0`/`4:4:0`/`4:1:1` (`SOF0`/`SOF1`, `DQT` 8/16-bit, canonical `DHT`, `DRI`/`RST`), automatically invoked by `std.image.load()`. Progressive `SOF2` returns `-1` with `last_err() == -20`.
- **Ownership:** the `RGBA` buffer is a raw `mmap` of `page_align(w*h*4)` bytes (the pointer is stored through
  `out_rgba_ptr_box`) and is **not** part of any arena — the caller must release it with
  `free_rgba(ptr, w, h)` (`0` on success, `-1` for a null/half-zero argument). `w`/`h` are the dimensions
  reported by `last_width()`/`last_height()`, the same ones used to size the mapping.

### `std.bits` (`330` L) — Bit Manipulation & Byte Swaps
- `popcount`, `parity`, `ctz`, `clz`, `bit_len`, `is_pow2`, `next_pow2`, `prev_pow2`, `rotl64`, `rotr64`, `bswap16`, `bswap32`, plus 64-bit bit helpers.

### `std.cli` (`501` L) — Declarative Flag & Subcommand Parser
- `reset`, `reset_values`, `expect_subcommand`, `add_flag`, `add_bool`, `add_opt`, `feed_bytes`, `feed_slice`, `finish`, `parse_os`, `err_code()`, `err_msg`.

### `std.compress` (`816` L) — Checksums, RLE & LZ4
- `crc32c_update`, `crc32c`, `crc32`, `adler32_update`, `adler32`, `rle_bound`, `rle_encode`, `rle_decode`, `lz4_compress_bound`, `lz4_compress`, `lz4_decompress`, `gzip_header_len`.

### `std.csv` (`309` L) — Zero-Alloc CSV Reader & Writer
- `next_row`, `count_rows`, `row_offset`, `row_count_fields`, `get_field`, `get_cell`, `find_header_col`, `get_cell_by_header`, `parse_i64`, `parse_f64`, `write_field`, `write_delim`.

### `std.http` (`526` L) — HTTP/1.1 & URL Codec
- `url_encode`, `url_decode`, `query_get`, `parse_url`, `build_request`, `build_get`, `build_response`, `parse_request`, `parse_response`, `find_header`, `header_i64`, `chunked_encode`.

### `std.ini` (`302` L) — INI Config Reader & Writer
- `get`, `has`, `get_i64`, `get_f64`, `get_bool`, `count_sections`, `section_name`, `count_keys`, `write_section`, `write_kv`, `write_i64`, `write_bool`.

### `std.rand` (`471` L) — Deterministic PRNGs (`SplitMix64`, `PCG32`, `Xoshiro`)
- `splitmix64_seed`, `splitmix64_next`, `seed`, `seed_4`, `seed_os`, `next_u64`, `jump`, `pcg32_next`, `pcg32_seed`, `next_u32()`, `next_pos_i64()`, `next_f64()`.

### `std.sort` (`460` L) — Sorting & Binary Search (`i64`)
- `is_sorted_i64`, `reverse_i64`, `insertion_i64`, `heapsort_range_i64`, `heapsort_i64`, `sort_i64`, `radix_sort_i64`, `lower_bound_i64`, `upper_bound_i64`, `bsearch_i64`, `unique_i64`, `kth_i64`.

### `std.uuid` (`238` L) — UUID v4, v7 & v8 (RFC 9562)
- `nil`, `max_uuid`, `is_nil`, `v4_prng`, `v4`, `v7_at_ms`, `v7`, `v8_from_name`, `version(u16)`, `variant(u16)`, `timestamp_ms(u16)`, `eq(a16, b16)`.

### `std.xml` (`383` L) — Streaming XML Tokenizer & Writer
- `unescape`, `next_token`, `get_attr`, `find_element`, `element_text`, `write_escaped`, `write_open_start`, `write_attr`, `write_open_end`, `write_close`.

---

## 11. Core 8 Blocks

### `std.blocks` (`1,559` L) — Starter Block Library (117 blocks + word helpers)
- 117 bloków `-> Outcome[i64]` z obowiązkowym `@rate(in:, out:)`: kształt danych
  (`pass`, `clamp`, `abs_v`, `negate`, `scale2`, `sign_of`, `floor_to_10`, `reject`), walidacja
  (`require_pos`, `require_nonzero`, `not_negative`, `max_val`, `in_range`, `even_only`, `odd_only`,
  `mod_k`), bramki tempa (`hold`, `rate_gate`, `budget`, `retry_once`, `throttle_half`, `shed_gt`),
  agregacja (`acc_sum`, `acc_count`, `acc_min`, `acc_max`, `acc_avg`, `batch`, `first_only`, `dedup`),
  algebra klas `@rate` (`class_for_hz`, `merge_class`, `wire_ok`, `class_ns`, `fanin_ok`,
  `clamp_class`), sploty diamentu (`join_sum`, `join_max`, `join_ratio`, `tee_l`, `tee_r`,
  `pair_left`, `pair_right`), cyfry (`digits_sum`, `digits_count`, `ascii_upper`, `hex_nibble`,
  `hex_digit`, `is_digit`, `hash_djb2`), a od paczki 51–100 także: dialog/UI (`dialog_open`,
  `dialog_busy`, `dialog_close`, `menu_item`, `hotkey`), login i sesja (`user_shape`, `pass_shape`,
  `login_pair`, `token_check`, `session_open`, `attempt_budget`), wykres i raport (`bar_height`,
  `axis_ticks`, `plot_point`, `pct_of`, `histogram_bin`, `spark_char`), tekst (`lower_ascii`,
  `drop_space`, `slug_char`, `join_pair`, `split_hi`, `rot13`, `checksum8`) oraz harmonogram
  (`tick_ms`, `debounce`, `cooldown`, `backoff`, `window_open`, `heartbeat`, `next_slot`).
- Pomocnicze: `reset_all()`, `set_budget(n)`.
- **Bloki usługowe (`v0.9.2`):** 9 bloków, które robią realną robotę, nie arytmetykę na `i64`:
  `csv_rows`, `csv_fields`, `csv_header`, `csv_cell` (przez `std.csv`), `json_check` (balans nawiasów
  i maks. głębokość), `http_status` (kod z pierwszej linii odpowiedzi), `clock_gate_h` (prawdziwy
  zegar, `now_ms` od wołającego), `queue_push_h` / `queue_pop_h` (FIFO 16 slotów na instancję).
  Dane wchodzą jako `(ptr, len)`, bufor wyjściowy podaje wołający — zero alokacji, I/O zostaje po
  stronie `std.file`. Szczegóły i granice: CORE8.md §16.4.
- **Słowa (`v0.9.3`):** 7 funkcji (nie bloków) na `[]u8`, żeby pętla po znakach została w
  bibliotece: `word_map(s, mode, dst, cap)`, `word_count(s, mode)`, `word_pack(s)`,
  `word_unpack(v, dst)`, `word_eq(a, b)`, `word_has(s, c)`, `word_len(s)`; tryby jako stałe
  `blocks.MODE_LOWER/MODE_SLUG/MODE_ROT13/MODE_NOSPACE`. `-1` = nieznany tryb / za mały `cap`.
  Szczegóły: CORE8.md §16.5.
- Pełna tabela: [BLOCKS_REFERENCE.md](BLOCKS_REFERENCE.md). Design: [CORE8.md](CORE8.md) §16.
- **Instancje (`v0.9.2`):** 8 bloków stanowych ma warianty z uchwytem — `rate_gate_h`, `batch_h`, `dedup_h`, `debounce_h`, `acc_sum_h`, `acc_avg_h`, `budget_h`, `first_only_h` (`h` = 0..7, ostatni argument), plus `reset_h(h)` / `acc_take_h(h)`; `reset_all()` zeruje też instancje. Wcześniej każdy blok stanowy był singletonem, więc dwie niezależne bramki w jednym programie dzieliły licznik.
