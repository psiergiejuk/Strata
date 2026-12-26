# STRATA Package Manager (`.spkg` & Static Registry)

STRATA ships a pure-STRATA, zero-`libc`, zero-Python native package manager (`build/strata-pkg` / `bin/strata-pkg`, backed by `std.spkg` and dispatched automatically by `strata`). It manages local `path` dependencies, `git` dependencies, and deterministic `.spkg` binary archives hosted on any static HTTP/HTTPS server (such as **Alwaysdata**, GitHub Pages, S3/R2, or `file://`).

---

## Quick Start

```bash
# 1. Pack a library directory into a deterministic .spkg archive
./strata pkg pack ./mathx -o dist/packages/mathx-1.2.0.spkg --desc "Fast integer math"

# 2. Build a static registry index.json (optionally signed with Ed25519 or HMAC-SHA256)
./strata pkg index dist/packages -o dist/index.json \
    --base-url "https://packages.example.com/packages/" \
    --key-file ~/.config/strata/registry.key

# 3. Search, add, sync, inspect, and run in an app project
./strata search mathx --registry https://packages.example.com --key-file ~/.config/strata/registry.key
./strata add mathx@^1.0.0 --registry https://packages.example.com --key-file ~/.config/strata/registry.key
./strata sync --key-file ~/.config/strata/registry.key
./strata list
./strata run
```

---

## CLI Command Reference

All commands support `--json` (unified STRATA JSON Protocol, `schema_version: "1.0"`, `ok`, `command`).

| Command | Description |
| :--- | :--- |
| `strata pkg pack <dir> [-o out.spkg] [--name N] [--version V] [--desc D] [--json]` | Pack a project directory into a deterministic `.spkg` archive. Defaults `name`/`version` from `<dir>/strata.toml`. |
| `strata pkg unpack <file.spkg> <dest_dir> [--sha256 HEX] [--json]` | Verify internal integrity trailer (and optional outer SHA-256) and extract safely into `<dest_dir>`. |
| `strata pkg inspect <file.spkg> [--json]` | Verify integrity and print embedded metadata JSON, file count, archive byte size, and SHA-256. |
| `strata pkg index <spkg_dir> [-o index.json] [--base-url URL] [--registry NAME] [--key-file F] [--json]` | Scan `<spkg_dir>/*.spkg`, sort deterministically by `(name, semver)`, stream `index.json` atomically, and optionally write `<out>.sig`. |
| `strata search [query] [--registry URL] [--key-file F] [--json]` | Fetch `index.json` (verifying `.sig` if a key is provided) and filter packages case-insensitively by `name` or `description`. |
| `strata add <name>[@<req>] [--path P \| --git URL [--rev R] \| --registry URL] [--key-file F] [--no-verify] [--json]` | Validate name and SemVer range requirement, optionally verify availability in the configured registry (`--no-verify` skips online check), and write entry to `strata.toml`. |
| `strata remove <name> [--json]` | Remove `<name>` from `strata.toml`, delete `.strata/deps/<name>`, and prune `<name>` from `strata.lock` atomically. |
| `strata sync [--frozen] [--offline] [--registry URL] [--key-file F] [--json]` | Resolve direct + transitive dependencies, verify SHA-256, populate cache and `.strata/deps/`, and stream deterministic `strata.lock`. |
| `strata update [pkg] [--registry URL] [--key-file F] [--json]` | Re-resolve all dependencies (or a single named package, including transitive ones) against the registry within `strata.toml` constraints and update `strata.lock`. |
| `strata list [--json]` / `strata tree [--json]` | Display resolved dependencies from `strata.lock` (or unlocked `strata.toml` entries), marking transitive entries (`|- `). |
| `strata cache [path\|list\|clean] [--json]` | Print cache path, count/bytes of cached `.spkg` archives, or delete cached `.spkg` and leftover `.tmp.*` files. |

Notes:
- `--frozen` requires an existing `strata.lock` and checks that every locked version still satisfies its `strata.toml` constraint without modifying `strata.lock`.
- `--offline` resolves strictly from `strata.lock` and the local cache; it fails on unpinned registry dependencies, missing cache blobs, or `git` dependencies.
- `strata fetch` remains available for legacy `path`/`git`-only workflows (`strata-fetch`).

---

## Manifest (`strata.toml`) & Version Constraints

```toml
[project]
name = "my_app"
version = "0.1.0"
entry = "main.core"

[registry]
url = "https://packages.example.com/index.json"

[dependencies]
# Registry shorthand & SemVer 2.0.0 ranges
mathx = "^1.2.0"
fmtkit = "~2.1.0"
parser = ">=1.0.0 <2.0.0"
pinned = { version = "=1.4.2", registry = "https://alt.example.com/index.json", sha256 = "<64-hex>" }

# Local path dependency
shared = { path = "../shared" }

# Git dependency (hardened clone/checkout)
netutil = { git = "https://github.com/example/netutil.git", rev = "main" }
```

### Registry URL Resolution Order

1. `--registry URL` CLI flag
2. `STRATA_REGISTRY` environment variable
3. `[registry] url = "..."` in `strata.toml`

### SemVer 2.0.0 Ordering & Range Syntax (`std.spkg`)

`spkg.cmp_semver` implements SemVer 2.0.0 precedence:
- Numeric core comparison: `MAJOR.MINOR.PATCH`
- Prerelease identifiers (`-alpha.1 < -alpha.beta < -beta.2 < -beta.11 < -rc.1 < release`)
- Build metadata (`+build.123`) is ignored for ordering

Supported requirement clauses (space- or comma-separated **AND** conjunctions):
- `""`, `"*"`, `"latest"` — highest **stable** version (skips prereleases)
- `=1.2.3` or `1.2.3` — exact version match
- `^1.2.3` — compatible range: `>=1.2.3 <2.0.0` (`^0.2.3` -> `<0.3.0`, `^0.0.3` -> `<0.0.4`)
- `~1.2.3` — patch range: `>=1.2.3 <1.3.0`
- `>=`, `<=`, `>`, `<` — inclusive/exclusive bounds

Prerelease rules:
- Prereleases are **never** matched unless the requirement itself explicitly includes a prerelease tag (e.g. `^1.2.1-alpha.0`).
- Upper bounds on caret/tilde ranges reject prereleases of the next incompatible release (e.g. `^1.0.0` rejects `2.0.0-alpha.1`).

---

## Transitive Dependency Resolution & CLI Forwarding

During `strata sync` and `strata update`, `strata-pkg` performs a breadth-first walk (BFS) over each resolved dependency's `strata.toml` `[dependencies]` table:

- **Relative `path` dependencies** declared inside a dependency are resolved relative to that dependency's directory.
- **Registry inheritance:** transitive registry dependencies without an explicit `registry = "..."` inherit the parent dependency's registry URL.
- **Cycle detection:** rejects both direct self-dependencies and indirect cycles (e.g. `root -> a -> b -> a`).
- **Conflict detection:** rejects incompatible source kinds (`path` vs `git` vs `registry`), conflicting `path`/`git` targets, or resolved registry versions that fail another dependent's SemVer constraint.
- **Automatic compiler forwarding:** `strata` reads `strata.toml`, `strata.lock`, and `.strata/deps/` and passes `--dep <name>=<dir>` for both direct and transitive dependencies when invoking `stratac` (`build`, `run`, `test`, `check`, etc.).

---

## Lockfile (`strata.lock`)

`strata.lock` is written deterministically (lexicographically sorted by dependency name) via a PID-scoped temporary file (`strata.lock.tmp.<pid>`) and atomic `rename(2)`, streaming each entry so output is not constrained by the 16 KB shared JSON buffer.

- `schema_version`: `"2.0"` when at least one registry dependency exists, `"1.0"` otherwise.
- Each entry records `"source"` (`"path"`, `"git"`, or `"registry"`), `"sha256"`, source-specific fields (`"path"`, `"git"`+`"rev"`, or `"version"`+`"registry"`+`"url"`), and `"transitive": true` when resolved transitively.

---

## `.spkg` Binary Archive Format (`std.spkg`)

`std.spkg` streams directly over file descriptors (`@no_alloc`, zero external `tar`/`gzip`):

| Section | Size | Description |
| :--- | :--- | :--- |
| Magic header | 8 bytes | `"STRSPKG\x01"` |
| Metadata length + JSON | `u32` LE + N bytes | `{"name":"...","version":"...","description":"..."}` |
| File count | `u32` LE | Number of packed entries (sorted deterministically) |
| Entries (repeated) | variable | `path_len` (`u16` LE), `mode` (`u32` LE), `size` (`u64` LE), UTF-8 relative path, raw file bytes |
| Integrity trailer | 32 bytes | Raw SHA-256 digest of all preceding bytes |

Included files:
- `strata.toml`, `README.md`, `LICENSE`, `LICENSE.md`, `CHANGELOG.md`, and `*.core` files.
- Skips `.git`, `.strata`, `build`, `dist`, `node_modules`, `__pycache__`, symlinks, and hidden dotfiles.
- Unpacking validates `valid_rel_path` on every entry (rejecting leading `/`, `\`, `..` segments, empty paths, and NUL bytes) and verifies both the internal trailer SHA-256 and any expected outer archive SHA-256.

Archive payloads are currently **uncompressed** raw bytes (compression is planned for a future round).

---

## Static Registry `index.json` & Ed25519 / HMAC-SHA256 Signing

`strata pkg index` emits `schema_version: "1.0"`:

```json
{
  "schema_version": "1.0",
  "registry": "strata-registry",
  "packages": [
    {
      "name": "mathx",
      "version": "1.2.0",
      "description": "Fast integer math",
      "file": "mathx-1.2.0.spkg",
      "url": "https://packages.example.com/packages/mathx-1.2.0.spkg",
      "sha256": "<64-lower-hex>",
      "size": 1024
    }
  ]
}
```

### Optional Detached Signature (`index.json.sig`)

Generate an **Ed25519 (RFC 8032)** keypair for public registries:

```bash
./strata pkg keygen ./registry_key
# creates ./registry_key.key (0600, ed25519-priv:<64-hex>) and ./registry_key.pub (ed25519-pub:<64-hex>)
```

Pass `--key-file <file>` (or set `STRATA_INDEX_KEY_FILE=<file>`) to sign on `strata pkg index` and verify on `search`, `add`, `sync`, and `update`:

- **Asymmetric Ed25519 (recommended for public registries):** computed natively in `std.crypto` (zero-libc, constant-time, RFC 8032 §5.1.7 canonical `S < L` check). Sign with `ed25519-priv:<64-hex>` → emits `ed25519:<128-lower-hex>\n`. Verify with `ed25519-pub:<64-hex>` (or `ed25519-priv:`). Downgrade to `hmac-sha256:` is rejected when an Ed25519 key is configured, and signing with an `ed25519-pub:` key is rejected.
- **Symmetric HMAC-SHA256 (internal/closed CI):** RFC 2104 HMAC-SHA256 over `std.sha256` (`hmac-sha256:<64-lower-hex>\n`, constant-time compare).
- Trailing `\r`/`\n` in the key file are stripped automatically.

---

## Deploying a Static Registry on Alwaysdata

A static registry needs no database or backend daemon — only static file hosting over HTTPS:

```text
www/
├── index.json
├── index.json.sig        # optional (if using --key-file)
└── packages/
    ├── mathx-1.0.0.spkg
    └── mathx-1.2.0.spkg
```

1. **Pack and index locally:**
   ```bash
   mkdir -p dist/packages
   ./strata pkg pack ./mathx -o dist/packages/mathx-1.2.0.spkg --desc "Fast integer math"
   ./strata pkg index dist/packages -o dist/index.json \
       --base-url "https://<your-domain>/packages/" \
       --key-file ~/.config/strata/registry.key
   ```
2. **Upload over SFTP/SSH/rsync** (keep `registry.key` private — never upload it to `www/`):
   ```bash
   rsync -av dist/ <user>@ssh-<user>.alwaysdata.net:www/
   ```
3. **Configure HTTPS** in the Alwaysdata admin panel (static site pointing at `www/`, TLS enabled).
4. **Consume from projects:**
   ```toml
   [registry]
   url = "https://<your-domain>/index.json"

   [dependencies]
   mathx = "^1.0.0"
   ```
   ```bash
   STRATA_INDEX_KEY_FILE=~/.config/strata/registry.key ./strata sync
   ```

---

## Cache & Atomic File Handling

- **Cache directory resolution order:**
  1. `$STRATA_HOME/cache/spkg`
  2. `$HOME/.strata/cache/spkg`
  3. `/tmp/strata_cache/spkg`
- Downloaded archives are saved to a PID-scoped temporary file (`.tmp.<pid>.spkg`) inside the cache directory, SHA-256 verified against `index.json` / `strata.lock`, and moved into `<cache>/<sha256>.spkg` via `rename(2)` (copy + unlink fallback across filesystems).
- `index.json`, `index.json.sig`, `strata.toml`, and `strata.lock` all write to PID-scoped `.tmp.<pid>` files before atomic `rename(2)`.
- `strata cache clean` removes cached `*.spkg` archives and any stale `.tmp.*` files.

---

## Transport & Security Model

- `file://...` — direct local copy (no subprocess).
- `http://ip:port/...` — direct `std.net` HTTP/1.0 GET (falls back to `curl` for hostnames/redirects).
- `https://...` — `curl` via `execve` with `--proto =https --tlsv1.2` and strict URL validation.
- `git` — `git clone` with `-c protocol.ext.allow=never`, `-c core.symlinks=false`, and `--` separator.
- **Integrity:** every `.spkg` archive is verified twice (SHA-256 against `index.json`/`strata.lock` plus internal `.spkg` trailer SHA-256).
- **Asymmetric Ed25519 vs. HMAC-SHA256:** use `strata pkg keygen` + **Ed25519** (`ed25519-priv:` on the publisher, `ed25519-pub:` on clients) for public registries so verifiers cannot forge signatures. Symmetric **HMAC-SHA256** remains supported for closed/internal CI workflows.

---

## Static Limits & Future Work

Current verified static limits (zero heap allocations):

| Limit | Value | Location |
| :--- | :--- | :--- |
| Max direct + transitive deps | `64` | `tools/strata_pkg.core`, `tools/strata_cli.core` |
| Max `--dep` entries accepted by compiler | `32` (`8 KB` buffer) | `compiler/src/00_state.core`, `70_main.core` |
| Max transitive BFS depth | `8` | `tools/strata_pkg.core` |
| Max packages parsed from `index.json` | `256` | `tools/strata_pkg.core` |
| Max `index.json` fetch / sign size | `256 KB` | `tools/strata_pkg.core` |
| Max `strata.lock` read size | `64 KB` (`32 KB` in CLI forwarder) | `tools/strata_pkg.core`, `tools/strata_cli.core` |
| Max `strata.toml` read size | `32 KB` (`16 KB` per transitive dep) | `tools/strata_pkg.core` |
| Max files per path/git tree hash | `512` | `tools/strata_pkg.core` |

Planned future improvements (not yet implemented):
- Archive compression (e.g. deflate/zstd) inside `.spkg` v2.
- Windows native backend for `strata-pkg` / `std.spkg`.
- Built-in `strata pkg publish` (`scp`/`rsync` helper for Alwaysdata-style static hosts).
- Consolidating `tools/strata_fetch.core` into `tools/strata_pkg.core`.
