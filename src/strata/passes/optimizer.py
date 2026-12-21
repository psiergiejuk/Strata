"""STRATA Optimizer v1 — modular Core 2 -> Core 2 and Core 1 -> Core 1 passes.

Zero architectural bloat: strictly preserves STRATA semantics and schema invariants
(validated by `validate_ir`), automatically disabled in `-g` debug builds.

Core 2 passes:
  1. Constant Folding, Algebraic Simplification & Strength Reduction (`* 2^k -> << k`)
  2. Local Constant Propagation (straight-line blocks, invalidated at control-flow joins)
  3. Dead Code Elimination (constant `if`/`loop` folding + unreachable tail truncation)
  4. Tail Call Optimization (direct tail recursion & associative additive tail recursion)

Core 1 peephole passes:
  1. `push r1; pop r2` -> `mov r2, r1` (or removed if `r1 == r2`)
  2. `mov r, r` -> removed
  3. `jmp L` immediately before `L:` -> removed
  4. `mov r8/r9, imm8; add/sub dst, r8/r9` -> `add/sub dst, imm8`
"""

from __future__ import annotations

import copy
from typing import Any

from strata.ir.nodes import copy_span, copy_tags
from strata.ir.validator import validate_ir

_I64_MIN = -(1 << 63)
_I64_MAX = (1 << 63) - 1


def _is_pure_expr(expr: dict[str, Any]) -> bool:
    kind = expr["node"]
    if kind in ("IntConst", "FloatConst", "VarLoad"):
        return True
    if kind in ("BinOp", "CmpOp"):
        if expr.get("op") in ("/", "%"):
            return False
        return _is_pure_expr(expr["left"]) and _is_pure_expr(expr["right"])
    if kind == "UnaryOp":
        return _is_pure_expr(expr["operand"])
    return False


def _int_const(val: int, span: dict[str, Any]) -> dict[str, Any]:
    return {
        "node": "IntConst",
        "layer": "core2",
        "type": "i64",
        "value": val,
        "span": copy_span(span),
        "tags": [],
    }


def _fold_binop(op: str, lv: int, rv: int) -> int | None:
    if op == "+":
        res = lv + rv
    elif op == "-":
        res = lv - rv
    elif op == "*":
        res = lv * rv
    elif op == "/":
        if rv == 0 or (lv == _I64_MIN and rv == -1):
            return None
        # Exact integer truncation toward zero (avoids float64 53-bit precision loss on large i64)
        res = (abs(lv) // abs(rv)) * (-1 if (lv < 0) ^ (rv < 0) else 1)
    elif op == "&":
        res = lv & rv
    elif op == "|":
        res = lv | rv
    elif op == "^":
        res = lv ^ rv
    elif op == "<<":
        if rv < 0 or rv >= 64:
            return None
        res = lv << rv
    elif op == ">>":
        if rv < 0 or rv >= 64:
            return None
        res = lv >> rv
    else:
        return None
    if _I64_MIN <= res <= _I64_MAX:
        return res
    return None


def _fold_cmp(op: str, lv: int, rv: int) -> int | None:
    if op == "==":
        return 1 if lv == rv else 0
    if op == "!=":
        return 1 if lv != rv else 0
    if op == "<":
        return 1 if lv < rv else 0
    if op == "<=":
        return 1 if lv <= rv else 0
    if op == ">":
        return 1 if lv > rv else 0
    if op == ">=":
        return 1 if lv >= rv else 0
    return None


def _ast_node_count(expr: dict[str, Any]) -> int:
    kind = expr["node"]
    if kind in ("IntConst", "FloatConst", "VarLoad"):
        return 1
    if kind == "UnaryOp":
        return 1 + _ast_node_count(expr["operand"])
    if kind in ("BinOp", "CmpOp"):
        return 1 + _ast_node_count(expr["left"]) + _ast_node_count(expr["right"])
    return 999


def _is_inline_scalar_expr(expr: dict[str, Any], allowed_vars: set[str]) -> bool:
    kind = expr["node"]
    if kind == "IntConst":
        return True
    if kind == "VarLoad":
        return expr.get("type") == "i64" and expr["name"] in allowed_vars
    if kind == "UnaryOp":
        return expr.get("type") == "i64" and _is_inline_scalar_expr(expr["operand"], allowed_vars)
    if kind == "BinOp":
        if expr.get("type") != "i64" or expr.get("op") in ("/", "%"):
            return False
        return _is_inline_scalar_expr(expr["left"], allowed_vars) and _is_inline_scalar_expr(expr["right"], allowed_vars)
    if kind == "CmpOp":
        if expr.get("operand_type") != "i64":
            return False
        return _is_inline_scalar_expr(expr["left"], allowed_vars) and _is_inline_scalar_expr(expr["right"], allowed_vars)
    return False


def _subst_expr(expr: dict[str, Any], mapping: dict[str, dict[str, Any]]) -> dict[str, Any]:
    kind = expr["node"]
    if kind == "VarLoad" and expr["name"] in mapping:
        return copy.deepcopy(mapping[expr["name"]])
    if kind == "UnaryOp":
        return {**expr, "operand": _subst_expr(expr["operand"], mapping)}
    if kind in ("BinOp", "CmpOp"):
        return {**expr, "left": _subst_expr(expr["left"], mapping), "right": _subst_expr(expr["right"], mapping)}
    return copy.deepcopy(expr)


def _count_var_uses(expr: dict[str, Any], counts: dict[str, int]) -> None:
    kind = expr["node"]
    if kind == "VarLoad":
        name = expr["name"]
        if name in counts:
            counts[name] += 1
    elif kind == "UnaryOp":
        _count_var_uses(expr["operand"], counts)
    elif kind in ("BinOp", "CmpOp"):
        _count_var_uses(expr["left"], counts)
        _count_var_uses(expr["right"], counts)


def _build_inline_candidates(functions: list[dict[str, Any]]) -> dict[str, tuple[list[str], dict[str, Any], dict[str, int]]]:
    """Identify small straight-line pure i64 functions safe for expression-level inlining."""
    candidates: dict[str, tuple[list[str], dict[str, Any], dict[str, int]]] = {}
    for fn in functions:
        if fn.get("node") != "FnDef" or fn.get("return_type") != "i64":
            continue
        params = fn.get("params", [])
        if any(p.get("type") != "i64" for p in params):
            continue
        body = fn.get("body", [])
        if not body or len(body) > 5 or body[-1]["node"] != "ReturnStmt":
            continue
        param_names = [p["name"] for p in params]
        param_set = set(param_names)
        env: dict[str, dict[str, Any]] = {}
        ok = True
        for st in body[:-1]:
            if st["node"] != "VarStore" or st.get("type") != "i64":
                ok = False
                break
            val = st["value"]
            if not _is_inline_scalar_expr(val, param_set | set(env.keys())):
                ok = False
                break
            subst_val = _subst_expr(val, env)
            if _ast_node_count(subst_val) > 25:
                ok = False
                break
            env[st["name"]] = subst_val
        if not ok:
            continue
        ret_val = body[-1]["value"]
        if not _is_inline_scalar_expr(ret_val, param_set | set(env.keys())):
            continue
        inlined_ret = _subst_expr(ret_val, env)
        if _ast_node_count(inlined_ret) > 30:
            continue
        uses = {p: 0 for p in param_names}
        _count_var_uses(inlined_ret, uses)
        candidates[fn["name"]] = (param_names, inlined_ret, uses)
    return candidates


def _opt_expr(
    expr: dict[str, Any],
    consts: dict[str, int],
    inline_fns: dict[str, tuple[list[str], dict[str, Any], dict[str, int]]] | None = None,
) -> dict[str, Any]:
    kind = expr["node"]
    if kind == "VarLoad":
        name = expr["name"]
        if expr.get("type") == "i64" and name in consts:
            return _int_const(consts[name], expr["span"])
        return expr

    if kind == "UnaryOp":
        opnd = _opt_expr(expr["operand"], consts, inline_fns)
        expr = {**expr, "operand": opnd}
        if expr.get("op") == "-" and opnd["node"] == "IntConst":
            v = -opnd["value"]
            if _I64_MIN <= v <= _I64_MAX:
                return _int_const(v, expr["span"])
        return expr

    if kind == "BinOp" and expr.get("type") == "i64":
        left = _opt_expr(expr["left"], consts, inline_fns)
        right = _opt_expr(expr["right"], consts, inline_fns)
        op = expr["op"]
        # 1. Constant folding
        if left["node"] == "IntConst" and right["node"] == "IntConst":
            folded = _fold_binop(op, left["value"], right["value"])
            if folded is not None:
                return _int_const(folded, expr["span"])
        # 2. Algebraic simplification & strength reduction
        if right["node"] == "IntConst":
            rv = right["value"]
            if op in ("+", "-", "|", "^", "<<", ">>") and rv == 0:
                return left
            if op in ("*", "/") and rv == 1:
                return left
            if op in ("*", "&") and rv == 0 and _is_pure_expr(left):
                return _int_const(0, expr["span"])
            if op == "*" and rv > 1 and (rv & (rv - 1)) == 0:
                shift = rv.bit_length() - 1
                return {
                    **expr,
                    "op": "<<",
                    "left": left,
                    "right": _int_const(shift, right["span"]),
                }
        if left["node"] == "IntConst":
            lv = left["value"]
            if op in ("+", "|", "^") and lv == 0:
                return right
            if op == "*" and lv == 1:
                return right
            if op in ("*", "&") and lv == 0 and _is_pure_expr(right):
                return _int_const(0, expr["span"])
            if op == "*" and lv > 1 and (lv & (lv - 1)) == 0:
                shift = lv.bit_length() - 1
                return {
                    **expr,
                    "op": "<<",
                    "left": right,
                    "right": _int_const(shift, left["span"]),
                }
        return {**expr, "left": left, "right": right}

    if kind == "CmpOp":
        left = _opt_expr(expr["left"], consts, inline_fns)
        right = _opt_expr(expr["right"], consts, inline_fns)
        if expr.get("operand_type") == "i64" and left["node"] == "IntConst" and right["node"] == "IntConst":
            folded = _fold_cmp(expr["op"], left["value"], right["value"])
            if folded is not None:
                return _int_const(folded, expr["span"])
        return {**expr, "left": left, "right": right}

    if kind == "CallExpr":
        opt_args = [_opt_expr(a, consts, inline_fns) for a in expr["args"]]
        callee = expr.get("callee")
        if inline_fns and callee in inline_fns:
            pnames, body_expr, uses = inline_fns[callee]
            if len(opt_args) == len(pnames):
                safe = True
                for pname, arg in zip(pnames, opt_args):
                    u = uses[pname]
                    if u == 0 and not _is_pure_expr(arg):
                        safe = False
                        break
                    if u > 1 and arg["node"] not in ("IntConst", "VarLoad"):
                        safe = False
                        break
                if safe:
                    mapping = dict(zip(pnames, opt_args))
                    inlined = _subst_expr(body_expr, mapping)
                    return _opt_expr(inlined, consts, None)
        return {**expr, "args": opt_args}

    # Generic recursive optimization for remaining expression nodes
    out = dict(expr)
    for k, v in expr.items():
        if isinstance(v, dict) and "node" in v:
            out[k] = _opt_expr(v, consts, inline_fns)
        elif isinstance(v, list):
            out[k] = [_opt_expr(it, consts, inline_fns) if isinstance(it, dict) and "node" in it else it for it in v]
    return out


def _opt_stmts(
    stmts: list[dict[str, Any]],
    consts: dict[str, int] | None = None,
    inline_fns: dict[str, tuple[list[str], dict[str, Any], dict[str, int]]] | None = None,
) -> list[dict[str, Any]]:
    env: dict[str, int] = consts if consts is not None else {}
    out: list[dict[str, Any]] = []
    for s in stmts:
        kind = s["node"]
        if kind == "VarStore":
            val = _opt_expr(s["value"], env, inline_fns)
            s2 = {**s, "value": val}
            name = s["name"]
            if s.get("type") == "i64" and val["node"] == "IntConst":
                env[name] = val["value"]
            else:
                env.pop(name, None)
            out.append(s2)
            continue

        if kind == "IfStmt":
            cond = _opt_expr(s["cond"], env, inline_fns)
            if cond["node"] == "IntConst":
                chosen = s["then_body"] if cond["value"] != 0 else s["else_body"]
                out.extend(_opt_stmts(chosen, env, inline_fns))
                continue
            then_b = _opt_stmts(s["then_body"], dict(env), inline_fns)
            else_b = _opt_stmts(s["else_body"], dict(env), inline_fns)
            # Any variable mutated inside either branch is no longer a known constant after the join
            env.clear()
            out.append({**s, "cond": cond, "then_body": then_b, "else_body": else_b})
            continue

        if kind == "LoopStmt":
            # Condition may depend on loop-mutated vars -> clear env before evaluating loop
            env.clear()
            cond = _opt_expr(s["cond"], {}, inline_fns)
            if cond["node"] == "IntConst" and cond["value"] == 0:
                continue
            body = _opt_stmts(s["body"], {}, inline_fns)
            out.append({**s, "cond": cond, "body": body})
            continue

        # Optimize expressions inside all other statements
        s2 = dict(s)
        for k, v in s.items():
            if isinstance(v, dict) and "node" in v:
                s2[k] = _opt_expr(v, env, inline_fns)
            elif isinstance(v, list) and k not in ("tags",):
                s2[k] = [_opt_expr(it, env, inline_fns) if isinstance(it, dict) and "node" in it else it for it in v]
        # Calls or syscalls that write to memory/vars conservatively stay safe (scalars aren't aliased)
        if kind in ("SliceVarStore", "ArgvStore", "TableStore", "BufStore", "ResultStore"):
            if "name" in s:
                env.pop(s["name"], None)
        out.append(s2)

        # DCE: unreachable statements after terminator
        if kind in ("ReturnStmt", "SysExit", "BreakStmt", "ContinueStmt"):
            break
    return out


def _contains_loop(stmts: list[dict[str, Any]]) -> bool:
    for s in stmts:
        if s["node"] == "LoopStmt":
            return True
        if s["node"] == "IfStmt":
            if _contains_loop(s["then_body"]) or _contains_loop(s["else_body"]):
                return True
    return False


def _tco_transform_fn(fn: dict[str, Any]) -> dict[str, Any]:
    """Tail Call Optimization for scalar i64 functions (direct TCO and additive accumulator TCO)."""
    if fn.get("node") != "FnDef":
        return fn
    if fn.get("return_type") != "i64":
        return fn
    params = fn.get("params", [])
    if not params or any(p.get("type") != "i64" for p in params):
        return fn
    body = fn["body"]
    if _contains_loop(body):
        return fn

    fn_name = fn["name"]
    param_names = [p["name"] for p in params]
    has_direct = False
    has_additive = False

    def _scan(stmts: list[dict[str, Any]]) -> None:
        nonlocal has_direct, has_additive
        for s in stmts:
            if s["node"] == "IfStmt":
                _scan(s["then_body"])
                _scan(s["else_body"])
            elif s["node"] == "ReturnStmt":
                v = s["value"]
                if v["node"] == "CallExpr" and v["callee"] == fn_name and len(v["args"]) == len(params):
                    has_direct = True
                elif (
                    v["node"] == "BinOp"
                    and v["op"] == "+"
                    and v.get("type") == "i64"
                    and v["right"]["node"] == "CallExpr"
                    and v["right"]["callee"] == fn_name
                    and len(v["right"]["args"]) == len(params)
                ):
                    has_additive = True

    _scan(body)
    if not has_direct and not has_additive:
        return fn

    sp = copy_span(fn["span"])
    acc_name = "__tco_acc"

    def _emit_param_updates(args: list[dict[str, Any]], rspan: dict[str, Any]) -> list[dict[str, Any]]:
        updates: list[dict[str, Any]] = []
        if len(args) == 1:
            updates.append(
                {
                    "node": "VarStore",
                    "layer": "core2",
                    "name": param_names[0],
                    "type": "i64",
                    "value": args[0],
                    "span": copy_span(rspan),
                    "tags": ["@no_alloc"],
                }
            )
        else:
            for idx, arg in enumerate(args):
                updates.append(
                    {
                        "node": "VarStore",
                        "layer": "core2",
                        "name": f"__tco_arg_{idx}",
                        "type": "i64",
                        "value": arg,
                        "span": copy_span(rspan),
                        "tags": ["@no_alloc"],
                    }
                )
            for idx, pname in enumerate(param_names):
                updates.append(
                    {
                        "node": "VarStore",
                        "layer": "core2",
                        "name": pname,
                        "type": "i64",
                        "value": {
                            "node": "VarLoad",
                            "layer": "core2",
                            "name": f"__tco_arg_{idx}",
                            "type": "i64",
                            "span": copy_span(rspan),
                            "tags": [],
                        },
                        "span": copy_span(rspan),
                        "tags": ["@no_alloc"],
                    }
                )
        updates.append({"node": "ContinueStmt", "layer": "core2", "span": copy_span(rspan), "tags": ["@no_alloc"]})
        return updates

    def _rewrite(stmts: list[dict[str, Any]]) -> list[dict[str, Any]]:
        res: list[dict[str, Any]] = []
        for s in stmts:
            if s["node"] == "IfStmt":
                res.append({**s, "then_body": _rewrite(s["then_body"]), "else_body": _rewrite(s["else_body"])})
            elif s["node"] == "ReturnStmt":
                v = s["value"]
                rspan = s["span"]
                if v["node"] == "CallExpr" and v["callee"] == fn_name and len(v["args"]) == len(params):
                    res.extend(_emit_param_updates(v["args"], rspan))
                elif (
                    has_additive
                    and v["node"] == "BinOp"
                    and v["op"] == "+"
                    and v.get("type") == "i64"
                    and v["right"]["node"] == "CallExpr"
                    and v["right"]["callee"] == fn_name
                    and len(v["right"]["args"]) == len(params)
                ):
                    res.append(
                        {
                            "node": "VarStore",
                            "layer": "core2",
                            "name": acc_name,
                            "type": "i64",
                            "value": {
                                "node": "BinOp",
                                "layer": "core2",
                                "op": "+",
                                "type": "i64",
                                "left": v["left"],
                                "right": {
                                    "node": "VarLoad",
                                    "layer": "core2",
                                    "name": acc_name,
                                    "type": "i64",
                                    "span": copy_span(rspan),
                                    "tags": [],
                                },
                                "span": copy_span(rspan),
                                "tags": [],
                            },
                            "span": copy_span(rspan),
                            "tags": ["@no_alloc"],
                        }
                    )
                    res.extend(_emit_param_updates(v["right"]["args"], rspan))
                elif has_additive:
                    res.append(
                        {
                            **s,
                            "value": {
                                "node": "BinOp",
                                "layer": "core2",
                                "op": "+",
                                "type": "i64",
                                "left": {
                                    "node": "VarLoad",
                                    "layer": "core2",
                                    "name": acc_name,
                                    "type": "i64",
                                    "span": copy_span(rspan),
                                    "tags": [],
                                },
                                "right": v,
                                "span": copy_span(rspan),
                                "tags": [],
                            },
                        }
                    )
                else:
                    res.append(s)
            else:
                res.append(s)
        return res

    new_body: list[dict[str, Any]] = []
    if has_additive:
        new_body.append(
            {
                "node": "VarStore",
                "layer": "core2",
                "name": acc_name,
                "type": "i64",
                "value": _int_const(0, sp),
                "span": copy_span(sp),
                "tags": ["@no_alloc"],
            }
        )
    new_body.append(
        {
            "node": "LoopStmt",
            "layer": "core2",
            "cond": _int_const(1, sp),
            "body": _rewrite(body),
            "span": copy_span(sp),
            "tags": ["@no_alloc"],
        }
    )
    return {**fn, "body": new_body}


def _inst_reads_writes(inst: dict[str, Any]) -> tuple[set[str], set[str]]:
    """Conservative read/write register sets for a single Core 1 instruction."""
    kind = inst["node"]
    reads: set[str] = set()
    writes: set[str] = set()
    if kind == "Label":
        return reads, writes
    if kind in ("MovImm", "MovSym"):
        writes.add(inst["dst"])
    elif kind == "MovReg":
        reads.add(inst["src"])
        writes.add(inst["dst"])
    elif kind in ("AddReg", "SubReg", "MulReg", "AndReg", "OrReg", "XorReg"):
        reads.add(inst["dst"])
        reads.add(inst["src"])
        writes.add(inst["dst"])
    elif kind in ("NegReg", "ShlImm", "SarImm", "AddImm", "SubImm", "AndImm", "OrImm", "XorImm"):
        reads.add(inst["dst"])
        writes.add(inst["dst"])
    elif kind in ("ShlCl", "SarCl"):
        reads.add(inst["dst"])
        reads.add("rcx")
        writes.add(inst["dst"])
    elif kind == "CmpImm":
        reads.add(inst["dst"])
    elif kind == "CmpReg":
        reads.add(inst["left"])
        reads.add(inst["right"])
    elif kind == "Lea2xImm":
        reads.add(inst["src"])
        writes.add(inst["dst"])
    elif kind == "LoadMem64" or kind == "LoadMemByte":
        reads.add(inst["addr"])
        writes.add(inst["dst"])
    elif kind == "LoadMem64Idx":
        reads.add(inst["base"])
        reads.add(inst["index"])
        writes.add(inst["dst"])
    elif kind == "StoreMem64" or kind == "StoreByte":
        reads.add(inst["addr"])
        reads.add(inst["src"])
    elif kind == "StoreMem64Idx" or kind == "AddMem64Idx":
        reads.add(inst["base"])
        reads.add(inst["index"])
        reads.add(inst["src"])
    elif kind == "LoadFrame64":
        writes.add(inst["dst"])
    elif kind == "StoreFrame64":
        reads.add(inst["src"])
    elif kind == "PushReg":
        reads.add(inst["reg"])
    elif kind == "PopReg":
        writes.add(inst["reg"])
    elif kind == "Avx2AxpyI64":
        return {"r8", "r9", "r10", "r11"}, {"rax", "r8", "r9", "r10", "r11"}
    elif kind == "Call":
        # System V AMD64 ABI: caller-saved regs written; rax/r10/r11 are NOT argument inputs.
        return {"rdi", "rsi", "rdx", "rcx", "r8", "r9", "rsp"}, {
            "rax", "rcx", "rdx", "rsi", "rdi", "r8", "r9", "r10", "r11",
        }
    else:
        # Unknown/control/syscall — mark all GPRs as read & written conservatively
        all_gprs = {"rax", "rbx", "rcx", "rdx", "rsi", "rdi", "rbp", "rsp", "r8", "r9", "r10", "r11", "r12", "r13", "r14", "r15"}
        return all_gprs, all_gprs
    return reads, writes


def _is_reg_dead_after(insns: list[dict[str, Any]], start: int, reg: str) -> bool:
    """Return True if `reg` is guaranteed overwritten before any read along all forward paths (bounded)."""
    label_map: dict[str, int] = {}
    for idx, inst in enumerate(insns):
        if inst["node"] == "Label":
            label_map[inst["name"]] = idx

    stack: list[int] = [start]
    visited: set[int] = set()
    budget = 256
    while stack:
        pos = stack.pop()
        while pos < len(insns):
            if pos in visited:
                break
            visited.add(pos)
            budget -= 1
            if budget <= 0:
                return False
            inst = insns[pos]
            kind = inst["node"]
            if kind == "Label":
                pos += 1
                continue
            if kind == "Jmp":
                tgt = label_map.get(inst.get("target", ""))
                if tgt is None:
                    return False
                if tgt not in visited:
                    stack.append(tgt)
                break
            if kind == "Jcc":
                tgt = label_map.get(inst.get("target", ""))
                if tgt is None:
                    return False
                if tgt not in visited:
                    stack.append(tgt)
                pos += 1
                continue
            if kind in ("CallReg", "CallIndirectSym", "Syscall"):
                return False
            if kind == "Ret":
                if reg in ("r8", "r9", "r10", "r11", "rcx", "rdx", "rsi", "rdi"):
                    break
                return False
            if kind == "Call":
                reads, writes = _inst_reads_writes(inst)
                if reg in reads:
                    return False
                if reg in writes:
                    break
                pos += 1
                continue
            reads, writes = _inst_reads_writes(inst)
            if reg in reads:
                return False
            if reg in writes:
                break
            pos += 1
        else:
            return False
    return True


_SAFE_SIB_SKIP = frozenset(
    {"MovImm", "MovSym", "MovReg", "AddReg", "SubReg", "MulReg", "AndReg", "OrReg", "XorReg",
     "NegReg", "ShlImm", "SarImm", "AddImm", "SubImm", "AndImm", "OrImm", "XorImm",
     "LoadMem64", "LoadMem64Idx", "LoadMemByte", "LoadFrame64", "Lea2xImm"}
)


def _fold_sib_and_rmw(insns: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Collapse `idx << 3 [+ disp] + base` loads/stores into SIB instructions and `load; add; store` into `add [mem], reg`."""
    # Pass A0: fold immediate `LoadMem64` / `StoreMem64` and `Lea2xImm` FIRST so they don't hide inside deferred store windows.
    def _fold_sib_pass(seq: list[dict[str, Any]], *, allow_deferred_store: bool) -> list[dict[str, Any]]:
        res: list[dict[str, Any]] = []
        i = 0
        n = len(seq)
        while i < n:
            c0 = seq[i]
            if (
                "@raw_asm" not in c0.get("tags", [])
                and c0["node"] == "MovReg"
                and c0["src"] != "rsp"
                and c0["dst"] != c0["src"]
                and i + 3 < n
                and seq[i + 1]["node"] == "ShlImm"
                and seq[i + 1]["dst"] == c0["dst"]
                and seq[i + 1]["imm"] == 3
            ):
                r = c0["dst"]
                idx_r = c0["src"]
                disp = 0
                pos = i + 2
                if pos < n and seq[pos]["node"] == "AddImm" and seq[pos]["dst"] == r:
                    disp = seq[pos]["imm"]
                    pos += 1
                if (
                    pos + 1 < n
                    and seq[pos]["node"] == "AddReg"
                    and seq[pos]["dst"] == r
                    and seq[pos]["src"] != r
                    and seq[pos]["src"] != idx_r
                ):
                    base_r = seq[pos]["src"]
                    nxt = seq[pos + 1]
                    if nxt["node"] == "LoadMem64" and nxt["addr"] == r and (nxt["dst"] == r or _is_reg_dead_after(seq, pos + 2, r)):
                        res.append(
                            {
                                "node": "LoadMem64Idx",
                                "layer": "core1",
                                "dst": nxt["dst"],
                                "base": base_r,
                                "index": idx_r,
                                "disp": disp,
                                "span": copy_span(nxt["span"]),
                                "tags": copy_tags(nxt["tags"]),
                            }
                        )
                        i = pos + 2
                        continue
                    if nxt["node"] == "StoreMem64" and nxt["addr"] == r and nxt["src"] != r and _is_reg_dead_after(seq, pos + 2, r):
                        res.append(
                            {
                                "node": "StoreMem64Idx",
                                "layer": "core1",
                                "base": base_r,
                                "index": idx_r,
                                "src": nxt["src"],
                                "disp": disp,
                                "span": copy_span(nxt["span"]),
                                "tags": copy_tags(nxt["tags"]),
                            }
                        )
                        i = pos + 2
                        continue
                    if allow_deferred_store and r in ("r8", "r9", "r10", "r11"):
                        ok = True
                        store_k = -1
                        for k in range(pos + 1, min(n, pos + 14)):
                            ik = seq[k]
                            if "@raw_asm" in ik.get("tags", []):
                                ok = False
                                break
                            if ik["node"] == "StoreMem64" and ik["addr"] == r and ik["src"] != r:
                                if _is_reg_dead_after(seq, k + 1, r):
                                    store_k = k
                                break
                            if ik["node"] not in _SAFE_SIB_SKIP:
                                ok = False
                                break
                            rds, wrs = _inst_reads_writes(ik)
                            if r in rds or r in wrs or base_r in wrs or idx_r in wrs:
                                ok = False
                                break
                        if ok and store_k != -1:
                            res.extend(seq[pos + 1 : store_k])
                            sk = seq[store_k]
                            res.append(
                                {
                                    "node": "StoreMem64Idx",
                                    "layer": "core1",
                                    "base": base_r,
                                    "index": idx_r,
                                    "src": sk["src"],
                                    "disp": disp,
                                    "span": copy_span(sk["span"]),
                                    "tags": copy_tags(sk["tags"]),
                                }
                            )
                            i = store_k + 1
                            continue
            if (
                "@raw_asm" not in c0.get("tags", [])
                and c0["node"] == "ShlImm"
                and c0["imm"] == 3
                and c0["dst"] != "rsp"
                and i + 2 < n
            ):
                r = c0["dst"]
                disp = 0
                pos = i + 1
                if pos < n and seq[pos]["node"] == "AddImm" and seq[pos]["dst"] == r:
                    disp = seq[pos]["imm"]
                    pos += 1
                if (
                    pos + 1 < n
                    and seq[pos]["node"] == "AddReg"
                    and seq[pos]["dst"] == r
                    and seq[pos]["src"] != r
                    and seq[pos + 1]["node"] == "LoadMem64"
                    and seq[pos + 1]["addr"] == r
                    and (seq[pos + 1]["dst"] == r or _is_reg_dead_after(seq, pos + 2, r))
                ):
                    nxt = seq[pos + 1]
                    res.append(
                        {
                            "node": "LoadMem64Idx",
                            "layer": "core1",
                            "dst": nxt["dst"],
                            "base": seq[pos]["src"],
                            "index": r,
                            "disp": disp,
                            "span": copy_span(nxt["span"]),
                            "tags": copy_tags(nxt["tags"]),
                        }
                    )
                    i = pos + 2
                    continue
            if (
                not allow_deferred_store
                and "@raw_asm" not in c0.get("tags", [])
                and c0["node"] == "MovReg"
                and c0["src"] != "rsp"
                and i + 2 < n
                and seq[i + 1]["node"] == "ShlImm"
                and seq[i + 1]["dst"] == c0["dst"]
                and seq[i + 1]["imm"] == 1
                and seq[i + 2]["node"] == "AddImm"
                and seq[i + 2]["dst"] == c0["dst"]
            ):
                res.append(
                    {
                        "node": "Lea2xImm",
                        "layer": "core1",
                        "dst": c0["dst"],
                        "src": c0["src"],
                        "disp": seq[i + 2]["imm"],
                        "span": copy_span(seq[i + 2]["span"]),
                        "tags": copy_tags(seq[i + 2]["tags"]),
                    }
                )
                i += 3
                continue
            res.append(c0)
            i += 1
        return res

    out = _fold_sib_pass(insns, allow_deferred_store=False)
    out = _fold_sib_pass(out, allow_deferred_store=True)

    # Pass B: fold `MovReg r, src; StoreMem64Idx`, `LoadMem64Idx; AddReg; StoreMem64Idx -> AddMem64Idx`,
    # `MovReg r, src; LoadMem64Idx (index==r)`, and `MovReg tmp, src; MovReg dst, tmp` (dead tmp).
    out2: list[dict[str, Any]] = []
    j = 0
    m = len(out)
    while j < m:
        a = out[j]
        if (
            "@raw_asm" not in a.get("tags", [])
            and a["node"] == "MovReg"
            and a["dst"] in ("rax", "r8", "r9", "r10", "r11")
            and j + 1 < m
            and out[j + 1]["node"] == "MovReg"
            and out[j + 1]["src"] == a["dst"]
            and out[j + 1]["dst"] != a["dst"]
            and _is_reg_dead_after(out, j + 2, a["dst"])
        ):
            if out[j + 1]["dst"] != a["src"]:
                out2.append({"node": "MovReg", "layer": "core1", "dst": out[j + 1]["dst"], "src": a["src"], "span": copy_span(out[j + 1]["span"]), "tags": copy_tags(out[j + 1]["tags"])})
            j += 2
            continue
        if (
            "@raw_asm" not in a.get("tags", [])
            and a["node"] == "MovReg"
            and j + 1 < m
            and out[j + 1]["node"] == "StoreMem64Idx"
            and out[j + 1]["src"] == a["dst"]
            and a["src"] != a["dst"]
            and _is_reg_dead_after(out, j + 2, a["dst"])
        ):
            out2.append({**out[j + 1], "src": a["src"]})
            j += 2
            continue
        if (
            "@raw_asm" not in a.get("tags", [])
            and a["node"] == "LoadMem64Idx"
            and j + 2 < m
            and out[j + 1]["node"] == "AddReg"
            and out[j + 1]["dst"] == a["dst"]
            and out[j + 1]["src"] != a["dst"]
            and out[j + 2]["node"] == "StoreMem64Idx"
            and out[j + 2]["base"] == a["base"]
            and out[j + 2]["index"] == a["index"]
            and out[j + 2].get("disp", 0) == a.get("disp", 0)
            and out[j + 2]["src"] == a["dst"]
            and _is_reg_dead_after(out, j + 3, a["dst"])
        ):
            out2.append(
                {
                    "node": "AddMem64Idx",
                    "layer": "core1",
                    "base": a["base"],
                    "index": a["index"],
                    "src": out[j + 1]["src"],
                    "disp": a.get("disp", 0),
                    "span": copy_span(out[j + 2]["span"]),
                    "tags": copy_tags(out[j + 2]["tags"]),
                }
            )
            j += 3
            continue
        if (
            "@raw_asm" not in a.get("tags", [])
            and a["node"] == "MovReg"
            and a["dst"] in ("r8", "r9", "r10", "r11")
            and j + 1 < m
            and out[j + 1]["node"] == "LoadMem64Idx"
            and out[j + 1]["index"] == a["dst"]
            and out[j + 1]["base"] != a["dst"]
            and a["src"] != "rsp"
            and (out[j + 1]["dst"] == a["dst"] or _is_reg_dead_after(out, j + 2, a["dst"]))
        ):
            out2.append({**out[j + 1], "index": a["src"]})
            j += 2
            continue
        out2.append(a)
        j += 1
    return out2


def _inline_binary_self_call_in_tco(fn: dict[str, Any], orig_fn: dict[str, Any]) -> dict[str, Any]:
    """Guarded 2-level self-inlining for simple pure single-param binary recurrences (GCC -O2 parity)."""
    params = orig_fn.get("params", [])
    if len(params) != 1 or params[0].get("type") != "i64" or orig_fn.get("return_type") != "i64":
        return fn
    pname = params[0]["name"]
    fn_name = orig_fn["name"]
    obody = orig_fn.get("body", [])
    if len(obody) != 2:
        return fn
    g, ret_s = obody
    if g["node"] != "IfStmt" or g.get("else_body") or len(g["then_body"]) != 1:
        return fn
    if g["cond"]["node"] != "CmpOp" or g["cond"]["op"] != "<=":
        return fn
    if g["cond"]["left"].get("node") != "VarLoad" or g["cond"]["left"]["name"] != pname:
        return fn
    if g["cond"]["right"].get("node") != "IntConst":
        return fn
    if g["then_body"][0]["node"] != "ReturnStmt" or ret_s["node"] != "ReturnStmt":
        return fn
    k_base = int(g["cond"]["right"]["value"])
    base_ret = g["then_body"][0]["value"]
    if not _is_inline_scalar_expr(base_ret, {pname}):
        return fn
    rv = ret_s["value"]
    if rv["node"] != "BinOp" or rv["op"] != "+":
        return fn
    lc, rc = rv["left"], rv["right"]
    if not (lc["node"] == "CallExpr" and lc["callee"] == fn_name and len(lc["args"]) == 1):
        return fn
    if not (rc["node"] == "CallExpr" and rc["callee"] == fn_name and len(rc["args"]) == 1):
        return fn
    la, ra = lc["args"][0], rc["args"][0]
    if la["node"] != "BinOp" or la["op"] != "-" or la["left"].get("node") != "VarLoad" or la["left"]["name"] != pname or la["right"].get("node") != "IntConst":
        return fn
    if ra["node"] != "BinOp" or ra["op"] != "-" or ra["left"].get("node") != "VarLoad" or ra["left"]["name"] != pname or ra["right"].get("node") != "IntConst":
        return fn
    d1, d2 = int(la["right"]["value"]), int(ra["right"]["value"])
    if d1 <= 0 or d2 <= 0 or d1 > 16 or d2 > 16:
        return fn

    def _mk_var(name: str, sp: dict[str, Any]) -> dict[str, Any]:
        return {"node": "VarLoad", "layer": "core2", "name": name, "type": "i64", "span": copy_span(sp), "tags": []}

    def _mk_int(val: int, sp: dict[str, Any]) -> dict[str, Any]:
        return {"node": "IntConst", "layer": "core2", "value": val, "type": "i64", "span": copy_span(sp), "tags": []}

    def _mk_sub(name: str, d: int, sp: dict[str, Any]) -> dict[str, Any]:
        return {"node": "BinOp", "layer": "core2", "op": "-", "type": "i64", "left": _mk_var(name, sp), "right": _mk_int(d, sp), "span": copy_span(sp), "tags": []}

    def _mk_call(arg: dict[str, Any], sp: dict[str, Any]) -> dict[str, Any]:
        return {"node": "CallExpr", "layer": "core2", "callee": fn_name, "type": "i64", "args": [arg], "span": copy_span(sp), "tags": []}

    def _mk_add_acc(val_expr: dict[str, Any], sp: dict[str, Any]) -> dict[str, Any]:
        return {
            "node": "VarStore",
            "layer": "core2",
            "name": "__tco_acc",
            "type": "i64",
            "value": {"node": "BinOp", "layer": "core2", "op": "+", "type": "i64", "left": _mk_var("__tco_acc", sp), "right": val_expr, "span": copy_span(sp), "tags": []},
            "span": copy_span(sp),
            "tags": ["@no_alloc"],
        }

    def _eval_pure_i64(expr: dict[str, Any], val: int) -> int | None:
        ek = expr["node"]
        if ek == "IntConst":
            return int(expr["value"])
        if ek == "VarLoad":
            return val if expr["name"] == pname else None
        if ek == "BinOp":
            lv = _eval_pure_i64(expr["left"], val)
            rv2 = _eval_pure_i64(expr["right"], val)
            if lv is None or rv2 is None:
                return None
            op = expr["op"]
            if op == "+":
                return lv + rv2
            if op == "-":
                return lv - rv2
            if op == "*":
                return lv * rv2
        return None

    # Precompute exact base-case values up to k_base + 3 so leaves short-circuit without pushing callee-saved regs.
    extra_vals: dict[int, int] = {}
    if 0 <= k_base <= 60:
        for kk in range(k_base + 1, k_base + 4):
            vals_part: list[int] = []
            ok_kk = True
            for step in (d1, d2):
                pk = kk - step
                if pk <= k_base:
                    pv = _eval_pure_i64(base_ret, pk)
                else:
                    pv = extra_vals.get(pk)
                if pv is None or not (-(1 << 62) <= pv <= (1 << 62)):
                    ok_kk = False
                    break
                vals_part.append(pv)
            if not ok_kk:
                break
            tot = vals_part[0] + vals_part[1]
            if not (-(1 << 62) <= tot <= (1 << 62)):
                break
            extra_vals[kk] = tot
    max_fast_k = max(extra_vals.keys(), default=k_base)

    def _mk_base_stmt(arg_var: str, sp: dict[str, Any], *, is_return: bool) -> dict[str, Any]:
        def _leaf(v_expr: dict[str, Any]) -> list[dict[str, Any]]:
            if is_return:
                return [{"node": "ReturnStmt", "layer": "core2", "value": v_expr, "span": copy_span(sp), "tags": []}]
            return [_mk_add_acc(v_expr, sp)]

        else_body = _leaf(_subst_expr(base_ret, {pname: _mk_var(arg_var, sp)}))
        if extra_vals:
            # Build nested checks from largest k down: if arg <= k_base: base else if arg == k1: v1 ...
            chain: list[dict[str, Any]] = _leaf(_mk_int(extra_vals[max_fast_k], sp))
            for kk in range(max_fast_k - 1, k_base, -1):
                chain = [
                    {
                        "node": "IfStmt",
                        "layer": "core2",
                        "cond": {"node": "CmpOp", "layer": "core2", "op": "==", "type": "bool", "left": _mk_var(arg_var, sp), "right": _mk_int(kk, sp), "span": copy_span(sp), "tags": []},
                        "then_body": _leaf(_mk_int(extra_vals[kk], sp)),
                        "else_body": chain,
                        "span": copy_span(sp),
                        "tags": ["@no_alloc"],
                    }
                ]
            return {
                "node": "IfStmt",
                "layer": "core2",
                "cond": {"node": "CmpOp", "layer": "core2", "op": "<=", "type": "bool", "left": _mk_var(arg_var, sp), "right": _mk_int(k_base, sp), "span": copy_span(sp), "tags": []},
                "then_body": else_body,
                "else_body": chain,
                "span": copy_span(sp),
                "tags": ["@no_alloc"],
            }
        return else_body[0]

    def _expand_acc(arg_var: str, depth: int, sp: dict[str, Any]) -> list[dict[str, Any]]:
        if depth <= 0:
            return [_mk_add_acc(_mk_call(_mk_var(arg_var, sp), sp), sp)]
        # Reuse a single sequential temp per depth so peak live vars stay <= 5 (zero stack spills!)
        t_sub = f"__inl_t_{depth}"
        return [
            {
                "node": "IfStmt",
                "layer": "core2",
                "cond": {"node": "CmpOp", "layer": "core2", "op": "<=", "type": "bool", "left": _mk_var(arg_var, sp), "right": _mk_int(max_fast_k, sp), "span": copy_span(sp), "tags": []},
                "then_body": [_mk_base_stmt(arg_var, sp, is_return=False)],
                "else_body": [
                    {"node": "VarStore", "layer": "core2", "name": t_sub, "type": "i64", "value": _mk_sub(arg_var, d1, sp), "span": copy_span(sp), "tags": ["@no_alloc"]},
                    *_expand_acc(t_sub, depth - 1, sp),
                    {"node": "VarStore", "layer": "core2", "name": t_sub, "type": "i64", "value": _mk_sub(arg_var, d2, sp), "span": copy_span(sp), "tags": ["@no_alloc"]},
                    *_expand_acc(t_sub, depth - 1, sp),
                ],
                "span": copy_span(sp),
                "tags": ["@no_alloc"],
            }
        ]

    # Rewrite `__tco_acc = f(p - d1) + __tco_acc` inside the TCO loop body (2 levels of general inlining)
    changed = False

    def _rewrite_loop(stmts: list[dict[str, Any]]) -> list[dict[str, Any]]:
        nonlocal changed
        out_s: list[dict[str, Any]] = []
        for s in stmts:
            if s["node"] == "LoopStmt":
                out_s.append({**s, "body": _rewrite_loop(s["body"])})
            elif s["node"] == "IfStmt":
                out_s.append({**s, "then_body": _rewrite_loop(s["then_body"]), "else_body": _rewrite_loop(s["else_body"])})
            elif (
                s["node"] == "VarStore"
                and s["name"] == "__tco_acc"
                and s["value"]["node"] == "BinOp"
                and s["value"]["op"] == "+"
                and s["value"]["left"]["node"] == "CallExpr"
                and s["value"]["left"]["callee"] == fn_name
                and s["value"]["right"].get("node") == "VarLoad"
                and s["value"]["right"]["name"] == "__tco_acc"
            ):
                sp = s["span"]
                t0 = "__inl_arg_0"
                changed = True
                out_s.append({"node": "VarStore", "layer": "core2", "name": t0, "type": "i64", "value": s["value"]["left"]["args"][0], "span": copy_span(sp), "tags": ["@no_alloc"]})
                out_s.extend(_expand_acc(t0, 2, sp))
            else:
                out_s.append(s)
        return out_s

    new_body = _rewrite_loop(fn["body"])
    return {**fn, "body": new_body} if changed else fn


def optimize_core2(ir: dict[str, Any]) -> dict[str, Any]:
    """Run Core 2 -> Core 2 optimization passes and validate resulting Core 2 IR."""
    validate_ir(ir, "core2")
    out = copy.deepcopy(ir)
    inline_fns = _build_inline_candidates(out.get("functions", []))
    out["body"] = _opt_stmts(out["body"], inline_fns=inline_fns)
    opt_fns: list[dict[str, Any]] = []
    for fn in out.get("functions", []):
        if fn.get("node") == "FnDef":
            # Exclude self from inline_fns to prevent any accidental self-inlining
            fn_inline = {k: v for k, v in inline_fns.items() if k != fn["name"]}
            fn = {**fn, "body": _opt_stmts(fn["body"], inline_fns=fn_inline)}
            orig_fn = copy.deepcopy(fn)
            fn = _tco_transform_fn(fn)
            fn = _inline_binary_self_call_in_tco(fn, orig_fn)
            opt_fns.append(fn)
        else:
            opt_fns.append(fn)
    out["functions"] = opt_fns
    validate_ir(out, "core2")
    return out


def optimize_core1(ir: dict[str, Any]) -> dict[str, Any]:
    """Run Core 1 -> Core 1 peephole optimization passes and validate resulting Core 1 IR."""
    validate_ir(ir, "core1")
    insns = ir["instructions"]
    out_insns: list[dict[str, Any]] = []
    i = 0
    n = len(insns)
    while i < n:
        cur = insns[i]
        kind = cur["node"]

        # Never apply compiler-scratch peepholes to user-authored `core1 fn` assembly
        if "@raw_asm" in cur.get("tags", []):
            out_insns.append(cur)
            i += 1
            continue

        # 1. Eliminate self-move: mov r, r
        if kind == "MovReg" and cur["dst"] == cur["src"]:
            i += 1
            continue

        # 2. push r1; pop r2 -> mov r2, r1 (or drop if r1 == r2)
        if kind == "PushReg" and i + 1 < n and insns[i + 1]["node"] == "PopReg":
            nxt = insns[i + 1]
            if cur["reg"] != nxt["reg"]:
                out_insns.append(
                    {
                        "node": "MovReg",
                        "layer": "core1",
                        "dst": nxt["reg"],
                        "src": cur["reg"],
                        "span": copy_span(cur["span"]),
                        "tags": copy_tags(cur["tags"]),
                    }
                )
            i += 2
            continue

        # 3. jmp L immediately followed by L: (or unreachable duplicate jmp) -> drop redundant jump
        if kind == "Jmp" and i + 1 < n and insns[i + 1]["node"] == "Label" and insns[i + 1]["name"] == cur.get("target"):
            i += 1
            continue
        if kind == "Jmp" and i + 1 < n and insns[i + 1]["node"] == "Jmp":
            out_insns.append(cur)
            i += 2
            continue

        # 3b. Constant always-true loop header: mov r8, 1; mov r9, 0; cmp r8, r9; je L -> drop!
        if (
            kind == "MovImm"
            and cur["dst"] == "r8"
            and cur["value"] != 0
            and i + 3 < n
            and insns[i + 1]["node"] == "MovImm"
            and insns[i + 1]["dst"] == "r9"
            and insns[i + 1]["value"] == 0
            and insns[i + 2]["node"] == "CmpReg"
            and insns[i + 2]["left"] == "r8"
            and insns[i + 2]["right"] == "r9"
            and insns[i + 3]["node"] == "Jcc"
            and insns[i + 3].get("cond") == "je"
        ):
            i += 4
            continue

        # 3c. mov r8, X; mov r9, Y; add r8, r9; mov X/Y, r8 -> add X, Y (or add Y, X) (4 insns -> 1!)
        if (
            kind == "MovReg"
            and cur["dst"] == "r8"
            and cur["src"] not in ("r8", "r9")
            and i + 3 < n
            and insns[i + 1]["node"] == "MovReg"
            and insns[i + 1]["dst"] == "r9"
            and insns[i + 1]["src"] not in ("r8", "r9")
            and insns[i + 2]["node"] == "AddReg"
            and insns[i + 2]["dst"] == "r8"
            and insns[i + 2]["src"] == "r9"
            and insns[i + 3]["node"] == "MovReg"
            and insns[i + 3]["src"] == "r8"
            and insns[i + 3]["dst"] in (cur["src"], insns[i + 1]["src"])
        ):
            dst_r = insns[i + 3]["dst"]
            other_r = insns[i + 1]["src"] if dst_r == cur["src"] else cur["src"]
            out_insns.append(
                {
                    "node": "AddReg",
                    "layer": "core1",
                    "dst": dst_r,
                    "src": other_r,
                    "span": copy_span(insns[i + 2]["span"]),
                    "tags": copy_tags(insns[i + 2]["tags"]),
                }
            )
            i += 4
            continue

        # 3c2. mov r8, a; mov r9, b; cmp r8, r9; jcc L -> cmp a, b; jcc L (4 insns -> 2!)
        if (
            kind == "MovReg"
            and cur["dst"] == "r8"
            and cur["src"] not in ("r8", "r9")
            and i + 3 < n
            and insns[i + 1]["node"] == "MovReg"
            and insns[i + 1]["dst"] == "r9"
            and insns[i + 1]["src"] not in ("r8", "r9")
            and insns[i + 2]["node"] == "CmpReg"
            and insns[i + 2]["left"] == "r8"
            and insns[i + 2]["right"] == "r9"
            and insns[i + 3]["node"] == "Jcc"
        ):
            out_insns.append(
                {
                    "node": "CmpReg",
                    "layer": "core1",
                    "left": cur["src"],
                    "right": insns[i + 1]["src"],
                    "span": copy_span(insns[i + 2]["span"]),
                    "tags": copy_tags(insns[i + 2]["tags"]),
                }
            )
            out_insns.append(insns[i + 3])
            i += 4
            continue

        # 3d. mov r8..r11, X; op dst, r8..r11 -> op dst, X (when r8..r11 dead after)
        if (
            kind == "MovReg"
            and cur["dst"] in ("r8", "r9", "r10", "r11")
            and i + 1 < n
            and insns[i + 1]["node"] in ("AddReg", "SubReg", "MulReg", "AndReg", "OrReg", "XorReg")
            and insns[i + 1]["src"] == cur["dst"]
            and insns[i + 1]["dst"] != cur["dst"]
            and _is_reg_dead_after(insns, i + 2, cur["dst"])
        ):
            nxt = insns[i + 1]
            out_insns.append({**nxt, "src": cur["src"]})
            i += 2
            continue

        # 3e. mov r8, reg; mov r9, imm32; cmp r8, r9 -> cmp reg, imm32 (3 insns -> 1!)
        if (
            kind == "MovReg"
            and cur["dst"] == "r8"
            and i + 2 < n
            and insns[i + 1]["node"] == "MovImm"
            and insns[i + 1]["dst"] == "r9"
            and -(1 << 31) <= insns[i + 1]["value"] < (1 << 31)
            and insns[i + 2]["node"] == "CmpReg"
            and insns[i + 2]["left"] == "r8"
            and insns[i + 2]["right"] == "r9"
        ):
            out_insns.append(
                {
                    "node": "CmpImm",
                    "layer": "core1",
                    "dst": cur["src"],
                    "imm": insns[i + 1]["value"],
                    "span": copy_span(insns[i + 2]["span"]),
                    "tags": copy_tags(insns[i + 2]["tags"]),
                }
            )
            i += 3
            continue

        # 3f. mov r, k; push rcx; mov rcx, r; shl/sar dst, cl; pop rcx -> shl/sar dst, k (5 -> 1!)
        if (
            kind == "MovImm"
            and cur["dst"] in ("r8", "r9", "r10", "r11")
            and 0 <= cur["value"] <= 63
            and i + 4 < n
            and insns[i + 1]["node"] == "PushReg"
            and insns[i + 1]["reg"] == "rcx"
            and insns[i + 2]["node"] == "MovReg"
            and insns[i + 2]["dst"] == "rcx"
            and insns[i + 2]["src"] == cur["dst"]
            and insns[i + 3]["node"] in ("ShlCl", "SarCl")
            and insns[i + 3]["dst"] != "rcx"
            and insns[i + 3]["dst"] != cur["dst"]
            and insns[i + 4]["node"] == "PopReg"
            and insns[i + 4]["reg"] == "rcx"
        ):
            out_insns.append(
                {
                    "node": "ShlImm" if insns[i + 3]["node"] == "ShlCl" else "SarImm",
                    "layer": "core1",
                    "dst": insns[i + 3]["dst"],
                    "imm": cur["value"],
                    "span": copy_span(insns[i + 3]["span"]),
                    "tags": copy_tags(insns[i + 3]["tags"]),
                }
            )
            i += 5
            continue

        # 4. mov r8/r9, imm32; add/sub/and/or/xor dst, r8/r9 -> imm form
        if (
            kind == "MovImm"
            and cur["dst"] in ("r8", "r9")
            and -(1 << 31) <= cur["value"] < (1 << 31)
            and i + 1 < n
            and insns[i + 1]["node"] in ("AddReg", "SubReg", "AndReg", "OrReg", "XorReg")
            and insns[i + 1]["src"] == cur["dst"]
            and insns[i + 1]["dst"] != cur["dst"]
            and _is_reg_dead_after(insns, i + 2, cur["dst"])
        ):
            nxt = insns[i + 1]
            imm_node = {
                "AddReg": "AddImm",
                "SubReg": "SubImm",
                "AndReg": "AndImm",
                "OrReg": "OrImm",
                "XorReg": "XorImm",
            }[nxt["node"]]
            out_insns.append(
                {
                    "node": imm_node,
                    "layer": "core1",
                    "dst": nxt["dst"],
                    "imm": cur["value"],
                    "span": copy_span(nxt["span"]),
                    "tags": copy_tags(nxt["tags"]),
                }
            )
            i += 2
            continue

        out_insns.append(cur)
        i += 1

    # Second peephole sweep: fold `mov tmp, r; add/sub tmp, imm; mov dst, tmp` -> `mov dst, r; add/sub dst, imm`
    # (and `dst == r` -> single in-place `add/sub r, imm`!)
    folded: list[dict[str, Any]] = []
    j = 0
    m = len(out_insns)
    while j < m:
        c0 = out_insns[j]
        if (
            c0["node"] == "MovReg"
            and c0["dst"] in ("rax", "r8", "r9")
            and j + 2 < m
            and out_insns[j + 1]["node"] in ("AddImm", "SubImm", "AndImm", "OrImm", "XorImm", "ShlImm", "SarImm")
            and out_insns[j + 1]["dst"] == c0["dst"]
            and out_insns[j + 2]["node"] == "MovReg"
            and out_insns[j + 2]["src"] == c0["dst"]
            and out_insns[j + 2]["dst"] != c0["dst"]
        ):
            c1 = out_insns[j + 1]
            c2 = out_insns[j + 2]
            final_dst = c2["dst"]
            if final_dst != c0["src"]:
                folded.append({**c0, "dst": final_dst})
            folded.append({**c1, "dst": final_dst})
            j += 3
            continue
        folded.append(c0)
        j += 1

    # Third pass: SIB scaled-index loads/stores, `lea [r+r+d]`, RMW `add [mem], reg`, and local CSE
    sib_insns = _cse_core1_local(_fold_sib_and_rmw(folded))

    # Fourth pass: per-function frame-pointer omission & base-case shrink-wrapping
    final_insns = _optimize_core1_functions(sib_insns)
    out = {**ir, "instructions": final_insns}
    validate_ir(out, "core1")
    return out


def _cse_core1_local(insns: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Eliminate redundant `Lea2xImm` and `LoadMem64Idx` within a single basic block."""
    mem_clobbers = frozenset(
        {
            "StoreMem64",
            "StoreMem64Idx",
            "AddMem64Idx",
            "StoreMemByte",
            "StoreFrame64",
            "AtomicAddMem64",
            "AtomicCasMem64",
            "AtomicStoreMem64",
            "Avx2AxpyI64",
        }
    )
    out: list[dict[str, Any]] = []
    lea_cache: dict[tuple[str, int], str] = {}
    load_cache: dict[tuple[str, str, int], str] = {}

    def _invalidate_reg(r: str) -> None:
        for k in [k for k, v in lea_cache.items() if v == r or k[0] == r]:
            del lea_cache[k]
        for k in [k for k, v in load_cache.items() if v == r or k[0] == r or k[1] == r]:
            del load_cache[k]

    for inst in insns:
        kind = inst["node"]
        if "@raw_asm" in inst.get("tags", []) or kind in ("Label", "Jmp", "Jcc", "Call", "CallReg", "CallIndirectSym", "Syscall", "Ret"):
            lea_cache.clear()
            load_cache.clear()
            out.append(inst)
            continue
        if kind == "Lea2xImm":
            key = (inst["src"], inst.get("disp", 0))
            cached = lea_cache.get(key)
            if cached is not None:
                if cached != inst["dst"]:
                    _invalidate_reg(inst["dst"])
                    out.append({"node": "MovReg", "layer": "core1", "dst": inst["dst"], "src": cached, "span": copy_span(inst["span"]), "tags": copy_tags(inst["tags"])})
                continue
            _invalidate_reg(inst["dst"])
            if inst["dst"] != inst["src"]:
                lea_cache[key] = inst["dst"]
            out.append(inst)
            continue
        if kind == "LoadMem64Idx":
            key3 = (inst["base"], inst["index"], inst.get("disp", 0))
            cached = load_cache.get(key3)
            if cached is not None:
                if cached != inst["dst"]:
                    _invalidate_reg(inst["dst"])
                    out.append({"node": "MovReg", "layer": "core1", "dst": inst["dst"], "src": cached, "span": copy_span(inst["span"]), "tags": copy_tags(inst["tags"])})
                continue
            _invalidate_reg(inst["dst"])
            if inst["dst"] != inst["base"] and inst["dst"] != inst["index"]:
                load_cache[key3] = inst["dst"]
            out.append(inst)
            continue
        if kind in mem_clobbers:
            load_cache.clear()
        _, wrs = _inst_reads_writes(inst)
        for wr in wrs:
            _invalidate_reg(wr)
        out.append(inst)
    return out


def _uses_rbp(inst: dict[str, Any]) -> bool:
    if inst["node"] in ("LoadFrame64", "StoreFrame64"):
        return True
    for k in ("dst", "src", "reg", "addr", "left", "right"):
        if inst.get(k) == "rbp":
            return True
    return False


def _optimize_core1_functions(insns: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Omit unused frame pointers (`push rbp; mov rbp, rsp; ...; pop rbp`) and hoist
    zero-push fast-path guards for base-case early returns."""
    out: list[dict[str, Any]] = []
    i = 0
    n = len(insns)
    sw_id = 0
    while i < n:
        cur = insns[i]
        if cur["node"] == "Label" and cur["name"].startswith(".L_fn_") and not cur["name"].endswith("_epilogue"):
            fn_label = cur["name"]
            epilogue_label = f"{fn_label}_epilogue"
            # Collect function body up to `ret` following its epilogue label
            end = i + 1
            found_ret = False
            while end < n:
                if insns[end]["node"] == "Label" and insns[end]["name"].startswith(".L_fn_") and insns[end]["name"] != epilogue_label:
                    break
                if insns[end]["node"] == "Label" and insns[end]["name"].startswith(".L_rt_"):
                    break
                if insns[end]["node"] == "Ret":
                    found_ret = True
                    end += 1
                    break
                end += 1

            fn_slice = insns[i:end]
            if found_ret and len(fn_slice) >= 5:
                # 1) Frame-pointer omission: if rbp is only used in push rbp / mov rbp, rsp / pop rbp
                has_fp_prologue = (
                    fn_slice[1]["node"] == "PushReg"
                    and fn_slice[1]["reg"] == "rbp"
                    and fn_slice[2]["node"] == "MovReg"
                    and fn_slice[2]["dst"] == "rbp"
                    and fn_slice[2]["src"] == "rsp"
                    and fn_slice[-2]["node"] == "PopReg"
                    and fn_slice[-2]["reg"] == "rbp"
                )
                if has_fp_prologue and not any(inst["node"] == "CallIndirect" for inst in fn_slice):
                    inner = fn_slice[3:-2]
                    if not any(_uses_rbp(inst) for inst in inner):
                        fn_slice = [fn_slice[0], *inner, fn_slice[-1]]

                # 2) Base-case shrink-wrapping for additive TCO functions (any count of leading callee-saved pushes):
                p_end = 1
                while p_end < len(fn_slice) and fn_slice[p_end]["node"] == "PushReg" and fn_slice[p_end]["reg"] in ("rbx", "r12", "r13", "r14", "r15"):
                    p_end += 1
                if (
                    p_end >= 3
                    and p_end + 8 < len(fn_slice)
                    and fn_slice[p_end]["node"] == "MovReg"
                    and fn_slice[p_end]["src"] == "rdi"
                    and fn_slice[p_end + 1]["node"] == "MovImm"
                    and fn_slice[p_end + 1]["value"] == 0
                    and fn_slice[p_end + 2]["node"] == "Label"
                    and fn_slice[p_end + 3]["node"] == "CmpImm"
                    and fn_slice[p_end + 3]["dst"] == fn_slice[p_end]["dst"]
                    and fn_slice[p_end + 4]["node"] == "Jcc"
                    and fn_slice[p_end + 5]["node"] == "MovReg"
                    and fn_slice[p_end + 5]["dst"] == "rax"
                    and fn_slice[p_end + 5]["src"] == fn_slice[p_end + 1]["dst"]
                    and fn_slice[p_end + 6]["node"] == "AddReg"
                    and fn_slice[p_end + 6]["dst"] == "rax"
                    and fn_slice[p_end + 6]["src"] == fn_slice[p_end]["dst"]
                    and fn_slice[p_end + 7]["node"] == "Jmp"
                    and fn_slice[p_end + 7]["target"] == epilogue_label
                ):
                    slow_lbl = f".L_sw_slow_{sw_id}"
                    sw_id += 1
                    sp = copy_span(fn_slice[p_end + 3]["span"])
                    fast_path = [
                        {"node": "CmpImm", "layer": "core1", "dst": "rdi", "imm": fn_slice[p_end + 3]["imm"], "span": sp, "tags": []},
                        {"node": "Jcc", "layer": "core1", "cond": fn_slice[p_end + 4]["cond"], "target": slow_lbl, "span": sp, "tags": []},
                        {"node": "MovReg", "layer": "core1", "dst": "rax", "src": "rdi", "span": sp, "tags": []},
                        {"node": "Ret", "layer": "core1", "span": sp, "tags": []},
                        {"node": "Label", "layer": "core1", "name": slow_lbl, "span": sp, "tags": []},
                    ]
                    fn_slice = [fn_slice[0], *fast_path, *fn_slice[1:]]

            out.extend(fn_slice)
            i = end
            continue
        out.append(cur)
        i += 1
    return out
