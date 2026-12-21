from __future__ import annotations

import json
from typing import Any

from strata.ir.nodes import VALID_LAYERS


def _fmt_span(span: dict[str, Any]) -> str:
    return f"{span['file']}:{span['line']}:{span['col']}"


def _loop_has_soa_load(stmts: list[dict[str, Any]]) -> bool:
    """Return True if a loop body reads a SoA column scalarly without nested loops."""
    for st in stmts:
        k = st.get("node")
        if k == "LoopStmt":
            return False
        stack: list[Any] = [st]
        while stack:
            cur = stack.pop()
            if isinstance(cur, dict):
                if cur.get("node") == "SoALoad":
                    return True
                stack.extend(cur.values())
            elif isinstance(cur, list):
                stack.extend(cur)
    return False


def _fmt_hex_spaced(raw_hex: str) -> str:
    return " ".join(raw_hex[i : i + 2] for i in range(0, len(raw_hex), 2))


def _fmt_str_lit(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)


def _fmt_expr(expr: dict[str, Any], *, typed_const: bool = False) -> str:
    kind = expr["node"]
    if kind in ("IntLit", "IntConst", "FloatLit", "FloatConst"):
        if typed_const:
            return f"{expr['value']}: {expr['type']}"
        return str(expr["value"])
    if kind in ("BoolLit", "BoolConst"):
        return "true" if expr["value"] else "false"
    if kind in ("VarRef", "VarLoad"):
        return expr["name"]
    if kind == "UnaryOp":
        return f"({expr['op']}{_fmt_expr(expr['operand'])})"
    if kind == "BinOp":
        return f"({_fmt_expr(expr['left'])} {expr['op']} {_fmt_expr(expr['right'])})"
    if kind == "CmpOp":
        return f"{_fmt_expr(expr['left'])} {expr['op']} {_fmt_expr(expr['right'])}"
    if kind == "BoolOp":
        return f"({_fmt_expr(expr['left'])} {expr['op']} {_fmt_expr(expr['right'])})"
    if kind == "CallExpr":
        args_s = ", ".join(_fmt_expr(a) for a in expr["args"])
        return f"{expr['callee']}({args_s})"
    if kind == "FieldLoad":
        return f"{expr['table']}.{expr['field']}[{_fmt_expr(expr['index'])}]"
    if kind == "SoALoad":
        return f"{expr['table']}[+{expr['col_offset']} + {_fmt_expr(expr['index'])}*8]"
    if kind == "TableCount":
        rhs = expr["right_const"] if "right_const" in expr else expr["right_field"]
        return f"{expr['table']}.count({expr['left_field']} {expr['op']} {rhs})"
    if kind == "TableSum":
        return f"{expr['table']}.sum({expr['field']})"
    if kind == "SoACount":
        rhs = expr["right_const"] if "right_const" in expr else f"+{expr['right_offset']}"
        return f"soa_count({expr['table']}, +{expr['left_offset']} {expr['op']} {rhs}, rows={expr['rows']})"
    if kind == "SoASum":
        return f"soa_sum({expr['table']}, +{expr['col_offset']}, rows={expr['rows']})"
    return kind


def _render_high_stmts(stmts: list[dict[str, Any]], layer: str, indent: str, lines: list[str]) -> None:
    for stmt in stmts:
        kind = stmt["node"]
        if kind == "ExitStmt":
            lines.append(f"{indent}exit({_fmt_expr(stmt['code'])})  # {_fmt_span(stmt['span'])}")
        elif kind == "PrintStmt":
            val_node = stmt["value"]
            val = _fmt_str_lit(val_node["value"]) if val_node["node"] == "StrLit" else _fmt_expr(val_node)
            lines.append(f"{indent}print({val})  # {_fmt_span(stmt['span'])}")
        elif kind == "AssignStmt":
            if layer == "core3":
                lines.append(
                    f"{indent}{stmt['name']}: {stmt['type']} = {_fmt_expr(stmt['value'])}"
                    f"  # {_fmt_span(stmt['span'])}"
                )
            else:
                lines.append(
                    f"{indent}{stmt['name']} = {_fmt_expr(stmt['value'])}"
                    f"  # {_fmt_span(stmt['span'])}"
                )
        elif kind == "SysExit":
            code = stmt["code"]
            rendered = _fmt_expr(code, typed_const=(code["node"] == "IntConst"))
            lines.append(f"{indent}sys_exit({rendered})  # {_fmt_span(stmt['span'])}")
        elif kind == "SysWrite":
            sl = stmt["slice"]
            data_s = _fmt_str_lit(sl["data"])
            lines.append(
                f"{indent}sys_write({stmt['fd']}, {sl['type']}({data_s}, len={sl['len']}))"
                f"  # {_fmt_span(stmt['span'])}"
            )
        elif kind == "SysWriteInt":
            lines.append(
                f"{indent}sys_write_i64({stmt['fd']}, {_fmt_expr(stmt['value'])})"
                f"  # {_fmt_span(stmt['span'])}"
            )
        elif kind == "VarStore":
            lines.append(
                f"{indent}var {stmt['name']}: {stmt['type']} = {_fmt_expr(stmt['value'])}"
                f"  # {_fmt_span(stmt['span'])}"
            )
        elif kind == "IfStmt":
            lines.append(f"{indent}if {_fmt_expr(stmt['cond'])} {{  # {_fmt_span(stmt['span'])}")
            _render_high_stmts(stmt["then_body"], layer, indent + "  ", lines)
            if stmt["else_body"]:
                lines.append(f"{indent}}} else {{")
                _render_high_stmts(stmt["else_body"], layer, indent + "  ", lines)
            lines.append(f"{indent}}}")
        elif kind == "LoopStmt":
            hint = ""
            if layer == "core2" and _loop_has_soa_load(stmt.get("body", [])):
                hint = "  [hint: consider table.count/sum/min/max for AVX2]"
            lines.append(f"{indent}loop {_fmt_expr(stmt['cond'])} {{  # {_fmt_span(stmt['span'])}{hint}")
            _render_high_stmts(stmt["body"], layer, indent + "  ", lines)
            lines.append(f"{indent}}}")
        elif kind == "ReturnStmt":
            lines.append(f"{indent}return {_fmt_expr(stmt['value'])}  # {_fmt_span(stmt['span'])}")
        elif kind == "TableDecl":
            cols = ", ".join(f"{f['name']}: {f['type']}" for f in stmt["fields"])
            lines.append(f"{indent}table {stmt['name']}[{stmt['rows']}] {{ {cols} }}  # {_fmt_span(stmt['span'])}")
        elif kind == "FieldStore":
            lines.append(
                f"{indent}{stmt['table']}.{stmt['field']}[{_fmt_expr(stmt['index'])}] = {_fmt_expr(stmt['value'])}"
                f"  # {_fmt_span(stmt['span'])}"
            )
        elif kind == "ArenaAlloc":
            lines.append(
                f"{indent}arena_alloc({stmt['name']}, layout={stmt['layout']}, bytes={stmt['total_bytes']})"
                f"  # {_fmt_span(stmt['span'])}"
            )
        elif kind == "ArenaFree":
            lines.append(
                f"{indent}arena_free({stmt['name']}, bytes={stmt['total_bytes']})"
                f"  # {_fmt_span(stmt['span'])}"
            )
        elif kind == "SoAStore":
            lines.append(
                f"{indent}soa_store({stmt['table']}, +{stmt['col_offset']}, {_fmt_expr(stmt['index'])}, {_fmt_expr(stmt['value'])})"
                f"  # {_fmt_span(stmt['span'])}"
            )


def render_layer(ir: dict[str, Any]) -> str:
    layer = ir["layer"]
    lines: list[str] = []

    if layer == "core4":
        lines.append("=== CORE 4 (Ergonomics) ===")
        if ir["tags"]:
            lines.append(" ".join(ir["tags"]))
        _render_high_stmts(ir["body"], "core4", "", lines)
    elif layer == "core3":
        lines.append("=== CORE 3 (Resources) ===")
        if ir["tags"]:
            lines.append(" ".join(ir["tags"]))
        _render_high_stmts(ir["body"], "core3", "", lines)
    elif layer == "core2":
        lines.append("=== CORE 2 (Hardware Anchor) ===")
        if ir["tags"]:
            lines.append(" ".join(ir["tags"]))
        _render_high_stmts(ir["body"], "core2", "", lines)
    elif layer == "core1":
        lines.append(f"=== CORE 1 (Structured Assembly @arch({ir['arch']})) ===")
        if ir["tags"]:
            lines.append(" ".join(ir["tags"]))
        for entry in ir.get("rodata", []):
            raw = bytes.fromhex(entry["bytes"])
            decoded = raw.decode("utf-8", errors="replace")
            lines.append(f"  {entry['label']} = {_fmt_str_lit(decoded)} ({len(raw)} bytes)")
        rendered_insts: list[tuple[str, str]] = []
        for inst in ir["instructions"]:
            kind = inst["node"]
            if kind == "MovImm":
                text = f"{inst['dst']} = {inst['value']}"
            elif kind == "MovSym":
                text = f"{inst['dst']} = &{inst['symbol']}"
            elif kind == "MovReg":
                text = f"{inst['dst']} = {inst['src']}"
            elif kind == "AddReg":
                text = f"{inst['dst']} += {inst['src']}"
            elif kind == "SubReg":
                text = f"{inst['dst']} -= {inst['src']}"
            elif kind == "MulReg":
                text = f"{inst['dst']} *= {inst['src']}"
            elif kind == "NegReg":
                text = f"{inst['dst']} = -{inst['dst']}"
            elif kind == "Cqo":
                text = "cqo"
            elif kind == "IdivReg":
                text = f"idiv {inst['src']}"
            elif kind == "CmpReg":
                text = f"cmp {inst['left']}, {inst['right']}"
            elif kind == "Jcc":
                text = f"{inst['cond']} {inst['target']}"
            elif kind == "Jmp":
                text = f"jmp {inst['target']}"
            elif kind == "Label":
                text = f"{inst['name']}:"
            elif kind == "PushReg":
                text = f"push {inst['reg']}"
            elif kind == "PopReg":
                text = f"pop {inst['reg']}"
            elif kind == "Call":
                text = f"call {inst['target']}"
            elif kind == "Ret":
                text = "ret"
            elif kind == "ShlImm":
                text = f"{inst['dst']} <<= {inst['imm']}"
            elif kind == "SarImm":
                text = f"{inst['dst']} >>= {inst['imm']}"
            elif kind == "LoadMem64":
                text = f"{inst['dst']} = qword [{inst['addr']}]"
            elif kind == "LoadMem64Idx":
                disp = inst.get("disp", 0)
                text = f"{inst['dst']} = qword [{inst['base']} + {inst['index']}*8 + {disp}]"
            elif kind == "StoreMem64":
                text = f"qword [{inst['addr']}] = {inst['src']}"
            elif kind == "StoreMem64Idx":
                disp = inst.get("disp", 0)
                text = f"qword [{inst['base']} + {inst['index']}*8 + {disp}] = {inst['src']}"
            elif kind == "AddMem64Idx":
                disp = inst.get("disp", 0)
                text = f"qword [{inst['base']} + {inst['index']}*8 + {disp}] += {inst['src']}"
            elif kind == "Lea2xImm":
                text = f"{inst['dst']} = {inst['src']}*2 + {inst.get('disp', 0)}"
            elif kind == "StoreByte":
                text = f"byte [{inst['addr']}] = {inst['src']}"
            elif kind == "LoadFrame64":
                text = f"{inst['dst']} = qword [rbp {inst['offset']:+d}]"
            elif kind == "StoreFrame64":
                text = f"qword [rbp {inst['offset']:+d}] = {inst['src']}"
            elif kind == "AddImm":
                text = f"{inst['dst']} += {inst['imm']}"
            elif kind == "SubImm":
                text = f"{inst['dst']} -= {inst['imm']}"
            elif kind == "CmpImm":
                text = f"cmp {inst['dst']}, {inst['imm']}"
            elif kind == "AndImm":
                text = f"{inst['dst']} &= {inst['imm']}"
            elif kind == "OrImm":
                text = f"{inst['dst']} |= {inst['imm']}"
            elif kind == "XorImm":
                text = f"{inst['dst']} ^= {inst['imm']}"
            elif kind == "Avx2ZeroYmm0":
                text = "ymm0 = 0 (vpxor)"
            elif kind == "Avx2LoadYmm":
                text = f"ymm{inst['ymm']} = ymmword [{inst['addr']}]"
            elif kind == "Avx2BroadcastYmm2":
                text = "ymm2 = broadcast64([r9])"
            elif kind == "Avx2CmpYmm":
                text = f"ymm1 = (ymm1 {inst['op']} ymm2)"
            elif kind == "Avx2SubYmm0":
                text = "ymm0 -= ymm1"
            elif kind == "Avx2AddYmm0":
                text = "ymm0 += ymm1"
            elif kind == "Avx2HsumYmm0ToRax":
                text = "rax = hsum(ymm0)"
            elif kind == "Avx2ZeroUpper":
                text = "vzeroupper"
            elif kind == "CpuidHasAvx2":
                text = "rax = cpuid_has_avx2()"
            elif kind == "MovToXmm":
                text = f"xmm{inst['xmm']} = {inst['src']}"
            elif kind == "MovFromXmm":
                text = f"{inst['dst']} = xmm0"
            elif kind == "F64BinOp":
                text = f"xmm0 {inst['op']}= xmm1 (f64)"
            elif kind == "F64Cmp":
                text = "ucomisd xmm0, xmm1"
            elif kind == "Syscall":
                text = "syscall"
            else:
                text = kind
            rendered_insts.append((text, _fmt_span(inst["span"])))
        width = max((len(t) for t, _ in rendered_insts), default=0)
        for text, span_str in rendered_insts:
            lines.append(f"  {text:<{width}}  # {span_str}")
    elif layer == "core0":
        lines.append(f"=== CORE 0 (Machine Code @arch({ir['arch']})) ===")
        if ir["tags"]:
            lines.append(" ".join(ir["tags"]))
        rows = [
            (_fmt_hex_spaced(inst["bytes"]), inst["mnemonic"], _fmt_span(inst["span"]))
            for inst in ir["instructions"]
        ]
        hex_w = max((len(h) for h, _, _ in rows), default=0)
        mnem_w = max((len(m) for _, m, _ in rows), default=0)
        for hex_s, mnem_s, span_s in rows:
            lines.append(f"  {hex_s:<{hex_w}}  ; {mnem_s:<{mnem_w}}  # {span_s}")
        for entry in ir.get("rodata", []):
            lines.append(f"  {entry['label']}: {_fmt_hex_spaced(entry['bytes'])}")
    else:
        raise ValueError(f"Unsupported layer for xray rendering: '{layer}'")

    return "\n".join(lines)


def _collect_error_flow(c4: dict[str, Any]) -> list[str]:
    result_fns = [
        fn for fn in c4.get("functions", [])
        if fn.get("node") == "FnDef" and str(fn.get("return_type", "")).startswith("Result<")
    ]
    if not result_fns:
        return []

    def _walk(obj: Any, errs: list[str], tries: list[str], handled: list[str]) -> None:
        if isinstance(obj, list):
            for it in obj:
                _walk(it, errs, tries, handled)
        elif isinstance(obj, dict):
            k = obj.get("node")
            if k == "ResultErrExpr":
                sp = obj["span"]
                errs.append(f"Err(...) at {sp['file']}:{sp['line']}")
            elif k == "TryExpr":
                sp = obj["span"]
                callee = obj.get("expr", {}).get("callee", "?")
                tries.append(f"propagates via '?' from {callee}() at {sp['file']}:{sp['line']}")
            elif k == "MatchResultStmt":
                sp = obj["span"]
                callee = obj.get("subject", {}).get("callee", "?")
                handled.append(f"handled boundary: match {callee}() at {sp['file']}:{sp['line']}")
            for v in obj.values():
                if isinstance(v, (dict, list)):
                    _walk(v, errs, tries, handled)

    lines = ["[Error Flow Diagnostics]"]
    for fn in result_fns:
        errs: list[str] = []
        tries: list[str] = []
        handled: list[str] = []
        _walk(fn["body"], errs, tries, handled)
        lines.append(
            f"  - fn {fn['name']} -> {fn['return_type']} | ABI: (rax=val/err, rdx=tag) | 0 B heap, 0 .eh_frame"
        )
        for e in errs:
            lines.append(f"    source: {e}")
        for t in tries:
            lines.append(f"    {t}")
        for h in handled:
            lines.append(f"    {h}")
    top_errs: list[str] = []
    top_tries: list[str] = []
    top_handled: list[str] = []
    _walk(c4.get("body", []), top_errs, top_tries, top_handled)
    for h in top_handled:
        lines.append(f"  - {h}")
    return lines


def render_xray_all(layers: dict[str, dict[str, Any]]) -> str:
    sections = [render_layer(layers[name]) for name in VALID_LAYERS if name in layers]
    diags = layers.get("core1", {}).get("simd_diagnostics", [])
    if diags:
        diag_lines = ["[SIMD Diagnostics]"]
        for d in diags:
            if d["vectorized"]:
                status = f"VECTORIZED ({d['isa']} {d['width']}x i64)"
            else:
                status = f"REJECTED ({d['reason']})"
            guarantees = ", ".join(d["guarantees"])
            diag_lines.append(f"  - {d['label']}: {status}")
            diag_lines.append(
                f"    guarantees: {guarantees} | vec_iters={d['vec_iters']}, tail={d['tail_rows']}"
            )
        sections.append("\n".join(diag_lines))
    if "core4" in layers:
        err_lines = _collect_error_flow(layers["core4"])
        if err_lines:
            sections.append("\n".join(err_lines))
    return "\n\n".join(sections) + "\n"
