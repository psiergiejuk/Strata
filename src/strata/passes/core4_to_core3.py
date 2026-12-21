from __future__ import annotations

import copy
from typing import Any

from strata.ir.nodes import FLOAT_TYPES, INT_TYPES, SCALAR_TYPES, VALUE_TYPES, copy_span, copy_tags
from strata.ir.span import ContractError, Span, TypeCheckError
from strata.ir.validator import validate_ir


def _eval_const_expr(expr: dict[str, Any], consts: dict[str, int]) -> int:
    kind = expr["node"]
    if kind == "IntLit":
        return int(expr["value"])
    if kind == "VarRef" and expr["name"] in consts:
        return consts[expr["name"]]
    if kind == "UnaryOp" and expr["op"] == "-":
        return -_eval_const_expr(expr["operand"], consts)
    if kind == "BinOp":
        l = _eval_const_expr(expr["left"], consts)
        r = _eval_const_expr(expr["right"], consts)
        op = expr["op"]
        if op == "+":
            return l + r
        if op == "-":
            return l - r
        if op == "*":
            return l * r
        if op == "/":
            return int(l / r)
        if op == "%":
            if r == 0:
                raise TypeCheckError(
                    "Modulo by zero in const initializer",
                    span=Span.from_dict(expr["span"]),
                    layer="core4",
                )
            q = abs(l) // abs(r)
            if (l < 0) ^ (r < 0):
                q = -q
            return l - q * r
        if op == "&":
            return l & r
        if op == "|":
            return l | r
        if op == "^":
            return l ^ r
        if op == "<<":
            return l << r
        if op == ">>":
            return l >> r
    raise TypeCheckError(
        f"Const initializer must be a compile-time integer expression, got {kind}",
        span=Span.from_dict(expr["span"]),
        layer="core4",
    )


def _lower_expr(
    expr: dict[str, Any],
    env: dict[str, str],
    fn_sigs: dict[str, tuple[list[str], str]],
    tables: dict[str, dict[str, str]],
    consts: dict[str, int] | None = None,
) -> dict[str, Any]:
    kind = expr["node"]
    if kind == "ResultOkExpr":
        inner = _lower_expr(expr["value"], env, fn_sigs, tables, consts)
        return {
            "node": "ResultLit",
            "layer": "core3",
            "type": f"Result<{inner['type']},i64>",
            "tag": 0,
            "value": inner,
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "ResultErrExpr":
        inner = _lower_expr(expr["error"], env, fn_sigs, tables, consts)
        return {
            "node": "ResultLit",
            "layer": "core3",
            "type": f"Result<i64,{inner['type']}>",
            "tag": 1,
            "value": inner,
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind in ("IntLit", "StrLit", "FloatLit", "BoolLit"):
        return {
            "node": kind,
            "layer": "core3",
            "type": expr["type"],
            "value": expr["value"],
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "SliceLen":
        tname = expr["var"]
        is_buf = tname in tables and "__buf__" in tables[tname]
        if not is_buf and (tname not in env or env[tname] != "[]u8"):
            raise TypeCheckError(
                f"'.len' requires a []u8 slice or buf, got '{tname}' ({env.get(tname, 'undefined')})",
                span=Span.from_dict(expr["span"]),
                layer="core4",
            )
        return {
            "node": "SliceLen",
            "layer": "core3",
            "var": tname,
            "type": "i64",
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "SliceIndex":
        tname = expr["var"]
        is_buf = tname in tables and "__buf__" in tables[tname]
        if not is_buf and (tname not in env or env[tname] != "[]u8"):
            raise TypeCheckError(
                f"Indexing requires a []u8 slice or buf, got '{tname}' ({env.get(tname, 'undefined')})",
                span=Span.from_dict(expr["span"]),
                layer="core4",
            )
        idx = _lower_expr(expr["index"], env, fn_sigs, tables)
        return {
            "node": "SliceIndex",
            "layer": "core3",
            "var": tname,
            "index": idx,
            "type": "u8",
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "SliceSub":
        tname = expr["var"]
        is_buf = tname in tables and "__buf__" in tables[tname]
        if not is_buf and (tname not in env or env[tname] != "[]u8"):
            raise TypeCheckError(
                f"Slicing requires a []u8 slice or buf, got '{tname}' ({env.get(tname, 'undefined')})",
                span=Span.from_dict(expr["span"]),
                layer="core4",
            )
        return {
            "node": "SliceSub",
            "layer": "core3",
            "var": tname,
            "start": _lower_expr(expr["start"], env, fn_sigs, tables),
            "end": _lower_expr(expr["end"], env, fn_sigs, tables),
            "type": "[]u8",
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "VarRef":
        name = expr["name"]
        if name not in env:
            c_map = tables.get("__consts__")
            if isinstance(c_map, dict) and name in c_map:
                return {
                    "node": "IntLit",
                    "layer": "core3",
                    "type": "i64",
                    "value": c_map[name],
                    "span": copy_span(expr["span"]),
                    "tags": copy_tags(expr["tags"]),
                }
            raise TypeCheckError(
                f"Undefined variable '{name}'",
                span=Span.from_dict(expr["span"]),
                layer="core4",
            )
        return {
            "node": "VarRef",
            "layer": "core3",
            "name": name,
            "type": env[name],
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "FieldLoad":
        tname = expr["table"]
        fname = expr["field"]
        if tname not in tables:
            raise TypeCheckError(
                f"Undefined table '{tname}'",
                span=Span.from_dict(expr["span"]),
                layer="core4",
            )
        if fname not in tables[tname]:
            raise TypeCheckError(
                f"Table '{tname}' has no column '{fname}'",
                span=Span.from_dict(expr["span"]),
                layer="core4",
            )
        idx = _lower_expr(expr["index"], env, fn_sigs, tables)
        return {
            "node": "FieldLoad",
            "layer": "core3",
            "table": tname,
            "field": fname,
            "type": tables[tname][fname],
            "index": idx,
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "TableCount":
        tname = expr["table"]
        lf = expr["left_field"]
        if "right_const" in expr:
            if tname not in tables or lf not in tables[tname]:
                raise TypeCheckError(
                    f"Invalid table.count() column '{tname}.{lf}'",
                    span=Span.from_dict(expr["span"]),
                    layer="core4",
                )
            rc = expr["right_const"]
            if not isinstance(rc, int) or rc < -(1 << 63) or rc > (1 << 63) - 1:
                raise TypeCheckError(
                    f"table.count() constant {rc} is out of signed 64-bit integer range",
                    span=Span.from_dict(expr["span"]),
                    layer="core4",
                )
            return {
                "node": "TableCount",
                "layer": "core3",
                "table": tname,
                "left_field": lf,
                "op": expr["op"],
                "right_const": expr["right_const"],
                "type": "i64",
                "span": copy_span(expr["span"]),
                "tags": copy_tags(expr["tags"]),
            }
        rf = expr["right_field"]
        if tname not in tables or lf not in tables[tname] or rf not in tables[tname]:
            raise TypeCheckError(
                f"Invalid table.count() columns '{tname}.{lf}', '{tname}.{rf}'",
                span=Span.from_dict(expr["span"]),
                layer="core4",
            )
        return {
            "node": "TableCount",
            "layer": "core3",
            "table": tname,
            "left_field": lf,
            "op": expr["op"],
            "right_field": rf,
            "type": "i64",
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind in ("TableSum", "TableMin", "TableMax"):
        tname = expr["table"]
        fn = expr["field"]
        if tname not in tables or fn not in tables[tname]:
            raise TypeCheckError(
                f"Invalid table aggregation column '{tname}.{fn}'",
                span=Span.from_dict(expr["span"]),
                layer="core4",
            )
        return {
            "node": kind,
            "layer": "core3",
            "table": tname,
            "field": fn,
            "type": "i64",
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "TableFilterSum":
        tname = expr["table"]
        lf = expr["left_field"]
        rf = expr["right_field"]
        sf = expr["sum_field"]
        if tname not in tables or lf not in tables[tname] or rf not in tables[tname] or sf not in tables[tname]:
            raise TypeCheckError(
                f"Invalid table.filter().sum() columns on '{tname}'",
                span=Span.from_dict(expr["span"]),
                layer="core4",
            )
        return {
            "node": "TableFilterSum",
            "layer": "core3",
            "table": tname,
            "left_field": lf,
            "op": expr["op"],
            "right_field": rf,
            "sum_field": sf,
            "type": "i64",
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "SysTimeExpr":
        return {"node": "SysTimeExpr", "layer": "core3", "type": "i64", "span": copy_span(expr["span"]), "tags": copy_tags(expr["tags"])}
    if kind == "SysMonotonicNsExpr":
        return {"node": "SysMonotonicNsExpr", "layer": "core3", "type": "i64", "span": copy_span(expr["span"]), "tags": copy_tags(expr["tags"])}
    if kind == "SysSleepMsExpr":
        return {"node": "SysSleepMsExpr", "layer": "core3", "ms": _lower_expr(expr["ms"], env, fn_sigs, tables), "type": "i64", "span": copy_span(expr["span"]), "tags": copy_tags(expr["tags"])}
    if kind == "SysUiPresentExpr":
        return {
            "node": "SysUiPresentExpr",
            "layer": "core3",
            "fb_ptr": _lower_expr(expr["fb_ptr"], env, fn_sigs, tables),
            "width": _lower_expr(expr["width"], env, fn_sigs, tables),
            "height": _lower_expr(expr["height"], env, fn_sigs, tables),
            "type": "i64",
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "AtomicAddExpr":
        return {"node": "AtomicAddExpr", "layer": "core3", "ptr": _lower_expr(expr["ptr"], env, fn_sigs, tables), "delta": _lower_expr(expr["delta"], env, fn_sigs, tables), "type": "i64", "span": copy_span(expr["span"]), "tags": copy_tags(expr["tags"])}
    if kind == "AtomicCasExpr":
        return {"node": "AtomicCasExpr", "layer": "core3", "ptr": _lower_expr(expr["ptr"], env, fn_sigs, tables), "expected": _lower_expr(expr["expected"], env, fn_sigs, tables), "desired": _lower_expr(expr["desired"], env, fn_sigs, tables), "type": "i64", "span": copy_span(expr["span"]), "tags": copy_tags(expr["tags"])}
    if kind == "AtomicLoadExpr":
        return {"node": "AtomicLoadExpr", "layer": "core3", "ptr": _lower_expr(expr["ptr"], env, fn_sigs, tables), "type": "i64", "span": copy_span(expr["span"]), "tags": copy_tags(expr["tags"])}
    if kind == "AtomicStoreExpr":
        return {"node": "AtomicStoreExpr", "layer": "core3", "ptr": _lower_expr(expr["ptr"], env, fn_sigs, tables), "value": _lower_expr(expr["value"], env, fn_sigs, tables), "type": "i64", "span": copy_span(expr["span"]), "tags": copy_tags(expr["tags"])}
    if kind == "AtomicFenceExpr":
        return {"node": "AtomicFenceExpr", "layer": "core3", "type": "i64", "span": copy_span(expr["span"]), "tags": copy_tags(expr["tags"])}
    if kind == "ThreadSpawnExpr":
        callee = expr["callee"]
        if callee not in fn_sigs:
            raise TypeCheckError(f"Unknown thread worker function '{callee}'", span=Span.from_dict(expr["span"]), layer="core4")
        return {"node": "ThreadSpawnExpr", "layer": "core3", "callee": callee, "arg": _lower_expr(expr["arg"], env, fn_sigs, tables), "type": "i64", "span": copy_span(expr["span"]), "tags": copy_tags(expr["tags"])}
    if kind == "ThreadJoinExpr":
        return {"node": "ThreadJoinExpr", "layer": "core3", "handle": _lower_expr(expr["handle"], env, fn_sigs, tables), "type": "i64", "span": copy_span(expr["span"]), "tags": copy_tags(expr["tags"])}
    if kind == "SysSubprocessExpr":
        return {"node": "SysSubprocessExpr", "layer": "core3", "cmd_ptr": _lower_expr(expr["cmd_ptr"], env, fn_sigs, tables), "type": "i64", "span": copy_span(expr["span"]), "tags": copy_tags(expr["tags"])}
    if kind == "SysShmAllocExpr":
        return {"node": "SysShmAllocExpr", "layer": "core3", "size": _lower_expr(expr["size"], env, fn_sigs, tables), "type": "i64", "span": copy_span(expr["span"]), "tags": copy_tags(expr["tags"])}
    if kind == "SysShmFreeExpr":
        return {"node": "SysShmFreeExpr", "layer": "core3", "ptr": _lower_expr(expr["ptr"], env, fn_sigs, tables), "size": _lower_expr(expr["size"], env, fn_sigs, tables), "type": "i64", "span": copy_span(expr["span"]), "tags": copy_tags(expr["tags"])}
    if kind == "SysWxExecExpr":
        return {
            "node": "SysWxExecExpr",
            "layer": "core3",
            "ptr": _lower_expr(expr["ptr"], env, fn_sigs, tables),
            "size": _lower_expr(expr["size"], env, fn_sigs, tables),
            "arg": _lower_expr(expr["arg"], env, fn_sigs, tables),
            "type": "i64",
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "SysTcpListenExpr":
        return {"node": "SysTcpListenExpr", "layer": "core3", "port": _lower_expr(expr["port"], env, fn_sigs, tables), "type": "i64", "span": copy_span(expr["span"]), "tags": copy_tags(expr["tags"])}
    if kind == "SysAcceptExpr":
        return {"node": "SysAcceptExpr", "layer": "core3", "fd": _lower_expr(expr["fd"], env, fn_sigs, tables), "type": "i64", "span": copy_span(expr["span"]), "tags": copy_tags(expr["tags"])}
    if kind == "OsPathExpr":
        out_expr: dict[str, Any] = {
            "node": "OsPathExpr",
            "layer": "core3",
            "op": expr["op"],
            "path": expr["path"],
            "type": "i64",
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
        if "path2" in expr:
            out_expr["path2"] = expr["path2"]
        return out_expr
    if kind == "OsArgcExpr":
        return {"node": "OsArgcExpr", "layer": "core3", "type": "i64", "span": copy_span(expr["span"]), "tags": copy_tags(expr["tags"])}
    if kind == "SysArgvPtrExpr":
        return {"node": "SysArgvPtrExpr", "layer": "core3", "type": "i64", "span": copy_span(expr["span"]), "tags": copy_tags(expr["tags"])}
    if kind == "OsArgvExpr":
        return {
            "node": "OsArgvExpr",
            "layer": "core3",
            "index": _lower_expr(expr["index"], env, fn_sigs, tables),
            "type": "[]u8",
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "FileOpenExpr":
        out_open: dict[str, Any] = {
            "node": "FileOpenExpr",
            "layer": "core3",
            "mode": expr["mode"],
            "type": "i64",
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
        if "path" in expr:
            out_open["path"] = expr["path"]
        else:
            raw_pe = expr["path_expr"]
            if raw_pe["node"] == "VarRef" and raw_pe["name"] in tables and "__buf__" in tables[raw_pe["name"]]:
                out_open["path_buf"] = raw_pe["name"]
            else:
                pe = _lower_expr(raw_pe, env, fn_sigs, tables)
                if pe["type"] != "[]u8":
                    raise TypeCheckError(
                        f"file_open path must be []u8 string or buf, got {pe['type']}",
                        span=Span.from_dict(pe["span"]),
                        layer="core4",
                    )
                out_open["path_expr"] = pe
        return out_open
    if kind == "FileReadToExpr":
        return {
            "node": "FileReadToExpr",
            "layer": "core3",
            "in_fd": _lower_expr(expr["in_fd"], env, fn_sigs, tables),
            "out_fd": _lower_expr(expr["out_fd"], env, fn_sigs, tables),
            "type": "i64",
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind in ("FileReadBufExpr", "FileWriteBufExpr"):
        bname = expr["buf"]
        if bname not in tables or "__buf__" not in tables[bname]:
            raise TypeCheckError(
                f"Unknown buffer '{bname}'",
                span=Span.from_dict(expr["span"]),
                layer="core4",
            )
        return {
            "node": kind,
            "layer": "core3",
            "fd": _lower_expr(expr["fd"], env, fn_sigs, tables),
            "buf": bname,
            "length": _lower_expr(expr["length"], env, fn_sigs, tables),
            "type": "i64",
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "CallExpr":
        callee = expr["callee"]
        if callee not in fn_sigs:
            raise TypeCheckError(
                f"Undefined function '{callee}'",
                span=Span.from_dict(expr["span"]),
                layer="core4",
            )
        param_types, ret_type = fn_sigs[callee]
        if len(expr["args"]) != len(param_types):
            raise TypeCheckError(
                f"Function '{callee}' expects {len(param_types)} arguments, got {len(expr['args'])}",
                span=Span.from_dict(expr["span"]),
                layer="core4",
            )
        structs_map = tables.get("__structs__")
        lowered_args: list[dict[str, Any]] = []
        for raw_arg, expected_t in zip(expr["args"], param_types):
            if isinstance(structs_map, dict) and expected_t in structs_map and raw_arg["node"] == "VarRef":
                vname = raw_arg["name"]
                if env.get(vname) != expected_t:
                    raise TypeCheckError(
                        f"Argument type mismatch for '{callee}': expected {expected_t}, got {env.get(vname, 'undefined')}",
                        span=Span.from_dict(raw_arg["span"]),
                        layer="core4",
                    )
                for fname, ftype in structs_map[expected_t]:
                    lowered_args.append(
                        {
                            "node": "VarRef",
                            "layer": "core3",
                            "name": f"{vname}__{fname}",
                            "type": ftype,
                            "span": copy_span(raw_arg["span"]),
                            "tags": [],
                        }
                    )
            else:
                arg = _lower_expr(raw_arg, env, fn_sigs, tables)
                if arg["type"] != expected_t and not (arg["type"] in INT_TYPES and expected_t in INT_TYPES):
                    raise TypeCheckError(
                        f"Argument type mismatch for '{callee}': expected {expected_t}, got {arg['type']}",
                        span=Span.from_dict(arg["span"]),
                        layer="core4",
                    )
                lowered_args.append(arg)
        return {
            "node": "CallExpr",
            "layer": "core3",
            "callee": callee,
            "type": ret_type,
            "args": lowered_args,
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "UnaryOp":
        operand = _lower_expr(expr["operand"], env, fn_sigs, tables)
        if operand["type"] not in (INT_TYPES | FLOAT_TYPES):
            raise TypeCheckError(
                f"Unary '{expr['op']}' requires numeric operand, got {operand['type']}",
                span=Span.from_dict(expr["span"]),
                layer="core4",
            )
        return {
            "node": "UnaryOp",
            "layer": "core3",
            "op": expr["op"],
            "type": operand["type"],
            "operand": operand,
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "BinOp":
        left = _lower_expr(expr["left"], env, fn_sigs, tables)
        right = _lower_expr(expr["right"], env, fn_sigs, tables)
        lt, rt = left["type"], right["type"]
        if lt in FLOAT_TYPES and rt in FLOAT_TYPES:
            res_type = "f64"
        elif lt in INT_TYPES and rt in INT_TYPES:
            res_type = "i64" if lt != rt else lt
        else:
            raise TypeCheckError(
                f"Binary '{expr['op']}' cannot mix types {lt} and {rt}",
                span=Span.from_dict(expr["span"]),
                layer="core4",
            )
        return {
            "node": "BinOp",
            "layer": "core3",
            "op": expr["op"],
            "type": res_type,
            "left": left,
            "right": right,
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "BoolOp":
        left = _lower_expr(expr["left"], env, fn_sigs, tables)
        right = _lower_expr(expr["right"], env, fn_sigs, tables)
        return {
            "node": "BoolOp",
            "layer": "core3",
            "op": expr["op"],
            "type": "bool",
            "left": left,
            "right": right,
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "CmpOp":
        left = _lower_expr(expr["left"], env, fn_sigs, tables)
        right = _lower_expr(expr["right"], env, fn_sigs, tables)
        lt, rt = left["type"], right["type"]
        if lt in FLOAT_TYPES and rt in FLOAT_TYPES:
            op_type = "f64"
        elif lt in INT_TYPES and rt in INT_TYPES:
            op_type = "i64"
        elif lt == "[]u8" and rt == "[]u8" and expr["op"] in ("==", "!="):
            op_type = "[]u8"
        else:
            raise TypeCheckError(
                f"Comparison '{expr['op']}' cannot compare {lt} and {rt}",
                span=Span.from_dict(expr["span"]),
                layer="core4",
            )
        return {
            "node": "CmpOp",
            "layer": "core3",
            "op": expr["op"],
            "type": "bool",
            "operand_type": op_type,
            "left": left,
            "right": right,
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    raise ValueError(f"Unsupported Core 4 expression node: {kind}")


def _lower_stmt(
    stmt: dict[str, Any],
    env: dict[str, str],
    fn_sigs: dict[str, tuple[list[str], str]],
    tables: dict[str, dict[str, str]],
    *,
    forbid_alloc: bool = False,
) -> dict[str, Any]:
    kind = stmt["node"]
    if kind == "TableDecl":
        if forbid_alloc:
            raise ContractError(
                f"@no_alloc contract violated: cannot allocate table '{stmt['name']}'",
                span=Span.from_dict(stmt["span"]),
                layer="core3",
            )
        tables[stmt["name"]] = {f["name"]: f["type"] for f in stmt["fields"]}
        return {
            "node": "TableDecl",
            "layer": "core3",
            "name": stmt["name"],
            "rows": stmt["rows"],
            "layout": stmt.get("layout", "SoA"),
            "fields": [{"name": f["name"], "type": f["type"]} for f in stmt["fields"]],
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
        }
    if kind == "BufDecl":
        if forbid_alloc:
            raise ContractError(
                f"@no_alloc function cannot allocate buffer '{stmt['name']}'",
                span=Span.from_dict(stmt["span"]),
                layer="core3",
            )
        tables[stmt["name"]] = {"__buf__": "u8"}
        return {
            "node": "BufDecl",
            "layer": "core3",
            "name": stmt["name"],
            "size": stmt["size"],
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
        }
    if kind == "BufStore":
        bname = stmt["buf"]
        if bname not in tables or "__buf__" not in tables[bname]:
            raise TypeCheckError(
                f"Unknown buffer '{bname}'",
                span=Span.from_dict(stmt["span"]),
                layer="core4",
            )
        return {
            "node": "BufStore",
            "layer": "core3",
            "buf": bname,
            "index": _lower_expr(stmt["index"], env, fn_sigs, tables),
            "value": _lower_expr(stmt["value"], env, fn_sigs, tables),
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
        }
    if kind == "FieldStore":
        tname = stmt["table"]
        fname = stmt["field"]
        if tname not in tables or fname not in tables[tname]:
            raise TypeCheckError(
                f"Unknown table column '{tname}.{fname}'",
                span=Span.from_dict(stmt["span"]),
                layer="core4",
            )
        return {
            "node": "FieldStore",
            "layer": "core3",
            "table": tname,
            "field": fname,
            "index": _lower_expr(stmt["index"], env, fn_sigs, tables),
            "value": _lower_expr(stmt["value"], env, fn_sigs, tables),
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
        }
    if kind == "ExitStmt":
        code = _lower_expr(stmt["code"], env, fn_sigs, tables)
        if code["type"] not in INT_TYPES:
            raise TypeCheckError(
                f"exit() requires integer code, got {code['type']}",
                span=Span.from_dict(stmt["span"]),
                layer="core4",
            )
        return {
            "node": "ExitStmt",
            "layer": "core3",
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
            "code": code,
        }
    if kind == "ReturnStmt":
        val = _lower_expr(stmt["value"], env, fn_sigs, tables)
        return {
            "node": "ReturnStmt",
            "layer": "core3",
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
            "value": val,
        }
    if kind == "PrintStmt":
        return {
            "node": "PrintStmt",
            "layer": "core3",
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
            "value": _lower_expr(stmt["value"], env, fn_sigs, tables),
        }
    if kind == "ExprStmt":
        lowered_e = _lower_expr(stmt["expr"], env, fn_sigs, tables)
        if str(lowered_e.get("type", "")).startswith("Result<"):
            callee_name = lowered_e.get("callee", "expression")
            raise TypeCheckError(
                f"Result returned by '{callee_name}' must be handled with 'match' or '?'",
                span=Span.from_dict(stmt["span"]),
                layer="core3",
            )
        return {
            "node": "ExprStmt",
            "layer": "core3",
            "expr": lowered_e,
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
        }
    if kind == "OsPathStmt":
        out_stmt: dict[str, Any] = {
            "node": "OsPathStmt",
            "layer": "core3",
            "op": stmt["op"],
            "path": stmt["path"],
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
        }
        if "path2" in stmt:
            out_stmt["path2"] = stmt["path2"]
        return out_stmt
    if kind == "FileWriteStmt":
        return {
            "node": "FileWriteStmt",
            "layer": "core3",
            "fd": _lower_expr(stmt["fd"], env, fn_sigs, tables),
            "value": _lower_expr(stmt["value"], env, fn_sigs, tables),
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
        }
    if kind == "FileCloseStmt":
        return {
            "node": "FileCloseStmt",
            "layer": "core3",
            "fd": _lower_expr(stmt["fd"], env, fn_sigs, tables),
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
        }
    if kind == "AssignStmt":
        value = _lower_expr(stmt["value"], env, fn_sigs, tables)
        explicit = stmt.get("type")
        if explicit is not None:
            if explicit not in VALUE_TYPES:
                raise TypeCheckError(
                    f"Unknown type annotation '{explicit}'",
                    span=Span.from_dict(stmt["span"]),
                    layer="core4",
                )
            if explicit in FLOAT_TYPES and value["type"] not in FLOAT_TYPES:
                raise TypeCheckError(
                    f"Cannot assign {value['type']} to '{stmt['name']}: {explicit}'",
                    span=Span.from_dict(stmt["span"]),
                    layer="core4",
                )
            if explicit == "bool" and value["type"] != "bool":
                raise TypeCheckError(
                    f"Cannot assign {value['type']} to '{stmt['name']}: bool'",
                    span=Span.from_dict(stmt["span"]),
                    layer="core4",
                )
            inferred_type = explicit
        else:
            inferred_type = env.get(stmt["name"], value["type"])
        env[stmt["name"]] = inferred_type
        return {
            "node": "AssignStmt",
            "layer": "core3",
            "name": stmt["name"],
            "type": inferred_type,
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
            "value": value,
        }
    if kind == "MatchStmt":
        # Desugar Core 4 `match` into a canonical Core 3 IfStmt chain
        subj = _lower_expr(stmt["subject"], env, fn_sigs, tables)
        else_env = dict(env)
        cur_else = [_lower_stmt(s, else_env, fn_sigs, tables, forbid_alloc=forbid_alloc) for s in stmt["else_body"]]
        for case in reversed(stmt["cases"]):
            c_val = _lower_expr(case["value"], env, fn_sigs, tables)
            c_env = dict(env)
            c_body = [_lower_stmt(s, c_env, fn_sigs, tables, forbid_alloc=forbid_alloc) for s in case["body"]]
            c_span = copy_span(case["span"])
            cur_else = [
                {
                    "node": "IfStmt",
                    "layer": "core3",
                    "span": c_span,
                    "tags": copy_tags(stmt["tags"]),
                    "cond": {
                        "node": "CmpOp",
                        "layer": "core3",
                        "op": "==",
                        "type": "bool",
                        "left": copy.deepcopy(subj),
                        "right": c_val,
                        "span": copy_span(c_span),
                        "tags": [],
                    },
                    "then_body": c_body,
                    "else_body": cur_else,
                }
            ]
        return cur_else[0] if cur_else else {
            "node": "IfStmt",
            "layer": "core3",
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
            "cond": {
                "node": "CmpOp",
                "layer": "core3",
                "op": "==",
                "type": "bool",
                "left": {"node": "IntLit", "layer": "core3", "type": "i64", "value": 0, "span": copy_span(stmt["span"]), "tags": []},
                "right": {"node": "IntLit", "layer": "core3", "type": "i64", "value": 1, "span": copy_span(stmt["span"]), "tags": []},
                "span": copy_span(stmt["span"]),
                "tags": [],
            },
            "then_body": [],
            "else_body": [],
        }
    if kind == "IfStmt":
        cond = _lower_expr(stmt["cond"], env, fn_sigs, tables)
        then_env = dict(env)
        then_body = [_lower_stmt(s, then_env, fn_sigs, tables, forbid_alloc=forbid_alloc) for s in stmt["then_body"]]
        else_env = dict(env)
        else_body = [_lower_stmt(s, else_env, fn_sigs, tables, forbid_alloc=forbid_alloc) for s in stmt["else_body"]]
        return {
            "node": "IfStmt",
            "layer": "core3",
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
            "cond": cond,
            "then_body": then_body,
            "else_body": else_body,
        }
    if kind == "LoopStmt":
        cond = _lower_expr(stmt["cond"], env, fn_sigs, tables)
        loop_env = dict(env)
        body = [_lower_stmt(s, loop_env, fn_sigs, tables, forbid_alloc=forbid_alloc) for s in stmt["body"]]
        return {
            "node": "LoopStmt",
            "layer": "core3",
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
            "cond": cond,
            "body": body,
        }
    if kind == "MockScope":
        raise ContractError(
            "'with mock' is only allowed inside a test block",
            span=Span.from_dict(stmt["span"]),
            layer="core4",
        )
    if kind == "AssertStmt":
        raise ContractError(
            "'assert' is only allowed inside a test block",
            span=Span.from_dict(stmt["span"]),
            layer="core4",
        )
    if kind in ("BreakStmt", "ContinueStmt"):
        return {
            "node": kind,
            "layer": "core3",
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
        }
    raise ValueError(f"Unsupported Core 4 statement node: {kind}")


def _rewrite_callees(obj: Any, call_map: dict[str, str]) -> Any:
    if isinstance(obj, list):
        return [_rewrite_callees(item, call_map) for item in obj]
    if isinstance(obj, dict):
        out = {k: _rewrite_callees(v, call_map) for k, v in obj.items()}
        if out.get("node") == "CallExpr" and out.get("callee") in call_map:
            out["callee"] = call_map[out["callee"]]
        return out
    return obj


def _lower_test_stmts(
    stmts: list[dict[str, Any]],
    env: dict[str, str],
    fn_sigs: dict[str, tuple[list[str], str]],
    tables: dict[str, dict[str, str]],
    raw_fns: dict[str, dict[str, Any]],
    lowered_fns: list[dict[str, Any]],
    global_tables: dict[str, dict[str, str]],
    mock_counter: list[int],
    *,
    emit_mocks: bool,
    expand_fn: Any = None,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    deferred: list[dict[str, Any]] = []
    for stmt in stmts:
        kind = stmt["node"]
        if kind == "DeferStmt":
            deferred.append(stmt["stmt"])
            continue
        if kind == "AssertStmt":
            cond = _lower_expr(stmt["cond"], env, fn_sigs, tables)
            span = copy_span(stmt["span"])
            out.append(
                {
                    "node": "IfStmt",
                    "layer": "core3",
                    "span": span,
                    "tags": ["@no_alloc"],
                    "cond": cond,
                    "then_body": [],
                    "else_body": [
                        {
                            "node": "PrintStmt",
                            "layer": "core3",
                            "span": copy_span(span),
                            "tags": ["@readonly"],
                            "value": {
                                "node": "StrLit",
                                "layer": "core3",
                                "type": "[]u8",
                                "value": f"ASSERT FAIL at {span['file']}:{span['line']}",
                                "span": copy_span(span),
                                "tags": ["@readonly"],
                            },
                        },
                        {
                            "node": "AssignStmt",
                            "layer": "core3",
                            "name": "__test_failed",
                            "type": "i64",
                            "span": copy_span(span),
                            "tags": ["@no_alloc"],
                            "value": {
                                "node": "IntLit",
                                "layer": "core3",
                                "type": "i64",
                                "value": 1,
                                "span": copy_span(span),
                                "tags": [],
                            },
                        },
                    ],
                }
            )
        elif kind == "MockScope":
            bindings: dict[str, str] = {}
            for b in stmt["bindings"]:
                orig = b["orig"].replace(".", "__")
                repl = b["mock"].replace(".", "__")
                if orig not in fn_sigs:
                    raise TypeCheckError(
                        f"Cannot mock undefined function '{b['orig']}'",
                        span=Span.from_dict(stmt["span"]),
                        layer="core4",
                    )
                if repl not in fn_sigs:
                    raise TypeCheckError(
                        f"Mock replacement '{b['mock']}' is not defined",
                        span=Span.from_dict(stmt["span"]),
                        layer="core4",
                    )
                if fn_sigs[orig] != fn_sigs[repl]:
                    raise TypeCheckError(
                        f"Mock signature mismatch for '{b['orig']}' ({fn_sigs[orig]}) vs '{b['mock']}' ({fn_sigs[repl]})",
                        span=Span.from_dict(stmt["span"]),
                        layer="core4",
                    )
                bindings[orig] = repl

            if emit_mocks:
                mock_counter[0] += 1
                mid = mock_counter[0]
                # Collect only functions reachable from stmt["body"] so unrelated functions are not cloned
                def _collect_direct_calls(obj: Any, out_set: set[str]) -> None:
                    if isinstance(obj, list):
                        for it in obj:
                            _collect_direct_calls(it, out_set)
                    elif isinstance(obj, dict):
                        if obj.get("node") == "CallExpr":
                            out_set.add(obj["callee"])
                        for v in obj.values():
                            if isinstance(v, (dict, list)):
                                _collect_direct_calls(v, out_set)

                reachable: set[str] = set()
                queue: set[str] = set()
                _collect_direct_calls(stmt["body"], queue)
                while queue:
                    fn_n = queue.pop()
                    if fn_n in reachable:
                        continue
                    reachable.add(fn_n)
                    if fn_n in raw_fns and fn_n not in bindings:
                        _collect_direct_calls(raw_fns[fn_n]["body"], queue)

                call_map: dict[str, str] = dict(bindings)
                for fname in reachable:
                    if fname in raw_fns and fname not in call_map:
                        call_map[fname] = f"{fname}__mock_{mid}"
                # Register specialized signatures first (for mutual recursion)
                for fname, spec_name in list(call_map.items()):
                    if fname in raw_fns and spec_name != bindings.get(fname):
                        fn_sigs[spec_name] = fn_sigs[fname]
                # Emit specialized Core 3 clones
                for fname, spec_name in list(call_map.items()):
                    if fname in raw_fns and spec_name != bindings.get(fname):
                        raw_fn = raw_fns[fname]
                        cloned_body = _rewrite_callees(raw_fn["body"], call_map)
                        fn_env = {p["name"]: p["type"] for p in raw_fn["params"]}
                        fn_tables = dict(global_tables)
                        forbid = bool(raw_fn.get("explicit_no_alloc", False))
                        lowered_fns.append(
                            {
                                "node": "FnDef",
                                "layer": "core3",
                                "name": spec_name,
                                "params": [{"name": p["name"], "type": p["type"]} for p in raw_fn["params"]],
                                "return_type": raw_fn["return_type"],
                                "span": copy_span(raw_fn["span"]),
                                "tags": copy_tags(raw_fn["tags"]),
                                "body": [_lower_stmt(s, fn_env, fn_sigs, fn_tables, forbid_alloc=forbid) for s in cloned_body],
                            }
                        )
                rewritten_body = _rewrite_callees(stmt["body"], call_map)
            else:
                rewritten_body = stmt["body"]

            out.extend(
                _lower_test_stmts(
                    rewritten_body,
                    dict(env),
                    fn_sigs,
                    tables,
                    raw_fns,
                    lowered_fns,
                    global_tables,
                    mock_counter,
                    emit_mocks=emit_mocks,
                    expand_fn=expand_fn,
                )
            )
        elif expand_fn is not None:
            out.extend(expand_fn([stmt], env, tables))
        else:
            out.append(_lower_stmt(stmt, env, fn_sigs, tables))
    for d_stmt in reversed(deferred):
        if expand_fn is not None:
            out.extend(expand_fn([d_stmt], env, tables))
        else:
            out.append(_lower_stmt(d_stmt, env, fn_sigs, tables))
    return out


def lower(
    ir: dict[str, Any],
    *,
    test_mode: bool = False,
    debug: bool = False,
    bench_mode: bool = False,
    target: str = "linux-x86_64",
) -> dict[str, Any]:
    """Lower Core 4 IR to Core 3 IR with static type inference, call checking, target filtering, and test/mock handling."""
    validate_ir(ir, "core4")
    active_fns = [
        fn
        for fn in ir.get("functions", [])
        if fn.get("target_os") is None or target.startswith(str(fn["target_os"]))
    ]
    fn_sigs: dict[str, tuple[list[str], str]] = {}
    raw_fns: dict[str, dict[str, Any]] = {}
    for fn in active_fns:
        fn_sigs[fn["name"]] = ([p["type"] for p in fn["params"]], fn["return_type"])
        if fn["node"] == "FnDef":
            raw_fns[fn["name"]] = fn

    # Compute transitive @no_io effect map across all functions
    _IO_NODES = frozenset(
        {
            "PrintStmt",
            "FileWriteStmt",
            "FileCloseStmt",
            "OsPathStmt",
            "OsPathExpr",
            "FileOpenExpr",
            "FileReadToExpr",
            "FileReadBufExpr",
            "FileWriteBufExpr",
            "SysTcpListenExpr",
            "SysAcceptExpr",
            "SysSleepMsExpr",
            "SysUiPresentExpr",
            "ThreadSpawnExpr",
            "ThreadJoinExpr",
            "SysSubprocessExpr",
            "SysShmAllocExpr",
            "SysShmFreeExpr",
            "SysWxExecExpr",
        }
    )

    _ALLOC_NODES = frozenset({"BufDecl", "TableDecl", "SysShmAllocExpr"})
    _SYSCALL_NODES = _IO_NODES | frozenset(
        {
            "ExitStmt",
            "BufDecl",
            "TableDecl",
            "SysTimeNowExpr",
            "SysTimeMonoExpr",
            "SysGetpidExpr",
            "SysGetcwdExpr",
            "SysChdirStmt",
            "SysStatExpr",
        }
    )
    _IMPURE_NODES = _SYSCALL_NODES | frozenset(
        {
            "BufStore",
            "FieldStore",
            "AtomicStoreExpr",
            "AtomicAddExpr",
            "AtomicCasExpr",
        }
    )

    core1_syscall_fns: set[str] = set()
    core1_impure_fns: set[str] = set()
    for fn in active_fns:
        if fn.get("node") == "Core1FnDef":
            insns = fn.get("instructions", [])
            if any(ins.get("node") == "Syscall" for ins in insns):
                core1_syscall_fns.add(fn["name"])
                core1_impure_fns.add(fn["name"])
            elif any(
                ins.get("node") in ("StoreMem64", "StoreMemByte", "LockXaddMem64", "LockCmpxchgMem64", "Call", "CallReg")
                for ins in insns
            ):
                core1_impure_fns.add(fn["name"])
        elif fn.get("node") == "ExternFnDef":
            core1_syscall_fns.add(fn["name"])
            core1_impure_fns.add(fn["name"])

    def _has_node_in(obj: Any, node_set: frozenset[str]) -> bool:
        if isinstance(obj, list):
            return any(_has_node_in(it, node_set) for it in obj)
        if isinstance(obj, dict):
            if obj.get("node") in node_set:
                return True
            return any(_has_node_in(v, node_set) for v in obj.values())
        return False

    def _direct_callees(obj: Any, out_s: set[str]) -> None:
        if isinstance(obj, list):
            for it in obj:
                _direct_callees(it, out_s)
        elif isinstance(obj, dict):
            if obj.get("node") == "CallExpr":
                out_s.add(obj["callee"])
            for v in obj.values():
                if isinstance(v, (dict, list)):
                    _direct_callees(v, out_s)

    def _propagate_effect(seed: set[str]) -> set[str]:
        eff = set(seed)
        changed = True
        while changed:
            changed = False
            for name, fn in raw_fns.items():
                if name in eff:
                    continue
                callees: set[str] = set()
                _direct_callees(fn["body"], callees)
                if callees & eff:
                    eff.add(name)
                    changed = True
        return eff

    alloc_fns = _propagate_effect({name for name, fn in raw_fns.items() if _has_node_in(fn["body"], _ALLOC_NODES)})
    io_fns = _propagate_effect({name for name, fn in raw_fns.items() if _has_node_in(fn["body"], _IO_NODES)})
    syscall_fns = _propagate_effect(
        {name for name, fn in raw_fns.items() if _has_node_in(fn["body"], _SYSCALL_NODES)} | core1_syscall_fns
    )
    impure_fns = _propagate_effect(
        {name for name, fn in raw_fns.items() if _has_node_in(fn["body"], _IMPURE_NODES)} | core1_impure_fns
    )

    for name, fn in raw_fns.items():
        if fn.get("explicit_no_alloc") and name in alloc_fns:
            raise ContractError(
                f"@no_alloc function '{name}' allocates or calls an allocating function",
                span=Span.from_dict(fn["span"]),
                layer="core3",
            )
        if fn.get("explicit_no_io") and name in io_fns:
            raise ContractError(
                f"@no_io function '{name}' performs or calls I/O",
                span=Span.from_dict(fn["span"]),
                layer="core3",
            )
        if fn.get("explicit_no_syscall") and name in syscall_fns:
            raise ContractError(
                f"@no_syscall function '{name}' performs or calls a Linux syscall",
                span=Span.from_dict(fn["span"]),
                layer="core3",
            )
        if fn.get("explicit_pure") and name in impure_fns:
            raise ContractError(
                f"@pure function '{name}' performs side effects (I/O, syscall, allocation, or global mutation)",
                span=Span.from_dict(fn["span"]),
                layer="core3",
            )

    # Compile-time @must_close resource handle ownership check (0 bytes runtime overhead)
    must_close_fns = {fn["name"] for fn in active_fns if fn.get("explicit_must_close")}
    if must_close_fns:
        _CLOSE_EXACT = frozenset({"close", "destroy", "free", "release", "munmap", "unmap", "shutdown", "file_close", "shm_free"})
        _CLOSE_PREFIXES = ("close_", "destroy_", "free_", "release_", "munmap_", "unmap_", "shutdown_")
        _CLOSE_SUFFIXES = ("_close", "_destroy", "_free", "_release", "_munmap", "_unmap", "_shutdown")

        _CLOSE_QUERY_PREFIXES = ("is_", "can_", "has_", "should_", "was_", "check_", "test_")

        def _is_close_callee(callee: str) -> bool:
            base = callee.split("__")[-1].lower()
            if base.startswith(_CLOSE_QUERY_PREFIXES):
                return False
            return base in _CLOSE_EXACT or base.startswith(_CLOSE_PREFIXES) or base.endswith(_CLOSE_SUFFIXES)

        def _collect_var_refs(obj: Any, out_set: set[str]) -> None:
            if isinstance(obj, dict):
                if obj.get("node") == "VarRef":
                    out_set.add(obj["name"])
                for v in obj.values():
                    _collect_var_refs(v, out_set)
            elif isinstance(obj, list):
                for it in obj:
                    _collect_var_refs(it, out_set)

        def _returned_handle_vars(val: dict[str, Any]) -> set[str]:
            nd = val.get("node")
            if nd == "VarRef":
                return {val["name"]}
            if nd == "ResultOkExpr":
                return _returned_handle_vars(val.get("value", {}))
            return set()

        def _scan_close_effects(block: list[dict[str, Any]], acquired: dict[str, tuple[str, dict[str, Any]]]) -> set[str]:
            """Return set of handle names definitely closed or returned along all paths in `block`."""
            sat: set[str] = set()
            for st in block:
                nd = st.get("node")
                if nd == "ExprStmt" and st["expr"].get("node") == "CallExpr":
                    callee = st["expr"]["callee"]
                    if callee in must_close_fns:
                        raise ContractError(
                            f"Resource handle returned by @must_close fn '{callee}' is discarded without closing",
                            span=Span.from_dict(st["span"]),
                            layer="core3",
                        )
                    if _is_close_callee(callee):
                        _collect_var_refs(st["expr"]["args"], sat)
                elif nd == "FileCloseStmt":
                    _collect_var_refs(st.get("fd", {}), sat)
                elif nd == "AssignStmt":
                    val = st.get("value", {})
                    if val.get("node") == "CallExpr":
                        callee = val["callee"]
                        if callee in must_close_fns:
                            prev = acquired.get(st["name"])
                            if prev is not None and st["name"] not in sat:
                                raise ContractError(
                                    f"Resource handle '{st['name']}' from @must_close fn '{prev[0]}' is overwritten before being closed",
                                    span=Span.from_dict(st["span"]),
                                    layer="core3",
                                )
                            acquired[st["name"]] = (callee, st["span"])
                            sat.discard(st["name"])
                        elif _is_close_callee(callee):
                            _collect_var_refs(val["args"], sat)
                elif nd == "DeferStmt":
                    inner = st["stmt"]
                    if inner.get("node") == "ExprStmt" and inner["expr"].get("node") == "CallExpr" and _is_close_callee(inner["expr"]["callee"]):
                        _collect_var_refs(inner["expr"]["args"], sat)
                    elif inner.get("node") == "FileCloseStmt":
                        _collect_var_refs(inner.get("fd", {}), sat)
                elif nd == "ReturnStmt":
                    sat |= _returned_handle_vars(st.get("value", {}))
                elif nd == "IfStmt":
                    then_b = st.get("then_body", [])
                    else_b = st.get("else_body", [])
                    then_sat = _scan_close_effects(then_b, acquired)
                    else_sat = _scan_close_effects(else_b, acquired) if else_b else set()
                    # Only definitely satisfied if closed/returned on BOTH branches
                    sat |= then_sat & else_sat
                elif nd in ("LoopStmt", "ForStmt"):
                    _scan_close_effects(st.get("body", []), acquired)
            return sat

        def _check_must_close_block(stmts: list[dict[str, Any]]) -> None:
            acquired: dict[str, tuple[str, dict[str, Any]]] = {}
            satisfied = _scan_close_effects(stmts, acquired)
            for hname, (callee, sp) in acquired.items():
                if hname not in satisfied:
                    raise ContractError(
                        f"Resource handle '{hname}' from @must_close fn '{callee}' is never closed or returned — add 'defer ...' or return it",
                        span=Span.from_dict(sp),
                        layer="core3",
                    )

        for fn in active_fns:
            if fn["node"] == "FnDef":
                _check_must_close_block(fn["body"])
        _check_must_close_block(ir["body"])
        for st in ir["body"]:
            if st.get("node") == "TestDecl":
                _check_must_close_block(st["body"])

    global_tables: dict[str, dict[str, str]] = {}
    global_consts: dict[str, int] = {}
    global_structs: dict[str, list[tuple[str, str]]] = {}
    for stmt in ir["body"]:
        if stmt["node"] == "TableDecl":
            global_tables[stmt["name"]] = {f["name"]: f["type"] for f in stmt["fields"]}
        elif stmt["node"] == "BufDecl":
            global_tables[stmt["name"]] = {"__buf__": "u8"}
        elif stmt["node"] == "ConstDecl":
            global_consts[stmt["name"]] = _eval_const_expr(stmt["value"], global_consts)
        elif stmt["node"] == "StructDecl":
            global_structs[stmt["name"]] = [(f["name"], f["type"]) for f in stmt["fields"]]
        elif stmt["node"] == "EnumDecl":
            for v_idx, v_name in enumerate(stmt["variants"]):
                global_consts[f"{stmt['name']}__{v_name}"] = v_idx
    global_tables["__consts__"] = global_consts  # type: ignore[assignment]
    global_tables["__structs__"] = global_structs  # type: ignore[assignment]

    res_counter = [0]

    def _result_ok_type(rtype: str) -> str:
        if rtype.startswith("Result<") and "," in rtype and rtype.endswith(">"):
            return rtype[len("Result<") : rtype.index(",")].strip()
        return "i64"

    def _make_stderr_trace(msg: str, sp: dict[str, Any]) -> dict[str, Any]:
        return {
            "node": "FileWriteStmt",
            "layer": "core3",
            "fd": {"node": "IntLit", "layer": "core3", "type": "i64", "value": 2, "span": copy_span(sp), "tags": []},
            "value": {"node": "StrLit", "layer": "core3", "type": "[]u8", "value": msg, "span": copy_span(sp), "tags": ["@readonly"]},
            "span": copy_span(sp),
            "tags": ["@no_alloc"],
        }

    option_fns: set[str] = {
        fn["name"] for fn in active_fns if fn.get("node") == "FnDef" and fn.get("is_option_return")
    }

    _if_tmp_id = [0]

    def _split_print_interp(
        raw_txt: str,
        env_now: dict[str, str],
        interp_exprs: dict[str, dict[str, Any]],
    ) -> list[tuple[bool, str]]:
        """Split a print string into (is_expr, text) parts for {ident} and {expr} interpolation.

        Complex expressions are pre-parsed by the frontend (respecting layer import boundaries).
        JSON objects like '{"ok": true}' or unknown '{foo}' stay literal text.
        """
        import re as _re

        out: list[tuple[bool, str]] = []
        n = len(raw_txt)
        i = 0
        lit_start = 0
        while i < n:
            if raw_txt[i] != "{":
                i += 1
                continue
            j = i + 1
            depth = 1
            in_q = ""
            has_colon_top = False
            has_quote = False
            while j < n and depth > 0:
                ch = raw_txt[j]
                if in_q:
                    if ch == "\\" and j + 1 < n:
                        j += 2
                        continue
                    if ch == in_q:
                        in_q = ""
                else:
                    if ch in ('"', "'"):
                        has_quote = True
                        in_q = ch
                    elif ch == "{":
                        depth += 1
                    elif ch == "}":
                        depth -= 1
                        if depth == 0:
                            break
                    elif ch == ":" and depth == 1:
                        has_colon_top = True
                j += 1
            if depth != 0:
                i += 1
                continue
            inner = raw_txt[i + 1 : j]
            stripped = inner.strip()
            is_valid = False
            if stripped and not has_quote and not has_colon_top:
                if _re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", stripped):
                    is_valid = stripped in env_now or stripped in global_consts or stripped in interp_exprs
                else:
                    is_valid = stripped in interp_exprs
            if is_valid:
                if i > lit_start:
                    out.append((False, raw_txt[lit_start:i]))
                out.append((True, stripped))
                i = j + 1
                lit_start = i
            else:
                i += 1
        if lit_start < n:
            out.append((False, raw_txt[lit_start:]))
        return out

    def _has_if_expr(node: Any) -> bool:
        if isinstance(node, dict):
            if node.get("node") == "IfExpr":
                return True
            return any(_has_if_expr(v) for k, v in node.items() if k not in ("then_body", "else_body", "body"))
        if isinstance(node, list):
            return any(_has_if_expr(x) for x in node)
        return False

    def _lower_if_expr_to_tmp(
        if_node: dict[str, Any],
        pre_out: list[dict[str, Any]],
        env_now: dict[str, str],
        tables_now: dict[str, dict[str, str]],
        forbid_now: bool,
    ) -> dict[str, Any]:
        sp = copy_span(if_node["span"])
        cond_node = _rewrite_if_exprs_in_val(if_node["cond"], pre_out, env_now, tables_now, forbid_now)
        cond_l = _lower_expr(cond_node, env_now, fn_sigs, tables_now)

        then_pre: list[dict[str, Any]] = []
        then_env = dict(env_now)
        then_val_node = _rewrite_if_exprs_in_val(if_node["then_expr"], then_pre, then_env, tables_now, forbid_now)
        then_val_l = _lower_expr(then_val_node, then_env, fn_sigs, tables_now)

        else_pre: list[dict[str, Any]] = []
        else_env = dict(env_now)
        else_val_node = _rewrite_if_exprs_in_val(if_node["else_expr"], else_pre, else_env, tables_now, forbid_now)
        else_val_l = _lower_expr(else_val_node, else_env, fn_sigs, tables_now)

        tt = then_val_l.get("type", "i64")
        et = else_val_l.get("type", "i64")
        if tt in INT_TYPES and et in INT_TYPES:
            res_t = "i64" if (tt == "i64" or et == "i64") else tt
        elif tt == et and tt in SCALAR_TYPES:
            res_t = tt
        elif tt == et:
            raise TypeCheckError(
                f"if-expression currently supports scalar types (i64, f64, bool), got '{tt}'",
                span=Span.from_dict(if_node["span"]),
                layer="core4",
            )
        else:
            raise TypeCheckError(
                f"if-expression branches must have compatible types, got '{tt}' and '{et}'",
                span=Span.from_dict(if_node["span"]),
                layer="core4",
            )

        tname = f"__if_tmp_{_if_tmp_id[0]}"
        _if_tmp_id[0] += 1
        env_now[tname] = res_t
        then_assign = {
            "node": "AssignStmt",
            "layer": "core3",
            "name": tname,
            "type": res_t,
            "value": then_val_l,
            "span": copy_span(sp),
            "tags": ["@no_alloc"],
        }
        else_assign = {
            "node": "AssignStmt",
            "layer": "core3",
            "name": tname,
            "type": res_t,
            "value": else_val_l,
            "span": copy_span(sp),
            "tags": ["@no_alloc"],
        }
        pre_out.append(
            {
                "node": "IfStmt",
                "layer": "core3",
                "cond": cond_l,
                "then_body": [*then_pre, then_assign],
                "else_body": [*else_pre, else_assign],
                "span": sp,
                "tags": ["@no_alloc"],
            }
        )
        return {"node": "VarRef", "layer": "core4", "name": tname, "span": copy_span(sp), "tags": []}

    def _rewrite_if_exprs_in_val(
        node: Any,
        pre_out: list[dict[str, Any]],
        env_now: dict[str, str],
        tables_now: dict[str, dict[str, str]],
        forbid_now: bool,
    ) -> Any:
        if isinstance(node, dict):
            if node.get("node") == "IfExpr":
                return _lower_if_expr_to_tmp(node, pre_out, env_now, tables_now, forbid_now)
            out: dict[str, Any] = {}
            for k, v in node.items():
                if k in ("then_body", "else_body", "body"):
                    out[k] = v
                else:
                    out[k] = _rewrite_if_exprs_in_val(v, pre_out, env_now, tables_now, forbid_now)
            return out
        if isinstance(node, list):
            return [_rewrite_if_exprs_in_val(x, pre_out, env_now, tables_now, forbid_now) for x in node]
        return node

    def _expand_struct_stmts(
        stmts: list[dict[str, Any]],
        cur_env: dict[str, str],
        cur_tables: dict[str, Any],
        *,
        forbid: bool = False,
        cur_ret_type: str = "",
        cur_ret_is_option: bool = False,
        cur_fn_name: str = "<top>",
        outer_deferred: list[dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        import re as _pyre

        res: list[dict[str, Any]] = []
        deferred: list[dict[str, Any]] = []
        base_deferred: list[dict[str, Any]] = list(outer_deferred) if outer_deferred else []
        terminated = False

        def _all_deferred() -> list[dict[str, Any]]:
            return base_deferred + deferred

        def _flush_deferred(stmts_to_flush: list[dict[str, Any]]) -> None:
            for d_stmt in reversed(stmts_to_flush):
                res.extend(
                    _expand_struct_stmts(
                        [d_stmt],
                        cur_env,
                        cur_tables,
                        forbid=forbid,
                        cur_ret_type=cur_ret_type,
                        cur_ret_is_option=cur_ret_is_option,
                        cur_fn_name=cur_fn_name,
                    )
                )

        for s in stmts:
            if s["node"] in ("ConstDecl", "StructDecl", "EnumDecl", "TestDecl", "BenchDecl"):
                continue
            if s["node"] not in ("LoopStmt", "PrintStmt") and _has_if_expr(s):
                pre_if: list[dict[str, Any]] = []
                if s["node"] == "IfStmt":
                    new_cond = _rewrite_if_exprs_in_val(s["cond"], pre_if, cur_env, cur_tables, forbid)
                    s = {**s, "cond": new_cond}
                else:
                    s = _rewrite_if_exprs_in_val(s, pre_if, cur_env, cur_tables, forbid)
                res.extend(pre_if)
            if s["node"] == "IfStmt":
                sp = copy_span(s["span"])
                cond_l = _lower_expr(s["cond"], cur_env, fn_sigs, cur_tables)
                then_l = _expand_struct_stmts(
                    s["then_body"],
                    dict(cur_env),
                    cur_tables,
                    forbid=forbid,
                    cur_ret_type=cur_ret_type,
                    cur_ret_is_option=cur_ret_is_option,
                    cur_fn_name=cur_fn_name,
                    outer_deferred=_all_deferred(),
                )
                else_l = _expand_struct_stmts(
                    s["else_body"],
                    dict(cur_env),
                    cur_tables,
                    forbid=forbid,
                    cur_ret_type=cur_ret_type,
                    cur_ret_is_option=cur_ret_is_option,
                    cur_fn_name=cur_fn_name,
                    outer_deferred=_all_deferred(),
                )
                res.append(
                    {
                        "node": "IfStmt",
                        "layer": "core3",
                        "span": sp,
                        "tags": copy_tags(s["tags"]),
                        "cond": cond_l,
                        "then_body": then_l,
                        "else_body": else_l,
                    }
                )
                continue
            if s["node"] == "LoopStmt":
                sp = copy_span(s["span"])
                cond_l = _lower_expr(s["cond"], cur_env, fn_sigs, cur_tables)
                body_l = _expand_struct_stmts(
                    s["body"],
                    dict(cur_env),
                    cur_tables,
                    forbid=forbid,
                    cur_ret_type=cur_ret_type,
                    cur_ret_is_option=cur_ret_is_option,
                    cur_fn_name=cur_fn_name,
                    outer_deferred=_all_deferred(),
                )
                res.append(
                    {
                        "node": "LoopStmt",
                        "layer": "core3",
                        "span": sp,
                        "tags": copy_tags(s["tags"]),
                        "cond": cond_l,
                        "body": body_l,
                    }
                )
                continue
            if s["node"] == "ReturnStmt" and debug and s["value"].get("node") == "ResultErrExpr":
                sp = copy_span(s["span"])
                res.append(_make_stderr_trace(f"[trace] Err(...) at {sp['file']}:{sp['line']} in fn {cur_fn_name}\n", sp))
                if _all_deferred():
                    _flush_deferred(_all_deferred())
                res.append(_lower_stmt(s, cur_env, fn_sigs, cur_tables, forbid_alloc=forbid))
                terminated = True
                continue
            if s["node"] == "MatchResultStmt":
                sp = copy_span(s["span"])
                subj = _lower_expr(s["subject"], cur_env, fn_sigs, cur_tables)
                subj_t = subj.get("type", "")
                if not subj_t.startswith("Result<"):
                    raise TypeCheckError(
                        f"Result match requires Result<T, E> subject, got '{subj_t}'",
                        span=Span.from_dict(sp),
                        layer="core3",
                    )
                ok_t = _result_ok_type(subj_t)
                rid = res_counter[0]
                res_counter[0] += 1
                tmp = f"__res_{rid}"
                tmp_err = f"{tmp}__err"
                cur_env[tmp] = subj_t
                cur_env[tmp_err] = "i64"
                res.append(
                    {
                        "node": "AssignStmt",
                        "layer": "core3",
                        "name": tmp,
                        "type": subj_t,
                        "value": subj,
                        "span": copy_span(sp),
                        "tags": ["@no_alloc"],
                    }
                )
                ok_env = dict(cur_env)
                then_stmts: list[dict[str, Any]] = []
                if s["ok_var"]:
                    ok_env[s["ok_var"]] = ok_t
                    then_stmts.append(
                        {
                            "node": "AssignStmt",
                            "layer": "core3",
                            "name": s["ok_var"],
                            "type": ok_t,
                            "value": {"node": "VarRef", "layer": "core3", "name": tmp, "type": ok_t, "span": copy_span(sp), "tags": []},
                            "span": copy_span(sp),
                            "tags": ["@no_alloc"],
                        }
                    )
                then_stmts.extend(
                    _expand_struct_stmts(
                        s["ok_body"],
                        ok_env,
                        cur_tables,
                        forbid=forbid,
                        cur_ret_type=cur_ret_type,
                        cur_ret_is_option=cur_ret_is_option,
                        cur_fn_name=cur_fn_name,
                        outer_deferred=_all_deferred(),
                    )
                )
                err_env = dict(cur_env)
                else_stmts: list[dict[str, Any]] = []
                if s["err_var"]:
                    err_env[s["err_var"]] = "i64"
                    else_stmts.append(
                        {
                            "node": "AssignStmt",
                            "layer": "core3",
                            "name": s["err_var"],
                            "type": "i64",
                            "value": {"node": "VarRef", "layer": "core3", "name": tmp, "type": "i64", "span": copy_span(sp), "tags": []},
                            "span": copy_span(sp),
                            "tags": ["@no_alloc"],
                        }
                    )
                else_stmts.extend(
                    _expand_struct_stmts(
                        s["err_body"],
                        err_env,
                        cur_tables,
                        forbid=forbid,
                        cur_ret_type=cur_ret_type,
                        cur_ret_is_option=cur_ret_is_option,
                        cur_fn_name=cur_fn_name,
                        outer_deferred=_all_deferred(),
                    )
                )
                res.append(
                    {
                        "node": "IfStmt",
                        "layer": "core3",
                        "span": sp,
                        "tags": ["@no_alloc"],
                        "cond": {
                            "node": "CmpOp",
                            "layer": "core3",
                            "op": "==",
                            "type": "bool",
                            "left": {"node": "VarRef", "layer": "core3", "name": tmp_err, "type": "i64", "span": copy_span(sp), "tags": []},
                            "right": {"node": "IntLit", "layer": "core3", "type": "i64", "value": 0, "span": copy_span(sp), "tags": []},
                            "span": copy_span(sp),
                            "tags": [],
                        },
                        "then_body": then_stmts,
                        "else_body": else_stmts,
                    }
                )
                continue
            if (s["node"] == "AssignStmt" and s["value"].get("node") == "TryExpr") or (
                s["node"] == "ExprStmt" and s["expr"].get("node") == "TryExpr"
            ):
                sp = copy_span(s["span"])
                try_node = s["value"] if s["node"] == "AssignStmt" else s["expr"]
                if not cur_ret_type.startswith("Result<"):
                    raise TypeCheckError(
                        "'?' operator can only be used inside a function returning Result<T, E> or Option<T>",
                        span=Span.from_dict(try_node["span"]),
                        layer="core3",
                    )
                call_l = _lower_expr(try_node["expr"], cur_env, fn_sigs, cur_tables)
                call_t = call_l.get("type", "")
                if not call_t.startswith("Result<"):
                    raise TypeCheckError(
                        f"'?' operator requires a Result<T, E> or Option<T> expression, got '{call_t}'",
                        span=Span.from_dict(try_node["span"]),
                        layer="core3",
                    )
                call_is_option = (
                    call_l.get("node") == "CallExpr" and call_l.get("callee") in option_fns
                )
                if call_is_option != cur_ret_is_option:
                    got_kind = "Option<T>" if call_is_option else "Result<T, E>"
                    ret_kind = "Option<T>" if cur_ret_is_option else "Result<T, E>"
                    raise TypeCheckError(
                        f"Cannot use '?' on {got_kind} inside a function returning {ret_kind}",
                        span=Span.from_dict(try_node["span"]),
                        layer="core3",
                    )
                ok_t = _result_ok_type(call_t)
                rid = res_counter[0]
                res_counter[0] += 1
                tmp = f"__try_{rid}"
                tmp_err = f"{tmp}__err"
                cur_env[tmp] = call_t
                cur_env[tmp_err] = "i64"
                res.append(
                    {
                        "node": "AssignStmt",
                        "layer": "core3",
                        "name": tmp,
                        "type": call_t,
                        "value": call_l,
                        "span": copy_span(sp),
                        "tags": ["@no_alloc"],
                    }
                )
                err_then: list[dict[str, Any]] = []
                if debug:
                    err_then.append(
                        _make_stderr_trace(f"[trace] propagated via '?' at {sp['file']}:{sp['line']} in fn {cur_fn_name}\n", sp)
                    )
                for d_stmt in reversed(_all_deferred()):
                    err_then.extend(
                        _expand_struct_stmts(
                            [d_stmt],
                            cur_env,
                            cur_tables,
                            forbid=forbid,
                            cur_ret_type=cur_ret_type,
                            cur_ret_is_option=cur_ret_is_option,
                            cur_fn_name=cur_fn_name,
                        )
                    )
                err_then.append(
                    {
                        "node": "ReturnStmt",
                        "layer": "core3",
                        "span": copy_span(sp),
                        "tags": ["@no_alloc"],
                        "value": {
                            "node": "ResultLit",
                            "layer": "core3",
                            "type": cur_ret_type,
                            "tag": 1,
                            "value": {"node": "VarRef", "layer": "core3", "name": tmp, "type": "i64", "span": copy_span(sp), "tags": []},
                            "span": copy_span(sp),
                            "tags": [],
                        },
                    }
                )
                res.append(
                    {
                        "node": "IfStmt",
                        "layer": "core3",
                        "span": copy_span(sp),
                        "tags": ["@no_alloc"],
                        "cond": {
                            "node": "CmpOp",
                            "layer": "core3",
                            "op": "!=",
                            "type": "bool",
                            "left": {"node": "VarRef", "layer": "core3", "name": tmp_err, "type": "i64", "span": copy_span(sp), "tags": []},
                            "right": {"node": "IntLit", "layer": "core3", "type": "i64", "value": 0, "span": copy_span(sp), "tags": []},
                            "span": copy_span(sp),
                            "tags": [],
                        },
                        "then_body": err_then,
                        "else_body": [],
                    }
                )
                if s["node"] == "AssignStmt":
                    cur_env[s["name"]] = ok_t
                    res.append(
                        {
                            "node": "AssignStmt",
                            "layer": "core3",
                            "name": s["name"],
                            "type": ok_t,
                            "value": {"node": "VarRef", "layer": "core3", "name": tmp, "type": ok_t, "span": copy_span(sp), "tags": []},
                            "span": sp,
                            "tags": copy_tags(s["tags"]),
                        }
                    )
                continue
            if s["node"] == "DeferStmt":
                deferred.append(s["stmt"])
                continue
            if s["node"] == "PrintStmt" and s["value"]["node"] == "StrLit" and "{" in s["value"]["value"]:
                raw_txt = s["value"]["value"]
                interp_exprs = s.get("interp_exprs") or {}
                parts = _split_print_interp(raw_txt, cur_env, interp_exprs)
                if any(is_expr for is_expr, _ in parts):
                    import copy as _copy

                    sp = copy_span(s["span"])
                    for is_expr, part in parts:
                        if not part:
                            continue
                        if is_expr:
                            if part in interp_exprs:
                                val_ast = _copy.deepcopy(interp_exprs[part])
                            else:
                                val_ast = {"node": "VarRef", "layer": "core4", "name": part, "span": copy_span(sp), "tags": []}
                            if _has_if_expr(val_ast):
                                pre_if = []
                                val_ast = _rewrite_if_exprs_in_val(val_ast, pre_if, cur_env, cur_tables, forbid)
                                res.extend(pre_if)
                            p_stmt = _lower_stmt(
                                {
                                    "node": "PrintStmt",
                                    "layer": "core4",
                                    "value": val_ast,
                                    "span": copy_span(sp),
                                    "tags": copy_tags(s["tags"]),
                                },
                                cur_env,
                                fn_sigs,
                                cur_tables,
                                forbid_alloc=forbid,
                            )
                            p_stmt["no_newline"] = True
                            res.append(p_stmt)
                        else:
                            p_stmt = _lower_stmt(
                                {
                                    "node": "PrintStmt",
                                    "layer": "core4",
                                    "value": {"node": "StrLit", "layer": "core4", "type": "[]u8", "value": part, "span": copy_span(sp), "tags": ["@readonly"]},
                                    "span": copy_span(sp),
                                    "tags": copy_tags(s["tags"]),
                                },
                                cur_env,
                                fn_sigs,
                                cur_tables,
                                forbid_alloc=forbid,
                            )
                            p_stmt["no_newline"] = True
                            res.append(p_stmt)
                    # Final newline
                    res.append(
                        _lower_stmt(
                            {
                                "node": "PrintStmt",
                                "layer": "core4",
                                "value": {"node": "StrLit", "layer": "core4", "type": "[]u8", "value": "", "span": copy_span(sp), "tags": ["@readonly"]},
                                "span": copy_span(sp),
                                "tags": copy_tags(s["tags"]),
                            },
                            cur_env,
                            fn_sigs,
                            cur_tables,
                            forbid_alloc=forbid,
                        )
                    )
                    continue
            if s["node"] == "PrintStmt" and _has_if_expr(s["value"]):
                pre_if = []
                s = {**s, "value": _rewrite_if_exprs_in_val(s["value"], pre_if, cur_env, cur_tables, forbid)}
                res.extend(pre_if)
            if s["node"] == "ReturnStmt" and _all_deferred():
                sp = copy_span(s["span"])
                lowered_val = _lower_expr(s["value"], cur_env, fn_sigs, cur_tables)
                if lowered_val.get("type") != "[]u8" and not str(lowered_val.get("type", "")).startswith("Result<"):
                    cur_env["__defer_ret"] = lowered_val["type"]
                    res.append(
                        {
                            "node": "AssignStmt",
                            "layer": "core3",
                            "name": "__defer_ret",
                            "type": lowered_val["type"],
                            "value": lowered_val,
                            "span": copy_span(sp),
                            "tags": ["@no_alloc"],
                        }
                    )
                    _flush_deferred(_all_deferred())
                    res.append(
                        {
                            "node": "ReturnStmt",
                            "layer": "core3",
                            "value": {"node": "VarRef", "layer": "core3", "name": "__defer_ret", "type": lowered_val["type"], "span": copy_span(sp), "tags": []},
                            "span": sp,
                            "tags": copy_tags(s["tags"]),
                        }
                    )
                else:
                    _flush_deferred(_all_deferred())
                    res.append(_lower_stmt(s, cur_env, fn_sigs, cur_tables, forbid_alloc=forbid))
                terminated = True
                continue
            if s["node"] == "ExitStmt" and _all_deferred():
                sp = copy_span(s["span"])
                lowered_code = _lower_expr(s["code"], cur_env, fn_sigs, cur_tables)
                cur_env["__defer_exit"] = lowered_code["type"]
                res.append(
                    {
                        "node": "AssignStmt",
                        "layer": "core3",
                        "name": "__defer_exit",
                        "type": lowered_code["type"],
                        "value": lowered_code,
                        "span": copy_span(sp),
                        "tags": ["@no_alloc"],
                    }
                )
                _flush_deferred(_all_deferred())
                res.append(
                    {
                        "node": "ExitStmt",
                        "layer": "core3",
                        "code": {"node": "VarRef", "layer": "core3", "name": "__defer_exit", "type": lowered_code["type"], "span": copy_span(sp), "tags": []},
                        "span": sp,
                        "tags": copy_tags(s["tags"]),
                    }
                )
                terminated = True
                continue
            if s["node"] == "ForStmt":
                vname = s["var"]
                sp = copy_span(s["span"])
                # Desugar `for i in start..end { body }` into:
                #   i = start - 1
                #   loop i + 1 < end { i = i + 1; body... }
                # So `continue` inside body still increments `i` safely!
                init_stmt = {
                    "node": "AssignStmt",
                    "layer": "core4",
                    "name": vname,
                    "value": {
                        "node": "BinOp",
                        "layer": "core4",
                        "op": "-",
                        "left": s["start"],
                        "right": {"node": "IntLit", "layer": "core4", "type": "i64", "value": 1, "span": copy_span(sp), "tags": []},
                        "span": copy_span(sp),
                        "tags": [],
                    },
                    "span": copy_span(sp),
                    "tags": ["@no_alloc"],
                }
                inc_stmt = {
                    "node": "AssignStmt",
                    "layer": "core4",
                    "name": vname,
                    "value": {
                        "node": "BinOp",
                        "layer": "core4",
                        "op": "+",
                        "left": {"node": "VarRef", "layer": "core4", "name": vname, "span": copy_span(sp), "tags": []},
                        "right": {"node": "IntLit", "layer": "core4", "type": "i64", "value": 1, "span": copy_span(sp), "tags": []},
                        "span": copy_span(sp),
                        "tags": [],
                    },
                    "span": copy_span(sp),
                    "tags": ["@no_alloc"],
                }
                res.append(_lower_stmt(init_stmt, cur_env, fn_sigs, cur_tables, forbid_alloc=forbid))
                loop_env = dict(cur_env)
                lowered_body = [_lower_stmt(inc_stmt, loop_env, fn_sigs, cur_tables, forbid_alloc=forbid)]
                lowered_body.extend(
                    _expand_struct_stmts(
                        s["body"],
                        loop_env,
                        cur_tables,
                        forbid=forbid,
                        cur_ret_type=cur_ret_type,
                        cur_ret_is_option=cur_ret_is_option,
                        cur_fn_name=cur_fn_name,
                        outer_deferred=_all_deferred(),
                    )
                )
                cond = _lower_expr(
                    {
                        "node": "CmpOp",
                        "layer": "core4",
                        "op": "<",
                        "left": {
                            "node": "BinOp",
                            "layer": "core4",
                            "op": "+",
                            "left": {"node": "VarRef", "layer": "core4", "name": vname, "span": copy_span(sp), "tags": []},
                            "right": {"node": "IntLit", "layer": "core4", "type": "i64", "value": 1, "span": copy_span(sp), "tags": []},
                            "span": copy_span(sp),
                            "tags": [],
                        },
                        "right": s["end"],
                        "span": copy_span(sp),
                        "tags": [],
                    },
                    cur_env,
                    fn_sigs,
                    cur_tables,
                )
                res.append(
                    {
                        "node": "LoopStmt",
                        "layer": "core3",
                        "cond": cond,
                        "body": lowered_body,
                        "span": sp,
                        "tags": ["@no_alloc"],
                    }
                )
                continue
            if s["node"] == "AssignStmt" and s["value"]["node"] == "CallExpr" and s["value"]["callee"] in global_structs:
                sname = s["value"]["callee"]
                fields = global_structs[sname]
                args = s["value"]["args"]
                if len(args) != len(fields):
                    raise TypeCheckError(
                        f"Struct '{sname}' expects {len(fields)} field values, got {len(args)}",
                        span=Span.from_dict(s["span"]),
                        layer="core4",
                    )
                cur_env[s["name"]] = sname
                for (fname, ftype), fval in zip(fields, args):
                    flat = f"{s['name']}__{fname}"
                    cur_env[flat] = ftype
                    res.append(
                        _lower_stmt(
                            {
                                "node": "AssignStmt",
                                "layer": "core4",
                                "name": flat,
                                "type": ftype,
                                "value": fval,
                                "span": copy_span(s["span"]),
                                "tags": copy_tags(s["tags"]),
                            },
                            cur_env,
                            fn_sigs,
                            cur_tables,
                            forbid_alloc=forbid,
                        )
                    )
            else:
                res.append(_lower_stmt(s, cur_env, fn_sigs, cur_tables, forbid_alloc=forbid))
        if deferred and not terminated:
            _flush_deferred(deferred)
        return res

    lowered_fns: list[dict[str, Any]] = []
    for fn in active_fns:
        if fn["node"] == "FnDef":
            fn_env: dict[str, str] = {}
            expanded_params: list[dict[str, str]] = []
            for p in fn["params"]:
                if p["type"] in global_structs:
                    fn_env[p["name"]] = p["type"]
                    for fname, ftype in global_structs[p["type"]]:
                        flat = f"{p['name']}__{fname}"
                        fn_env[flat] = ftype
                        expanded_params.append({"name": flat, "type": ftype})
                else:
                    fn_env[p["name"]] = p["type"]
                    expanded_params.append({"name": p["name"], "type": p["type"]})
            fn_tables: dict[str, dict[str, str]] = dict(global_tables)
            forbid = bool(fn.get("explicit_no_alloc", False))
            lowered_fns.append(
                {
                    "node": "FnDef",
                    "layer": "core3",
                    "name": fn["name"],
                    "params": expanded_params,
                    "return_type": fn["return_type"],
                    "span": copy_span(fn["span"]),
                    "tags": copy_tags(fn["tags"]),
                    "body": _expand_struct_stmts(
                        fn["body"],
                        fn_env,
                        fn_tables,
                        forbid=forbid,
                        cur_ret_type=fn["return_type"],
                        cur_ret_is_option=bool(fn.get("is_option_return", False)),
                        cur_fn_name=fn["name"],
                    ),
                }
            )
        elif fn["node"] in ("Core1FnDef", "ExternFnDef"):
            fn_copy = copy.deepcopy(fn)
            fn_copy["layer"] = "core3"
            lowered_fns.append(fn_copy)

    # Always type-check TestDecl blocks (so tests never rot), emit them only in test_mode
    test_decls = [s for s in ir["body"] if s["node"] == "TestDecl"]
    mock_counter = [0]
    test_fn_entries: list[tuple[str, str, dict[str, Any]]] = []
    for tidx, td in enumerate(test_decls):
        t_env: dict[str, str] = {"__test_failed": "i64"}
        t_tables = dict(global_tables)
        t_span = copy_span(td["span"])
        lowered_test_body = _lower_test_stmts(
            td["body"],
            t_env,
            fn_sigs,
            t_tables,
            raw_fns,
            lowered_fns,
            global_tables,
            mock_counter,
            emit_mocks=test_mode,
            expand_fn=_expand_struct_stmts,
        )
        if test_mode:
            t_fn_name = f"__strata_test_{tidx}"
            fn_sigs[t_fn_name] = ([], "i64")
            full_test_body: list[dict[str, Any]] = [
                {
                    "node": "AssignStmt",
                    "layer": "core3",
                    "name": "__test_failed",
                    "type": "i64",
                    "span": copy_span(t_span),
                    "tags": ["@no_alloc"],
                    "value": {"node": "IntLit", "layer": "core3", "type": "i64", "value": 0, "span": copy_span(t_span), "tags": []},
                },
                *lowered_test_body,
                {
                    "node": "ReturnStmt",
                    "layer": "core3",
                    "span": copy_span(t_span),
                    "tags": ["@no_alloc"],
                    "value": {"node": "VarRef", "layer": "core3", "name": "__test_failed", "type": "i64", "span": copy_span(t_span), "tags": []},
                },
            ]
            lowered_fns.append(
                {
                    "node": "FnDef",
                    "layer": "core3",
                    "name": t_fn_name,
                    "params": [],
                    "return_type": "i64",
                    "span": t_span,
                    "tags": [],
                    "body": full_test_body,
                }
            )
            test_fn_entries.append((t_fn_name, td["name"], t_span))

    env: dict[str, str] = {}
    top_tables: dict[str, dict[str, str]] = {"__consts__": global_consts, "__structs__": global_structs}  # type: ignore[dict-item]
    if test_mode:
        # Keep top-level TableDecl / BufDecl arenas, then run all native tests
        runner_body: list[dict[str, Any]] = [
            _lower_stmt(stmt, env, fn_sigs, top_tables)
            for stmt in ir["body"]
            if stmt["node"] in ("TableDecl", "BufDecl")
            or (stmt["node"] == "FieldStore" and stmt.get("is_static_init"))
        ]
        pspan = copy_span(ir["span"])
        runner_body.append(
            {
                "node": "AssignStmt",
                "layer": "core3",
                "name": "__total_failed",
                "type": "i64",
                "span": copy_span(pspan),
                "tags": ["@no_alloc"],
                "value": {"node": "IntLit", "layer": "core3", "type": "i64", "value": 0, "span": copy_span(pspan), "tags": []},
            }
        )
        has_auto_log = "std__log__test_begin" in fn_sigs and "std__log__test_end" in fn_sigs
        for t_fn_name, t_label, t_span in test_fn_entries:
            if has_auto_log:
                runner_body.append(
                    {
                        "node": "ExprStmt",
                        "layer": "core3",
                        "span": copy_span(t_span),
                        "tags": [],
                        "expr": {
                            "node": "CallExpr",
                            "layer": "core3",
                            "callee": "std__log__test_begin",
                            "type": "i64",
                            "args": [],
                            "span": copy_span(t_span),
                            "tags": [],
                        },
                    }
                )
            pass_body: list[dict[str, Any]] = []
            if has_auto_log:
                pass_body.append(
                    {
                        "node": "ExprStmt",
                        "layer": "core3",
                        "span": copy_span(t_span),
                        "tags": [],
                        "expr": {
                            "node": "CallExpr",
                            "layer": "core3",
                            "callee": "std__log__test_end",
                            "type": "i64",
                            "args": [{"node": "IntLit", "layer": "core3", "type": "i64", "value": 1, "span": copy_span(t_span), "tags": []}],
                            "span": copy_span(t_span),
                            "tags": [],
                        },
                    }
                )
            pass_body.append(
                {
                    "node": "PrintStmt",
                    "layer": "core3",
                    "span": copy_span(t_span),
                    "tags": ["@readonly"],
                    "value": {
                        "node": "StrLit",
                        "layer": "core3",
                        "type": "[]u8",
                        "value": f"PASS {t_label}",
                        "span": copy_span(t_span),
                        "tags": ["@readonly"],
                    },
                }
            )
            fail_body: list[dict[str, Any]] = []
            if has_auto_log:
                fail_body.append(
                    {
                        "node": "ExprStmt",
                        "layer": "core3",
                        "span": copy_span(t_span),
                        "tags": [],
                        "expr": {
                            "node": "CallExpr",
                            "layer": "core3",
                            "callee": "std__log__test_end",
                            "type": "i64",
                            "args": [{"node": "IntLit", "layer": "core3", "type": "i64", "value": 0, "span": copy_span(t_span), "tags": []}],
                            "span": copy_span(t_span),
                            "tags": [],
                        },
                    }
                )
            fail_body.extend(
                [
                    {
                        "node": "PrintStmt",
                        "layer": "core3",
                        "span": copy_span(t_span),
                        "tags": ["@readonly"],
                        "value": {
                            "node": "StrLit",
                            "layer": "core3",
                            "type": "[]u8",
                            "value": f"FAIL {t_label}",
                            "span": copy_span(t_span),
                            "tags": ["@readonly"],
                        },
                    },
                    {
                        "node": "AssignStmt",
                        "layer": "core3",
                        "name": "__total_failed",
                        "type": "i64",
                        "span": copy_span(t_span),
                        "tags": ["@no_alloc"],
                        "value": {
                            "node": "BinOp",
                            "layer": "core3",
                            "op": "+",
                            "type": "i64",
                            "left": {"node": "VarRef", "layer": "core3", "name": "__total_failed", "type": "i64", "span": copy_span(t_span), "tags": []},
                            "right": {"node": "IntLit", "layer": "core3", "type": "i64", "value": 1, "span": copy_span(t_span), "tags": []},
                            "span": copy_span(t_span),
                            "tags": [],
                        },
                    },
                ]
            )
            runner_body.append(
                {
                    "node": "IfStmt",
                    "layer": "core3",
                    "span": copy_span(t_span),
                    "tags": ["@no_alloc"],
                    "cond": {
                        "node": "CmpOp",
                        "layer": "core3",
                        "op": "==",
                        "type": "bool",
                        "left": {
                            "node": "CallExpr",
                            "layer": "core3",
                            "callee": t_fn_name,
                            "type": "i64",
                            "args": [],
                            "span": copy_span(t_span),
                            "tags": [],
                        },
                        "right": {"node": "IntLit", "layer": "core3", "type": "i64", "value": 0, "span": copy_span(t_span), "tags": []},
                        "span": copy_span(t_span),
                        "tags": [],
                    },
                    "then_body": pass_body,
                    "else_body": fail_body,
                }
            )
        runner_body.append(
            {
                "node": "ExitStmt",
                "layer": "core3",
                "span": copy_span(pspan),
                "tags": ["@no_alloc"],
                "code": {"node": "VarRef", "layer": "core3", "name": "__total_failed", "type": "i64", "span": copy_span(pspan), "tags": []},
            }
        )
        body = runner_body
    elif bench_mode:
        bench_decls = [s for s in ir["body"] if s["node"] == "BenchDecl"]
        bench_body: list[dict[str, Any]] = [
            _lower_stmt(stmt, env, fn_sigs, top_tables)
            for stmt in ir["body"]
            if stmt["node"] in ("TableDecl", "BufDecl")
        ]
        pspan = copy_span(ir["span"])
        for bidx, bd in enumerate(bench_decls):
            b_span = copy_span(bd["span"])
            b_fn_name = f"__bench_{bidx}"
            b_env: dict[str, str] = {}
            b_tables = dict(global_tables)
            lowered_b = _expand_struct_stmts(bd["body"], b_env, b_tables, cur_fn_name=b_fn_name)
            lowered_b.append(
                {
                    "node": "ReturnStmt",
                    "layer": "core3",
                    "span": copy_span(b_span),
                    "tags": ["@no_alloc"],
                    "value": {"node": "IntLit", "layer": "core3", "type": "i64", "value": 0, "span": copy_span(b_span), "tags": []},
                }
            )
            lowered_fns.append(
                {
                    "node": "FnDef",
                    "layer": "core3",
                    "name": b_fn_name,
                    "params": [],
                    "return_type": "i64",
                    "span": copy_span(b_span),
                    "tags": [],
                    "body": lowered_b,
                }
            )
            # t0 = monotonic_ns(); for i in 0..1000 { __bench_N() }; dt = monotonic_ns() - t0
            bench_body.extend(
                [
                    {
                        "node": "AssignStmt",
                        "layer": "core3",
                        "name": "__bt0",
                        "type": "i64",
                        "span": copy_span(b_span),
                        "tags": ["@no_alloc"],
                        "value": {"node": "SysMonotonicNsExpr", "layer": "core3", "type": "i64", "span": copy_span(b_span), "tags": []},
                    },
                    {
                        "node": "AssignStmt",
                        "layer": "core3",
                        "name": "__bi",
                        "type": "i64",
                        "span": copy_span(b_span),
                        "tags": ["@no_alloc"],
                        "value": {"node": "IntLit", "layer": "core3", "type": "i64", "value": 0, "span": copy_span(b_span), "tags": []},
                    },
                    {
                        "node": "LoopStmt",
                        "layer": "core3",
                        "span": copy_span(b_span),
                        "tags": ["@no_alloc"],
                        "cond": {
                            "node": "CmpOp",
                            "layer": "core3",
                            "op": "<",
                            "type": "bool",
                            "left": {"node": "VarRef", "layer": "core3", "name": "__bi", "type": "i64", "span": copy_span(b_span), "tags": []},
                            "right": {"node": "IntLit", "layer": "core3", "type": "i64", "value": 1000, "span": copy_span(b_span), "tags": []},
                            "span": copy_span(b_span),
                            "tags": [],
                        },
                        "body": [
                            {
                                "node": "ExprStmt",
                                "layer": "core3",
                                "span": copy_span(b_span),
                                "tags": ["@no_alloc"],
                                "expr": {
                                    "node": "CallExpr",
                                    "layer": "core3",
                                    "callee": b_fn_name,
                                    "type": "i64",
                                    "args": [],
                                    "span": copy_span(b_span),
                                    "tags": [],
                                },
                            },
                            {
                                "node": "AssignStmt",
                                "layer": "core3",
                                "name": "__bi",
                                "type": "i64",
                                "span": copy_span(b_span),
                                "tags": ["@no_alloc"],
                                "value": {
                                    "node": "BinOp",
                                    "layer": "core3",
                                    "op": "+",
                                    "type": "i64",
                                    "left": {"node": "VarRef", "layer": "core3", "name": "__bi", "type": "i64", "span": copy_span(b_span), "tags": []},
                                    "right": {"node": "IntLit", "layer": "core3", "type": "i64", "value": 1, "span": copy_span(b_span), "tags": []},
                                    "span": copy_span(b_span),
                                    "tags": [],
                                },
                            },
                        ],
                    },
                    {
                        "node": "AssignStmt",
                        "layer": "core3",
                        "name": "__bdt",
                        "type": "i64",
                        "span": copy_span(b_span),
                        "tags": ["@no_alloc"],
                        "value": {
                            "node": "BinOp",
                            "layer": "core3",
                            "op": "-",
                            "type": "i64",
                            "left": {"node": "SysMonotonicNsExpr", "layer": "core3", "type": "i64", "span": copy_span(b_span), "tags": []},
                            "right": {"node": "VarRef", "layer": "core3", "name": "__bt0", "type": "i64", "span": copy_span(b_span), "tags": []},
                            "span": copy_span(b_span),
                            "tags": [],
                        },
                    },
                    {
                        "node": "FileWriteStmt",
                        "layer": "core3",
                        "fd": {"node": "IntLit", "layer": "core3", "type": "i64", "value": 1, "span": copy_span(b_span), "tags": []},
                        "value": {"node": "StrLit", "layer": "core3", "type": "[]u8", "value": f"BENCH {bd['name']}: ", "span": copy_span(b_span), "tags": ["@readonly"]},
                        "span": copy_span(b_span),
                        "tags": ["@no_alloc"],
                    },
                    {
                        "node": "PrintStmt",
                        "layer": "core3",
                        "no_newline": True,
                        "value": {"node": "VarRef", "layer": "core3", "name": "__bdt", "type": "i64", "span": copy_span(b_span), "tags": []},
                        "span": copy_span(b_span),
                        "tags": ["@no_alloc"],
                    },
                    {
                        "node": "FileWriteStmt",
                        "layer": "core3",
                        "fd": {"node": "IntLit", "layer": "core3", "type": "i64", "value": 1, "span": copy_span(b_span), "tags": []},
                        "value": {"node": "StrLit", "layer": "core3", "type": "[]u8", "value": " ns (1000 iters)\n", "span": copy_span(b_span), "tags": ["@readonly"]},
                        "span": copy_span(b_span),
                        "tags": ["@no_alloc"],
                    },
                ]
            )
        bench_body.append(
            {
                "node": "ExitStmt",
                "layer": "core3",
                "span": copy_span(pspan),
                "tags": ["@no_alloc"],
                "code": {"node": "IntLit", "layer": "core3", "type": "i64", "value": 0, "span": copy_span(pspan), "tags": []},
            }
        )
        body = bench_body
    else:
        # Always type-check BenchDecl blocks even in production builds, then strip them (0 bytes in ELF)
        for bd in (s for s in ir["body"] if s["node"] == "BenchDecl"):
            _expand_struct_stmts(bd["body"], {}, dict(global_tables))
        body = _expand_struct_stmts(ir["body"], env, top_tables)

    # Whole-program BFS tree-shaking: drop unreachable functions and unused global TableDecl/BufDecl
    # (0 bytes emitted and 0 mmap/VirtualAlloc calls for unused imported std.* helpers/buffers).
    if not debug:
        fn_by_name = {fn["name"]: fn for fn in lowered_fns}
        reachable_fns: set[str] = set()
        reachable_arenas: set[str] = set()

        def _scan_refs(obj: Any, found_fns: list[str]) -> None:
            if isinstance(obj, list):
                for it in obj:
                    _scan_refs(it, found_fns)
                return
            if not isinstance(obj, dict):
                return
            nd = obj.get("node")
            if nd in ("CallExpr", "ThreadSpawnExpr"):
                callee = obj.get("callee")
                if isinstance(callee, str) and callee in fn_by_name and callee not in reachable_fns:
                    reachable_fns.add(callee)
                    found_fns.append(callee)
            elif nd == "Call":
                tgt = obj.get("target", "")
                if isinstance(tgt, str) and tgt.startswith(".L_fn_"):
                    cname = tgt[len(".L_fn_") :]
                    if cname in fn_by_name and cname not in reachable_fns:
                        reachable_fns.add(cname)
                        found_fns.append(cname)
            if nd == "VarRef" and isinstance(obj.get("name"), str):
                reachable_arenas.add(obj["name"])
            for k in ("table", "buf", "path_buf", "var"):
                v = obj.get(k)
                if isinstance(v, str):
                    reachable_arenas.add(v)
            for k, v in obj.items():
                if k in ("span", "tags"):
                    continue
                if isinstance(v, (dict, list)):
                    _scan_refs(v, found_fns)

        queue: list[str] = []
        for st in body:
            if st.get("node") in ("TableDecl", "BufDecl"):
                continue
            _scan_refs(st, queue)
        while queue:
            cur_fn = fn_by_name[queue.pop()]
            if cur_fn["node"] == "FnDef":
                _scan_refs(cur_fn["body"], queue)
            elif cur_fn["node"] == "Core1FnDef":
                _scan_refs(cur_fn.get("instructions", []), queue)

        lowered_fns = [fn for fn in lowered_fns if fn["name"] in reachable_fns]
        body = [
            st
            for st in body
            if st.get("node") not in ("TableDecl", "BufDecl") or st["name"] in reachable_arenas
        ]

    out: dict[str, Any] = {
        "node": "Program",
        "layer": "core3",
        "span": copy_span(ir["span"]),
        "tags": copy_tags(ir["tags"]),
        "body": body,
    }
    if lowered_fns:
        out["functions"] = lowered_fns
    validate_ir(out, "core3")
    return out
