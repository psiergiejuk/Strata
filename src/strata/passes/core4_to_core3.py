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
        lf, rf = expr["left_field"], expr["right_field"]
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
    if kind == "TableSum":
        tname = expr["table"]
        fn = expr["field"]
        if tname not in tables or fn not in tables[tname]:
            raise TypeCheckError(
                f"Invalid table.sum() column '{tname}.{fn}'",
                span=Span.from_dict(expr["span"]),
                layer="core4",
            )
        return {
            "node": "TableSum",
            "layer": "core3",
            "table": tname,
            "field": fn,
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
            pe = _lower_expr(expr["path_expr"], env, fn_sigs, tables)
            if pe["type"] != "[]u8":
                raise TypeCheckError(
                    f"file_open path must be []u8 string, got {pe['type']}",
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
        return {
            "node": "ExprStmt",
            "layer": "core3",
            "expr": _lower_expr(stmt["expr"], env, fn_sigs, tables),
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
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for stmt in stmts:
        kind = stmt["node"]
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
                )
            )
        else:
            out.append(_lower_stmt(stmt, env, fn_sigs, tables))
    return out


def lower(ir: dict[str, Any], *, test_mode: bool = False) -> dict[str, Any]:
    """Lower Core 4 IR to Core 3 IR with static type inference, call checking, and test/mock handling."""
    validate_ir(ir, "core4")
    fn_sigs: dict[str, tuple[list[str], str]] = {}
    raw_fns: dict[str, dict[str, Any]] = {}
    for fn in ir.get("functions", []):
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
        }
    )

    def _has_direct_io(obj: Any) -> bool:
        if isinstance(obj, list):
            return any(_has_direct_io(it) for it in obj)
        if isinstance(obj, dict):
            if obj.get("node") in _IO_NODES:
                return True
            return any(_has_direct_io(v) for v in obj.values())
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

    io_fns: set[str] = {name for name, fn in raw_fns.items() if _has_direct_io(fn["body"])}
    changed = True
    while changed:
        changed = False
        for name, fn in raw_fns.items():
            if name in io_fns:
                continue
            callees: set[str] = set()
            _direct_callees(fn["body"], callees)
            if callees & io_fns:
                io_fns.add(name)
                changed = True

    for name, fn in raw_fns.items():
        if fn.get("explicit_no_io") and name in io_fns:
            raise ContractError(
                f"@no_io function '{name}' performs or calls I/O",
                span=Span.from_dict(fn["span"]),
                layer="core3",
            )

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
    global_tables["__consts__"] = global_consts  # type: ignore[assignment]
    global_tables["__structs__"] = global_structs  # type: ignore[assignment]

    def _expand_struct_stmts(stmts: list[dict[str, Any]], cur_env: dict[str, str], cur_tables: dict[str, Any], *, forbid: bool = False) -> list[dict[str, Any]]:
        import re as _pyre

        res: list[dict[str, Any]] = []
        deferred: list[dict[str, Any]] = []
        terminated = False

        def _flush_deferred() -> None:
            for d_stmt in reversed(deferred):
                res.extend(_expand_struct_stmts([d_stmt], cur_env, cur_tables, forbid=forbid))

        for s in stmts:
            if s["node"] in ("ConstDecl", "StructDecl", "TestDecl"):
                continue
            if s["node"] == "DeferStmt":
                deferred.append(s["stmt"])
                continue
            if s["node"] == "PrintStmt" and s["value"]["node"] == "StrLit" and "{" in s["value"]["value"]:
                raw_txt = s["value"]["value"]
                parts = _pyre.split(r"(\{[A-Za-z_][A-Za-z0-9_]*\})", raw_txt)
                has_var = any(
                    len(p) > 2 and p.startswith("{") and p.endswith("}") and (p[1:-1] in cur_env or p[1:-1] in global_consts)
                    for p in parts
                )
                if has_var:
                    sp = copy_span(s["span"])
                    for part in parts:
                        if not part:
                            continue
                        if part.startswith("{") and part.endswith("}") and (part[1:-1] in cur_env or part[1:-1] in global_consts):
                            vname = part[1:-1]
                            p_stmt = _lower_stmt(
                                {
                                    "node": "PrintStmt",
                                    "layer": "core4",
                                    "value": {"node": "VarRef", "layer": "core4", "name": vname, "span": copy_span(sp), "tags": []},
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
            if s["node"] == "ReturnStmt" and deferred:
                sp = copy_span(s["span"])
                lowered_val = _lower_expr(s["value"], cur_env, fn_sigs, cur_tables)
                if lowered_val.get("type") != "[]u8":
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
                    _flush_deferred()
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
                    _flush_deferred()
                    res.append(_lower_stmt(s, cur_env, fn_sigs, cur_tables, forbid_alloc=forbid))
                terminated = True
                continue
            if s["node"] == "ExitStmt" and deferred:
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
                _flush_deferred()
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
                lowered_body.extend(_expand_struct_stmts(s["body"], loop_env, cur_tables, forbid=forbid))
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
            _flush_deferred()
        return res

    lowered_fns: list[dict[str, Any]] = []
    for fn in ir.get("functions", []):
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
                    "body": _expand_struct_stmts(fn["body"], fn_env, fn_tables, forbid=forbid),
                }
            )
        elif fn["node"] == "Core1FnDef":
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
        for t_fn_name, t_label, t_span in test_fn_entries:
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
                    "then_body": [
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
                    ],
                    "else_body": [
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
                    ],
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
    else:
        body = _expand_struct_stmts(ir["body"], env, top_tables)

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
