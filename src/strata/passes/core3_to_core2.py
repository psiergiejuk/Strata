from __future__ import annotations

import copy
from typing import Any

from strata.ir.nodes import copy_span, copy_tags
from strata.ir.validator import validate_ir

STDOUT_FD = 1
I64_SIZE = 8


def _make_simd_info(label: str, rows: int) -> dict[str, Any]:
    if rows >= 4:
        return {
            "label": label,
            "vectorized": True,
            "isa": "AVX2",
            "width": 4,
            "vec_iters": rows // 4,
            "tail_rows": rows % 4,
            "guarantees": ["@readonly", "@noalias", "@bounds_ok"],
            "reason": "distinct SoA columns, page-aligned mmap arena",
        }
    return {
        "label": label,
        "vectorized": False,
        "isa": "scalar",
        "width": 1,
        "vec_iters": 0,
        "tail_rows": rows,
        "guarantees": ["@readonly", "@noalias", "@bounds_ok"],
        "reason": f"rows={rows} < vector_width(4), using scalar fallback",
    }


def _lower_expr(
    expr: dict[str, Any],
    table_layouts: dict[str, tuple[int, dict[str, int]]],
) -> dict[str, Any]:
    kind = expr["node"]
    if kind == "IntLit":
        return {
            "node": "IntConst",
            "layer": "core2",
            "type": expr["type"],
            "value": expr["value"],
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "FloatLit":
        return {
            "node": "FloatConst",
            "layer": "core2",
            "type": expr["type"],
            "value": expr["value"],
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "BoolLit":
        return {
            "node": "BoolConst",
            "layer": "core2",
            "type": "bool",
            "value": expr["value"],
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "VarRef":
        return {
            "node": "VarLoad",
            "layer": "core2",
            "name": expr["name"],
            "type": expr["type"],
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "FieldLoad":
        _, cols = table_layouts[expr["table"]]
        col_offset = cols[expr["field"]]
        return {
            "node": "SoALoad",
            "layer": "core2",
            "table": expr["table"],
            "col_offset": col_offset,
            "type": expr["type"],
            "index": _lower_expr(expr["index"], table_layouts),
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "TableCount":
        rows, cols = table_layouts[expr["table"]]
        lbl = f"{expr['table']}.count({expr['left_field']} {expr['op']} {expr['right_field']})"
        return {
            "node": "SoACount",
            "layer": "core2",
            "table": expr["table"],
            "left_offset": cols[expr["left_field"]],
            "right_offset": cols[expr["right_field"]],
            "op": expr["op"],
            "rows": rows,
            "type": expr["type"],
            "simd": _make_simd_info(lbl, rows),
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "TableSum":
        rows, cols = table_layouts[expr["table"]]
        lbl = f"{expr['table']}.sum({expr['field']})"
        return {
            "node": "SoASum",
            "layer": "core2",
            "table": expr["table"],
            "col_offset": cols[expr["field"]],
            "rows": rows,
            "type": expr["type"],
            "simd": _make_simd_info(lbl, rows),
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "CallExpr":
        return {
            "node": "CallExpr",
            "layer": "core2",
            "callee": expr["callee"],
            "type": expr["type"],
            "args": [_lower_expr(a, table_layouts) for a in expr["args"]],
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "UnaryOp":
        return {
            "node": "UnaryOp",
            "layer": "core2",
            "op": expr["op"],
            "type": expr["type"],
            "operand": _lower_expr(expr["operand"], table_layouts),
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "BinOp":
        return {
            "node": "BinOp",
            "layer": "core2",
            "op": expr["op"],
            "type": expr["type"],
            "left": _lower_expr(expr["left"], table_layouts),
            "right": _lower_expr(expr["right"], table_layouts),
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "CmpOp":
        return {
            "node": "CmpOp",
            "layer": "core2",
            "op": expr["op"],
            "type": expr["type"],
            "operand_type": expr.get("operand_type", "i64"),
            "left": _lower_expr(expr["left"], table_layouts),
            "right": _lower_expr(expr["right"], table_layouts),
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "BoolOp":
        return {
            "node": "BoolOp",
            "layer": "core2",
            "op": expr["op"],
            "type": expr["type"],
            "left": _lower_expr(expr["left"], table_layouts),
            "right": _lower_expr(expr["right"], table_layouts),
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    raise ValueError(f"Unsupported Core 3 expression node: {kind}")


def _lower_stmt(
    stmt: dict[str, Any],
    table_layouts: dict[str, tuple[int, dict[str, int]]],
    allocated_arenas: list[tuple[str, int, dict[str, Any]]],
) -> dict[str, Any]:
    kind = stmt["node"]
    if kind == "TableDecl":
        rows = stmt["rows"]
        fields = stmt["fields"]
        col_offsets: dict[str, int] = {}
        for col_idx, f in enumerate(fields):
            col_offsets[f["name"]] = col_idx * rows * I64_SIZE
        total_bytes = rows * len(fields) * I64_SIZE
        table_layouts[stmt["name"]] = (rows, col_offsets)
        allocated_arenas.append((stmt["name"], total_bytes, copy_span(stmt["span"])))
        return {
            "node": "ArenaAlloc",
            "layer": "core2",
            "name": stmt["name"],
            "layout": "SoA",
            "rows": rows,
            "total_bytes": total_bytes,
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
        }
    if kind == "FieldStore":
        _, cols = table_layouts[stmt["table"]]
        col_offset = cols[stmt["field"]]
        return {
            "node": "SoAStore",
            "layer": "core2",
            "table": stmt["table"],
            "col_offset": col_offset,
            "index": _lower_expr(stmt["index"], table_layouts),
            "value": _lower_expr(stmt["value"], table_layouts),
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
        }
    if kind == "ExitStmt":
        return {
            "node": "SysExit",
            "layer": "core2",
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
            "code": _lower_expr(stmt["code"], table_layouts),
        }
    if kind == "ReturnStmt":
        return {
            "node": "ReturnStmt",
            "layer": "core2",
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
            "value": _lower_expr(stmt["value"], table_layouts),
        }
    if kind == "AssignStmt":
        return {
            "node": "VarStore",
            "layer": "core2",
            "name": stmt["name"],
            "type": stmt["type"],
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
            "value": _lower_expr(stmt["value"], table_layouts),
        }
    if kind == "IfStmt":
        return {
            "node": "IfStmt",
            "layer": "core2",
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
            "cond": _lower_expr(stmt["cond"], table_layouts),
            "then_body": [_lower_stmt(s, table_layouts, allocated_arenas) for s in stmt["then_body"]],
            "else_body": [_lower_stmt(s, table_layouts, allocated_arenas) for s in stmt["else_body"]],
        }
    if kind == "LoopStmt":
        return {
            "node": "LoopStmt",
            "layer": "core2",
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
            "cond": _lower_expr(stmt["cond"], table_layouts),
            "body": [_lower_stmt(s, table_layouts, allocated_arenas) for s in stmt["body"]],
        }
    if kind == "PrintStmt":
        val_node = stmt["value"]
        if val_node["node"] == "StrLit":
            text_with_nl = val_node["value"] + "\n"
            byte_len = len(text_with_nl.encode("utf-8"))
            tags = copy_tags(stmt["tags"])
            if "@readonly" not in tags:
                tags.append("@readonly")
            return {
                "node": "SysWrite",
                "layer": "core2",
                "fd": STDOUT_FD,
                "span": copy_span(stmt["span"]),
                "tags": tags,
                "slice": {
                    "node": "SliceConst",
                    "layer": "core2",
                    "type": "[]u8",
                    "data": text_with_nl,
                    "len": byte_len,
                    "span": copy_span(val_node["span"]),
                    "tags": ["@readonly"],
                },
            }
        return {
            "node": "SysWriteInt",
            "layer": "core2",
            "fd": STDOUT_FD,
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
            "value": _lower_expr(val_node, table_layouts),
        }
    raise ValueError(f"Unsupported Core 3 statement node: {kind}")


def lower(ir: dict[str, Any]) -> dict[str, Any]:
    """Lower Core 3 IR to portable Core 2 IR (activates scoped arena & SoA layout lowering)."""
    validate_ir(ir, "core3")
    lowered_fns: list[dict[str, Any]] = []
    for fn in ir.get("functions", []):
        if fn["node"] == "FnDef":
            fn_layouts: dict[str, dict[str, int]] = {}
            fn_arenas: list[tuple[str, int, dict[str, Any]]] = []
            lowered_fns.append(
                {
                    "node": "FnDef",
                    "layer": "core2",
                    "name": fn["name"],
                    "params": [{"name": p["name"], "type": p["type"]} for p in fn["params"]],
                    "return_type": fn["return_type"],
                    "span": copy_span(fn["span"]),
                    "tags": copy_tags(fn["tags"]),
                    "body": [_lower_stmt(s, fn_layouts, fn_arenas) for s in fn["body"]],
                }
            )
        elif fn["node"] == "Core1FnDef":
            fn_copy = copy.deepcopy(fn)
            fn_copy["layer"] = "core2"
            lowered_fns.append(fn_copy)

    top_layouts: dict[str, dict[str, int]] = {}
    top_arenas: list[tuple[str, int, dict[str, Any]]] = []
    body = [_lower_stmt(stmt, top_layouts, top_arenas) for stmt in ir["body"]]

    # Core 3 scoped arena policy: insert deterministic ArenaFree before program exit
    free_stmts = [
        {
            "node": "ArenaFree",
            "layer": "core2",
            "name": name,
            "total_bytes": total_bytes,
            "span": copy_span(span),
            "tags": ["@no_alloc"],
        }
        for name, total_bytes, span in reversed(top_arenas)
    ]

    if body and body[-1]["node"] == "SysExit":
        exit_stmt = body.pop()
        if free_stmts and exit_stmt["code"]["node"] in ("SoACount", "SoASum"):
            # Hoist table pipeline result into a local before freeing the scoped arena
            body.append(
                {
                    "node": "VarStore",
                    "layer": "core2",
                    "name": "__exit_code",
                    "type": "i64",
                    "span": copy_span(exit_stmt["span"]),
                    "tags": ["@no_alloc"],
                    "value": exit_stmt["code"],
                }
            )
            exit_stmt = {
                "node": "SysExit",
                "layer": "core2",
                "span": copy_span(exit_stmt["span"]),
                "tags": copy_tags(exit_stmt["tags"]),
                "code": {
                    "node": "VarLoad",
                    "layer": "core2",
                    "name": "__exit_code",
                    "type": "i64",
                    "span": copy_span(exit_stmt["code"]["span"]),
                    "tags": [],
                },
            }
        body.extend(free_stmts)
        body.append(exit_stmt)
    else:
        body.extend(free_stmts)
        prog_span = copy_span(ir["span"])
        body.append(
            {
                "node": "SysExit",
                "layer": "core2",
                "span": prog_span,
                "tags": ["@no_alloc"],
                "code": {
                    "node": "IntConst",
                    "layer": "core2",
                    "type": "i64",
                    "value": 0,
                    "span": copy_span(ir["span"]),
                    "tags": [],
                },
            }
        )

    out: dict[str, Any] = {
        "node": "Program",
        "layer": "core2",
        "span": copy_span(ir["span"]),
        "tags": copy_tags(ir["tags"]),
        "body": body,
    }
    if lowered_fns:
        out["functions"] = lowered_fns
    validate_ir(out, "core2")
    return out
