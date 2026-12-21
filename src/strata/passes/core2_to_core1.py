from __future__ import annotations

import copy
import hashlib
import struct
from typing import Any

from strata.ir.nodes import SUPPORTED_ARCHS, copy_span, copy_tags
from strata.ir.span import LayerBoundaryError
from strata.ir.validator import validate_clobbers, validate_ir

LINUX_X86_64_SYS_READ = 0
LINUX_X86_64_SYS_WRITE = 1
LINUX_X86_64_SYS_CLOSE = 3
LINUX_X86_64_SYS_MMAP = 9
LINUX_X86_64_SYS_MPROTECT = 10
LINUX_X86_64_SYS_MUNMAP = 11
LINUX_X86_64_SYS_ACCESS = 21
LINUX_X86_64_SYS_NANOSLEEP = 35
LINUX_X86_64_SYS_SOCKET = 41
LINUX_X86_64_SYS_ACCEPT = 43
LINUX_X86_64_SYS_BIND = 49
LINUX_X86_64_SYS_LISTEN = 50
LINUX_X86_64_SYS_SETSOCKOPT = 54
LINUX_X86_64_SYS_EXIT = 60
LINUX_X86_64_SYS_RENAME = 82
LINUX_X86_64_SYS_MKDIR = 83
LINUX_X86_64_SYS_RMDIR = 84
LINUX_X86_64_SYS_UNLINK = 87
LINUX_X86_64_SYS_TIME = 201
LINUX_X86_64_SYS_CLOCK_GETTIME = 228
LINUX_X86_64_SYS_OPENAT = 257
AT_FDCWD = -100
OPEN_MODE_FLAGS: dict[int, int] = {
    0: 0,       # O_RDONLY
    1: 0x241,   # O_WRONLY | O_CREAT | O_TRUNC
    2: 0x441,   # O_WRONLY | O_CREAT | O_APPEND
    3: 0x241,   # O_WRONLY | O_CREAT | O_TRUNC (executable 0o755)
}
OPEN_DEFAULT_PERM = 0o644
OPEN_EXEC_PERM = 0o755
PROT_READ_WRITE = 3
PROT_READ_EXEC = 5
MAP_PRIVATE_ANONYMOUS = 0x22

# System V AMD64 calling convention argument registers
ARG_REGS: tuple[str, ...] = ("rdi", "rsi", "rdx", "rcx", "r8", "r9")
# Callee-saved registers preserved across Linux syscalls, calls, and idiv
VAR_REG_POOL: tuple[str, ...] = ("rbx", "r12", "r13", "r14", "r15")
# Scratch registers used for intermediate expression evaluation
SCRATCH_REG_POOL: tuple[str, ...] = ("r8", "r9", "r10", "r11")

_INVERT_CMP: dict[str, str] = {
    "==": "jne",
    "!=": "je",
    "<": "jge",
    "<=": "jg",
    ">": "jle",
    ">=": "jl",
}

_INVERT_F64_CMP: dict[str, str] = {
    "==": "jne",
    "!=": "je",
    "<": "jae",
    "<=": "ja",
    ">": "jbe",
    ">=": "jb",
}


def _has_div(expr: dict[str, Any]) -> bool:
    kind = expr["node"]
    if kind == "BinOp":
        return expr["op"] in ("/", "%") or _has_div(expr["left"]) or _has_div(expr["right"])
    if kind == "UnaryOp":
        return _has_div(expr["operand"])
    if kind == "CmpOp":
        return _has_div(expr["left"]) or _has_div(expr["right"])
    return False


def _has_call(expr: dict[str, Any]) -> bool:
    kind = expr["node"]
    if kind in ("CallExpr", "SoACount", "SoASum", "SoAMin", "SoAMax", "SoAFilterSum", "SysOpen", "SysReadTo", "SysReadBuf", "SysWriteBuf", "SysPathOp", "SysTime", "SysMonotonicNs", "SysSleepMs", "SysUiPresent", "AtomicAdd", "AtomicCas", "AtomicLoad", "AtomicStore", "AtomicFence", "ThreadSpawn", "ThreadJoin", "SysSubprocess", "SysShmAlloc", "SysShmFree", "SysWxExec", "SysTcpListen", "SysAccept"):
        return True
    if kind == "LoadByte":
        return _has_call(expr["index"]) or ("base" in expr and _has_call(expr["base"]))
    if kind == "SoALoad":
        return _has_call(expr["index"])
    if kind == "UnaryOp":
        return _has_call(expr["operand"])
    if kind in ("BinOp", "CmpOp", "BoolOp"):
        return _has_call(expr["left"]) or _has_call(expr["right"])
    return False


def _collect_expr_vars(expr: dict[str, Any], out: set[str]) -> None:
    kind = expr["node"]
    if kind == "VarLoad":
        out.add(expr["name"])
    elif kind == "SoALoad":
        out.add(expr["table"])
        _collect_expr_vars(expr["index"], out)
    elif kind in ("SoACount", "SoASum", "SoAMin", "SoAMax", "SoAFilterSum"):
        out.add(expr["table"])
    elif kind == "UnaryOp":
        _collect_expr_vars(expr["operand"], out)
    elif kind in ("BinOp", "CmpOp", "BoolOp"):
        _collect_expr_vars(expr["left"], out)
        _collect_expr_vars(expr["right"], out)
    elif kind == "CallExpr":
        for a in expr["args"]:
            _collect_expr_vars(a, out)
    elif kind == "LoadByte":
        if "base" in expr:
            _collect_expr_vars(expr["base"], out)
        elif "buf" in expr:
            out.add(expr["buf"])
        _collect_expr_vars(expr["index"], out)
    elif kind == "SliceEq":
        _collect_expr_vars(expr["ptr1"], out)
        _collect_expr_vars(expr["len1"], out)
        _collect_expr_vars(expr["ptr2"], out)
        _collect_expr_vars(expr["len2"], out)
    elif kind == "SysOpen":
        if "path_ptr" in expr:
            _collect_expr_vars(expr["path_ptr"], out)
        elif "path_buf" in expr:
            out.add(expr["path_buf"])
    elif kind == "SysReadTo":
        _collect_expr_vars(expr["in_fd"], out)
        _collect_expr_vars(expr["out_fd"], out)
    elif kind in ("SysReadBuf", "SysWriteBuf"):
        out.add(expr["buf"])
        _collect_expr_vars(expr["fd"], out)
        _collect_expr_vars(expr["length"], out)
    elif kind == "SysSleepMs":
        _collect_expr_vars(expr["ms"], out)
    elif kind == "SysUiPresent":
        _collect_expr_vars(expr["fb_ptr"], out)
        _collect_expr_vars(expr["width"], out)
        _collect_expr_vars(expr["height"], out)
    elif kind == "AtomicAdd":
        _collect_expr_vars(expr["ptr"], out)
        _collect_expr_vars(expr["delta"], out)
    elif kind == "AtomicCas":
        _collect_expr_vars(expr["ptr"], out)
        _collect_expr_vars(expr["expected"], out)
        _collect_expr_vars(expr["desired"], out)
    elif kind == "AtomicLoad":
        _collect_expr_vars(expr["ptr"], out)
    elif kind == "AtomicStore":
        _collect_expr_vars(expr["ptr"], out)
        _collect_expr_vars(expr["value"], out)
    elif kind == "ThreadSpawn":
        _collect_expr_vars(expr["arg"], out)
    elif kind == "ThreadJoin":
        _collect_expr_vars(expr["handle"], out)
    elif kind == "SysSubprocess":
        _collect_expr_vars(expr["cmd_ptr"], out)
    elif kind == "SysShmAlloc":
        _collect_expr_vars(expr["size"], out)
    elif kind == "SysShmFree":
        _collect_expr_vars(expr["ptr"], out)
        _collect_expr_vars(expr["size"], out)
    elif kind == "SysWxExec":
        _collect_expr_vars(expr["ptr"], out)
        _collect_expr_vars(expr["size"], out)
        _collect_expr_vars(expr["arg"], out)
    elif kind == "SysTcpListen":
        _collect_expr_vars(expr["port"], out)
    elif kind == "SysAccept":
        _collect_expr_vars(expr["fd"], out)


def _collect_stmt_vars(stmt: dict[str, Any], defs: set[str], uses: set[str]) -> None:
    kind = stmt["node"]
    if kind == "ArenaAlloc":
        defs.add(stmt["name"])
    elif kind == "ArenaFree":
        uses.add(stmt["name"])
    elif kind == "SoAStore":
        uses.add(stmt["table"])
        _collect_expr_vars(stmt["index"], uses)
        _collect_expr_vars(stmt["value"], uses)
    elif kind == "BufStore":
        uses.add(stmt["buf"])
        _collect_expr_vars(stmt["index"], uses)
        _collect_expr_vars(stmt["value"], uses)
    elif kind == "VarStore":
        _collect_expr_vars(stmt["value"], uses)
        defs.add(stmt["name"])
    elif kind == "SysExit":
        _collect_expr_vars(stmt["code"], uses)
    elif kind == "SysWriteInt":
        if "fd_expr" in stmt:
            _collect_expr_vars(stmt["fd_expr"], uses)
        _collect_expr_vars(stmt["value"], uses)
    elif kind == "SliceStore":
        defs.add(stmt["name"])
        defs.add(stmt["len_name"])
    elif kind == "SliceSubStore":
        defs.add(stmt["name"])
        defs.add(stmt["len_name"])
        _collect_expr_vars(stmt["base"], uses)
        _collect_expr_vars(stmt["start"], uses)
        _collect_expr_vars(stmt["end"], uses)
    elif kind == "SliceCallStore":
        defs.add(stmt["name"])
        defs.add(stmt["len_name"])
        _collect_expr_vars(stmt["call"], uses)
    elif kind == "ReturnSlice":
        _collect_expr_vars(stmt["ptr"], uses)
        _collect_expr_vars(stmt["length"], uses)
    elif kind == "ArgvStore":
        defs.add(stmt["name"])
        defs.add(stmt["len_name"])
        _collect_expr_vars(stmt["index"], uses)
    elif kind == "SysWriteSlice":
        if "fd_expr" in stmt:
            _collect_expr_vars(stmt["fd_expr"], uses)
        _collect_expr_vars(stmt["ptr"], uses)
        _collect_expr_vars(stmt["length"], uses)
    elif kind == "SysWrite":
        if "fd_expr" in stmt:
            _collect_expr_vars(stmt["fd_expr"], uses)
    elif kind == "SysClose":
        _collect_expr_vars(stmt["fd"], uses)
    elif kind == "ExprStmt":
        _collect_expr_vars(stmt["expr"], uses)
    elif kind == "ReturnStmt":
        _collect_expr_vars(stmt["value"], uses)
    elif kind == "IfStmt":
        _collect_expr_vars(stmt["cond"], uses)
        for s in stmt["then_body"]:
            _collect_stmt_vars(s, defs, uses)
        for s in stmt["else_body"]:
            _collect_stmt_vars(s, defs, uses)
    elif kind == "LoopStmt":
        _collect_expr_vars(stmt["cond"], uses)
        for s in stmt["body"]:
            _collect_stmt_vars(s, defs, uses)


def _emit_win64_call(
    instructions: list[dict[str, Any]],
    symbol: str,
    span: dict[str, Any],
    tags: list[str],
    *,
    setup: list[dict[str, Any]] | None = None,
    post: list[dict[str, Any]] | None = None,
    frame_bytes: int = 32,
) -> None:
    """Emit a 16-byte-aligned Win64 ABI indirect IAT call with shadow space."""
    instructions.extend(
        [
            {"node": "PushReg", "layer": "core1", "reg": "rbp", "span": copy_span(span), "tags": copy_tags(tags)},
            {"node": "MovReg", "layer": "core1", "dst": "rbp", "src": "rsp", "span": copy_span(span), "tags": copy_tags(tags)},
            {"node": "MovImm", "layer": "core1", "dst": "r11", "value": -16, "span": copy_span(span), "tags": copy_tags(tags)},
            {"node": "AndReg", "layer": "core1", "dst": "rsp", "src": "r11", "span": copy_span(span), "tags": copy_tags(tags)},
            {"node": "SubImm", "layer": "core1", "dst": "rsp", "imm": frame_bytes, "span": copy_span(span), "tags": copy_tags(tags)},
        ]
    )
    if setup:
        instructions.extend(setup)
    instructions.append({"node": "CallIndirectSym", "layer": "core1", "symbol": symbol, "span": copy_span(span), "tags": copy_tags(tags)})
    if post:
        instructions.extend(post)
    instructions.extend(
        [
            {"node": "MovReg", "layer": "core1", "dst": "rsp", "src": "rbp", "span": copy_span(span), "tags": copy_tags(tags)},
            {"node": "PopReg", "layer": "core1", "reg": "rbp", "span": copy_span(span), "tags": copy_tags(tags)},
        ]
    )


_LEAF_SAFE_NODES = frozenset(
    {
        "VarStore",
        "VarLoad",
        "IntConst",
        "BinOp",
        "UnaryOp",
        "CmpOp",
        "IfStmt",
        "LoopStmt",
        "BreakStmt",
        "ContinueStmt",
        "ReturnStmt",
        "SoALoad",
        "SoAStore",
        "LoadByte",
        "StoreByte",
    }
)


def _is_pure_leaf_body(obj: Any) -> bool:
    """Return True if a Core 2 function body makes no calls/syscalls/bounds-checks and never clobbers rdi/rsi."""
    if isinstance(obj, list):
        return all(_is_pure_leaf_body(it) for it in obj)
    if isinstance(obj, dict):
        if "node" in obj:
            if obj["node"] not in _LEAF_SAFE_NODES:
                return False
            if "bound" in obj:
                return False
        for k, v in obj.items():
            if k in ("span", "tags"):
                continue
            if isinstance(v, (dict, list)) and not _is_pure_leaf_body(v):
                return False
    return True


def _collect_expr_weights(expr: dict[str, Any], weights: dict[str, int], w: int) -> None:
    kind = expr["node"]
    if kind == "VarLoad":
        name = expr["name"]
        weights[name] = weights.get(name, 0) + w
        return
    if kind in ("SoALoad", "SoACount", "SoASum", "SoAMin", "SoAMax", "SoAFilterSum"):
        tname = expr["table"]
        weights[tname] = weights.get(tname, 0) + w
    elif kind == "LoadByte" and "buf" in expr:
        bname = expr["buf"]
        weights[bname] = weights.get(bname, 0) + w
    for k, v in expr.items():
        if k in ("span", "tags"):
            continue
        if isinstance(v, dict) and "node" in v:
            _collect_expr_weights(v, weights, w)
        elif isinstance(v, list):
            for it in v:
                if isinstance(it, dict) and "node" in it:
                    _collect_expr_weights(it, weights, w)


def _collect_stmt_weights(stmts: list[dict[str, Any]], weights: dict[str, int], depth: int = 0) -> None:
    w = 10 ** min(depth, 6)
    for stmt in stmts:
        kind = stmt["node"]
        if kind == "LoopStmt":
            _collect_expr_weights(stmt["cond"], weights, 10 ** min(depth + 1, 6))
            _collect_stmt_weights(stmt["body"], weights, depth + 1)
            continue
        if kind == "IfStmt":
            _collect_expr_weights(stmt["cond"], weights, w)
            _collect_stmt_weights(stmt["then_body"], weights, depth)
            _collect_stmt_weights(stmt["else_body"], weights, depth)
            continue
        if kind == "VarStore":
            name = stmt["name"]
            weights[name] = weights.get(name, 0) + w
            _collect_expr_weights(stmt["value"], weights, w)
            continue
        if kind == "SoAStore":
            tname = stmt["table"]
            weights[tname] = weights.get(tname, 0) + w
            _collect_expr_weights(stmt["index"], weights, w)
            _collect_expr_weights(stmt["value"], weights, w)
            continue
        if kind == "BufStore":
            bname = stmt["buf"]
            weights[bname] = weights.get(bname, 0) + w
            _collect_expr_weights(stmt["index"], weights, w)
            _collect_expr_weights(stmt["value"], weights, w)
            continue
        for k, v in stmt.items():
            if k in ("span", "tags"):
                continue
            if isinstance(v, dict) and "node" in v:
                _collect_expr_weights(v, weights, w)
            elif isinstance(v, list):
                for it in v:
                    if isinstance(it, dict) and "node" in it:
                        _collect_expr_weights(it, weights, w)


def _linear_scan_allocate(
    body: list[dict[str, Any]],
    param_names: list[str] | None = None,
    extra_regs: tuple[str, ...] = (),
    global_arenas: set[str] | None = None,
    prefer_caller_saved: bool = False,
) -> tuple[dict[str, str | int], int]:
    """Assign Core 2 variables (and hot global arenas) to x86-64 registers using loop-depth weighted coloring."""
    first_def: dict[str, int] = {}
    last_use: dict[str, int] = {}
    all_uses: set[str] = set()
    param_set = set(param_names) if param_names else set()

    if param_names:
        for p in param_names:
            first_def[p] = 0
            last_use[p] = 0

    for idx, stmt in enumerate(body):
        defs: set[str] = set()
        uses: set[str] = set()
        _collect_stmt_vars(stmt, defs, uses)
        all_uses |= uses
        for name in sorted(defs):
            if name not in first_def:
                first_def[name] = idx
            last_use[name] = max(last_use.get(name, idx), idx)
        for name in uses:
            last_use[name] = max(last_use.get(name, idx), idx)

    weights: dict[str, int] = {}
    _collect_stmt_weights(body, weights, depth=0)

    body_end = max(len(body) - 1, 0)
    # Candidates: (start, end, name, is_global_arena)
    candidates: list[tuple[int, int, str, bool]] = [
        (first_def[name], last_use[name], name, False) for name in first_def
    ]
    if global_arenas:
        for aname in sorted(global_arenas):
            if aname in all_uses and aname not in first_def:
                candidates.append((0, body_end, aname, True))

    # Sort by descending loop-depth weight so innermost-loop variables & arenas win registers first!
    candidates.sort(
        key=lambda item: (-weights.get(item[2], 1), 0 if item[2] in param_set else 1, item[0], item[2])
    )

    reg_pool = (*extra_regs, *VAR_REG_POOL) if (prefer_caller_saved and extra_regs) else (*VAR_REG_POOL, *extra_regs)
    reg_intervals: dict[str, list[tuple[int, int]]] = {r: [] for r in reg_pool}
    assigned: dict[str, str | int] = {}
    spill_count = 0

    # For pure leaf functions, pin incoming parameters directly to their System V ABI arg regs
    # whenever those registers are safe in `extra_regs`, saving prologue moves and callee-saved pushes.
    if prefer_caller_saved and param_names and extra_regs:
        for idx, pname in enumerate(param_names):
            if idx < len(ARG_REGS) and ARG_REGS[idx] in extra_regs:
                areg = ARG_REGS[idx]
                assigned[pname] = areg
                reg_intervals[areg].append((0, last_use[pname]))

    for start, end, name, is_global in candidates:
        if name in assigned:
            continue
        # Incoming params arrive in ARG_REGS (rdi, rsi, ...), so never assign them caller-saved extra_regs
        allowed_pool = VAR_REG_POOL if name in param_set else reg_pool
        chosen: str | None = None
        for r in allowed_pool:
            if all(e < start or s > end for s, e in reg_intervals[r]):
                chosen = r
                break
        if chosen is not None:
            assigned[name] = chosen
            reg_intervals[chosen].append((start, end))
        elif not is_global:
            spill_count += 1
            assigned[name] = -(spill_count * 8)

    return assigned, spill_count


def _emit_load_var(
    loc: str | int,
    dst_reg: str,
    span: dict[str, Any],
    tags: list[str],
    instructions: list[dict[str, Any]],
) -> None:
    if isinstance(loc, int):
        instructions.append(
            {"node": "LoadFrame64", "layer": "core1", "dst": dst_reg, "offset": loc, "span": copy_span(span), "tags": copy_tags(tags)}
        )
    elif loc != dst_reg:
        instructions.append(
            {"node": "MovReg", "layer": "core1", "dst": dst_reg, "src": loc, "span": copy_span(span), "tags": copy_tags(tags)}
        )


def _emit_load_table_base(
    tname: str,
    dst_reg: str,
    var_regs: dict[str, str | int],
    span: dict[str, Any],
    tags: list[str],
    instructions: list[dict[str, Any]],
) -> None:
    if tname not in var_regs:
        instructions.append({"node": "MovSym", "layer": "core1", "dst": dst_reg, "symbol": f".global.arena_{tname}", "span": span, "tags": copy_tags(tags)})
        instructions.append({"node": "LoadMem64", "layer": "core1", "dst": dst_reg, "addr": dst_reg, "span": copy_span(span), "tags": copy_tags(tags)})
    else:
        _emit_load_var(var_regs[tname], dst_reg, span, tags, instructions)


def _emit_store_var(
    loc: str | int,
    src_reg: str,
    span: dict[str, Any],
    tags: list[str],
    instructions: list[dict[str, Any]],
) -> None:
    if isinstance(loc, int):
        instructions.append(
            {"node": "StoreFrame64", "layer": "core1", "offset": loc, "src": src_reg, "span": copy_span(span), "tags": copy_tags(tags)}
        )
    elif loc != src_reg:
        instructions.append(
            {"node": "MovReg", "layer": "core1", "dst": loc, "src": src_reg, "span": copy_span(span), "tags": copy_tags(tags)}
        )


def _emit_bounds_check(
    idx_reg: str,
    bound: int,
    span: dict[str, Any],
    tags: list[str],
    instructions: list[dict[str, Any]],
    state: _LowerState,
) -> None:
    """Emit unsigned bounds check: panic with file:line on stderr and exit 101 if idx >=u bound."""
    bid = state.next_id()
    ok_lbl = f".L_bc_ok_{bid}"
    msg_lbl = f".rodata.{len(state.rodata)}"
    msg = f"PANIC: index out of bounds at {span['file']}:{span['line']}\n".encode("utf-8")
    state.rodata.append({"label": msg_lbl, "bytes": msg.hex(), "span": copy_span(span)})
    tmp = "r11" if idx_reg != "r11" else "r10"
    instructions.extend(
        [
            {"node": "MovImm", "layer": "core1", "dst": tmp, "value": bound, "span": copy_span(span), "tags": copy_tags(tags)},
            {"node": "CmpReg", "layer": "core1", "left": idx_reg, "right": tmp, "span": copy_span(span), "tags": copy_tags(tags)},
            {"node": "Jcc", "layer": "core1", "cond": "jb", "target": ok_lbl, "span": copy_span(span), "tags": copy_tags(tags)},
            {"node": "MovImm", "layer": "core1", "dst": "rax", "value": LINUX_X86_64_SYS_WRITE, "span": copy_span(span), "tags": copy_tags(tags)},
            {"node": "MovImm", "layer": "core1", "dst": "rdi", "value": 2, "span": copy_span(span), "tags": copy_tags(tags)},
            {"node": "MovSym", "layer": "core1", "dst": "rsi", "symbol": msg_lbl, "span": copy_span(span), "tags": copy_tags(tags)},
            {"node": "MovImm", "layer": "core1", "dst": "rdx", "value": len(msg), "span": copy_span(span), "tags": copy_tags(tags)},
            {"node": "Syscall", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)},
            {"node": "MovImm", "layer": "core1", "dst": "rax", "value": LINUX_X86_64_SYS_EXIT, "span": copy_span(span), "tags": copy_tags(tags)},
            {"node": "MovImm", "layer": "core1", "dst": "rdi", "value": 101, "span": copy_span(span), "tags": copy_tags(tags)},
            {"node": "Syscall", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)},
            {"node": "Label", "layer": "core1", "name": ok_lbl, "span": copy_span(span), "tags": copy_tags(tags)},
        ]
    )


def _emit_expr(
    expr: dict[str, Any],
    target_reg: str,
    var_regs: dict[str, str],
    scratch_idx: int,
    instructions: list[dict[str, Any]],
    tags: list[str],
    state: _LowerState | None = None,
) -> None:
    kind = expr["node"]
    span = copy_span(expr["span"])

    if kind == "IntConst":
        instructions.append(
            {
                "node": "MovImm",
                "layer": "core1",
                "dst": target_reg,
                "value": expr["value"],
                "span": span,
                "tags": copy_tags(tags),
            }
        )
        return

    if kind == "SliceConst":
        assert state is not None
        label = f".rodata.{len(state.rodata)}"
        raw_bytes = expr["data"].encode("utf-8") + b"\x00"
        state.rodata.append({"label": label, "bytes": raw_bytes.hex(), "span": copy_span(span)})
        instructions.append(
            {
                "node": "MovSym",
                "layer": "core1",
                "dst": target_reg,
                "symbol": label,
                "span": span,
                "tags": copy_tags(tags),
            }
        )
        return

    if kind == "BoolConst":
        instructions.append(
            {
                "node": "MovImm",
                "layer": "core1",
                "dst": target_reg,
                "value": 1 if expr["value"] else 0,
                "span": span,
                "tags": copy_tags(tags),
            }
        )
        return

    if kind == "FloatConst":
        bits = struct.unpack("<q", struct.pack("<d", float(expr["value"])))[0]
        instructions.append(
            {
                "node": "MovImm",
                "layer": "core1",
                "dst": target_reg,
                "value": bits,
                "span": span,
                "tags": copy_tags(tags),
            }
        )
        return

    if kind == "VarLoad":
        vname = expr["name"]
        if vname in var_regs:
            _emit_load_var(var_regs[vname], target_reg, span, tags, instructions)
        elif state is not None and vname in state.global_arenas:
            instructions.append({"node": "MovSym", "layer": "core1", "dst": target_reg, "symbol": f".global.arena_{vname}", "span": span, "tags": copy_tags(tags)})
            instructions.append({"node": "LoadMem64", "layer": "core1", "dst": target_reg, "addr": target_reg, "span": copy_span(span), "tags": copy_tags(tags)})
        else:
            raise KeyError(vname)
        return

    if kind == "LoadByte":
        if scratch_idx >= len(SCRATCH_REG_POOL):
            raise LayerBoundaryError("Scratch pool exhausted for LoadByte", layer="core1")
        idx_reg = SCRATCH_REG_POOL[scratch_idx]
        if "buf" in expr:
            bname = expr["buf"]
            if bname in var_regs:
                _emit_load_var(var_regs[bname], target_reg, span, tags, instructions)
            else:
                instructions.append({"node": "MovSym", "layer": "core1", "dst": target_reg, "symbol": f".global.arena_{bname}", "span": span, "tags": copy_tags(tags)})
                instructions.append({"node": "LoadMem64", "layer": "core1", "dst": target_reg, "addr": target_reg, "span": copy_span(span), "tags": copy_tags(tags)})
        else:
            _emit_expr(expr["base"], target_reg, var_regs, scratch_idx, instructions, tags, state)
        _emit_expr(expr["index"], idx_reg, var_regs, scratch_idx + 1, instructions, tags, state)
        if "bound" in expr and state is not None:
            _emit_bounds_check(idx_reg, int(expr["bound"]), span, tags, instructions, state)
        instructions.append({"node": "AddReg", "layer": "core1", "dst": target_reg, "src": idx_reg, "span": span, "tags": copy_tags(tags)})
        instructions.append({"node": "LoadMemByte", "layer": "core1", "dst": target_reg, "addr": target_reg, "span": copy_span(span), "tags": copy_tags(tags)})
        return

    if kind == "SoALoad":
        _emit_expr(expr["index"], target_reg, var_regs, scratch_idx, instructions, tags, state)
        if "bound" in expr and state is not None:
            _emit_bounds_check(target_reg, int(expr["bound"]), span, tags, instructions, state)
        stride = expr.get("stride", 8)
        if stride == 8:
            instructions.append(
                {"node": "ShlImm", "layer": "core1", "dst": target_reg, "imm": 3, "span": span, "tags": copy_tags(tags)}
            )
        else:
            off_reg = SCRATCH_REG_POOL[scratch_idx]
            instructions.append(
                {"node": "MovImm", "layer": "core1", "dst": off_reg, "value": stride, "span": copy_span(span), "tags": copy_tags(tags)}
            )
            instructions.append(
                {"node": "MulReg", "layer": "core1", "dst": target_reg, "src": off_reg, "span": copy_span(span), "tags": copy_tags(tags)}
            )
        col_offset = expr["col_offset"]
        if col_offset > 0:
            if scratch_idx >= len(SCRATCH_REG_POOL):
                raise LayerBoundaryError("Scratch register pool exhausted for SoALoad offset", layer="core1")
            off_reg = SCRATCH_REG_POOL[scratch_idx]
            instructions.append(
                {"node": "MovImm", "layer": "core1", "dst": off_reg, "value": col_offset, "span": copy_span(span), "tags": copy_tags(tags)}
            )
            instructions.append(
                {"node": "AddReg", "layer": "core1", "dst": target_reg, "src": off_reg, "span": copy_span(span), "tags": copy_tags(tags)}
            )
        tname = expr["table"]
        if tname not in var_regs:
            base_tmp = SCRATCH_REG_POOL[scratch_idx]
            instructions.append({"node": "MovSym", "layer": "core1", "dst": base_tmp, "symbol": f".global.arena_{tname}", "span": span, "tags": copy_tags(tags)})
            instructions.append({"node": "LoadMem64", "layer": "core1", "dst": base_tmp, "addr": base_tmp, "span": copy_span(span), "tags": copy_tags(tags)})
            instructions.append({"node": "AddReg", "layer": "core1", "dst": target_reg, "src": base_tmp, "span": copy_span(span), "tags": copy_tags(tags)})
        else:
            tbl_loc = var_regs[tname]
            if isinstance(tbl_loc, int):
                base_tmp = SCRATCH_REG_POOL[scratch_idx]
                _emit_load_var(tbl_loc, base_tmp, span, tags, instructions)
                instructions.append(
                    {"node": "AddReg", "layer": "core1", "dst": target_reg, "src": base_tmp, "span": copy_span(span), "tags": copy_tags(tags)}
                )
            else:
                instructions.append(
                    {"node": "AddReg", "layer": "core1", "dst": target_reg, "src": tbl_loc, "span": copy_span(span), "tags": copy_tags(tags)}
                )
        instructions.append(
            {"node": "LoadMem64", "layer": "core1", "dst": target_reg, "addr": target_reg, "span": copy_span(span), "tags": copy_tags(tags)}
        )
        return

    if kind == "SoACount":
        assert state is not None
        simd = expr["simd"]
        state.simd_diagnostics.append(copy.deepcopy(simd))
        has_const = "right_const" in expr
        l_off = expr["left_offset"]
        op = expr["op"]
        right_const = int(expr["right_const"]) if has_const else 0
        r_off = 0 if has_const else expr["right_offset"]
        if not has_const and op == "<":
            l_off, r_off, op = r_off, l_off, ">"

        _emit_load_table_base(expr["table"], "r8", var_regs, span, tags, instructions)
        if not has_const:
            instructions.append({"node": "MovReg", "layer": "core1", "dst": "r9", "src": "r8", "span": copy_span(span), "tags": copy_tags(tags)})
        if l_off > 0:
            instructions.append({"node": "MovImm", "layer": "core1", "dst": "r10", "value": l_off, "span": copy_span(span), "tags": copy_tags(tags)})
            instructions.append({"node": "AddReg", "layer": "core1", "dst": "r8", "src": "r10", "span": copy_span(span), "tags": copy_tags(tags)})
        if not has_const and r_off > 0:
            instructions.append({"node": "MovImm", "layer": "core1", "dst": "r10", "value": r_off, "span": copy_span(span), "tags": copy_tags(tags)})
            instructions.append({"node": "AddReg", "layer": "core1", "dst": "r9", "src": "r10", "span": copy_span(span), "tags": copy_tags(tags)})

        vec_iters = simd["vec_iters"]
        tail_rows = simd["tail_rows"]
        if vec_iters > 0:
            lid = state.next_id()
            loop_lbl = f".L_simd_cnt_{lid}"
            if has_const:
                c_lbl = f".rodata.simd_c_{len(state.rodata)}"
                state.rodata.append(
                    {
                        "label": c_lbl,
                        "bytes": right_const.to_bytes(8, "little", signed=True).hex(),
                        "span": copy_span(span),
                    }
                )
                instructions.append({"node": "MovSym", "layer": "core1", "dst": "r9", "symbol": c_lbl, "span": copy_span(span), "tags": copy_tags(tags)})
                instructions.append({"node": "Avx2BroadcastYmm2", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)})
            instructions.extend(
                [
                    {"node": "Avx2ZeroYmm0", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "r10", "value": vec_iters, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "r11", "value": 0, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Label", "layer": "core1", "name": loop_lbl, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Avx2LoadYmm", "layer": "core1", "ymm": 1, "addr": "r8", "span": copy_span(span), "tags": copy_tags(tags)},
                ]
            )
            if not has_const:
                instructions.append({"node": "Avx2LoadYmm", "layer": "core1", "ymm": 2, "addr": "r9", "span": copy_span(span), "tags": copy_tags(tags)})
            instructions.extend(
                [
                    {"node": "Avx2CmpYmm", "layer": "core1", "op": op, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Avx2SubYmm0", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "AddImm", "layer": "core1", "dst": "r8", "imm": 32, "span": copy_span(span), "tags": copy_tags(tags)},
                ]
            )
            if not has_const:
                instructions.append({"node": "AddImm", "layer": "core1", "dst": "r9", "imm": 32, "span": copy_span(span), "tags": copy_tags(tags)})
            instructions.extend(
                [
                    {"node": "SubImm", "layer": "core1", "dst": "r10", "imm": 1, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "CmpReg", "layer": "core1", "left": "r10", "right": "r11", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Jcc", "layer": "core1", "cond": "jne", "target": loop_lbl, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Avx2HsumYmm0ToRax", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Avx2ZeroUpper", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)},
                ]
            )
        else:
            instructions.append({"node": "MovImm", "layer": "core1", "dst": "rax", "value": 0, "span": copy_span(span), "tags": copy_tags(tags)})

        if tail_rows > 0:
            tid = state.next_id()
            t_loop = f".L_simd_tail_{tid}"
            t_skip = f".L_simd_skip_{tid}"
            inv_jcc = _INVERT_CMP[op]
            step = expr.get("stride", 8)
            instructions.extend(
                [
                    {"node": "MovImm", "layer": "core1", "dst": "r10", "value": tail_rows, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "r11", "value": 0, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Label", "layer": "core1", "name": t_loop, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "LoadMem64", "layer": "core1", "dst": "rcx", "addr": "r8", "span": copy_span(span), "tags": copy_tags(tags)},
                    (
                        {"node": "MovImm", "layer": "core1", "dst": "rdx", "value": right_const, "span": copy_span(span), "tags": copy_tags(tags)}
                        if has_const
                        else {"node": "LoadMem64", "layer": "core1", "dst": "rdx", "addr": "r9", "span": copy_span(span), "tags": copy_tags(tags)}
                    ),
                    {"node": "CmpReg", "layer": "core1", "left": "rcx", "right": "rdx", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Jcc", "layer": "core1", "cond": inv_jcc, "target": t_skip, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "AddImm", "layer": "core1", "dst": "rax", "imm": 1, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Label", "layer": "core1", "name": t_skip, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "AddImm", "layer": "core1", "dst": "r8", "imm": step, "span": copy_span(span), "tags": copy_tags(tags)},
                ]
            )
            if not has_const:
                instructions.append({"node": "AddImm", "layer": "core1", "dst": "r9", "imm": step, "span": copy_span(span), "tags": copy_tags(tags)})
            instructions.extend(
                [
                    {"node": "SubImm", "layer": "core1", "dst": "r10", "imm": 1, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "CmpReg", "layer": "core1", "left": "r10", "right": "r11", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Jcc", "layer": "core1", "cond": "jne", "target": t_loop, "span": copy_span(span), "tags": copy_tags(tags)},
                ]
            )
        if target_reg != "rax":
            instructions.append({"node": "MovReg", "layer": "core1", "dst": target_reg, "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)})
        return

    if kind == "SoASum":
        assert state is not None
        simd = expr["simd"]
        state.simd_diagnostics.append(copy.deepcopy(simd))
        c_off = expr["col_offset"]
        _emit_load_table_base(expr["table"], "r8", var_regs, span, tags, instructions)
        if c_off > 0:
            instructions.append({"node": "MovImm", "layer": "core1", "dst": "r10", "value": c_off, "span": copy_span(span), "tags": copy_tags(tags)})
            instructions.append({"node": "AddReg", "layer": "core1", "dst": "r8", "src": "r10", "span": copy_span(span), "tags": copy_tags(tags)})

        vec_iters = simd["vec_iters"]
        tail_rows = simd["tail_rows"]
        if vec_iters > 0:
            lid = state.next_id()
            loop_lbl = f".L_simd_sum_{lid}"
            instructions.extend(
                [
                    {"node": "Avx2ZeroYmm0", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "r10", "value": vec_iters, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "r11", "value": 0, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Label", "layer": "core1", "name": loop_lbl, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Avx2LoadYmm", "layer": "core1", "ymm": 1, "addr": "r8", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Avx2AddYmm0", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "AddImm", "layer": "core1", "dst": "r8", "imm": 32, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "SubImm", "layer": "core1", "dst": "r10", "imm": 1, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "CmpReg", "layer": "core1", "left": "r10", "right": "r11", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Jcc", "layer": "core1", "cond": "jne", "target": loop_lbl, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Avx2HsumYmm0ToRax", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Avx2ZeroUpper", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)},
                ]
            )
        else:
            instructions.append({"node": "MovImm", "layer": "core1", "dst": "rax", "value": 0, "span": copy_span(span), "tags": copy_tags(tags)})

        if tail_rows > 0:
            tid = state.next_id()
            t_loop = f".L_simd_sum_tail_{tid}"
            instructions.extend(
                [
                    {"node": "MovImm", "layer": "core1", "dst": "r10", "value": tail_rows, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "r11", "value": 0, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Label", "layer": "core1", "name": t_loop, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "LoadMem64", "layer": "core1", "dst": "rcx", "addr": "r8", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "AddReg", "layer": "core1", "dst": "rax", "src": "rcx", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "AddImm", "layer": "core1", "dst": "r8", "imm": 8, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "SubImm", "layer": "core1", "dst": "r10", "imm": 1, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "CmpReg", "layer": "core1", "left": "r10", "right": "r11", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Jcc", "layer": "core1", "cond": "jne", "target": t_loop, "span": copy_span(span), "tags": copy_tags(tags)},
                ]
            )
        if target_reg != "rax":
            instructions.append({"node": "MovReg", "layer": "core1", "dst": target_reg, "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)})
        return

    if kind in ("SoAMin", "SoAMax"):
        assert state is not None
        c_off = expr["col_offset"]
        stride = expr.get("stride", 8)
        rows = expr["rows"]
        lid = state.next_id()
        l_loop = f".L_ext_{lid}"
        l_skip = f".L_ext_skip_{lid}"
        # r8 = col ptr; rax = [r8] (initial min/max); r8 += stride; r10 = rows - 1
        _emit_load_table_base(expr["table"], "r8", var_regs, span, tags, instructions)
        if c_off > 0:
            instructions.append({"node": "MovImm", "layer": "core1", "dst": "r10", "value": c_off, "span": copy_span(span), "tags": copy_tags(tags)})
            instructions.append({"node": "AddReg", "layer": "core1", "dst": "r8", "src": "r10", "span": copy_span(span), "tags": copy_tags(tags)})
        instructions.append({"node": "LoadMem64", "layer": "core1", "dst": "rax", "addr": "r8", "span": copy_span(span), "tags": copy_tags(tags)})
        if rows > 1:
            skip_cond = "jge" if kind == "SoAMin" else "jle"
            instructions.extend(
                [
                    {"node": "AddImm", "layer": "core1", "dst": "r8", "imm": stride, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "r10", "value": rows - 1, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "r11", "value": 0, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Label", "layer": "core1", "name": l_loop, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "LoadMem64", "layer": "core1", "dst": "rcx", "addr": "r8", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "CmpReg", "layer": "core1", "left": "rcx", "right": "rax", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Jcc", "layer": "core1", "cond": skip_cond, "target": l_skip, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovReg", "layer": "core1", "dst": "rax", "src": "rcx", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Label", "layer": "core1", "name": l_skip, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "AddImm", "layer": "core1", "dst": "r8", "imm": stride, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "SubImm", "layer": "core1", "dst": "r10", "imm": 1, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "CmpReg", "layer": "core1", "left": "r10", "right": "r11", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Jcc", "layer": "core1", "cond": "jne", "target": l_loop, "span": copy_span(span), "tags": copy_tags(tags)},
                ]
            )
        if target_reg != "rax":
            instructions.append({"node": "MovReg", "layer": "core1", "dst": target_reg, "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)})
        return

    if kind == "SoAFilterSum":
        assert state is not None
        # Zero-allocation single-pass fused loop: sum(sum_col) where left_col op right_col
        l_off = expr["left_offset"]
        r_off = expr["right_offset"]
        s_off = expr["sum_offset"]
        stride = expr.get("stride", 8)
        rows = expr["rows"]
        op = expr["op"]
        skip_cond = {">": "jle", "<": "jge", "==": "jne"}[op]
        lid = state.next_id()
        l_loop = f".L_fsum_{lid}"
        l_skip = f".L_fsum_skip_{lid}"
        # r8 = left ptr, r9 = right ptr, rsi = sum ptr, r10 = rows, rax = 0
        _emit_load_table_base(expr["table"], "r8", var_regs, span, tags, instructions)
        instructions.extend(
            [
                {"node": "MovReg", "layer": "core1", "dst": "r9", "src": "r8", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "MovReg", "layer": "core1", "dst": "rsi", "src": "r8", "span": copy_span(span), "tags": copy_tags(tags)},
            ]
        )
        for reg_p, off_v in (("r8", l_off), ("r9", r_off), ("rsi", s_off)):
            if off_v > 0:
                instructions.append({"node": "MovImm", "layer": "core1", "dst": "r10", "value": off_v, "span": copy_span(span), "tags": copy_tags(tags)})
                instructions.append({"node": "AddReg", "layer": "core1", "dst": reg_p, "src": "r10", "span": copy_span(span), "tags": copy_tags(tags)})
        instructions.extend(
            [
                {"node": "MovImm", "layer": "core1", "dst": "r10", "value": rows, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "MovImm", "layer": "core1", "dst": "r11", "value": 0, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "MovImm", "layer": "core1", "dst": "rax", "value": 0, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "Label", "layer": "core1", "name": l_loop, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "LoadMem64", "layer": "core1", "dst": "rcx", "addr": "r8", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "LoadMem64", "layer": "core1", "dst": "rdx", "addr": "r9", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "CmpReg", "layer": "core1", "left": "rcx", "right": "rdx", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "Jcc", "layer": "core1", "cond": skip_cond, "target": l_skip, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "LoadMem64", "layer": "core1", "dst": "rcx", "addr": "rsi", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "AddReg", "layer": "core1", "dst": "rax", "src": "rcx", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "Label", "layer": "core1", "name": l_skip, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "AddImm", "layer": "core1", "dst": "r8", "imm": stride, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "AddImm", "layer": "core1", "dst": "r9", "imm": stride, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "AddImm", "layer": "core1", "dst": "rsi", "imm": stride, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "SubImm", "layer": "core1", "dst": "r10", "imm": 1, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "CmpReg", "layer": "core1", "left": "r10", "right": "r11", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "Jcc", "layer": "core1", "cond": "jne", "target": l_loop, "span": copy_span(span), "tags": copy_tags(tags)},
            ]
        )
        if target_reg != "rax":
            instructions.append({"node": "MovReg", "layer": "core1", "dst": target_reg, "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)})
        return

    if kind == "SysTime":
        instructions.extend(
            [
                {"node": "MovImm", "layer": "core1", "dst": "rax", "value": LINUX_X86_64_SYS_TIME, "span": span, "tags": copy_tags(tags)},
                {"node": "MovImm", "layer": "core1", "dst": "rdi", "value": 0, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "Syscall", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)},
            ]
        )
        if target_reg != "rax":
            instructions.append({"node": "MovReg", "layer": "core1", "dst": target_reg, "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)})
        return

    if kind == "SysMonotonicNs":
        if state is not None and state.target == "windows-x86_64":
            _emit_win64_call(instructions, ".iat.GetTickCount64", span, tags)
            instructions.extend(
                [
                    {"node": "MovImm", "layer": "core1", "dst": "r8", "value": 1000000, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MulReg", "layer": "core1", "dst": "rax", "src": "r8", "span": copy_span(span), "tags": copy_tags(tags)},
                ]
            )
            if target_reg != "rax":
                instructions.append({"node": "MovReg", "layer": "core1", "dst": target_reg, "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)})
            return
        instructions.extend(
            [
                {"node": "SubImm", "layer": "core1", "dst": "rsp", "imm": 16, "span": span, "tags": copy_tags(tags)},
                {"node": "MovImm", "layer": "core1", "dst": "rax", "value": LINUX_X86_64_SYS_CLOCK_GETTIME, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "MovImm", "layer": "core1", "dst": "rdi", "value": 1, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "MovReg", "layer": "core1", "dst": "rsi", "src": "rsp", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "Syscall", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "PopReg", "layer": "core1", "reg": "rax", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "PopReg", "layer": "core1", "reg": "r9", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "MovImm", "layer": "core1", "dst": "r8", "value": 1000000000, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "MulReg", "layer": "core1", "dst": "rax", "src": "r8", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "AddReg", "layer": "core1", "dst": "rax", "src": "r9", "span": copy_span(span), "tags": copy_tags(tags)},
            ]
        )
        if target_reg != "rax":
            instructions.append({"node": "MovReg", "layer": "core1", "dst": target_reg, "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)})
        return

    if kind == "SysSleepMs":
        if state is not None and state.target == "windows-x86_64":
            _emit_expr(expr["ms"], "rcx", var_regs, 0, instructions, tags, state)
            _emit_win64_call(instructions, ".iat.Sleep", span, tags)
            instructions.append({"node": "MovImm", "layer": "core1", "dst": "rax", "value": 0, "span": copy_span(span), "tags": copy_tags(tags)})
            if target_reg != "rax":
                instructions.append({"node": "MovReg", "layer": "core1", "dst": target_reg, "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)})
            return
        _emit_expr(expr["ms"], "rax", var_regs, 0, instructions, tags, state)
        instructions.extend(
            [
                {"node": "MovImm", "layer": "core1", "dst": "r10", "value": 1000, "span": span, "tags": copy_tags(tags)},
                {"node": "Cqo", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "IdivReg", "layer": "core1", "src": "r10", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "MovImm", "layer": "core1", "dst": "r10", "value": 1000000, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "MulReg", "layer": "core1", "dst": "rdx", "src": "r10", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "PushReg", "layer": "core1", "reg": "rdx", "span": copy_span(span), "tags": copy_tags(tags)},  # tv_nsec
                {"node": "PushReg", "layer": "core1", "reg": "rax", "span": copy_span(span), "tags": copy_tags(tags)},  # tv_sec
                {"node": "MovImm", "layer": "core1", "dst": "rax", "value": LINUX_X86_64_SYS_NANOSLEEP, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "MovReg", "layer": "core1", "dst": "rdi", "src": "rsp", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "MovImm", "layer": "core1", "dst": "rsi", "value": 0, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "Syscall", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "AddImm", "layer": "core1", "dst": "rsp", "imm": 16, "span": copy_span(span), "tags": copy_tags(tags)},
            ]
        )
        if target_reg != "rax":
            instructions.append({"node": "MovReg", "layer": "core1", "dst": target_reg, "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)})
        return

    if kind == "SysUiPresent":
        if state is not None and state.target == "windows-x86_64":
            state.needs_win32_ui = True
            _emit_expr(expr["fb_ptr"], "rax", var_regs, 0, instructions, tags, state)
            instructions.append({"node": "PushReg", "layer": "core1", "reg": "rax", "span": span, "tags": copy_tags(tags)})
            _emit_expr(expr["width"], "rax", var_regs, 0, instructions, tags, state)
            instructions.append({"node": "PushReg", "layer": "core1", "reg": "rax", "span": copy_span(span), "tags": copy_tags(tags)})
            _emit_expr(expr["height"], "rdx", var_regs, 0, instructions, tags, state)
            instructions.append({"node": "PopReg", "layer": "core1", "reg": "rsi", "span": copy_span(span), "tags": copy_tags(tags)})
            instructions.append({"node": "PopReg", "layer": "core1", "reg": "rdi", "span": copy_span(span), "tags": copy_tags(tags)})
            instructions.append({"node": "Call", "layer": "core1", "target": ".L_rt_win32_ui_present", "span": copy_span(span), "tags": copy_tags(tags)})
            if target_reg != "rax":
                instructions.append({"node": "MovReg", "layer": "core1", "dst": target_reg, "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)})
            return
        instructions.append({"node": "MovImm", "layer": "core1", "dst": target_reg, "value": -1, "span": span, "tags": copy_tags(tags)})
        return

    if kind == "AtomicAdd":
        _emit_expr(expr["ptr"], "rax", var_regs, 0, instructions, tags, state)
        instructions.append({"node": "PushReg", "layer": "core1", "reg": "rax", "span": span, "tags": copy_tags(tags)})
        _emit_expr(expr["delta"], "rax", var_regs, 0, instructions, tags, state)
        instructions.append({"node": "PopReg", "layer": "core1", "reg": "rdi", "span": copy_span(span), "tags": copy_tags(tags)})
        instructions.append({"node": "LockXaddMem64", "layer": "core1", "addr": "rdi", "reg": "rax", "span": copy_span(span), "tags": copy_tags(tags)})
        if target_reg != "rax":
            instructions.append({"node": "MovReg", "layer": "core1", "dst": target_reg, "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)})
        return

    if kind == "AtomicCas":
        _emit_expr(expr["ptr"], "rax", var_regs, 0, instructions, tags, state)
        instructions.append({"node": "PushReg", "layer": "core1", "reg": "rax", "span": span, "tags": copy_tags(tags)})
        _emit_expr(expr["expected"], "rax", var_regs, 0, instructions, tags, state)
        instructions.append({"node": "PushReg", "layer": "core1", "reg": "rax", "span": copy_span(span), "tags": copy_tags(tags)})
        _emit_expr(expr["desired"], "rdx", var_regs, 0, instructions, tags, state)
        instructions.append({"node": "PopReg", "layer": "core1", "reg": "rax", "span": copy_span(span), "tags": copy_tags(tags)})
        instructions.append({"node": "PopReg", "layer": "core1", "reg": "rdi", "span": copy_span(span), "tags": copy_tags(tags)})
        instructions.append({"node": "LockCmpxchgMem64", "layer": "core1", "addr": "rdi", "reg": "rdx", "span": copy_span(span), "tags": copy_tags(tags)})
        if target_reg != "rax":
            instructions.append({"node": "MovReg", "layer": "core1", "dst": target_reg, "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)})
        return

    if kind == "AtomicLoad":
        _emit_expr(expr["ptr"], "rdi", var_regs, 0, instructions, tags, state)
        instructions.append({"node": "Mfence", "layer": "core1", "span": span, "tags": copy_tags(tags)})
        instructions.append({"node": "LoadMem64", "layer": "core1", "dst": target_reg, "addr": "rdi", "span": copy_span(span), "tags": copy_tags(tags)})
        return

    if kind == "AtomicStore":
        _emit_expr(expr["ptr"], "rax", var_regs, 0, instructions, tags, state)
        instructions.append({"node": "PushReg", "layer": "core1", "reg": "rax", "span": span, "tags": copy_tags(tags)})
        _emit_expr(expr["value"], "rsi", var_regs, 0, instructions, tags, state)
        instructions.append({"node": "PopReg", "layer": "core1", "reg": "rdi", "span": copy_span(span), "tags": copy_tags(tags)})
        instructions.append({"node": "StoreMem64", "layer": "core1", "addr": "rdi", "src": "rsi", "span": copy_span(span), "tags": copy_tags(tags)})
        instructions.append({"node": "Mfence", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)})
        instructions.append({"node": "MovImm", "layer": "core1", "dst": target_reg, "value": 0, "span": copy_span(span), "tags": copy_tags(tags)})
        return

    if kind == "AtomicFence":
        instructions.append({"node": "Mfence", "layer": "core1", "span": span, "tags": copy_tags(tags)})
        instructions.append({"node": "MovImm", "layer": "core1", "dst": target_reg, "value": 0, "span": copy_span(span), "tags": copy_tags(tags)})
        return

    if kind == "ThreadSpawn":
        assert state is not None
        state.needs_thread_rt = True
        _emit_expr(expr["arg"], "rsi", var_regs, 0, instructions, tags, state)
        instructions.append({"node": "MovSym", "layer": "core1", "dst": "rdi", "symbol": f".L_fn_{expr['callee']}", "span": span, "tags": copy_tags(tags)})
        instructions.append({"node": "Call", "layer": "core1", "target": ".L_rt_thread_spawn", "span": copy_span(span), "tags": copy_tags(tags)})
        if target_reg != "rax":
            instructions.append({"node": "MovReg", "layer": "core1", "dst": target_reg, "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)})
        return

    if kind == "ThreadJoin":
        assert state is not None
        state.needs_thread_rt = True
        _emit_expr(expr["handle"], "rdi", var_regs, 0, instructions, tags, state)
        instructions.append({"node": "Call", "layer": "core1", "target": ".L_rt_thread_join", "span": span, "tags": copy_tags(tags)})
        if target_reg != "rax":
            instructions.append({"node": "MovReg", "layer": "core1", "dst": target_reg, "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)})
        return

    if kind == "SysSubprocess":
        assert state is not None
        state.needs_subprocess_rt = True
        _emit_expr(expr["cmd_ptr"], "rdi", var_regs, 0, instructions, tags, state)
        instructions.append({"node": "Call", "layer": "core1", "target": ".L_rt_subprocess_run", "span": span, "tags": copy_tags(tags)})
        if target_reg != "rax":
            instructions.append({"node": "MovReg", "layer": "core1", "dst": target_reg, "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)})
        return

    if kind == "SysShmAlloc":
        _emit_expr(expr["size"], "rsi", var_regs, 0, instructions, tags, state)
        if state is not None and state.target == "windows-x86_64":
            # CreateFileMappingA(-1, 0, PAGE_READWRITE=4, 0, size, 0) -> MapViewOfFile(hMap, 0xF001F, 0, 0, size)
            instructions.extend(
                [
                    {"node": "PushReg", "layer": "core1", "reg": "r12", "span": span, "tags": copy_tags(tags)},
                    {"node": "PushReg", "layer": "core1", "reg": "r13", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovReg", "layer": "core1", "dst": "r12", "src": "rsi", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "PushReg", "layer": "core1", "reg": "rbp", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovReg", "layer": "core1", "dst": "rbp", "src": "rsp", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "r11", "value": -16, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "AndReg", "layer": "core1", "dst": "rsp", "src": "r11", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "SubImm", "layer": "core1", "dst": "rsp", "imm": 64, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "rcx", "value": -1, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "rdx", "value": 0, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "r8", "value": 4, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "r9", "value": 0, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovReg", "layer": "core1", "dst": "r11", "src": "rsp", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "AddImm", "layer": "core1", "dst": "r11", "imm": 32, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "StoreMem64", "layer": "core1", "addr": "r11", "src": "r12", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "StoreRspZero", "layer": "core1", "offset": 40, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "CallIndirectSym", "layer": "core1", "symbol": ".iat.CreateFileMappingA", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovReg", "layer": "core1", "dst": "r13", "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovReg", "layer": "core1", "dst": "rcx", "src": "r13", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "rdx", "value": 0xF001F, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "r8", "value": 0, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "r9", "value": 0, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovReg", "layer": "core1", "dst": "r11", "src": "rsp", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "AddImm", "layer": "core1", "dst": "r11", "imm": 32, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "StoreMem64", "layer": "core1", "addr": "r11", "src": "r12", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "CallIndirectSym", "layer": "core1", "symbol": ".iat.MapViewOfFile", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovReg", "layer": "core1", "dst": "r12", "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovReg", "layer": "core1", "dst": "rcx", "src": "r13", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "CallIndirectSym", "layer": "core1", "symbol": ".iat.CloseHandle", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovReg", "layer": "core1", "dst": "rax", "src": "r12", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovReg", "layer": "core1", "dst": "rsp", "src": "rbp", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "PopReg", "layer": "core1", "reg": "rbp", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "PopReg", "layer": "core1", "reg": "r13", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "PopReg", "layer": "core1", "reg": "r12", "span": copy_span(span), "tags": copy_tags(tags)},
                ]
            )
        else:
            # Linux: mmap(0, size, PROT_READ|PROT_WRITE=3, MAP_SHARED|MAP_ANONYMOUS=0x21, -1, 0)
            instructions.extend(
                [
                    {"node": "MovImm", "layer": "core1", "dst": "rax", "value": LINUX_X86_64_SYS_MMAP, "span": span, "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "rdi", "value": 0, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "rdx", "value": PROT_READ_WRITE, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "r10", "value": 0x21, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "r8", "value": -1, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "r9", "value": 0, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Syscall", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)},
                ]
            )
        if target_reg != "rax":
            instructions.append({"node": "MovReg", "layer": "core1", "dst": target_reg, "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)})
        return

    if kind == "SysShmFree":
        _emit_expr(expr["ptr"], "rax", var_regs, 0, instructions, tags, state)
        instructions.append({"node": "PushReg", "layer": "core1", "reg": "rax", "span": span, "tags": copy_tags(tags)})
        _emit_expr(expr["size"], "rsi", var_regs, 0, instructions, tags, state)
        instructions.append({"node": "PopReg", "layer": "core1", "reg": "rdi", "span": copy_span(span), "tags": copy_tags(tags)})
        if state is not None and state.target == "windows-x86_64":
            instructions.append({"node": "MovReg", "layer": "core1", "dst": "rcx", "src": "rdi", "span": copy_span(span), "tags": copy_tags(tags)})
            _emit_win64_call(instructions, ".iat.UnmapViewOfFile", span, tags)
        else:
            instructions.extend(
                [
                    {"node": "MovImm", "layer": "core1", "dst": "rax", "value": LINUX_X86_64_SYS_MUNMAP, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Syscall", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)},
                ]
            )
        if target_reg != "rax":
            instructions.append({"node": "MovReg", "layer": "core1", "dst": target_reg, "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)})
        return

    if kind == "SysWxExec":
        # Atomic strict W^X execution: validate page alignment, RW -> RX -> call -> RW (never RWX).
        _emit_expr(expr["ptr"], "rax", var_regs, 0, instructions, tags, state)
        instructions.append({"node": "PushReg", "layer": "core1", "reg": "rax", "span": span, "tags": copy_tags(tags)})
        _emit_expr(expr["size"], "rax", var_regs, 0, instructions, tags, state)
        instructions.append({"node": "PushReg", "layer": "core1", "reg": "rax", "span": copy_span(span), "tags": copy_tags(tags)})
        _emit_expr(expr["arg"], "rax", var_regs, 0, instructions, tags, state)
        instructions.append({"node": "PushReg", "layer": "core1", "reg": "rax", "span": copy_span(span), "tags": copy_tags(tags)})
        instructions.extend(
            [
                {"node": "PopReg", "layer": "core1", "reg": "rdx", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "PopReg", "layer": "core1", "reg": "rsi", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "PopReg", "layer": "core1", "reg": "rdi", "span": copy_span(span), "tags": copy_tags(tags)},
            ]
        )
        if state is not None and state.target == "windows-x86_64":
            instructions.append({"node": "MovImm", "layer": "core1", "dst": "rax", "value": -1, "span": copy_span(span), "tags": copy_tags(tags)})
        else:
            assert state is not None
            wid = state.next_id()
            l_fail = f".L_wx_fail_{wid}"
            l_done = f".L_wx_done_{wid}"
            instructions.extend(
                [
                    {"node": "PushReg", "layer": "core1", "reg": "r12", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "PushReg", "layer": "core1", "reg": "r13", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "PushReg", "layer": "core1", "reg": "r14", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "PushReg", "layer": "core1", "reg": "r15", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovReg", "layer": "core1", "dst": "r12", "src": "rdi", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovReg", "layer": "core1", "dst": "r13", "src": "rsi", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovReg", "layer": "core1", "dst": "r14", "src": "rdx", "span": copy_span(span), "tags": copy_tags(tags)},
                    # Require ptr > 0, size > 0, page-aligned ptr and size
                    {"node": "MovImm", "layer": "core1", "dst": "r11", "value": 0, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "CmpReg", "layer": "core1", "left": "r12", "right": "r11", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Jcc", "layer": "core1", "cond": "jle", "target": l_fail, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "CmpReg", "layer": "core1", "left": "r13", "right": "r11", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Jcc", "layer": "core1", "cond": "jle", "target": l_fail, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovReg", "layer": "core1", "dst": "r10", "src": "r12", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "rax", "value": 4095, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "AndReg", "layer": "core1", "dst": "r10", "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "CmpReg", "layer": "core1", "left": "r10", "right": "r11", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Jcc", "layer": "core1", "cond": "jne", "target": l_fail, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovReg", "layer": "core1", "dst": "r10", "src": "r13", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "AndReg", "layer": "core1", "dst": "r10", "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "CmpReg", "layer": "core1", "left": "r10", "right": "r11", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Jcc", "layer": "core1", "cond": "jne", "target": l_fail, "span": copy_span(span), "tags": copy_tags(tags)},
                    # mprotect(code_ptr, size, PROT_READ | PROT_EXEC)
                    {"node": "MovReg", "layer": "core1", "dst": "rdi", "src": "r12", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovReg", "layer": "core1", "dst": "rsi", "src": "r13", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "rdx", "value": PROT_READ_EXEC, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "rax", "value": LINUX_X86_64_SYS_MPROTECT, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Syscall", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "r11", "value": 0, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "CmpReg", "layer": "core1", "left": "rax", "right": "r11", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Jcc", "layer": "core1", "cond": "jne", "target": l_fail, "span": copy_span(span), "tags": copy_tags(tags)},
                    # Execute native code with arg0 in rdi
                    {"node": "MovReg", "layer": "core1", "dst": "rdi", "src": "r14", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "CallReg", "layer": "core1", "reg": "r12", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovReg", "layer": "core1", "dst": "r15", "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)},
                    # Immediately restore RW (strict W^X)
                    {"node": "MovReg", "layer": "core1", "dst": "rdi", "src": "r12", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovReg", "layer": "core1", "dst": "rsi", "src": "r13", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "rdx", "value": PROT_READ_WRITE, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "rax", "value": LINUX_X86_64_SYS_MPROTECT, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Syscall", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovReg", "layer": "core1", "dst": "rax", "src": "r15", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Jmp", "layer": "core1", "target": l_done, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Label", "layer": "core1", "name": l_fail, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "rax", "value": -1, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Label", "layer": "core1", "name": l_done, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "PopReg", "layer": "core1", "reg": "r15", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "PopReg", "layer": "core1", "reg": "r14", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "PopReg", "layer": "core1", "reg": "r13", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "PopReg", "layer": "core1", "reg": "r12", "span": copy_span(span), "tags": copy_tags(tags)},
                ]
            )
        if target_reg != "rax":
            instructions.append({"node": "MovReg", "layer": "core1", "dst": target_reg, "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)})
        return

    if kind == "SysPathOp":
        assert state is not None
        op = expr["op"]
        lbl1 = f".rodata.{len(state.rodata)}"
        state.rodata.append({"label": lbl1, "bytes": (expr["path"].encode("utf-8") + b"\x00").hex(), "span": copy_span(span)})
        if op == "mkdir":
            instructions.extend(
                [
                    {"node": "MovImm", "layer": "core1", "dst": "rax", "value": LINUX_X86_64_SYS_MKDIR, "span": span, "tags": copy_tags(tags)},
                    {"node": "MovSym", "layer": "core1", "dst": "rdi", "symbol": lbl1, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "rsi", "value": 0o755, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Syscall", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)},
                ]
            )
        elif op == "rmdir":
            instructions.extend(
                [
                    {"node": "MovImm", "layer": "core1", "dst": "rax", "value": LINUX_X86_64_SYS_RMDIR, "span": span, "tags": copy_tags(tags)},
                    {"node": "MovSym", "layer": "core1", "dst": "rdi", "symbol": lbl1, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Syscall", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)},
                ]
            )
        elif op == "remove":
            instructions.extend(
                [
                    {"node": "MovImm", "layer": "core1", "dst": "rax", "value": LINUX_X86_64_SYS_UNLINK, "span": span, "tags": copy_tags(tags)},
                    {"node": "MovSym", "layer": "core1", "dst": "rdi", "symbol": lbl1, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Syscall", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)},
                ]
            )
        elif op == "rename":
            lbl2 = f".rodata.{len(state.rodata)}"
            state.rodata.append({"label": lbl2, "bytes": (expr["path2"].encode("utf-8") + b"\x00").hex(), "span": copy_span(span)})
            instructions.extend(
                [
                    {"node": "MovImm", "layer": "core1", "dst": "rax", "value": LINUX_X86_64_SYS_RENAME, "span": span, "tags": copy_tags(tags)},
                    {"node": "MovSym", "layer": "core1", "dst": "rdi", "symbol": lbl1, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovSym", "layer": "core1", "dst": "rsi", "symbol": lbl2, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Syscall", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)},
                ]
            )
        elif op == "exists":
            eid = state.next_id()
            l_no = f".L_os_no_{eid}"
            l_done = f".L_os_done_{eid}"
            instructions.extend(
                [
                    {"node": "MovImm", "layer": "core1", "dst": "rax", "value": LINUX_X86_64_SYS_ACCESS, "span": span, "tags": copy_tags(tags)},
                    {"node": "MovSym", "layer": "core1", "dst": "rdi", "symbol": lbl1, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "rsi", "value": 0, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Syscall", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "r11", "value": 0, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "CmpReg", "layer": "core1", "left": "rax", "right": "r11", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Jcc", "layer": "core1", "cond": "jne", "target": l_no, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "rax", "value": 1, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Jmp", "layer": "core1", "target": l_done, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Label", "layer": "core1", "name": l_no, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "rax", "value": 0, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Label", "layer": "core1", "name": l_done, "span": copy_span(span), "tags": copy_tags(tags)},
                ]
            )
        if target_reg != "rax":
            instructions.append({"node": "MovReg", "layer": "core1", "dst": target_reg, "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)})
        return

    if kind == "SysArgc":
        instructions.append({"node": "MovSym", "layer": "core1", "dst": target_reg, "symbol": ".global.__argc", "span": span, "tags": copy_tags(tags)})
        instructions.append({"node": "LoadMem64", "layer": "core1", "dst": target_reg, "addr": target_reg, "span": copy_span(span), "tags": copy_tags(tags)})
        return

    if kind == "SysArgvPtr":
        instructions.append({"node": "MovSym", "layer": "core1", "dst": target_reg, "symbol": ".global.__argv", "span": span, "tags": copy_tags(tags)})
        instructions.append({"node": "LoadMem64", "layer": "core1", "dst": target_reg, "addr": target_reg, "span": copy_span(span), "tags": copy_tags(tags)})
        return

    if kind == "SysAccept":
        _emit_expr(expr["fd"], "rdi", var_regs, 0, instructions, tags, state)
        instructions.extend(
            [
                {"node": "MovImm", "layer": "core1", "dst": "rax", "value": LINUX_X86_64_SYS_ACCEPT, "span": span, "tags": copy_tags(tags)},
                {"node": "MovImm", "layer": "core1", "dst": "rsi", "value": 0, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "MovImm", "layer": "core1", "dst": "rdx", "value": 0, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "Syscall", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)},
            ]
        )
        if target_reg != "rax":
            instructions.append({"node": "MovReg", "layer": "core1", "dst": target_reg, "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)})
        return

    if kind == "SysTcpListen":
        _emit_expr(expr["port"], "rax", var_regs, 0, instructions, tags, state)
        instructions.extend(
            [
                {"node": "PushReg", "layer": "core1", "reg": "rax", "span": span, "tags": copy_tags(tags)},
                {"node": "SubImm", "layer": "core1", "dst": "rsp", "imm": 32, "span": copy_span(span), "tags": copy_tags(tags)},
                # socket(AF_INET=2, SOCK_STREAM=1, 0)
                {"node": "MovImm", "layer": "core1", "dst": "rax", "value": LINUX_X86_64_SYS_SOCKET, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "MovImm", "layer": "core1", "dst": "rdi", "value": 2, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "MovImm", "layer": "core1", "dst": "rsi", "value": 1, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "MovImm", "layer": "core1", "dst": "rdx", "value": 0, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "Syscall", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)},
                # [rsp+24] = srv_fd, [rsp+16] = 1 (SO_REUSEADDR)
                {"node": "MovReg", "layer": "core1", "dst": "r10", "src": "rsp", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "AddImm", "layer": "core1", "dst": "r10", "imm": 24, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "StoreMem64", "layer": "core1", "addr": "r10", "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "MovReg", "layer": "core1", "dst": "r10", "src": "rsp", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "AddImm", "layer": "core1", "dst": "r10", "imm": 16, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "MovImm", "layer": "core1", "dst": "r11", "value": 1, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "StoreMem64", "layer": "core1", "addr": "r10", "src": "r11", "span": copy_span(span), "tags": copy_tags(tags)},
                # setsockopt(srv_fd, SOL_SOCKET=1, SO_REUSEADDR=2, rsp+16, 4)
                {"node": "MovReg", "layer": "core1", "dst": "rdi", "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "MovImm", "layer": "core1", "dst": "rax", "value": LINUX_X86_64_SYS_SETSOCKOPT, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "MovImm", "layer": "core1", "dst": "rsi", "value": 1, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "MovImm", "layer": "core1", "dst": "rdx", "value": 2, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "MovImm", "layer": "core1", "dst": "r8", "value": 4, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "Syscall", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)},
                # Zero sockaddr_in [rsp..rsp+15]
                {"node": "MovImm", "layer": "core1", "dst": "r11", "value": 0, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "StoreMem64", "layer": "core1", "addr": "rsp", "src": "r11", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "MovReg", "layer": "core1", "dst": "r10", "src": "rsp", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "AddImm", "layer": "core1", "dst": "r10", "imm": 8, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "StoreMem64", "layer": "core1", "addr": "r10", "src": "r11", "span": copy_span(span), "tags": copy_tags(tags)},
                # sockaddr_in.sin_family = AF_INET (2) at [rsp+0]
                {"node": "MovReg", "layer": "core1", "dst": "r10", "src": "rsp", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "MovImm", "layer": "core1", "dst": "r11", "value": 2, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "StoreByte", "layer": "core1", "addr": "r10", "src": "r11", "span": copy_span(span), "tags": copy_tags(tags)},
                # Load port from [rsp+32], write htons(port) to [rsp+2] (hi) and [rsp+3] (lo)
                {"node": "MovReg", "layer": "core1", "dst": "r10", "src": "rsp", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "AddImm", "layer": "core1", "dst": "r10", "imm": 32, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "LoadMem64", "layer": "core1", "dst": "rax", "addr": "r10", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "MovReg", "layer": "core1", "dst": "r10", "src": "rsp", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "AddImm", "layer": "core1", "dst": "r10", "imm": 3, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "StoreByte", "layer": "core1", "addr": "r10", "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "MovImm", "layer": "core1", "dst": "rcx", "value": 8, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "SarCl", "layer": "core1", "dst": "rax", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "MovReg", "layer": "core1", "dst": "r10", "src": "rsp", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "AddImm", "layer": "core1", "dst": "r10", "imm": 2, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "StoreByte", "layer": "core1", "addr": "r10", "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)},
                # bind(srv_fd, rsp, 16)
                {"node": "MovReg", "layer": "core1", "dst": "r10", "src": "rsp", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "AddImm", "layer": "core1", "dst": "r10", "imm": 24, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "LoadMem64", "layer": "core1", "dst": "rdi", "addr": "r10", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "MovImm", "layer": "core1", "dst": "rax", "value": LINUX_X86_64_SYS_BIND, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "MovReg", "layer": "core1", "dst": "rsi", "src": "rsp", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "MovImm", "layer": "core1", "dst": "rdx", "value": 16, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "Syscall", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)},
                # listen(srv_fd, 128)
                {"node": "MovReg", "layer": "core1", "dst": "r10", "src": "rsp", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "AddImm", "layer": "core1", "dst": "r10", "imm": 24, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "LoadMem64", "layer": "core1", "dst": "rdi", "addr": "r10", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "MovImm", "layer": "core1", "dst": "rax", "value": LINUX_X86_64_SYS_LISTEN, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "MovImm", "layer": "core1", "dst": "rsi", "value": 128, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "Syscall", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)},
                # Return srv_fd
                {"node": "MovReg", "layer": "core1", "dst": "r10", "src": "rsp", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "AddImm", "layer": "core1", "dst": "r10", "imm": 24, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "LoadMem64", "layer": "core1", "dst": "rax", "addr": "r10", "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "AddImm", "layer": "core1", "dst": "rsp", "imm": 40, "span": copy_span(span), "tags": copy_tags(tags)},
            ]
        )
        if target_reg != "rax":
            instructions.append({"node": "MovReg", "layer": "core1", "dst": target_reg, "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)})
        return

    if kind == "SysOpen":
        assert state is not None
        flags = OPEN_MODE_FLAGS.get(expr["mode"], 0)
        perm = OPEN_EXEC_PERM if expr["mode"] == 3 else OPEN_DEFAULT_PERM
        if "path_ptr" in expr:
            _emit_expr(expr["path_ptr"], "rsi", var_regs, 0, instructions, tags, state)
        elif "path_buf" in expr:
            bname = expr["path_buf"]
            if bname in var_regs:
                _emit_load_var(var_regs[bname], "rsi", span, tags, instructions)
            else:
                instructions.append({"node": "MovSym", "layer": "core1", "dst": "rsi", "symbol": f".global.arena_{bname}", "span": span, "tags": copy_tags(tags)})
                instructions.append({"node": "LoadMem64", "layer": "core1", "dst": "rsi", "addr": "rsi", "span": copy_span(span), "tags": copy_tags(tags)})
        else:
            label = f".rodata.{len(state.rodata)}"
            cstr = expr["path"].encode("utf-8") + b"\x00"
            state.rodata.append({"label": label, "bytes": cstr.hex(), "span": copy_span(span)})
            instructions.append({"node": "MovSym", "layer": "core1", "dst": "rsi", "symbol": label, "span": copy_span(span), "tags": copy_tags(tags)})
        if state.target == "windows-x86_64":
            win_mode = expr["mode"]
            if win_mode == 0:
                win_access, win_share, win_disp = 0x80000000, 1, 3  # GENERIC_READ, FILE_SHARE_READ, OPEN_EXISTING
            elif win_mode == 2:
                win_access, win_share, win_disp = 0x00000004, 0, 4  # FILE_APPEND_DATA, 0, OPEN_ALWAYS
            else:
                win_access, win_share, win_disp = 0x40000000, 0, 2  # GENERIC_WRITE, 0, CREATE_ALWAYS
            instructions.extend(
                [
                    {"node": "PushReg", "layer": "core1", "reg": "rbp", "span": span, "tags": copy_tags(tags)},
                    {"node": "MovReg", "layer": "core1", "dst": "rbp", "src": "rsp", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "r11", "value": -16, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "AndReg", "layer": "core1", "dst": "rsp", "src": "r11", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "SubImm", "layer": "core1", "dst": "rsp", "imm": 64, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovReg", "layer": "core1", "dst": "rcx", "src": "rsi", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "rdx", "value": win_access, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "r8", "value": win_share, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "r9", "value": 0, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovReg", "layer": "core1", "dst": "r11", "src": "rsp", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "AddImm", "layer": "core1", "dst": "r11", "imm": 32, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "r10", "value": win_disp, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "StoreMem64", "layer": "core1", "addr": "r11", "src": "r10", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "AddImm", "layer": "core1", "dst": "r11", "imm": 8, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "r10", "value": 0x80, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "StoreMem64", "layer": "core1", "addr": "r11", "src": "r10", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "StoreRspZero", "layer": "core1", "offset": 48, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "CallIndirectSym", "layer": "core1", "symbol": ".iat.CreateFileA", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovReg", "layer": "core1", "dst": "rsp", "src": "rbp", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "PopReg", "layer": "core1", "reg": "rbp", "span": copy_span(span), "tags": copy_tags(tags)},
                ]
            )
            if target_reg != "rax":
                instructions.append({"node": "MovReg", "layer": "core1", "dst": target_reg, "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)})
            return
        instructions.extend(
            [
                {"node": "MovImm", "layer": "core1", "dst": "rax", "value": LINUX_X86_64_SYS_OPENAT, "span": span, "tags": copy_tags(tags)},
                {"node": "MovImm", "layer": "core1", "dst": "rdi", "value": AT_FDCWD, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "MovImm", "layer": "core1", "dst": "rdx", "value": flags, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "MovImm", "layer": "core1", "dst": "r10", "value": perm, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "Syscall", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)},
            ]
        )
        if target_reg != "rax":
            instructions.append({"node": "MovReg", "layer": "core1", "dst": target_reg, "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)})
        return

    if kind in ("SysReadBuf", "SysWriteBuf"):
        sys_nr = LINUX_X86_64_SYS_READ if kind == "SysReadBuf" else LINUX_X86_64_SYS_WRITE
        _emit_expr(expr["fd"], "rax", var_regs, 0, instructions, tags, state)
        instructions.append({"node": "PushReg", "layer": "core1", "reg": "rax", "span": copy_span(span), "tags": copy_tags(tags)})
        _emit_expr(expr["length"], "rdx", var_regs, 0, instructions, tags, state)
        instructions.append({"node": "PopReg", "layer": "core1", "reg": "rdi", "span": copy_span(span), "tags": copy_tags(tags)})
        bname = expr["buf"]
        if bname in var_regs:
            _emit_load_var(var_regs[bname], "rsi", span, tags, instructions)
        else:
            instructions.append({"node": "MovSym", "layer": "core1", "dst": "rsi", "symbol": f".global.arena_{bname}", "span": span, "tags": copy_tags(tags)})
            instructions.append({"node": "LoadMem64", "layer": "core1", "dst": "rsi", "addr": "rsi", "span": copy_span(span), "tags": copy_tags(tags)})
        if state is not None and state.target == "windows-x86_64":
            win_fn = ".iat.ReadFile" if kind == "SysReadBuf" else ".iat.WriteFile"
            wid = state.next_id()
            l_not1 = f".L_wbuf_not1_{wid}"
            l_not2 = f".L_wbuf_not2_{wid}"
            l_have_h = f".L_wbuf_haveh_{wid}"
            instructions.extend(
                [
                    {"node": "PushReg", "layer": "core1", "reg": "rdx", "span": span, "tags": copy_tags(tags)},
                    {"node": "PushReg", "layer": "core1", "reg": "rsi", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "PushReg", "layer": "core1", "reg": "rbp", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovReg", "layer": "core1", "dst": "rbp", "src": "rsp", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "r11", "value": -16, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "AndReg", "layer": "core1", "dst": "rsp", "src": "r11", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "SubImm", "layer": "core1", "dst": "rsp", "imm": 48, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovReg", "layer": "core1", "dst": "rcx", "src": "rdi", "span": copy_span(span), "tags": copy_tags(tags)},
                ]
            )
            if kind == "SysWriteBuf":
                # Map POSIX fd=1 -> STD_OUTPUT_HANDLE (-11), fd=2 -> STD_ERROR_HANDLE (-12)
                instructions.extend(
                    [
                        {"node": "MovImm", "layer": "core1", "dst": "r11", "value": 1, "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "CmpReg", "layer": "core1", "left": "rcx", "right": "r11", "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "Jcc", "layer": "core1", "cond": "jne", "target": l_not1, "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "MovImm", "layer": "core1", "dst": "rcx", "value": -11, "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "CallIndirectSym", "layer": "core1", "symbol": ".iat.GetStdHandle", "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "MovReg", "layer": "core1", "dst": "rcx", "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "Jmp", "layer": "core1", "target": l_have_h, "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "Label", "layer": "core1", "name": l_not1, "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "MovImm", "layer": "core1", "dst": "r11", "value": 2, "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "CmpReg", "layer": "core1", "left": "rcx", "right": "r11", "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "Jcc", "layer": "core1", "cond": "jne", "target": l_not2, "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "MovImm", "layer": "core1", "dst": "rcx", "value": -12, "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "CallIndirectSym", "layer": "core1", "symbol": ".iat.GetStdHandle", "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "MovReg", "layer": "core1", "dst": "rcx", "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "Label", "layer": "core1", "name": l_not2, "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "Label", "layer": "core1", "name": l_have_h, "span": copy_span(span), "tags": copy_tags(tags)},
                    ]
                )
            instructions.extend(
                [
                    {"node": "LoadFrame64", "layer": "core1", "dst": "rdx", "offset": 8, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "LoadFrame64", "layer": "core1", "dst": "r8", "offset": 16, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovReg", "layer": "core1", "dst": "r9", "src": "rsp", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "AddImm", "layer": "core1", "dst": "r9", "imm": 40, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "StoreRspZero", "layer": "core1", "offset": 32, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "StoreRspZero", "layer": "core1", "offset": 40, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "CallIndirectSym", "layer": "core1", "symbol": win_fn, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovReg", "layer": "core1", "dst": "r11", "src": "rsp", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "AddImm", "layer": "core1", "dst": "r11", "imm": 40, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "LoadMem64", "layer": "core1", "dst": "rax", "addr": "r11", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovReg", "layer": "core1", "dst": "rsp", "src": "rbp", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "PopReg", "layer": "core1", "reg": "rbp", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "AddImm", "layer": "core1", "dst": "rsp", "imm": 16, "span": copy_span(span), "tags": copy_tags(tags)},
                ]
            )
            if target_reg != "rax":
                instructions.append({"node": "MovReg", "layer": "core1", "dst": target_reg, "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)})
            return
        instructions.extend(
            [
                {"node": "MovImm", "layer": "core1", "dst": "rax", "value": sys_nr, "span": copy_span(span), "tags": copy_tags(tags)},
                {"node": "Syscall", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)},
            ]
        )
        if target_reg != "rax":
            instructions.append({"node": "MovReg", "layer": "core1", "dst": target_reg, "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)})
        return

    if kind == "SysReadTo":
        assert state is not None
        state.needs_read_to = True
        _emit_expr(expr["in_fd"], "rax", var_regs, 0, instructions, tags, state)
        instructions.append({"node": "PushReg", "layer": "core1", "reg": "rax", "span": copy_span(span), "tags": copy_tags(tags)})
        _emit_expr(expr["out_fd"], "rsi", var_regs, 0, instructions, tags, state)
        instructions.append({"node": "PopReg", "layer": "core1", "reg": "rdi", "span": copy_span(span), "tags": copy_tags(tags)})
        instructions.append({"node": "Call", "layer": "core1", "target": ".L_rt_read_to", "span": copy_span(span), "tags": copy_tags(tags)})
        if target_reg != "rax":
            instructions.append({"node": "MovReg", "layer": "core1", "dst": target_reg, "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)})
        return

    if kind == "CallExpr":
        args = expr["args"]
        n_reg = min(len(args), len(ARG_REGS))
        n_stack = len(args) - n_reg
        # System V AMD64 ABI: push stack args (7th+) right-to-left first
        for i in range(len(args) - 1, len(ARG_REGS) - 1, -1):
            _emit_expr(args[i], "rax", var_regs, 0, instructions, tags, state)
            instructions.append(
                {"node": "PushReg", "layer": "core1", "reg": "rax", "span": copy_span(args[i]["span"]), "tags": copy_tags(tags)}
            )
        # Evaluate register args (1st..6th) and push onto stack so nested calls never clobber earlier args
        for i in range(n_reg):
            _emit_expr(args[i], "rax", var_regs, 0, instructions, tags, state)
            instructions.append(
                {
                    "node": "PushReg",
                    "layer": "core1",
                    "reg": "rax",
                    "span": copy_span(args[i]["span"]),
                    "tags": copy_tags(tags),
                }
            )
        for i in range(n_reg - 1, -1, -1):
            instructions.append(
                {
                    "node": "PopReg",
                    "layer": "core1",
                    "reg": ARG_REGS[i],
                    "span": copy_span(args[i]["span"]),
                    "tags": copy_tags(tags),
                }
            )
        instructions.append(
            {
                "node": "Call",
                "layer": "core1",
                "target": f".L_fn_{expr['callee']}",
                "span": span,
                "tags": copy_tags(tags),
            }
        )
        if n_stack > 0:
            clean_bytes = n_stack * 8
            if clean_bytes <= 127:
                instructions.append({"node": "AddImm", "layer": "core1", "dst": "rsp", "imm": clean_bytes, "span": copy_span(span), "tags": copy_tags(tags)})
            else:
                instructions.append({"node": "MovImm", "layer": "core1", "dst": "r10", "value": clean_bytes, "span": copy_span(span), "tags": copy_tags(tags)})
                instructions.append({"node": "AddReg", "layer": "core1", "dst": "rsp", "src": "r10", "span": copy_span(span), "tags": copy_tags(tags)})
        if target_reg != "rax":
            instructions.append(
                {
                    "node": "MovReg",
                    "layer": "core1",
                    "dst": target_reg,
                    "src": "rax",
                    "span": copy_span(span),
                    "tags": copy_tags(tags),
                }
            )
        return

    if kind == "UnaryOp":
        _emit_expr(expr["operand"], target_reg, var_regs, scratch_idx, instructions, tags, state)
        if expr["op"] == "-":
            instructions.append(
                {
                    "node": "NegReg",
                    "layer": "core1",
                    "dst": target_reg,
                    "span": span,
                    "tags": copy_tags(tags),
                }
            )
            return
        raise ValueError(f"Unsupported Core 2 unary op: {expr['op']}")

    if kind == "BinOp":
        op = expr["op"]
        rhs_node = expr["right"]
        if (
            expr.get("type") != "f64"
            and rhs_node.get("node") == "IntConst"
        ):
            rval = int(rhs_node["value"])
            imm_op_map = {
                "+": "AddImm",
                "-": "SubImm",
                "&": "AndImm",
                "|": "OrImm",
                "^": "XorImm",
            }
            if op in ("<<", ">>") and 0 <= rval <= 63:
                _emit_expr(expr["left"], target_reg, var_regs, scratch_idx, instructions, tags, state)
                instructions.append(
                    {
                        "node": "ShlImm" if op == "<<" else "SarImm",
                        "layer": "core1",
                        "dst": target_reg,
                        "imm": rval,
                        "span": copy_span(span),
                        "tags": copy_tags(tags),
                    }
                )
                return
            if op in imm_op_map and -(1 << 31) <= rval < (1 << 31):
                _emit_expr(expr["left"], target_reg, var_regs, scratch_idx, instructions, tags, state)
                if rval != 0 or op == "&":
                    instructions.append(
                        {
                            "node": imm_op_map[op],
                            "layer": "core1",
                            "dst": target_reg,
                            "imm": rval,
                            "span": copy_span(span),
                            "tags": copy_tags(tags),
                        }
                    )
                return
        if scratch_idx >= len(SCRATCH_REG_POOL):
            raise LayerBoundaryError("Expression nesting exceeded scratch register pool", layer="core1")
        rhs_reg = SCRATCH_REG_POOL[scratch_idx]
        _emit_expr(expr["left"], target_reg, var_regs, scratch_idx, instructions, tags, state)
        save_lhs = _has_call(expr["right"]) or (target_reg in ("rax", "rdx") and _has_div(expr["right"]))
        if save_lhs:
            instructions.append(
                {"node": "PushReg", "layer": "core1", "reg": target_reg, "span": copy_span(span), "tags": copy_tags(tags)}
            )
        _emit_expr(expr["right"], rhs_reg, var_regs, scratch_idx + 1, instructions, tags, state)
        if save_lhs:
            instructions.append(
                {"node": "PopReg", "layer": "core1", "reg": target_reg, "span": copy_span(span), "tags": copy_tags(tags)}
            )

        if expr.get("type") == "f64":
            if op == "%":
                raise LayerBoundaryError("Modulo '%' is only supported for integer types", layer="core1")
            instructions.extend(
                [
                    {"node": "MovToXmm", "layer": "core1", "xmm": 0, "src": target_reg, "span": span, "tags": copy_tags(tags)},
                    {"node": "MovToXmm", "layer": "core1", "xmm": 1, "src": rhs_reg, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "F64BinOp", "layer": "core1", "op": op, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovFromXmm", "layer": "core1", "dst": target_reg, "span": copy_span(span), "tags": copy_tags(tags)},
                ]
            )
            return
        if op == "+":
            instructions.append(
                {"node": "AddReg", "layer": "core1", "dst": target_reg, "src": rhs_reg, "span": span, "tags": copy_tags(tags)}
            )
        elif op == "-":
            instructions.append(
                {"node": "SubReg", "layer": "core1", "dst": target_reg, "src": rhs_reg, "span": span, "tags": copy_tags(tags)}
            )
        elif op == "*":
            instructions.append(
                {"node": "MulReg", "layer": "core1", "dst": target_reg, "src": rhs_reg, "span": span, "tags": copy_tags(tags)}
            )
        elif op == "/":
            instructions.extend(
                [
                    {"node": "MovReg", "layer": "core1", "dst": "rax", "src": target_reg, "span": span, "tags": copy_tags(tags)},
                    {"node": "Cqo", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "IdivReg", "layer": "core1", "src": rhs_reg, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovReg", "layer": "core1", "dst": target_reg, "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)},
                ]
            )
        elif op == "%":
            instructions.extend(
                [
                    {"node": "MovReg", "layer": "core1", "dst": "rax", "src": target_reg, "span": span, "tags": copy_tags(tags)},
                    {"node": "Cqo", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "IdivReg", "layer": "core1", "src": rhs_reg, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovReg", "layer": "core1", "dst": target_reg, "src": "rdx", "span": copy_span(span), "tags": copy_tags(tags)},
                ]
            )
        elif op == "&":
            instructions.append(
                {"node": "AndReg", "layer": "core1", "dst": target_reg, "src": rhs_reg, "span": span, "tags": copy_tags(tags)}
            )
        elif op == "|":
            instructions.append(
                {"node": "OrReg", "layer": "core1", "dst": target_reg, "src": rhs_reg, "span": span, "tags": copy_tags(tags)}
            )
        elif op == "^":
            instructions.append(
                {"node": "XorReg", "layer": "core1", "dst": target_reg, "src": rhs_reg, "span": span, "tags": copy_tags(tags)}
            )
        elif op in ("<<", ">>"):
            shift_node = "ShlCl" if op == "<<" else "SarCl"
            if target_reg == "rcx":
                instructions.extend(
                    [
                        {"node": "MovReg", "layer": "core1", "dst": "r11", "src": "rcx", "span": span, "tags": copy_tags(tags)},
                        {"node": "MovReg", "layer": "core1", "dst": "rcx", "src": rhs_reg, "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": shift_node, "layer": "core1", "dst": "r11", "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "MovReg", "layer": "core1", "dst": "rcx", "src": "r11", "span": copy_span(span), "tags": copy_tags(tags)},
                    ]
                )
            elif rhs_reg == "rcx":
                instructions.append(
                    {"node": shift_node, "layer": "core1", "dst": target_reg, "span": span, "tags": copy_tags(tags)}
                )
            else:
                instructions.extend(
                    [
                        {"node": "PushReg", "layer": "core1", "reg": "rcx", "span": span, "tags": copy_tags(tags)},
                        {"node": "MovReg", "layer": "core1", "dst": "rcx", "src": rhs_reg, "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": shift_node, "layer": "core1", "dst": target_reg, "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "PopReg", "layer": "core1", "reg": "rcx", "span": copy_span(span), "tags": copy_tags(tags)},
                    ]
                )
        else:
            raise ValueError(f"Unsupported Core 2 binary op: {op}")
        return

    raise ValueError(f"Unsupported Core 2 expression node: {kind}")


class _LowerState:
    def __init__(
        self,
        var_regs: dict[str, str],
        *,
        epilogue_label: str | None = None,
        protect: bool = False,
        target: str = "linux-x86_64",
    ) -> None:
        self.var_regs = var_regs
        self.epilogue_label = epilogue_label
        self.protect = protect
        self.target = target
        self.instructions: list[dict[str, Any]] = []
        self.rodata: list[dict[str, Any]] = []
        self.simd_diagnostics: list[dict[str, Any]] = []
        self.needs_print_i64: bool = False
        self.needs_print_i64_nonl: bool = False
        self.needs_read_to: bool = False
        self.needs_win32_ui: bool = False
        self.needs_thread_rt: bool = False
        self.needs_subprocess_rt: bool = False
        self.label_counter = 0
        self.loop_stack: list[tuple[str, str]] = []
        self.global_arenas: set[str] = set()

    def next_id(self) -> int:
        val = self.label_counter
        self.label_counter += 1
        return val

    def emit_cmp_and_branch_if_false(
        self, cond: dict[str, Any], false_label: str, tags: list[str]
    ) -> None:
        if cond["node"] == "BoolOp":
            if cond["op"] == "and":
                self.emit_cmp_and_branch_if_false(cond["left"], false_label, tags)
                self.emit_cmp_and_branch_if_false(cond["right"], false_label, tags)
                return
            if cond["op"] == "or":
                oid = self.next_id()
                true_label = f".L_or_true_{oid}"
                right_label = f".L_or_right_{oid}"
                self.emit_cmp_and_branch_if_false(cond["left"], right_label, tags)
                self.instructions.append(
                    {"node": "Jmp", "layer": "core1", "target": true_label, "span": copy_span(cond["span"]), "tags": copy_tags(tags)}
                )
                self.instructions.append(
                    {"node": "Label", "layer": "core1", "name": right_label, "span": copy_span(cond["span"]), "tags": copy_tags(tags)}
                )
                self.emit_cmp_and_branch_if_false(cond["right"], false_label, tags)
                self.instructions.append(
                    {"node": "Label", "layer": "core1", "name": true_label, "span": copy_span(cond["span"]), "tags": copy_tags(tags)}
                )
                return
        if cond["node"] == "SliceEq":
            span = copy_span(cond["span"])
            sid = self.next_id()
            l_loop = f".L_seq_loop_{sid}"
            l_ne = f".L_seq_ne_{sid}"
            l_eq = f".L_seq_eq_{sid}"
            l_done = f".L_seq_done_{sid}"
            _emit_expr(cond["ptr1"], "r8", self.var_regs, 1, self.instructions, tags, self)
            _emit_expr(cond["len1"], "r10", self.var_regs, 2, self.instructions, tags, self)
            _emit_expr(cond["ptr2"], "r9", self.var_regs, 3, self.instructions, tags, self)
            _emit_expr(cond["len2"], "r11", self.var_regs, 3, self.instructions, tags, self)
            self.instructions.extend(
                [
                    {"node": "CmpReg", "layer": "core1", "left": "r10", "right": "r11", "span": span, "tags": copy_tags(tags)},
                    {"node": "Jcc", "layer": "core1", "cond": "jne", "target": l_ne, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "r11", "value": 0, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Label", "layer": "core1", "name": l_loop, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "CmpReg", "layer": "core1", "left": "r10", "right": "r11", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Jcc", "layer": "core1", "cond": "je", "target": l_eq, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "LoadMemByte", "layer": "core1", "dst": "rcx", "addr": "r8", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "LoadMemByte", "layer": "core1", "dst": "rdx", "addr": "r9", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "CmpReg", "layer": "core1", "left": "rcx", "right": "rdx", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Jcc", "layer": "core1", "cond": "jne", "target": l_ne, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "AddImm", "layer": "core1", "dst": "r8", "imm": 1, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "AddImm", "layer": "core1", "dst": "r9", "imm": 1, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "SubImm", "layer": "core1", "dst": "r10", "imm": 1, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Jmp", "layer": "core1", "target": l_loop, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Label", "layer": "core1", "name": l_eq, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "rax", "value": 1, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Jmp", "layer": "core1", "target": l_done, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Label", "layer": "core1", "name": l_ne, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "rax", "value": 0, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Label", "layer": "core1", "name": l_done, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "r11", "value": 0, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "CmpReg", "layer": "core1", "left": "rax", "right": "r11", "span": copy_span(span), "tags": copy_tags(tags)},
                    {
                        "node": "Jcc",
                        "layer": "core1",
                        "cond": "je" if cond["op"] == "==" else "jne",
                        "target": false_label,
                        "span": copy_span(span),
                        "tags": copy_tags(tags),
                    },
                ]
            )
            return
        # Standalone boolean condition (`if flag { ... }`, `if true { ... }`)
        if cond["node"] != "CmpOp":
            left_reg = SCRATCH_REG_POOL[0]
            right_reg = SCRATCH_REG_POOL[1]
            _emit_expr(cond, left_reg, self.var_regs, 1, self.instructions, tags, self)
            self.instructions.append(
                {"node": "MovImm", "layer": "core1", "dst": right_reg, "value": 0, "span": copy_span(cond["span"]), "tags": copy_tags(tags)}
            )
            self.instructions.append(
                {"node": "CmpReg", "layer": "core1", "left": left_reg, "right": right_reg, "span": copy_span(cond["span"]), "tags": copy_tags(tags)}
            )
            self.instructions.append(
                {"node": "Jcc", "layer": "core1", "cond": "je", "target": false_label, "span": copy_span(cond["span"]), "tags": copy_tags(tags)}
            )
            return
        left_reg = SCRATCH_REG_POOL[0]
        right_reg = SCRATCH_REG_POOL[1]
        _emit_expr(cond["left"], left_reg, self.var_regs, 1, self.instructions, tags, self)
        save_lhs = _has_call(cond["right"])
        if save_lhs:
            self.instructions.append(
                {"node": "PushReg", "layer": "core1", "reg": left_reg, "span": copy_span(cond["span"]), "tags": copy_tags(tags)}
            )
        _emit_expr(cond["right"], right_reg, self.var_regs, 2, self.instructions, tags, self)
        if save_lhs:
            self.instructions.append(
                {"node": "PopReg", "layer": "core1", "reg": left_reg, "span": copy_span(cond["span"]), "tags": copy_tags(tags)}
            )
        cmp_span = copy_span(cond["span"])
        if cond.get("operand_type") == "f64":
            self.instructions.extend(
                [
                    {"node": "MovToXmm", "layer": "core1", "xmm": 0, "src": left_reg, "span": cmp_span, "tags": copy_tags(tags)},
                    {"node": "MovToXmm", "layer": "core1", "xmm": 1, "src": right_reg, "span": copy_span(cmp_span), "tags": copy_tags(tags)},
                    {"node": "F64Cmp", "layer": "core1", "span": copy_span(cmp_span), "tags": copy_tags(tags)},
                    {"node": "Jcc", "layer": "core1", "cond": _INVERT_F64_CMP[cond["op"]], "target": false_label, "span": copy_span(cmp_span), "tags": copy_tags(tags)},
                ]
            )
            return
        self.instructions.append(
            {
                "node": "CmpReg",
                "layer": "core1",
                "left": left_reg,
                "right": right_reg,
                "span": cmp_span,
                "tags": copy_tags(tags),
            }
        )
        self.instructions.append(
            {
                "node": "Jcc",
                "layer": "core1",
                "cond": _INVERT_CMP[cond["op"]],
                "target": false_label,
                "span": copy_span(cond["span"]),
                "tags": copy_tags(tags),
            }
        )

    def _try_emit_table_axpy_avx2(self, stmt: dict[str, Any], tags: list[str]) -> bool:
        """Detect `loop j < end { [temps;] c.col[row+j] = c.col[row+j] + a * b.col[boff+j]; j = j + 1 }`
        and lower directly to exact 64-bit AVX2 `vpmuludq` AXPY (`Avx2AxpyI64`) with scalar tail."""
        if not self.target.endswith("x86_64"):
            return False
        cond = stmt.get("cond", {})
        if cond.get("node") != "CmpOp" or cond.get("op") != "<":
            return False
        if cond["left"].get("node") != "VarLoad":
            return False
        jvar = cond["left"]["name"]
        end_expr = cond["right"]
        end_vars: set[str] = set()
        _collect_expr_vars(end_expr, end_vars)
        if jvar in end_vars or _has_call(end_expr):
            return False
        body = stmt.get("body", [])
        if len(body) < 2:
            return False
        inc = body[-1]
        if (
            inc.get("node") != "VarStore"
            or inc.get("name") != jvar
            or inc["value"].get("node") != "BinOp"
            or inc["value"].get("op") != "+"
        ):
            return False
        il, ir = inc["value"]["left"], inc["value"]["right"]
        if not (
            (il.get("node") == "VarLoad" and il["name"] == jvar and ir.get("node") == "IntConst" and ir["value"] == 1)
            or (ir.get("node") == "VarLoad" and ir["name"] == jvar and il.get("node") == "IntConst" and il["value"] == 1)
        ):
            return False

        # Resolve optional single-assignment local temporaries before the SoAStore.
        local_temps: dict[str, dict[str, Any]] = {}
        store = body[-2]
        if store.get("node") != "SoAStore":
            return False
        for prev_s in body[:-2]:
            if prev_s.get("node") != "VarStore" or prev_s["name"] == jvar:
                return False
            if prev_s["name"] in local_temps or _has_call(prev_s["value"]):
                return False
            # Refuse if temp self-references or is read after the loop (check conservatively via var_regs presence?
            # We only match temps that are pure expressions of loop vars / other tables.)
            pv: set[str] = set()
            _collect_expr_vars(prev_s["value"], pv)
            if prev_s["name"] in pv:
                return False
            local_temps[prev_s["name"]] = prev_s["value"]
        # Ensure temps are not read in later statements in the enclosing scope (checked if tracked).
        after_uses = getattr(self, "_after_loop_uses", None)
        if after_uses is not None and any(t in after_uses for t in local_temps):
            return False

        def _subst_local(e: dict[str, Any], depth: int = 0) -> dict[str, Any]:
            if depth > 4:
                return e
            if e.get("node") == "VarLoad" and e["name"] in local_temps:
                return _subst_local(local_temps[e["name"]], depth + 1)
            if e.get("node") == "BinOp":
                return {**e, "left": _subst_local(e["left"], depth + 1), "right": _subst_local(e["right"], depth + 1)}
            if e.get("node") == "SoALoad":
                return {**e, "index": _subst_local(e["index"], depth + 1)}
            return e

        if "bound" in store or store.get("type", "i64") != "i64" or store.get("stride", 8) != 8:
            return False
        c_tbl, c_col_off = store["table"], store.get("col_offset", 0)
        val = store["value"]
        if val.get("node") != "BinOp" or val.get("op") != "+" or val.get("type") == "f64":
            return False
        vl, vr = _subst_local(val["left"]), _subst_local(val["right"])
        if vr.get("node") == "SoALoad" and vr.get("table") == c_tbl and vr.get("col_offset", 0) == c_col_off:
            c_load, prod = vr, vl
        elif vl.get("node") == "SoALoad" and vl.get("table") == c_tbl and vl.get("col_offset", 0) == c_col_off:
            c_load, prod = vl, vr
        else:
            return False
        if "bound" in c_load or c_load.get("type", "i64") != "i64" or c_load.get("stride", 8) != 8:
            return False

        def _match_base_plus_j(e: dict[str, Any]) -> tuple[bool, dict[str, Any] | None]:
            if e.get("node") == "VarLoad" and e["name"] == jvar:
                return True, None
            if e.get("node") == "BinOp" and e.get("op") == "+":
                l, r = e["left"], e["right"]
                if r.get("node") == "VarLoad" and r["name"] == jvar:
                    vs: set[str] = set()
                    _collect_expr_vars(l, vs)
                    if jvar not in vs and not _has_call(l):
                        return True, l
                if l.get("node") == "VarLoad" and l["name"] == jvar:
                    vs = set()
                    _collect_expr_vars(r, vs)
                    if jvar not in vs and not _has_call(r):
                        return True, r
            return False, None

        def _same_expr(a: dict[str, Any] | None, b: dict[str, Any] | None) -> bool:
            if a is None or b is None:
                return a is b
            if a.get("node") != b.get("node"):
                return False
            ka = a["node"]
            if ka == "VarLoad":
                return a.get("name") == b.get("name")
            if ka == "IntConst":
                return a.get("value") == b.get("value")
            if ka == "BinOp":
                return a.get("op") == b.get("op") and _same_expr(a.get("left"), b.get("left")) and _same_expr(a.get("right"), b.get("right"))
            return False

        c_idx_s = _subst_local(store["index"])
        c_idx_l = _subst_local(c_load["index"])
        ok_c, c_base = _match_base_plus_j(c_idx_s)
        ok_cl, c_base_l = _match_base_plus_j(c_idx_l)
        if not ok_c or not ok_cl or not _same_expr(c_base, c_base_l):
            return False

        if prod.get("node") != "BinOp" or prod.get("op") != "*" or prod.get("type") == "f64":
            return False
        pl, pr = prod["left"], prod["right"]
        if pl.get("node") == "SoALoad":
            b_load, scalar = pl, pr
        elif pr.get("node") == "SoALoad":
            b_load, scalar = pr, pl
        else:
            return False
        if "bound" in b_load or b_load.get("type", "i64") != "i64" or b_load.get("stride", 8) != 8:
            return False
        b_tbl, b_col_off = b_load["table"], b_load.get("col_offset", 0)
        if b_tbl == c_tbl:
            return False
        ok_b, b_base = _match_base_plus_j(b_load["index"])
        if not ok_b:
            return False
        sv: set[str] = set()
        _collect_expr_vars(scalar, sv)
        if jvar in sv or _has_call(scalar):
            return False

        # Ensure scalar/base expressions don't reference local temps assigned inside the loop.
        def _expr_has_soa_or_temp(e: dict[str, Any] | None) -> bool:
            if e is None:
                return False
            vs: set[str] = set()
            _collect_expr_vars(e, vs)
            if any(t in local_temps for t in vs):
                return True
            if e.get("node") == "SoALoad" and e.get("table") == c_tbl:
                return True
            return any(
                isinstance(v, dict) and "node" in v and _expr_has_soa_or_temp(v)
                for k, v in e.items()
                if k not in ("span", "tags")
            )

        if _expr_has_soa_or_temp(scalar) or _expr_has_soa_or_temp(c_base) or _expr_has_soa_or_temp(b_base) or _expr_has_soa_or_temp(end_expr):
            return False

        # Emit exact AVX2 AXPY with scalar tail and preserve j = end_expr when entered.
        sp = copy_span(stmt["span"])
        ct = copy_tags(tags)
        lid = self.next_id()
        done_lbl = f".L_axpy_skip_{lid}"
        self.emit_cmp_and_branch_if_false(cond, done_lbl, tags)

        def _emit_tbl_ptr(tname: str, col_off: int, base_expr: dict[str, Any] | None) -> None:
            if base_expr is None:
                _emit_load_var(self.var_regs[jvar], "rax", sp, ct, self.instructions)
            else:
                _emit_expr(base_expr, "rax", self.var_regs, 0, self.instructions, ct, self)
                self.instructions.append({"node": "PushReg", "layer": "core1", "reg": "rax", "span": sp, "tags": ct})
                _emit_load_var(self.var_regs[jvar], "rax", sp, ct, self.instructions)
                self.instructions.append({"node": "PopReg", "layer": "core1", "reg": "r8", "span": sp, "tags": ct})
                self.instructions.append({"node": "AddReg", "layer": "core1", "dst": "rax", "src": "r8", "span": sp, "tags": ct})
            self.instructions.append({"node": "ShlImm", "layer": "core1", "dst": "rax", "imm": 3, "span": sp, "tags": ct})
            if col_off:
                self.instructions.append({"node": "AddImm", "layer": "core1", "dst": "rax", "imm": col_off, "span": sp, "tags": ct})
            _emit_load_table_base(tname, "r8", self.var_regs, sp, ct, self.instructions)
            self.instructions.append({"node": "AddReg", "layer": "core1", "dst": "rax", "src": "r8", "span": sp, "tags": ct})

        _emit_tbl_ptr(c_tbl, c_col_off, c_base)
        self.instructions.append({"node": "PushReg", "layer": "core1", "reg": "rax", "span": sp, "tags": ct})
        _emit_tbl_ptr(b_tbl, b_col_off, b_base)
        self.instructions.append({"node": "PushReg", "layer": "core1", "reg": "rax", "span": sp, "tags": ct})
        _emit_expr(scalar, "rax", self.var_regs, 0, self.instructions, ct, self)
        self.instructions.append({"node": "PushReg", "layer": "core1", "reg": "rax", "span": sp, "tags": ct})
        _emit_expr(end_expr, "rax", self.var_regs, 0, self.instructions, ct, self)
        _emit_load_var(self.var_regs[jvar], "r8", sp, ct, self.instructions)
        self.instructions.append({"node": "SubReg", "layer": "core1", "dst": "rax", "src": "r8", "span": sp, "tags": ct})
        self.instructions.extend(
            [
                {"node": "MovReg", "layer": "core1", "dst": "r11", "src": "rax", "span": sp, "tags": ct},
                {"node": "PopReg", "layer": "core1", "reg": "r10", "span": sp, "tags": ct},
                {"node": "PopReg", "layer": "core1", "reg": "r9", "span": sp, "tags": ct},
                {"node": "PopReg", "layer": "core1", "reg": "r8", "span": sp, "tags": ct},
                {"node": "Avx2AxpyI64", "layer": "core1", "span": sp, "tags": ct},
            ]
        )
        # Advance j to end_expr (exact post-loop value since step is +1).
        _emit_expr(end_expr, "rax", self.var_regs, 0, self.instructions, ct, self)
        _emit_store_var(self.var_regs[jvar], "rax", sp, ct, self.instructions)
        self.instructions.append({"node": "Label", "layer": "core1", "name": done_lbl, "span": sp, "tags": ct})
        return True

    def emit_stmts(self, stmts: list[dict[str, Any]]) -> None:
        prev_after = getattr(self, "_after_loop_uses", None)
        for idx, stmt in enumerate(stmts):
            if stmt["node"] == "LoopStmt":
                defs_a: set[str] = set()
                uses_a: set[str] = set()
                for rem in stmts[idx + 1 :]:
                    _collect_stmt_vars(rem, defs_a, uses_a)
                self._after_loop_uses = (prev_after or set()) | uses_a
            self.emit_stmt(stmt)
        self._after_loop_uses = prev_after

    def emit_stmt(self, stmt: dict[str, Any]) -> None:
        kind = stmt["node"]
        tags = copy_tags(stmt["tags"])
        if kind == "ArenaAlloc":
            span = copy_span(stmt["span"])
            if self.target == "windows-x86_64":
                _emit_win64_call(
                    self.instructions,
                    ".iat.VirtualAlloc",
                    span,
                    tags,
                    setup=[
                        {"node": "MovImm", "layer": "core1", "dst": "rcx", "value": 0, "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "MovImm", "layer": "core1", "dst": "rdx", "value": stmt["total_bytes"], "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "MovImm", "layer": "core1", "dst": "r8", "value": 0x3000, "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "MovImm", "layer": "core1", "dst": "r9", "value": 0x04, "span": copy_span(span), "tags": copy_tags(tags)},
                    ],
                )
            else:
                self.instructions.extend(
                    [
                        {"node": "MovImm", "layer": "core1", "dst": "rax", "value": LINUX_X86_64_SYS_MMAP, "span": span, "tags": copy_tags(tags)},
                        {"node": "MovImm", "layer": "core1", "dst": "rdi", "value": 0, "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "MovImm", "layer": "core1", "dst": "rsi", "value": stmt["total_bytes"], "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "MovImm", "layer": "core1", "dst": "rdx", "value": PROT_READ_WRITE, "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "MovImm", "layer": "core1", "dst": "r10", "value": MAP_PRIVATE_ANONYMOUS, "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "MovImm", "layer": "core1", "dst": "r8", "value": -1, "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "MovImm", "layer": "core1", "dst": "r9", "value": 0, "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "Syscall", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)},
                    ]
                )
            dst_loc = self.var_regs[stmt["name"]]
            _emit_store_var(dst_loc, "rax", span, tags, self.instructions)
            if stmt["name"] in self.global_arenas:
                self.instructions.extend(
                    [
                        {"node": "MovSym", "layer": "core1", "dst": "r11", "symbol": f".global.arena_{stmt['name']}", "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "StoreMem64", "layer": "core1", "addr": "r11", "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)},
                    ]
                )
        elif kind == "ArenaFree":
            span = copy_span(stmt["span"])
            if self.target == "windows-x86_64":
                _emit_load_var(self.var_regs[stmt["name"]], "rcx", span, tags, self.instructions)
                _emit_win64_call(
                    self.instructions,
                    ".iat.VirtualFree",
                    span,
                    tags,
                    setup=[
                        {"node": "MovImm", "layer": "core1", "dst": "rdx", "value": 0, "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "MovImm", "layer": "core1", "dst": "r8", "value": 0x8000, "span": copy_span(span), "tags": copy_tags(tags)},
                    ],
                )
                return
            self.instructions.append(
                {"node": "MovImm", "layer": "core1", "dst": "rax", "value": LINUX_X86_64_SYS_MUNMAP, "span": span, "tags": copy_tags(tags)}
            )
            _emit_load_var(self.var_regs[stmt["name"]], "rdi", span, tags, self.instructions)
            self.instructions.extend(
                [
                    {"node": "MovImm", "layer": "core1", "dst": "rsi", "value": stmt["total_bytes"], "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Syscall", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)},
                ]
            )
        elif kind == "SoAStore":
            span = copy_span(stmt["span"])
            addr_reg = SCRATCH_REG_POOL[0]
            val_reg = SCRATCH_REG_POOL[1]
            _emit_expr(stmt["index"], addr_reg, self.var_regs, 1, self.instructions, tags, self)
            if "bound" in stmt:
                _emit_bounds_check(addr_reg, int(stmt["bound"]), span, tags, self.instructions, self)
            stride = stmt.get("stride", 8)
            if stride == 8:
                self.instructions.append(
                    {"node": "ShlImm", "layer": "core1", "dst": addr_reg, "imm": 3, "span": span, "tags": copy_tags(tags)}
                )
            else:
                self.instructions.append(
                    {"node": "MovImm", "layer": "core1", "dst": val_reg, "value": stride, "span": copy_span(span), "tags": copy_tags(tags)}
                )
                self.instructions.append(
                    {"node": "MulReg", "layer": "core1", "dst": addr_reg, "src": val_reg, "span": copy_span(span), "tags": copy_tags(tags)}
                )
            col_offset = stmt["col_offset"]
            if col_offset > 0:
                self.instructions.append(
                    {"node": "MovImm", "layer": "core1", "dst": val_reg, "value": col_offset, "span": copy_span(span), "tags": copy_tags(tags)}
                )
                self.instructions.append(
                    {"node": "AddReg", "layer": "core1", "dst": addr_reg, "src": val_reg, "span": copy_span(span), "tags": copy_tags(tags)}
                )
            tname = stmt["table"]
            if tname not in self.var_regs:
                self.instructions.append({"node": "MovSym", "layer": "core1", "dst": val_reg, "symbol": f".global.arena_{tname}", "span": span, "tags": copy_tags(tags)})
                self.instructions.append({"node": "LoadMem64", "layer": "core1", "dst": val_reg, "addr": val_reg, "span": copy_span(span), "tags": copy_tags(tags)})
                self.instructions.append({"node": "AddReg", "layer": "core1", "dst": addr_reg, "src": val_reg, "span": copy_span(span), "tags": copy_tags(tags)})
            else:
                tbl_loc = self.var_regs[tname]
                if isinstance(tbl_loc, int):
                    _emit_load_var(tbl_loc, val_reg, span, tags, self.instructions)
                    self.instructions.append(
                        {"node": "AddReg", "layer": "core1", "dst": addr_reg, "src": val_reg, "span": copy_span(span), "tags": copy_tags(tags)}
                    )
                else:
                    self.instructions.append(
                        {"node": "AddReg", "layer": "core1", "dst": addr_reg, "src": tbl_loc, "span": copy_span(span), "tags": copy_tags(tags)}
                    )
            save_addr = _has_call(stmt["value"])
            if save_addr:
                self.instructions.append(
                    {"node": "PushReg", "layer": "core1", "reg": addr_reg, "span": copy_span(span), "tags": copy_tags(tags)}
                )
            _emit_expr(stmt["value"], val_reg, self.var_regs, 2, self.instructions, tags, self)
            if save_addr:
                self.instructions.append(
                    {"node": "PopReg", "layer": "core1", "reg": addr_reg, "span": copy_span(span), "tags": copy_tags(tags)}
                )
            self.instructions.append(
                {"node": "StoreMem64", "layer": "core1", "addr": addr_reg, "src": val_reg, "span": copy_span(span), "tags": copy_tags(tags)}
            )
        elif kind == "BufStore":
            span = copy_span(stmt["span"])
            addr_reg = SCRATCH_REG_POOL[0]
            val_reg = SCRATCH_REG_POOL[1]
            _emit_expr(stmt["index"], addr_reg, self.var_regs, 1, self.instructions, tags, self)
            if "bound" in stmt:
                _emit_bounds_check(addr_reg, int(stmt["bound"]), span, tags, self.instructions, self)
            bname = stmt["buf"]
            if bname not in self.var_regs:
                self.instructions.append({"node": "MovSym", "layer": "core1", "dst": val_reg, "symbol": f".global.arena_{bname}", "span": span, "tags": copy_tags(tags)})
                self.instructions.append({"node": "LoadMem64", "layer": "core1", "dst": val_reg, "addr": val_reg, "span": copy_span(span), "tags": copy_tags(tags)})
                self.instructions.append({"node": "AddReg", "layer": "core1", "dst": addr_reg, "src": val_reg, "span": copy_span(span), "tags": copy_tags(tags)})
            else:
                buf_loc = self.var_regs[bname]
                if isinstance(buf_loc, int):
                    _emit_load_var(buf_loc, val_reg, span, tags, self.instructions)
                    self.instructions.append({"node": "AddReg", "layer": "core1", "dst": addr_reg, "src": val_reg, "span": copy_span(span), "tags": copy_tags(tags)})
                else:
                    self.instructions.append({"node": "AddReg", "layer": "core1", "dst": addr_reg, "src": buf_loc, "span": copy_span(span), "tags": copy_tags(tags)})
            save_addr = _has_call(stmt["value"])
            if save_addr:
                self.instructions.append({"node": "PushReg", "layer": "core1", "reg": addr_reg, "span": copy_span(span), "tags": copy_tags(tags)})
            _emit_expr(stmt["value"], val_reg, self.var_regs, 2, self.instructions, tags, self)
            if save_addr:
                self.instructions.append({"node": "PopReg", "layer": "core1", "reg": addr_reg, "span": copy_span(span), "tags": copy_tags(tags)})
            self.instructions.append({"node": "StoreByte", "layer": "core1", "addr": addr_reg, "src": val_reg, "span": copy_span(span), "tags": copy_tags(tags)})
        elif kind == "SliceStore":
            span = copy_span(stmt["span"])
            label = f".rodata.{len(self.rodata)}"
            raw_bytes = stmt["data"].encode("utf-8") + b"\x00"
            self.rodata.append({"label": label, "bytes": raw_bytes.hex(), "span": copy_span(span)})
            self.instructions.append({"node": "MovSym", "layer": "core1", "dst": "r8", "symbol": label, "span": span, "tags": copy_tags(tags)})
            _emit_store_var(self.var_regs[stmt["name"]], "r8", span, tags, self.instructions)
            self.instructions.append({"node": "MovImm", "layer": "core1", "dst": "r8", "value": stmt["len"], "span": copy_span(span), "tags": copy_tags(tags)})
            _emit_store_var(self.var_regs[stmt["len_name"]], "r8", span, tags, self.instructions)
        elif kind == "SliceSubStore":
            span = copy_span(stmt["span"])
            _emit_expr(stmt["start"], "rax", self.var_regs, 0, self.instructions, tags, self)
            self.instructions.append({"node": "PushReg", "layer": "core1", "reg": "rax", "span": copy_span(span), "tags": copy_tags(tags)})
            _emit_expr(stmt["end"], "r9", self.var_regs, 1, self.instructions, tags, self)
            self.instructions.append({"node": "PushReg", "layer": "core1", "reg": "r9", "span": copy_span(span), "tags": copy_tags(tags)})
            _emit_expr(stmt["base"], "rax", self.var_regs, 0, self.instructions, tags, self)
            self.instructions.extend(
                [
                    {"node": "PopReg", "layer": "core1", "reg": "r9", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "PopReg", "layer": "core1", "reg": "r8", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "AddReg", "layer": "core1", "dst": "rax", "src": "r8", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "SubReg", "layer": "core1", "dst": "r9", "src": "r8", "span": copy_span(span), "tags": copy_tags(tags)},
                ]
            )
            _emit_store_var(self.var_regs[stmt["name"]], "rax", span, tags, self.instructions)
            _emit_store_var(self.var_regs[stmt["len_name"]], "r9", span, tags, self.instructions)
        elif kind == "SliceCallStore":
            span = copy_span(stmt["span"])
            _emit_expr(stmt["call"], "rax", self.var_regs, 0, self.instructions, tags, self)
            _emit_store_var(self.var_regs[stmt["name"]], "rax", span, tags, self.instructions)
            _emit_store_var(self.var_regs[stmt["len_name"]], "rdx", span, tags, self.instructions)
        elif kind == "ReturnSlice":
            span = copy_span(stmt["span"])
            _emit_expr(stmt["length"], "rax", self.var_regs, 0, self.instructions, tags, self)
            self.instructions.append({"node": "PushReg", "layer": "core1", "reg": "rax", "span": copy_span(span), "tags": copy_tags(tags)})
            _emit_expr(stmt["ptr"], "rax", self.var_regs, 0, self.instructions, tags, self)
            self.instructions.append({"node": "PopReg", "layer": "core1", "reg": "rdx", "span": copy_span(span), "tags": copy_tags(tags)})
            if self.epilogue_label:
                self.instructions.append(
                    {"node": "Jmp", "layer": "core1", "target": self.epilogue_label, "span": copy_span(span), "tags": copy_tags(tags)}
                )
        elif kind == "ArgvStore":
            span = copy_span(stmt["span"])
            aid = self.next_id()
            l_len_loop = f".L_argv_len_{aid}"
            l_len_done = f".L_argv_done_{aid}"
            _emit_expr(stmt["index"], "rax", self.var_regs, 0, self.instructions, tags, self)
            self.instructions.extend(
                [
                    {"node": "ShlImm", "layer": "core1", "dst": "rax", "imm": 3, "span": span, "tags": copy_tags(tags)},
                    {"node": "MovSym", "layer": "core1", "dst": "r10", "symbol": ".global.__argv", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "LoadMem64", "layer": "core1", "dst": "r10", "addr": "r10", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "AddReg", "layer": "core1", "dst": "rax", "src": "r10", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "LoadMem64", "layer": "core1", "dst": "rax", "addr": "rax", "span": copy_span(span), "tags": copy_tags(tags)},
                ]
            )
            _emit_store_var(self.var_regs[stmt["name"]], "rax", span, tags, self.instructions)
            self.instructions.extend(
                [
                    {"node": "MovImm", "layer": "core1", "dst": "r10", "value": 0, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovImm", "layer": "core1", "dst": "r9", "value": 0, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Label", "layer": "core1", "name": l_len_loop, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "MovReg", "layer": "core1", "dst": "r11", "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "AddReg", "layer": "core1", "dst": "r11", "src": "r10", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "LoadMemByte", "layer": "core1", "dst": "r11", "addr": "r11", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "CmpReg", "layer": "core1", "left": "r11", "right": "r9", "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Jcc", "layer": "core1", "cond": "je", "target": l_len_done, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "AddImm", "layer": "core1", "dst": "r10", "imm": 1, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Jmp", "layer": "core1", "target": l_len_loop, "span": copy_span(span), "tags": copy_tags(tags)},
                    {"node": "Label", "layer": "core1", "name": l_len_done, "span": copy_span(span), "tags": copy_tags(tags)},
                ]
            )
            _emit_store_var(self.var_regs[stmt["len_name"]], "r10", span, tags, self.instructions)
        elif kind == "SysWriteSlice":
            span = copy_span(stmt["span"])
            has_fd_expr = "fd_expr" in stmt
            if has_fd_expr:
                _emit_expr(stmt["fd_expr"], "rax", self.var_regs, 0, self.instructions, tags, self)
                self.instructions.append({"node": "PushReg", "layer": "core1", "reg": "rax", "span": span, "tags": copy_tags(tags)})
            _emit_expr(stmt["ptr"], "rsi", self.var_regs, 0, self.instructions, tags, self)
            _emit_expr(stmt["length"], "rdx", self.var_regs, 1, self.instructions, tags, self)
            if has_fd_expr:
                self.instructions.append({"node": "PopReg", "layer": "core1", "reg": "rdi", "span": copy_span(span), "tags": copy_tags(tags)})
            if self.target == "windows-x86_64":
                if has_fd_expr:
                    wid = self.next_id()
                    l_not1 = f".L_wsl_not1_{wid}"
                    l_not2 = f".L_wsl_not2_{wid}"
                    l_have_h = f".L_wsl_haveh_{wid}"
                    self.instructions.extend(
                        [
                            {"node": "PushReg", "layer": "core1", "reg": "rdx", "span": span, "tags": copy_tags(tags)},
                            {"node": "PushReg", "layer": "core1", "reg": "rsi", "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "PushReg", "layer": "core1", "reg": "rbp", "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "MovReg", "layer": "core1", "dst": "rbp", "src": "rsp", "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "MovImm", "layer": "core1", "dst": "r11", "value": -16, "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "AndReg", "layer": "core1", "dst": "rsp", "src": "r11", "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "SubImm", "layer": "core1", "dst": "rsp", "imm": 48, "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "MovReg", "layer": "core1", "dst": "rcx", "src": "rdi", "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "MovImm", "layer": "core1", "dst": "r11", "value": 1, "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "CmpReg", "layer": "core1", "left": "rcx", "right": "r11", "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "Jcc", "layer": "core1", "cond": "jne", "target": l_not1, "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "MovImm", "layer": "core1", "dst": "rcx", "value": -11, "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "CallIndirectSym", "layer": "core1", "symbol": ".iat.GetStdHandle", "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "MovReg", "layer": "core1", "dst": "rcx", "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "Jmp", "layer": "core1", "target": l_have_h, "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "Label", "layer": "core1", "name": l_not1, "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "MovImm", "layer": "core1", "dst": "r11", "value": 2, "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "CmpReg", "layer": "core1", "left": "rcx", "right": "r11", "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "Jcc", "layer": "core1", "cond": "jne", "target": l_not2, "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "MovImm", "layer": "core1", "dst": "rcx", "value": -12, "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "CallIndirectSym", "layer": "core1", "symbol": ".iat.GetStdHandle", "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "MovReg", "layer": "core1", "dst": "rcx", "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "Label", "layer": "core1", "name": l_not2, "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "Label", "layer": "core1", "name": l_have_h, "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "LoadFrame64", "layer": "core1", "dst": "rdx", "offset": 8, "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "LoadFrame64", "layer": "core1", "dst": "r8", "offset": 16, "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "MovReg", "layer": "core1", "dst": "r9", "src": "rsp", "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "AddImm", "layer": "core1", "dst": "r9", "imm": 40, "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "StoreRspZero", "layer": "core1", "offset": 32, "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "CallIndirectSym", "layer": "core1", "symbol": ".iat.WriteFile", "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "MovReg", "layer": "core1", "dst": "rsp", "src": "rbp", "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "PopReg", "layer": "core1", "reg": "rbp", "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "AddImm", "layer": "core1", "dst": "rsp", "imm": 16, "span": copy_span(span), "tags": copy_tags(tags)},
                        ]
                    )
                    return
                std_handle = -12 if stmt.get("fd", 1) == 2 else -11
                self.instructions.extend(
                    [
                        {"node": "PushReg", "layer": "core1", "reg": "rdx", "span": span, "tags": copy_tags(tags)},
                        {"node": "PushReg", "layer": "core1", "reg": "rsi", "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "PushReg", "layer": "core1", "reg": "rbp", "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "MovReg", "layer": "core1", "dst": "rbp", "src": "rsp", "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "MovImm", "layer": "core1", "dst": "r11", "value": -16, "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "AndReg", "layer": "core1", "dst": "rsp", "src": "r11", "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "SubImm", "layer": "core1", "dst": "rsp", "imm": 48, "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "MovImm", "layer": "core1", "dst": "rcx", "value": std_handle, "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "CallIndirectSym", "layer": "core1", "symbol": ".iat.GetStdHandle", "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "MovReg", "layer": "core1", "dst": "rcx", "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "LoadFrame64", "layer": "core1", "dst": "rdx", "offset": 8, "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "LoadFrame64", "layer": "core1", "dst": "r8", "offset": 16, "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "MovReg", "layer": "core1", "dst": "r9", "src": "rsp", "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "AddImm", "layer": "core1", "dst": "r9", "imm": 40, "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "StoreRspZero", "layer": "core1", "offset": 32, "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "CallIndirectSym", "layer": "core1", "symbol": ".iat.WriteFile", "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "MovReg", "layer": "core1", "dst": "rsp", "src": "rbp", "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "PopReg", "layer": "core1", "reg": "rbp", "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "AddImm", "layer": "core1", "dst": "rsp", "imm": 16, "span": copy_span(span), "tags": copy_tags(tags)},
                    ]
                )
                if not stmt.get("no_newline"):
                    nl_label = f".rodata.{len(self.rodata)}"
                    self.rodata.append({"label": nl_label, "bytes": "0a", "span": copy_span(span)})
                    self.instructions.extend(
                        [
                            {"node": "PushReg", "layer": "core1", "reg": "rbp", "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "MovReg", "layer": "core1", "dst": "rbp", "src": "rsp", "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "MovImm", "layer": "core1", "dst": "r11", "value": -16, "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "AndReg", "layer": "core1", "dst": "rsp", "src": "r11", "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "SubImm", "layer": "core1", "dst": "rsp", "imm": 48, "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "MovImm", "layer": "core1", "dst": "rcx", "value": std_handle, "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "CallIndirectSym", "layer": "core1", "symbol": ".iat.GetStdHandle", "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "MovReg", "layer": "core1", "dst": "rcx", "src": "rax", "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "MovSym", "layer": "core1", "dst": "rdx", "symbol": nl_label, "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "MovImm", "layer": "core1", "dst": "r8", "value": 1, "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "MovReg", "layer": "core1", "dst": "r9", "src": "rsp", "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "AddImm", "layer": "core1", "dst": "r9", "imm": 40, "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "StoreRspZero", "layer": "core1", "offset": 32, "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "CallIndirectSym", "layer": "core1", "symbol": ".iat.WriteFile", "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "MovReg", "layer": "core1", "dst": "rsp", "src": "rbp", "span": copy_span(span), "tags": copy_tags(tags)},
                            {"node": "PopReg", "layer": "core1", "reg": "rbp", "span": copy_span(span), "tags": copy_tags(tags)},
                        ]
                    )
                return
            if has_fd_expr:
                self.instructions.extend(
                    [
                        {"node": "MovImm", "layer": "core1", "dst": "rax", "value": LINUX_X86_64_SYS_WRITE, "span": span, "tags": copy_tags(tags)},
                        {"node": "Syscall", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)},
                    ]
                )
            else:
                self.instructions.extend(
                    [
                        {"node": "MovImm", "layer": "core1", "dst": "rax", "value": LINUX_X86_64_SYS_WRITE, "span": span, "tags": copy_tags(tags)},
                        {"node": "MovImm", "layer": "core1", "dst": "rdi", "value": stmt["fd"], "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "Syscall", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)},
                    ]
                )
            if not stmt.get("no_newline") and not has_fd_expr:
                nl_label = f".rodata.{len(self.rodata)}"
                self.rodata.append({"label": nl_label, "bytes": "0a", "span": copy_span(span)})
                self.instructions.extend(
                    [
                        {"node": "MovImm", "layer": "core1", "dst": "rax", "value": LINUX_X86_64_SYS_WRITE, "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "MovImm", "layer": "core1", "dst": "rdi", "value": stmt["fd"], "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "MovSym", "layer": "core1", "dst": "rsi", "symbol": nl_label, "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "MovImm", "layer": "core1", "dst": "rdx", "value": 1, "span": copy_span(span), "tags": copy_tags(tags)},
                        {"node": "Syscall", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)},
                    ]
                )
        elif kind == "VarStore":
            dst_loc = self.var_regs[stmt["name"]]
            if isinstance(dst_loc, int):
                tmp = SCRATCH_REG_POOL[0]
                _emit_expr(stmt["value"], tmp, self.var_regs, 1, self.instructions, tags, self)
                _emit_store_var(dst_loc, tmp, stmt["span"], tags, self.instructions)
            else:
                used_in_rhs: set[str] = set()
                _collect_expr_vars(stmt["value"], used_in_rhs)
                if (
                    dst_loc in VAR_REG_POOL
                    and stmt["value"]["node"] == "BinOp"
                    and stmt["value"].get("type") != "f64"
                    and stmt["value"]["op"] in ("+", "-", "^", "|", "&")
                    and stmt["value"]["left"].get("node") == "VarLoad"
                    and stmt["value"]["left"]["name"] == stmt["name"]
                ):
                    rhs = stmt["value"]["right"]
                    rhs_vars: set[str] = set()
                    _collect_expr_vars(rhs, rhs_vars)
                    if stmt["name"] not in rhs_vars:
                        has_call = _has_call(rhs)
                        tmp = "rax" if has_call else SCRATCH_REG_POOL[0]
                        _emit_expr(rhs, tmp, self.var_regs, 0 if has_call else 1, self.instructions, tags, self)
                        op_node = {"+": "AddReg", "-": "SubReg", "^": "XorReg", "|": "OrReg", "&": "AndReg"}[stmt["value"]["op"]]
                        self.instructions.append(
                            {
                                "node": op_node,
                                "layer": "core1",
                                "dst": dst_loc,
                                "src": tmp,
                                "span": copy_span(stmt["span"]),
                                "tags": copy_tags(tags),
                            }
                        )
                    else:
                        tmp = SCRATCH_REG_POOL[0]
                        _emit_expr(stmt["value"], tmp, self.var_regs, 1, self.instructions, tags, self)
                        self.instructions.append(
                            {
                                "node": "MovReg",
                                "layer": "core1",
                                "dst": dst_loc,
                                "src": tmp,
                                "span": copy_span(stmt["span"]),
                                "tags": copy_tags(tags),
                            }
                        )
                elif stmt["name"] in used_in_rhs and stmt["value"]["node"] == "BinOp":
                    tmp = SCRATCH_REG_POOL[0]
                    _emit_expr(stmt["value"], tmp, self.var_regs, 1, self.instructions, tags, self)
                    self.instructions.append(
                        {
                            "node": "MovReg",
                            "layer": "core1",
                            "dst": dst_loc,
                            "src": tmp,
                            "span": copy_span(stmt["span"]),
                            "tags": copy_tags(tags),
                        }
                    )
                else:
                    _emit_expr(stmt["value"], dst_loc, self.var_regs, 0, self.instructions, tags, self)
        elif kind == "ReturnStmt":
            _emit_expr(stmt["value"], "rax", self.var_regs, 0, self.instructions, tags, self)
            if self.epilogue_label:
                self.instructions.append(
                    {
                        "node": "Jmp",
                        "layer": "core1",
                        "target": self.epilogue_label,
                        "span": copy_span(stmt["span"]),
                        "tags": copy_tags(tags),
                    }
                )
        elif kind == "IfStmt":
            lid = self.next_id()
            end_label = f".L_if_end_{lid}"
            if stmt["else_body"]:
                else_label = f".L_if_else_{lid}"
                self.emit_cmp_and_branch_if_false(stmt["cond"], else_label, tags)
                self.emit_stmts(stmt["then_body"])
                self.instructions.append(
                    {"node": "Jmp", "layer": "core1", "target": end_label, "span": copy_span(stmt["span"]), "tags": copy_tags(tags)}
                )
                self.instructions.append(
                    {"node": "Label", "layer": "core1", "name": else_label, "span": copy_span(stmt["span"]), "tags": copy_tags(tags)}
                )
                self.emit_stmts(stmt["else_body"])
            else:
                self.emit_cmp_and_branch_if_false(stmt["cond"], end_label, tags)
                self.emit_stmts(stmt["then_body"])
            self.instructions.append(
                {"node": "Label", "layer": "core1", "name": end_label, "span": copy_span(stmt["span"]), "tags": copy_tags(tags)}
            )
        elif kind == "LoopStmt":
            if self._try_emit_table_axpy_avx2(stmt, tags):
                return
            lid = self.next_id()
            start_label = f".L_loop_start_{lid}"
            end_label = f".L_loop_end_{lid}"
            self.instructions.append(
                {"node": "Label", "layer": "core1", "name": start_label, "span": copy_span(stmt["span"]), "tags": copy_tags(tags)}
            )
            self.emit_cmp_and_branch_if_false(stmt["cond"], end_label, tags)
            self.loop_stack.append((start_label, end_label))
            self.emit_stmts(stmt["body"])
            self.loop_stack.pop()
            self.instructions.append(
                {"node": "Jmp", "layer": "core1", "target": start_label, "span": copy_span(stmt["span"]), "tags": copy_tags(tags)}
            )
            self.instructions.append(
                {"node": "Label", "layer": "core1", "name": end_label, "span": copy_span(stmt["span"]), "tags": copy_tags(tags)}
            )
        elif kind == "BreakStmt":
            if not self.loop_stack:
                raise ValueError("'break' used outside of a loop")
            self.instructions.append(
                {"node": "Jmp", "layer": "core1", "target": self.loop_stack[-1][1], "span": copy_span(stmt["span"]), "tags": copy_tags(tags)}
            )
        elif kind == "ContinueStmt":
            if not self.loop_stack:
                raise ValueError("'continue' used outside of a loop")
            self.instructions.append(
                {"node": "Jmp", "layer": "core1", "target": self.loop_stack[-1][0], "span": copy_span(stmt["span"]), "tags": copy_tags(tags)}
            )
        elif kind == "SysExit":
            code_node = stmt["code"]
            if self.target == "windows-x86_64":
                sp = copy_span(stmt["span"])
                _emit_expr(code_node, "rcx", self.var_regs, 0, self.instructions, tags, self)
                self.instructions.extend(
                    [
                        {"node": "MovImm", "layer": "core1", "dst": "r11", "value": -16, "span": copy_span(sp), "tags": copy_tags(tags)},
                        {"node": "AndReg", "layer": "core1", "dst": "rsp", "src": "r11", "span": copy_span(sp), "tags": copy_tags(tags)},
                        {"node": "SubImm", "layer": "core1", "dst": "rsp", "imm": 32, "span": copy_span(sp), "tags": copy_tags(tags)},
                        {"node": "CallIndirectSym", "layer": "core1", "symbol": ".iat.ExitProcess", "span": copy_span(sp), "tags": copy_tags(tags)},
                    ]
                )
                return
            if code_node["node"] in ("IntConst", "VarLoad"):
                self.instructions.append(
                    {
                        "node": "MovImm",
                        "layer": "core1",
                        "dst": "rax",
                        "value": LINUX_X86_64_SYS_EXIT,
                        "span": copy_span(stmt["span"]),
                        "tags": copy_tags(tags),
                    }
                )
                _emit_expr(code_node, "rdi", self.var_regs, 0, self.instructions, tags, self)
            else:
                tmp = SCRATCH_REG_POOL[0]
                _emit_expr(code_node, tmp, self.var_regs, 1, self.instructions, tags, self)
                self.instructions.append(
                    {
                        "node": "MovImm",
                        "layer": "core1",
                        "dst": "rax",
                        "value": LINUX_X86_64_SYS_EXIT,
                        "span": copy_span(stmt["span"]),
                        "tags": copy_tags(tags),
                    }
                )
                self.instructions.append(
                    {
                        "node": "MovReg",
                        "layer": "core1",
                        "dst": "rdi",
                        "src": tmp,
                        "span": copy_span(code_node["span"]),
                        "tags": copy_tags(tags),
                    }
                )
            self.instructions.append(
                {"node": "Syscall", "layer": "core1", "span": copy_span(stmt["span"]), "tags": copy_tags(tags)}
            )
        elif kind == "SysWriteInt":
            no_nl = bool(stmt.get("no_newline", False))
            if no_nl:
                self.needs_print_i64_nonl = True
            else:
                self.needs_print_i64 = True
            if "fd_expr" in stmt:
                _emit_expr(stmt["fd_expr"], "rax", self.var_regs, 0, self.instructions, tags, self)
                self.instructions.append({"node": "PushReg", "layer": "core1", "reg": "rax", "span": copy_span(stmt["span"]), "tags": copy_tags(tags)})
                _emit_expr(stmt["value"], "rdi", self.var_regs, 0, self.instructions, tags, self)
                self.instructions.append({"node": "PopReg", "layer": "core1", "reg": "rsi", "span": copy_span(stmt["span"]), "tags": copy_tags(tags)})
            else:
                _emit_expr(stmt["value"], "rdi", self.var_regs, 0, self.instructions, tags, self)
                self.instructions.append({"node": "MovImm", "layer": "core1", "dst": "rsi", "value": stmt.get("fd", 1), "span": copy_span(stmt["span"]), "tags": copy_tags(tags)})
            self.instructions.append(
                {
                    "node": "Call",
                    "layer": "core1",
                    "target": ".L_rt_print_i64_nonl" if no_nl else ".L_rt_print_i64",
                    "span": copy_span(stmt["span"]),
                    "tags": copy_tags(tags),
                }
            )
        elif kind == "ExprStmt":
            _emit_expr(stmt["expr"], "rax", self.var_regs, 0, self.instructions, tags, self)
        elif kind == "SysPathOp":
            _emit_expr(stmt, "rax", self.var_regs, 0, self.instructions, tags, self)
        elif kind == "SysClose":
            if self.target == "windows-x86_64":
                sp = copy_span(stmt["span"])
                _emit_expr(stmt["fd"], "rcx", self.var_regs, 0, self.instructions, tags, self)
                _emit_win64_call(self.instructions, ".iat.CloseHandle", sp, tags)
                return
            _emit_expr(stmt["fd"], "rdi", self.var_regs, 0, self.instructions, tags, self)
            self.instructions.extend(
                [
                    {"node": "MovImm", "layer": "core1", "dst": "rax", "value": LINUX_X86_64_SYS_CLOSE, "span": copy_span(stmt["span"]), "tags": copy_tags(tags)},
                    {"node": "Syscall", "layer": "core1", "span": copy_span(stmt["span"]), "tags": copy_tags(tags)},
                ]
            )
        elif kind == "SysWrite":
            sl = stmt["slice"]
            label = f".rodata.{len(self.rodata)}"
            raw_bytes = sl["data"].encode("utf-8")
            if self.target == "windows-x86_64":
                sp = copy_span(stmt["span"])
                std_handle = -12 if stmt.get("fd", 1) == 2 else -11
                if self.protect and raw_bytes:
                    # STRATA Shield (100% W^X) on Win64: per-string SHA-256 XOR in .rodata, decode on stack before Win32 calls
                    digest = hashlib.sha256(label.encode("ascii") + b"\x00" + raw_bytes).digest()
                    xor_key = digest[0] if digest[0] != 0 else (digest[1] or 0xA5)
                    enc_bytes = bytes(b ^ xor_key for b in raw_bytes)
                    self.rodata.append({"label": label, "bytes": enc_bytes.hex(), "span": copy_span(sl["span"])})
                    nbytes = len(raw_bytes)
                    aligned = (nbytes + 15) & ~15
                    frame_size = 48 + aligned
                    did = self.next_id()
                    l_dec = f".L_shield_dec_{did}"
                    self.instructions.extend(
                        [
                            {"node": "PushReg", "layer": "core1", "reg": "rbp", "span": sp, "tags": copy_tags(tags)},
                            {"node": "MovReg", "layer": "core1", "dst": "rbp", "src": "rsp", "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "MovImm", "layer": "core1", "dst": "r11", "value": -16, "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "AndReg", "layer": "core1", "dst": "rsp", "src": "r11", "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "MovImm", "layer": "core1", "dst": "r11", "value": frame_size, "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "SubReg", "layer": "core1", "dst": "rsp", "src": "r11", "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "MovSym", "layer": "core1", "dst": "r8", "symbol": label, "span": copy_span(sl["span"]), "tags": copy_tags(tags)},
                            {"node": "MovReg", "layer": "core1", "dst": "r9", "src": "rsp", "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "AddImm", "layer": "core1", "dst": "r9", "imm": 48, "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "MovImm", "layer": "core1", "dst": "r10", "value": nbytes, "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "MovImm", "layer": "core1", "dst": "rdx", "value": xor_key, "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "MovImm", "layer": "core1", "dst": "rcx", "value": 0, "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "Label", "layer": "core1", "name": l_dec, "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "LoadMemByte", "layer": "core1", "dst": "rax", "addr": "r8", "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "XorReg", "layer": "core1", "dst": "rax", "src": "rdx", "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "StoreByte", "layer": "core1", "addr": "r9", "src": "rax", "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "AddImm", "layer": "core1", "dst": "r8", "imm": 1, "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "AddImm", "layer": "core1", "dst": "r9", "imm": 1, "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "SubImm", "layer": "core1", "dst": "r10", "imm": 1, "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "CmpReg", "layer": "core1", "left": "r10", "right": "rcx", "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "Jcc", "layer": "core1", "cond": "jne", "target": l_dec, "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "MovImm", "layer": "core1", "dst": "rcx", "value": std_handle, "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "CallIndirectSym", "layer": "core1", "symbol": ".iat.GetStdHandle", "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "MovReg", "layer": "core1", "dst": "rcx", "src": "rax", "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "MovReg", "layer": "core1", "dst": "rdx", "src": "rsp", "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "AddImm", "layer": "core1", "dst": "rdx", "imm": 48, "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "MovImm", "layer": "core1", "dst": "r8", "value": nbytes, "span": copy_span(sl["span"]), "tags": copy_tags(tags)},
                            {"node": "MovReg", "layer": "core1", "dst": "r9", "src": "rsp", "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "AddImm", "layer": "core1", "dst": "r9", "imm": 40, "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "StoreRspZero", "layer": "core1", "offset": 32, "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "CallIndirectSym", "layer": "core1", "symbol": ".iat.WriteFile", "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "MovReg", "layer": "core1", "dst": "rsp", "src": "rbp", "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "PopReg", "layer": "core1", "reg": "rbp", "span": copy_span(sp), "tags": copy_tags(tags)},
                        ]
                    )
                else:
                    self.rodata.append({"label": label, "bytes": raw_bytes.hex(), "span": copy_span(sl["span"])})
                    self.instructions.extend(
                        [
                            {"node": "PushReg", "layer": "core1", "reg": "rbp", "span": sp, "tags": copy_tags(tags)},
                            {"node": "MovReg", "layer": "core1", "dst": "rbp", "src": "rsp", "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "MovImm", "layer": "core1", "dst": "r11", "value": -16, "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "AndReg", "layer": "core1", "dst": "rsp", "src": "r11", "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "SubImm", "layer": "core1", "dst": "rsp", "imm": 48, "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "MovImm", "layer": "core1", "dst": "rcx", "value": std_handle, "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "CallIndirectSym", "layer": "core1", "symbol": ".iat.GetStdHandle", "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "MovReg", "layer": "core1", "dst": "rcx", "src": "rax", "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "MovSym", "layer": "core1", "dst": "rdx", "symbol": label, "span": copy_span(sl["span"]), "tags": copy_tags(tags)},
                            {"node": "MovImm", "layer": "core1", "dst": "r8", "value": sl["len"], "span": copy_span(sl["span"]), "tags": copy_tags(tags)},
                            {"node": "MovReg", "layer": "core1", "dst": "r9", "src": "rsp", "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "AddImm", "layer": "core1", "dst": "r9", "imm": 40, "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "StoreRspZero", "layer": "core1", "offset": 32, "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "CallIndirectSym", "layer": "core1", "symbol": ".iat.WriteFile", "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "MovReg", "layer": "core1", "dst": "rsp", "src": "rbp", "span": copy_span(sp), "tags": copy_tags(tags)},
                            {"node": "PopReg", "layer": "core1", "reg": "rbp", "span": copy_span(sp), "tags": copy_tags(tags)},
                        ]
                    )
            elif self.protect and raw_bytes:
                # STRATA Shield (100% W^X): deterministic per-string XOR obfuscation in .rodata, decode on stack, syscall, restore stack
                digest = hashlib.sha256(label.encode("ascii") + b"\x00" + raw_bytes).digest()
                xor_key = digest[0] if digest[0] != 0 else (digest[1] or 0xA5)
                enc_bytes = bytes(b ^ xor_key for b in raw_bytes)
                self.rodata.append(
                    {
                        "label": label,
                        "bytes": enc_bytes.hex(),
                        "span": copy_span(sl["span"]),
                    }
                )
                nbytes = len(raw_bytes)
                aligned = (nbytes + 15) & ~15
                did = self.next_id()
                l_dec = f".L_shield_dec_{did}"
                sp = copy_span(stmt["span"])
                if "fd_expr" in stmt:
                    _emit_expr(stmt["fd_expr"], "rdi", self.var_regs, 0, self.instructions, tags, self)
                else:
                    self.instructions.append({"node": "MovImm", "layer": "core1", "dst": "rdi", "value": stmt["fd"], "span": copy_span(sp), "tags": copy_tags(tags)})
                self.instructions.extend(
                    [
                        {"node": "MovImm", "layer": "core1", "dst": "r11", "value": aligned, "span": copy_span(sp), "tags": copy_tags(tags)},
                        {"node": "SubReg", "layer": "core1", "dst": "rsp", "src": "r11", "span": copy_span(sp), "tags": copy_tags(tags)},
                        {"node": "MovSym", "layer": "core1", "dst": "r8", "symbol": label, "span": copy_span(sl["span"]), "tags": copy_tags(tags)},
                        {"node": "MovReg", "layer": "core1", "dst": "r9", "src": "rsp", "span": copy_span(sp), "tags": copy_tags(tags)},
                        {"node": "MovImm", "layer": "core1", "dst": "r10", "value": nbytes, "span": copy_span(sp), "tags": copy_tags(tags)},
                        {"node": "MovImm", "layer": "core1", "dst": "rdx", "value": xor_key, "span": copy_span(sp), "tags": copy_tags(tags)},
                        {"node": "MovImm", "layer": "core1", "dst": "rcx", "value": 0, "span": copy_span(sp), "tags": copy_tags(tags)},
                        {"node": "Label", "layer": "core1", "name": l_dec, "span": copy_span(sp), "tags": copy_tags(tags)},
                        {"node": "LoadMemByte", "layer": "core1", "dst": "rax", "addr": "r8", "span": copy_span(sp), "tags": copy_tags(tags)},
                        {"node": "XorReg", "layer": "core1", "dst": "rax", "src": "rdx", "span": copy_span(sp), "tags": copy_tags(tags)},
                        {"node": "StoreByte", "layer": "core1", "addr": "r9", "src": "rax", "span": copy_span(sp), "tags": copy_tags(tags)},
                        {"node": "AddImm", "layer": "core1", "dst": "r8", "imm": 1, "span": copy_span(sp), "tags": copy_tags(tags)},
                        {"node": "AddImm", "layer": "core1", "dst": "r9", "imm": 1, "span": copy_span(sp), "tags": copy_tags(tags)},
                        {"node": "SubImm", "layer": "core1", "dst": "r10", "imm": 1, "span": copy_span(sp), "tags": copy_tags(tags)},
                        {"node": "CmpReg", "layer": "core1", "left": "r10", "right": "rcx", "span": copy_span(sp), "tags": copy_tags(tags)},
                        {"node": "Jcc", "layer": "core1", "cond": "jne", "target": l_dec, "span": copy_span(sp), "tags": copy_tags(tags)},
                        {"node": "MovImm", "layer": "core1", "dst": "rax", "value": LINUX_X86_64_SYS_WRITE, "span": copy_span(sp), "tags": copy_tags(tags)},
                        {"node": "MovReg", "layer": "core1", "dst": "rsi", "src": "rsp", "span": copy_span(sp), "tags": copy_tags(tags)},
                        {"node": "MovImm", "layer": "core1", "dst": "rdx", "value": nbytes, "span": copy_span(sp), "tags": copy_tags(tags)},
                        {"node": "Syscall", "layer": "core1", "span": copy_span(sp), "tags": copy_tags(tags)},
                        {"node": "MovImm", "layer": "core1", "dst": "r11", "value": aligned, "span": copy_span(sp), "tags": copy_tags(tags)},
                        {"node": "AddReg", "layer": "core1", "dst": "rsp", "src": "r11", "span": copy_span(sp), "tags": copy_tags(tags)},
                    ]
                )
            else:
                self.rodata.append(
                    {
                        "label": label,
                        "bytes": raw_bytes.hex(),
                        "span": copy_span(sl["span"]),
                    }
                )
                if "fd_expr" in stmt:
                    _emit_expr(stmt["fd_expr"], "rdi", self.var_regs, 0, self.instructions, tags, self)
                    self.instructions.extend(
                        [
                            {"node": "MovImm", "layer": "core1", "dst": "rax", "value": LINUX_X86_64_SYS_WRITE, "span": copy_span(stmt["span"]), "tags": copy_tags(tags)},
                            {"node": "MovSym", "layer": "core1", "dst": "rsi", "symbol": label, "span": copy_span(sl["span"]), "tags": copy_tags(tags)},
                            {"node": "MovImm", "layer": "core1", "dst": "rdx", "value": sl["len"], "span": copy_span(sl["span"]), "tags": copy_tags(tags)},
                            {"node": "Syscall", "layer": "core1", "span": copy_span(stmt["span"]), "tags": copy_tags(tags)},
                        ]
                    )
                else:
                    self.instructions.extend(
                        [
                            {"node": "MovImm", "layer": "core1", "dst": "rax", "value": LINUX_X86_64_SYS_WRITE, "span": copy_span(stmt["span"]), "tags": copy_tags(tags)},
                            {"node": "MovImm", "layer": "core1", "dst": "rdi", "value": stmt["fd"], "span": copy_span(stmt["span"]), "tags": copy_tags(tags)},
                            {"node": "MovSym", "layer": "core1", "dst": "rsi", "symbol": label, "span": copy_span(sl["span"]), "tags": copy_tags(tags)},
                            {"node": "MovImm", "layer": "core1", "dst": "rdx", "value": sl["len"], "span": copy_span(sl["span"]), "tags": copy_tags(tags)},
                            {"node": "Syscall", "layer": "core1", "span": copy_span(stmt["span"]), "tags": copy_tags(tags)},
                        ]
                    )
        else:
            raise ValueError(f"Unsupported Core 2 statement node: {kind}")


def _leaf_clobbers(obj: Any) -> tuple[bool, bool]:
    """Return (uses_rcx, uses_rdx) for a pure leaf Core 2 subtree."""
    use_rcx = False
    use_rdx = False
    if isinstance(obj, list):
        for it in obj:
            c, d = _leaf_clobbers(it)
            use_rcx = use_rcx or c
            use_rdx = use_rdx or d
        return use_rcx, use_rdx
    if isinstance(obj, dict):
        nd = obj.get("node")
        if nd == "BinOp":
            op = obj.get("op")
            rhs = obj.get("right", {})
            if op in ("/", "%"):
                use_rdx = True
            elif op in ("<<", ">>"):
                if not (rhs.get("node") == "IntConst" and 0 <= int(rhs.get("value", -1)) <= 63):
                    use_rcx = True
        elif nd == "CmpOp" and "ptr1" in obj:
            use_rcx = True
            use_rdx = True
        for k, v in obj.items():
            if k in ("span", "tags"):
                continue
            if isinstance(v, (dict, list)):
                c, d = _leaf_clobbers(v)
                use_rcx = use_rcx or c
                use_rdx = use_rdx or d
    return use_rcx, use_rdx


def _lower_fn_def(fn: dict[str, Any], state: _LowerState) -> None:
    span = copy_span(fn["span"])
    tags = copy_tags(fn["tags"])
    fn_label = f".L_fn_{fn['name']}"
    epilogue_label = f".L_fn_{fn['name']}_epilogue"

    param_names = [p["name"] for p in fn["params"]]
    leaf_extra_regs: tuple[str, ...] = ()
    if (
        len(param_names) <= len(VAR_REG_POOL)
        and fn.get("return_type") == "i64"
        and _is_pure_leaf_body(fn["body"])
    ):
        uses_rcx, uses_rdx = _leaf_clobbers(fn["body"])
        extras: list[str] = ["rdi", "rsi"]
        if not uses_rcx:
            extras.append("rcx")
        if not uses_rdx:
            extras.append("rdx")
        leaf_extra_regs = tuple(extras)
    fn_var_regs, spill_count = _linear_scan_allocate(
        fn["body"],
        param_names=param_names,
        extra_regs=leaf_extra_regs,
        global_arenas=state.global_arenas,
        prefer_caller_saved=bool(leaf_extra_regs),
    )
    used_all_regs = {v for v in fn_var_regs.values() if isinstance(v, str)}
    used_callee_saved = sorted(
        {v for v in used_all_regs if v in VAR_REG_POOL},
        key=VAR_REG_POOL.index,
    )
    hoisted_arenas: list[tuple[str, str]] = []
    if state.global_arenas:
        fn_defs: set[str] = set()
        fn_uses: set[str] = set()
        for s in fn["body"]:
            _collect_stmt_vars(s, fn_defs, fn_uses)
        for aname in sorted(state.global_arenas):
            if aname in fn_var_regs and isinstance(fn_var_regs[aname], str) and aname not in fn_defs and aname not in param_names:
                hoisted_arenas.append((aname, fn_var_regs[aname]))
    # Shift spill offsets below saved callee-saved registers
    if spill_count > 0:
        shift = len(used_callee_saved) * 8
        for k, v in list(fn_var_regs.items()):
            if isinstance(v, int):
                fn_var_regs[k] = v - shift
    frame_bytes = ((spill_count * 8 + 15) // 16) * 16

    # Prologue: stack frame + save used callee-saved registers + spill frame
    state.instructions.append({"node": "Label", "layer": "core1", "name": fn_label, "span": span, "tags": copy_tags(tags)})
    state.instructions.append({"node": "PushReg", "layer": "core1", "reg": "rbp", "span": copy_span(span), "tags": copy_tags(tags)})
    state.instructions.append({"node": "MovReg", "layer": "core1", "dst": "rbp", "src": "rsp", "span": copy_span(span), "tags": copy_tags(tags)})
    for reg in used_callee_saved:
        state.instructions.append({"node": "PushReg", "layer": "core1", "reg": reg, "span": copy_span(span), "tags": copy_tags(tags)})
    if frame_bytes > 0:
        if frame_bytes <= 127:
            state.instructions.append({"node": "SubImm", "layer": "core1", "dst": "rsp", "imm": frame_bytes, "span": copy_span(span), "tags": copy_tags(tags)})
        else:
            state.instructions.append({"node": "MovImm", "layer": "core1", "dst": "r10", "value": frame_bytes, "span": copy_span(span), "tags": copy_tags(tags)})
            state.instructions.append({"node": "SubReg", "layer": "core1", "dst": "rsp", "src": "r10", "span": copy_span(span), "tags": copy_tags(tags)})

    # Move incoming System V ABI argument registers (1..6) and stack args (7+) into param locations
    for i, pname in enumerate(param_names):
        if i < len(ARG_REGS):
            _emit_store_var(fn_var_regs[pname], ARG_REGS[i], span, tags, state.instructions)
        else:
            stack_off = 16 + (i - len(ARG_REGS)) * 8
            state.instructions.append({"node": "LoadFrame64", "layer": "core1", "dst": "rax", "offset": stack_off, "span": copy_span(span), "tags": copy_tags(tags)})
            _emit_store_var(fn_var_regs[pname], "rax", span, tags, state.instructions)

    # Load hoisted global arena base pointers once per function call
    for aname, reg in hoisted_arenas:
        state.instructions.append({"node": "MovSym", "layer": "core1", "dst": reg, "symbol": f".global.arena_{aname}", "span": copy_span(span), "tags": copy_tags(tags)})
        state.instructions.append({"node": "LoadMem64", "layer": "core1", "dst": reg, "addr": reg, "span": copy_span(span), "tags": copy_tags(tags)})

    # Lower function body with function-scoped register map & epilogue target
    prev_regs = state.var_regs
    prev_epilogue = state.epilogue_label
    state.var_regs = fn_var_regs
    state.epilogue_label = epilogue_label
    state.emit_stmts(fn["body"])
    state.var_regs = prev_regs
    state.epilogue_label = prev_epilogue

    # Epilogue: tear down spill frame + restore callee-saved registers + ret
    state.instructions.append({"node": "Label", "layer": "core1", "name": epilogue_label, "span": copy_span(span), "tags": copy_tags(tags)})
    if frame_bytes > 0:
        if frame_bytes <= 127:
            state.instructions.append({"node": "AddImm", "layer": "core1", "dst": "rsp", "imm": frame_bytes, "span": copy_span(span), "tags": copy_tags(tags)})
        else:
            state.instructions.append({"node": "MovImm", "layer": "core1", "dst": "r10", "value": frame_bytes, "span": copy_span(span), "tags": copy_tags(tags)})
            state.instructions.append({"node": "AddReg", "layer": "core1", "dst": "rsp", "src": "r10", "span": copy_span(span), "tags": copy_tags(tags)})
    for reg in reversed(used_callee_saved):
        state.instructions.append({"node": "PopReg", "layer": "core1", "reg": reg, "span": copy_span(span), "tags": copy_tags(tags)})
    state.instructions.append({"node": "PopReg", "layer": "core1", "reg": "rbp", "span": copy_span(span), "tags": copy_tags(tags)})
    state.instructions.append({"node": "Ret", "layer": "core1", "span": copy_span(span), "tags": copy_tags(tags)})


def _lower_core1_fn_def(fn: dict[str, Any], state: _LowerState, arch: str) -> None:
    if fn["arch"] != arch:
        raise LayerBoundaryError(
            f"core1 fn '{fn['name']}' targets '{fn['arch']}', cannot lower for '{arch}'",
            layer="core1",
        )
    validate_clobbers(fn)
    span = copy_span(fn["span"])
    tags = copy_tags(fn["tags"])
    state.instructions.append(
        {"node": "Label", "layer": "core1", "name": f".L_fn_{fn['name']}", "span": span, "tags": tags}
    )
    for inst in fn["instructions"]:
        inst_copy = copy.deepcopy(inst)
        inst_tags = list(inst_copy.get("tags", []))
        if "@raw_asm" not in inst_tags:
            inst_tags.append("@raw_asm")
        inst_copy["tags"] = inst_tags
        state.instructions.append(inst_copy)


def _lower_extern_fn_def(fn: dict[str, Any], state: _LowerState) -> None:
    """Lower `extern "<DLL>" fn <name>(...)` to a 16-byte-aligned Win64 ABI IAT thunk."""
    if state.target != "windows-x86_64":
        raise LayerBoundaryError(
            f"extern \"{fn['dll']}\" fn '{fn['name']}' is only supported on target 'windows-x86_64' (wrap in @target(windows))",
            layer="core1",
        )
    span = copy_span(fn["span"])
    tags = copy_tags(fn["tags"])
    argc = len(fn.get("params", []))
    extra_stack_args = max(0, argc - 4)
    frame_bytes = ((32 + extra_stack_args * 8 + 15) // 16) * 16

    def ins(node: str, **kw: Any) -> dict[str, Any]:
        return {"node": node, "layer": "core1", "span": copy_span(span), "tags": list(tags), **kw}

    state.instructions.extend(
        [
            ins("Label", name=f".L_fn_{fn['name']}"),
            ins("PushReg", reg="rbp"),
            ins("MovReg", dst="rbp", src="rsp"),
            ins("MovImm", dst="r11", value=-16),
            ins("AndReg", dst="rsp", src="r11"),
        ]
    )
    if frame_bytes <= 127:
        state.instructions.append(ins("SubImm", dst="rsp", imm=frame_bytes))
    else:
        state.instructions.append(ins("MovImm", dst="r10", value=frame_bytes))
        state.instructions.append(ins("SubReg", dst="rsp", src="r10"))

    # Marshal stack arguments (5th+) before shuffling r8/r9/rcx/rdx
    if argc >= 5:
        state.instructions.extend(
            [
                ins("MovReg", dst="r11", src="rsp"),
                ins("AddImm", dst="r11", imm=32),
                ins("StoreMem64", addr="r11", src="r8"),
            ]
        )
    if argc >= 6:
        state.instructions.extend(
            [
                ins("MovReg", dst="r11", src="rsp"),
                ins("AddImm", dst="r11", imm=40),
                ins("StoreMem64", addr="r11", src="r9"),
            ]
        )
    for k in range(6, argc):
        in_off = 16 + (k - 6) * 8
        out_off = 32 + (k - 4) * 8
        state.instructions.extend(
            [
                ins("LoadFrame64", dst="rax", offset=in_off),
                ins("MovReg", dst="r11", src="rsp"),
                ins("MovImm", dst="r10", value=out_off),
                ins("AddReg", dst="r11", src="r10"),
                ins("StoreMem64", addr="r11", src="rax"),
            ]
        )

    # Shuffle register args SysV (rdi, rsi, rdx, rcx) -> Win64 (rcx, rdx, r8, r9) without clobbering
    if argc >= 4:
        state.instructions.append(ins("MovReg", dst="r9", src="rcx"))
    if argc >= 3:
        state.instructions.append(ins("MovReg", dst="r8", src="rdx"))
    if argc >= 2:
        state.instructions.append(ins("MovReg", dst="rdx", src="rsi"))
    if argc >= 1:
        state.instructions.append(ins("MovReg", dst="rcx", src="rdi"))

    state.instructions.extend(
        [
            ins("CallIndirectSym", symbol=f".iat.{fn['dll']}!{fn['extern_name']}"),
            ins("MovReg", dst="rsp", src="rbp"),
            ins("PopReg", reg="rbp"),
            ins("Ret"),
        ]
    )


def _emit_rt_print_i64(state: _LowerState, span: dict[str, Any]) -> None:
    """Emit zero-libc x86-64 stack-allocated i64-to-ASCII + SYS_write(fd in rsi, val in rdi)."""
    tags = ["@no_alloc"]

    def ins(node: str, **kw: Any) -> dict[str, Any]:
        return {"node": node, "layer": "core1", "span": copy_span(span), "tags": list(tags), **kw}

    state.instructions.extend(
        [
            ins("Label", name=".L_rt_print_i64"),
            ins("PushReg", reg="rbp"),
            ins("MovReg", dst="rbp", src="rsp"),
            ins("PushReg", reg="rsi"),           # saved fd at [rbp - 8]
            ins("SubImm", dst="rsp", imm=32),
            ins("MovReg", dst="rcx", src="rsp"),
            ins("AddImm", dst="rcx", imm=31),
            ins("MovImm", dst="rdx", value=10),  # '\n'
            ins("StoreByte", addr="rcx", src="rdx"),
            ins("MovImm", dst="r8", value=1),    # length
            ins("MovImm", dst="r9", value=0),    # is_neg
            ins("MovReg", dst="rax", src="rdi"),
            ins("MovImm", dst="r11", value=0),
            ins("CmpReg", left="rax", right="r11"),
            ins("Jcc", cond="jge", target=".L_rt_itoa_loop"),
            ins("MovImm", dst="r9", value=1),
            ins("NegReg", dst="rax"),
            ins("Label", name=".L_rt_itoa_loop"),
            ins("MovImm", dst="r10", value=10),
            ins("Cqo"),
            ins("IdivReg", src="r10"),
            ins("AddImm", dst="rdx", imm=48),    # '0'
            ins("SubImm", dst="rcx", imm=1),
            ins("StoreByte", addr="rcx", src="rdx"),
            ins("AddImm", dst="r8", imm=1),
            ins("MovImm", dst="r11", value=0),
            ins("CmpReg", left="rax", right="r11"),
            ins("Jcc", cond="jne", target=".L_rt_itoa_loop"),
            ins("MovImm", dst="r11", value=0),
            ins("CmpReg", left="r9", right="r11"),
            ins("Jcc", cond="je", target=".L_rt_itoa_write"),
            ins("SubImm", dst="rcx", imm=1),
            ins("MovImm", dst="rdx", value=45),  # '-'
            ins("StoreByte", addr="rcx", src="rdx"),
            ins("AddImm", dst="r8", imm=1),
            ins("Label", name=".L_rt_itoa_write"),
            *(
                [
                    ins("PushReg", reg="r8"),
                    ins("PushReg", reg="rcx"),
                    ins("PushReg", reg="rbp"),
                    ins("MovReg", dst="rbp", src="rsp"),
                    ins("MovImm", dst="r11", value=-16),
                    ins("AndReg", dst="rsp", src="r11"),
                    ins("SubImm", dst="rsp", imm=48),
                    ins("MovImm", dst="rcx", value=-11),
                    ins("CallIndirectSym", symbol=".iat.GetStdHandle"),
                    ins("MovReg", dst="rcx", src="rax"),
                    ins("LoadFrame64", dst="rdx", offset=8),
                    ins("LoadFrame64", dst="r8", offset=16),
                    ins("MovReg", dst="r9", src="rsp"),
                    ins("AddImm", dst="r9", imm=40),
                    ins("StoreRspZero", offset=32),
                    ins("CallIndirectSym", symbol=".iat.WriteFile"),
                    ins("MovReg", dst="rsp", src="rbp"),
                    ins("PopReg", reg="rbp"),
                    ins("AddImm", dst="rsp", imm=16),
                ]
                if state.target == "windows-x86_64"
                else [
                    ins("MovImm", dst="rax", value=LINUX_X86_64_SYS_WRITE),
                    ins("LoadFrame64", dst="rdi", offset=-8),
                    ins("MovReg", dst="rsi", src="rcx"),
                    ins("MovReg", dst="rdx", src="r8"),
                    ins("Syscall"),
                ]
            ),
            ins("AddImm", dst="rsp", imm=32),
            ins("PopReg", reg="rsi"),
            ins("PopReg", reg="rbp"),
            ins("Ret"),
        ]
    )


def _emit_rt_print_i64_nonl(state: _LowerState, span: dict[str, Any]) -> None:
    """Emit zero-libc x86-64 stack-allocated i64-to-ASCII without trailing newline."""
    tags = ["@no_alloc"]

    def ins(node: str, **kw: Any) -> dict[str, Any]:
        return {"node": node, "layer": "core1", "span": copy_span(span), "tags": list(tags), **kw}

    state.instructions.extend(
        [
            ins("Label", name=".L_rt_print_i64_nonl"),
            ins("PushReg", reg="rbp"),
            ins("MovReg", dst="rbp", src="rsp"),
            ins("PushReg", reg="rsi"),
            ins("SubImm", dst="rsp", imm=32),
            ins("MovReg", dst="rcx", src="rsp"),
            ins("AddImm", dst="rcx", imm=32),
            ins("MovImm", dst="r8", value=0),
            ins("MovImm", dst="r9", value=0),
            ins("MovReg", dst="rax", src="rdi"),
            ins("MovImm", dst="r11", value=0),
            ins("CmpReg", left="rax", right="r11"),
            ins("Jcc", cond="jge", target=".L_rt_itoan_loop"),
            ins("MovImm", dst="r9", value=1),
            ins("NegReg", dst="rax"),
            ins("Label", name=".L_rt_itoan_loop"),
            ins("MovImm", dst="r10", value=10),
            ins("Cqo"),
            ins("IdivReg", src="r10"),
            ins("AddImm", dst="rdx", imm=48),
            ins("SubImm", dst="rcx", imm=1),
            ins("StoreByte", addr="rcx", src="rdx"),
            ins("AddImm", dst="r8", imm=1),
            ins("MovImm", dst="r11", value=0),
            ins("CmpReg", left="rax", right="r11"),
            ins("Jcc", cond="jne", target=".L_rt_itoan_loop"),
            ins("MovImm", dst="r11", value=0),
            ins("CmpReg", left="r9", right="r11"),
            ins("Jcc", cond="je", target=".L_rt_itoan_write"),
            ins("SubImm", dst="rcx", imm=1),
            ins("MovImm", dst="rdx", value=45),
            ins("StoreByte", addr="rcx", src="rdx"),
            ins("AddImm", dst="r8", imm=1),
            ins("Label", name=".L_rt_itoan_write"),
            *(
                [
                    ins("PushReg", reg="r8"),
                    ins("PushReg", reg="rcx"),
                    ins("PushReg", reg="rbp"),
                    ins("MovReg", dst="rbp", src="rsp"),
                    ins("MovImm", dst="r11", value=-16),
                    ins("AndReg", dst="rsp", src="r11"),
                    ins("SubImm", dst="rsp", imm=48),
                    ins("MovImm", dst="rcx", value=-11),
                    ins("CallIndirectSym", symbol=".iat.GetStdHandle"),
                    ins("MovReg", dst="rcx", src="rax"),
                    ins("LoadFrame64", dst="rdx", offset=8),
                    ins("LoadFrame64", dst="r8", offset=16),
                    ins("MovReg", dst="r9", src="rsp"),
                    ins("AddImm", dst="r9", imm=40),
                    ins("StoreRspZero", offset=32),
                    ins("CallIndirectSym", symbol=".iat.WriteFile"),
                    ins("MovReg", dst="rsp", src="rbp"),
                    ins("PopReg", reg="rbp"),
                    ins("AddImm", dst="rsp", imm=16),
                ]
                if state.target == "windows-x86_64"
                else [
                    ins("MovImm", dst="rax", value=LINUX_X86_64_SYS_WRITE),
                    ins("LoadFrame64", dst="rdi", offset=-8),
                    ins("MovReg", dst="rsi", src="rcx"),
                    ins("MovReg", dst="rdx", src="r8"),
                    ins("Syscall"),
                ]
            ),
            ins("AddImm", dst="rsp", imm=32),
            ins("PopReg", reg="rsi"),
            ins("PopReg", reg="rbp"),
            ins("Ret"),
        ]
    )


def _emit_rt_read_to(state: _LowerState, span: dict[str, Any]) -> None:
    """Emit zero-libc x86-64 stream copy: read(rdi) -> write(rsi), returns total bytes in rax."""
    tags = ["@no_alloc"]

    def ins(node: str, **kw: Any) -> dict[str, Any]:
        return {"node": node, "layer": "core1", "span": copy_span(span), "tags": list(tags), **kw}

    state.instructions.extend(
        [
            ins("Label", name=".L_rt_read_to"),
            ins("PushReg", reg="rbp"),
            ins("MovReg", dst="rbp", src="rsp"),
            ins("PushReg", reg="rdi"),           # in_fd at [rbp - 8]
            ins("PushReg", reg="rsi"),           # out_fd at [rbp - 16]
            ins("PushReg", reg="rbx"),           # total bytes
            ins("MovImm", dst="r10", value=4096),
            ins("SubReg", dst="rsp", src="r10"),
            ins("MovImm", dst="rbx", value=0),
            ins("Label", name=".L_rt_read_loop"),
            ins("MovImm", dst="rax", value=LINUX_X86_64_SYS_READ),
            ins("LoadFrame64", dst="rdi", offset=-8),
            ins("MovReg", dst="rsi", src="rsp"),
            ins("MovImm", dst="rdx", value=4096),
            ins("Syscall"),
            ins("MovImm", dst="r11", value=0),
            ins("CmpReg", left="rax", right="r11"),
            ins("Jcc", cond="jle", target=".L_rt_read_done"),
            ins("AddReg", dst="rbx", src="rax"),
            ins("MovReg", dst="rdx", src="rax"),
            ins("MovImm", dst="rax", value=LINUX_X86_64_SYS_WRITE),
            ins("LoadFrame64", dst="rdi", offset=-16),
            ins("MovReg", dst="rsi", src="rsp"),
            ins("Syscall"),
            ins("Jmp", target=".L_rt_read_loop"),
            ins("Label", name=".L_rt_read_done"),
            ins("MovReg", dst="rax", src="rbx"),
            ins("MovImm", dst="r10", value=4096),
            ins("AddReg", dst="rsp", src="r10"),
            ins("PopReg", reg="rbx"),
            ins("PopReg", reg="rsi"),
            ins("PopReg", reg="rdi"),
            ins("PopReg", reg="rbp"),
            ins("Ret"),
        ]
    )


def _emit_rt_win32_ui_present(state: _LowerState, span: dict[str, Any]) -> None:
    """Emit zero-libc Windows x64 interactive Win32 GUI bridge (USER32 + GDI32 StretchDIBits).

    Unified dispatch: `__sys_ui_present(rdi=cmd, rsi=a1, rdx=a2) -> rax`:
      - cmd == 0: open(w=a1, h=a2) -> returns 1 on success, -1 on failure
      - cmd == 1: blit(fb_ptr=a1, 0) -> StretchDIBits XRGB8888 to window DC, returns 0
      - cmd == 2: poll_event(0, 0) -> blocks in GetMessageA (0% CPU idle), returns packed event:
            0                    = none
            1                    = window closed
            (2<<48) | (y<<16)|x  = WM_MOUSEMOVE
            (3<<48) | (y<<16)|x  = WM_LBUTTONDOWN
            (4<<48)              = WM_LBUTTONUP
            (5<<48) | ascii      = WM_CHAR (typing, Shift, Backspace=8, Enter=13, Esc=27)
            (6<<48) | evdev      = WM_KEYDOWN navigation (Left=105, Right=106, Home=102, End=107, Del=111)
            (7<<48)              = WM_PAINT / WM_SIZE redraw request
      - cmd == 3: close(0, 0) -> DestroyWindow(hwnd), returns 0
    """
    tags = ["@no_alloc"]
    cls_lbl = f".rodata.win32_cls_{len(state.rodata)}"
    state.rodata.append({"label": cls_lbl, "bytes": (b"STATIC\x00").hex(), "span": copy_span(span)})
    title_lbl = f".rodata.win32_title_{len(state.rodata)}"
    state.rodata.append({"label": title_lbl, "bytes": (b"STRATA UI\x00").hex(), "span": copy_span(span)})
    # 24 bytes in .data: [0]=hwnd, [8]=width, [16]=height
    state_lbl = ".global.win32_ui_state"
    state.rodata.append({"label": state_lbl, "bytes": (b"\x00" * 24).hex(), "span": copy_span(span)})

    def ins(node: str, **kw: Any) -> dict[str, Any]:
        return {"node": node, "layer": "core1", "span": copy_span(span), "tags": list(tags), **kw}

    def store_rsp(offset: int, reg: str) -> list[dict[str, Any]]:
        if offset <= 127:
            return [
                ins("MovReg", dst="r11", src="rsp"),
                ins("AddImm", dst="r11", imm=offset),
                ins("StoreMem64", addr="r11", src=reg),
            ]
        return [
            ins("MovImm", dst="r11", value=offset),
            ins("AddReg", dst="r11", src="rsp"),
            ins("StoreMem64", addr="r11", src=reg),
        ]

    def store_rsp_imm(offset: int, val: int) -> list[dict[str, Any]]:
        if offset <= 127:
            return [
                ins("MovReg", dst="r11", src="rsp"),
                ins("AddImm", dst="r11", imm=offset),
                ins("MovImm", dst="r10", value=val),
                ins("StoreMem64", addr="r11", src="r10"),
            ]
        return [
            ins("MovImm", dst="r11", value=offset),
            ins("AddReg", dst="r11", src="rsp"),
            ins("MovImm", dst="r10", value=val),
            ins("StoreMem64", addr="r11", src="r10"),
        ]

    def load_rsp(offset: int, dst: str) -> list[dict[str, Any]]:
        if offset <= 127:
            return [
                ins("MovReg", dst="r11", src="rsp"),
                ins("AddImm", dst="r11", imm=offset),
                ins("LoadMem64", dst=dst, addr="r11"),
            ]
        return [
            ins("MovImm", dst="r11", value=offset),
            ins("AddReg", dst="r11", src="rsp"),
            ins("LoadMem64", dst=dst, addr="r11"),
        ]

    body: list[dict[str, Any]] = [
        ins("Label", name=".L_rt_win32_ui_present"),
        ins("PushReg", reg="rbp"),
        ins("MovReg", dst="rbp", src="rsp"),
        ins("PushReg", reg="rbx"),
        ins("PushReg", reg="r12"),
        ins("PushReg", reg="r13"),
        ins("PushReg", reg="r14"),
        ins("PushReg", reg="r15"),
        ins("MovReg", dst="r12", src="rdi"),  # cmd
        ins("MovReg", dst="r13", src="rsi"),  # a1
        ins("MovReg", dst="r14", src="rdx"),  # a2
        ins("MovImm", dst="r11", value=-16),
        ins("AndReg", dst="rsp", src="r11"),
        ins("MovImm", dst="r10", value=256),
        ins("SubReg", dst="rsp", src="r10"),
        # Dispatch on cmd (r12)
        ins("MovImm", dst="r11", value=0),
        ins("CmpReg", left="r12", right="r11"),
        ins("Jcc", cond="je", target=".L_w32_open"),
        ins("MovImm", dst="r11", value=1),
        ins("CmpReg", left="r12", right="r11"),
        ins("Jcc", cond="je", target=".L_w32_blit"),
        ins("MovImm", dst="r11", value=2),
        ins("CmpReg", left="r12", right="r11"),
        ins("Jcc", cond="je", target=".L_w32_poll"),
        ins("MovImm", dst="r11", value=3),
        ins("CmpReg", left="r12", right="r11"),
        ins("Jcc", cond="je", target=".L_w32_close"),
        ins("MovImm", dst="rax", value=-1),
        ins("Jmp", target=".L_w32_ret"),

        # --- cmd 0: open(w=r13, h=r14) ---
        ins("Label", name=".L_w32_open"),
        # WS_OVERLAPPEDWINDOW | WS_VISIBLE | SS_NOTIFY = 0x10CF0100
        ins("MovImm", dst="rcx", value=0),
        ins("MovSym", dst="rdx", symbol=cls_lbl),
        ins("MovSym", dst="r8", symbol=title_lbl),
        ins("MovImm", dst="r9", value=0x10CF0100),
        *store_rsp_imm(32, 0x80000000),
        *store_rsp_imm(40, 0x80000000),
        ins("MovReg", dst="r10", src="r13"),
        ins("AddImm", dst="r10", imm=16),
        *store_rsp(48, "r10"),
        ins("MovReg", dst="r10", src="r14"),
        ins("AddImm", dst="r10", imm=39),
        *store_rsp(56, "r10"),
        *store_rsp_imm(64, 0),
        *store_rsp_imm(72, 0),
        *store_rsp_imm(80, 0),
        *store_rsp_imm(88, 0),
        ins("CallIndirectSym", symbol=".iat.CreateWindowExA"),
        ins("MovReg", dst="r15", src="rax"),
        ins("MovImm", dst="r11", value=0),
        ins("CmpReg", left="r15", right="r11"),
        ins("Jcc", cond="je", target=".L_w32_fail"),
        # Save hwnd, w, h in .global.win32_ui_state
        ins("MovSym", dst="r11", symbol=state_lbl),
        ins("StoreMem64", addr="r11", src="r15"),
        ins("AddImm", dst="r11", imm=8),
        ins("StoreMem64", addr="r11", src="r13"),
        ins("AddImm", dst="r11", imm=8),
        ins("StoreMem64", addr="r11", src="r14"),
        ins("MovImm", dst="rax", value=1),
        ins("Jmp", target=".L_w32_ret"),

        # --- cmd 1: blit(fb_ptr=r13) ---
        ins("Label", name=".L_w32_blit"),
        ins("MovSym", dst="r11", symbol=state_lbl),
        ins("LoadMem64", dst="r15", addr="r11"),  # hwnd
        ins("AddImm", dst="r11", imm=8),
        ins("LoadMem64", dst="r12", addr="r11"),  # w
        ins("AddImm", dst="r11", imm=8),
        ins("LoadMem64", dst="r14", addr="r11"),  # h
        ins("MovImm", dst="r11", value=0),
        ins("CmpReg", left="r15", right="r11"),
        ins("Jcc", cond="je", target=".L_w32_fail"),
        # Build BITMAPINFOHEADER at [rsp+112]
        ins("MovReg", dst="r10", src="r12"),
        ins("ShlImm", dst="r10", imm=32),
        ins("MovImm", dst="r9", value=40),
        ins("OrReg", dst="r10", src="r9"),
        *store_rsp(112, "r10"),
        ins("MovReg", dst="r10", src="r14"),
        ins("NegReg", dst="r10"),
        ins("MovImm", dst="r9", value=0xFFFFFFFF),
        ins("AndReg", dst="r10", src="r9"),
        ins("MovImm", dst="r9", value=0x00200001),
        ins("ShlImm", dst="r9", imm=32),
        ins("OrReg", dst="r10", src="r9"),
        *store_rsp(120, "r10"),
        *store_rsp_imm(128, 0),
        *store_rsp_imm(136, 0),
        *store_rsp_imm(144, 0),
        ins("MovReg", dst="rcx", src="r15"),
        ins("CallIndirectSym", symbol=".iat.GetDC"),
        ins("MovReg", dst="rbx", src="rax"),
        # StretchDIBits(hdc, 0, 0, w, h, 0, 0, w, h, fb_ptr(r13), &bmi, 0, SRCCOPY)
        ins("MovReg", dst="rcx", src="rbx"),
        ins("MovImm", dst="rdx", value=0),
        ins("MovImm", dst="r8", value=0),
        ins("MovReg", dst="r9", src="r12"),
        *store_rsp(32, "r14"),
        *store_rsp_imm(40, 0),
        *store_rsp_imm(48, 0),
        *store_rsp(56, "r12"),
        *store_rsp(64, "r14"),
        *store_rsp(72, "r13"),
        ins("MovReg", dst="r10", src="rsp"),
        ins("AddImm", dst="r10", imm=112),
        *store_rsp(80, "r10"),
        *store_rsp_imm(88, 0),
        *store_rsp_imm(96, 0x00CC0020),
        ins("CallIndirectSym", symbol=".iat.StretchDIBits"),
        ins("MovReg", dst="rcx", src="r15"),
        ins("MovReg", dst="rdx", src="rbx"),
        ins("CallIndirectSym", symbol=".iat.ReleaseDC"),
        ins("MovImm", dst="rax", value=0),
        ins("Jmp", target=".L_w32_ret"),

        # --- cmd 2: poll_event() ---
        ins("Label", name=".L_w32_poll"),
        ins("MovSym", dst="r11", symbol=state_lbl),
        ins("LoadMem64", dst="r15", addr="r11"),
        ins("MovImm", dst="r11", value=0),
        ins("CmpReg", left="r15", right="r11"),
        ins("Jcc", cond="je", target=".L_w32_ev_close"),
        # GetMessageA(&msg[rsp+160], 0, 0, 0)
        ins("MovReg", dst="rcx", src="rsp"),
        ins("MovImm", dst="r10", value=160),
        ins("AddReg", dst="rcx", src="r10"),
        ins("MovImm", dst="rdx", value=0),
        ins("MovImm", dst="r8", value=0),
        ins("MovImm", dst="r9", value=0),
        ins("CallIndirectSym", symbol=".iat.GetMessageA"),
        ins("MovImm", dst="r11", value=0),
        ins("CmpReg", left="rax", right="r11"),
        ins("Jcc", cond="jle", target=".L_w32_ev_close"),
        # TranslateMessage + DispatchMessageA
        ins("MovReg", dst="rcx", src="rsp"),
        ins("MovImm", dst="r10", value=160),
        ins("AddReg", dst="rcx", src="r10"),
        ins("CallIndirectSym", symbol=".iat.TranslateMessage"),
        ins("MovReg", dst="rcx", src="rsp"),
        ins("MovImm", dst="r10", value=160),
        ins("AddReg", dst="rcx", src="r10"),
        ins("CallIndirectSym", symbol=".iat.DispatchMessageA"),
        # Check IsWindow(hwnd)
        ins("MovReg", dst="rcx", src="r15"),
        ins("CallIndirectSym", symbol=".iat.IsWindow"),
        ins("MovImm", dst="r11", value=0),
        ins("CmpReg", left="rax", right="r11"),
        ins("Jcc", cond="je", target=".L_w32_ev_close"),
        # Decode MSG at [rsp+160]: message=[+168] (u32), wParam=[+176], lParam=[+184]
        *load_rsp(168, "r12"),
        ins("MovImm", dst="r11", value=0xFFFFFFFF),
        ins("AndReg", dst="r12", src="r11"),
        *load_rsp(176, "r13"),  # wParam
        *load_rsp(184, "r14"),  # lParam
        # WM_MOUSEMOVE (0x0200)
        ins("MovImm", dst="r11", value=0x0200),
        ins("CmpReg", left="r12", right="r11"),
        ins("Jcc", cond="je", target=".L_w32_ev_motion"),
        # WM_LBUTTONDOWN (0x0201)
        ins("MovImm", dst="r11", value=0x0201),
        ins("CmpReg", left="r12", right="r11"),
        ins("Jcc", cond="je", target=".L_w32_ev_click"),
        # WM_LBUTTONUP (0x0202)
        ins("MovImm", dst="r11", value=0x0202),
        ins("CmpReg", left="r12", right="r11"),
        ins("Jcc", cond="je", target=".L_w32_ev_release"),
        # WM_CHAR (0x0102)
        ins("MovImm", dst="r11", value=0x0102),
        ins("CmpReg", left="r12", right="r11"),
        ins("Jcc", cond="je", target=".L_w32_ev_char"),
        # WM_KEYDOWN (0x0100)
        ins("MovImm", dst="r11", value=0x0100),
        ins("CmpReg", left="r12", right="r11"),
        ins("Jcc", cond="je", target=".L_w32_ev_keydown"),
        # WM_PAINT (0x000F) or WM_SIZE (0x0005)
        ins("MovImm", dst="r11", value=0x000F),
        ins("CmpReg", left="r12", right="r11"),
        ins("Jcc", cond="je", target=".L_w32_ev_redraw"),
        ins("MovImm", dst="r11", value=0x0005),
        ins("CmpReg", left="r12", right="r11"),
        ins("Jcc", cond="je", target=".L_w32_ev_redraw"),
        ins("MovImm", dst="rax", value=0),
        ins("Jmp", target=".L_w32_ret"),

        ins("Label", name=".L_w32_ev_motion"),
        ins("MovImm", dst="rax", value=2),
        ins("ShlImm", dst="rax", imm=48),
        ins("MovImm", dst="r11", value=0xFFFFFFFF),
        ins("AndReg", dst="r14", src="r11"),
        ins("OrReg", dst="rax", src="r14"),
        ins("Jmp", target=".L_w32_ret"),

        ins("Label", name=".L_w32_ev_click"),
        ins("MovImm", dst="rax", value=3),
        ins("ShlImm", dst="rax", imm=48),
        ins("MovImm", dst="r11", value=0xFFFFFFFF),
        ins("AndReg", dst="r14", src="r11"),
        ins("OrReg", dst="rax", src="r14"),
        ins("Jmp", target=".L_w32_ret"),

        ins("Label", name=".L_w32_ev_release"),
        ins("MovImm", dst="rax", value=4),
        ins("ShlImm", dst="rax", imm=48),
        ins("Jmp", target=".L_w32_ret"),

        ins("Label", name=".L_w32_ev_char"),
        ins("MovImm", dst="rax", value=5),
        ins("ShlImm", dst="rax", imm=48),
        ins("MovImm", dst="r11", value=0xFF),
        ins("AndReg", dst="r13", src="r11"),
        ins("OrReg", dst="rax", src="r13"),
        ins("Jmp", target=".L_w32_ret"),

        ins("Label", name=".L_w32_ev_keydown"),
        # Map Win32 VK_* navigation keys to Linux evdev codes for shared std/ui.core handling
        ins("MovImm", dst="r10", value=0),
        ins("MovImm", dst="r11", value=0x25),  # VK_LEFT -> 105
        ins("CmpReg", left="r13", right="r11"),
        ins("Jcc", cond="jne", target=".L_w32_kd1"),
        ins("MovImm", dst="r10", value=105),
        ins("Label", name=".L_w32_kd1"),
        ins("MovImm", dst="r11", value=0x27),  # VK_RIGHT -> 106
        ins("CmpReg", left="r13", right="r11"),
        ins("Jcc", cond="jne", target=".L_w32_kd2"),
        ins("MovImm", dst="r10", value=106),
        ins("Label", name=".L_w32_kd2"),
        ins("MovImm", dst="r11", value=0x24),  # VK_HOME -> 102
        ins("CmpReg", left="r13", right="r11"),
        ins("Jcc", cond="jne", target=".L_w32_kd3"),
        ins("MovImm", dst="r10", value=102),
        ins("Label", name=".L_w32_kd3"),
        ins("MovImm", dst="r11", value=0x23),  # VK_END -> 107
        ins("CmpReg", left="r13", right="r11"),
        ins("Jcc", cond="jne", target=".L_w32_kd4"),
        ins("MovImm", dst="r10", value=107),
        ins("Label", name=".L_w32_kd4"),
        ins("MovImm", dst="r11", value=0x2E),  # VK_DELETE -> 111
        ins("CmpReg", left="r13", right="r11"),
        ins("Jcc", cond="jne", target=".L_w32_kd5"),
        ins("MovImm", dst="r10", value=111),
        ins("Label", name=".L_w32_kd5"),
        ins("MovImm", dst="r11", value=0),
        ins("CmpReg", left="r10", right="r11"),
        ins("Jcc", cond="je", target=".L_w32_ev_none"),
        ins("MovImm", dst="rax", value=6),
        ins("ShlImm", dst="rax", imm=48),
        ins("OrReg", dst="rax", src="r10"),
        ins("Jmp", target=".L_w32_ret"),

        ins("Label", name=".L_w32_ev_redraw"),
        ins("MovImm", dst="rax", value=7),
        ins("ShlImm", dst="rax", imm=48),
        ins("Jmp", target=".L_w32_ret"),

        ins("Label", name=".L_w32_ev_none"),
        ins("MovImm", dst="rax", value=0),
        ins("Jmp", target=".L_w32_ret"),

        ins("Label", name=".L_w32_ev_close"),
        ins("MovImm", dst="rax", value=1),
        ins("Jmp", target=".L_w32_ret"),

        # --- cmd 3: close() ---
        ins("Label", name=".L_w32_close"),
        ins("MovSym", dst="r11", symbol=state_lbl),
        ins("LoadMem64", dst="r15", addr="r11"),
        ins("MovImm", dst="r10", value=0),
        ins("StoreMem64", addr="r11", src="r10"),
        ins("CmpReg", left="r15", right="r10"),
        ins("Jcc", cond="je", target=".L_w32_ev_none"),
        ins("MovReg", dst="rcx", src="r15"),
        ins("CallIndirectSym", symbol=".iat.DestroyWindow"),
        ins("MovImm", dst="rax", value=0),
        ins("Jmp", target=".L_w32_ret"),

        ins("Label", name=".L_w32_fail"),
        ins("MovImm", dst="rax", value=-1),
        ins("Label", name=".L_w32_ret"),
        ins("MovReg", dst="rsp", src="rbp"),
        ins("SubImm", dst="rsp", imm=40),
        ins("PopReg", reg="r15"),
        ins("PopReg", reg="r14"),
        ins("PopReg", reg="r13"),
        ins("PopReg", reg="r12"),
        ins("PopReg", reg="rbx"),
        ins("PopReg", reg="rbp"),
        ins("Ret"),
    ]
    state.instructions.extend(body)


def _emit_rt_threads(state: _LowerState, span: dict[str, Any]) -> None:
    """Emit zero-libc OS thread runtime: Linux clone+futex or Windows CreateThread+WaitForSingleObject."""
    tags = ["@no_alloc"]

    def ins(node: str, **kw: Any) -> dict[str, Any]:
        return {"node": node, "layer": "core1", "span": copy_span(span), "tags": list(tags), **kw}

    if state.target == "windows-x86_64":
        # Control block (32 B in VirtualAlloc page): [0]=fn_ptr, [8]=arg, [16]=result, [24]=hThread
        state.instructions.extend(
            [
                # Trampoline: Win64 LPTHREAD_START_ROUTINE(rcx = ctrl_ptr) -> DWORD
                ins("Label", name=".L_rt_win32_thread_tramp"),
                ins("PushReg", reg="rbp"),
                ins("MovReg", dst="rbp", src="rsp"),
                ins("PushReg", reg="r12"),
                ins("PushReg", reg="r13"),
                ins("MovReg", dst="r12", src="rcx"),
                ins("LoadMem64", dst="r13", addr="r12"),          # fn_ptr
                ins("MovReg", dst="r11", src="r12"),
                ins("AddImm", dst="r11", imm=8),
                ins("LoadMem64", dst="rdi", addr="r11"),          # arg -> STRATA ABI rdi
                ins("CallReg", reg="r13"),
                ins("MovReg", dst="r11", src="r12"),
                ins("AddImm", dst="r11", imm=16),
                ins("StoreMem64", addr="r11", src="rax"),         # store result
                ins("MovImm", dst="rax", value=0),
                ins("PopReg", reg="r13"),
                ins("PopReg", reg="r12"),
                ins("PopReg", reg="rbp"),
                ins("Ret"),

                # thread_spawn(rdi=fn_ptr, rsi=arg) -> rax=ctrl_ptr
                ins("Label", name=".L_rt_thread_spawn"),
                ins("PushReg", reg="rbp"),
                ins("MovReg", dst="rbp", src="rsp"),
                ins("PushReg", reg="r12"),
                ins("PushReg", reg="r13"),
                ins("PushReg", reg="r14"),
                ins("MovReg", dst="r12", src="rdi"),
                ins("MovReg", dst="r13", src="rsi"),
                ins("MovImm", dst="r11", value=-16),
                ins("AndReg", dst="rsp", src="r11"),
                ins("SubImm", dst="rsp", imm=64),
                # VirtualAlloc(0, 4096, 0x3000, 0x04)
                ins("MovImm", dst="rcx", value=0),
                ins("MovImm", dst="rdx", value=4096),
                ins("MovImm", dst="r8", value=0x3000),
                ins("MovImm", dst="r9", value=0x04),
                ins("CallIndirectSym", symbol=".iat.VirtualAlloc"),
                ins("MovReg", dst="r14", src="rax"),
                ins("StoreMem64", addr="r14", src="r12"),
                ins("MovReg", dst="r11", src="r14"),
                ins("AddImm", dst="r11", imm=8),
                ins("StoreMem64", addr="r11", src="r13"),
                # CreateThread(0, 0, .L_rt_win32_thread_tramp, r14, 0, 0)
                ins("MovImm", dst="rcx", value=0),
                ins("MovImm", dst="rdx", value=0),
                ins("MovSym", dst="r8", symbol=".L_rt_win32_thread_tramp"),
                ins("MovReg", dst="r9", src="r14"),
                ins("StoreRspZero", offset=32),
                ins("StoreRspZero", offset=40),
                ins("CallIndirectSym", symbol=".iat.CreateThread"),
                ins("MovReg", dst="r11", src="r14"),
                ins("AddImm", dst="r11", imm=24),
                ins("StoreMem64", addr="r11", src="rax"),
                ins("MovReg", dst="rax", src="r14"),
                ins("MovReg", dst="rsp", src="rbp"),
                ins("SubImm", dst="rsp", imm=24),
                ins("PopReg", reg="r14"),
                ins("PopReg", reg="r13"),
                ins("PopReg", reg="r12"),
                ins("PopReg", reg="rbp"),
                ins("Ret"),

                # thread_join(rdi=ctrl_ptr) -> rax=result
                ins("Label", name=".L_rt_thread_join"),
                ins("PushReg", reg="rbp"),
                ins("MovReg", dst="rbp", src="rsp"),
                ins("PushReg", reg="r12"),
                ins("PushReg", reg="r13"),
                ins("MovReg", dst="r12", src="rdi"),
                ins("MovImm", dst="r11", value=-16),
                ins("AndReg", dst="rsp", src="r11"),
                ins("SubImm", dst="rsp", imm=48),
                ins("MovReg", dst="r11", src="r12"),
                ins("AddImm", dst="r11", imm=24),
                ins("LoadMem64", dst="rcx", addr="r11"),          # hThread
                ins("MovImm", dst="rdx", value=0xFFFFFFFF),       # INFINITE
                ins("CallIndirectSym", symbol=".iat.WaitForSingleObject"),
                ins("MovReg", dst="r11", src="r12"),
                ins("AddImm", dst="r11", imm=24),
                ins("LoadMem64", dst="rcx", addr="r11"),
                ins("CallIndirectSym", symbol=".iat.CloseHandle"),
                ins("MovReg", dst="r11", src="r12"),
                ins("AddImm", dst="r11", imm=16),
                ins("LoadMem64", dst="r13", addr="r11"),          # result
                ins("MovReg", dst="rcx", src="r12"),
                ins("MovImm", dst="rdx", value=0),
                ins("MovImm", dst="r8", value=0x8000),
                ins("CallIndirectSym", symbol=".iat.VirtualFree"),
                ins("MovReg", dst="rax", src="r13"),
                ins("MovReg", dst="rsp", src="rbp"),
                ins("SubImm", dst="rsp", imm=16),
                ins("PopReg", reg="r13"),
                ins("PopReg", reg="r12"),
                ins("PopReg", reg="rbp"),
                ins("Ret"),
            ]
        )
        return

    # Linux x86-64: mmap(65536) + clone(CLONE_VM|CLONE_FS|CLONE_FILES|CLONE_SIGHAND|CLONE_THREAD|CLONE_SYSVSEM) + futex
    state.instructions.extend(
        [
            ins("Label", name=".L_rt_thread_spawn"),
            ins("PushReg", reg="rbp"),
            ins("MovReg", dst="rbp", src="rsp"),
            ins("PushReg", reg="r12"),
            ins("PushReg", reg="r13"),
            ins("PushReg", reg="r14"),
            ins("PushReg", reg="r15"),
            ins("MovReg", dst="r12", src="rdi"),  # fn_ptr
            ins("MovReg", dst="r13", src="rsi"),  # arg
            # mmap(0, 65536, PROT_READ|PROT_WRITE, MAP_PRIVATE|MAP_ANONYMOUS, -1, 0)
            ins("MovImm", dst="rax", value=LINUX_X86_64_SYS_MMAP),
            ins("MovImm", dst="rdi", value=0),
            ins("MovImm", dst="rsi", value=65536),
            ins("MovImm", dst="rdx", value=PROT_READ_WRITE),
            ins("MovImm", dst="r10", value=MAP_PRIVATE_ANONYMOUS),
            ins("MovImm", dst="r8", value=-1),
            ins("MovImm", dst="r9", value=0),
            ins("Syscall"),
            ins("MovReg", dst="r14", src="rax"),  # stack base
            ins("MovReg", dst="r15", src="r14"),
            ins("MovImm", dst="r10", value=65504),  # 65536 - 32
            ins("AddReg", dst="r15", src="r10"),
            # Control block at r15: [0]=done(0), [8]=result(0), [16]=fn_ptr, [24]=arg
            ins("MovImm", dst="r10", value=0),
            ins("StoreMem64", addr="r15", src="r10"),
            ins("MovReg", dst="r11", src="r15"),
            ins("AddImm", dst="r11", imm=8),
            ins("StoreMem64", addr="r11", src="r10"),
            ins("AddImm", dst="r11", imm=8),
            ins("StoreMem64", addr="r11", src="r12"),
            ins("AddImm", dst="r11", imm=8),
            ins("StoreMem64", addr="r11", src="r13"),
            # clone(0x50F00, child_stack=r15, 0, 0, 0) — syscall 56
            ins("MovImm", dst="rax", value=56),
            ins("MovImm", dst="rdi", value=0x50F00),
            ins("MovReg", dst="rsi", src="r15"),
            ins("MovImm", dst="rdx", value=0),
            ins("MovImm", dst="r10", value=0),
            ins("MovImm", dst="r8", value=0),
            ins("Syscall"),
            ins("MovImm", dst="r11", value=0),
            ins("CmpReg", left="rax", right="r11"),
            ins("Jcc", cond="jne", target=".L_rt_thread_parent"),
            # --- Child thread execution (rsp == r15 == ctrl_ptr) ---
            ins("MovReg", dst="rbx", src="rsp"),
            ins("MovReg", dst="r11", src="rbx"),
            ins("AddImm", dst="r11", imm=24),
            ins("LoadMem64", dst="rdi", addr="r11"),  # arg
            ins("MovReg", dst="r11", src="rbx"),
            ins("AddImm", dst="r11", imm=16),
            ins("LoadMem64", dst="r10", addr="r11"),  # fn_ptr
            ins("CallReg", reg="r10"),
            ins("MovReg", dst="r11", src="rbx"),
            ins("AddImm", dst="r11", imm=8),
            ins("StoreMem64", addr="r11", src="rax"),  # result
            ins("MovImm", dst="r10", value=1),
            ins("StoreMem64", addr="rbx", src="r10"),  # done = 1
            ins("Mfence"),
            # futex(rbx, FUTEX_WAKE=1, 1, 0, 0, 0) — syscall 202
            ins("MovImm", dst="rax", value=202),
            ins("MovReg", dst="rdi", src="rbx"),
            ins("MovImm", dst="rsi", value=1),
            ins("MovImm", dst="rdx", value=1),
            ins("MovImm", dst="r10", value=0),
            ins("MovImm", dst="r8", value=0),
            ins("MovImm", dst="r9", value=0),
            ins("Syscall"),
            # sys_exit(0) — syscall 60 (exits ONLY this thread!)
            ins("MovImm", dst="rax", value=60),
            ins("MovImm", dst="rdi", value=0),
            ins("Syscall"),
            # --- Parent returns stack base as thread handle ---
            ins("Label", name=".L_rt_thread_parent"),
            ins("MovReg", dst="rax", src="r14"),
            ins("PopReg", reg="r15"),
            ins("PopReg", reg="r14"),
            ins("PopReg", reg="r13"),
            ins("PopReg", reg="r12"),
            ins("PopReg", reg="rbp"),
            ins("Ret"),

            # thread_join(rdi = handle) -> rax = result
            ins("Label", name=".L_rt_thread_join"),
            ins("PushReg", reg="rbp"),
            ins("MovReg", dst="rbp", src="rsp"),
            ins("PushReg", reg="r12"),
            ins("PushReg", reg="r13"),
            ins("PushReg", reg="r14"),
            ins("MovReg", dst="r12", src="rdi"),
            ins("MovReg", dst="r13", src="r12"),
            ins("MovImm", dst="r10", value=65504),
            ins("AddReg", dst="r13", src="r10"),
            ins("Label", name=".L_rt_join_wait"),
            ins("Mfence"),
            ins("LoadMem64", dst="rax", addr="r13"),
            ins("MovImm", dst="r11", value=0),
            ins("CmpReg", left="rax", right="r11"),
            ins("Jcc", cond="jne", target=".L_rt_join_done"),
            # futex(r13, FUTEX_WAIT=0, 0, 0, 0, 0) — 0% CPU wait!
            ins("MovImm", dst="rax", value=202),
            ins("MovReg", dst="rdi", src="r13"),
            ins("MovImm", dst="rsi", value=0),
            ins("MovImm", dst="rdx", value=0),
            ins("MovImm", dst="r10", value=0),
            ins("MovImm", dst="r8", value=0),
            ins("MovImm", dst="r9", value=0),
            ins("Syscall"),
            ins("Jmp", target=".L_rt_join_wait"),
            ins("Label", name=".L_rt_join_done"),
            ins("MovReg", dst="r11", src="r13"),
            ins("AddImm", dst="r11", imm=8),
            ins("LoadMem64", dst="r14", addr="r11"),  # result
            # munmap(r12, 65536) — zero leak!
            ins("MovImm", dst="rax", value=LINUX_X86_64_SYS_MUNMAP),
            ins("MovReg", dst="rdi", src="r12"),
            ins("MovImm", dst="rsi", value=65536),
            ins("Syscall"),
            ins("MovReg", dst="rax", src="r14"),
            ins("PopReg", reg="r14"),
            ins("PopReg", reg="r13"),
            ins("PopReg", reg="r12"),
            ins("PopReg", reg="rbp"),
            ins("Ret"),
        ]
    )


def _emit_rt_subprocess(state: _LowerState, span: dict[str, Any]) -> None:
    """Emit zero-libc subprocess execution: Linux fork+execve(/bin/sh -c)+wait4 or Windows CreateProcessA."""
    tags = ["@no_alloc"]

    def ins(node: str, **kw: Any) -> dict[str, Any]:
        return {"node": node, "layer": "core1", "span": copy_span(span), "tags": list(tags), **kw}

    if state.target == "windows-x86_64":
        # CreateProcessA(0, cmd_ptr, 0, 0, 0, 0, 0, 0, &si[rsp+96], &pi[rsp+208])
        state.instructions.extend(
            [
                ins("Label", name=".L_rt_subprocess_run"),
                ins("PushReg", reg="rbp"),
                ins("MovReg", dst="rbp", src="rsp"),
                ins("PushReg", reg="r12"),
                ins("PushReg", reg="r13"),
                ins("MovReg", dst="r12", src="rdi"),  # cmd_ptr
                ins("MovImm", dst="r11", value=-16),
                ins("AndReg", dst="rsp", src="r11"),
                ins("MovImm", dst="r10", value=256),
                ins("SubReg", dst="rsp", src="r10"),
                # Zero STARTUPINFOA (104 B at rsp+96) and PROCESS_INFORMATION (24 B at rsp+208)
                ins("MovImm", dst="r10", value=96),
                ins("Label", name=".L_rt_w32_sp_zero"),
                ins("MovReg", dst="r11", src="rsp"),
                ins("AddReg", dst="r11", src="r10"),
                ins("MovImm", dst="r9", value=0),
                ins("StoreMem64", addr="r11", src="r9"),
                ins("AddImm", dst="r10", imm=8),
                ins("MovImm", dst="r9", value=240),
                ins("CmpReg", left="r10", right="r9"),
                ins("Jcc", cond="jl", target=".L_rt_w32_sp_zero"),
                # si.cb = 104 at [rsp+96]
                ins("MovReg", dst="r11", src="rsp"),
                ins("AddImm", dst="r11", imm=96),
                ins("MovImm", dst="r10", value=104),
                ins("StoreMem64", addr="r11", src="r10"),
                # CreateProcessA(0, cmd_ptr, 0, 0, 0, 0, 0, 0, &si, &pi)
                ins("MovImm", dst="rcx", value=0),
                ins("MovReg", dst="rdx", src="r12"),
                ins("MovImm", dst="r8", value=0),
                ins("MovImm", dst="r9", value=0),
                ins("StoreRspZero", offset=32),
                ins("StoreRspZero", offset=40),
                ins("StoreRspZero", offset=48),
                ins("StoreRspZero", offset=56),
                ins("MovReg", dst="r10", src="rsp"),
                ins("AddImm", dst="r10", imm=96),
                ins("MovReg", dst="r11", src="rsp"),
                ins("AddImm", dst="r11", imm=64),
                ins("StoreMem64", addr="r11", src="r10"),
                ins("MovReg", dst="r10", src="rsp"),
                ins("MovImm", dst="r11", value=208),
                ins("AddReg", dst="r10", src="r11"),
                ins("MovReg", dst="r11", src="rsp"),
                ins("AddImm", dst="r11", imm=72),
                ins("StoreMem64", addr="r11", src="r10"),
                ins("CallIndirectSym", symbol=".iat.CreateProcessA"),
                ins("MovImm", dst="r11", value=0),
                ins("CmpReg", left="rax", right="r11"),
                ins("Jcc", cond="je", target=".L_rt_w32_sp_fail"),
                # WaitForSingleObject(pi.hProcess [rsp+208], INFINITE)
                ins("MovReg", dst="r11", src="rsp"),
                ins("MovImm", dst="r10", value=208),
                ins("AddReg", dst="r11", src="r10"),
                ins("LoadMem64", dst="r12", addr="r11"),  # hProcess
                ins("AddImm", dst="r11", imm=8),
                ins("LoadMem64", dst="r13", addr="r11"),  # hThread
                ins("MovReg", dst="rcx", src="r12"),
                ins("MovImm", dst="rdx", value=0xFFFFFFFF),
                ins("CallIndirectSym", symbol=".iat.WaitForSingleObject"),
                # GetExitCodeProcess(hProcess, &[rsp+240])
                ins("MovReg", dst="rcx", src="r12"),
                ins("MovReg", dst="rdx", src="rsp"),
                ins("MovImm", dst="r10", value=240),
                ins("AddReg", dst="rdx", src="r10"),
                ins("CallIndirectSym", symbol=".iat.GetExitCodeProcess"),
                # CloseHandle(hProcess), CloseHandle(hThread)
                ins("MovReg", dst="rcx", src="r12"),
                ins("CallIndirectSym", symbol=".iat.CloseHandle"),
                ins("MovReg", dst="rcx", src="r13"),
                ins("CallIndirectSym", symbol=".iat.CloseHandle"),
                ins("MovReg", dst="r11", src="rsp"),
                ins("MovImm", dst="r10", value=240),
                ins("AddReg", dst="r11", src="r10"),
                ins("LoadMem64", dst="rax", addr="r11"),
                ins("MovImm", dst="r11", value=0xFFFFFFFF),
                ins("AndReg", dst="rax", src="r11"),
                ins("Jmp", target=".L_rt_w32_sp_ret"),
                ins("Label", name=".L_rt_w32_sp_fail"),
                ins("MovImm", dst="rax", value=-1),
                ins("Label", name=".L_rt_w32_sp_ret"),
                ins("MovReg", dst="rsp", src="rbp"),
                ins("SubImm", dst="rsp", imm=16),
                ins("PopReg", reg="r13"),
                ins("PopReg", reg="r12"),
                ins("PopReg", reg="rbp"),
                ins("Ret"),
            ]
        )
        return

    # Linux x86-64: fork (57) + execve("/bin/sh", ["/bin/sh", "-c", cmd_ptr, 0], [0]) (59) + wait4 (61)
    sh_lbl = f".rodata.sh_path_{len(state.rodata)}"
    state.rodata.append({"label": sh_lbl, "bytes": (b"/bin/sh\x00").hex(), "span": copy_span(span)})
    dashc_lbl = f".rodata.sh_dashc_{len(state.rodata)}"
    state.rodata.append({"label": dashc_lbl, "bytes": (b"-c\x00").hex(), "span": copy_span(span)})
    state.instructions.extend(
        [
            ins("Label", name=".L_rt_subprocess_run"),
            ins("PushReg", reg="rbp"),
            ins("MovReg", dst="rbp", src="rsp"),
            ins("PushReg", reg="r12"),
            ins("MovReg", dst="r12", src="rdi"),  # cmd_ptr
            ins("SubImm", dst="rsp", imm=48),    # [rsp+0..31]=argv[4], [rsp+32]=envp[1]=0, [rsp+40]=status
            ins("MovImm", dst="rax", value=57),  # sys_fork
            ins("Syscall"),
            ins("MovImm", dst="r11", value=0),
            ins("CmpReg", left="rax", right="r11"),
            ins("Jcc", cond="jne", target=".L_rt_sp_parent"),
            # --- Child: execve("/bin/sh", argv, envp) ---
            ins("MovSym", dst="rdi", symbol=sh_lbl),
            ins("StoreMem64", addr="rsp", src="rdi"),
            ins("MovReg", dst="r11", src="rsp"),
            ins("AddImm", dst="r11", imm=8),
            ins("MovSym", dst="r10", symbol=dashc_lbl),
            ins("StoreMem64", addr="r11", src="r10"),
            ins("AddImm", dst="r11", imm=8),
            ins("StoreMem64", addr="r11", src="r12"),
            ins("AddImm", dst="r11", imm=8),
            ins("MovImm", dst="r10", value=0),
            ins("StoreMem64", addr="r11", src="r10"),
            ins("AddImm", dst="r11", imm=8),
            ins("StoreMem64", addr="r11", src="r10"),  # envp[0] = NULL
            ins("MovReg", dst="rsi", src="rsp"),       # argv
            ins("MovReg", dst="rdx", src="rsp"),
            ins("AddImm", dst="rdx", imm=32),          # envp
            ins("MovImm", dst="rax", value=59),        # sys_execve
            ins("Syscall"),
            ins("MovImm", dst="rax", value=LINUX_X86_64_SYS_EXIT),
            ins("MovImm", dst="rdi", value=127),
            ins("Syscall"),
            # --- Parent: wait4(child_pid, &[rsp+40], 0, 0) ---
            ins("Label", name=".L_rt_sp_parent"),
            ins("MovImm", dst="r11", value=0),
            ins("CmpReg", left="rax", right="r11"),
            ins("Jcc", cond="jl", target=".L_rt_sp_done"),
            ins("MovReg", dst="rdi", src="rax"),
            ins("MovReg", dst="rsi", src="rsp"),
            ins("AddImm", dst="rsi", imm=40),
            ins("MovImm", dst="r10", value=0),
            ins("StoreMem64", addr="rsi", src="r10"),
            ins("MovImm", dst="rdx", value=0),
            ins("MovImm", dst="rax", value=61),  # sys_wait4
            ins("Syscall"),
            ins("MovReg", dst="r11", src="rsp"),
            ins("AddImm", dst="r11", imm=40),
            ins("LoadMem64", dst="rax", addr="r11"),
            ins("MovImm", dst="rcx", value=8),
            ins("SarCl", dst="rax"),
            ins("MovImm", dst="r11", value=255),
            ins("AndReg", dst="rax", src="r11"),
            ins("Label", name=".L_rt_sp_done"),
            ins("AddImm", dst="rsp", imm=48),
            ins("PopReg", reg="r12"),
            ins("PopReg", reg="rbp"),
            ins("Ret"),
        ]
    )


def lower(ir: dict[str, Any], arch: str = "x86_64", *, protect: bool = False, target: str = "linux-x86_64") -> dict[str, Any]:
    """Lower portable Core 2 IR to target-specific Core 1 Structured Assembly IR."""
    validate_ir(ir, "core2")
    if arch not in SUPPORTED_ARCHS:
        raise LayerBoundaryError(f"Unsupported target architecture: '{arch}'", layer="core1")

    var_regs, spill_count = _linear_scan_allocate(ir["body"])
    state = _LowerState(var_regs, protect=protect, target=target)

    def _has_argv_nodes(obj: Any) -> bool:
        if isinstance(obj, dict):
            if obj.get("node") in ("SysArgc", "SysArgvPtr", "ArgvStore"):
                return True
            return any(_has_argv_nodes(v) for v in obj.values())
        if isinstance(obj, list):
            return any(_has_argv_nodes(v) for v in obj)
        return False

    if _has_argv_nodes(ir):
        top_span = copy_span(ir["span"])
        top_tags = copy_tags(ir["tags"])
        state.rodata.append({"label": ".global.__argc", "bytes": "00" * 8, "span": copy_span(top_span)})
        state.rodata.append({"label": ".global.__argv", "bytes": "00" * 8, "span": copy_span(top_span)})
        if target == "windows-x86_64":
            # Parse GetCommandLineA() into .global.__win_argv_ptrs[64] + .global.__win_argv_buf[4096]
            state.rodata.append({"label": ".global.__win_argv_ptrs", "bytes": "00" * (64 * 8), "span": copy_span(top_span)})
            state.rodata.append({"label": ".global.__win_argv_buf", "bytes": "00" * 4096, "span": copy_span(top_span)})

            def _wa(node: str, **kw: Any) -> dict[str, Any]:
                return {"node": node, "layer": "core1", "span": copy_span(top_span), "tags": copy_tags(top_tags), **kw}

            state.instructions.extend(
                [
                    _wa("PushReg", reg="rbp"),
                    _wa("MovReg", dst="rbp", src="rsp"),
                    _wa("MovImm", dst="r11", value=-16),
                    _wa("AndReg", dst="rsp", src="r11"),
                    _wa("SubImm", dst="rsp", imm=32),
                    _wa("CallIndirectSym", symbol=".iat.GetCommandLineA"),
                    _wa("MovReg", dst="rsp", src="rbp"),
                    _wa("PopReg", reg="rbp"),
                    # rsi = cmdline ptr, rdi = write ptr in __win_argv_buf, rdx = __win_argv_ptrs, rcx = argc (0)
                    # r9 = __win_argv_buf + 4095 (reserves final byte at offset 4095 for NUL terminator)
                    _wa("MovReg", dst="rsi", src="rax"),
                    _wa("MovSym", dst="rdi", symbol=".global.__win_argv_buf"),
                    _wa("MovReg", dst="r9", src="rdi"),
                    _wa("MovImm", dst="r11", value=4095),
                    _wa("AddReg", dst="r9", src="r11"),
                    _wa("MovSym", dst="rdx", symbol=".global.__win_argv_ptrs"),
                    _wa("MovImm", dst="rcx", value=0),
                    # Store &__win_argv_ptrs into .global.__argv
                    _wa("MovSym", dst="r11", symbol=".global.__argv"),
                    _wa("StoreMem64", addr="r11", src="rdx"),
                    # Outer loop: skip spaces/tabs
                    _wa("Label", name=".L_wargv_skip"),
                    _wa("LoadMemByte", dst="rax", addr="rsi"),
                    _wa("MovImm", dst="r11", value=0),
                    _wa("CmpReg", left="rax", right="r11"),
                    _wa("Jcc", cond="je", target=".L_wargv_done"),
                    _wa("MovImm", dst="r11", value=32),
                    _wa("CmpReg", left="rax", right="r11"),
                    _wa("Jcc", cond="je", target=".L_wargv_skip_next"),
                    _wa("MovImm", dst="r11", value=9),
                    _wa("CmpReg", left="rax", right="r11"),
                    _wa("Jcc", cond="jne", target=".L_wargv_tok"),
                    _wa("Label", name=".L_wargv_skip_next"),
                    _wa("AddImm", dst="rsi", imm=1),
                    _wa("Jmp", target=".L_wargv_skip"),
                    # Start of token: check argc < 64 and rdi < buf_end
                    _wa("Label", name=".L_wargv_tok"),
                    _wa("MovImm", dst="r11", value=64),
                    _wa("CmpReg", left="rcx", right="r11"),
                    _wa("Jcc", cond="jge", target=".L_wargv_done"),
                    _wa("CmpReg", left="rdi", right="r9"),
                    _wa("Jcc", cond="jae", target=".L_wargv_done"),
                    # argv[argc] = rdi
                    _wa("MovReg", dst="r10", src="rcx"),
                    _wa("ShlImm", dst="r10", imm=3),
                    _wa("AddReg", dst="r10", src="rdx"),
                    _wa("StoreMem64", addr="r10", src="rdi"),
                    _wa("AddImm", dst="rcx", imm=1),
                    # r8 = in_quote (0 or 1)
                    _wa("MovImm", dst="r8", value=0),
                    _wa("Label", name=".L_wargv_copy"),
                    _wa("LoadMemByte", dst="rax", addr="rsi"),
                    _wa("MovImm", dst="r11", value=0),
                    _wa("CmpReg", left="rax", right="r11"),
                    _wa("Jcc", cond="je", target=".L_wargv_end_tok"),
                    # Check backslash '\\' (92) — Windows CommandLineToArgvW escaping rules:
                    #   2n backslashes before '"' -> emit n '\\' and toggle in_quote
                    #   2n+1 backslashes before '"' -> emit n '\\' and literal '"'
                    #   backslashes not before '"' -> emit literally
                    _wa("MovImm", dst="r11", value=92),
                    _wa("CmpReg", left="rax", right="r11"),
                    _wa("Jcc", cond="jne", target=".L_wargv_not_bs"),
                    _wa("MovImm", dst="r10", value=0),
                    _wa("Label", name=".L_wargv_bs_count"),
                    _wa("AddImm", dst="r10", imm=1),
                    _wa("AddImm", dst="rsi", imm=1),
                    _wa("LoadMemByte", dst="rax", addr="rsi"),
                    _wa("MovImm", dst="r11", value=92),
                    _wa("CmpReg", left="rax", right="r11"),
                    _wa("Jcc", cond="je", target=".L_wargv_bs_count"),
                    # Check if followed by '"' (34)
                    _wa("MovImm", dst="r11", value=34),
                    _wa("CmpReg", left="rax", right="r11"),
                    _wa("Jcc", cond="je", target=".L_wargv_bs_quote"),
                    # Not followed by '"': emit r10 literal backslashes
                    _wa("Label", name=".L_wargv_bs_lit"),
                    _wa("MovImm", dst="r11", value=0),
                    _wa("CmpReg", left="r10", right="r11"),
                    _wa("Jcc", cond="je", target=".L_wargv_copy"),
                    _wa("CmpReg", left="rdi", right="r9"),
                    _wa("Jcc", cond="jae", target=".L_wargv_end_tok_done"),
                    _wa("MovImm", dst="r11", value=92),
                    _wa("StoreByte", addr="rdi", src="r11"),
                    _wa("AddImm", dst="rdi", imm=1),
                    _wa("SubImm", dst="r10", imm=1),
                    _wa("Jmp", target=".L_wargv_bs_lit"),
                    # Followed by '"': consume '"' and emit r10 // 2 backslashes
                    _wa("Label", name=".L_wargv_bs_quote"),
                    _wa("AddImm", dst="rsi", imm=1),
                    _wa("Label", name=".L_wargv_bs_q_loop"),
                    _wa("MovImm", dst="r11", value=2),
                    _wa("CmpReg", left="r10", right="r11"),
                    _wa("Jcc", cond="jl", target=".L_wargv_bs_q_rem"),
                    _wa("CmpReg", left="rdi", right="r9"),
                    _wa("Jcc", cond="jae", target=".L_wargv_end_tok_done"),
                    _wa("MovImm", dst="r11", value=92),
                    _wa("StoreByte", addr="rdi", src="r11"),
                    _wa("AddImm", dst="rdi", imm=1),
                    _wa("SubImm", dst="r10", imm=2),
                    _wa("Jmp", target=".L_wargv_bs_q_loop"),
                    _wa("Label", name=".L_wargv_bs_q_rem"),
                    _wa("MovImm", dst="r11", value=0),
                    _wa("CmpReg", left="r10", right="r11"),
                    _wa("Jcc", cond="jne", target=".L_wargv_bs_q_lit"),
                    # Even (2n) backslashes before '"': toggle in_quote
                    _wa("MovImm", dst="r11", value=1),
                    _wa("XorReg", dst="r8", src="r11"),
                    _wa("Jmp", target=".L_wargv_copy"),
                    # Odd (2n+1) backslashes before '"': emit literal '"'
                    _wa("Label", name=".L_wargv_bs_q_lit"),
                    _wa("CmpReg", left="rdi", right="r9"),
                    _wa("Jcc", cond="jae", target=".L_wargv_end_tok_done"),
                    _wa("MovImm", dst="r11", value=34),
                    _wa("StoreByte", addr="rdi", src="r11"),
                    _wa("AddImm", dst="rdi", imm=1),
                    _wa("Jmp", target=".L_wargv_copy"),
                    _wa("Label", name=".L_wargv_not_bs"),
                    # Check quote '"' (34)
                    _wa("MovImm", dst="r11", value=34),
                    _wa("CmpReg", left="rax", right="r11"),
                    _wa("Jcc", cond="jne", target=".L_wargv_not_q"),
                    _wa("MovImm", dst="r11", value=1),
                    _wa("XorReg", dst="r8", src="r11"),
                    _wa("AddImm", dst="rsi", imm=1),
                    _wa("Jmp", target=".L_wargv_copy"),
                    _wa("Label", name=".L_wargv_not_q"),
                    # If not in_quote and (ch == ' ' or ch == '\t'), end token
                    _wa("MovImm", dst="r11", value=0),
                    _wa("CmpReg", left="r8", right="r11"),
                    _wa("Jcc", cond="jne", target=".L_wargv_emit_ch"),
                    _wa("MovImm", dst="r11", value=32),
                    _wa("CmpReg", left="rax", right="r11"),
                    _wa("Jcc", cond="je", target=".L_wargv_end_tok"),
                    _wa("MovImm", dst="r11", value=9),
                    _wa("CmpReg", left="rax", right="r11"),
                    _wa("Jcc", cond="je", target=".L_wargv_end_tok"),
                    _wa("Label", name=".L_wargv_emit_ch"),
                    _wa("CmpReg", left="rdi", right="r9"),
                    _wa("Jcc", cond="jae", target=".L_wargv_end_tok_done"),
                    _wa("StoreByte", addr="rdi", src="rax"),
                    _wa("AddImm", dst="rdi", imm=1),
                    _wa("AddImm", dst="rsi", imm=1),
                    _wa("Jmp", target=".L_wargv_copy"),
                    _wa("Label", name=".L_wargv_end_tok"),
                    _wa("MovImm", dst="r11", value=0),
                    _wa("StoreByte", addr="rdi", src="r11"),
                    _wa("AddImm", dst="rdi", imm=1),
                    _wa("Jmp", target=".L_wargv_skip"),
                    # Buffer full: NUL-terminate current token at rdi (<= buf_end) and stop
                    _wa("Label", name=".L_wargv_end_tok_done"),
                    _wa("MovImm", dst="r11", value=0),
                    _wa("StoreByte", addr="rdi", src="r11"),
                    _wa("Label", name=".L_wargv_done"),
                    _wa("MovSym", dst="r11", symbol=".global.__argc"),
                    _wa("StoreMem64", addr="r11", src="rcx"),
                ]
            )
        else:
            state.instructions.extend(
                [
                    {"node": "LoadMem64", "layer": "core1", "dst": "rax", "addr": "rsp", "span": top_span, "tags": copy_tags(top_tags)},
                    {"node": "MovSym", "layer": "core1", "dst": "r11", "symbol": ".global.__argc", "span": copy_span(top_span), "tags": copy_tags(top_tags)},
                    {"node": "StoreMem64", "layer": "core1", "addr": "r11", "src": "rax", "span": copy_span(top_span), "tags": copy_tags(top_tags)},
                    {"node": "MovReg", "layer": "core1", "dst": "rax", "src": "rsp", "span": copy_span(top_span), "tags": copy_tags(top_tags)},
                    {"node": "AddImm", "layer": "core1", "dst": "rax", "imm": 8, "span": copy_span(top_span), "tags": copy_tags(top_tags)},
                    {"node": "MovSym", "layer": "core1", "dst": "r11", "symbol": ".global.__argv", "span": copy_span(top_span), "tags": copy_tags(top_tags)},
                    {"node": "StoreMem64", "layer": "core1", "addr": "r11", "src": "rax", "span": copy_span(top_span), "tags": copy_tags(top_tags)},
                ]
            )
    top_arenas = {s["name"]: s["span"] for s in ir["body"] if s["node"] == "ArenaAlloc"}
    if top_arenas and ir.get("functions"):
        fn_used: set[str] = set()
        for fn in ir.get("functions", []):
            if fn["node"] == "FnDef":
                fn_defs: set[str] = set()
                for s in fn["body"]:
                    _collect_stmt_vars(s, fn_defs, fn_used)
        for aname, aspan in top_arenas.items():
            if aname in fn_used:
                state.global_arenas.add(aname)
                state.rodata.append(
                    {"label": f".global.arena_{aname}", "bytes": "00" * 8, "span": copy_span(aspan)}
                )
    if spill_count > 0:
        top_span = copy_span(ir["span"])
        top_tags = copy_tags(ir["tags"])
        frame_bytes = ((spill_count * 8 + 15) // 16) * 16
        state.instructions.extend(
            [
                {"node": "PushReg", "layer": "core1", "reg": "rbp", "span": top_span, "tags": copy_tags(top_tags)},
                {"node": "MovReg", "layer": "core1", "dst": "rbp", "src": "rsp", "span": copy_span(top_span), "tags": copy_tags(top_tags)},
            ]
        )
        if frame_bytes <= 127:
            state.instructions.append({"node": "SubImm", "layer": "core1", "dst": "rsp", "imm": frame_bytes, "span": copy_span(top_span), "tags": copy_tags(top_tags)})
        else:
            state.instructions.append({"node": "MovImm", "layer": "core1", "dst": "r10", "value": frame_bytes, "span": copy_span(top_span), "tags": copy_tags(top_tags)})
            state.instructions.append({"node": "SubReg", "layer": "core1", "dst": "rsp", "src": "r10", "span": copy_span(top_span), "tags": copy_tags(top_tags)})
    state.emit_stmts(ir["body"])

    for fn in ir.get("functions", []):
        if fn["node"] == "FnDef":
            _lower_fn_def(fn, state)
        elif fn["node"] == "Core1FnDef":
            _lower_core1_fn_def(fn, state, arch)
        elif fn["node"] == "ExternFnDef":
            _lower_extern_fn_def(fn, state)

    if state.needs_print_i64:
        _emit_rt_print_i64(state, copy_span(ir["span"]))
    if state.needs_print_i64_nonl:
        _emit_rt_print_i64_nonl(state, copy_span(ir["span"]))
    if state.needs_read_to:
        _emit_rt_read_to(state, copy_span(ir["span"]))
    if state.needs_win32_ui:
        _emit_rt_win32_ui_present(state, copy_span(ir["span"]))
    if state.needs_thread_rt:
        _emit_rt_threads(state, copy_span(ir["span"]))
    if state.needs_subprocess_rt:
        _emit_rt_subprocess(state, copy_span(ir["span"]))

    out: dict[str, Any] = {
        "node": "Module",
        "layer": "core1",
        "arch": arch,
        "span": copy_span(ir["span"]),
        "tags": copy_tags(ir["tags"]),
        "instructions": state.instructions,
    }
    if state.rodata:
        out["rodata"] = state.rodata
    if state.simd_diagnostics:
        out["simd_diagnostics"] = state.simd_diagnostics
    validate_ir(out, "core1")
    return out
