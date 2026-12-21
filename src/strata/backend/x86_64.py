from __future__ import annotations

import struct

_REG_ENCODING: dict[str, tuple[int, bool, str]] = {
    "rax": (0, False, "eax"),
    "rcx": (1, False, "ecx"),
    "rdx": (2, False, "edx"),
    "rbx": (3, False, "ebx"),
    "rsp": (4, False, "esp"),
    "rbp": (5, False, "ebp"),
    "rsi": (6, False, "esi"),
    "rdi": (7, False, "edi"),
    "r8": (0, True, "r8d"),
    "r9": (1, True, "r9d"),
    "r10": (2, True, "r10d"),
    "r11": (3, True, "r11d"),
    "r12": (4, True, "r12d"),
    "r13": (5, True, "r13d"),
    "r14": (6, True, "r14d"),
    "r15": (7, True, "r15d"),
}


def _reg_info(dst: str) -> tuple[int, bool, str]:
    if dst not in _REG_ENCODING:
        raise ValueError(f"Unknown x86-64 register: '{dst}'")
    return _REG_ENCODING[dst]


def encode_mov_imm(dst: str, value: int) -> bytes:
    """Encode `mov dst, value` for x86-64.

    Uses 32-bit zero-extending `mov r32, imm32` for 0 <= value <= 0xFFFFFFFF,
    and 64-bit `movabs r64, imm64` for negative or >32-bit immediates.
    """
    code, is_ext, _ = _reg_info(dst)
    if 0 <= value <= 0xFFFFFFFF:
        prefix = bytes([0x41]) if is_ext else b""
        return prefix + bytes([0xB8 + code]) + struct.pack("<I", value)

    if -(1 << 63) <= value < (1 << 64):
        rex = 0x49 if is_ext else 0x48
        return bytes([rex, 0xB8 + code]) + struct.pack("<Q", value & 0xFFFFFFFFFFFFFFFF)

    raise ValueError(f"Immediate {value} out of 64-bit range")


def format_mov_mnemonic(dst: str, value: int) -> str:
    _, _, reg32 = _reg_info(dst)
    if 0 <= value <= 0xFFFFFFFF:
        return f"mov {reg32}, {value}"
    return f"movabs {dst}, {value}"


def encode_syscall() -> bytes:
    """Encode x86-64 `syscall` instruction (0f 05)."""
    return b"\x0f\x05"


LEA_RIP_SIZE = 7


def encode_lea_rip(dst: str, disp32: int) -> bytes:
    """Encode `lea dst, [rip + disp32]` (7 bytes: REX 8D ModRM disp32)."""
    code, is_ext, _ = _reg_info(dst)
    if not (-(1 << 31) <= disp32 < (1 << 31)):
        raise ValueError(f"RIP-relative displacement {disp32} out of 32-bit signed range")
    rex = 0x4C if is_ext else 0x48
    modrm = (0b00 << 6) | (code << 3) | 0b101
    return bytes([rex, 0x8D, modrm]) + struct.pack("<i", disp32)


def format_lea_rip_mnemonic(dst: str, disp32: int) -> str:
    if disp32 >= 0:
        return f"lea {dst}, [rip + {disp32}]"
    return f"lea {dst}, [rip - {-disp32}]"


def _rex(w: bool = True, r: bool = False, x: bool = False, b: bool = False) -> int:
    return 0x40 | (0x08 if w else 0) | (0x04 if r else 0) | (0x02 if x else 0) | (0x01 if b else 0)


def _encode_rm_r(opcode: int, dst: str, src: str) -> bytes:
    dst_code, dst_ext, _ = _reg_info(dst)
    src_code, src_ext, _ = _reg_info(src)
    rex = _rex(w=True, r=src_ext, b=dst_ext)
    modrm = 0xC0 | (src_code << 3) | dst_code
    return bytes([rex, opcode, modrm])


def encode_mov_reg(dst: str, src: str) -> bytes:
    """Encode 64-bit `mov dst, src` (48/49/4c/4d 89 /r)."""
    return _encode_rm_r(0x89, dst, src)


def encode_add_reg(dst: str, src: str) -> bytes:
    """Encode 64-bit `add dst, src` (48/49/4c/4d 01 /r)."""
    return _encode_rm_r(0x01, dst, src)


def encode_sub_reg(dst: str, src: str) -> bytes:
    """Encode 64-bit `sub dst, src` (48/49/4c/4d 29 /r)."""
    return _encode_rm_r(0x29, dst, src)


def encode_imul_reg(dst: str, src: str) -> bytes:
    """Encode 64-bit `imul dst, src` (REX 0f af /r, dst in reg, src in r/m)."""
    dst_code, dst_ext, _ = _reg_info(dst)
    src_code, src_ext, _ = _reg_info(src)
    rex = _rex(w=True, r=dst_ext, b=src_ext)
    modrm = 0xC0 | (dst_code << 3) | src_code
    return bytes([rex, 0x0F, 0xAF, modrm])


def encode_neg_reg(dst: str) -> bytes:
    """Encode 64-bit `neg dst` (REX f7 /3)."""
    dst_code, dst_ext, _ = _reg_info(dst)
    rex = _rex(w=True, b=dst_ext)
    modrm = 0xC0 | (3 << 3) | dst_code
    return bytes([rex, 0xF7, modrm])


def encode_cqo() -> bytes:
    """Encode `cqo` sign-extending rax into rdx:rax (48 99)."""
    return b"\x48\x99"


def encode_idiv_reg(src: str) -> bytes:
    """Encode 64-bit `idiv src` (REX f7 /7)."""
    src_code, src_ext, _ = _reg_info(src)
    rex = _rex(w=True, b=src_ext)
    modrm = 0xC0 | (7 << 3) | src_code
    return bytes([rex, 0xF7, modrm])


JCC_REL32_SIZE = 6
JMP_REL32_SIZE = 5

_JCC_OPCODES: dict[str, int] = {
    "je": 0x84,
    "jne": 0x85,
    "jl": 0x8C,
    "jge": 0x8D,
    "jle": 0x8E,
    "jg": 0x8F,
    "jb": 0x82,
    "jae": 0x83,
    "jbe": 0x86,
    "ja": 0x87,
}


def encode_cmp_reg(left: str, right: str) -> bytes:
    """Encode 64-bit `cmp left, right` (REX 39 /r, sets flags for left - right)."""
    return _encode_rm_r(0x39, left, right)


def encode_jcc_rel32(cond: str, rel32: int) -> bytes:
    """Encode 32-bit near conditional jump `jcc rel32` (0f 8x rel32, 6 bytes)."""
    if cond not in _JCC_OPCODES:
        raise ValueError(f"Unknown x86-64 jcc condition: '{cond}'")
    if not (-(1 << 31) <= rel32 < (1 << 31)):
        raise ValueError(f"Jump offset {rel32} out of 32-bit signed range")
    return bytes([0x0F, _JCC_OPCODES[cond]]) + struct.pack("<i", rel32)


def encode_jmp_rel32(rel32: int) -> bytes:
    """Encode 32-bit near unconditional jump `jmp rel32` (e9 rel32, 5 bytes)."""
    if not (-(1 << 31) <= rel32 < (1 << 31)):
        raise ValueError(f"Jump offset {rel32} out of 32-bit signed range")
    return b"\xe9" + struct.pack("<i", rel32)


CALL_REL32_SIZE = 5


def encode_push_reg(reg: str) -> bytes:
    """Encode 64-bit `push reg` (50+rd or 41 50+rd)."""
    code, is_ext, _ = _reg_info(reg)
    prefix = bytes([0x41]) if is_ext else b""
    return prefix + bytes([0x50 + code])


def encode_pop_reg(reg: str) -> bytes:
    """Encode 64-bit `pop reg` (58+rd or 41 58+rd)."""
    code, is_ext, _ = _reg_info(reg)
    prefix = bytes([0x41]) if is_ext else b""
    return prefix + bytes([0x58 + code])


def encode_call_rel32(rel32: int) -> bytes:
    """Encode 32-bit near relative `call rel32` (e8 rel32, 5 bytes)."""
    if not (-(1 << 31) <= rel32 < (1 << 31)):
        raise ValueError(f"Call offset {rel32} out of 32-bit signed range")
    return b"\xe8" + struct.pack("<i", rel32)


def encode_ret() -> bytes:
    """Encode near `ret` (c3, 1 byte)."""
    return b"\xc3"


def encode_shl_imm(dst: str, imm8: int) -> bytes:
    """Encode 64-bit `shl dst, imm8` (REX d1 /4 for 1, REX c1 /4 ib otherwise)."""
    if not (0 <= imm8 <= 63):
        raise ValueError(f"Shift count {imm8} out of range 0..63")
    dst_code, dst_ext, _ = _reg_info(dst)
    rex = _rex(w=True, b=dst_ext)
    modrm = 0xE0 | dst_code
    if imm8 == 1:
        return bytes([rex, 0xD1, modrm])
    return bytes([rex, 0xC1, modrm, imm8])


def encode_sar_imm(dst: str, imm8: int) -> bytes:
    """Encode 64-bit `sar dst, imm8` (REX d1 /7 for 1, REX c1 /7 ib otherwise)."""
    if not (0 <= imm8 <= 63):
        raise ValueError(f"Shift count {imm8} out of range 0..63")
    dst_code, dst_ext, _ = _reg_info(dst)
    rex = _rex(w=True, b=dst_ext)
    modrm = 0xF8 | dst_code
    if imm8 == 1:
        return bytes([rex, 0xD1, modrm])
    return bytes([rex, 0xC1, modrm, imm8])


def encode_alu_imm(ext: int, dst: str, imm: int) -> bytes:
    """Encode 64-bit ALU reg, imm (REX 83 /ext ib for imm8, REX 81 /ext id for imm32)."""
    dst_code, dst_ext, _ = _reg_info(dst)
    rex = _rex(w=True, b=dst_ext)
    modrm = 0xC0 | ((ext & 7) << 3) | dst_code
    if -128 <= imm <= 127:
        return bytes([rex, 0x83, modrm]) + struct.pack("<b", imm)
    if -(1 << 31) <= imm < (1 << 31):
        return bytes([rex, 0x81, modrm]) + struct.pack("<i", imm)
    raise ValueError(f"ALU immediate {imm} out of signed 32-bit range")


def encode_and_imm(dst: str, imm: int) -> bytes:
    return encode_alu_imm(4, dst, imm)


def encode_or_imm(dst: str, imm: int) -> bytes:
    return encode_alu_imm(1, dst, imm)


def encode_xor_imm(dst: str, imm: int) -> bytes:
    return encode_alu_imm(6, dst, imm)


def _encode_mem64_sib(opcode: int, reg: str, base: str, index: str, disp: int = 0) -> bytes:
    """Encode 64-bit mem op with `[base + index*8 + disp]` SIB addressing."""
    if index == "rsp":
        raise ValueError("rsp cannot be used as an x86-64 SIB index register")
    if not (-(1 << 31) <= disp < (1 << 31)):
        raise ValueError(f"SIB displacement {disp} out of signed 32-bit range")
    reg_code, reg_ext, _ = _reg_info(reg)
    base_code, base_ext, _ = _reg_info(base)
    idx_code, idx_ext, _ = _reg_info(index)
    rex = _rex(w=True, r=reg_ext, x=idx_ext, b=base_ext)
    sib = (0b11 << 6) | (idx_code << 3) | base_code
    if disp == 0 and base_code != 5:
        modrm = (reg_code << 3) | 4
        return bytes([rex, opcode, modrm, sib])
    if -128 <= disp <= 127:
        modrm = 0x40 | (reg_code << 3) | 4
        return bytes([rex, opcode, modrm, sib]) + struct.pack("<b", disp)
    modrm = 0x80 | (reg_code << 3) | 4
    return bytes([rex, opcode, modrm, sib]) + struct.pack("<i", disp)


def encode_load_mem64_idx(dst: str, base: str, index: str, disp: int = 0) -> bytes:
    """Encode `mov dst, [base + index*8 + disp]`."""
    return _encode_mem64_sib(0x8B, dst, base, index, disp)


def encode_store_mem64_idx(base: str, index: str, src: str, disp: int = 0) -> bytes:
    """Encode `mov [base + index*8 + disp], src`."""
    return _encode_mem64_sib(0x89, src, base, index, disp)


def encode_add_mem64_idx(base: str, index: str, src: str, disp: int = 0) -> bytes:
    """Encode `add [base + index*8 + disp], src`."""
    return _encode_mem64_sib(0x01, src, base, index, disp)


def encode_lea_scale2_disp(dst: str, src: str, disp: int = 0) -> bytes:
    """Encode `lea dst, [src + src*1 + disp]` (computes src*2 + disp in 1 instruction)."""
    if src == "rsp":
        raise ValueError("rsp cannot be used as an x86-64 SIB index register")
    if not (-(1 << 31) <= disp < (1 << 31)):
        raise ValueError(f"LEA displacement {disp} out of signed 32-bit range")
    dst_code, dst_ext, _ = _reg_info(dst)
    src_code, src_ext, _ = _reg_info(src)
    rex = _rex(w=True, r=dst_ext, x=src_ext, b=src_ext)
    sib = (src_code << 3) | src_code
    if disp == 0 and src_code != 5:
        modrm = (dst_code << 3) | 4
        return bytes([rex, 0x8D, modrm, sib])
    if -128 <= disp <= 127:
        modrm = 0x40 | (dst_code << 3) | 4
        return bytes([rex, 0x8D, modrm, sib]) + struct.pack("<b", disp)
    modrm = 0x80 | (dst_code << 3) | 4
    return bytes([rex, 0x8D, modrm, sib]) + struct.pack("<i", disp)


def encode_and_reg(dst: str, src: str) -> bytes:
    """Encode 64-bit `and dst, src` (REX 21 /r)."""
    return _encode_rm_r(0x21, dst, src)


def encode_or_reg(dst: str, src: str) -> bytes:
    """Encode 64-bit `or dst, src` (REX 09 /r)."""
    return _encode_rm_r(0x09, dst, src)


def encode_xor_reg(dst: str, src: str) -> bytes:
    """Encode 64-bit `xor dst, src` (REX 31 /r)."""
    return _encode_rm_r(0x31, dst, src)


def encode_shl_cl(dst: str) -> bytes:
    """Encode 64-bit `shl dst, cl` (REX d3 /4)."""
    dst_code, dst_ext, _ = _reg_info(dst)
    rex = _rex(w=True, b=dst_ext)
    return bytes([rex, 0xD3, 0xE0 | dst_code])


def encode_sar_cl(dst: str) -> bytes:
    """Encode 64-bit `sar dst, cl` (REX d3 /7)."""
    dst_code, dst_ext, _ = _reg_info(dst)
    rex = _rex(w=True, b=dst_ext)
    return bytes([rex, 0xD3, 0xF8 | dst_code])


def _encode_mem64(opcode: int, reg: str, addr: str) -> bytes:
    reg_code, reg_ext, _ = _reg_info(reg)
    addr_code, addr_ext, _ = _reg_info(addr)
    rex = _rex(w=True, r=reg_ext, b=addr_ext)
    if addr_code == 4:  # rsp / r12 requires SIB byte
        modrm = (reg_code << 3) | 4
        return bytes([rex, opcode, modrm, 0x24])
    if addr_code == 5:  # rbp / r13 requires mod=01 + disp8=0
        modrm = 0x40 | (reg_code << 3) | 5
        return bytes([rex, opcode, modrm, 0x00])
    modrm = (reg_code << 3) | addr_code
    return bytes([rex, opcode, modrm])


def encode_load_mem64(dst: str, addr: str) -> bytes:
    """Encode 64-bit `mov dst, [addr]` (REX 8b /r)."""
    return _encode_mem64(0x8B, dst, addr)


def encode_load_mem_byte(dst: str, addr: str) -> bytes:
    """Encode zero-extending byte load `movzbq [addr], dst` (REX 0f b6 /r)."""
    dst_code, dst_ext, _ = _reg_info(dst)
    addr_code, addr_ext, _ = _reg_info(addr)
    rex = _rex(w=True, r=dst_ext, b=addr_ext)
    if addr_code == 4:
        return bytes([rex, 0x0F, 0xB6, (dst_code << 3) | 4, 0x24])
    if addr_code == 5:
        return bytes([rex, 0x0F, 0xB6, 0x40 | (dst_code << 3) | 5, 0x00])
    return bytes([rex, 0x0F, 0xB6, (dst_code << 3) | addr_code])


def encode_store_mem64(addr: str, src: str) -> bytes:
    """Encode 64-bit `mov [addr], src` (REX 89 /r)."""
    return _encode_mem64(0x89, src, addr)


def _encode_lock_0f_mem64(op2: int, reg: str, addr: str) -> bytes:
    reg_code, reg_ext, _ = _reg_info(reg)
    addr_code, addr_ext, _ = _reg_info(addr)
    rex = _rex(w=True, r=reg_ext, b=addr_ext)
    if addr_code == 4:
        return bytes([0xF0, rex, 0x0F, op2, (reg_code << 3) | 4, 0x24])
    if addr_code == 5:
        return bytes([0xF0, rex, 0x0F, op2, 0x40 | (reg_code << 3) | 5, 0x00])
    return bytes([0xF0, rex, 0x0F, op2, (reg_code << 3) | addr_code])


def encode_lock_xadd_mem64(addr: str, reg: str) -> bytes:
    """Encode 64-bit `lock xadd [addr], reg` (F0 REX.W 0F C1 /r)."""
    return _encode_lock_0f_mem64(0xC1, reg, addr)


def encode_lock_cmpxchg_mem64(addr: str, reg: str) -> bytes:
    """Encode 64-bit `lock cmpxchg [addr], reg` (F0 REX.W 0F B1 /r)."""
    return _encode_lock_0f_mem64(0xB1, reg, addr)


def encode_mfence() -> bytes:
    """Encode x86-64 `mfence` (0F AE F0)."""
    return b"\x0f\xae\xf0"


def encode_call_reg(reg: str) -> bytes:
    """Encode indirect `call reg` (optional 41 + FF /2)."""
    code, is_ext, _ = _reg_info(reg)
    prefix = bytes([0x41]) if is_ext else b""
    return prefix + bytes([0xFF, 0xD0 | code])


def encode_store_byte(addr: str, src: str) -> bytes:
    """Encode 8-bit `mov byte [addr], src_low8` (88 /r, optional REX, SIB/disp8 for rsp/r12/rbp/r13)."""
    src_code, src_ext, _ = _reg_info(src)
    addr_code, addr_ext, _ = _reg_info(addr)
    need_rex = src_ext or addr_ext or src in ("rsp", "rbp", "rsi", "rdi")
    prefix = bytes([_rex(w=False, r=src_ext, b=addr_ext)]) if need_rex else b""
    if addr_code == 4:  # rsp or r12 requires SIB 0x24
        return prefix + bytes([0x88, (src_code << 3) | 4, 0x24])
    if addr_code == 5:  # rbp or r13 requires mod=01 + disp8=0
        return prefix + bytes([0x88, 0x40 | (src_code << 3) | 5, 0x00])
    modrm = (src_code << 3) | addr_code
    return prefix + bytes([0x88, modrm])


def encode_add_imm8(dst: str, imm8: int) -> bytes:
    """Encode 64-bit `add dst, imm8` (REX 83 /0 ib)."""
    if not (-128 <= imm8 <= 127):
        raise ValueError(f"add imm8 {imm8} out of signed 8-bit range")
    dst_code, dst_ext, _ = _reg_info(dst)
    rex = _rex(w=True, b=dst_ext)
    return bytes([rex, 0x83, 0xC0 | dst_code]) + struct.pack("<b", imm8)


def encode_sub_imm8(dst: str, imm8: int) -> bytes:
    """Encode 64-bit `sub dst, imm8` (REX 83 /5 ib)."""
    if not (-128 <= imm8 <= 127):
        raise ValueError(f"sub imm8 {imm8} out of signed 8-bit range")
    dst_code, dst_ext, _ = _reg_info(dst)
    rex = _rex(w=True, b=dst_ext)
    return bytes([rex, 0x83, 0xE8 | dst_code]) + struct.pack("<b", imm8)


def encode_cmp_imm8(dst: str, imm8: int) -> bytes:
    """Encode 64-bit `cmp dst, imm8` (REX 83 /7 ib)."""
    if not (-128 <= imm8 <= 127):
        raise ValueError(f"cmp imm8 {imm8} out of signed 8-bit range")
    dst_code, dst_ext, _ = _reg_info(dst)
    rex = _rex(w=True, b=dst_ext)
    return bytes([rex, 0x83, 0xF8 | dst_code]) + struct.pack("<b", imm8)


def encode_avx2_zero_ymm0() -> bytes:
    """Encode `vpxor ymm0, ymm0, ymm0`."""
    return bytes.fromhex("c5fdefc0")


def encode_avx2_load_ymm(ymm: int, addr: str) -> bytes:
    """Encode `vmovdqu ymm{0..15}, [addr]` (handles rsp/r12 SIB and rbp/r13 disp8)."""
    if not (0 <= ymm <= 15):
        raise ValueError(f"Invalid YMM register index: {ymm}")
    addr_code, addr_ext, _ = _reg_info(addr)
    r_bit = 0 if (ymm & 8) else 0x80
    b_bit = 0 if addr_ext else 0x20
    vex1 = r_bit | 0x40 | b_bit | 0x01  # X=1, mmmmm=00001 (0F)
    ymm_low = ymm & 7
    if addr_code == 4:
        return bytes([0xC4, vex1, 0x7E, 0x6F, (ymm_low << 3) | 4, 0x24])
    if addr_code == 5:
        return bytes([0xC4, vex1, 0x7E, 0x6F, 0x40 | (ymm_low << 3) | 5, 0x00])
    modrm = (ymm_low << 3) | addr_code
    return bytes([0xC4, vex1, 0x7E, 0x6F, modrm])


def encode_avx2_broadcast_ymm2() -> bytes:
    """Encode `vpbroadcastq ymm2, qword ptr [r9]` (C4 C2 7D 59 11)."""
    return bytes.fromhex("c4c27d5911")


def encode_avx2_cmp_ymm(op: str) -> bytes:
    """Encode `vpcmpgtq ymm1, ymm1, ymm2` ('>'), `vpcmpgtq ymm1, ymm2, ymm1` ('<'), or `vpcmpeqq ymm1, ymm1, ymm2` ('==')."""
    if op == ">":
        return bytes.fromhex("c4e27537ca")
    if op == "<":
        return bytes.fromhex("c4e26d37c9")
    if op == "==":
        return bytes.fromhex("c4e27529ca")
    raise ValueError(f"Unsupported AVX2 compare op: {op}")


def encode_avx2_sub_ymm0() -> bytes:
    """Encode `vpsubq ymm0, ymm0, ymm1` (adds +1 per lane where mask == -1)."""
    return bytes.fromhex("c5fdfbc1")


def encode_avx2_add_ymm0() -> bytes:
    """Encode `vpaddq ymm0, ymm0, ymm1`."""
    return bytes.fromhex("c5fdd4c1")


def encode_avx2_hsum_ymm0_to_rax() -> bytes:
    """Encode horizontal sum of 4x i64 lanes in ymm0 into rax."""
    return bytes.fromhex(
        "c4e37d39c101"  # vextracti128 xmm1, ymm0, 1
        "c5f9d4c1"      # vpaddq xmm0, xmm0, xmm1
        "c5f173d808"    # vpsrldq xmm1, xmm0, 8
        "c5f9d4c1"      # vpaddq xmm0, xmm0, xmm1
        "c4e1f97ec0"    # vmovq rax, xmm0
    )


def encode_avx2_zeroupper() -> bytes:
    """Encode `vzeroupper`."""
    return bytes.fromhex("c5f877")


def encode_avx2_axpy_i64() -> bytes:
    """Encode exact 64-bit AXPY loop: for i in 0..r11: [r8+8*i] += r10 * [r9+8*i] (AVX2 vpmuludq + scalar tail)."""
    return bytes.fromhex(
        "4983fb047c51c4c1f96ecac4e27d59c9c5ed73d120c4c17e6f01c5fdf4d9c5fdf4e2c5d5"
        "73d020c5d5f4e9c5ddd4e5c5dd73f420c5e5d4dcc4c165d418c4c17e7f184983c0204983"
        "c1204983eb044983fb047dc1c5f8774d85db7e18498b01490fafc24901004983c0084983"
        "c1084983eb0175e8"
    )


def encode_mov_to_xmm(xmm: int, src: str) -> bytes:
    """Encode SSE2 `movq xmm{0|1}, src` (66 [48|49] 0f 6e /r)."""
    code, is_ext, _ = _reg_info(src)
    rex = _rex(w=True, b=is_ext)
    modrm = 0xC0 | (xmm << 3) | code
    return bytes([0x66, rex, 0x0F, 0x6E, modrm])


def encode_mov_from_xmm0(dst: str) -> bytes:
    """Encode SSE2 `movq dst, xmm0` (66 [48|49] 0f 7e /r)."""
    code, is_ext, _ = _reg_info(dst)
    rex = _rex(w=True, b=is_ext)
    modrm = 0xC0 | code
    return bytes([0x66, rex, 0x0F, 0x7E, modrm])


def encode_f64_binop(op: str) -> bytes:
    """Encode SSE2 `addsd/subsd/mulsd/divsd xmm0, xmm1`."""
    opcodes = {"+": 0x58, "-": 0x5C, "*": 0x59, "/": 0x5E}
    if op not in opcodes:
        raise ValueError(f"Unsupported f64 op: {op}")
    return bytes([0xF2, 0x0F, opcodes[op], 0xC1])


def encode_f64_cmp() -> bytes:
    """Encode SSE2 `ucomisd xmm0, xmm1` (66 0f 2e c1)."""
    return bytes.fromhex("660f2ec1")


def _encode_rbp_disp(opcode: int, reg: str, offset: int) -> bytes:
    code, is_ext, _ = _reg_info(reg)
    rex = _rex(w=True, r=is_ext)
    if -128 <= offset <= 127:
        return bytes([rex, opcode, 0x45 | (code << 3)]) + struct.pack("<b", offset)
    return bytes([rex, opcode, 0x85 | (code << 3)]) + struct.pack("<i", offset)


def encode_load_frame64(dst: str, offset: int) -> bytes:
    """Encode `mov dst, [rbp + offset]`."""
    return _encode_rbp_disp(0x8B, dst, offset)


def encode_store_frame64(offset: int, src: str) -> bytes:
    """Encode `mov [rbp + offset], src`."""
    return _encode_rbp_disp(0x89, src, offset)


def encode_call_rip_rel32(disp32: int) -> bytes:
    """Encode `call qword ptr [rip + disp32]` (FF 15 <rel32>) for PE64 IAT calls."""
    if not (-(1 << 31) <= disp32 <= (1 << 31) - 1):
        raise ValueError(f"RIP-relative call displacement {disp32} out of signed 32-bit range")
    return b"\xff\x15" + struct.pack("<i", disp32)


def encode_store_rsp_zero(offset: int) -> bytes:
    """Encode `mov qword ptr [rsp + offset], 0` (48 C7 44 24 <off8> 00 00 00 00)."""
    if not (0 <= offset <= 127):
        raise ValueError(f"RSP zero-store offset {offset} out of signed 8-bit non-negative range [0, 127]")
    return bytes([0x48, 0xC7, 0x44, 0x24, offset]) + b"\x00\x00\x00\x00"
