from __future__ import annotations

import argparse
import json
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

from strata import __version__
from strata.frontend.docs import inject_doctests, render_markdown
from strata.interp.debugger import debug_core2
from strata.ir.span import StrataError
from strata.pipeline import compile_all_layers, compile_to_elf64
from strata.xray.printer import render_layer, render_xray_all


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="strata", description="STRATA layered compiler")
    parser.add_argument("-v", "--version", action="version", version=f"strata {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_build = sub.add_parser("build", help="Compile a .core file to a native ELF64 binary")
    p_build.add_argument("source", type=Path)
    p_build.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="Output binary path (defaults to source path without .core extension)",
    )
    p_build.add_argument(
        "-g",
        "--debug",
        action="store_true",
        help="Emit ELF64 symbol table (.symtab/.strtab) for gdb/nm/readelf",
    )

    p_run = sub.add_parser("run", help="Compile and execute a .core file")
    p_run.add_argument("source", type=Path)

    p_test = sub.add_parser("test", help="Compile and run native test blocks in a .core file")
    p_test.add_argument("source", type=Path)

    p_debug = sub.add_parser("debug", help="Launch interactive source-level debugger on a .core file")
    p_debug.add_argument("source", type=Path)

    p_doc = sub.add_parser("doc", help="Generate Markdown documentation from /// and //! doc-comments")
    p_doc.add_argument("source", type=Path)

    p_new = sub.add_parser("new", help="Create a new STRATA project scaffold")
    p_new.add_argument("name", type=Path, help="Project directory name")

    p_xray = sub.add_parser("xray", help="Inspect lowering across STRATA layers")
    p_xray.add_argument("source", type=Path)
    p_xray.add_argument("--all", action="store_true", help="Render all layers Core 4 -> Core 0")
    p_xray.add_argument("--layer", choices=["core4", "core3", "core2", "core1", "core0"])

    p_ir = sub.add_parser("ir", help="Dump JSON IR for a specific layer (or all layers)")
    p_ir.add_argument("source", type=Path)
    p_ir.add_argument("--layer", choices=["core4", "core3", "core2", "core1", "core0"])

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


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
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
        (proj_dir / "README.md").write_text(
            f"# {proj_name}\n\n"
            "```bash\n"
            "strata run main.core\n"
            "strata test main.core\n"
            "strata build -g main.core -o app\n"
            "```\n",
            encoding="utf-8",
        )
        sys.stdout.write(f"Created new STRATA project in {proj_dir}/\n")
        return 0

    src_path: Path = args.source
    if not src_path.exists():
        sys.stderr.write(f"error: source file not found: {src_path}\n")
        return 1
    source = src_path.read_text(encoding="utf-8")

    try:
        src_dir = src_path.resolve().parent
        if args.command == "build":
            elf = compile_to_elf64(source, filename=src_path.name, base_dir=src_dir, debug=args.debug)
            out_path: Path = args.output if args.output is not None else src_path.with_suffix("")
            out_path.write_bytes(elf)
            out_path.chmod(out_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
            return 0

        if args.command == "run":
            elf = compile_to_elf64(source, filename=src_path.name, base_dir=src_dir)
            with tempfile.TemporaryDirectory() as tmp:
                exe = Path(tmp) / src_path.stem
                exe.write_bytes(elf)
                exe.chmod(0o755)
                proc = subprocess.run([str(exe)], check=False)
                return proc.returncode

        if args.command == "test":
            test_src = inject_doctests(source)
            elf = compile_to_elf64(test_src, filename=src_path.name, base_dir=src_dir, test_mode=True)
            with tempfile.TemporaryDirectory() as tmp:
                exe = Path(tmp) / f"{src_path.stem}_test"
                exe.write_bytes(elf)
                exe.chmod(0o755)
                proc = subprocess.run([str(exe)], check=False)
                return proc.returncode

        if args.command == "doc":
            sys.stdout.write(render_markdown(source, src_path.name))
            return 0

        if args.command == "debug":
            layers = compile_all_layers(source, filename=src_path.name, base_dir=src_dir)
            return debug_core2(layers["core2"], source, filename=src_path.name)

        if args.command == "xray":
            layers = compile_all_layers(source, filename=src_path.name, base_dir=src_dir)
            if args.layer:
                sys.stdout.write(render_layer(layers[args.layer]) + "\n")
            else:
                sys.stdout.write(render_xray_all(layers))
            return 0

        if args.command == "ir":
            layers = compile_all_layers(source, filename=src_path.name, base_dir=src_dir)
            payload = layers[args.layer] if args.layer else layers
            sys.stdout.write(json.dumps(payload, indent=2) + "\n")
            return 0
    except StrataError as err:
        sys.stderr.write(_format_diagnostic(err, source))
        return 1

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
