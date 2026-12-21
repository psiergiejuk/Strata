from __future__ import annotations

import os
import time as _pytime
from typing import Any

from strata.ir.validator import validate_ir

_MASK64 = (1 << 64) - 1
_SIGN64 = 1 << 63
_MAX_LOOP_ITERS = 1_000_000


class _ReturnSignal(Exception):
    def __init__(self, value: int) -> None:
        self.value = value


class _BreakSignal(Exception):
    pass


class _ContinueSignal(Exception):
    pass


def _to_i64(val: int) -> int:
    v = val & _MASK64
    return v - (1 << 64) if v >= _SIGN64 else v


def _trunc_div(a: int, b: int) -> int:
    if b == 0:
        raise ZeroDivisionError("Division by zero in Core 2 interpreter")
    q = abs(a) // abs(b)
    return _to_i64(-q if (a < 0) ^ (b < 0) else q)


_LOG_LEVEL_FUNCS: dict[str, tuple[str, bool]] = {
    "std__log__debug": ("DEBUG", False),
    "std__log__info": ("INFO", False),
    "std__log__warn": ("WARN", False),
    "std__log__error": ("ERROR", False),
    "std__log__debug_i64": ("DEBUG", True),
    "std__log__info_i64": ("INFO", True),
    "std__log__warn_i64": ("WARN", True),
    "std__log__error_i64": ("ERROR", True),
}


def _decode_log_msg(raw: Any) -> str:
    if isinstance(raw, bytes):
        return raw.decode("utf-8", errors="replace")
    return str(raw)


def _eval_expr(
    expr: dict[str, Any],
    env: dict[str, Any],
    fns: dict[str, dict[str, Any]],
    arenas: dict[str, list[Any]],
    stdout_chunks: list[str],
    on_stmt: Any = None,
    call_stack: list[str] | None = None,
    log_events: list[dict[str, Any]] | None = None,
) -> Any:
    kind = expr["node"]
    if kind == "IntConst":
        return _to_i64(int(expr["value"]))
    if kind == "FloatConst":
        return float(expr["value"])
    if kind == "BoolConst":
        return 1 if expr["value"] else 0
    if kind == "SliceConst":
        return expr["data"].encode("utf-8")
    if kind == "VarLoad":
        return env[expr["name"]]
    if kind == "LoadByte":
        idx = int(_eval_expr(expr["index"], env, fns, arenas, stdout_chunks))
        if "buf" in expr:
            return int(arenas[expr["buf"]][idx]) & 0xFF
        base_bytes = _eval_expr(expr["base"], env, fns, arenas, stdout_chunks)
        return int(base_bytes[idx])
    if kind == "SoALoad":
        idx = _eval_expr(expr["index"], env, fns, arenas, stdout_chunks)
        step = expr.get("stride", 8) // 8
        slot = (expr["col_offset"] // 8) + idx * step
        return arenas[expr["table"]][slot]
    if kind == "SoACount":
        buf = arenas[expr["table"]]
        lbase = expr["left_offset"] // 8
        rbase = expr["right_offset"] // 8
        step = expr.get("stride", 8) // 8
        op = expr["op"]
        count = 0
        for i in range(expr["rows"]):
            lv, rv = buf[lbase + i * step], buf[rbase + i * step]
            if (op == ">" and lv > rv) or (op == "<" and lv < rv) or (op == "==" and lv == rv):
                count += 1
        return _to_i64(count)
    if kind == "SoASum":
        buf = arenas[expr["table"]]
        base = expr["col_offset"] // 8
        step = expr.get("stride", 8) // 8
        total = 0
        for i in range(expr["rows"]):
            total = _to_i64(total + buf[base + i * step])
        return total
    if kind in ("SoAMin", "SoAMax"):
        buf = arenas[expr["table"]]
        base = expr["col_offset"] // 8
        step = expr.get("stride", 8) // 8
        vals = [buf[base + i * step] for i in range(expr["rows"])]
        return _to_i64(min(vals) if kind == "SoAMin" else max(vals))
    if kind == "SoAFilterSum":
        buf = arenas[expr["table"]]
        lbase = expr["left_offset"] // 8
        rbase = expr["right_offset"] // 8
        sbase = expr["sum_offset"] // 8
        step = expr.get("stride", 8) // 8
        op = expr["op"]
        total = 0
        for i in range(expr["rows"]):
            lv, rv = buf[lbase + i * step], buf[rbase + i * step]
            if (op == ">" and lv > rv) or (op == "<" and lv < rv) or (op == "==" and lv == rv):
                total = _to_i64(total + buf[sbase + i * step])
        return total
    if kind == "SysTime":
        return int(_pytime.time())
    if kind == "SysMonotonicNs":
        return _pytime.monotonic_ns()
    if kind == "SysSleepMs":
        ms = int(_eval_expr(expr["ms"], env, fns, arenas, stdout_chunks))
        _pytime.sleep(max(ms, 0) / 1000.0)
        return 0
    if kind == "SysUiPresent":
        return -1
    if kind == "SysPathOp":
        op = expr["op"]
        p1 = expr["path"]
        try:
            if op == "mkdir":
                os.mkdir(p1, 0o755)
                return 0
            if op == "rmdir":
                os.rmdir(p1)
                return 0
            if op == "remove":
                os.unlink(p1)
                return 0
            if op == "rename":
                os.rename(p1, expr["path2"])
                return 0
            if op == "exists":
                return 1 if os.path.exists(p1) else 0
        except OSError as exc:
            return -(exc.errno or 1)
    if kind == "SysOpen":
        mode_map = {
            0: os.O_RDONLY,
            1: os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
            2: os.O_WRONLY | os.O_CREAT | os.O_APPEND,
            3: os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
        }
        flags = mode_map.get(expr["mode"], os.O_RDONLY)
        perm = 0o755 if expr["mode"] == 3 else 0o644
        try:
            return os.open(expr["path"], flags, perm)
        except OSError as exc:
            return -(exc.errno or 1)
    if kind == "SysReadBuf":
        fd = int(_eval_expr(expr["fd"], env, fns, arenas, stdout_chunks))
        length = int(_eval_expr(expr["length"], env, fns, arenas, stdout_chunks))
        raw = os.read(fd, length)
        buf = arenas[expr["buf"]]
        for i, b in enumerate(raw):
            buf[i] = b
        return len(raw)
    if kind == "SysWriteBuf":
        fd = int(_eval_expr(expr["fd"], env, fns, arenas, stdout_chunks))
        length = int(_eval_expr(expr["length"], env, fns, arenas, stdout_chunks))
        buf = arenas[expr["buf"]]
        raw = bytes(int(buf[i]) & 0xFF for i in range(length))
        return os.write(fd, raw)
    if kind == "SysReadTo":
        in_fd = int(_eval_expr(expr["in_fd"], env, fns, arenas, stdout_chunks))
        out_fd = int(_eval_expr(expr["out_fd"], env, fns, arenas, stdout_chunks))
        total = 0
        while True:
            chunk = os.read(in_fd, 4096)
            if not chunk:
                break
            total += len(chunk)
            if out_fd == 1:
                stdout_chunks.append(chunk.decode("utf-8", errors="replace"))
            else:
                os.write(out_fd, chunk)
        return total
    if kind == "CallExpr":
        callee = expr["callee"]
        if callee.startswith("std__log__"):
            arg_vals = [_eval_expr(a, env, fns, arenas, stdout_chunks, on_stmt, call_stack, log_events) for a in expr["args"]]
            if callee in _LOG_LEVEL_FUNCS:
                lvl_name, has_val = _LOG_LEVEL_FUNCS[callee]
                msg_text = _decode_log_msg(arg_vals[0]) if arg_vals else ""
                val_item = int(arg_vals[-1]) if has_val and len(arg_vals) >= 2 else None
                if log_events is not None:
                    if len(log_events) >= 128:
                        log_events.pop(0)
                    log_events.append({
                        "level": lvl_name,
                        "msg": msg_text,
                        "val": val_item,
                        "line": int(expr.get("span", {}).get("line", 0)),
                        "fn": call_stack[-1] if call_stack else "<main>",
                    })
                return 1
            if callee == "std__log__clear":
                if log_events is not None:
                    log_events.clear()
                return 0
            if callee == "std__log__count":
                return len(log_events) if log_events is not None else 0
            return 0
        fn = fns[callee]
        if fn["node"] != "FnDef":
            raise ValueError(f"Core 2 interpreter cannot execute target-specific {fn['node']} '{fn['name']}'")
        arg_vals = [_eval_expr(a, env, fns, arenas, stdout_chunks, on_stmt, call_stack, log_events) for a in expr["args"]]
        fn_env = {p["name"]: v for p, v in zip(fn["params"], arg_vals)}
        if call_stack is not None:
            call_stack.append(callee)
        try:
            _exec_stmts(fn["body"], fn_env, fns, arenas, stdout_chunks, on_stmt, call_stack, log_events)
        except _ReturnSignal as ret:
            return ret.value
        finally:
            if call_stack is not None:
                call_stack.pop()
        return 0
    if kind == "UnaryOp":
        val = _eval_expr(expr["operand"], env, fns, arenas, stdout_chunks)
        if expr["op"] == "-":
            return _to_i64(-val)
        raise ValueError(f"Unsupported Core 2 unary op: {expr['op']}")
    if kind == "BinOp":
        left = _eval_expr(expr["left"], env, fns, arenas, stdout_chunks)
        right = _eval_expr(expr["right"], env, fns, arenas, stdout_chunks)
        op = expr["op"]
        if expr.get("type") == "f64":
            lf, rf = float(left), float(right)
            if op == "+":
                return lf + rf
            if op == "-":
                return lf - rf
            if op == "*":
                return lf * rf
            if op == "/":
                return lf / rf
        if op == "+":
            return _to_i64(left + right)
        if op == "-":
            return _to_i64(left - right)
        if op == "*":
            return _to_i64(left * right)
        if op == "/":
            return _trunc_div(left, right)
        if op == "%":
            return _to_i64(left - _trunc_div(left, right) * right)
        if op == "&":
            return _to_i64(left & right)
        if op == "|":
            return _to_i64(left | right)
        if op == "^":
            return _to_i64(left ^ right)
        if op == "<<":
            return _to_i64(left << (right & 63))
        if op == ">>":
            return _to_i64(left >> (right & 63))
        raise ValueError(f"Unsupported Core 2 binary op: {op}")
    raise ValueError(f"Unsupported Core 2 expression in interpreter: {kind}")


def _eval_cmp(
    cmp_node: dict[str, Any],
    env: dict[str, int],
    fns: dict[str, dict[str, Any]],
    arenas: dict[str, list[int]],
    stdout_chunks: list[str],
) -> bool:
    if cmp_node["node"] == "BoolOp":
        if cmp_node["op"] == "and":
            return _eval_cmp(cmp_node["left"], env, fns, arenas, stdout_chunks) and _eval_cmp(
                cmp_node["right"], env, fns, arenas, stdout_chunks
            )
        if cmp_node["op"] == "or":
            return _eval_cmp(cmp_node["left"], env, fns, arenas, stdout_chunks) or _eval_cmp(
                cmp_node["right"], env, fns, arenas, stdout_chunks
            )
    if cmp_node["node"] == "SliceEq":
        b1 = _eval_expr(cmp_node["ptr1"], env, fns, arenas, stdout_chunks)
        l1 = int(_eval_expr(cmp_node["len1"], env, fns, arenas, stdout_chunks))
        b2 = _eval_expr(cmp_node["ptr2"], env, fns, arenas, stdout_chunks)
        l2 = int(_eval_expr(cmp_node["len2"], env, fns, arenas, stdout_chunks))
        eq = (l1 == l2) and (b1[:l1] == b2[:l2])
        return eq if cmp_node["op"] == "==" else (not eq)
    if cmp_node["node"] != "CmpOp":
        return bool(_eval_expr(cmp_node, env, fns, arenas, stdout_chunks))
    left = _eval_expr(cmp_node["left"], env, fns, arenas, stdout_chunks)
    right = _eval_expr(cmp_node["right"], env, fns, arenas, stdout_chunks)
    op = cmp_node["op"]
    if op == "==":
        return left == right
    if op == "!=":
        return left != right
    if op == "<":
        return left < right
    if op == "<=":
        return left <= right
    if op == ">":
        return left > right
    if op == ">=":
        return left >= right
    raise ValueError(f"Unsupported Core 2 comparison op: {op}")


def _exec_stmts(
    stmts: list[dict[str, Any]],
    env: dict[str, int],
    fns: dict[str, dict[str, Any]],
    arenas: dict[str, list[int]],
    stdout_chunks: list[str],
    on_stmt: Any = None,
    call_stack: list[str] | None = None,
    log_events: list[dict[str, Any]] | None = None,
) -> int | None:
    for stmt in stmts:
        if on_stmt is not None:
            on_stmt(stmt, env, call_stack if call_stack is not None else ["<main>"])
        kind = stmt["node"]
        if kind == "ArenaAlloc":
            if stmt.get("layout") == "Buf":
                arenas[stmt["name"]] = [0] * stmt["total_bytes"]
            else:
                arenas[stmt["name"]] = [0] * (stmt["total_bytes"] // 8)
        elif kind == "ArenaFree":
            arenas.pop(stmt["name"], None)
        elif kind == "BufStore":
            idx = int(_eval_expr(stmt["index"], env, fns, arenas, stdout_chunks))
            val = int(_eval_expr(stmt["value"], env, fns, arenas, stdout_chunks))
            arenas[stmt["buf"]][idx] = val & 0xFF
        elif kind == "SoAStore":
            idx = _eval_expr(stmt["index"], env, fns, arenas, stdout_chunks)
            val = _eval_expr(stmt["value"], env, fns, arenas, stdout_chunks)
            step = stmt.get("stride", 8) // 8
            slot = (stmt["col_offset"] // 8) + idx * step
            arenas[stmt["table"]][slot] = val
        elif kind == "SliceStore":
            raw = stmt["data"].encode("utf-8")
            env[stmt["name"]] = raw
            env[stmt["len_name"]] = len(raw)
        elif kind == "SliceSubStore":
            base_bytes = _eval_expr(stmt["base"], env, fns, arenas, stdout_chunks, on_stmt, call_stack)
            s = int(_eval_expr(stmt["start"], env, fns, arenas, stdout_chunks, on_stmt, call_stack))
            e = int(_eval_expr(stmt["end"], env, fns, arenas, stdout_chunks, on_stmt, call_stack))
            sub = base_bytes[s:e]
            env[stmt["name"]] = sub
            env[stmt["len_name"]] = len(sub)
        elif kind == "SliceCallStore":
            ptr_bytes, slen = _eval_expr(stmt["call"], env, fns, arenas, stdout_chunks, on_stmt, call_stack)
            env[stmt["name"]] = ptr_bytes
            env[stmt["len_name"]] = slen
        elif kind == "ReturnSlice":
            ptr_bytes = _eval_expr(stmt["ptr"], env, fns, arenas, stdout_chunks, on_stmt, call_stack)
            slen = int(_eval_expr(stmt["length"], env, fns, arenas, stdout_chunks, on_stmt, call_stack))
            raise _ReturnSignal((ptr_bytes[:slen], slen))
        elif kind == "SysWriteSlice":
            raw = _eval_expr(stmt["ptr"], env, fns, arenas, stdout_chunks)
            length = int(_eval_expr(stmt["length"], env, fns, arenas, stdout_chunks))
            stdout_chunks.append(raw[:length].decode("utf-8", errors="replace") + "\n")
        elif kind == "VarStore":
            env[stmt["name"]] = _eval_expr(stmt["value"], env, fns, arenas, stdout_chunks, on_stmt, call_stack, log_events)
        elif kind == "ReturnStmt":
            raise _ReturnSignal(_eval_expr(stmt["value"], env, fns, arenas, stdout_chunks, on_stmt, call_stack, log_events))
        elif kind == "SysWrite":
            fd = int(_eval_expr(stmt["fd_expr"], env, fns, arenas, stdout_chunks)) if "fd_expr" in stmt else stmt["fd"]
            if fd == 1:
                stdout_chunks.append(stmt["slice"]["data"])
            else:
                os.write(fd, stmt["slice"]["data"].encode("utf-8"))
        elif kind == "SysWriteInt":
            fd = int(_eval_expr(stmt["fd_expr"], env, fns, arenas, stdout_chunks)) if "fd_expr" in stmt else stmt.get("fd", 1)
            val = _eval_expr(stmt["value"], env, fns, arenas, stdout_chunks)
            text = f"{val}" if stmt.get("no_newline") else f"{val}\n"
            if fd == 1:
                stdout_chunks.append(text)
            else:
                os.write(fd, text.encode("utf-8"))
        elif kind == "ExprStmt":
            _eval_expr(stmt["expr"], env, fns, arenas, stdout_chunks, on_stmt, call_stack, log_events)
        elif kind == "SysPathOp":
            _eval_expr(stmt, env, fns, arenas, stdout_chunks)
        elif kind == "SysClose":
            fd = int(_eval_expr(stmt["fd"], env, fns, arenas, stdout_chunks))
            if fd >= 3:
                os.close(fd)
        elif kind == "SysExit":
            return _eval_expr(stmt["code"], env, fns, arenas, stdout_chunks) & 0xFF
        elif kind == "IfStmt":
            branch = stmt["then_body"] if _eval_cmp(stmt["cond"], env, fns, arenas, stdout_chunks) else stmt["else_body"]
            rc = _exec_stmts(branch, env, fns, arenas, stdout_chunks, on_stmt, call_stack, log_events)
            if rc is not None:
                return rc
        elif kind == "LoopStmt":
            iters = 0
            while _eval_cmp(stmt["cond"], env, fns, arenas, stdout_chunks):
                iters += 1
                if iters > _MAX_LOOP_ITERS:
                    raise RuntimeError("Core 2 interpreter loop iteration limit exceeded")
                try:
                    rc = _exec_stmts(stmt["body"], env, fns, arenas, stdout_chunks, on_stmt, call_stack, log_events)
                except _BreakSignal:
                    break
                except _ContinueSignal:
                    continue
                if rc is not None:
                    return rc
        elif kind == "BreakStmt":
            raise _BreakSignal()
        elif kind == "ContinueStmt":
            raise _ContinueSignal()
        else:
            raise ValueError(f"Unsupported Core 2 statement in interpreter: {kind}")
    return None


def exec_core2(
    core2_ir: dict[str, Any],
    *,
    on_stmt: Any = None,
    log_events: list[dict[str, Any]] | None = None,
) -> tuple[int, str]:
    """Execute portable Core 2 IR directly and return (exit_code, stdout)."""
    validate_ir(core2_ir, "core2")
    fns = {fn["name"]: fn for fn in core2_ir.get("functions", [])}
    env: dict[str, int] = {}
    arenas: dict[str, list[int]] = {}
    stdout_chunks: list[str] = []
    call_stack = ["<main>"]
    rc = _exec_stmts(core2_ir["body"], env, fns, arenas, stdout_chunks, on_stmt, call_stack, log_events)
    return (0 if rc is None else rc, "".join(stdout_chunks))


def run_core2(core2_ir: dict[str, Any]) -> int:
    """Execute portable Core 2 IR directly and return the process exit code (0..255)."""
    rc, _ = exec_core2(core2_ir)
    return rc
