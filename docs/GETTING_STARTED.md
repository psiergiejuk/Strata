# Getting Started with STRATA

This guide takes you from cloning the repository to running, testing, debugging, cross-compiling (including Windows `.exe` icons and 1-file SUEF v1 binaries), and verifying your first STRATA applications — with **zero Python runtime** and **zero `libc` dependency**.

---

## 1. Prerequisites

| Requirement | Notes |
| --- | --- |
| **OS / CPU** | Linux `x86_64` (primary host) or Windows `x86_64` (native PE32+ toolchain via `bin\win\*.exe` + `.bat` scripts) |
| **Build tools** | Linux: POSIX `sh`, `make`, coreutils (`cmp`, `mv`, `od`, `sha256sum`); Windows: standard `cmd.exe` (`scripts\bootstrap.bat`) |
| **Verification (optional)** | `readelf` (binutils) for `scripts/check_golden.sh` G2 W^X / zero-`libc` checks |
| **GPU compute (optional)** | `libvulkan.so.1` + Vulkan ICD when using opt-in `--vulkan` |
| **GUI runtime (optional)** | Wayland compositor (`wl_shm`) on Linux, or Windows for Win32 GUIs; headless `gui_test` works everywhere without a display |
| **Python / LLVM / MinGW / C compiler** | **Not required** to build, test, or run STRATA programs |

---

## 2. Clone & Bootstrap the Native Toolchain

Official self-hosted seed binaries are checked into `bin/` (note: if your checkout's `bin/` predates a tool, `make bootstrap` always rebuilds all **9** native binaries into `build/`):

```bash
git clone https://github.com/psiergiejuk/Strata.git
cd Strata

# 3-stage self-hosted fixed-point build (seed -> stratac0 -> stratac1 -> stratac.tmp, bit-exact cmp)
make bootstrap

# Verify all 41 zero-Python native test groups + Golden Rules (9/9)
./scripts/test.sh
```

**If `make bootstrap` dies on a cascade of `undeclared variable` errors, the seed is stale, not the
source.** Check that first — it costs one second instead of a 3 000-line log:

```bash
# preflight: can bin/stratac still compile today's source? (exit 0 = yes, 3 = stale, 2 = dead)
sh scripts/bootstrap_diag.sh seedcheck bin/stratac build/stratac_all.core
```

`exit 3` prints `error: STALE SEED — … cannot compile the current source` with the sizes and
SHA-256 of both the seed and the source plus the fix (`./build/stratac` → `bin/stratac`);
`exit 2` prints `error: SEED BINARY IS UNUSABLE` when the seed cannot compile even a three-line
program. During `make bootstrap` the same classification runs automatically when `stage1` fails.

After bootstrapping, `build/` holds all 9 zero-`libc` W^X binaries:

- `build/strata` — CLI driver (`./strata` invokes it automatically)
- `build/stratac` — Stage 2 self-hosted compiler, PE32+, experimental `--arm64`
- `build/strata-pkg` — `.spkg` package manager & registry client
- `build/strata-fetch` — `path`/`git` dependency fetcher & `strata.lock` verifier
- `build/strata-pack` — SUEF v1 universal packer & HMAC-SHA256 signer/verifier
- `build/strata-exec` — SUEF v1 Linux `binfmt_misc` loader & inspector
- `build/strata-mutate` — mutation tester (`@mutate(N)`)
- `build/strata-debug` — interactive native debugger
- `build/strata-doc` — Markdown doc generator

Check what your toolchain supports in machine-readable form:

```bash
./strata --version
./strata features
```

### Windows `x86_64` (`cmd.exe`)

Native Windows PE32+ seed binaries are checked into `bin\win\` (`stratac.exe`, `strata-c67.exe`, `strata-core-level.exe`, `strata-doc.exe`, `strata-pack.exe`), paired with `.bat` scripts matching the Linux workflow (zero Python, zero MinGW/LLVM):

```bat
git clone https://github.com/psiergiejuk/Strata.git
cd Strata

:: Self-hosted fixed-point bootstrap into build\win\*.exe
scripts\bootstrap.bat

:: Run, build, or test natively on Windows
strata.bat run examples\hello.core
strata.bat build examples\hello.core -o hello.exe
scripts\test.bat

:: Optional: install binaries + strata.bat to %LOCALAPPDATA%\Strata\bin
install.bat
```

---

## 3. Your First Program

Create `hello.core`:

```strata
fn greet(who: []u8) {
    print("Hello, {who}!")
}

greet("STRATA")
```

*(Omitting `exit(0)` is valid — STRATA inserts an implicit `exit(0)` at the end of top-level code.)*

Run, build, type-check, and inspect the lowering pipeline:

```bash
./strata run hello.core
./strata build hello.core -o hello && ./hello
./strata check --warn-unused hello.core
./strata xray hello.core --all
./strata verify hello --json
```

If you want debug symbols, bounds checks (`-g`), scope-arena `0xDD` poisoning, and Error Return Trace:

```bash
./strata build -g hello.core -o hello_dbg
./strata debug examples/fib.core
```

---

## 4. Creating a Project (`strata new` & `strata.toml`)

Inside a project directory, commands pick up `strata.toml` automatically (you can omit file arguments):

```bash
./strata new my_app
cd my_app
../strata check --json
../strata test --json
../strata build --json
../strata run
../strata clean --json
```

A full `strata.toml` supports `[project]`, `[build]`, `[quality]`, `[dependencies]`, and `[registry]`:

```toml
[project]
name = "my_app"
version = "0.1.0"
entry = "main.core"

[build]
target = "linux-x86_64"      # or windows-x86_64 | universal-x86_64 | linux-arm64 | all
output_dir = "build"
icon = "assets/app.ico"      # optional: Windows PE32+ & SUEF v1 .rsrc icon
debug = false
protect = false

[quality]
min_mutate_score = 100

[dependencies]
# Registry package (SemVer 2.0.0 range, resolved by `strata sync` / `strata-pkg`)
# mathx = "^1.2.0"
# Local path or pinned git dependency (`strata fetch` / `strata sync`)
# helper = { path = "../helper" }
```

See [PACKAGES.md](PACKAGES.md) for registry deployment, SemVer ranges, caching, and HMAC-SHA256 index signing.

---

## 5. Interactive Native REPL v4

On Linux `x86_64`, `./strata repl` launches the standalone native **REPL v4** (`build/strata-repl`, zero `libc`, static W^X): full Core 0..7 via incremental `stratac` + automatic `strata-c67` lowering, raw `termios` line editing (`↑/↓`, `←/→`, Home/End, Ctrl shortcuts, Tab completion), rollback on error, and 256 KB `:load`:

```bash
./strata repl
# Preload a script:
./strata repl examples/fib.core
```

The legacy in-memory W^X JIT **REPL v3** (`./strata repl --jit`, `./build/stratac --repl`) was removed in
`v0.9.1` — both now print an explicit error and exit `2`. REPL v4 replaces it and shares no code with it.

Useful REPL v4 commands: `:help`, `:vars`, `:fns`, `:decls`, `:imports`, `:history`, `:save <file>`, `:load <file>`, `:time <code>`, `:type <expr>`, `:del <name>`, `:clear`, `:reset`, `:quit`.

---

## 6. Testing, Coverage, Mutation & Verification

Write tests directly in `.core` files (tests emit **0 bytes** in production builds):

```strata
@mutate(100)
fn is_adult(age: i64) -> i64 {
    if age >= 18 { return 1 }
    return 0
}

test "is_adult boundary" {
    assert(is_adult(17) == 0)
    assert(is_adult(18) == 1)
    assert(is_adult(25) == 1)
}
```

Run tests, coverage, mutation analysis, and workspace-wide checks:

```bash
./strata test my_app.core
./strata test --coverage --json my_app.core
./strata test --full my_app.core              # coverage + branches + @mutate
./strata test --all --coverage                # full workspace (120 files, 414 discovered tests; see local environment for socket availability)
./strata core-level --check-imports -I . my_app.core
./strata test --tag gui tests/std/test_gfx.core
./strata test --exclude-tag integration --filter boundary tests/mutation_smoke.core
./strata mutate --json my_app.core
```

Enforce static stack budgets, syscall allowlists, seccomp emission, and fuzzing:

```bash
./strata build --stack-budget 16384 --emit-seccomp app.core -o app
./strata verify app --max-stack 16384 --allow-caps io,mem --require-seccomp --json
./strata fuzz my_app.core --fn parse_input --iters 1000
```

---

## 7. Cross-Compiling, Icons & Universal SUEF v1 Binaries

STRATA cross-compiles to Windows PE32+ without LLVM, MinGW, or Wine:

```bash
# Windows x86-64 PE32+
./strata build --target windows-x86_64 examples/hello.core -o hello.exe

# Windows PE32+ with embedded .rsrc icon (.ico: 1..32 images, <= 512 KB, BMP/DIB or PNG)
./strata build --target windows-x86_64 --icon app.ico examples/hello.core -o hello.exe

# 1-file Universal Linux + Windows x86-64 SUEF v1 binary (with PE32+ icon)
./strata build --target universal-x86_64 --icon app.ico examples/hello.core -o hello_uni.exe
./strata inspect hello_uni.exe --json

# Build both Linux ELF64 and Windows PE32+ (icon applied to .exe only)
./strata build --target all --icon app.ico examples/hello.core -o hello

# Experimental linux-arm64 (EM_AARCH64) subset
./strata build --target linux-arm64 examples/hello.core -o hello_arm64
```

On Linux, install the optional `binfmt_misc` loader to execute SUEF v1 binaries directly:

```bash
sudo ./scripts/install-binfmt.sh
```

> **Note on `--icon` on Linux:** Linux ELF64 has no OS-standard embedded icon section; passing `--icon` with `linux-x86_64` still validates the `.ico` file and prints a note to `stderr` (`ignored for ELF64; use a .desktop file on Linux`).

---

## 8. Packages & Opt-In Vulkan Compute

Install and inspect `.spkg` packages:

```bash
./strata search mathx --registry https://packages.example.com
./strata add mathx@^1.2.0 --registry https://packages.example.com
./strata sync --frozen --offline   # deterministic build from cache + strata.lock
./strata tree
./strata cache list
```

Enable optional GPU compute (links `libvulkan.so.1`; default builds stay 100% static and `PT_INTERP`-free):

```bash
./strata run --vulkan examples/vulkan_bench.core
./strata test --vulkan tests/std/test_vulkan.core
```

---

## 9. Editor Setup

- **Vim:**
  ```bash
  mkdir -p ~/.vim/pack/local/start
  ln -sf "$(pwd)/editors/vim" ~/.vim/pack/local/start/strata
  ```
- **VS Code:**
  ```bash
  ln -sf "$(pwd)/editors/vscode" ~/.vscode/extensions/strata-lang
  ```

---

## 10. Troubleshooting

| Symptom | Cause & Fix |
| --- | --- |
| `error: '--target universal-x86_64' requires build/strata-pack` | Run `make bootstrap` to build all 9 companion binaries into `build/`. |
| `stratac: failed to open --icon file` or `invalid .ico header` | Only `.ico` (`type=1`, not `.cur`), 1–32 images, `<= 524,288` bytes are accepted. Convert PNGs to `.ico` externally first. |
| `error: unsupported member access (cross-module table/var or unknown struct 'net')` | `stratac` does not yet read `const` values from imported modules (`net.POLLIN`). Pass integer literals directly. |
| `stratac: error: cannot open output file` | The output image is streamed to disk in 256 KiB windows (`v0.9.25`); check the target directory exists and is writable. The old `PE32+ output exceeds 2 MB buffer` error is gone — the image buffer is no longer a fixed 2 MiB window. |
| `strata.toml uses [package], expected [project]` | Rename `[package]` to `[project]` in `strata.toml`. |
| `GOLDEN FAIL` from `./scripts/check_golden.sh` | Check G1–G9 rules (no Python in runtime/CI/scripts, static W^X binaries, `features` JSON synced with `std/*.core`, file/fn size ratchets, size budgets, valid doc links). |

---

## Next Steps

- Walk through hands-on examples in [TUTORIAL.md](TUTORIAL.md)
- Look up exact syntax, types, and limits in [LANGUAGE_REFERENCE.md](LANGUAGE_REFERENCE.md)
- Browse all 72 modules in [STDLIB_REFERENCE.md](STDLIB_REFERENCE.md)
- Check Core 0–7 strict onion rules and `strata core-level` in [CORE_LEVELS.md](CORE_LEVELS.md)
- Look up every CLI tool (`test`, `log`, `dev`, `xray`, `ir`, `verify`, `fuzz`, `mutate`, `debug`) in [TOOLS_REFERENCE.md](TOOLS_REFERENCE.md)
- Check target & feature support in [COMPATIBILITY.md](COMPATIBILITY.md)
- Read compiler internals in [ARCHITECTURE.md](ARCHITECTURE.md)
