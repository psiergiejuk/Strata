# STRATA Tools & Observability Reference (`0.9.110`)

Complete reference for all **35** native zero-Python CLI commands (incl. `core-level`, `fuzz`, `fmt`, `project` alias; the 8 package commands `sync`/`update`/`add`/`remove`/`list`/`tree`/`cache`/`search` are covered in [PACKAGES.md](PACKAGES.md)), the **Flight Recorder (`std.log` + `strata log`)**, **DevSystem & Process Control Center (`strata dev`)**, **`strata core-level`**, **`strata test`**, **`strata xray` / `ir`**, **`strata verify`**, **`strata fuzz`**, **`strata mutate`**, and **`strata debug`**.

Every command runs natively via `build/strata` (behind `./strata`), its **12 companion core binaries** (incl. `strata-core-level`, `strata-c67`, `strata-repl`, `strata-fmt`), and **2 standalone editor/agent adapters** (`strata-lsp`, `strata-mcp`) — **15 zero-Python binaries** built by `make bootstrap`. Run `./strata features` for machine-readable capabilities. Runnable `Core 6/7` class-syntax demos live in `examples/c67/`.

---

## 1. Quick Command Index

| Category | Commands |
| --- | --- |
| **Build, Run & Project** | `build`, `run`, `check`, `new`, `project` (alias), `clean`, `features`, `fmt`, `--version` (`-v`), `--help` (`-h`) |
| **Testing & Quality** | `test`, `mutate`, `core-level`, `bench`, `fuzz`, `doc` |
| **Introspection & Debugging** | `xray`, `ir`, `debug`, `repl` |
| **Logs & DevSystem** | `log` (`tail`, `stats`, `clear`), `dev` (`api`, `status`, `project`, `check`, `proc`, `events`, `replay`, `agent`) |
| **Security & Universal SUEF v1** | `verify`, `sign`, `verify-sig`, `inspect`, `exec` |
| **Packages** | `fetch`, `sync`, `update`, `add`, `remove`, `list`, `tree`, `cache`, `search`, `pkg` (see [PACKAGES.md](PACKAGES.md)) |

---

### `strata fmt` / `build/strata-fmt` — source formatter v1

Pure-STRATA formatter (zero libc, zero Python). v1 is **deliberately conservative**: it touches only
what cannot change program meaning, and nothing else.

| Rule | Example |
| --- | --- |
| CRLF / lone CR → LF | file with Windows line endings becomes LF |
| trailing spaces/tabs removed | `x = 1   ` → `x = 1` |
| leading tabs → 4 spaces each | `<TAB><TAB>print(x)` → 8 spaces + `print(x)` |
| runs of blank lines → exactly one | 3 blank lines → 1 |
| exactly one `\n` at EOF | file without trailing newline gets one |

**What v1 does *not* do** (on purpose — no silent semantic change): it never reorders or re-wraps
statements, never normalizes spaces *between* tokens, never touches the inside of `"..."` literals or
`//` comments (a raw TAB inside a string literal survives), and does not re-indent code to brace depth
(that is the v2 item, together with continuation-line detection).

```
strata fmt <file.core> ...            # formatted text on stdout
strata fmt --check <file.core> ...    # list files needing work on stderr, exit 1 if any
strata fmt --write <file.core> ...    # rewrite in place (only when the content changes)
strata fmt --check --json <file...>   # {"schema_version":"1.0","command":"fmt","ok":…,"files":N,"changed":N,"failed":N}
```

Idempotent by construction (`--write` twice = one write), limited to files ≤ 256 KiB, and the whole
in-tree tree (`git ls-files '*.core'`) is kept formatted — `scripts/test.sh` group 48 fails if a
commit reintroduces CRLF, trailing whitespace, tab indentation or a double blank line.

---
## 2. Testing & Mutation (`strata test`, `strata mutate`)

### `strata test`
```bash
strata test [file|dir|--all] [--coverage|--cov] [--mutate] [--full] \
    [--tag T] [--exclude-tag T] [--filter S] [--vulkan] [--json]
```

| Flag | Behavior |
| --- | --- |
| `file` / `dir` / `--all` | Run one `.core` file, a directory tree, or the entire workspace (`112` files / `395` tests passed, `4` skipped on `0.9.100`) |
| `--coverage` / `--cov` | Line & branch coverage with deduplicated union across `--all` (reports `0/0 lines (n/a)` / `null` for files with no functions) |
| coverage union (`v0.9.103`) | The union table holds **32768** line and branch records; the hash mask must match its size (`& 32767`). It used to be `& 16383` against a 32768-entry table, so past 16384 records lines were **dropped without a word** and `Coverage: x/16384` looked like a test regression (12793 "covered" lines while 405/405 tests passed). Dropped records are now counted and reported as `WARNING: coverage union table full — dropped N line and M branch records`. Per-file bitmaps are 1024 B lines + 1024 B branches (8192 slots each). |
| `--mutate` | Runs mutation testing via `build/strata-mutate` (honoring `@mutate(N)` annotations) |
| `--full` | Shorthand for `--coverage --mutate` |
| `--tag T` | Run only tests annotated with `@tag("T")` (e.g. `--tag gui` for `gui_test` blocks, `--tag std`) |
| `--exclude-tag T` | Exclude tests matching `@tag("T")` |
| `--filter S` | Run only tests whose name contains substring `S` |
| `--vulkan` | Opt into dynamic `libvulkan.so.1` for GPU tests (e.g. `tests/std/test_vulkan.core`) |
| `--json` | Emit unified `schema_version: "1.0"` JSON report (`tests`, `coverage`, `branches`, `untested_std`, `mutations`) |

- Built-in constructs: `test "name" { ... }`, `gui_test "name" { ... }`, `assert(cond)`, `with mock orig = fake { ... }`, `@skip("reason")`, `@tag("name")`, `@mutate` / `@mutate(N)`. All compile to **0 bytes** in production builds.

### `scripts/equiv.sh` — equivalence & determinism gate (`v0.9.104`)
Every build mode emits different code: `-g` adds bounds/divisor checks, `--protect` obfuscates
strings and drops dumpability, `--emit-seccomp` installs a static syscall filter, `--profile
hardened` is all three, `--stack-budget` enforces a static frame budget. Nothing checked that a
program **behaves the same** in all of them. `scripts/equiv.sh` builds two deterministic control
programs (structs + UFCS, recursion, `[N]i64`, `buf`/slice, `f64` formatting, `%`, shifts) in each
mode and compares **stdout and exit code** against the default build, then compares `strata run`
against the produced binary, and finally rebuilds twice to prove the output is **bit-identical**.
`--stack-budget 64K` runs only on the non-recursive program (it is a static policy that rejects
unbounded recursion, not a codegen mode). The gate can fail: a program whose exit code differs
between modes (`x / 0` → `101` with `-g`, `136` without) is caught as
`EQUIV FAIL: … inny kod wyjscia (101 vs 136)`. Arm64 is compared only when `qemu-aarch64` exists
(it does not in CI), and PE/Windows is out of scope — see `docs/COMPATIBILITY.md`. Runs as test.sh
group `[46/46]`.

### `strata mutate` / `build/strata-mutate`
```bash
strata mutate [file] [--json]
build/strata-mutate <stratac_bin> [--json] [--only-annotated] [--max-mutants N] [--min-score N] <file.core>
```
Mutates arithmetic/comparison/logical operators (`+↔-`, `*↔/`, `and↔or`, comparisons), recompiles with `<stratac_bin> --test`, and executes each mutant with `WNOHANG` + `SIGKILL` timeout protection. `--only-annotated` restricts mutation to `@mutate` functions (used internally by `strata test --mutate`).

**Mutants that do not compile are a separate, *reported* category (`v0.9.103`).** A mutation can
produce a program the compiler rejects (e.g. `n * 0` → `n / 0` is `E2038`). Such a mutant is
neither killed nor survived, and it is now:

- printed as it happens, with the compiler's own first line (`compile error: mutant #1 (file:line:col
  in fn f, BinOp '*' -> '/') was rejected by the compiler:` + the `stratac` message and `E`-code),
- counted in the summary (`Compile errors: N (excluded from the score)`) and listed as
  `[COMPILE ERROR #N]` after the `[SURVIVED #N]` block,
- exposed in `--json` as `compile_errors` **and** the `compile_error_mutants` array
  (`{id, function, line, column, kind, original, mutated}`),
- and it can no longer fake a green run: when nothing compiled, `mutation_score` is `null`
  (not `100.0`), the tool prints `error: no mutant compiled — the mutation score would be
  meaningless`, and exits `1`. More than half of the mutants failing to compile is also an error
  (`the mutations are not being checked at all`). Before `v0.9.103` a file whose every mutant was
  rejected by the compiler reported `"ok": true`, `"mutation_score": 100.0` and exit `0`.

A failing **baseline** (unmutated source) now shows the compiler's message too, not just
`error: Baseline tests failed to compile`.

---

## 3. Flight Recorder & Logs (`std.log` + `--log-*` + `strata log`)

`std.log` is a zero-`libc`, zero-heap, thread-safe structured logger with an optional shared `mmap(MAP_SHARED)` Flight Recorder ring buffer (**0 bytes** when `std.log` is not imported).

### Compile-Time Log Flags (`strata build` / `strata run` / `stratac`)
| Flag | Values / Default |
| --- | --- |
| `--log-path=<sink>` | `stderr`, `fd:N`, `unix:/dev/log`, `/dev/shm/app.ring` (shared `mmap` ring), or `/path/app.log` |
| `--log-level=<lvl>` | `debug` \| `info` \| `warn` \| `error` \| `off` |
| `--log-cmd=<lvl>` | Minimum level for command logs (`debug` \| `info` \| `warn` \| `error` \| `off`) |
| `--log-size=<sz>` | Ring size, e.g. `16k` \| `64k` (default `65536`) \| `256k` \| `1m` |
| `--log-format=<fmt>` | `json` (default JSONL) \| `text` \| `syslog` (`<PRI>` + JSONL for `systemd-journald`) |

### `strata log` (`tail` / `stats` / `clear`)
```bash
strata log tail [--text] [--last=N] [--once] [--level=LVL] [--tag=TAG] [--grep=S] <file.ring>
strata log stats <file.ring>
strata log clear <file.ring>
```
| Flag / Subcommand | Behavior |
| --- | --- |
| `--text` | Human-readable `[INFO]  [tag] ...` lines instead of JSONL |
| `--last=N` | Start reading from the last `N` retained records |
| `--once` | Dump currently retained records and exit (acts as ring dump) |
| `--level=LVL` | Minimum level filter (`debug` \| `info` \| `warn` \| `error`) |
| `--tag=TAG` | Exact tag filter (matches entries written with `*_tag` / `set_tag`) |
| `--grep=S` | Substring filter across message and tag |
| `stats <file.ring>` | JSON summary: `slots`, `write_seq`, `retained`, `truncated`, `levels`, `tags` |
| `clear <file.ring>` | Atomically resets `write_seq` to `0` after validating `STR_LOG1` header |

*(If the producer wraps around before the reader catches up, `strata log tail` emits a `ring_dropped` warning record.)*

### `STR_LOG1` Ring Binary Layout (backward-compatible)
- **64-byte cache-line-aligned header:** `+0` magic `0x31474F4C5F525453` (`"STR_LOG1"`), `+8` version (`1`), `+16` `slot_count` (power of 2), `+24` `slot_size` (`128`), `+32` monotonic atomic `write_seq`, `+40..63` reserved (`0`).
- **128-byte record:** `+0` `ts_ms`, `+8` `level` (`0=DEBUG, 1=INFO, 2=WARN, 3=ERROR, 4=OFF`), `+16` `has_val` (`0|1`), `+24` `val` (`i64`), `+32` `meta` (`bits 0..7 = msg_len`, `bits 8..15 = tag_len [0..24]`, `bit 16 = truncated`), `+40` UTF-8 payload (`88` B max: `msg` followed by `tag`). Legacy rings (`tag_len=0`, `truncated=0`) remain identical.

### Rotation & Tag API (`std.log`)
- File rotation: `open_file(path)`, `set_rotation(max_bytes, keep)` (`1..16` archives: `app.log` → `app.log.1` → … → `app.log.<keep>`), `rotate_now()`, `rotations()`, `close()`.
- Tags & filters: `set_tag(tag)`, `clear_tag()`, `debug_tag`..`error_tag`, `debug_tag_i64`..`error_tag_i64`, `allow_tag(tag)`, `mute_tag(tag)`, `reset_tag_filters()`.
- Non-destructive `attach_ring`: preserves existing valid `STR_LOG1` ring size instead of calling `ftruncate` under a live producer, and emits a release fence (`atomic.fence()`) before advancing `write_seq`.

### Example
```bash
./strata build --log-path=/tmp/app.ring --log-level=debug --log-size=64k --log-format=json app.core -o app
./app &
./strata log tail --last=20 /tmp/app.ring
./strata log tail --text --once /tmp/app.ring
```

---

## 4. DevSystem & Process Control Center (`strata dev`)

`strata dev` is the native zero-Python inspection, diagnostics, telemetry (`STR_DEV1` ring), replay, agent-tool, and supervised process-control interface.

### Endpoints (`strata dev api`)
| Command | Purpose |
| --- | --- |
| `strata dev api` | Emit JSON catalog of all 7 `strata.dev` endpoints and `dev proc` operations |
| `strata dev status [file] [--json]` | Project status (`engine: "native"`, `imports_std_log`, `std_dev_ring: true`) |
| `strata dev project [file] [--json]` | Symbol index for project / entry `.core` file |
| `strata dev check [file] [--json]` | Structured diagnostics JSON with layer, line/column, and suggestions |
| `strata dev proc <op> ...` | Process Control Center (11 ops below; sessions stored in `/tmp/strata-dev-sessions/*.ses`) |
| `strata dev events [--last=N] [--limit=N] [--type=T] [--json] <file.dev>` | Read `STR_DEV1` telemetry ring events (default `--limit=50`, max `500`) |
| `strata dev replay [--seek=N] [--limit=N] [--json] <file.dev>` | Inspect/seek checkpoint events (kind `8`) in a `STR_DEV1` ring |
| `strata dev agent [--tool=T] [--seek=N] [--last=N] [--limit=N] [--type=T] <file.dev>` | Agent-scoped read/diagnose tools (`list` [default], `summary`, `events`, `checkpoints`, `seek`) |

### `strata dev proc` — All 11 Operations
```bash
strata dev proc list
strata dev proc start <bin> [--session ID] [--prev BIN] [--profile control|observe] [--json]
strata dev proc attach <pid> [--session ID] [--profile observe|control] [--json]
strata dev proc status <session> [--json]
strata dev proc pause <session> [--json]      # SIGSTOP (19)
strata dev proc resume <session> [--json]     # SIGCONT (18)
strata dev proc stop <session> [--json]       # SIGTERM (15)
strata dev proc kill <session> [--json]       # SIGKILL (9)
strata dev proc restart <session> [--last-build] [--json]
strata dev proc detach <session> [--json]
strata dev proc dump <session> [--json]
```
- **Profiles (`v0.9.99`):** `--profile debug` = `-g`; `--profile release` (default) = stripped;
  `--profile hardened` = `--protect` **plus** `--emit-seccomp` and **no** debug info. Before this
  change `hardened` enabled `-g` and string obfuscation only, i.e. it added symbols instead of
  removing attack surface. `hardened` fails closed: if the reachable syscall set cannot be expressed
  as a static seccomp allowlist (dynamic syscalls in `core1`), the build is rejected.
  Because every ELF program now reads `getrlimit(RLIMIT_STACK)` once at startup for the stack
  guard (`v0.9.103`), the map every program reports — `xray --json`'s `"syscalls"`, the `verify`
  policy and the `--emit-seccomp` allowlist — contains `97`. The call happens before `main`, so it
  stays in the map even for programs that later turn the guard off with `thread_spawn`.
- **Safety:** `attach` verifies PID start ticks and refuses non-dumpable targets (`--protect` / `PR_SET_DUMPABLE=0` → `E_PROD_BINARY`). Sessions attached with `--profile observe` block mutating signals (`E_FORBIDDEN_PROFILE`). Subsequent ops always take `<session>`, never a raw PID.
- **Error codes:** `E_BAD_ARGS`, `E_BAD_PID`, `E_BAD_SESSION`, `E_NO_SESSION`, `E_NO_PROCESS`, `E_PROD_BINARY`, `E_FORBIDDEN_PROFILE`, `E_EXITED`, `E_BAD_OP`, `E_KILL_FAILED`.

### `STR_DEV1` Event Types (`--type=T`)
`program.start` (1), `program.exit` (2), `function.enter` (3), `function.exit` (4), `variable.write` (5), `branch.taken` (6), `log.emit` (7), `checkpoint` (8), `error.raise` (9), `memory.alloc` (10), `memory.free` (11).

---

## 5. Compiler Introspection (`strata xray`, `strata ir`, `strata check`)

### `strata xray` & `strata ir`
```bash
strata xray [file] [--layer core4|core3|core2|core1|core0] [--json]
strata ir   [file] [--layer core4|core3|core2|core1|core0]
```
- `strata xray` outputs human-readable layer metrics (or JSON with `--json`): function/table/buffer/struct counts, AVX2 `simd_vectorized` & `simd_diagnostics`, `.text`/`.rodata`/`.rwdata` byte sizes, total W^X ELF64 size, **`stack_max_bytes`**, `stack_unbounded`, `seccomp_enabled`, `recursive_functions`, **`capabilities`**, and **reachable syscall numbers** (plus static error-flow diagnostics).
- `strata ir` emits the structured JSON IR/layer report directly.

### `strata check`
```bash
strata check [file] [--warn-unused] [--stack-budget N] [--json]
```
Type-checks, validates effects/contracts, checks unused imports (`--warn-unused`), and enforces static stack budget (`--stack-budget N`) without writing a binary.

---

## 6. Security Policy, Fuzzing & Integrity (`strata verify`, `fuzz`, `sign`, `inspect`, `exec`)

### `strata verify`
```bash
strata verify [file|bin|suef] [--max-stack N] [--allow-caps C] [--require-seccomp] [--json]
```
Verifies W^X (zero `RWX` segments), reproducible SHA-256 (for `.core` sources), and `STRACAP\x01` policy on compiled ELF64 or SUEF v1 bundles:
- **`--max-stack N`** — fails if `stack_max_bytes > N` (`stack_max_bytes exceeds --max-stack`).
- **`--allow-caps C`** — comma-separated allowlist; valid capability names: **`io`, `mem`, `fs`, `net`, `proc`, `time`, `none`** (`capabilities exceed --allow-caps`).
- **`--require-seccomp`** — requires seccomp flag in `STRACAP` (`seccomp filter required (--require-seccomp)`).

### `strata fuzz`
```bash
strata fuzz <file> --fn <name> [--iters N] [--seed S] [--max-len L] [--out-crash P] [--json]
```
Generates and runs a coverage-guided fuzz harness calling `<name>` (`--fn` is **required**). Default crash artifact path: `/tmp/strata_fuzz_crash.bin`. JSON output reports `crash`, `execs`, `corpus`, `cov_probes` (plus `len`, `sig`, `exit_code` on crash).

### `strata sign` / `strata verify-sig`
```bash
strata sign <binary> [key] [--key <key>] [--json]
strata verify-sig <binary> [key] [--key <key>] [--json]
```
Computes/verifies symmetric **HMAC-SHA256** (RFC 4231) detached signatures (`<binary>.sig`) for trusted CI pipelines sharing a secret key (not asymmetric Ed25519 signing — see `strata pkg keygen` and [PACKAGES.md](PACKAGES.md) for Ed25519 registry signatures).

| Form | Behavior |
| --- | --- |
| `<binary>` only | signs/verifies with the **built-in default key** (`strata-default-signing-key`, a constant in `tools/strata_cli.core`) — integrity check against accidental modification only |
| `<binary> <key>` or `<binary> --key <key>` | both forms are equivalent and select a real secret; before `v0.9.99` the positional key was swallowed and `strata sign app.bin secret` failed with `cannot open binary` |
| `--json` | one JSON object on stdout (`{"ok":true,"command":"sign",...}`), errors as `{"ok":false,...,"error":"..."}` |

Signing proves **integrity** (the file is unchanged), not **authenticity** unless you pass your own `--key`; anyone with the repository knows the default key.

### `strata inspect` / `strata exec`
```bash
strata inspect <suef_binary> [--json]
strata exec <suef_binary> [args...]
```
Inspects SUEF v1 outer PE32+ / slice SHA-256 / W^X / `STRACAP` metadata, or executes the embedded Linux ELF64 slice in RAM via `memfd_create` + `execveat`.

---

## 7. Interactive Debugger, Docs, Benchmarks & REPL

### `strata debug` (`build/strata-debug`)
```bash
strata debug [file.core]
```
Zero-`libc` interactive source-level debugger supporting functions with recursion, `if/else`, `loop`, `return`, `print`, `exit`, and `i64` expressions:

| Command | Alias | Action |
| --- | --- | --- |
| `b <fn\|line\|0xaddr>` | — | Set software `INT3` (`0xCC`) breakpoint in native `ptrace` mode (`b <line>` in `--interp`) |
| `del <id>` / `info b` | — | Delete / list breakpoints (`ptrace`) |
| `c` | `continue` | Continue until next breakpoint, crash, or exit |
| `si` / `s` / `n` | `step` / `next` | Single instruction step (`si`) or line-level step (`s`/`n` via DWARF v4 `.debug_line`) |
| `r` | `regs` | Print x86-64 registers (`rip`, `rsp`, `rbp`, `rax`..`r9`) (`ptrace`) |
| `bt` | `backtrace` | Symbolic frame-pointer backtrace with `.symtab` + `.debug_line` (+ Core 6/7 `--linemap`) |
| `l` | `list` | Print source context around current line (`ptrace`) |
| `x/N 0xaddr` | — | Inspect `N` 64-bit words of target memory via `PTRACE_PEEKTEXT` |
| `syms` | — | List `.symtab` function symbols |
| `vars` / `p <var>` | `locals` / `print` | Variable inspection (`--interp` legacy Core 2 mode) |
| `q` | `quit` | Detach/terminate and exit debugger |

- **Compiled ELF64 `-g` debug info (`build/stratac`):** emits non-loaded `.symtab`, `.strtab`, DWARF v4 `.debug_line`, and `.shstrtab` (0 B overhead without `-g`; keeps `STRACAP\x01` at `EOF-72` and strict W^X `PT_LOAD` segments) — works directly with `nm`, `objdump -d -l`, `readelf -S / --debug-dump=decodedline`, `addr2line -f`, `gdb`, and `lldb`.
- **Automatic `ptrace` mode & Core 6/7 linemap:** `strata debug <file.core>` compiles via `stratac -g` (and `strata-c67 --linemap` for Core 6/7), runs under Linux `ptrace`, prints automatic crash reports (`SIGSEGV`/`SIGFPE`/`SIGILL`/`SIGABRT` + source context + symbolic `bt` + registers), and cleans up temp files on exit. Pass `strata debug <elf64_bin>` to attach directly or `--interp` for the legacy interpreter. *(Remaining roadmap: VS Code DAP adapter and non-Linux-x86_64 debugger targets.)*

### `strata doc`, `strata bench`, `strata repl`
- **`strata doc [file] [-o out.md]`** — extracts `///` and `//!` doc-comments into Markdown.
- **`strata bench [file] [--json]`** — compiles with `--bench` and runs built-in benchmark blocks.
- **`strata repl [--jit] [file]`** — native **REPL v4** (`build/strata-repl`, zero-libc, static W^X): full STRATA via incremental `stratac` + auto `strata-c67` lowering for Core 6/7 (`import std.*`, `f64`, `struct`, `enum`, `table`, `buf`, `match`, `class`, `interface`, `@shared`, `with`/`deinit`, `fused`), raw `termios` TTY line editor (`↑/↓` history, `←/→`, Home/End, Ctrl+A/E/U/K/L/D, Delete, Tab completion; clean pipe fallback), transactional rollback, `_` last result, `:load <f>` up to 256 KB, and `:help`, `:vars`, `:fns`, `:decls`, `:imports`, `:history`, `:save <f>`, `:time <code>`, `:type <expr>`, `:del <name>`, `:clear`, `:reset`, `:quit`. The legacy in-memory W^X JIT **REPL v3** (`--jit`, `stratac --repl`) was **removed in v0.9.1**: both entry points now print an explicit error and exit `2` (it cost 42.6 KB of the G7 budget, and REPL v4 supersedes it).

---

## 8. Build, Run & Project Flags Summary

```bash
strata <command> --help        # per-command usage (v0.9.99; also -h)
strata build [file] [-o out] [--target T] [--profile P] [--icon app.ico] \
    [--protect] [--emit-seccomp] [--stack-budget N] [--vulkan] [-g] [--log-*] [--json]
strata run [file] [--protect] [--emit-seccomp] [--stack-budget N] [--vulkan] [-g] [--log-*] [--json]
strata new <dir> [--json]
strata project [--json]
strata clean [--json]
strata features
```
Targets (`--target`): `linux-x86_64` | `windows-x86_64` | `universal-x86_64` | `linux-arm64` (experimental) | `android-arm64` (experimental) | `esp32-c3` (experimental) | `all`. Optional suffix `-debug`/`-release`/`-hardened`.

---

## 9. Remote / SSH Development

All 14 native toolchain binaries are pure terminal / `stdio` programs with zero `DISPLAY`/`WAYLAND`/`X11` dependencies:

- **VS Code Remote-SSH:** `editors/vscode/package.json` declares `"extensionKind": ["workspace"]` so `build/strata-lsp` (`JSON-RPC 2.0` over `stdio`) always runs on the remote host.
- **Vim / Neovim / `tmux`:** `editors/vim/`, `strata repl`, `strata debug`, `strata log`, and all 11 `strata dev proc` commands run headless (sessions in `/tmp/strata-dev-sessions/*.ses`).
- **Remote `strata-mcp`:** invoke directly over SSH `stdio`: `ssh user@host '/path/to/Strata/build/strata-mcp /path/to/Strata/build/strata'`.
- **Git over SSH (`strata fetch` / `strata pkg`):** accepts both `ssh://` URLs and SCP-style `git@host:org/repo.git` (with strict validation rejecting leading `-`, whitespace, shell metacharacters, and `..` path traversal). `strata-fetch` forwards only the allowlisted SSH environment (`HOME`, `USER`, `SSH_AUTH_SOCK`, `GIT_SSH_COMMAND`, `GIT_SSH`) into `git`. Note that `std/` does not yet include an in-language `std.ssh` or `std.tls` client library (only raw `std.net`).
- **Headless GUI / GPU:** `std.wayland` / `std.gfx` / `--tag gui` require Wayland/X11 (e.g. `waypipe` or `ssh -X`), whereas `--vulkan` compute runs headless if the remote host provides `libvulkan.so.1`.

---

## 10. Adapters, Core-Level Enforcer, IDE/Agent Ecosystem & Structured Diagnostics (`0.9.0`)

`make bootstrap` builds **14** zero-Python native binaries in `build/` (all verified by Golden Rule G2):
- **12 core toolchain binaries:** `strata`, `stratac`, `strata-exec`, `strata-pack`, `strata-doc`, `strata-mutate`, `strata-fetch`, `strata-debug`, `strata-pkg`, `strata-core-level`, `strata-c67`, and `strata-repl` (the first 9 are promoted to `bin/` on `make promote RELEASE=1`).
- **2 standalone protocol adapters (built in `build/`, checked by Golden Rule G2):** `strata-lsp` and `strata-mcp`.

### `strata core-level` / `build/strata-core-level` (Strict Onion Classifier & Enforcer)
```bash
strata core-level [--explain-core] [--check-imports] [--max-core=0..7] [--no-toml] [-I <dir>] [--json] <file.core>
```
- Modularized across `tools/strata_core_level.core` (`797` L), `tools/strata_core_level_patterns.core` (`290` L), and `tools/strata_core_level_rules.core` (`266` L; `23` `@mutate(100)` rules mirrored 1:1 with `tests/core_levels_mutate.core`).
- Emits JSON (`effective_core`, `effective_name`, `file_cap`, `toml_cap`, `cli_cap`, `effective_cap`, `features[]`, `imports[]`, `violations[]`) with diagnostic codes `E6000`–`E6007` (layer violation), `E6010` (onion import violation), and `E6900` (non-goal). See [CORE_LEVELS.md](CORE_LEVELS.md).

### `build/strata-lsp` (Language Server Protocol, JSON-RPC 2.0)
```bash
build/strata-lsp [--stdio] [path/to/strata]
```
- `serverInfo`: `{"name":"strata-lsp","version":"0.9.0"}`; `tools/strata_lsp.core` + `strata_lsp_io.core`, `strata_lsp_sym.core`, `strata_lsp_ws.core` (256 KiB streaming output, 8-slot open-document cache).
- **14 LSP capabilities:** `textDocumentSync` (`openClose`, full sync, `save` + `didClose` clear), `publishDiagnostics` (token range, `code`, `(hint: ...)`, **plus live `source: "strata-core-level"` diagnostics for `E6000`–`E6010` / `E6900`**), `codeAction` (one-click `"Replace with '...'"` quick fixes), `hover` (local + 72 `std.*` `///` docs + `@attrs` + built-ins), `completion` (`.` and `@` triggers), `signatureHelp` (`(`, `,`), `definition` (local, `std/*.core`, `import`), `references`, `workspace/symbol`, `documentSymbol`, `documentHighlight`, `rename` (`prepareProvider`), `formatting`, `foldingRange`, `semanticTokens/full` (14 token types).
- **Editor plugins:** full zero-dependency **VSCode extension** ([`editors/vscode/`](../editors/vscode/), `build_vsix.sh` / `build_vsix.bat` → `.vsix`, Test Explorer, CodeLens, 19 commands, tasks, 27 snippets) and **Vim 8/9 + Neovim 0.9–0.11 plugin** ([`editors/vim/`](../editors/vim/), native Lua LSP, `vim-lsp`/`yegappan/lsp`/`ALE` bridges, `:compiler strata`, indent, folding, 20 snippets). See [`editors/README.md`](../editors/README.md).
- **Windows `x86_64` `.bat` scripts (zero-Python CMD equivalents):** `strata.bat` (CLI wrapper), `scripts/bootstrap.bat` (fixed-point self-host into `build\win\*.exe`), `install.bat`, `scripts/test.bat`, `tests/test_core_levels.bat`, `tests/test_c67.bat`, `scripts/bench_real.bat`, `pack_repo.bat`, and `editors/vscode/build_vsix.bat`.

### `build/strata-mcp` (Model Context Protocol, `2024-11-05`)
```bash
build/strata-mcp [--allow-build] [path/to/strata]
```
- `serverInfo`: `{"name":"strata-mcp","version":"0.9.0"}`.
- Exposed tools (`tools/list` / `tools/call`):
  - `strata_features` — returns `./strata features` JSON manifest
  - `strata_check` (`{file}`) — type-check and return structured JSON diagnostics
  - `strata_xray` (`{file}`) — inspect lowering, memory layout, stack & SIMD JSON
  - `strata_test` (`{file}`) — run native tests in a `.core` file via JSON Protocol
  - `strata_build` (`{file, out}`) — **disabled by default**; enabled only with `--allow-build` (validates safe `.core` input and output paths)

### Structured Compiler Diagnostics (`compiler/src/31_diag.core`)
`stratac --check --json` (and `strata check/build/bench/verify/run --json` on failure) emit structured JSON with `code`, `file`, `line`, `col`, `error`, `snippet`, and optional Levenshtein `"did you mean"` `hint`:

| Code | Category |
| --- | --- |
| `E1001` | Syntax error / unexpected token / unclosed delimiter (with opening line hint) |
| `E2001` | Undeclared variable (with typo suggestion) |
| `E2002` | Undefined function (or `@must_close` violation) |
| `E2003` | Unknown field, table column, module member, or method |
| `E2004` | Wrong argument count (expected vs got) |
| `E2005` | Type mismatch (includes module alias prefix for nominal handles) |
| `E2006` | Import resolution error |
| `E2008` | Scope nesting depth exceeded (`>= 32`) |

---

## 10. Known Minor CLI Help & Diagnostic Quirks (`0.9.0`)

- `strata dev --help` exits with `error: unknown command or missing source file` instead of usage; run **`strata dev api`** to list endpoints.
- `strata log` provides `tail` only (there is no `strata log dump` subcommand — use `strata log tail --once <file.ring>`).
- `strata run` does not currently forward runtime CLI arguments (e.g. `--play`, `--no-files`, `--out-dir`, or `-- ...`) to the compiled program; compile with `./build/stratac <file> <out>` and invoke `<out>` directly when passing runtime flags.
- `build/strata-mutate --help` omits `--only-annotated` from its usage line, though the flag is implemented.
- On compile failure in `strata build`/`bench`/`verify`/`run --json`, forwarded `stratac --check --json` diagnostics report `"command": "check"` verbatim.
