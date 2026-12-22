from __future__ import annotations

import copy
from typing import Any

from strata.ir.nodes import copy_span, copy_tags
from strata.ir.validator import validate_ir

STDOUT_FD = 1
I64_SIZE = 8


def _make_simd_info(label: str, rows: int, layout: str = "SoA") -> dict[str, Any]:
    if layout != "SoA":
        return {
            "label": label,
            "vectorized": False,
            "isa": "scalar",
            "width": 1,
            "vec_iters": 0,
            "tail_rows": rows,
            "guarantees": ["@readonly", "@bounds_ok"],
            "reason": "AoS layout is non-contiguous per column; transpose explicitly to SoA",
        }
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
    table_layouts: dict[str, tuple[int, str, int, dict[str, int]]],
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
    if kind == "SliceLen":
        vname = expr["var"]
        if vname in table_layouts and table_layouts[vname][1] == "Buf":
            return {
                "node": "IntConst",
                "layer": "core2",
                "type": "i64",
                "value": table_layouts[vname][0],
                "span": copy_span(expr["span"]),
                "tags": copy_tags(expr["tags"]),
            }
        return {
            "node": "VarLoad",
            "layer": "core2",
            "name": f"{vname}__len",
            "type": "i64",
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "SliceIndex":
        vname = expr["var"]
        if vname in table_layouts and table_layouts[vname][1] == "Buf":
            node_b: dict[str, Any] = {
                "node": "LoadByte",
                "layer": "core2",
                "buf": vname,
                "index": _lower_expr(expr["index"], table_layouts),
                "type": "u8",
                "span": copy_span(expr["span"]),
                "tags": copy_tags(expr["tags"]),
            }
            if "__bc__" in table_layouts:
                node_b["bound"] = table_layouts[vname][0]
            return node_b
        return {
            "node": "LoadByte",
            "layer": "core2",
            "base": {
                "node": "VarLoad",
                "layer": "core2",
                "name": vname,
                "type": "i64",
                "span": copy_span(expr["span"]),
                "tags": [],
            },
            "index": _lower_expr(expr["index"], table_layouts),
            "type": "u8",
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "FieldLoad":
        rows, _, stride, cols = table_layouts[expr["table"]]
        col_offset = cols[expr["field"]]
        node_f: dict[str, Any] = {
            "node": "SoALoad",
            "layer": "core2",
            "table": expr["table"],
            "col_offset": col_offset,
            "stride": stride,
            "type": expr["type"],
            "index": _lower_expr(expr["index"], table_layouts),
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
        if "__bc__" in table_layouts:
            node_f["bound"] = rows
        return node_f
    if kind == "TableCount":
        rows, layout, stride, cols = table_layouts[expr["table"]]
        if "right_const" in expr:
            rc = expr["right_const"]
            lbl = f"{expr['table']}.count({expr['left_field']} {expr['op']} {rc})"
            return {
                "node": "SoACount",
                "layer": "core2",
                "table": expr["table"],
                "left_offset": cols[expr["left_field"]],
                "right_const": rc,
                "stride": stride,
                "op": expr["op"],
                "rows": rows,
                "type": expr["type"],
                "simd": _make_simd_info(lbl, rows, layout),
                "span": copy_span(expr["span"]),
                "tags": copy_tags(expr["tags"]),
            }
        lbl = f"{expr['table']}.count({expr['left_field']} {expr['op']} {expr['right_field']})"
        return {
            "node": "SoACount",
            "layer": "core2",
            "table": expr["table"],
            "left_offset": cols[expr["left_field"]],
            "right_offset": cols[expr["right_field"]],
            "stride": stride,
            "op": expr["op"],
            "rows": rows,
            "type": expr["type"],
            "simd": _make_simd_info(lbl, rows, layout),
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind in ("TableSum", "TableMin", "TableMax"):
        rows, layout, stride, cols = table_layouts[expr["table"]]
        op_lbl = {"TableSum": "sum", "TableMin": "min", "TableMax": "max"}[kind]
        node_name = {"TableSum": "SoASum", "TableMin": "SoAMin", "TableMax": "SoAMax"}[kind]
        lbl = f"{expr['table']}.{op_lbl}({expr['field']})"
        return {
            "node": node_name,
            "layer": "core2",
            "table": expr["table"],
            "col_offset": cols[expr["field"]],
            "stride": stride,
            "rows": rows,
            "type": expr["type"],
            "simd": _make_simd_info(lbl, rows, layout),
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "TableFilterSum":
        rows, layout, stride, cols = table_layouts[expr["table"]]
        lbl = f"{expr['table']}.filter({expr['left_field']} {expr['op']} {expr['right_field']}).sum({expr['sum_field']})"
        return {
            "node": "SoAFilterSum",
            "layer": "core2",
            "table": expr["table"],
            "left_offset": cols[expr["left_field"]],
            "op": expr["op"],
            "right_offset": cols[expr["right_field"]],
            "sum_offset": cols[expr["sum_field"]],
            "stride": stride,
            "rows": rows,
            "type": expr["type"],
            "simd": _make_simd_info(lbl, rows, layout),
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "SysTimeExpr":
        return {"node": "SysTime", "layer": "core2", "type": "i64", "span": copy_span(expr["span"]), "tags": copy_tags(expr["tags"])}
    if kind == "SysMonotonicNsExpr":
        return {"node": "SysMonotonicNs", "layer": "core2", "type": "i64", "span": copy_span(expr["span"]), "tags": copy_tags(expr["tags"])}
    if kind == "SysSleepMsExpr":
        return {"node": "SysSleepMs", "layer": "core2", "ms": _lower_expr(expr["ms"], table_layouts), "type": "i64", "span": copy_span(expr["span"]), "tags": copy_tags(expr["tags"])}
    if kind == "SysUiPresentExpr":
        return {
            "node": "SysUiPresent",
            "layer": "core2",
            "fb_ptr": _lower_expr(expr["fb_ptr"], table_layouts),
            "width": _lower_expr(expr["width"], table_layouts),
            "height": _lower_expr(expr["height"], table_layouts),
            "type": "i64",
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "AtomicAddExpr":
        return {"node": "AtomicAdd", "layer": "core2", "ptr": _lower_expr(expr["ptr"], table_layouts), "delta": _lower_expr(expr["delta"], table_layouts), "type": "i64", "span": copy_span(expr["span"]), "tags": copy_tags(expr["tags"])}
    if kind == "AtomicCasExpr":
        return {"node": "AtomicCas", "layer": "core2", "ptr": _lower_expr(expr["ptr"], table_layouts), "expected": _lower_expr(expr["expected"], table_layouts), "desired": _lower_expr(expr["desired"], table_layouts), "type": "i64", "span": copy_span(expr["span"]), "tags": copy_tags(expr["tags"])}
    if kind == "AtomicLoadExpr":
        return {"node": "AtomicLoad", "layer": "core2", "ptr": _lower_expr(expr["ptr"], table_layouts), "type": "i64", "span": copy_span(expr["span"]), "tags": copy_tags(expr["tags"])}
    if kind == "AtomicStoreExpr":
        return {"node": "AtomicStore", "layer": "core2", "ptr": _lower_expr(expr["ptr"], table_layouts), "value": _lower_expr(expr["value"], table_layouts), "type": "i64", "span": copy_span(expr["span"]), "tags": copy_tags(expr["tags"])}
    if kind == "AtomicFenceExpr":
        return {"node": "AtomicFence", "layer": "core2", "type": "i64", "span": copy_span(expr["span"]), "tags": copy_tags(expr["tags"])}
    if kind == "ThreadSpawnExpr":
        return {"node": "ThreadSpawn", "layer": "core2", "callee": expr["callee"], "arg": _lower_expr(expr["arg"], table_layouts), "type": "i64", "span": copy_span(expr["span"]), "tags": copy_tags(expr["tags"])}
    if kind == "ThreadJoinExpr":
        return {"node": "ThreadJoin", "layer": "core2", "handle": _lower_expr(expr["handle"], table_layouts), "type": "i64", "span": copy_span(expr["span"]), "tags": copy_tags(expr["tags"])}
    if kind == "SysSubprocessExpr":
        return {"node": "SysSubprocess", "layer": "core2", "cmd_ptr": _lower_expr(expr["cmd_ptr"], table_layouts), "type": "i64", "span": copy_span(expr["span"]), "tags": copy_tags(expr["tags"])}
    if kind == "SysShmAllocExpr":
        return {"node": "SysShmAlloc", "layer": "core2", "size": _lower_expr(expr["size"], table_layouts), "type": "i64", "span": copy_span(expr["span"]), "tags": copy_tags(expr["tags"])}
    if kind == "SysShmFreeExpr":
        return {"node": "SysShmFree", "layer": "core2", "ptr": _lower_expr(expr["ptr"], table_layouts), "size": _lower_expr(expr["size"], table_layouts), "type": "i64", "span": copy_span(expr["span"]), "tags": copy_tags(expr["tags"])}
    if kind == "SysWxExecExpr":
        return {
            "node": "SysWxExec",
            "layer": "core2",
            "ptr": _lower_expr(expr["ptr"], table_layouts),
            "size": _lower_expr(expr["size"], table_layouts),
            "arg": _lower_expr(expr["arg"], table_layouts),
            "type": "i64",
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "SysTcpListenExpr":
        return {"node": "SysTcpListen", "layer": "core2", "port": _lower_expr(expr["port"], table_layouts), "type": "i64", "span": copy_span(expr["span"]), "tags": copy_tags(expr["tags"])}
    if kind == "SysAcceptExpr":
        return {"node": "SysAccept", "layer": "core2", "fd": _lower_expr(expr["fd"], table_layouts), "type": "i64", "span": copy_span(expr["span"]), "tags": copy_tags(expr["tags"])}
    if kind == "OsPathExpr":
        out_e: dict[str, Any] = {
            "node": "SysPathOp",
            "layer": "core2",
            "op": expr["op"],
            "path": expr["path"],
            "type": "i64",
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
        if "path2" in expr:
            out_e["path2"] = expr["path2"]
        return out_e
    if kind == "OsArgcExpr":
        return {"node": "SysArgc", "layer": "core2", "type": "i64", "span": copy_span(expr["span"]), "tags": copy_tags(expr["tags"])}
    if kind == "SysArgvPtrExpr":
        return {"node": "SysArgvPtr", "layer": "core2", "type": "i64", "span": copy_span(expr["span"]), "tags": copy_tags(expr["tags"])}
    if kind == "FileOpenExpr":
        out_open: dict[str, Any] = {
            "node": "SysOpen",
            "layer": "core2",
            "mode": expr["mode"],
            "type": "i64",
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
        if "path" in expr:
            out_open["path"] = expr["path"]
        elif "path_buf" in expr:
            out_open["path_buf"] = expr["path_buf"]
        else:
            pe = expr["path_expr"]
            out_open["path_ptr"] = {
                "node": "VarLoad",
                "layer": "core2",
                "name": pe["name"],
                "type": "i64",
                "span": copy_span(pe["span"]),
                "tags": [],
            }
        return out_open
    if kind == "FileReadToExpr":
        return {
            "node": "SysReadTo",
            "layer": "core2",
            "in_fd": _lower_expr(expr["in_fd"], table_layouts),
            "out_fd": _lower_expr(expr["out_fd"], table_layouts),
            "type": "i64",
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind in ("FileReadBufExpr", "FileWriteBufExpr"):
        return {
            "node": "SysReadBuf" if kind == "FileReadBufExpr" else "SysWriteBuf",
            "layer": "core2",
            "fd": _lower_expr(expr["fd"], table_layouts),
            "buf": expr["buf"],
            "length": _lower_expr(expr["length"], table_layouts),
            "type": "i64",
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "CallExpr":
        lowered_args: list[dict[str, Any]] = []
        for a in expr["args"]:
            if a.get("type") == "[]u8" and a["node"] == "StrLit":
                raw_len = len(a["value"].encode("utf-8"))
                lowered_args.append(
                    {
                        "node": "SliceConst",
                        "layer": "core2",
                        "type": "[]u8",
                        "data": a["value"],
                        "len": raw_len,
                        "span": copy_span(a["span"]),
                        "tags": ["@readonly"],
                    }
                )
                lowered_args.append(
                    {
                        "node": "IntConst",
                        "layer": "core2",
                        "type": "i64",
                        "value": raw_len,
                        "span": copy_span(a["span"]),
                        "tags": [],
                    }
                )
            elif a.get("type") == "[]u8" and a["node"] == "SliceSub":
                s_e = _lower_expr(a["start"], table_layouts)
                e_e = _lower_expr(a["end"], table_layouts)
                sp = copy_span(a["span"])
                lowered_args.append(
                    {
                        "node": "BinOp",
                        "layer": "core2",
                        "op": "+",
                        "type": "i64",
                        "left": {"node": "VarLoad", "layer": "core2", "name": a["var"], "type": "i64", "span": copy_span(sp), "tags": []},
                        "right": s_e,
                        "span": copy_span(sp),
                        "tags": [],
                    }
                )
                lowered_args.append(
                    {
                        "node": "BinOp",
                        "layer": "core2",
                        "op": "-",
                        "type": "i64",
                        "left": e_e,
                        "right": s_e,
                        "span": copy_span(sp),
                        "tags": [],
                    }
                )
            elif a.get("type") == "[]u8" and a["node"] == "VarRef":
                lowered_args.append(
                    {
                        "node": "VarLoad",
                        "layer": "core2",
                        "name": a["name"],
                        "type": "i64",
                        "span": copy_span(a["span"]),
                        "tags": [],
                    }
                )
                lowered_args.append(
                    {
                        "node": "VarLoad",
                        "layer": "core2",
                        "name": f"{a['name']}__len",
                        "type": "i64",
                        "span": copy_span(a["span"]),
                        "tags": [],
                    }
                )
            else:
                lowered_args.append(_lower_expr(a, table_layouts))
        return {
            "node": "CallExpr",
            "layer": "core2",
            "callee": expr["callee"],
            "type": "[]u8" if str(expr["type"]).startswith("Result<") else expr["type"],
            "args": lowered_args,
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
        if expr.get("operand_type") == "[]u8":
            l_ref, r_ref = expr["left"], expr["right"]
            return {
                "node": "SliceEq",
                "layer": "core2",
                "op": expr["op"],
                "type": "bool",
                "ptr1": {"node": "VarLoad", "layer": "core2", "name": l_ref["name"], "type": "i64", "span": copy_span(l_ref["span"]), "tags": []},
                "len1": {"node": "VarLoad", "layer": "core2", "name": f"{l_ref['name']}__len", "type": "i64", "span": copy_span(l_ref["span"]), "tags": []},
                "ptr2": {"node": "VarLoad", "layer": "core2", "name": r_ref["name"], "type": "i64", "span": copy_span(r_ref["span"]), "tags": []},
                "len2": {"node": "VarLoad", "layer": "core2", "name": f"{r_ref['name']}__len", "type": "i64", "span": copy_span(r_ref["span"]), "tags": []},
                "span": copy_span(expr["span"]),
                "tags": copy_tags(expr["tags"]),
            }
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
    table_layouts: dict[str, tuple[int, str, int, dict[str, int]]],
    allocated_arenas: list[tuple[str, int, dict[str, Any]]],
) -> dict[str, Any]:
    kind = stmt["node"]
    if kind == "TableDecl":
        rows = stmt["rows"]
        fields = stmt["fields"]
        layout = stmt.get("layout", "SoA")
        col_offsets: dict[str, int] = {}
        if layout == "AoS":
            stride = len(fields) * I64_SIZE
            for col_idx, f in enumerate(fields):
                col_offsets[f["name"]] = col_idx * I64_SIZE
        else:
            stride = I64_SIZE
            for col_idx, f in enumerate(fields):
                col_offsets[f["name"]] = col_idx * rows * I64_SIZE
        total_bytes = rows * len(fields) * I64_SIZE
        table_layouts[stmt["name"]] = (rows, layout, stride, col_offsets)
        allocated_arenas.append((stmt["name"], total_bytes, copy_span(stmt["span"])))
        return {
            "node": "ArenaAlloc",
            "layer": "core2",
            "name": stmt["name"],
            "layout": layout,
            "rows": rows,
            "total_bytes": total_bytes,
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
        }
    if kind == "BufDecl":
        size = stmt["size"]
        table_layouts[stmt["name"]] = (size, "Buf", 1, {})
        allocated_arenas.append((stmt["name"], size, copy_span(stmt["span"])))
        return {
            "node": "ArenaAlloc",
            "layer": "core2",
            "name": stmt["name"],
            "layout": "Buf",
            "rows": size,
            "total_bytes": size,
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
        }
    if kind == "BufStore":
        node_bs: dict[str, Any] = {
            "node": "BufStore",
            "layer": "core2",
            "buf": stmt["buf"],
            "index": _lower_expr(stmt["index"], table_layouts),
            "value": _lower_expr(stmt["value"], table_layouts),
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
        }
        if "__bc__" in table_layouts:
            node_bs["bound"] = table_layouts[stmt["buf"]][0]
        return node_bs
    if kind == "FieldStore":
        rows, _, stride, cols = table_layouts[stmt["table"]]
        col_offset = cols[stmt["field"]]
        node_fs: dict[str, Any] = {
            "node": "SoAStore",
            "layer": "core2",
            "table": stmt["table"],
            "col_offset": col_offset,
            "stride": stride,
            "index": _lower_expr(stmt["index"], table_layouts),
            "value": _lower_expr(stmt["value"], table_layouts),
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
        }
        if "__bc__" in table_layouts:
            node_fs["bound"] = rows
        return node_fs
    if kind == "ExitStmt":
        return {
            "node": "SysExit",
            "layer": "core2",
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
            "code": _lower_expr(stmt["code"], table_layouts),
        }
    if kind == "ReturnStmt":
        val = stmt["value"]
        if val.get("node") == "ResultLit":
            return {
                "node": "ReturnSlice",
                "layer": "core2",
                "ptr": _lower_expr(val["value"], table_layouts),
                "length": {
                    "node": "IntConst",
                    "layer": "core2",
                    "type": "i64",
                    "value": int(val["tag"]),
                    "span": copy_span(val["span"]),
                    "tags": [],
                },
                "span": copy_span(stmt["span"]),
                "tags": copy_tags(stmt["tags"]),
            }
        if val.get("type") == "[]u8":
            if val["node"] == "VarRef":
                return {
                    "node": "ReturnSlice",
                    "layer": "core2",
                    "ptr": {"node": "VarLoad", "layer": "core2", "name": val["name"], "type": "i64", "span": copy_span(val["span"]), "tags": []},
                    "length": {"node": "VarLoad", "layer": "core2", "name": f"{val['name']}__len", "type": "i64", "span": copy_span(val["span"]), "tags": []},
                    "span": copy_span(stmt["span"]),
                    "tags": copy_tags(stmt["tags"]),
                }
            if val["node"] == "SliceSub":
                s_e = _lower_expr(val["start"], table_layouts)
                e_e = _lower_expr(val["end"], table_layouts)
                vname = val["var"]
                sp = copy_span(val["span"])
                return {
                    "node": "ReturnSlice",
                    "layer": "core2",
                    "ptr": {
                        "node": "BinOp",
                        "layer": "core2",
                        "op": "+",
                        "type": "i64",
                        "left": {"node": "VarLoad", "layer": "core2", "name": vname, "type": "i64", "span": copy_span(sp), "tags": []},
                        "right": s_e,
                        "span": copy_span(sp),
                        "tags": [],
                    },
                    "length": {
                        "node": "BinOp",
                        "layer": "core2",
                        "op": "-",
                        "type": "i64",
                        "left": e_e,
                        "right": s_e,
                        "span": copy_span(sp),
                        "tags": [],
                    },
                    "span": copy_span(stmt["span"]),
                    "tags": copy_tags(stmt["tags"]),
                }
        return {
            "node": "ReturnStmt",
            "layer": "core2",
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
            "value": _lower_expr(val, table_layouts),
        }
    if kind == "AssignStmt":
        if stmt["type"] == "[]u8" and stmt["value"]["node"] == "StrLit":
            text = stmt["value"]["value"]
            return {
                "node": "SliceStore",
                "layer": "core2",
                "name": stmt["name"],
                "len_name": f"{stmt['name']}__len",
                "data": text,
                "len": len(text.encode("utf-8")),
                "span": copy_span(stmt["span"]),
                "tags": copy_tags(stmt["tags"]),
            }
        if stmt["type"] == "[]u8" and stmt["value"]["node"] == "SliceSub":
            sub = stmt["value"]
            return {
                "node": "SliceSubStore",
                "layer": "core2",
                "name": stmt["name"],
                "len_name": f"{stmt['name']}__len",
                "base": {"node": "VarLoad", "layer": "core2", "name": sub["var"], "type": "i64", "span": copy_span(sub["span"]), "tags": []},
                "start": _lower_expr(sub["start"], table_layouts),
                "end": _lower_expr(sub["end"], table_layouts),
                "span": copy_span(stmt["span"]),
                "tags": copy_tags(stmt["tags"]),
            }
        if stmt["type"] == "[]u8" and stmt["value"]["node"] == "CallExpr":
            return {
                "node": "SliceCallStore",
                "layer": "core2",
                "name": stmt["name"],
                "len_name": f"{stmt['name']}__len",
                "call": _lower_expr(stmt["value"], table_layouts),
                "span": copy_span(stmt["span"]),
                "tags": copy_tags(stmt["tags"]),
            }
        if str(stmt["type"]).startswith("Result<") and stmt["value"]["node"] == "CallExpr":
            return {
                "node": "SliceCallStore",
                "layer": "core2",
                "name": stmt["name"],
                "len_name": f"{stmt['name']}__err",
                "call": _lower_expr(stmt["value"], table_layouts),
                "span": copy_span(stmt["span"]),
                "tags": copy_tags(stmt["tags"]),
            }
        if stmt["type"] == "[]u8" and stmt["value"]["node"] == "OsArgvExpr":
            return {
                "node": "ArgvStore",
                "layer": "core2",
                "name": stmt["name"],
                "len_name": f"{stmt['name']}__len",
                "index": _lower_expr(stmt["value"]["index"], table_layouts),
                "span": copy_span(stmt["span"]),
                "tags": copy_tags(stmt["tags"]),
            }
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
    if kind in ("BreakStmt", "ContinueStmt"):
        return {
            "node": kind,
            "layer": "core2",
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
        }
    if kind == "ExprStmt":
        return {
            "node": "ExprStmt",
            "layer": "core2",
            "expr": _lower_expr(stmt["expr"], table_layouts),
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
        }
    if kind == "OsPathStmt":
        out_s: dict[str, Any] = {
            "node": "SysPathOp",
            "layer": "core2",
            "op": stmt["op"],
            "path": stmt["path"],
            "type": "i64",
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
        }
        if "path2" in stmt:
            out_s["path2"] = stmt["path2"]
        return out_s
    if kind == "FileWriteStmt":
        val_node = stmt["value"]
        fd_node = _lower_expr(stmt["fd"], table_layouts)
        if val_node["node"] == "StrLit":
            text = val_node["value"]
            byte_len = len(text.encode("utf-8"))
            tags = copy_tags(stmt["tags"])
            if "@readonly" not in tags:
                tags.append("@readonly")
            return {
                "node": "SysWrite",
                "layer": "core2",
                "fd_expr": fd_node,
                "no_newline": True,
                "span": copy_span(stmt["span"]),
                "tags": tags,
                "slice": {
                    "node": "SliceConst",
                    "layer": "core2",
                    "type": "[]u8",
                    "data": text,
                    "len": byte_len,
                    "span": copy_span(val_node["span"]),
                    "tags": ["@readonly"],
                },
            }
        if val_node["node"] == "VarRef" and val_node.get("type") == "[]u8":
            return {
                "node": "SysWriteSlice",
                "layer": "core2",
                "fd_expr": fd_node,
                "ptr": {"node": "VarLoad", "layer": "core2", "name": val_node["name"], "type": "i64", "span": copy_span(val_node["span"]), "tags": []},
                "length": {"node": "VarLoad", "layer": "core2", "name": f"{val_node['name']}__len", "type": "i64", "span": copy_span(val_node["span"]), "tags": []},
                "span": copy_span(stmt["span"]),
                "tags": copy_tags(stmt["tags"]),
            }
        return {
            "node": "SysWriteInt",
            "layer": "core2",
            "fd_expr": fd_node,
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
            "value": _lower_expr(val_node, table_layouts),
        }
    if kind == "FileCloseStmt":
        return {
            "node": "SysClose",
            "layer": "core2",
            "fd": _lower_expr(stmt["fd"], table_layouts),
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
        }
    if kind == "PrintStmt":
        val_node = stmt["value"]
        no_nl = bool(stmt.get("no_newline", False))
        if val_node["node"] == "StrLit":
            text_out = val_node["value"] if no_nl else (val_node["value"] + "\n")
            byte_len = len(text_out.encode("utf-8"))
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
                    "data": text_out,
                    "len": byte_len,
                    "span": copy_span(val_node["span"]),
                    "tags": ["@readonly"],
                },
            }
        if val_node["node"] == "VarRef" and val_node.get("type") == "[]u8":
            out_ws: dict[str, Any] = {
                "node": "SysWriteSlice",
                "layer": "core2",
                "fd": STDOUT_FD,
                "ptr": {"node": "VarLoad", "layer": "core2", "name": val_node["name"], "type": "i64", "span": copy_span(val_node["span"]), "tags": []},
                "length": {"node": "VarLoad", "layer": "core2", "name": f"{val_node['name']}__len", "type": "i64", "span": copy_span(val_node["span"]), "tags": []},
                "span": copy_span(stmt["span"]),
                "tags": copy_tags(stmt["tags"]),
            }
            if no_nl:
                out_ws["no_newline"] = True
            return out_ws
        out_wi: dict[str, Any] = {
            "node": "SysWriteInt",
            "layer": "core2",
            "fd": STDOUT_FD,
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
            "value": _lower_expr(val_node, table_layouts),
        }
        if no_nl:
            out_wi["no_newline"] = True
        return out_wi
    raise ValueError(f"Unsupported Core 3 statement node: {kind}")


def lower(ir: dict[str, Any], *, bounds_check: bool = False) -> dict[str, Any]:
    """Lower Core 3 IR to portable Core 2 IR (activates scoped arena & SoA layout lowering)."""
    validate_ir(ir, "core3")
    global_layouts: dict[str, tuple[int, str, int, dict[str, int]]] = {}
    if bounds_check:
        global_layouts["__bc__"] = (1, "Flag", 0, {})
    for stmt in ir["body"]:
        if stmt["node"] == "TableDecl":
            rows = stmt["rows"]
            fields = stmt["fields"]
            layout = stmt.get("layout", "SoA")
            col_offsets: dict[str, int] = {}
            if layout == "AoS":
                stride = len(fields) * I64_SIZE
                for col_idx, f in enumerate(fields):
                    col_offsets[f["name"]] = col_idx * I64_SIZE
            else:
                stride = I64_SIZE
                for col_idx, f in enumerate(fields):
                    col_offsets[f["name"]] = col_idx * rows * I64_SIZE
            global_layouts[stmt["name"]] = (rows, layout, stride, col_offsets)
        elif stmt["node"] == "BufDecl":
            global_layouts[stmt["name"]] = (stmt["size"], "Buf", 1, {})

    lowered_fns: list[dict[str, Any]] = []
    for fn in ir.get("functions", []):
        if fn["node"] == "FnDef":
            fn_layouts: dict[str, tuple[int, str, int, dict[str, int]]] = dict(global_layouts)
            fn_arenas: list[tuple[str, int, dict[str, Any]]] = []
            lowered_params: list[dict[str, str]] = []
            for p in fn["params"]:
                if p["type"] == "[]u8":
                    lowered_params.append({"name": p["name"], "type": "i64"})
                    lowered_params.append({"name": f"{p['name']}__len", "type": "i64"})
                else:
                    lowered_params.append({"name": p["name"], "type": p["type"]})
            lowered_fns.append(
                {
                    "node": "FnDef",
                    "layer": "core2",
                    "name": fn["name"],
                    "params": lowered_params,
                    "return_type": "[]u8" if str(fn["return_type"]).startswith("Result<") else fn["return_type"],
                    "span": copy_span(fn["span"]),
                    "tags": copy_tags(fn["tags"]),
                    "body": [_lower_stmt(s, fn_layouts, fn_arenas) for s in fn["body"]],
                }
            )
        elif fn["node"] in ("Core1FnDef", "ExternFnDef"):
            fn_copy = copy.deepcopy(fn)
            fn_copy["layer"] = "core2"
            lowered_fns.append(fn_copy)

    top_layouts: dict[str, tuple[int, str, int, dict[str, int]]] = {}
    if bounds_check:
        top_layouts["__bc__"] = (1, "Flag", 0, {})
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
        if free_stmts and exit_stmt["code"]["node"] not in ("IntConst", "VarLoad"):
            # Hoist exit expression into a local before freeing scoped arenas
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
