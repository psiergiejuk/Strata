# Security Policy — STRATA

STRATA ships a self-hosted compiler, a standard library, a package manager/registry client, a
one-file universal binary format (SUEF v1) and a `binfmt_misc` execution hook. All of those are in
scope for security reports.

## Reporting a vulnerability

Please **do not open a public issue** for anything that can be exploited. Use GitHub's private
vulnerability reporting on `psiergiejuk/Strata` ("Security" → "Report a vulnerability"), or email
the maintainer address listed on the GitHub profile.

Include: affected version (`strata --version` / `./strata features`), the `.core` file or binary that
triggers it, expected vs. actual behaviour, and platform/target (`linux-x86_64`, `windows-x86_64`,
`linux-arm64`, `android-arm64`, `esp32-c3`).

| Stage | Target |
| --- | --- |
| Acknowledgement | 7 days |
| Triage + severity + workaround | 14 days |
| Fix in `main` + `CHANGELOG.md` entry | 30 days for High/Critical |

## Supported versions

Only the tip of `main` and the latest tagged release receive fixes. The checked-in `bin/` seeds are
frozen between releases; `make bootstrap` always rebuilds the toolchain from `compiler/src/*.core`.

## Threat model notes (deliberate design, not vulnerabilities)

* **`strata run` has no sandbox.** Running a `.core` file executes native code with the privileges of
  the invoking user. Isolation is opt-in and static: `--emit-seccomp` (allowlist built from the
  reachable syscalls), `--stack-budget N`, `strata verify --allow-caps`, `--profile hardened`.
  Do not run untrusted `.core` sources outside a container/VM.
* **SUEF v1 `strata-exec` verifies integrity, not authorship.** The embedded slice is SHA-256 checked
  against the trailer stored in the *same file*, so a modified bundle with a recomputed trailer
  passes. Authenticity requires a detached signature (`strata sign` / `verify-sig`) verified out of band.
* **`sign` is HMAC-SHA256 by default.** A symmetric key cannot prove authorship to a third party:
  whoever can verify can also forge. Use `ed25519-priv:<hex>` keys for anything that leaves your CI.
* **`scripts/install-binfmt.sh` registers a system-wide rule** (root) that executes any file whose
  header starts with `STRATA\x01\x00` through `/usr/local/bin/strata-exec`. Install it only on
  machines where you accept that; uninstall with `--uninstall`.
* **Registry trust is first-use.** `strata.lock` pins SHA-256 for every dependency, `--frozen` and
  `--offline` work, but the first resolution of `rev = "main"` is unauthenticated. Pin a commit.
* **Obfuscation is not encryption.** `--protect` XOR-obfuscates string literals and sets
  `PR_SET_DUMPABLE=0`; it does not protect secrets against a local attacker.

## Hardening checklist for users

1. `make bootstrap` instead of running a stale `bin/` seed (`./strata --version` must match `main`).
2. Build release artefacts with `--profile hardened` and check them with `strata verify --require-seccomp`.
3. Keep `bin/` and GitHub Release assets signed with an Ed25519 key, and verify that signature before
   installing — `SHA256SUMS.txt` from the same origin proves integrity only.
4. Treat `strata fetch`/`strata add` output as code: pin commits, keep `strata.lock` in version control.
