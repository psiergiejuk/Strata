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
            fn = _tco_transform_fn(fn)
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

        # 3d. mov r8/r9, X; add/sub dst, r8/r9 -> add/sub dst, X
        if (
            kind == "MovReg"
            and cur["dst"] in ("r8", "r9")
            and i + 1 < n
            and insns[i + 1]["node"] in ("AddReg", "SubReg")
            and insns[i + 1]["src"] == cur["dst"]
            and insns[i + 1]["dst"] != cur["dst"]
        ):
            nxt = insns[i + 1]
            out_insns.append({**nxt, "src": cur["src"]})
            i += 2
            continue

        # 3e. mov r8, reg; mov r9, imm8; cmp r8, r9 -> cmp reg, imm8 (3 insns -> 1!)
        if (
            kind == "MovReg"
            and cur["dst"] == "r8"
            and i + 2 < n
            and insns[i + 1]["node"] == "MovImm"
            and insns[i + 1]["dst"] == "r9"
            and -128 <= insns[i + 1]["value"] <= 127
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

        # 4. mov r8/r9, imm8; add/sub dst, r8/r9 -> add/sub dst, imm8
        if (
            kind == "MovImm"
            and cur["dst"] in ("r8", "r9")
            and -128 <= cur["value"] <= 127
            and i + 1 < n
            and insns[i + 1]["node"] in ("AddReg", "SubReg")
            and insns[i + 1]["src"] == cur["dst"]
            and insns[i + 1]["dst"] != cur["dst"]
        ):
            nxt = insns[i + 1]
            imm_node = "AddImm" if nxt["node"] == "AddReg" else "SubImm"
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
            and out_insns[j + 1]["node"] in ("AddImm", "SubImm")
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

    # Third pass: per-function frame-pointer omission & base-case shrink-wrapping
    final_insns = _optimize_core1_functions(folded)
    out = {**ir, "instructions": final_insns}
    validate_ir(out, "core1")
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

                # 2) Base-case shrink-wrapping for additive TCO functions:
                # Pattern after fn_label:
                #   push rbx; push r12; mov r12, rdi; mov rbx, 0;
                #   .L_loop: cmp r12, imm; jcc .L_body; mov rax, rbx; add rax, r12; jmp .L_epilogue
                if (
                    len(fn_slice) >= 12
                    and fn_slice[1]["node"] == "PushReg"
                    and fn_slice[2]["node"] == "PushReg"
                    and fn_slice[3]["node"] == "MovReg"
                    and fn_slice[3]["src"] == "rdi"
                    and fn_slice[4]["node"] == "MovImm"
                    and fn_slice[4]["value"] == 0
                    and fn_slice[5]["node"] == "Label"
                    and fn_slice[6]["node"] == "CmpImm"
                    and fn_slice[6]["dst"] == fn_slice[3]["dst"]
                    and fn_slice[7]["node"] == "Jcc"
                    and fn_slice[8]["node"] == "MovReg"
                    and fn_slice[8]["dst"] == "rax"
                    and fn_slice[8]["src"] == fn_slice[4]["dst"]
                    and fn_slice[9]["node"] == "AddReg"
                    and fn_slice[9]["dst"] == "rax"
                    and fn_slice[9]["src"] == fn_slice[3]["dst"]
                    and fn_slice[10]["node"] == "Jmp"
                    and fn_slice[10]["target"] == epilogue_label
                ):
                    slow_lbl = f".L_sw_slow_{sw_id}"
                    sw_id += 1
                    sp = copy_span(fn_slice[6]["span"])
                    fast_path = [
                        {"node": "CmpImm", "layer": "core1", "dst": "rdi", "imm": fn_slice[6]["imm"], "span": sp, "tags": []},
                        {"node": "Jcc", "layer": "core1", "cond": fn_slice[7]["cond"], "target": slow_lbl, "span": sp, "tags": []},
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
