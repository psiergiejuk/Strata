from __future__ import annotations

from typing import Any

from strata.backend.x86_64 import (
    CALL_REL32_SIZE,
    JCC_REL32_SIZE,
    JMP_REL32_SIZE,
    LEA_RIP_SIZE,
    encode_add_imm8,
    encode_add_mem64_idx,
    encode_add_reg,
    encode_alu_imm,
    encode_and_imm,
    encode_and_reg,
    encode_or_imm,
    encode_or_reg,
    encode_xor_imm,
    encode_xor_reg,
    encode_shl_cl,
    encode_sar_cl,
    encode_sar_imm,
    encode_avx2_add_ymm0,
    encode_avx2_axpy_i64,
    encode_avx2_broadcast_ymm2,
    encode_avx2_cmp_ymm,
    encode_avx2_hsum_ymm0_to_rax,
    encode_avx2_load_ymm,
    encode_avx2_sub_ymm0,
    encode_avx2_zero_ymm0,
    encode_avx2_zeroupper,
    encode_call_reg,
    encode_call_rel32,
    encode_call_rip_rel32,
    encode_cmp_imm8,
    encode_cmp_reg,
    encode_cqo,
    encode_f64_binop,
    encode_f64_cmp,
    encode_idiv_reg,
    encode_imul_reg,
    encode_jcc_rel32,
    encode_jmp_rel32,
    encode_lea_rip,
    encode_lea_scale2_disp,
    encode_load_frame64,
    encode_load_mem64_idx,
    encode_lock_cmpxchg_mem64,
    encode_lock_xadd_mem64,
    encode_mfence,
    encode_load_mem64,
    encode_load_mem_byte,
    encode_mov_from_xmm0,
    encode_mov_imm,
    encode_mov_reg,
    encode_mov_to_xmm,
    encode_neg_reg,
    encode_pop_reg,
    encode_push_reg,
    encode_ret,
    encode_shl_imm,
    encode_store_byte,
    encode_store_frame64,
    encode_store_mem64,
    encode_store_mem64_idx,
    encode_store_rsp_zero,
    encode_sub_imm8,
    encode_sub_reg,
    encode_syscall,
    format_lea_rip_mnemonic,
    format_mov_mnemonic,
)
from strata.ir.nodes import copy_span, copy_tags
from strata.ir.validator import validate_ir


def _inst_size(inst: dict[str, Any]) -> int:
    kind = inst["node"]
    if kind == "Label":
        return 0
    if kind == "MovImm":
        return len(encode_mov_imm(inst["dst"], inst["value"]))
    if kind == "MovSym":
        return LEA_RIP_SIZE
    if kind == "MovReg":
        return len(encode_mov_reg(inst["dst"], inst["src"]))
    if kind == "AddReg":
        return len(encode_add_reg(inst["dst"], inst["src"]))
    if kind == "SubReg":
        return len(encode_sub_reg(inst["dst"], inst["src"]))
    if kind == "MulReg":
        return len(encode_imul_reg(inst["dst"], inst["src"]))
    if kind == "NegReg":
        return len(encode_neg_reg(inst["dst"]))
    if kind == "Cqo":
        return len(encode_cqo())
    if kind == "IdivReg":
        return len(encode_idiv_reg(inst["src"]))
    if kind == "AndReg":
        return len(encode_and_reg(inst["dst"], inst["src"]))
    if kind == "OrReg":
        return len(encode_or_reg(inst["dst"], inst["src"]))
    if kind == "XorReg":
        return len(encode_xor_reg(inst["dst"], inst["src"]))
    if kind == "ShlCl":
        return len(encode_shl_cl(inst["dst"]))
    if kind == "SarCl":
        return len(encode_sar_cl(inst["dst"]))
    if kind == "CmpReg":
        return len(encode_cmp_reg(inst["left"], inst["right"]))
    if kind == "Jcc":
        return JCC_REL32_SIZE
    if kind == "Jmp":
        return JMP_REL32_SIZE
    if kind == "PushReg":
        return len(encode_push_reg(inst["reg"]))
    if kind == "PopReg":
        return len(encode_pop_reg(inst["reg"]))
    if kind == "Call":
        return CALL_REL32_SIZE
    if kind == "CallIndirectSym":
        return 6
    if kind == "StoreRspZero":
        return 9
    if kind == "Ret":
        return len(encode_ret())
    if kind == "ShlImm":
        return len(encode_shl_imm(inst["dst"], inst["imm"]))
    if kind == "SarImm":
        return len(encode_sar_imm(inst["dst"], inst["imm"]))
    if kind == "LoadMem64":
        return len(encode_load_mem64(inst["dst"], inst["addr"]))
    if kind == "LoadMem64Idx":
        return len(encode_load_mem64_idx(inst["dst"], inst["base"], inst["index"], inst.get("disp", 0)))
    if kind == "LoadMemByte":
        return len(encode_load_mem_byte(inst["dst"], inst["addr"]))
    if kind == "StoreMem64":
        return len(encode_store_mem64(inst["addr"], inst["src"]))
    if kind == "StoreMem64Idx":
        return len(encode_store_mem64_idx(inst["base"], inst["index"], inst["src"], inst.get("disp", 0)))
    if kind == "AddMem64Idx":
        return len(encode_add_mem64_idx(inst["base"], inst["index"], inst["src"], inst.get("disp", 0)))
    if kind == "Lea2xImm":
        return len(encode_lea_scale2_disp(inst["dst"], inst["src"], inst.get("disp", 0)))
    if kind == "LockXaddMem64":
        return len(encode_lock_xadd_mem64(inst["addr"], inst["reg"]))
    if kind == "LockCmpxchgMem64":
        return len(encode_lock_cmpxchg_mem64(inst["addr"], inst["reg"]))
    if kind == "Mfence":
        return len(encode_mfence())
    if kind == "CallReg":
        return len(encode_call_reg(inst["reg"]))
    if kind == "StoreByte":
        return len(encode_store_byte(inst["addr"], inst["src"]))
    if kind == "AddImm":
        return len(encode_alu_imm(0, inst["dst"], inst["imm"]))
    if kind == "SubImm":
        return len(encode_alu_imm(5, inst["dst"], inst["imm"]))
    if kind == "CmpImm":
        return len(encode_alu_imm(7, inst["dst"], inst["imm"]))
    if kind == "AndImm":
        return len(encode_and_imm(inst["dst"], inst["imm"]))
    if kind == "OrImm":
        return len(encode_or_imm(inst["dst"], inst["imm"]))
    if kind == "XorImm":
        return len(encode_xor_imm(inst["dst"], inst["imm"]))
    if kind == "Avx2ZeroYmm0":
        return len(encode_avx2_zero_ymm0())
    if kind == "Avx2LoadYmm":
        return len(encode_avx2_load_ymm(inst["ymm"], inst["addr"]))
    if kind == "Avx2BroadcastYmm2":
        return len(encode_avx2_broadcast_ymm2())
    if kind == "Avx2CmpYmm":
        return len(encode_avx2_cmp_ymm(inst["op"]))
    if kind == "Avx2SubYmm0":
        return len(encode_avx2_sub_ymm0())
    if kind == "Avx2AddYmm0":
        return len(encode_avx2_add_ymm0())
    if kind == "Avx2HsumYmm0ToRax":
        return len(encode_avx2_hsum_ymm0_to_rax())
    if kind == "Avx2ZeroUpper":
        return len(encode_avx2_zeroupper())
    if kind == "Avx2AxpyI64":
        return len(encode_avx2_axpy_i64())
    if kind == "MovToXmm":
        return len(encode_mov_to_xmm(inst["xmm"], inst["src"]))
    if kind == "MovFromXmm":
        return len(encode_mov_from_xmm0(inst["dst"]))
    if kind == "F64BinOp":
        return len(encode_f64_binop(inst["op"]))
    if kind == "F64Cmp":
        return len(encode_f64_cmp())
    if kind == "LoadFrame64":
        return len(encode_load_frame64(inst["dst"], inst["offset"]))
    if kind == "StoreFrame64":
        return len(encode_store_frame64(inst["offset"], inst["src"]))
    if kind == "Syscall":
        return len(encode_syscall())
    raise ValueError(f"Unsupported Core 1 instruction node: {kind}")


def lower(ir: dict[str, Any], *, target: str = "linux-x86_64") -> dict[str, Any]:
    """Lower Core 1 Structured Assembly IR to Core 0 Machine Code IR."""
    validate_ir(ir, "core1")

    inst_offsets: list[int] = []
    code_label_offsets: dict[str, int] = {}
    offset = 0
    for inst in ir["instructions"]:
        inst_offsets.append(offset)
        if inst["node"] == "Label":
            code_label_offsets[inst["name"]] = offset
        else:
            offset += _inst_size(inst)
    text_size = offset

    rodata_offsets: dict[str, int] = {}
    rodata_out: list[dict[str, Any]] = []
    ro_entries = [e for e in ir.get("rodata", []) if not e["label"].startswith(".global.")]
    rw_entries = [e for e in ir.get("rodata", []) if e["label"].startswith(".global.")]
    ro_cursor = text_size
    for entry in ro_entries:
        rodata_offsets[entry["label"]] = ro_cursor
        ro_cursor += len(bytes.fromhex(entry["bytes"]))
        rodata_out.append(
            {
                "label": entry["label"],
                "bytes": entry["bytes"],
                "span": copy_span(entry["span"]),
            }
        )
    if rw_entries:
        # W^X split PT_LOAD: writable .global.* segment is mapped +0x1000 bytes higher in vaddr
        ro_cursor += 0x1000
        for entry in rw_entries:
            rodata_offsets[entry["label"]] = ro_cursor
            ro_cursor += len(bytes.fromhex(entry["bytes"]))
            rodata_out.append(
                {
                    "label": entry["label"],
                    "bytes": entry["bytes"],
                    "span": copy_span(entry["span"]),
                }
            )

    encoded: list[dict[str, Any]] = []
    pe_relocs: list[dict[str, Any]] = []
    for inst, inst_off in zip(ir["instructions"], inst_offsets):
        kind = inst["node"]
        if kind == "Label":
            continue
        if kind == "MovImm":
            raw = encode_mov_imm(inst["dst"], inst["value"])
            mnemonic = format_mov_mnemonic(inst["dst"], inst["value"])
        elif kind == "MovSym":
            if inst["symbol"] in code_label_offsets:
                disp32 = code_label_offsets[inst["symbol"]] - (inst_off + LEA_RIP_SIZE)
            elif target == "windows-x86_64":
                disp32 = 0
                pe_relocs.append({"offset": inst_off + 3, "symbol": inst["symbol"]})
            else:
                target_off = rodata_offsets[inst["symbol"]]
                disp32 = target_off - (inst_off + LEA_RIP_SIZE)
            raw = encode_lea_rip(inst["dst"], disp32)
            mnemonic = format_lea_rip_mnemonic(inst["dst"], disp32)
        elif kind == "CallIndirectSym":
            pe_relocs.append({"offset": inst_off + 2, "symbol": inst["symbol"]})
            raw = encode_call_rip_rel32(0)
            mnemonic = f"call qword ptr [rip + {inst['symbol']}]"
        elif kind == "StoreRspZero":
            raw = encode_store_rsp_zero(inst["offset"])
            mnemonic = f"mov qword ptr [rsp + {inst['offset']}], 0"
        elif kind == "MovReg":
            raw = encode_mov_reg(inst["dst"], inst["src"])
            mnemonic = f"mov {inst['dst']}, {inst['src']}"
        elif kind == "AddReg":
            raw = encode_add_reg(inst["dst"], inst["src"])
            mnemonic = f"add {inst['dst']}, {inst['src']}"
        elif kind == "SubReg":
            raw = encode_sub_reg(inst["dst"], inst["src"])
            mnemonic = f"sub {inst['dst']}, {inst['src']}"
        elif kind == "MulReg":
            raw = encode_imul_reg(inst["dst"], inst["src"])
            mnemonic = f"imul {inst['dst']}, {inst['src']}"
        elif kind == "NegReg":
            raw = encode_neg_reg(inst["dst"])
            mnemonic = f"neg {inst['dst']}"
        elif kind == "Cqo":
            raw = encode_cqo()
            mnemonic = "cqo"
        elif kind == "IdivReg":
            raw = encode_idiv_reg(inst["src"])
            mnemonic = f"idiv {inst['src']}"
        elif kind == "AndReg":
            raw = encode_and_reg(inst["dst"], inst["src"])
            mnemonic = f"and {inst['dst']}, {inst['src']}"
        elif kind == "OrReg":
            raw = encode_or_reg(inst["dst"], inst["src"])
            mnemonic = f"or {inst['dst']}, {inst['src']}"
        elif kind == "XorReg":
            raw = encode_xor_reg(inst["dst"], inst["src"])
            mnemonic = f"xor {inst['dst']}, {inst['src']}"
        elif kind == "ShlCl":
            raw = encode_shl_cl(inst["dst"])
            mnemonic = f"shl {inst['dst']}, cl"
        elif kind == "SarCl":
            raw = encode_sar_cl(inst["dst"])
            mnemonic = f"sar {inst['dst']}, cl"
        elif kind == "CmpReg":
            raw = encode_cmp_reg(inst["left"], inst["right"])
            mnemonic = f"cmp {inst['left']}, {inst['right']}"
        elif kind == "Jcc":
            target_off = code_label_offsets[inst["target"]]
            rel32 = target_off - (inst_off + JCC_REL32_SIZE)
            raw = encode_jcc_rel32(inst["cond"], rel32)
            mnemonic = f"{inst['cond']} {rel32:+d}"
        elif kind == "Jmp":
            target_off = code_label_offsets[inst["target"]]
            rel32 = target_off - (inst_off + JMP_REL32_SIZE)
            raw = encode_jmp_rel32(rel32)
            mnemonic = f"jmp {rel32:+d}"
        elif kind == "PushReg":
            raw = encode_push_reg(inst["reg"])
            mnemonic = f"push {inst['reg']}"
        elif kind == "PopReg":
            raw = encode_pop_reg(inst["reg"])
            mnemonic = f"pop {inst['reg']}"
        elif kind == "Call":
            target_off = code_label_offsets[inst["target"]]
            rel32 = target_off - (inst_off + CALL_REL32_SIZE)
            raw = encode_call_rel32(rel32)
            mnemonic = f"call {rel32:+d}"
        elif kind == "Ret":
            raw = encode_ret()
            mnemonic = "ret"
        elif kind == "ShlImm":
            raw = encode_shl_imm(inst["dst"], inst["imm"])
            mnemonic = f"shl {inst['dst']}, {inst['imm']}"
        elif kind == "SarImm":
            raw = encode_sar_imm(inst["dst"], inst["imm"])
            mnemonic = f"sar {inst['dst']}, {inst['imm']}"
        elif kind == "LoadMem64":
            raw = encode_load_mem64(inst["dst"], inst["addr"])
            mnemonic = f"mov {inst['dst']}, [{inst['addr']}]"
        elif kind == "LoadMem64Idx":
            disp = inst.get("disp", 0)
            raw = encode_load_mem64_idx(inst["dst"], inst["base"], inst["index"], disp)
            mnemonic = f"mov {inst['dst']}, [{inst['base']} + {inst['index']}*8 + {disp}]"
        elif kind == "LoadMemByte":
            raw = encode_load_mem_byte(inst["dst"], inst["addr"])
            mnemonic = f"movzbq {inst['dst']}, byte [{inst['addr']}]"
        elif kind == "StoreMem64":
            raw = encode_store_mem64(inst["addr"], inst["src"])
            mnemonic = f"mov [{inst['addr']}], {inst['src']}"
        elif kind == "StoreMem64Idx":
            disp = inst.get("disp", 0)
            raw = encode_store_mem64_idx(inst["base"], inst["index"], inst["src"], disp)
            mnemonic = f"mov [{inst['base']} + {inst['index']}*8 + {disp}], {inst['src']}"
        elif kind == "AddMem64Idx":
            disp = inst.get("disp", 0)
            raw = encode_add_mem64_idx(inst["base"], inst["index"], inst["src"], disp)
            mnemonic = f"add [{inst['base']} + {inst['index']}*8 + {disp}], {inst['src']}"
        elif kind == "Lea2xImm":
            disp = inst.get("disp", 0)
            raw = encode_lea_scale2_disp(inst["dst"], inst["src"], disp)
            mnemonic = f"lea {inst['dst']}, [{inst['src']} + {inst['src']} + {disp}]"
        elif kind == "LockXaddMem64":
            raw = encode_lock_xadd_mem64(inst["addr"], inst["reg"])
            mnemonic = f"lock xadd [{inst['addr']}], {inst['reg']}"
        elif kind == "LockCmpxchgMem64":
            raw = encode_lock_cmpxchg_mem64(inst["addr"], inst["reg"])
            mnemonic = f"lock cmpxchg [{inst['addr']}], {inst['reg']}"
        elif kind == "Mfence":
            raw = encode_mfence()
            mnemonic = "mfence"
        elif kind == "CallReg":
            raw = encode_call_reg(inst["reg"])
            mnemonic = f"call {inst['reg']}"
        elif kind == "StoreByte":
            raw = encode_store_byte(inst["addr"], inst["src"])
            mnemonic = f"mov byte [{inst['addr']}], {inst['src']}l"
        elif kind == "AddImm":
            raw = encode_alu_imm(0, inst["dst"], inst["imm"])
            mnemonic = f"add {inst['dst']}, {inst['imm']}"
        elif kind == "SubImm":
            raw = encode_alu_imm(5, inst["dst"], inst["imm"])
            mnemonic = f"sub {inst['dst']}, {inst['imm']}"
        elif kind == "CmpImm":
            raw = encode_alu_imm(7, inst["dst"], inst["imm"])
            mnemonic = f"cmp {inst['dst']}, {inst['imm']}"
        elif kind == "AndImm":
            raw = encode_and_imm(inst["dst"], inst["imm"])
            mnemonic = f"and {inst['dst']}, {inst['imm']}"
        elif kind == "OrImm":
            raw = encode_or_imm(inst["dst"], inst["imm"])
            mnemonic = f"or {inst['dst']}, {inst['imm']}"
        elif kind == "XorImm":
            raw = encode_xor_imm(inst["dst"], inst["imm"])
            mnemonic = f"xor {inst['dst']}, {inst['imm']}"
        elif kind == "Avx2ZeroYmm0":
            raw = encode_avx2_zero_ymm0()
            mnemonic = "vpxor ymm0, ymm0, ymm0"
        elif kind == "Avx2LoadYmm":
            raw = encode_avx2_load_ymm(inst["ymm"], inst["addr"])
            mnemonic = f"vmovdqu ymm{inst['ymm']}, [{inst['addr']}]"
        elif kind == "Avx2BroadcastYmm2":
            raw = encode_avx2_broadcast_ymm2()
            mnemonic = "vpbroadcastq ymm2, qword ptr [r9]"
        elif kind == "Avx2CmpYmm":
            raw = encode_avx2_cmp_ymm(inst["op"])
            if inst["op"] == "<":
                mnemonic = "vpcmpgtq ymm1, ymm2, ymm1"
            else:
                mnem = "vpcmpgtq" if inst["op"] == ">" else "vpcmpeqq"
                mnemonic = f"{mnem} ymm1, ymm1, ymm2"
        elif kind == "Avx2SubYmm0":
            raw = encode_avx2_sub_ymm0()
            mnemonic = "vpsubq ymm0, ymm0, ymm1"
        elif kind == "Avx2AddYmm0":
            raw = encode_avx2_add_ymm0()
            mnemonic = "vpaddq ymm0, ymm0, ymm1"
        elif kind == "Avx2HsumYmm0ToRax":
            raw = encode_avx2_hsum_ymm0_to_rax()
            mnemonic = "hsum ymm0 -> rax"
        elif kind == "Avx2ZeroUpper":
            raw = encode_avx2_zeroupper()
            mnemonic = "vzeroupper"
        elif kind == "Avx2AxpyI64":
            raw = encode_avx2_axpy_i64()
            mnemonic = "avx2_axpy_i64 [r8], [r9], r10, r11"
        elif kind == "MovToXmm":
            raw = encode_mov_to_xmm(inst["xmm"], inst["src"])
            mnemonic = f"movq xmm{inst['xmm']}, {inst['src']}"
        elif kind == "MovFromXmm":
            raw = encode_mov_from_xmm0(inst["dst"])
            mnemonic = f"movq {inst['dst']}, xmm0"
        elif kind == "F64BinOp":
            raw = encode_f64_binop(inst["op"])
            mnem = {"+": "addsd", "-": "subsd", "*": "mulsd", "/": "divsd"}[inst["op"]]
            mnemonic = f"{mnem} xmm0, xmm1"
        elif kind == "F64Cmp":
            raw = encode_f64_cmp()
            mnemonic = "ucomisd xmm0, xmm1"
        elif kind == "LoadFrame64":
            raw = encode_load_frame64(inst["dst"], inst["offset"])
            mnemonic = f"mov {inst['dst']}, [rbp {inst['offset']:+d}]"
        elif kind == "StoreFrame64":
            raw = encode_store_frame64(inst["offset"], inst["src"])
            mnemonic = f"mov [rbp {inst['offset']:+d}], {inst['src']}"
        elif kind == "Syscall":
            raw = encode_syscall()
            mnemonic = "syscall"
        else:
            raise ValueError(f"Unsupported Core 1 instruction node: {kind}")

        encoded.append(
            {
                "node": "EncodedInst",
                "layer": "core0",
                "bytes": raw.hex(),
                "mnemonic": mnemonic,
                "span": copy_span(inst["span"]),
                "tags": copy_tags(inst["tags"]),
            }
        )

    out: dict[str, Any] = {
        "node": "MachineCode",
        "layer": "core0",
        "arch": ir["arch"],
        "span": copy_span(ir["span"]),
        "tags": copy_tags(ir["tags"]),
        "instructions": encoded,
    }
    fn_symbols = [
        {"name": lbl[len(".L_fn_") :], "offset": off}
        for lbl, off in code_label_offsets.items()
        if lbl.startswith(".L_fn_") and not lbl.endswith("_epilogue")
    ]
    if fn_symbols:
        out["symbols"] = fn_symbols
    if rodata_out:
        out["rodata"] = rodata_out
    if pe_relocs:
        out["pe_relocs"] = pe_relocs
    if "simd_diagnostics" in ir:
        out["simd_diagnostics"] = list(ir["simd_diagnostics"])
    validate_ir(out, "core0")
    return out
