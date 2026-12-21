"""Interactive source-level debugger running on STRATA Core 2 IR."""

from __future__ import annotations

import sys
from typing import Any, TextIO

from strata.interp.core2_interp import exec_core2


class _QuitDebug(Exception):
    pass


def debug_core2(
    core2_ir: dict[str, Any],
    source: str,
    filename: str = "<stdin>",
    *,
    stdin: TextIO = sys.stdin,
    stdout: TextIO = sys.stdout,
) -> int:
    """Run an interactive debugging session over Core 2 IR with source line mapping."""
    src_lines = source.splitlines()
    breakpoints: set[int] = set()
    bp_count = 0
    step_mode = True
    started = False
    log_events: list[dict[str, Any]] = []

    stdout.write(f"STRATA Debugger — {filename} (type 'h' for help)\n")

    def _show_source(cur_line: int) -> None:
        lo = max(1, cur_line - 2)
        hi = min(len(src_lines), cur_line + 2)
        for ln in range(lo, hi + 1):
            marker = "->" if ln == cur_line else "  "
            stdout.write(f"{marker} {ln:4d} | {src_lines[ln - 1]}\n")

    def _prompt(stmt: dict[str, Any], env: dict[str, Any], call_stack: list[str]) -> None:
        nonlocal step_mode, bp_count
        span = stmt.get("span", {})
        line = int(span.get("line", 0))
        while True:
            stdout.write("(strata-dbg) ")
            stdout.flush()
            raw = stdin.readline()
            if not raw:
                step_mode = False
                return
            parts = raw.strip().split()
            if not parts:
                continue
            cmd = parts[0]
            if cmd in ("c", "continue"):
                step_mode = False
                return
            if cmd in ("s", "step", "n", "next"):
                step_mode = True
                return
            if cmd in ("b", "break") and len(parts) >= 2:
                try:
                    bp_line = int(parts[1])
                except ValueError:
                    stdout.write(f"Invalid line number: {parts[1]}\n")
                    continue
                breakpoints.add(bp_line)
                bp_count += 1
                stdout.write(f"Breakpoint {bp_count} set at line {bp_line}\n")
                continue
            if cmd in ("p", "print") and len(parts) >= 2:
                vname = parts[1]
                if vname in env:
                    stdout.write(f"{vname} = {env[vname]}\n")
                else:
                    stdout.write(f"Undefined variable: {vname}\n")
                continue
            if cmd == "vars":
                if not env:
                    stdout.write("(no local variables)\n")
                else:
                    for k, v in sorted(env.items()):
                        if not k.endswith("__len"):
                            stdout.write(f"  {k} = {v}\n")
                continue
            if cmd == "bt":
                for depth, frame in enumerate(reversed(call_stack)):
                    stdout.write(f"  #{depth} {frame}\n")
                continue
            if cmd in ("log", "logs"):
                if not log_events:
                    stdout.write("(no log events)\n")
                else:
                    for idx, ev in enumerate(log_events):
                        val_s = f" val={ev['val']}" if ev["val"] is not None else ""
                        stdout.write(f"  #{idx} [{ev['level']}] line {ev['line']} ({ev['fn']}): {ev['msg']}{val_s}\n")
                continue
            if cmd in ("l", "list"):
                if line > 0:
                    _show_source(line)
                continue
            if cmd in ("h", "help"):
                stdout.write(
                    "Commands:\n"
                    "  b <line>  set breakpoint at source line\n"
                    "  c         continue execution\n"
                    "  s / n     step to next statement\n"
                    "  p <var>   print variable value\n"
                    "  vars      list all local variables\n"
                    "  bt        show call backtrace\n"
                    "  logs      show captured std.log flight-recorder events\n"
                    "  l         list source around current line\n"
                    "  q         quit debugger\n"
                )
                continue
            if cmd in ("q", "quit"):
                raise _QuitDebug()
            stdout.write(f"Unknown command '{cmd}' (type 'h' for help)\n")

    def _on_stmt(stmt: dict[str, Any], env: dict[str, Any], call_stack: list[str]) -> None:
        nonlocal started
        span = stmt.get("span", {})
        line = int(span.get("line", 0))
        if not started:
            started = True
            _prompt(stmt, env, call_stack)
            return
        if line in breakpoints:
            stdout.write(f"Hit breakpoint at {span.get('file', filename)}:{line}\n")
            _prompt(stmt, env, call_stack)
        elif step_mode:
            stdout.write(f"Stopped at {span.get('file', filename)}:{line} ({stmt['node']})\n")
            _prompt(stmt, env, call_stack)

    try:
        rc, prog_out = exec_core2(core2_ir, on_stmt=_on_stmt, log_events=log_events)
    except _QuitDebug:
        stdout.write("Debugger terminated.\n")
        return 0
    if prog_out:
        stdout.write(prog_out)
    stdout.write(f"Program exited with code {rc}\n")
    return rc
