"""GNU `as` verification oracle backend (strictly for differential testing)."""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path
from typing import Any

from strata.backend.x86_64 import _reg_info
from strata.ir.validator import validate_ir


def _gas_label(label: str) -> str:
    return ".L" + label.lstrip(".").replace(".", "_")


def core1_to_gas(core1_ir: dict[str, Any]) -> str:
    """Translate Core 1 x86-64 IR into GNU `as` AT&T syntax assembly."""
    validate_ir(core1_ir, "core1")
    lines = [".text", ".global _start", "_start:"]
    for inst in core1_ir["instructions"]:
        kind = inst["node"]
        if kind == "MovImm":
            dst = inst["dst"]
            val = inst["value"]
            _, _, reg32 = _reg_info(dst)
            if 0 <= val <= 0xFFFFFFFF:
                lines.append(f"  movl ${val}, %{reg32}")
            else:
                lines.append(f"  movabsq ${val}, %{dst}")
        elif kind == "MovSym":
            dst = inst["dst"]
            sym = _gas_label(inst["symbol"])
            lines.append(f"  leaq {sym}(%rip), %{dst}")
        elif kind == "MovReg":
            lines.append(f"  movq %{inst['src']}, %{inst['dst']}")
        elif kind == "AddReg":
            lines.append(f"  addq %{inst['src']}, %{inst['dst']}")
        elif kind == "SubReg":
            lines.append(f"  subq %{inst['src']}, %{inst['dst']}")
        elif kind == "MulReg":
            lines.append(f"  imulq %{inst['src']}, %{inst['dst']}")
        elif kind == "NegReg":
            lines.append(f"  negq %{inst['dst']}")
        elif kind == "Cqo":
            lines.append("  cqto")
        elif kind == "IdivReg":
            lines.append(f"  idivq %{inst['src']}")
        elif kind == "AndReg":
            lines.append(f"  andq %{inst['src']}, %{inst['dst']}")
        elif kind == "OrReg":
            lines.append(f"  orq %{inst['src']}, %{inst['dst']}")
        elif kind == "XorReg":
            lines.append(f"  xorq %{inst['src']}, %{inst['dst']}")
        elif kind == "ShlCl":
            lines.append(f"  shlq %cl, %{inst['dst']}")
        elif kind == "SarCl":
            lines.append(f"  sarq %cl, %{inst['dst']}")
        elif kind == "CmpReg":
            lines.append(f"  cmpq %{inst['right']}, %{inst['left']}")
        elif kind == "Jcc":
            lines.append(f"  {inst['cond']}.d32 {_gas_label(inst['target'])}")
        elif kind == "Jmp":
            lines.append(f"  jmp.d32 {_gas_label(inst['target'])}")
        elif kind == "Label":
            lines.append(f"{_gas_label(inst['name'])}:")
        elif kind == "PushReg":
            lines.append(f"  pushq %{inst['reg']}")
        elif kind == "PopReg":
            lines.append(f"  popq %{inst['reg']}")
        elif kind == "Call":
            lines.append(f"  call {_gas_label(inst['target'])}")
        elif kind == "Ret":
            lines.append("  ret")
        elif kind == "ShlImm":
            lines.append(f"  shlq ${inst['imm']}, %{inst['dst']}")
        elif kind == "SarImm":
            lines.append(f"  sarq ${inst['imm']}, %{inst['dst']}")
        elif kind == "LoadMem64":
            lines.append(f"  movq (%{inst['addr']}), %{inst['dst']}")
        elif kind == "LoadMem64Idx":
            disp = inst.get("disp", 0)
            off = f"{disp}" if disp else ""
            lines.append(f"  movq {off}(%{inst['base']}, %{inst['index']}, 8), %{inst['dst']}")
        elif kind == "LoadMemByte":
            lines.append(f"  movzbq (%{inst['addr']}), %{inst['dst']}")
        elif kind == "StoreMem64":
            lines.append(f"  movq %{inst['src']}, (%{inst['addr']})")
        elif kind == "StoreMem64Idx":
            disp = inst.get("disp", 0)
            off = f"{disp}" if disp else ""
            lines.append(f"  movq %{inst['src']}, {off}(%{inst['base']}, %{inst['index']}, 8)")
        elif kind == "AddMem64Idx":
            disp = inst.get("disp", 0)
            off = f"{disp}" if disp else ""
            lines.append(f"  addq %{inst['src']}, {off}(%{inst['base']}, %{inst['index']}, 8)")
        elif kind == "Lea2xImm":
            disp = inst.get("disp", 0)
            off = f"{disp}" if disp else ""
            lines.append(f"  leaq {off}(%{inst['src']}, %{inst['src']}, 1), %{inst['dst']}")
        elif kind == "StoreByte":
            low8 = {"rax": "al", "rcx": "cl", "rdx": "dl", "rbx": "bl"}.get(inst["src"], f"{inst['src']}b")
            lines.append(f"  movb %{low8}, (%{inst['addr']})")
        elif kind == "AddImm":
            lines.append(f"  addq ${inst['imm']}, %{inst['dst']}")
        elif kind == "SubImm":
            lines.append(f"  subq ${inst['imm']}, %{inst['dst']}")
        elif kind == "CmpImm":
            lines.append(f"  cmpq ${inst['imm']}, %{inst['dst']}")
        elif kind == "AndImm":
            lines.append(f"  andq ${inst['imm']}, %{inst['dst']}")
        elif kind == "OrImm":
            lines.append(f"  orq ${inst['imm']}, %{inst['dst']}")
        elif kind == "XorImm":
            lines.append(f"  xorq ${inst['imm']}, %{inst['dst']}")
        elif kind == "Avx2ZeroYmm0":
            lines.append("  vpxor %ymm0, %ymm0, %ymm0")
        elif kind == "Avx2LoadYmm":
            lines.append(f"  vmovdqu (%{inst['addr']}), %ymm{inst['ymm']}")
        elif kind == "Avx2CmpYmm":
            mnem = "vpcmpgtq" if inst["op"] == ">" else "vpcmpeqq"
            lines.append(f"  {mnem} %ymm2, %ymm1, %ymm1")
        elif kind == "Avx2SubYmm0":
            lines.append("  vpsubq %ymm1, %ymm0, %ymm0")
        elif kind == "Avx2AddYmm0":
            lines.append("  vpaddq %ymm1, %ymm0, %ymm0")
        elif kind == "Avx2HsumYmm0ToRax":
            lines.extend(
                [
                    "  vextracti128 $1, %ymm0, %xmm1",
                    "  vpaddq %xmm1, %xmm0, %xmm0",
                    "  vpsrldq $8, %xmm0, %xmm1",
                    "  vpaddq %xmm1, %xmm0, %xmm0",
                    "  vmovq %xmm0, %rax",
                ]
            )
        elif kind == "Avx2ZeroUpper":
            lines.append("  vzeroupper")
        elif kind == "Avx2AxpyI64":
            uid = len(lines)
            lines.extend(
                [
                    "  cmpq $4, %r11",
                    f"  jl .L_axpy_tail_{uid}",
                    "  vmovq %r10, %xmm1",
                    "  vpbroadcastq %xmm1, %ymm1",
                    "  vpsrlq $32, %ymm1, %ymm2",
                    f".L_axpy_vec_{uid}:",
                    "  vmovdqu (%r9), %ymm0",
                    "  vpmuludq %ymm1, %ymm0, %ymm3",
                    "  vpmuludq %ymm2, %ymm0, %ymm4",
                    "  vpsrlq $32, %ymm0, %ymm5",
                    "  vpmuludq %ymm1, %ymm5, %ymm5",
                    "  vpaddq %ymm5, %ymm4, %ymm4",
                    "  vpsllq $32, %ymm4, %ymm4",
                    "  vpaddq %ymm4, %ymm3, %ymm3",
                    "  vpaddq (%r8), %ymm3, %ymm3",
                    "  vmovdqu %ymm3, (%r8)",
                    "  addq $32, %r8",
                    "  addq $32, %r9",
                    "  subq $4, %r11",
                    "  cmpq $4, %r11",
                    f"  jge .L_axpy_vec_{uid}",
                    "  vzeroupper",
                    f".L_axpy_tail_{uid}:",
                    "  testq %r11, %r11",
                    f"  jle .L_axpy_done_{uid}",
                    f".L_axpy_ts_{uid}:",
                    "  movq (%r9), %rax",
                    "  imulq %r10, %rax",
                    "  addq %rax, (%r8)",
                    "  addq $8, %r8",
                    "  addq $8, %r9",
                    "  subq $1, %r11",
                    f"  jnz .L_axpy_ts_{uid}",
                    f".L_axpy_done_{uid}:",
                ]
            )
        elif kind == "MovToXmm":
            lines.append(f"  movq %{inst['src']}, %xmm{inst['xmm']}")
        elif kind == "MovFromXmm":
            lines.append(f"  movq %xmm0, %{inst['dst']}")
        elif kind == "F64BinOp":
            mnem = {"+": "addsd", "-": "subsd", "*": "mulsd", "/": "divsd"}[inst["op"]]
            lines.append(f"  {mnem} %xmm1, %xmm0")
        elif kind == "F64Cmp":
            lines.append("  ucomisd %xmm1, %xmm0")
        elif kind == "LoadFrame64":
            lines.append(f"  movq {inst['offset']}(%rbp), %{inst['dst']}")
        elif kind == "StoreFrame64":
            lines.append(f"  movq %{inst['src']}, {inst['offset']}(%rbp)")
        elif kind == "Syscall":
            lines.append("  syscall")
        else:
            raise ValueError(f"Unsupported Core 1 instruction for gas oracle: {kind}")

    ro_entries = [e for e in core1_ir.get("rodata", []) if not e["label"].startswith(".global.")]
    rw_entries = [e for e in core1_ir.get("rodata", []) if e["label"].startswith(".global.")]
    for entry in ro_entries:
        lines.append(f"{_gas_label(entry['label'])}:")
        raw = bytes.fromhex(entry["bytes"])
        if raw:
            byte_list = ", ".join(f"0x{b:02x}" for b in raw)
            lines.append(f"  .byte {byte_list}")
    if rw_entries:
        lines.append("  .skip 0x1000")
        for entry in rw_entries:
            lines.append(f"{_gas_label(entry['label'])}:")
            raw = bytes.fromhex(entry["bytes"])
            if raw:
                byte_list = ", ".join(f"0x{b:02x}" for b in raw)
                lines.append(f"  .byte {byte_list}")

    return "\n".join(lines) + "\n"


def assemble_text_bytes(asm_source: str) -> bytes:
    """Assemble x86-64 GNU `as` source and extract the raw `.text` section bytes."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        src_path = tmp_dir / "oracle.s"
        obj_path = tmp_dir / "oracle.o"
        bin_path = tmp_dir / "oracle.bin"
        src_path.write_text(asm_source, encoding="utf-8")

        as_res = subprocess.run(
            ["as", "--64", "-o", str(obj_path), str(src_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        if as_res.returncode != 0:
            raise RuntimeError(f"GNU as failed:\n{as_res.stderr}")

        oc_res = subprocess.run(
            ["objcopy", "-O", "binary", "--only-section=.text", str(obj_path), str(bin_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        if oc_res.returncode != 0:
            raise RuntimeError(f"objcopy failed:\n{oc_res.stderr}")

        return bin_path.read_bytes()
