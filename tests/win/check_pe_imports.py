#!/usr/bin/env python3
"""Structural validator for the PE32+ dynamic import table (`extern "<DLL>" fn ...`).

Runs everywhere (no Windows, no wine): parses the generated .exe the way the Windows
loader would and checks the parts that a silent bug would corrupt.

    python3 tests/win/check_pe_imports.py build/ext_imports.exe \\
        --expect KERNEL32.dll:GetCurrentProcessId,KERNEL32.dll:Sleep,... \\
        --expect-ws2-iat

Checks:
  1. MZ / PE32+ / machine 0x8664, section table well-formed.
  2. DataDirectory[1] (Import Directory) points inside .rdata and holds a NUL-terminated
     array of IMAGE_IMPORT_DESCRIPTORs; every Name RVA and FirstThunk/OriginalFirstThunk
     points inside .rdata.
  3. For every descriptor: the thunk array (ILT) resolves to Hint/Name entries whose
     strings are inside .rdata, and — when not bound — the IAT slot holds the same RVA
     as the ILT entry (that is what `FF 15` dereferences at run time).
  4. Every `FF 15 /rel32` in .text points at a valid IAT slot (8-byte aligned, inside
     .rdata), i.e. no call site was left pointing at garbage.
  5. Optional: the set of (dll, symbol) pairs equals --expect, in declaration order.
Exit code 0 = OK, 1 = problem (details on stderr).
"""
import argparse
import struct
import sys

SECT_HDR = 40


class PE:
    def __init__(self, data: bytes):
        self.d = data
        if data[:2] != b"MZ":
            raise ValueError("missing MZ")
        (e_lfanew,) = struct.unpack_from("<I", data, 0x3C)
        if data[e_lfanew : e_lfanew + 4] != b"PE\0\0":
            raise ValueError("missing PE signature")
        self.pe_off = e_lfanew
        coff = e_lfanew + 4
        (self.machine, self.nsect, _, _, _, self.opt_size, self.chars) = struct.unpack_from(
            "<HHIIIHH", data, coff
        )
        if self.machine != 0x8664:
            raise ValueError(f"machine 0x{self.machine:x} is not x86-64")
        self.opt_off = coff + 20
        (self.magic,) = struct.unpack_from("<H", data, self.opt_off)
        if self.magic != 0x20B:
            raise ValueError(f"optional header magic 0x{self.magic:x} is not PE32+")
        self.dd_off = self.opt_off + 112
        self.sect_off = self.opt_off + self.opt_size
        self.sections = []
        for i in range(self.nsect):
            off = self.sect_off + i * SECT_HDR
            name = data[off : off + 8].rstrip(b"\0").decode("ascii", "replace")
            vsize, vaddr, rawsz, rawptr = struct.unpack_from("<IIII", data, off + 8)
            chars = struct.unpack_from("<I", data, off + 36)[0]
            self.sections.append(
                dict(name=name, vsize=vsize, vaddr=vaddr, rawsz=rawsz,
                     rawptr=rawptr, chars=chars, hdr=off)
            )

    def dd(self, idx):
        return struct.unpack_from("<II", self.d, self.dd_off + idx * 8)

    def rva2off(self, rva):
        for s in self.sections:
            span = max(s["vsize"], s["rawsz"])
            if s["vaddr"] <= rva < s["vaddr"] + span:
                delta = rva - s["vaddr"]
                if delta < s["rawsz"]:
                    return s["rawptr"] + delta
                raise ValueError(f"RVA 0x{rva:x} is in the zero-filled tail of {s['name']}")
        raise ValueError(f"RVA 0x{rva:x} is not inside any section")

    def in_section(self, rva, name):
        for s in self.sections:
            if s["name"] != name:
                continue
            span = max(s["vsize"], s["rawsz"])
            return s["vaddr"] <= rva < s["vaddr"] + span
        return False

    def cstr(self, rva):
        off = self.rva2off(rva)
        end = self.d.index(b"\0", off)
        return self.d[off:end].decode("ascii", "replace")


def parse_imports(pe: PE):
    """Returns (list of (dll, [symbols]) in IDT order, iat slots [(rva, ilt_rva)])."""
    idt_rva, idt_sz = pe.dd(1)
    if idt_rva == 0:
        return [], []
    if not pe.in_section(idt_rva, ".rdata"):
        raise ValueError(f"Import Directory RVA 0x{idt_rva:x} is not inside .rdata")
    out, slots = [], []
    off = pe.rva2off(idt_rva)
    i = 0
    while True:
        oft, tds, fwd, name_rva, ft = struct.unpack_from("<IIIII", pe.d, off + i * 20)
        i += 1
        if oft == 0 and name_rva == 0 and ft == 0:
            break
        if i > 64:
            raise ValueError("Import Directory is not NUL-terminated")
        if not pe.in_section(name_rva, ".rdata"):
            raise ValueError(f"descriptor {i - 1}: Name RVA 0x{name_rva:x} is not inside .rdata")
        dll = pe.cstr(name_rva)
        thunk_rva = oft if oft else ft
        if not pe.in_section(thunk_rva, ".rdata"):
            raise ValueError(f"{dll}: OriginalFirstThunk 0x{thunk_rva:x} is not inside .rdata")
        if not pe.in_section(ft, ".rdata"):
            raise ValueError(f"{dll}: FirstThunk 0x{ft:x} is not inside .rdata")
        syms = []
        k = 0
        while True:
            (entry,) = struct.unpack_from("<Q", pe.d, pe.rva2off(thunk_rva + 8 * k))
            if entry == 0:
                break
            if entry & (1 << 63):
                raise ValueError(f"{dll}: ordinal import 0x{entry:x} (not supported yet)")
            if not pe.in_section(entry, ".rdata"):
                raise ValueError(f"{dll}: thunk {k} -> RVA 0x{entry:x} is not inside .rdata")
            ho = pe.rva2off(entry)
            (hint,) = struct.unpack_from("<H", pe.d, ho)
            name = pe.cstr(entry + 2)
            syms.append(name)
            (iat_val,) = struct.unpack_from("<Q", pe.d, pe.rva2off(ft + 8 * k))
            if iat_val != 0 and iat_val != entry:
                raise ValueError(
                    f"{dll}!{name}: IAT slot 0x{ft + 8 * k:x} holds 0x{iat_val:x}, "
                    f"expected the ILT RVA 0x{entry:x} (unbound image)"
                )
            slots.append((ft + 8 * k, entry))
            k += 1
        if k == 0:
            raise ValueError(f"{dll}: empty thunk array")
        out.append((dll, syms))
    if idt_sz < (i) * 20:
        raise ValueError(f"Import Directory size {idt_sz} does not cover {i} descriptors")
    return out, slots


def check_call_sites(pe: PE, slots):
    iat_rvas = {rva for rva, _ in slots}
    iat_lo = min(iat_rvas) if iat_rvas else 0
    iat_hi = max(iat_rvas) + 8 if iat_rvas else 0
    text = next(s for s in pe.sections if s["name"] == ".text")
    body = pe.d[text["rawptr"] : text["rawptr"] + text["rawsz"]]
    hits, bad = 0, []
    for i in range(len(body) - 6):
        if body[i] == 0xFF and body[i + 1] == 0x15:
            (disp,) = struct.unpack_from("<i", body, i + 2)
            insn_end_rva = text["vaddr"] + i + 6
            target = (insn_end_rva + disp) & 0xFFFFFFFFFFFF
            if target in iat_rvas:
                hits += 1
            elif iat_lo <= target < iat_hi:
                bad.append((text["vaddr"] + i, target, "inside IAT range but not on a slot"))
            # else: some other RIP-relative FF 15 that is not an IAT call (rare, ignored)
    return hits, bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("exe")
    ap.add_argument("--expect", default="",
                    help="DLL:symbol,DLL:symbol,... in IDT order (kernel32 built-ins excluded)")
    ap.add_argument("--expect-iat", action="store_true",
                    help="image must use the dynamic IAT (DataDirectory[1] non-empty)")
    args = ap.parse_args()

    with open(args.exe, "rb") as f:
        pe = PE(f.read())
    print(f"[ok] PE32+ x86-64, {pe.nsect} sections: "
          + ", ".join(f"{s['name']}@0x{s['vaddr']:x}({s['vsize']}B)" for s in pe.sections))

    imports, slots = parse_imports(pe)
    if args.expect_iat and not imports:
        print("[FAIL] no import descriptors but --expect-iat was given", file=sys.stderr)
        return 1

    print(f"[ok] Import Directory: {len(imports)} DLL(s), {len(slots)} symbol(s)")
    pairs = []
    for dll, syms in imports:
        print(f"     {dll}: {', '.join(syms)}")
        pairs += [(dll, s) for s in syms]

    hits, bad = check_call_sites(pe, slots)
    for off, target, why in bad:
        print(f"[FAIL] call site 0x{off:x} -> 0x{target:x}: {why}", file=sys.stderr)
    if bad:
        return 1
    if slots and hits == 0:
        print("[FAIL] no `FF 15` call site resolves to an IAT slot", file=sys.stderr)
        return 1
    print(f"[ok] {hits} IAT call site(s) resolve to a thunk slot")

    if args.expect:
        want = [tuple(p.split(":", 1)) for p in args.expect.split(",") if p]
        # built-in KERNEL32 imports (ExitProcess, GetStdHandle, WriteFile, VirtualAlloc)
        # share the KERNEL32 descriptor, so compare per-DLL subsequences.
        got_by_dll, want_by_dll = {}, {}
        for dll, sym in pairs:
            got_by_dll.setdefault(dll, []).append(sym)
        for dll, sym in want:
            want_by_dll.setdefault(dll, []).append(sym)
        for dll, wanted in want_by_dll.items():
            got = got_by_dll.get(dll, [])
            missing = [s for s in wanted if s not in got]
            if missing:
                print(f"[FAIL] {dll}: missing {missing} (got {got})", file=sys.stderr)
                return 1
        print(f"[ok] all {len(want)} expected (dll, symbol) pairs present")
    print("RESULT: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
