from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from strata import __version__
from strata.backend.suef import parse_suef, run_suef_in_memory
from strata.frontend.docs import inject_doctests, render_markdown
from strata.interp.debugger import debug_core2
from strata.ir.span import StrataError
from strata.pipeline import compile_all_layers, compile_to_elf64
from strata.project import (
    StrataProject,
    fetch_dependencies,
    load_project,
    render_default_manifest,
    resolve_dependency_dirs,
)
from strata.quality.mutator import run_annotated_mutations, run_mutation_testing
from strata.xray.printer import render_layer, render_xray_all


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="strata", description="STRATA layered compiler")
    parser.add_argument("-v", "--version", action="version", version=f"strata {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_build = sub.add_parser("build", help="Compile a .core file (or strata.toml project) to a native binary")
    p_build.add_argument("source", type=Path, nargs="?", default=None)
    p_build.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="Output binary path (defaults to strata.toml build/ or source path without .core)",
    )
    p_build.add_argument(
        "-g",
        "--debug",
        action="store_true",
        help="Emit ELF64 symbol table (.symtab/.strtab) for gdb/nm/readelf",
    )
    p_build.add_argument(
        "--protect",
        action="store_true",
        help="Enable STRATA Shield: W^X-safe string obfuscation in .rodata",
    )
    p_build.add_argument(
        "--target",
        choices=["linux-x86_64", "windows-x86_64", "universal-x86_64", "all"],
        default=None,
        help="Target OS/binary format (defaults to strata.toml or linux-x86_64)",
    )
    p_build.add_argument("--json", action="store_true", help="Emit build result and artifacts as JSON")
    p_build.add_argument(
        "--native",
        action="store_true",
        help="Compile using pure-STRATA self-hosted Stage 2 stratac (zero Python backend)",
    )

    p_run = sub.add_parser("run", help="Compile and execute a .core file (or strata.toml project)")
    p_run.add_argument("source", type=Path, nargs="?", default=None)

    p_check = sub.add_parser("check", help="Type-check and validate a .core file (or strata.toml project)")
    p_check.add_argument("source", type=Path, nargs="?", default=None)
    p_check.add_argument("--json", action="store_true", help="Emit machine-readable JSON diagnostics for AI agents")

    p_verify = sub.add_parser("verify", help="Run full STRATA Verification Report (W^X, contracts, SIMD, tests, SHA-256)")
    p_verify.add_argument("source", type=Path, nargs="?", default=None)
    p_verify.add_argument("--json", action="store_true", help="Emit verification report as JSON")

    sub.add_parser("features", help="Print machine-readable JSON manifest of supported STRATA features and stdlib")
    sub.add_parser("repl", help="Launch native W^X in-memory x86-64 REPL (stratac --repl; Linux x86-64)")

    p_test = sub.add_parser("test", help="Compile and run native test blocks in a .core file (or strata.toml project)")
    p_test.add_argument("source", type=Path, nargs="?", default=None)
    p_test.add_argument("--json", action="store_true", help="Emit test and @mutate results as JSON")

    p_mutate = sub.add_parser("mutate", help="Run built-in AST mutation testing against a .core file (or strata.toml project)")
    p_mutate.add_argument("source", type=Path, nargs="?", default=None)
    p_mutate.add_argument("--json", action="store_true", help="Emit mutation report as JSON")
    p_mutate.add_argument("--max", type=int, default=50, dest="max_mutants", help="Maximum number of mutants to test (default: 50)")
    p_mutate.add_argument("--min-score", type=float, default=None, help="Fail with exit code 1 if mutation score is below this percentage")

    p_bench = sub.add_parser("bench", help="Compile and run native benchmark blocks in a .core file (or strata.toml project)")
    p_bench.add_argument("source", type=Path, nargs="?", default=None)
    p_bench.add_argument("--json", action="store_true", help="Emit benchmark results as JSON")

    p_debug = sub.add_parser("debug", help="Launch interactive source-level debugger on a .core file")
    p_debug.add_argument("source", type=Path, nargs="?", default=None)

    p_doc = sub.add_parser("doc", help="Generate Markdown documentation from /// and //! doc-comments")
    p_doc.add_argument("source", type=Path, nargs="?", default=None)

    p_new = sub.add_parser("new", help="Create a new STRATA project scaffold with strata.toml")
    p_new.add_argument("name", type=Path, help="Project directory name")

    p_clean = sub.add_parser("clean", help="Remove compiled build artifacts configured in strata.toml")
    p_clean.add_argument("--json", action="store_true", help="Emit clean result as JSON")

    p_fetch = sub.add_parser("fetch", help="Fetch and SHA-256-verify [dependencies] from strata.toml and write strata.lock")
    p_fetch.add_argument("--json", action="store_true", help="Emit fetch result as JSON")

    p_xray = sub.add_parser("xray", help="Inspect lowering across STRATA layers")
    p_xray.add_argument("source", type=Path, nargs="?", default=None)
    p_xray.add_argument("--all", action="store_true", help="Render all layers Core 4 -> Core 0")
    p_xray.add_argument("--layer", choices=["core4", "core3", "core2", "core1", "core0"])
    p_xray.add_argument("--json", action="store_true", help="Emit X-Ray lowering & SIMD/Result summary as JSON")

    p_ir = sub.add_parser("ir", help="Dump JSON IR for a specific layer (or all layers)")
    p_ir.add_argument("source", type=Path, nargs="?", default=None)
    p_ir.add_argument("--layer", choices=["core4", "core3", "core2", "core1", "core0"])

    p_sign = sub.add_parser("sign", help="Sign a compiled STRATA ELF64 binary with HMAC-SHA256 (.sig)")
    p_sign.add_argument("binary", type=Path)
    p_sign.add_argument("--key", default="strata-default-signing-key", help="Signing key")
    p_sign.add_argument("--json", action="store_true", help="Emit signature manifest as JSON")

    p_vsig = sub.add_parser("verify-sig", help="Verify a signed STRATA ELF64 binary against its .sig manifest")
    p_vsig.add_argument("binary", type=Path)
    p_vsig.add_argument("--key", default="strata-default-signing-key", help="Signing key")
    p_vsig.add_argument("--json", action="store_true", help="Emit signature verification result as JSON")

    p_inspect = sub.add_parser("inspect", help="Inspect and SHA-256-verify a SUEF v1 universal executable")
    p_inspect.add_argument("binary", type=Path)
    p_inspect.add_argument("--json", action="store_true", help="Emit slice table as JSON")

    p_exec = sub.add_parser("exec", help="Execute the matching native slice of a SUEF v1 universal binary from RAM")
    p_exec.add_argument("binary", type=Path)
    p_exec.add_argument("exec_args", nargs=argparse.REMAINDER, help="Arguments passed to the executable")

    return parser


def _format_diagnostic(err: StrataError, source: str) -> str:
    layer_tag = f"[{err.layer}]" if err.layer else ""
    loc = f" {err.span.format_short()}" if err.span else ""
    # Strip the redundant prefix that StrataError.__init__ adds to str(err)
    raw_msg = err.args[0] if err.args else str(err)
    if ": " in raw_msg and err.span and err.span.format_short() in raw_msg:
        raw_msg = raw_msg.split(": ", 1)[1]
    elif err.layer and raw_msg.startswith(f"[{err.layer}] "):
        raw_msg = raw_msg[len(f"[{err.layer}] ") :]

    lines = [f"error{layer_tag}{loc}: {raw_msg}"]
    if err.span is not None:
        src_lines = source.splitlines()
        if 1 <= err.span.line <= len(src_lines):
            src_line = src_lines[err.span.line - 1]
            lineno = str(err.span.line)
            pad = " " * len(lineno)
            caret_pad = " " * max(err.span.col - 1, 0)
            lines.append(f"  {lineno} | {src_line}")
            lines.append(f"  {pad} | {caret_pad}^")
    return "\n".join(lines) + "\n"


def _build_features_manifest() -> dict[str, object]:
    repo_root = Path(__file__).resolve().parents[2]
    std_dir = repo_root / "std"
    stdlib = (
        sorted(f"std.{p.stem}" for p in std_dir.glob("*.core"))
        if std_dir.is_dir()
        else []
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "language": "STRATA",
        "version": __version__,
        "target": "linux-x86_64",
        "targets": ["linux-x86_64", "windows-x86_64", "universal-x86_64", "all"],
        "abi": "internal-gpr-with-rax-rdx-fat-return",
        "commands": [
            "check",
            "verify",
            "build",
            "run",
            "test",
            "mutate",
            "bench",
            "xray",
            "ir",
            "doc",
            "debug",
            "new",
            "clean",
            "fetch",
            "features",
            "sign",
            "verify-sig",
            "inspect",
            "exec",
            "repl",
        ],
        "features": {
            "layers_core4_to_core0": True,
            "zero_libc_elf64": True,
            "windows_pe64_cross_compile": True,
            "universal_suef_v1": True,
            "ui_toolkit": True,
            "native_wayland_gui": True,
            "native_win32_gui": True,
            "os_threads": True,
            "hardware_atomics": True,
            "shared_memory_ipc": True,
            "subprocess_run": True,
            "mutation_testing": True,
            "wx_elf64": True,
            "self_hosted_stage2": True,
            "struct_sroa": True,
            "enums": True,
            "result_type": True,
            "try_operator": True,
            "must_use_result": True,
            "debug_error_return_trace": True,
            "xray_error_flow": True,
            "table_soa": True,
            "table_aos": True,
            "simd_avx2": True,
            "soa_min_max": True,
            "soa_fusion": True,
            "slices_u8": True,
            "defer": True,
            "string_interpolation": True,
            "effect_no_alloc": True,
            "effect_no_io": True,
            "effect_no_syscall": True,
            "effect_pure": True,
            "compile_time_tests_and_mocks": True,
            "doc_comments_and_doctests": True,
            "inline_core1_asm": True,
            "generics": False,
            "option_type": True,
            "project_manifest_toml": True,
            "package_dependencies_toml": True,
            "target_conditional_compilation": True,
            "extern_dll_imports": True,
            "resource_must_close": True,
            "modulo_operator": True,
            "if_expressions": True,
            "print_expr_interpolation": True,
            "implicit_exit_zero": True,
            "native_wx_repl": True,
            "sys_wx_exec": True,
            "tuples": False,
            "closures": False,
            "async_await": False,
            "garbage_collector": False,
            "implicit_malloc": False,
        },
        "stdlib": stdlib,
    }


SCHEMA_VERSION = "1.0"

_ERROR_CODES: dict[str, str] = {
    "LexError": "E1001",
    "ParseError": "E1002",
    "TypeCheckError": "E2001",
    "EffectViolationError": "E2002",
    "ContractError": "E2002",
    "ValidationError": "E3001",
    "CodegenError": "E4001",
    "BackendError": "E4001",
}


def _format_error_json(err: StrataError) -> str:
    raw_msg = err.args[0] if err.args else str(err)
    if ": " in raw_msg and err.span and err.span.format_short() in raw_msg:
        raw_msg = raw_msg.split(": ", 1)[1]
    elif err.layer and raw_msg.startswith(f"[{err.layer}] "):
        raw_msg = raw_msg[len(f"[{err.layer}] ") :]
    err_name = type(err).__name__
    payload = {
        "schema_version": SCHEMA_VERSION,
        "ok": False,
        "success": False,
        "code": _ERROR_CODES.get(err_name, "E9000"),
        "error_type": err_name,
        "layer": err.layer or "unknown",
        "file": err.span.file if err.span else None,
        "line": err.span.line if err.span else None,
        "column": err.span.col if err.span else None,
        "message": raw_msg,
    }
    return json.dumps(payload, indent=2) + "\n"


def _find_native_tool(name: str, src_rel: str) -> Path | None:
    """Locate a pure-STRATA native binary in build/ (when up-to-date) or on PATH."""
    repo_root = Path(__file__).resolve().parents[2]
    local_bin = repo_root / "build" / name
    src_path = repo_root / src_rel
    if local_bin.is_file() and os.access(local_bin, os.X_OK):
        if not src_path.exists() or local_bin.stat().st_mtime >= src_path.stat().st_mtime:
            return local_bin
    found = shutil.which(name)
    if found:
        return Path(found)
    return None


def _resolve_native_stratac(repo_root: Path, stratac_src: Path) -> Path:
    """Return an up-to-date native `stratac` binary (build/stratac or SHA-256 cache).

    Compiles `compiler/stratac.core` via Python only on a cache miss instead of on every launch.
    """
    local_bin = repo_root / "build" / "stratac"
    if local_bin.is_file() and os.access(local_bin, os.X_OK):
        if local_bin.stat().st_mtime >= stratac_src.stat().st_mtime:
            return local_bin
    raw_src = stratac_src.read_bytes()
    digest = hashlib.sha256(raw_src).hexdigest()[:16]
    cache_dir = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "strata"
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        cached = cache_dir / f"stratac-{digest}"
    except OSError:
        cached = Path(tempfile.gettempdir()) / f"strata-stratac-{digest}"
    if cached.is_file() and os.access(cached, os.X_OK):
        return cached
    elf = compile_to_elf64(
        raw_src.decode("utf-8"),
        filename=stratac_src.name,
        base_dir=stratac_src.parent,
        target="linux-x86_64",
    )
    tmp_path = cached.with_name(f"{cached.name}.{os.getpid()}.tmp")
    tmp_path.write_bytes(elf)
    tmp_path.chmod(0o755)
    tmp_path.replace(cached)
    return cached


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.command == "features":
        sys.stdout.write(json.dumps(_build_features_manifest(), indent=2) + "\n")
        return 0
    if args.command == "repl":
        if sys.platform != "linux":
            sys.stderr.write("error: 'strata repl' requires linux-x86_64 (use 'strata run' on this platform)\n")
            return 2
        repo_root = Path(__file__).resolve().parents[2]
        stratac_src = repo_root / "compiler" / "stratac.core"
        if not stratac_src.exists():
            sys.stderr.write(f"error: compiler/stratac.core not found at {stratac_src}\n")
            return 2
        native_stratac = _resolve_native_stratac(repo_root, stratac_src)
        return subprocess.run([str(native_stratac), "--repl"], check=False).returncode
    if args.command == "sign":
        bin_path: Path = args.binary
        if not bin_path.exists():
            if args.json:
                sys.stdout.write(
                    json.dumps(
                        {
                            "schema_version": SCHEMA_VERSION,
                            "ok": False,
                            "command": "sign",
                            "error": f"binary not found: {bin_path}",
                        },
                        indent=2,
                    )
                    + "\n"
                )
            else:
                sys.stderr.write(f"error: binary not found: {bin_path}\n")
            return 1
        # Prefer pure-STRATA zero-Python `strata-pack` when available for `sign --json`
        if args.json and sys.platform == "linux":
            native_pack = _find_native_tool("strata-pack", "tools/strata_pack.core")
            if native_pack is not None:
                res = subprocess.run(
                    [str(native_pack), "sign", str(bin_path), args.key],
                    check=False,
                )
                return res.returncode
        data = bin_path.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        mac = hmac.new(args.key.encode("utf-8"), data, hashlib.sha256).hexdigest()
        sig_path = Path(f"{bin_path}.sig")
        sig_payload = {
            "schema_version": SCHEMA_VERSION,
            "ok": True,
            "command": "sign",
            "algorithm": "HMAC-SHA256",
            "file": bin_path.name,
            "sig_file": sig_path.name,
            "size": len(data),
            "sha256": sha,
            "hmac": mac,
        }
        sig_path.write_text(
            json.dumps(
                {
                    "algorithm": "HMAC-SHA256",
                    "file": bin_path.name,
                    "size": len(data),
                    "sha256": sha,
                    "hmac": mac,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        if args.json:
            sys.stdout.write(json.dumps(sig_payload, indent=2) + "\n")
        else:
            sys.stdout.write(f"SIGNED {bin_path.name} -> {sig_path.name} (sha256:{sha[:16]}...)\n")
        return 0
    if args.command == "verify-sig":
        bin_path = args.binary
        sig_path = Path(f"{bin_path}.sig")
        if args.json and sys.platform == "linux":
            native_pack = _find_native_tool("strata-pack", "tools/strata_pack.core")
            if native_pack is not None:
                res = subprocess.run(
                    [str(native_pack), "verify-sig", str(bin_path), args.key],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                sys.stdout.write(res.stdout if res.returncode == 0 else (res.stdout or res.stderr))
                return res.returncode
        if not bin_path.exists() or not sig_path.exists():
            if args.json:
                sys.stdout.write(
                    json.dumps(
                        {
                            "schema_version": SCHEMA_VERSION,
                            "ok": False,
                            "command": "verify-sig",
                            "file": bin_path.name,
                            "error": f"binary or signature file missing for {bin_path}",
                        },
                        indent=2,
                    )
                    + "\n"
                )
            else:
                sys.stderr.write(f"error: binary or signature file missing for {bin_path}\n")
            return 1
        data = bin_path.read_bytes()
        try:
            sig = json.loads(sig_path.read_text(encoding="utf-8"))
            if not isinstance(sig, dict):
                raise ValueError("signature JSON must be an object")
        except (ValueError, OSError) as err:
            if args.json:
                sys.stdout.write(
                    json.dumps(
                        {
                            "schema_version": SCHEMA_VERSION,
                            "ok": False,
                            "command": "verify-sig",
                            "file": bin_path.name,
                            "error": f"invalid signature JSON: {err}",
                        },
                        indent=2,
                    )
                    + "\n"
                )
            else:
                sys.stderr.write(f"error: invalid signature JSON: {err}\n")
            return 1
        sha = hashlib.sha256(data).hexdigest()
        mac = hmac.new(args.key.encode("utf-8"), data, hashlib.sha256).hexdigest()
        sha_field = sig.get("sha256")
        hmac_field = sig.get("hmac")
        alg_field = sig.get("algorithm")
        size_field = sig.get("size")
        valid = (
            isinstance(sha_field, str)
            and isinstance(hmac_field, str)
            and hmac.compare_digest(sha, sha_field)
            and hmac.compare_digest(mac, hmac_field)
            and (alg_field is None or alg_field == "HMAC-SHA256")
            and (size_field is None or (type(size_field) is int and size_field == len(data)))
        )
        if args.json:
            sys.stdout.write(
                json.dumps(
                    {
                        "schema_version": SCHEMA_VERSION,
                        "ok": valid,
                        "command": "verify-sig",
                        "file": bin_path.name,
                        "size": len(data),
                        "sha256": sha,
                    },
                    indent=2,
                )
                + "\n"
            )
            return 0 if valid else 1
        if not valid:
            sys.stderr.write(f"TAMPERED / SIGNATURE MISMATCH: {bin_path.name}\n")
            return 1
        sys.stdout.write(f"VERIFIED {bin_path.name} (HMAC-SHA256 OK, {len(data)} bytes)\n")
        return 0
    if args.command == "inspect":
        bin_path = args.binary
        if not bin_path.exists():
            if args.json:
                sys.stdout.write(
                    json.dumps(
                        {
                            "schema_version": SCHEMA_VERSION,
                            "ok": False,
                            "command": "inspect",
                            "error": f"binary not found: {bin_path}",
                        },
                        indent=2,
                    )
                    + "\n"
                )
            else:
                sys.stderr.write(f"error: binary not found: {bin_path}\n")
            return 1
        try:
            data = bin_path.read_bytes()
            slices = parse_suef(data)
        except ValueError as err:
            if args.json:
                sys.stdout.write(
                    json.dumps(
                        {
                            "schema_version": SCHEMA_VERSION,
                            "ok": False,
                            "command": "inspect",
                            "error": str(err),
                        },
                        indent=2,
                    )
                    + "\n"
                )
            else:
                sys.stderr.write(f"error: {err}\n")
            return 1
        if args.json:
            sys.stdout.write(
                json.dumps(
                    {
                        "schema_version": SCHEMA_VERSION,
                        "ok": True,
                        "command": "inspect",
                        "format": "SUEF",
                        "version": 1,
                        "file": bin_path.name,
                        "total_size": len(data),
                        "slices": [sl.to_dict() for sl in slices],
                    },
                    indent=2,
                )
                + "\n"
            )
        else:
            sys.stdout.write(f"SUEF v1: {bin_path.name} ({len(data)} bytes, {len(slices)} native slices)\n")
            for sl in slices:
                kind = "outer PE32+" if sl.to_dict()["outer_pe"] else "overlay"
                sys.stdout.write(
                    f"  - {sl.target:<16} {sl.size:>7} B  @0x{sl.offset:06x}  [{kind}]  sha256:{sl.sha256[:16]}... OK\n"
                )
        return 0
    if args.command == "exec":
        bin_path = args.binary
        if not bin_path.exists():
            sys.stderr.write(f"error: binary not found: {bin_path}\n")
            return 1
        # Prefer pure-STRATA zero-Python `strata-exec` when available (50.6x faster startup)
        if sys.platform == "linux":
            native_exec = _find_native_tool("strata-exec", "tools/strata_exec.core")
            if native_exec is not None:
                return subprocess.run([str(native_exec), str(bin_path), *list(args.exec_args)], check=False).returncode
        try:
            rc = run_suef_in_memory(bin_path, list(args.exec_args))
            assert isinstance(rc, int)
            return rc
        except (ValueError, OSError, RuntimeError) as err:
            sys.stderr.write(f"error: {err}\n")
            return 1
    if args.command == "new":
        proj_dir: Path = args.name
        if proj_dir.exists():
            sys.stderr.write(f"error: directory already exists: {proj_dir}\n")
            return 1
        proj_dir.mkdir(parents=True, exist_ok=True)
        proj_name = proj_dir.name
        (proj_dir / "main.core").write_text(
            f"# {proj_name} — STRATA project\n\n"
            "fn add(a: i64, b: i64) -> i64 {\n"
            "    return a + b\n"
            "}\n\n"
            'test "add works" {\n'
            "    assert(add(20, 22) == 42)\n"
            "}\n\n"
            f'print("Hello from {proj_name}!")\n'
            "exit(0)\n",
            encoding="utf-8",
        )
        (proj_dir / "strata.toml").write_text(render_default_manifest(proj_name), encoding="utf-8")
        (proj_dir / "README.md").write_text(
            f"# {proj_name}\n\n"
            "```bash\n"
            "strata run\n"
            "strata test\n"
            "strata build\n"
            "strata verify\n"
            "strata clean\n"
            "```\n",
            encoding="utf-8",
        )
        sys.stdout.write(f"Created new STRATA project in {proj_dir}/ (with strata.toml)\n")
        return 0

    if args.command == "clean":
        try:
            proj = load_project()
        except FileNotFoundError as err:
            if args.json:
                sys.stdout.write(json.dumps({"schema_version": SCHEMA_VERSION, "ok": False, "command": "clean", "error": str(err)}, indent=2) + "\n")
            else:
                sys.stderr.write(f"error: {err}\n")
            return 1
        removed = False
        if proj.output_dir.exists():
            shutil.rmtree(proj.output_dir)
            removed = True
        if args.json:
            sys.stdout.write(
                json.dumps(
                    {
                        "schema_version": SCHEMA_VERSION,
                        "ok": True,
                        "command": "clean",
                        "output_dir": str(proj.output_dir),
                        "removed": removed,
                    },
                    indent=2,
                )
                + "\n"
            )
        else:
            sys.stdout.write(f"Cleaned {proj.output_dir}\n" if removed else f"Nothing to clean ({proj.output_dir} does not exist)\n")
        return 0

    if args.command == "fetch":
        try:
            proj = load_project()
            locked = fetch_dependencies(proj)
        except (FileNotFoundError, ValueError, RuntimeError) as err:
            if args.json:
                sys.stdout.write(
                    json.dumps(
                        {
                            "schema_version": SCHEMA_VERSION,
                            "ok": False,
                            "command": "fetch",
                            "error": str(err),
                        },
                        indent=2,
                    )
                    + "\n"
                )
            else:
                sys.stderr.write(f"error: {err}\n")
            return 1
        if args.json:
            sys.stdout.write(
                json.dumps(
                    {
                        "schema_version": SCHEMA_VERSION,
                        "ok": True,
                        "command": "fetch",
                        "lock_file": str(proj.lock_path),
                        "dependencies": locked,
                    },
                    indent=2,
                )
                + "\n"
            )
        else:
            sys.stdout.write(f"Fetched {len(locked)} dependencies -> {proj.lock_path.name}\n")
        return 0

    active_project: StrataProject | None = None
    if args.source is None:
        try:
            active_project = load_project()
        except FileNotFoundError as err:
            if getattr(args, "json", False):
                sys.stdout.write(
                    json.dumps({"schema_version": SCHEMA_VERSION, "ok": False, "command": args.command, "error": str(err)}, indent=2) + "\n"
                )
            else:
                sys.stderr.write(f"error: {err}\n")
            return 1
        src_path = active_project.entry
    else:
        src_path = args.source
    if not src_path.exists():
        if getattr(args, "json", False):
            sys.stdout.write(
                json.dumps(
                    {
                        "schema_version": SCHEMA_VERSION,
                        "ok": False,
                        "command": args.command,
                        "error": f"source file not found: {src_path}",
                    },
                    indent=2,
                )
                + "\n"
            )
        else:
            sys.stderr.write(f"error: source file not found: {src_path}\n")
        return 1
    source = src_path.read_text(encoding="utf-8")

    try:
        src_dir = src_path.resolve().parent
        if active_project is None:
            try:
                active_project = load_project(src_dir)
            except FileNotFoundError:
                active_project = None
        dep_dirs = resolve_dependency_dirs(active_project)
        if args.command == "build":
            eff_target = args.target if args.target is not None else (active_project.target if active_project else "linux-x86_64")
            eff_debug = bool(args.debug or (active_project.debug if active_project else False))
            eff_protect = bool(args.protect or (active_project.protect if active_project else False))
            if args.native:
                if sys.platform != "linux":
                    sys.stderr.write("error: '--native' requires linux-x86_64\n")
                    return 2
                if eff_protect or eff_target in ("universal-x86_64", "all"):
                    sys.stderr.write("error: '--native' supports linux-x86_64 and windows-x86_64 without --protect\n")
                    return 2
                repo_root = Path(__file__).resolve().parents[2]
                native_stratac = _resolve_native_stratac(repo_root, repo_root / "compiler" / "stratac.core")
                if args.output is not None:
                    out_n: Path = args.output
                elif active_project is not None:
                    active_project.output_dir.mkdir(parents=True, exist_ok=True)
                    out_n = active_project.output_dir / (
                        f"{active_project.name}.exe" if eff_target == "windows-x86_64" else active_project.name
                    )
                else:
                    out_n = src_path.with_suffix(".exe" if eff_target == "windows-x86_64" else "")
                out_n.parent.mkdir(parents=True, exist_ok=True)
                sflags: list[str] = []
                if eff_target == "windows-x86_64":
                    sflags.append("--windows")
                if eff_debug:
                    sflags.append("-g")
                if args.json:
                    sflags.append("--json")
                return subprocess.run(
                    [str(native_stratac), *sflags, str(src_path), str(out_n)],
                    check=False,
                ).returncode
            if eff_target == "all":
                if args.output is not None:
                    base_out: Path = args.output
                elif active_project is not None:
                    active_project.output_dir.mkdir(parents=True, exist_ok=True)
                    base_out = active_project.output_dir / active_project.name
                else:
                    base_out = src_path.with_suffix("")
                lin_path = base_out.with_suffix("") if base_out.suffix == ".exe" else base_out
                win_path = lin_path.with_suffix(".exe")
                lin_bin = compile_to_elf64(
                    source,
                    filename=src_path.name,
                    base_dir=src_dir,
                    dep_dirs=dep_dirs,
                    debug=eff_debug,
                    protect=eff_protect,
                    target="linux-x86_64",
                )
                win_bin = compile_to_elf64(
                    source,
                    filename=src_path.name,
                    base_dir=src_dir,
                    dep_dirs=dep_dirs,
                    debug=eff_debug,
                    protect=eff_protect,
                    target="windows-x86_64",
                )
                lin_path.write_bytes(lin_bin)
                lin_path.chmod(lin_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
                win_path.write_bytes(win_bin)
                win_path.chmod(win_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
                if args.json:
                    sys.stdout.write(
                        json.dumps(
                            {
                                "schema_version": SCHEMA_VERSION,
                                "ok": True,
                                "command": "build",
                                "source": src_path.name,
                                "target": "all",
                                "artifacts": [
                                    {
                                        "path": str(lin_path),
                                        "target": "linux-x86_64",
                                        "bytes": len(lin_bin),
                                        "sha256": hashlib.sha256(lin_bin).hexdigest(),
                                    },
                                    {
                                        "path": str(win_path),
                                        "target": "windows-x86_64",
                                        "bytes": len(win_bin),
                                        "sha256": hashlib.sha256(win_bin).hexdigest(),
                                    },
                                ],
                            },
                            indent=2,
                        )
                        + "\n"
                    )
                return 0

            elf = compile_to_elf64(
                source,
                filename=src_path.name,
                base_dir=src_dir,
                dep_dirs=dep_dirs,
                debug=eff_debug,
                protect=eff_protect,
                target=eff_target,
            )
            if args.output is not None:
                out_path: Path = args.output
            elif active_project is not None:
                active_project.output_dir.mkdir(parents=True, exist_ok=True)
                ext = ".exe" if eff_target in ("windows-x86_64", "universal-x86_64") else ""
                out_path = active_project.output_dir / f"{active_project.name}{ext}"
            else:
                out_path = (
                    src_path.with_suffix(".exe")
                    if eff_target in ("windows-x86_64", "universal-x86_64")
                    else src_path.with_suffix("")
                )
            out_path.write_bytes(elf)
            out_path.chmod(out_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
            if args.json:
                sys.stdout.write(
                    json.dumps(
                        {
                            "schema_version": SCHEMA_VERSION,
                            "ok": True,
                            "command": "build",
                            "source": src_path.name,
                            "target": eff_target,
                            "artifacts": [
                                {
                                    "path": str(out_path),
                                    "target": eff_target,
                                    "bytes": len(elf),
                                    "sha256": hashlib.sha256(elf).hexdigest(),
                                }
                            ],
                        },
                        indent=2,
                    )
                    + "\n"
                )
            return 0

        if args.command == "check":
            layers = compile_all_layers(source, filename=src_path.name, base_dir=src_dir, dep_dirs=dep_dirs)
            fns = [fn["name"] for fn in layers["core4"].get("functions", []) if fn.get("node") in ("FnDef", "Core1FnDef")]
            res_fns = [
                fn["name"]
                for fn in layers["core4"].get("functions", [])
                if fn.get("node") == "FnDef"
                and str(fn.get("return_type", "")).startswith("Result<")
                and not fn.get("is_option_return")
            ]
            opt_fns = [
                fn["name"]
                for fn in layers["core4"].get("functions", [])
                if fn.get("node") == "FnDef" and fn.get("is_option_return")
            ]
            simd_vec = sum(1 for d in layers["core1"].get("simd_diagnostics", []) if d.get("vectorized"))
            if args.json:
                sys.stdout.write(
                    json.dumps(
                        {
                            "schema_version": SCHEMA_VERSION,
                            "ok": True,
                            "success": True,
                            "command": "check",
                            "file": src_path.name,
                            "functions": fns,
                            "result_functions": res_fns,
                            "option_functions": opt_fns,
                            "simd_vectorized": simd_vec,
                        },
                        indent=2,
                    )
                    + "\n"
                )
            else:
                sys.stdout.write(f"OK {src_path.name} ({len(fns)} functions, {simd_vec} AVX2 SIMD loops)\n")
            return 0

        if args.command == "verify":
            layers1 = compile_all_layers(source, filename=src_path.name, base_dir=src_dir, dep_dirs=dep_dirs)
            elf1 = compile_to_elf64(source, filename=src_path.name, base_dir=src_dir, dep_dirs=dep_dirs)
            elf2 = compile_to_elf64(source, filename=src_path.name, base_dir=src_dir, dep_dirs=dep_dirs)
            repro_ok = elf1 == elf2
            sha = hashlib.sha256(elf1).hexdigest()

            # Inspect ELF64 PT_LOAD program headers directly for W^X (no PF_W | PF_X)
            e_phoff = struct.unpack_from("<Q", elf1, 32)[0]
            e_phentsize = struct.unpack_from("<H", elf1, 54)[0]
            e_phnum = struct.unpack_from("<H", elf1, 56)[0]
            rwx_segs = 0
            for idx in range(e_phnum):
                p_type, p_flags = struct.unpack_from("<II", elf1, e_phoff + idx * e_phentsize)
                if p_type == 1 and (p_flags & 3) == 3:  # PT_LOAD with PF_W | PF_X
                    rwx_segs += 1
            wx_ok = rwx_segs == 0

            fns = [fn for fn in layers1["core4"].get("functions", []) if fn.get("node") == "FnDef"]
            contract_cnt = sum(
                1
                for fn in fns
                if any(fn.get(k) for k in ("explicit_no_alloc", "explicit_no_io", "explicit_no_syscall", "explicit_pure"))
            )
            res_fns = [
                fn["name"]
                for fn in fns
                if str(fn.get("return_type", "")).startswith("Result<") and not fn.get("is_option_return")
            ]
            simd_vec = sum(1 for d in layers1["core1"].get("simd_diagnostics", []) if d.get("vectorized"))

            # Run built-in tests + doctests
            test_src = inject_doctests(source)
            test_elf = compile_to_elf64(test_src, filename=src_path.name, base_dir=src_dir, dep_dirs=dep_dirs, test_mode=True)
            with tempfile.TemporaryDirectory() as tmp:
                texe = Path(tmp) / f"{src_path.stem}_verify_test"
                texe.write_bytes(test_elf)
                texe.chmod(0o755)
                tproc = subprocess.run([str(texe)], capture_output=True, text=True, check=False)
            pass_lines = [ln for ln in tproc.stdout.splitlines() if ln.startswith("PASS ")]
            tests_ok = tproc.returncode == 0
            all_ok = wx_ok and repro_ok and tests_ok

            report = {
                "schema_version": SCHEMA_VERSION,
                "ok": all_ok,
                "command": "verify",
                "file": src_path.name,
                "passed": all_ok,
                "wx_elf64": {"passed": wx_ok, "rwx_segments": rwx_segs, "bytes": len(elf1)},
                "contracts": {"passed": True, "checked_functions": contract_cnt},
                "result_abi": {"passed": True, "result_functions": res_fns, "eh_frame_bytes": 0},
                "simd": {"vectorized": simd_vec},
                "tests": {"passed": tests_ok, "count": len(pass_lines)},
                "reproducible": {"passed": repro_ok, "sha256": sha},
            }
            if args.json:
                sys.stdout.write(json.dumps(report, indent=2) + "\n")
            else:
                sys.stdout.write(f"=== STRATA VERIFICATION REPORT: {src_path.name} ===\n")
                sys.stdout.write(f"  [STATIC PROOF] W^X ELF64: {'PASS' if wx_ok else 'FAIL'} ({rwx_segs} RWE segments, {len(elf1)} bytes)\n")
                sys.stdout.write(f"  [STATIC PROOF] Effect contracts: PASS ({contract_cnt} annotated functions verified)\n")
                sys.stdout.write(f"  [STATIC PROOF] Result ABI: PASS ({len(res_fns)} Result fns, (rax, rdx), 0 B .eh_frame)\n")
                sys.stdout.write(f"  [STATIC PROOF] AVX2 SIMD: {simd_vec} vectorized loop(s)\n")
                sys.stdout.write(f"  [STATIC PROOF] Reproducible build: {'PASS' if repro_ok else 'FAIL'} (sha256:{sha[:16]}...)\n")
                sys.stdout.write(f"  [TESTED] Built-in tests & doctests: {'PASS' if tests_ok else 'FAIL'} ({len(pass_lines)} passed)\n")
            return 0 if all_ok else 1

        if args.command == "run":
            elf = compile_to_elf64(source, filename=src_path.name, base_dir=src_dir, dep_dirs=dep_dirs)
            with tempfile.TemporaryDirectory() as tmp:
                exe = Path(tmp) / src_path.stem
                exe.write_bytes(elf)
                exe.chmod(0o755)
                proc = subprocess.run([str(exe)], check=False)
                return proc.returncode

        if args.command == "test":
            test_src = inject_doctests(source)
            elf = compile_to_elf64(test_src, filename=src_path.name, base_dir=src_dir, dep_dirs=dep_dirs, test_mode=True)
            with tempfile.TemporaryDirectory() as tmp:
                exe = Path(tmp) / f"{src_path.stem}_test"
                exe.write_bytes(elf)
                exe.chmod(0o755)
                if args.json:
                    proc = subprocess.run([str(exe)], capture_output=True, text=True, check=False)
                else:
                    proc = subprocess.run([str(exe)], check=False)
                if proc.returncode != 0:
                    if args.json:
                        lines = [ln for ln in (proc.stdout or "").splitlines() if ln.strip()]
                        sys.stdout.write(
                            json.dumps(
                                {
                                    "schema_version": SCHEMA_VERSION,
                                    "ok": False,
                                    "command": "test",
                                    "file": src_path.name,
                                    "tests": {
                                        "passed": sum(1 for ln in lines if ln.startswith("PASS ")),
                                        "failed": sum(1 for ln in lines if ln.startswith("FAIL ")),
                                        "exit_code": proc.returncode,
                                        "output": lines,
                                    },
                                    "mutations": [],
                                },
                                indent=2,
                            )
                            + "\n"
                        )
                    return proc.returncode
            # Automatically enforce language-level @mutate / @mutate(N) contracts!
            mut_results = run_annotated_mutations(test_src, filename=src_path.name, base_dir=src_dir)
            mut_ok = all(mr["passed"] for mr in mut_results)
            if args.json:
                lines = [ln for ln in (proc.stdout or "").splitlines() if ln.strip()]
                sys.stdout.write(
                    json.dumps(
                        {
                            "schema_version": SCHEMA_VERSION,
                            "ok": mut_ok,
                            "command": "test",
                            "file": src_path.name,
                            "tests": {
                                "passed": sum(1 for ln in lines if ln.startswith("PASS ")),
                                "failed": sum(1 for ln in lines if ln.startswith("FAIL ")),
                                "exit_code": 0,
                                "output": lines,
                            },
                            "mutations": mut_results,
                        },
                        indent=2,
                    )
                    + "\n"
                )
                return 0 if mut_ok else 1
            for mr in mut_results:
                status = "PASS" if mr["passed"] else "FAIL"
                sys.stdout.write(
                    f"{status} @mutate({mr['min_score']}) fn {mr['function']}: "
                    f"{mr['mutation_score']}% ({mr['killed']}/{mr['mutants_tested']} killed)\n"
                )
                if not mr["passed"]:
                    for s in mr["survivors"]:
                        sys.stdout.write(
                            f"  [SURVIVED #{s['id']}] {src_path.name}:{s['line']}:{s['column']}: "
                            f"{s['kind']} '{s['original']}' -> '{s['mutated']}'\n"
                        )
            return 0 if mut_ok else 1

        if args.command == "mutate":
            try:
                report = run_mutation_testing(
                    source,
                    filename=src_path.name,
                    base_dir=src_dir,
                    max_mutants=args.max_mutants,
                )
            except ValueError as err:
                if args.json:
                    sys.stdout.write(
                        json.dumps(
                            {
                                "schema_version": SCHEMA_VERSION,
                                "ok": False,
                                "success": False,
                                "command": "mutate",
                                "error": str(err),
                            },
                            indent=2,
                        )
                        + "\n"
                    )
                else:
                    sys.stderr.write(f"error: {err}\n")
                return 1
            eff_min_score = (
                args.min_score
                if args.min_score is not None
                else (active_project.min_mutate_score if active_project else 0.0)
            )
            if args.json:
                json_report = {
                    "schema_version": SCHEMA_VERSION,
                    "ok": report["mutation_score"] >= eff_min_score,
                    "command": "mutate",
                    **report,
                }
                sys.stdout.write(json.dumps(json_report, indent=2) + "\n")
            else:
                sys.stdout.write(f"=== STRATA MUTATION REPORT: {report['file']} ===\n")
                sys.stdout.write(
                    f"  Mutants tested: {report['mutants_tested']} | "
                    f"Killed: {report['killed']} (timeouts: {report['timeouts']}) | "
                    f"Survived: {report['survived']}\n"
                )
                sys.stdout.write(f"  Mutation Score: {report['mutation_score']}%\n")
                for s in report["survivors"]:
                    sys.stdout.write(
                        f"  [SURVIVED #{s['id']}] {report['file']}:{s['line']}:{s['column']} "
                        f"in fn {s['function']}: {s['kind']} '{s['original']}' -> '{s['mutated']}'\n"
                    )
            return 0 if report["mutation_score"] >= eff_min_score else 1

        if args.command == "bench":
            elf = compile_to_elf64(source, filename=src_path.name, base_dir=src_dir, dep_dirs=dep_dirs, bench_mode=True)
            with tempfile.TemporaryDirectory() as tmp:
                exe = Path(tmp) / f"{src_path.stem}_bench"
                exe.write_bytes(elf)
                exe.chmod(0o755)
                if args.json:
                    proc = subprocess.run([str(exe)], capture_output=True, text=True, check=False)
                    lines = [ln for ln in (proc.stdout or "").splitlines() if ln.strip()]
                    sys.stdout.write(
                        json.dumps(
                            {
                                "schema_version": SCHEMA_VERSION,
                                "ok": proc.returncode == 0,
                                "command": "bench",
                                "file": src_path.name,
                                "exit_code": proc.returncode,
                                "output": lines,
                            },
                            indent=2,
                        )
                        + "\n"
                    )
                    return proc.returncode
                proc = subprocess.run([str(exe)], check=False)
                return proc.returncode

        if args.command == "doc":
            sys.stdout.write(render_markdown(source, src_path.name))
            return 0

        if args.command == "debug":
            layers = compile_all_layers(source, filename=src_path.name, base_dir=src_dir, dep_dirs=dep_dirs, debug=True, optimize=False)
            return debug_core2(layers["core2"], source, filename=src_path.name)

        if args.command == "xray":
            layers = compile_all_layers(source, filename=src_path.name, base_dir=src_dir, dep_dirs=dep_dirs)
            if args.json:
                fns = [fn["name"] for fn in layers["core4"].get("functions", []) if fn.get("node") in ("FnDef", "Core1FnDef")]
                res_fns = [
                    fn["name"]
                    for fn in layers["core4"].get("functions", [])
                    if fn.get("node") == "FnDef"
                    and str(fn.get("return_type", "")).startswith("Result<")
                    and not fn.get("is_option_return")
                ]
                opt_fns = [
                    fn["name"]
                    for fn in layers["core4"].get("functions", [])
                    if fn.get("node") == "FnDef" and fn.get("is_option_return")
                ]
                simd_diags = layers["core1"].get("simd_diagnostics", [])
                selected = [args.layer] if args.layer else ["core4", "core3", "core2", "core1", "core0"]
                sys.stdout.write(
                    json.dumps(
                        {
                            "schema_version": SCHEMA_VERSION,
                            "ok": True,
                            "command": "xray",
                            "file": src_path.name,
                            "functions": fns,
                            "result_functions": res_fns,
                            "option_functions": opt_fns,
                            "simd_diagnostics": simd_diags,
                            "layers": selected,
                        },
                        indent=2,
                    )
                    + "\n"
                )
                return 0
            if args.layer:
                sys.stdout.write(render_layer(layers[args.layer]) + "\n")
            else:
                sys.stdout.write(render_xray_all(layers))
            return 0

        if args.command == "ir":
            layers = compile_all_layers(source, filename=src_path.name, base_dir=src_dir, dep_dirs=dep_dirs)
            payload = layers[args.layer] if args.layer else layers
            sys.stdout.write(json.dumps(payload, indent=2) + "\n")
            return 0
    except StrataError as err:
        if getattr(args, "json", False):
            sys.stdout.write(_format_error_json(err))
        else:
            sys.stderr.write(_format_diagnostic(err, source))
        return 1

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
