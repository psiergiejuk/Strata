from __future__ import annotations

from typing import Any

from strata.ir.nodes import FLOAT_TYPES, INT_TYPES, SCALAR_TYPES, SIMD_REGISTERS, SUPPORTED_ARCHS, VALID_LAYERS, VALUE_TYPES, X86_64_REGISTERS
from strata.ir.span import IRValidationError, LayerBoundaryError

ALLOWED_NODES_BY_LAYER: dict[str, frozenset[str]] = {
    "core4": frozenset(
        {
            "Program",
            "ImportStmt",
            "FnDef",
            "Core1FnDef",
            "ExternFnDef",
            "ConstDecl",
            "TestDecl",
            "AssertStmt",
            "MockScope",
            "DeferStmt",
            "StructDecl",
            "TableDecl",
            "BufDecl",
            "BufStore",
            "FieldStore",
            "ExitStmt",
            "PrintStmt",
            "FileWriteStmt",
            "FileCloseStmt",
            "OsPathStmt",
            "ExprStmt",
            "AssignStmt",
            "ReturnStmt",
            "IfStmt",
            "MatchStmt",
            "LoopStmt",
            "ForStmt",
            "BreakStmt",
            "ContinueStmt",
            "IntLit",
            "FloatLit",
            "BoolLit",
            "StrLit",
            "VarRef",
            "FieldLoad",
            "SliceLen",
            "SliceIndex",
            "SliceSub",
            "TableCount",
            "TableSum",
            "TableMin",
            "TableMax",
            "TableFilterSum",
            "BinOp",
            "UnaryOp",
            "CmpOp",
            "BoolOp",
            "CallExpr",
            "FileOpenExpr",
            "FileReadToExpr",
            "FileReadBufExpr",
            "FileWriteBufExpr",
            "OsPathExpr",
            "OsArgcExpr",
            "SysArgvPtrExpr",
            "OsArgvExpr",
            "SysTimeExpr",
            "SysMonotonicNsExpr",
            "SysSleepMsExpr",
            "SysUiPresentExpr",
            "AtomicAddExpr",
            "AtomicCasExpr",
            "AtomicLoadExpr",
            "AtomicStoreExpr",
            "AtomicFenceExpr",
            "ThreadSpawnExpr",
            "ThreadJoinExpr",
            "SysSubprocessExpr",
            "SysShmAllocExpr",
            "SysShmFreeExpr",
            "SysWxExecExpr",
            "SysTcpListenExpr",
            "SysAcceptExpr",
            "EnumDecl",
            "BenchDecl",
            "ResultOkExpr",
            "ResultErrExpr",
            "TryExpr",
            "IfExpr",
            "MatchResultStmt",
        }
    ),
    "core3": frozenset(
        {
            "Program",
            "ImportStmt",
            "FnDef",
            "Core1FnDef",
            "ExternFnDef",
            "TableDecl",
            "BufDecl",
            "BufStore",
            "FieldStore",
            "ExitStmt",
            "PrintStmt",
            "FileWriteStmt",
            "FileCloseStmt",
            "OsPathStmt",
            "ExprStmt",
            "AssignStmt",
            "ReturnStmt",
            "IfStmt",
            "MatchStmt",
            "LoopStmt",
            "BreakStmt",
            "ContinueStmt",
            "IntLit",
            "FloatLit",
            "BoolLit",
            "StrLit",
            "VarRef",
            "FieldLoad",
            "SliceLen",
            "SliceIndex",
            "SliceSub",
            "TableCount",
            "TableSum",
            "TableMin",
            "TableMax",
            "TableFilterSum",
            "BinOp",
            "UnaryOp",
            "CmpOp",
            "BoolOp",
            "CallExpr",
            "FileOpenExpr",
            "FileReadToExpr",
            "FileReadBufExpr",
            "FileWriteBufExpr",
            "OsPathExpr",
            "OsArgcExpr",
            "SysArgvPtrExpr",
            "OsArgvExpr",
            "SysTimeExpr",
            "SysMonotonicNsExpr",
            "SysSleepMsExpr",
            "SysUiPresentExpr",
            "AtomicAddExpr",
            "AtomicCasExpr",
            "AtomicLoadExpr",
            "AtomicStoreExpr",
            "AtomicFenceExpr",
            "ThreadSpawnExpr",
            "ThreadJoinExpr",
            "SysSubprocessExpr",
            "SysShmAllocExpr",
            "SysShmFreeExpr",
            "SysWxExecExpr",
            "SysTcpListenExpr",
            "SysAcceptExpr",
            "ResultLit",
        }
    ),
    "core2": frozenset(
        {
            "Program",
            "ImportStmt",
            "FnDef",
            "Core1FnDef",
            "ExternFnDef",
            "ArenaAlloc",
            "ArenaFree",
            "SoAStore",
            "BufStore",
            "SysExit",
            "SysWrite",
            "SysWriteInt",
            "SysWriteSlice",
            "SysClose",
            "SysOpen",
            "SysReadTo",
            "SysReadBuf",
            "SysWriteBuf",
            "SysPathOp",
            "SysArgc",
            "SysArgvPtr",
            "ArgvStore",
            "SysTime",
            "SysMonotonicNs",
            "SysSleepMs",
            "SysUiPresent",
            "AtomicAdd",
            "AtomicCas",
            "AtomicLoad",
            "AtomicStore",
            "AtomicFence",
            "ThreadSpawn",
            "ThreadJoin",
            "SysSubprocess",
            "SysShmAlloc",
            "SysShmFree",
            "SysWxExec",
            "SysTcpListen",
            "SysAccept",
            "ExprStmt",
            "SliceStore",
            "SliceSubStore",
            "SliceCallStore",
            "ReturnSlice",
            "LoadByte",
            "SliceEq",
            "VarStore",
            "ReturnStmt",
            "IfStmt",
            "LoopStmt",
            "BreakStmt",
            "ContinueStmt",
            "IntConst",
            "FloatConst",
            "BoolConst",
            "SliceConst",
            "VarLoad",
            "SoALoad",
            "SoACount",
            "SoASum",
            "SoAMin",
            "SoAMax",
            "SoAFilterSum",
            "BinOp",
            "UnaryOp",
            "CmpOp",
            "BoolOp",
            "CallExpr",
        }
    ),
    "core1": frozenset(
        {
            "Module",
            "MovImm",
            "MovSym",
            "MovReg",
            "AddReg",
            "SubReg",
            "MulReg",
            "NegReg",
            "Cqo",
            "IdivReg",
            "AndReg",
            "OrReg",
            "XorReg",
            "ShlCl",
            "SarCl",
            "ShlImm",
            "SarImm",
            "AddImm",
            "SubImm",
            "CmpImm",
            "AndImm",
            "OrImm",
            "XorImm",
            "LoadMem64",
            "LoadMem64Idx",
            "LoadMemByte",
            "StoreMem64",
            "StoreMem64Idx",
            "AddMem64Idx",
            "Lea2xImm",
            "LockXaddMem64",
            "LockCmpxchgMem64",
            "Mfence",
            "CallReg",
            "LoadFrame64",
            "StoreFrame64",
            "StoreByte",
            "Avx2ZeroYmm0",
            "Avx2LoadYmm",
            "Avx2BroadcastYmm2",
            "Avx2CmpYmm",
            "Avx2SubYmm0",
            "Avx2AddYmm0",
            "Avx2HsumYmm0ToRax",
            "Avx2ZeroUpper",
            "CpuidHasAvx2",
            "MovToXmm",
            "MovFromXmm",
            "F64BinOp",
            "F64Cmp",
            "CmpReg",
            "Jcc",
            "Jmp",
            "Label",
            "PushReg",
            "PopReg",
            "Call",
            "CallIndirectSym",
            "StoreRspZero",
            "Ret",
            "Syscall",
        }
    ),
    "core0": frozenset({"MachineCode", "EncodedInst"}),
}

FORBIDDEN_FIELDS_BY_LAYER: dict[str, frozenset[str]] = {
    "core4": frozenset({"arch", "dst", "src", "bytes", "mnemonic", "rodata", "symbol", "target"}),
    "core3": frozenset({"arch", "dst", "src", "bytes", "mnemonic", "rodata", "symbol", "target"}),
    "core2": frozenset({"arch", "dst", "src", "bytes", "mnemonic", "rodata", "symbol", "target"}),
    "core1": frozenset({"bytes", "mnemonic"}),
    "core0": frozenset({"body", "dst", "src", "symbol", "target"}),
}

VALID_BINOPS: frozenset[str] = frozenset({"+", "-", "*", "/", "%", "&", "|", "^", "<<", ">>"})
VALID_UNARYOPS: frozenset[str] = frozenset({"-"})
VALID_CMPOPS: frozenset[str] = frozenset({"==", "!=", "<", "<=", ">", ">="})
VALID_JCC_CONDS: frozenset[str] = frozenset({"je", "jne", "jl", "jle", "jg", "jge", "jb", "jbe", "ja", "jae"})
ELF_MAGIC_HEX = "7f454c46"


def _validate_span(node: dict[str, Any], expected_layer: str) -> None:
    span = node.get("span")
    if not isinstance(span, dict):
        raise IRValidationError("IR node missing valid 'span' dict", layer=expected_layer)
    file_val = span.get("file")
    line_val = span.get("line")
    col_val = span.get("col")
    if not isinstance(file_val, str) or not file_val:
        raise IRValidationError("Span 'file' must be a non-empty string", layer=expected_layer)
    if not isinstance(line_val, int) or isinstance(line_val, bool) or line_val < 1:
        raise IRValidationError("Span 'line' must be an int >= 1", layer=expected_layer)
    if not isinstance(col_val, int) or isinstance(col_val, bool) or col_val < 1:
        raise IRValidationError("Span 'col' must be an int >= 1", layer=expected_layer)


def _validate_tags(node: dict[str, Any], expected_layer: str) -> None:
    tags = node.get("tags")
    if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
        raise IRValidationError("IR node must have 'tags' as list[str]", layer=expected_layer)


def _validate_rodata(rodata: Any, expected_layer: str) -> set[str]:
    if not isinstance(rodata, list):
        raise IRValidationError("'rodata' must be a list", layer=expected_layer)
    labels: set[str] = set()
    for entry in rodata:
        if not isinstance(entry, dict):
            raise IRValidationError("rodata entry must be a dict", layer=expected_layer)
        label = entry.get("label")
        if not isinstance(label, str) or not label:
            raise IRValidationError("rodata entry 'label' must be a non-empty string", layer=expected_layer)
        raw_hex = entry.get("bytes")
        if not isinstance(raw_hex, str):
            raise IRValidationError("rodata entry 'bytes' must be a hex string", layer=expected_layer)
        try:
            bytes.fromhex(raw_hex)
        except ValueError as exc:
            raise IRValidationError("rodata entry 'bytes' must be valid hex", layer=expected_layer) from exc
        _validate_span(entry, expected_layer)
        labels.add(label)
    return labels


def _validate_reg(reg: Any, field: str, expected_layer: str) -> None:
    if not isinstance(reg, str) or reg not in X86_64_REGISTERS:
        raise LayerBoundaryError(
            f"Invalid x86_64 register '{reg}' in '{field}' for {expected_layer}",
            layer=expected_layer,
        )


def _validate_clobber_reg(reg: Any, field: str, expected_layer: str) -> None:
    if not isinstance(reg, str) or reg not in (X86_64_REGISTERS | SIMD_REGISTERS):
        raise LayerBoundaryError(
            f"Invalid x86_64/SIMD register '{reg}' in '{field}' for {expected_layer}",
            layer=expected_layer,
        )


def _validate_params(params: Any, expected_layer: str) -> None:
    if not isinstance(params, list):
        raise IRValidationError("'params' must be a list", layer=expected_layer)
    for p in params:
        if not isinstance(p, dict) or not isinstance(p.get("name"), str) or not p["name"]:
            raise IRValidationError("Parameter must be a dict with non-empty 'name'", layer=expected_layer)
        if expected_layer in ("core3", "core2") and p.get("type") not in VALUE_TYPES:
            raise IRValidationError("Materialized parameter must have a valid type", layer=expected_layer)


def validate_clobbers(fn_node: dict[str, Any]) -> None:
    """Verify that every register written in a Core1FnDef is declared in clobbers(...)."""
    clobbers = fn_node.get("clobbers")
    if not isinstance(clobbers, list):
        raise IRValidationError("Core1FnDef 'clobbers' must be a list", layer="core1")
    for reg in clobbers:
        _validate_clobber_reg(reg, "clobbers", "core1")
    allowed = set(clobbers)
    for inst in fn_node.get("instructions", []):
        kind = inst.get("node")
        written: list[str] = []
        if kind in (
            "MovImm",
            "MovSym",
            "MovReg",
            "AddReg",
            "SubReg",
            "MulReg",
            "NegReg",
            "AndReg",
            "OrReg",
            "XorReg",
            "ShlCl",
            "SarCl",
            "AddImm",
            "SubImm",
            "AndImm",
            "OrImm",
            "XorImm",
            "ShlImm",
            "SarImm",
            "LoadMem64",
            "LoadMem64Idx",
            "LoadMemByte",
            "LoadFrame64",
            "Lea2xImm",
            "MovFromXmm",
        ):
            written.append(inst["dst"])
        elif kind == "PopReg":
            written.append(inst["reg"])
        elif kind == "Cqo":
            written.append("rdx")
        elif kind == "IdivReg":
            written.extend(["rax", "rdx"])
        elif kind == "Syscall":
            written.extend(["rax", "rcx", "r11"])
        elif kind == "LockXaddMem64":
            written.append(inst["reg"])
        elif kind in ("LockCmpxchgMem64", "Avx2HsumYmm0ToRax"):
            written.append("rax")
        elif kind == "MovToXmm":
            written.append(f"xmm{inst['xmm']}")
        elif kind in ("Avx2ZeroYmm0", "Avx2AddYmm0", "Avx2SubYmm0"):
            written.append("ymm0")
        elif kind == "Avx2LoadYmm":
            written.append(f"ymm{inst['ymm']}")
        elif kind == "Avx2BroadcastYmm2":
            written.append("ymm2")
        elif kind == "Avx2CmpYmm":
            written.append("ymm1")
        elif kind in ("Call", "CallReg", "CallIndirectSym"):
            written.extend(["rax", "rcx", "rdx", "rsi", "rdi", "r8", "r9", "r10", "r11"])
        for reg in written:
            if reg not in allowed:
                raise LayerBoundaryError(
                    f"core1 fn '{fn_node.get('name')}' modifies register '{reg}' "
                    f"which is not declared in clobbers({', '.join(clobbers)})",
                    layer="core1",
                )


def _validate_node(
    node: Any,
    expected_layer: str,
    *,
    rodata_labels: set[str] | None = None,
    code_labels: set[str] | None = None,
) -> None:
    if not isinstance(node, dict):
        raise IRValidationError("IR node must be a dict", layer=expected_layer)

    layer = node.get("layer")
    if layer != expected_layer:
        raise LayerBoundaryError(
            f"Layer mismatch: expected '{expected_layer}', got '{layer}'",
            layer=expected_layer,
        )

    node_kind = node.get("node")
    if not isinstance(node_kind, str) or node_kind not in ALLOWED_NODES_BY_LAYER[expected_layer]:
        raise LayerBoundaryError(
            f"Node '{node_kind}' is forbidden in layer '{expected_layer}'",
            layer=expected_layer,
        )

    forbidden = FORBIDDEN_FIELDS_BY_LAYER[expected_layer]
    for field in forbidden:
        # Single-module descent carrier Core1FnDef explicitly carries target `arch`
        if node_kind == "Core1FnDef" and field == "arch":
            continue
        if field in node:
            raise LayerBoundaryError(
                f"Field '{field}' is forbidden in layer '{expected_layer}'",
                layer=expected_layer,
            )

    _validate_span(node, expected_layer)
    _validate_tags(node, expected_layer)

    if expected_layer in ("core4", "core3"):
        _validate_high_node(node, expected_layer)
    elif expected_layer == "core2":
        _validate_core2_node(node)
    elif expected_layer == "core1":
        _validate_core1_node(node, rodata_labels=rodata_labels, code_labels=code_labels)
    elif expected_layer == "core0":
        _validate_core0_node(node)


def _validate_stmt_list(stmts: Any, field: str, expected_layer: str) -> None:
    if not isinstance(stmts, list):
        raise IRValidationError(f"'{field}' must be a list", layer=expected_layer)
    for stmt in stmts:
        _validate_node(stmt, expected_layer)


def _validate_core1_fn_def(node: dict[str, Any], expected_layer: str) -> None:
    if node.get("arch") not in SUPPORTED_ARCHS:
        raise LayerBoundaryError(f"Unsupported Core1FnDef arch '{node.get('arch')}'", layer=expected_layer)
    if not isinstance(node.get("name"), str) or not node["name"]:
        raise IRValidationError("Core1FnDef 'name' must be a non-empty string", layer=expected_layer)
    _validate_params(node.get("params"), expected_layer)
    insts = node.get("instructions")
    if not isinstance(insts, list):
        raise IRValidationError("Core1FnDef 'instructions' must be a list", layer=expected_layer)
    c_labels = {
        i["name"] for i in insts if isinstance(i, dict) and i.get("node") == "Label" and isinstance(i.get("name"), str)
    }
    for inst in insts:
        _validate_node(inst, "core1", code_labels=c_labels)


def _validate_high_node(node: dict[str, Any], expected_layer: str) -> None:
    kind = node["node"]
    if kind == "Program":
        if "imports" in node:
            _validate_stmt_list(node["imports"], "imports", expected_layer)
        if "functions" in node:
            _validate_stmt_list(node["functions"], "functions", expected_layer)
        _validate_stmt_list(node.get("body"), "body", expected_layer)
    elif kind == "ImportStmt":
        if not isinstance(node.get("path"), list) or not node["path"]:
            raise IRValidationError("ImportStmt 'path' must be a non-empty list[str]", layer=expected_layer)
        if not isinstance(node.get("alias"), str) or not node["alias"]:
            raise IRValidationError("ImportStmt 'alias' must be a non-empty str", layer=expected_layer)
    elif kind == "FnDef":
        if not isinstance(node.get("name"), str) or not node["name"]:
            raise IRValidationError("FnDef 'name' must be a non-empty string", layer=expected_layer)
        _validate_params(node.get("params"), expected_layer)
        _validate_stmt_list(node.get("body"), "body", expected_layer)
    elif kind == "Core1FnDef":
        _validate_core1_fn_def(node, expected_layer)
    elif kind == "ExternFnDef":
        if not isinstance(node.get("name"), str) or not node["name"]:
            raise IRValidationError("ExternFnDef 'name' must be a non-empty string", layer=expected_layer)
        if not isinstance(node.get("dll"), str) or not node["dll"]:
            raise IRValidationError("ExternFnDef 'dll' must be a non-empty string", layer=expected_layer)
        if not isinstance(node.get("extern_name"), str) or not node["extern_name"]:
            raise IRValidationError("ExternFnDef 'extern_name' must be a non-empty string", layer=expected_layer)
        _validate_params(node.get("params"), expected_layer)
    elif kind == "TableDecl":
        if not isinstance(node.get("name"), str) or not node["name"]:
            raise IRValidationError("TableDecl 'name' must be a non-empty string", layer=expected_layer)
        rows = node.get("rows")
        if not isinstance(rows, int) or isinstance(rows, bool) or rows < 1:
            raise IRValidationError("TableDecl 'rows' must be an int >= 1", layer=expected_layer)
        fields = node.get("fields")
        if not isinstance(fields, list) or not fields:
            raise IRValidationError("TableDecl 'fields' must be a non-empty list", layer=expected_layer)
    elif kind == "BufDecl":
        if not isinstance(node.get("name"), str) or not node["name"]:
            raise IRValidationError("BufDecl 'name' must be a non-empty string", layer=expected_layer)
        sz = node.get("size")
        if not isinstance(sz, int) or isinstance(sz, bool) or sz < 1:
            raise IRValidationError("BufDecl 'size' must be an int >= 1", layer=expected_layer)
    elif kind == "BufStore":
        if not isinstance(node.get("buf"), str) or not node["buf"]:
            raise IRValidationError("BufStore 'buf' must be a non-empty string", layer=expected_layer)
        _validate_node(node.get("index"), expected_layer)
        _validate_node(node.get("value"), expected_layer)
    elif kind == "TestDecl":
        if not isinstance(node.get("name"), str) or not node["name"]:
            raise IRValidationError("TestDecl 'name' must be a non-empty string", layer=expected_layer)
        _validate_stmt_list(node.get("body"), "body", expected_layer)
    elif kind == "AssertStmt":
        _validate_node(node.get("cond"), expected_layer)
    elif kind == "MockScope":
        if not isinstance(node.get("bindings"), list) or not node["bindings"]:
            raise IRValidationError("MockScope 'bindings' must be a non-empty list", layer=expected_layer)
        _validate_stmt_list(node.get("body"), "body", expected_layer)
    elif kind == "FieldStore":
        _validate_node(node.get("index"), expected_layer)
        _validate_node(node.get("value"), expected_layer)
    elif kind == "FieldLoad":
        _validate_node(node.get("index"), expected_layer)
    elif kind == "ExitStmt":
        _validate_node(node.get("code"), expected_layer)
    elif kind == "ReturnStmt":
        _validate_node(node.get("value"), expected_layer)
    elif kind == "IntLit":
        if node.get("type") not in INT_TYPES:
            raise IRValidationError("IntLit 'type' must be an integer type", layer=expected_layer)
        val = node.get("value")
        if not isinstance(val, int) or isinstance(val, bool):
            raise IRValidationError("IntLit 'value' must be an int", layer=expected_layer)
    elif kind == "FloatLit":
        if node.get("type") not in FLOAT_TYPES:
            raise IRValidationError("FloatLit 'type' must be a float type", layer=expected_layer)
        if not isinstance(node.get("value"), (int, float)) or isinstance(node.get("value"), bool):
            raise IRValidationError("FloatLit 'value' must be a float", layer=expected_layer)
    elif kind == "BoolLit":
        if node.get("type") != "bool" or not isinstance(node.get("value"), bool):
            raise IRValidationError("BoolLit must have type 'bool' and bool value", layer=expected_layer)
    elif kind == "PrintStmt":
        _validate_node(node.get("value"), expected_layer)
    elif kind == "FileWriteStmt":
        _validate_node(node.get("fd"), expected_layer)
        _validate_node(node.get("value"), expected_layer)
    elif kind == "FileCloseStmt":
        _validate_node(node.get("fd"), expected_layer)
    elif kind == "ExprStmt":
        _validate_node(node.get("expr"), expected_layer)
    elif kind == "SysSleepMsExpr":
        _validate_node(node.get("ms"), expected_layer)
    elif kind == "SysUiPresentExpr":
        _validate_node(node.get("fb_ptr"), expected_layer)
        _validate_node(node.get("width"), expected_layer)
        _validate_node(node.get("height"), expected_layer)
    elif kind == "AtomicAddExpr":
        _validate_node(node.get("ptr"), expected_layer)
        _validate_node(node.get("delta"), expected_layer)
    elif kind == "AtomicCasExpr":
        _validate_node(node.get("ptr"), expected_layer)
        _validate_node(node.get("expected"), expected_layer)
        _validate_node(node.get("desired"), expected_layer)
    elif kind == "AtomicLoadExpr":
        _validate_node(node.get("ptr"), expected_layer)
    elif kind == "AtomicStoreExpr":
        _validate_node(node.get("ptr"), expected_layer)
        _validate_node(node.get("value"), expected_layer)
    elif kind == "AtomicFenceExpr":
        pass
    elif kind == "ThreadSpawnExpr":
        _validate_node(node.get("arg"), expected_layer)
    elif kind == "ThreadJoinExpr":
        _validate_node(node.get("handle"), expected_layer)
    elif kind == "SysSubprocessExpr":
        _validate_node(node.get("cmd_ptr"), expected_layer)
    elif kind == "SysShmAllocExpr":
        _validate_node(node.get("size"), expected_layer)
    elif kind == "SysShmFreeExpr":
        _validate_node(node.get("ptr"), expected_layer)
        _validate_node(node.get("size"), expected_layer)
    elif kind == "SysWxExecExpr":
        _validate_node(node.get("ptr"), expected_layer)
        _validate_node(node.get("size"), expected_layer)
        _validate_node(node.get("arg"), expected_layer)
    elif kind == "FileReadToExpr":
        _validate_node(node.get("in_fd"), expected_layer)
        _validate_node(node.get("out_fd"), expected_layer)
    elif kind == "StrLit":
        if node.get("type") != "[]u8":
            raise IRValidationError("StrLit 'type' must be '[]u8'", layer=expected_layer)
        if not isinstance(node.get("value"), str):
            raise IRValidationError("StrLit 'value' must be a str", layer=expected_layer)
    elif kind == "AssignStmt":
        if not isinstance(node.get("name"), str) or not node["name"]:
            raise IRValidationError("AssignStmt 'name' must be a non-empty string", layer=expected_layer)
        if expected_layer == "core3" and not (node.get("type") in VALUE_TYPES or str(node.get("type", "")).startswith("Result<")):
            raise IRValidationError("Core 3 AssignStmt must have materialized 'type'", layer=expected_layer)
        _validate_node(node.get("value"), expected_layer)
    elif kind == "IfStmt":
        _validate_node(node.get("cond"), expected_layer)
        _validate_stmt_list(node.get("then_body"), "then_body", expected_layer)
        _validate_stmt_list(node.get("else_body"), "else_body", expected_layer)
    elif kind == "MatchStmt":
        _validate_node(node.get("subject"), expected_layer)
        for case in node.get("cases", []):
            _validate_node(case.get("value"), expected_layer)
            _validate_stmt_list(case.get("body"), "body", expected_layer)
        _validate_stmt_list(node.get("else_body"), "else_body", expected_layer)
    elif kind == "LoopStmt":
        _validate_node(node.get("cond"), expected_layer)
        _validate_stmt_list(node.get("body"), "body", expected_layer)
    elif kind == "VarRef":
        if not isinstance(node.get("name"), str) or not node["name"]:
            raise IRValidationError("VarRef 'name' must be a non-empty string", layer=expected_layer)
        if expected_layer == "core3" and not (node.get("type") in VALUE_TYPES or str(node.get("type", "")).startswith("Result<")):
            raise IRValidationError("Core 3 VarRef must have materialized 'type'", layer=expected_layer)
    elif kind == "SliceIndex":
        _validate_node(node.get("index"), expected_layer)
    elif kind == "CallExpr":
        if not isinstance(node.get("callee"), str) or not node["callee"]:
            raise IRValidationError("CallExpr 'callee' must be a non-empty string", layer=expected_layer)
        if expected_layer == "core3" and not (node.get("type") in VALUE_TYPES or str(node.get("type", "")).startswith("Result<")):
            raise IRValidationError("Core 3 CallExpr must have materialized value 'type'", layer=expected_layer)
        _validate_stmt_list(node.get("args"), "args", expected_layer)
    elif kind == "BinOp":
        if node.get("op") not in VALID_BINOPS:
            raise IRValidationError(f"Invalid BinOp operator: {node.get('op')}", layer=expected_layer)
        if expected_layer == "core3" and node.get("type") not in (INT_TYPES | FLOAT_TYPES):
            raise IRValidationError("Core 3 BinOp must have materialized numeric 'type'", layer=expected_layer)
        _validate_node(node.get("left"), expected_layer)
        _validate_node(node.get("right"), expected_layer)
    elif kind == "UnaryOp":
        if node.get("op") not in VALID_UNARYOPS:
            raise IRValidationError(f"Invalid UnaryOp operator: {node.get('op')}", layer=expected_layer)
        if expected_layer == "core3" and node.get("type") not in (INT_TYPES | FLOAT_TYPES):
            raise IRValidationError("Core 3 UnaryOp must have materialized numeric 'type'", layer=expected_layer)
        _validate_node(node.get("operand"), expected_layer)
    elif kind == "CmpOp":
        if node.get("op") not in VALID_CMPOPS:
            raise IRValidationError(f"Invalid CmpOp operator: {node.get('op')}", layer=expected_layer)
        if expected_layer == "core3" and node.get("type") != "bool":
            raise IRValidationError("Core 3 CmpOp must have materialized 'type' == 'bool'", layer=expected_layer)
        _validate_node(node.get("left"), expected_layer)
        _validate_node(node.get("right"), expected_layer)
    elif kind == "BoolOp":
        if node.get("op") not in ("and", "or"):
            raise IRValidationError(f"Invalid BoolOp operator: {node.get('op')}", layer=expected_layer)
        if expected_layer == "core3" and node.get("type") != "bool":
            raise IRValidationError("Core 3 BoolOp must have materialized 'type' == 'bool'", layer=expected_layer)
        _validate_node(node.get("left"), expected_layer)
        _validate_node(node.get("right"), expected_layer)


def _validate_core2_node(node: dict[str, Any]) -> None:
    kind = node["node"]
    if kind == "Program":
        if "functions" in node:
            _validate_stmt_list(node["functions"], "functions", "core2")
        _validate_stmt_list(node.get("body"), "body", "core2")
    elif kind == "FnDef":
        if not isinstance(node.get("name"), str) or not node["name"]:
            raise IRValidationError("FnDef 'name' must be a non-empty string", layer="core2")
        _validate_params(node.get("params"), "core2")
        _validate_stmt_list(node.get("body"), "body", "core2")
    elif kind == "Core1FnDef":
        _validate_core1_fn_def(node, "core2")
    elif kind == "ExternFnDef":
        if not isinstance(node.get("name"), str) or not node["name"]:
            raise IRValidationError("ExternFnDef 'name' must be a non-empty string", layer="core2")
        if not isinstance(node.get("dll"), str) or not node["dll"]:
            raise IRValidationError("ExternFnDef 'dll' must be a non-empty string", layer="core2")
        if not isinstance(node.get("extern_name"), str) or not node["extern_name"]:
            raise IRValidationError("ExternFnDef 'extern_name' must be a non-empty string", layer="core2")
        _validate_params(node.get("params"), "core2")
    elif kind == "ArenaAlloc":
        if node.get("layout") not in ("SoA", "AoS", "Buf"):
            raise IRValidationError("ArenaAlloc 'layout' must be 'SoA', 'AoS', or 'Buf'", layer="core2")
        tb = node.get("total_bytes")
        if not isinstance(tb, int) or isinstance(tb, bool) or tb < 1:
            raise IRValidationError("ArenaAlloc 'total_bytes' must be an int >= 1", layer="core2")
    elif kind == "ArenaFree":
        tb = node.get("total_bytes")
        if not isinstance(tb, int) or isinstance(tb, bool) or tb < 1:
            raise IRValidationError("ArenaFree 'total_bytes' must be an int >= 1", layer="core2")
    elif kind in ("SoAStore", "BufStore"):
        _validate_node(node.get("index"), "core2")
        _validate_node(node.get("value"), "core2")
    elif kind == "SoALoad":
        _validate_node(node.get("index"), "core2")
    elif kind == "SysExit":
        _validate_node(node.get("code"), "core2")
    elif kind == "ReturnStmt":
        _validate_node(node.get("value"), "core2")
    elif kind == "IntConst":
        if node.get("type") not in INT_TYPES:
            raise IRValidationError("IntConst 'type' must be an integer type", layer="core2")
        val = node.get("value")
        if not isinstance(val, int) or isinstance(val, bool):
            raise IRValidationError("IntConst 'value' must be an int", layer="core2")
    elif kind == "FloatConst":
        if node.get("type") not in FLOAT_TYPES:
            raise IRValidationError("FloatConst 'type' must be a float type", layer="core2")
    elif kind == "BoolConst":
        if node.get("type") != "bool" or not isinstance(node.get("value"), bool):
            raise IRValidationError("BoolConst must have type 'bool' and bool value", layer="core2")
    elif kind == "SysWrite":
        if "fd_expr" in node:
            _validate_node(node["fd_expr"], "core2")
        else:
            fd = node.get("fd")
            if not isinstance(fd, int) or isinstance(fd, bool) or fd < 0:
                raise IRValidationError("SysWrite 'fd' must be a non-negative int", layer="core2")
        _validate_node(node.get("slice"), "core2")
    elif kind == "SysWriteInt":
        if "fd_expr" in node:
            _validate_node(node["fd_expr"], "core2")
        _validate_node(node.get("value"), "core2")
    elif kind == "SysClose":
        _validate_node(node.get("fd"), "core2")
    elif kind == "ExprStmt":
        _validate_node(node.get("expr"), "core2")
    elif kind == "SysSleepMs":
        _validate_node(node.get("ms"), "core2")
    elif kind == "SysUiPresent":
        _validate_node(node.get("fb_ptr"), "core2")
        _validate_node(node.get("width"), "core2")
        _validate_node(node.get("height"), "core2")
    elif kind == "AtomicAdd":
        _validate_node(node.get("ptr"), "core2")
        _validate_node(node.get("delta"), "core2")
    elif kind == "AtomicCas":
        _validate_node(node.get("ptr"), "core2")
        _validate_node(node.get("expected"), "core2")
        _validate_node(node.get("desired"), "core2")
    elif kind == "AtomicLoad":
        _validate_node(node.get("ptr"), "core2")
    elif kind == "AtomicStore":
        _validate_node(node.get("ptr"), "core2")
        _validate_node(node.get("value"), "core2")
    elif kind == "AtomicFence":
        pass
    elif kind == "ThreadSpawn":
        _validate_node(node.get("arg"), "core2")
    elif kind == "ThreadJoin":
        _validate_node(node.get("handle"), "core2")
    elif kind == "SysSubprocess":
        _validate_node(node.get("cmd_ptr"), "core2")
    elif kind == "SysShmAlloc":
        _validate_node(node.get("size"), "core2")
    elif kind == "SysShmFree":
        _validate_node(node.get("ptr"), "core2")
        _validate_node(node.get("size"), "core2")
    elif kind == "SysWxExec":
        _validate_node(node.get("ptr"), "core2")
        _validate_node(node.get("size"), "core2")
        _validate_node(node.get("arg"), "core2")
    elif kind == "SysReadTo":
        _validate_node(node.get("in_fd"), "core2")
        _validate_node(node.get("out_fd"), "core2")
    elif kind == "SliceConst":
        if node.get("type") != "[]u8":
            raise IRValidationError("SliceConst 'type' must be '[]u8'", layer="core2")
        data = node.get("data")
        length = node.get("len")
        if not isinstance(data, str):
            raise IRValidationError("SliceConst 'data' must be a str", layer="core2")
        if not isinstance(length, int) or isinstance(length, bool) or length != len(data.encode("utf-8")):
            raise IRValidationError("SliceConst 'len' must match UTF-8 byte length of 'data'", layer="core2")
    elif kind == "VarStore":
        if not isinstance(node.get("name"), str) or not node["name"]:
            raise IRValidationError("VarStore 'name' must be a non-empty string", layer="core2")
        if node.get("type") not in SCALAR_TYPES:
            raise IRValidationError("VarStore 'type' must be a valid scalar type", layer="core2")
        _validate_node(node.get("value"), "core2")
    elif kind == "VarLoad":
        if not isinstance(node.get("name"), str) or not node["name"]:
            raise IRValidationError("VarLoad 'name' must be a non-empty string", layer="core2")
        if node.get("type") not in SCALAR_TYPES:
            raise IRValidationError("VarLoad 'type' must be a valid scalar type", layer="core2")
    elif kind == "CallExpr":
        if not isinstance(node.get("callee"), str) or not node["callee"]:
            raise IRValidationError("CallExpr 'callee' must be a non-empty string", layer="core2")
        if node.get("type") not in VALUE_TYPES:
            raise IRValidationError("Core 2 CallExpr 'type' must be a valid value type", layer="core2")
        _validate_stmt_list(node.get("args"), "args", "core2")
    elif kind == "IfStmt":
        _validate_node(node.get("cond"), "core2")
        _validate_stmt_list(node.get("then_body"), "then_body", "core2")
        _validate_stmt_list(node.get("else_body"), "else_body", "core2")
    elif kind == "LoopStmt":
        _validate_node(node.get("cond"), "core2")
        _validate_stmt_list(node.get("body"), "body", "core2")
    elif kind == "BinOp":
        if node.get("op") not in VALID_BINOPS:
            raise IRValidationError(f"Invalid BinOp operator: {node.get('op')}", layer="core2")
        if node.get("type") not in (INT_TYPES | FLOAT_TYPES):
            raise IRValidationError("Core 2 BinOp 'type' must be numeric", layer="core2")
        _validate_node(node.get("left"), "core2")
        _validate_node(node.get("right"), "core2")
    elif kind == "UnaryOp":
        if node.get("op") not in VALID_UNARYOPS:
            raise IRValidationError(f"Invalid UnaryOp operator: {node.get('op')}", layer="core2")
        if node.get("type") not in (INT_TYPES | FLOAT_TYPES):
            raise IRValidationError("Core 2 UnaryOp 'type' must be numeric", layer="core2")
        _validate_node(node.get("operand"), "core2")
    elif kind == "CmpOp":
        if node.get("op") not in VALID_CMPOPS:
            raise IRValidationError(f"Invalid CmpOp operator: {node.get('op')}", layer="core2")
        if node.get("type") != "bool":
            raise IRValidationError("Core 2 CmpOp 'type' must be 'bool'", layer="core2")
        _validate_node(node.get("left"), "core2")
        _validate_node(node.get("right"), "core2")
    elif kind == "BoolOp":
        if node.get("op") not in ("and", "or"):
            raise IRValidationError(f"Invalid BoolOp operator: {node.get('op')}", layer="core2")
        if node.get("type") != "bool":
            raise IRValidationError("Core 2 BoolOp 'type' must be 'bool'", layer="core2")
        _validate_node(node.get("left"), "core2")
        _validate_node(node.get("right"), "core2")


def _validate_core1_node(
    node: dict[str, Any],
    *,
    rodata_labels: set[str] | None = None,
    code_labels: set[str] | None = None,
) -> None:
    kind = node["node"]
    if kind == "Module":
        arch = node.get("arch")
        if arch not in SUPPORTED_ARCHS:
            raise LayerBoundaryError(f"Unsupported Core 1 arch '{arch}'", layer="core1")
        r_labels: set[str] = set()
        if "rodata" in node:
            r_labels = _validate_rodata(node["rodata"], "core1")
        insts = node.get("instructions")
        if not isinstance(insts, list):
            raise IRValidationError("Module 'instructions' must be a list", layer="core1")
        c_labels = {
            inst["name"]
            for inst in insts
            if isinstance(inst, dict) and inst.get("node") == "Label" and isinstance(inst.get("name"), str)
        }
        for inst in insts:
            _validate_node(inst, "core1", rodata_labels=r_labels, code_labels=c_labels)
    elif kind == "MovImm":
        _validate_reg(node.get("dst"), "dst", "core1")
        val = node.get("value")
        if not isinstance(val, int) or isinstance(val, bool):
            raise IRValidationError("MovImm 'value' must be an int", layer="core1")
    elif kind == "MovSym":
        _validate_reg(node.get("dst"), "dst", "core1")
        sym = node.get("symbol")
        if not isinstance(sym, str) or not sym:
            raise IRValidationError("MovSym 'symbol' must be a non-empty string", layer="core1")
        if rodata_labels is not None and sym not in rodata_labels and not sym.startswith((".fn.", ".L_")):
            raise LayerBoundaryError(f"Undefined rodata symbol '{sym}' in Core 1", layer="core1")
    elif kind in ("MovReg", "AddReg", "SubReg", "MulReg", "AndReg", "OrReg", "XorReg"):
        _validate_reg(node.get("dst"), "dst", "core1")
        _validate_reg(node.get("src"), "src", "core1")
    elif kind in ("NegReg", "ShlCl", "SarCl"):
        _validate_reg(node.get("dst"), "dst", "core1")
    elif kind == "IdivReg":
        _validate_reg(node.get("src"), "src", "core1")
    elif kind in ("PushReg", "PopReg"):
        _validate_reg(node.get("reg"), "reg", "core1")
    elif kind in ("ShlImm", "SarImm"):
        _validate_reg(node.get("dst"), "dst", "core1")
        imm = node.get("imm")
        if not isinstance(imm, int) or isinstance(imm, bool) or not (0 <= imm <= 63):
            raise IRValidationError(f"{kind} 'imm' must be an int in 0..63", layer="core1")
    elif kind in ("AddImm", "SubImm", "CmpImm", "AndImm", "OrImm", "XorImm"):
        _validate_reg(node.get("dst"), "dst", "core1")
        imm = node.get("imm")
        if not isinstance(imm, int) or isinstance(imm, bool) or not (-(1 << 31) <= imm < (1 << 31)):
            raise IRValidationError(f"{kind} 'imm' must be a signed 32-bit int", layer="core1")
    elif kind == "LoadMem64Idx":
        _validate_reg(node.get("dst"), "dst", "core1")
        _validate_reg(node.get("base"), "base", "core1")
        _validate_reg(node.get("index"), "index", "core1")
        if node.get("index") == "rsp":
            raise IRValidationError("LoadMem64Idx 'index' cannot be rsp", layer="core1")
        disp = node.get("disp", 0)
        if not isinstance(disp, int) or isinstance(disp, bool) or not (-(1 << 31) <= disp < (1 << 31)):
            raise IRValidationError("LoadMem64Idx 'disp' must be a signed 32-bit int", layer="core1")
    elif kind in ("StoreMem64Idx", "AddMem64Idx"):
        _validate_reg(node.get("base"), "base", "core1")
        _validate_reg(node.get("index"), "index", "core1")
        _validate_reg(node.get("src"), "src", "core1")
        if node.get("index") == "rsp":
            raise IRValidationError(f"{kind} 'index' cannot be rsp", layer="core1")
        disp = node.get("disp", 0)
        if not isinstance(disp, int) or isinstance(disp, bool) or not (-(1 << 31) <= disp < (1 << 31)):
            raise IRValidationError(f"{kind} 'disp' must be a signed 32-bit int", layer="core1")
    elif kind == "Lea2xImm":
        _validate_reg(node.get("dst"), "dst", "core1")
        _validate_reg(node.get("src"), "src", "core1")
        if node.get("src") == "rsp":
            raise IRValidationError("Lea2xImm 'src' cannot be rsp", layer="core1")
        disp = node.get("disp", 0)
        if not isinstance(disp, int) or isinstance(disp, bool) or not (-(1 << 31) <= disp < (1 << 31)):
            raise IRValidationError("Lea2xImm 'disp' must be a signed 32-bit int", layer="core1")
    elif kind == "Avx2LoadYmm":
        _validate_reg(node.get("addr"), "addr", "core1")
        if node.get("ymm") not in (1, 2):
            raise IRValidationError("Avx2LoadYmm 'ymm' must be 1 or 2", layer="core1")
    elif kind == "Avx2CmpYmm":
        if node.get("op") not in (">", "<", "=="):
            raise IRValidationError("Avx2CmpYmm 'op' must be '>', '<', or '=='", layer="core1")
    elif kind == "MovToXmm":
        _validate_reg(node.get("src"), "src", "core1")
        xmm = node.get("xmm")
        if not isinstance(xmm, int) or isinstance(xmm, bool) or not (0 <= xmm <= 15):
            raise IRValidationError("MovToXmm 'xmm' must be an int in 0..15", layer="core1")
    elif kind == "LoadMem64":
        _validate_reg(node.get("dst"), "dst", "core1")
        _validate_reg(node.get("addr"), "addr", "core1")
    elif kind == "LoadMemByte":
        _validate_reg(node.get("dst"), "dst", "core1")
        _validate_reg(node.get("addr"), "addr", "core1")
    elif kind == "StoreMem64":
        _validate_reg(node.get("addr"), "addr", "core1")
        _validate_reg(node.get("src"), "src", "core1")
    elif kind == "StoreByte":
        _validate_reg(node.get("addr"), "addr", "core1")
        _validate_reg(node.get("src"), "src", "core1")
    elif kind == "LoadFrame64":
        _validate_reg(node.get("dst"), "dst", "core1")
        if not isinstance(node.get("offset"), int) or isinstance(node.get("offset"), bool):
            raise IRValidationError("LoadFrame64 'offset' must be an int", layer="core1")
    elif kind == "StoreFrame64":
        _validate_reg(node.get("src"), "src", "core1")
        if not isinstance(node.get("offset"), int) or isinstance(node.get("offset"), bool):
            raise IRValidationError("StoreFrame64 'offset' must be an int", layer="core1")
    elif kind == "CmpReg":
        _validate_reg(node.get("left"), "left", "core1")
        _validate_reg(node.get("right"), "right", "core1")
    elif kind == "Label":
        if not isinstance(node.get("name"), str) or not node["name"]:
            raise IRValidationError("Label 'name' must be a non-empty string", layer="core1")
    elif kind == "Jcc":
        if node.get("cond") not in VALID_JCC_CONDS:
            raise LayerBoundaryError(f"Invalid Jcc condition '{node.get('cond')}'", layer="core1")
        target = node.get("target")
        if not isinstance(target, str) or not target:
            raise IRValidationError("Jcc 'target' must be a non-empty string", layer="core1")
        if code_labels is not None and target not in code_labels:
            raise LayerBoundaryError(f"Undefined jump target label '{target}' in Core 1", layer="core1")
    elif kind in ("Jmp", "Call"):
        target = node.get("target")
        if not isinstance(target, str) or not target:
            raise IRValidationError(f"{kind} 'target' must be a non-empty string", layer="core1")
        if code_labels is not None and target not in code_labels:
            raise LayerBoundaryError(f"Undefined target label '{target}' in Core 1", layer="core1")


def _validate_core0_node(node: dict[str, Any]) -> None:
    kind = node["node"]
    if kind == "MachineCode":
        arch = node.get("arch")
        if arch not in SUPPORTED_ARCHS:
            raise LayerBoundaryError(f"Unsupported Core 0 arch '{arch}'", layer="core0")
        if "rodata" in node:
            _validate_rodata(node["rodata"], "core0")
        insts = node.get("instructions")
        if not isinstance(insts, list):
            raise IRValidationError("MachineCode 'instructions' must be a list", layer="core0")
        for inst in insts:
            _validate_node(inst, "core0")
    elif kind == "EncodedInst":
        raw_hex = node.get("bytes")
        if not isinstance(raw_hex, str) or not raw_hex:
            raise IRValidationError("EncodedInst 'bytes' must be a non-empty hex string", layer="core0")
        try:
            bytes.fromhex(raw_hex)
        except ValueError as exc:
            raise IRValidationError("EncodedInst 'bytes' must be valid hex", layer="core0") from exc
        if raw_hex.lower().startswith(ELF_MAGIC_HEX):
            raise LayerBoundaryError(
                "ELF binary headers are forbidden in Core 0 (use separate ELF emitter stage)",
                layer="core0",
            )
        mnemonic = node.get("mnemonic")
        if not isinstance(mnemonic, str) or not mnemonic:
            raise IRValidationError("EncodedInst 'mnemonic' must be a non-empty string", layer="core0")


def validate_ir(ir: dict[str, Any], expected_layer: str) -> None:
    if expected_layer not in VALID_LAYERS:
        raise IRValidationError(f"Unknown STRATA layer: '{expected_layer}'")
    _validate_node(ir, expected_layer)
