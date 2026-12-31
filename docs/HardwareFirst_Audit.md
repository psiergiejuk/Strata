# Hardware-First — Phase 0 Audit (forensic trace & inventory)

Companion to [HardwareFirst.md](HardwareFirst.md). This is the **Phase 0 deliverable**
(HardwareFirst.md §14 Phase 0 / §19): a source-level forensic trace of the current
compiler plus a structured optimization inventory. **No code was changed** — this is a
baseline, not a rewrite.

**Date:** 2026-12-30
**Baseline commit:** `952e3a8` (`arena/1d8641da-strata`; identical code to `main` `d878908`)
**Build identity:** `strata 0.9.110`; `stratac` 801616 B (sha256 `3240908037eeef04…`),
`strata` 312096 B (sha256 `d9ee7feb6723…`).
**Note:** the working tree carries 4 pending, unrelated source-buffer edits
(`00_state/40_stmt_fn/70_main/79_arm64_state`, 1 MiB→2 MiB). The source-read buffer does
**not** affect codegen or the optimization architecture audited here; representative
program output is byte-identical to the committed baseline.

---

## 1. Compilation call graph (parse entry → emitted bytes)

The compiler is a **single-pass, direct-emission** design. There is no structured
machine-level IR (no CFG, no SSA, no def-use chains). The only "IR" is:

1. the **token table** `tok[]` (lexer output, `20_lexer.core`), and
2. the **SoA compiler tables** (`fns`, `vars`, `tbls`, `structs`, … in `00_state.core`), and
3. the **emitted byte buffer** `code[]` (machine code grows in place).

Top-level flow (`compile_program()`, `40_stmt_fn.core:3587`):

```text
compile_program()
  ├─ emit prologue bytes directly (frame, stack guard, __argc/__argv/__envp)
  └─ loop { parse_stmt() }            # 40_stmt_fn / 41_stmt_parts
        └─ parse_expr / parse_decl    # 30_symbols_expr / 32_decls
              └─ emit_* (bytes)       # 10_emit_helpers / 50_emitters
                    └─ late peepholes # 36_loop_opt / 37_inline_tco (scan tokens+bytes)
```

`parse_stmt()` emits machine bytes **as it parses**; optimizations run afterwards over the
already-emitted `code[]` buffer and/or re-scan `tok[]`. This is the "late-repair" pattern
(HardwareFirst.md §4.1).

**Backends** (selected at compile time, each emits bytes directly):
- x86-64: `10_emit_helpers`, `50_emitters`, `36_loop_opt`, `37_inline_tco`, `35_simd_kernels`
- ARM64 (AArch64): `78_arm64_enc`, `79_arm64_state`, `80_arm64`, `81_arm64_stmt`
- RV32 (esp32-c3): `77_rv32`

---

## 2. Parser → emitter coupling (quantified)

`emit_*` call-sites inside parsing modules (the doc's core claim, measured):

| Parsing file | `parse_*` fns | `emit_*` call-sites |
|---|---:|---:|
| `20_lexer.core` | 1 | 0 |
| `30_symbols_expr.core` | 27 | **455** |
| `32_decls.core` | 10 | **129** |
| `40_stmt_fn.core` | 22 | **307** |
| `41_stmt_parts.core` | 11 | **93** |
| **total (parsing)** | **71** | **984** |

Codegen files: `10_emit_helpers` 235, `35_simd_kernels` **853**, `36_loop_opt` 148,
`37_inline_tco` 135, `50_emitters` 8.

**Finding:** parsing and machine-code generation are deeply interleaved (984 emitter
call-sites in parsing modules). Confirms HardwareFirst.md §3.1/§3.2.

---

## 3. Token-inspect vs byte-inspect (late-repair evidence)

| File | `tok.*` reads (token rescan) | `code[]`/`g_code_len` refs (byte inspect) | `emit_*` byte emits | `patch_*` byte patches |
|---|---:|---:|---:|---:|
| `36_loop_opt.core` | 90 | 113 | 146 | 2 |
| `37_inline_tco.core` | 165 | 88 | 123 | 18 |

**Finding:** both optimization modules **mix** token-shape recognition with emitted-byte
inspection/patching. Optimizations rediscover source facts (variable identity, loop
invariance, expression shape) from `tok[]`, and rewrite already-emitted bytes. This is the
exact pattern HardwareFirst.md §4 asks to move earlier.

---

## 4. Optimization inventory (HardwareFirst.md §19.8 columns)

`repr` = current representation; `tgt` = target dependency; `fb` = current fallback;
`stage` = proposed destination (HardwareFirst.md §7/§11).

### 4.1 `35_simd_kernels.core` — SIMD tensor kernels + CPUID

| Optimization | Trigger | Required facts | repr | tgt | fb | stage |
|---|---|---|---|---|---|---|
| CPUID probes `__cpu_has_avx2_fma`/`__cpu_has_avx512` | builtin name in expr | none (runtime CPUID) | direct bytes | x86-64 (0 on win64) | returns 0 | runtime dispatch layer |
| AVX2/AVX-512 kernels (dot, ewise, gemm, softmax, layernorm, gelu, conv) | builtin name | shape/dtype (implicit) | hand-written asm bytes | x86-64 (AVX2/AVX-512) | scalar SSE2 accessors | CPU kernel lib + dispatch |

### 4.2 `36_loop_opt.core` — x86-64 local loop/addressing

| Optimization | Trigger | Required facts | repr | tgt | fb | stage |
|---|---|---|---|---|---|---|
| `.bss` column folding (`emit_load_tbl_col_ptr`) | `tbl.col[idx]` token shape | table in BSS, column offset | lea+SIB bytes | x86-64 (SIB) | generic load | data layout + backend addressing |
| SIB loads/stores (`emit_sib_tbl_*`, `emit_sib_buf_*`) | table/buf access token shape | elem width, index reg | SIB bytes | x86-64 (SIB) | generic load | x86 backend addressing |
| cmp+jcc fusion (`scan_simple_cmp`, `parse_cond_jfalse_push`) | if/loop condition token shape | comparison shape | cmp+jcc bytes | x86-64 | generic cmp+branch | MIR branch form + backend select |
| register promotion r12–r15 (`loop_reg_enter`, `idx_reg_fast`) | hot local i64 in loop (token) | liveness within loop | mov to/from r12–r15 | x86-64 (callee-saved) | stack slot | MIR liveness + backend regalloc |
| cmov fast path (`try_if_cmov`) | if/else yielding a value (token) | branch shape | cmov bytes | x86-64 | branch | backend selection |

### 4.3 `37_inline_tco.core` — inlining / TCO / intrinsics / peepholes / loops

| Optimization | Trigger | Required facts | repr | tgt | fb | stage |
|---|---|---|---|---|---|---|
| leaf inlining (`mark_fn_inlineable`, `try_inline_expr_call`) | call to leaf-expr fn (token) | leaf expr, all-i64 params, size ≤ limit | inlined bytes | target-indep. (emission x86) | call | HIR/MIR inlining |
| TCO (`scan_fn_has_direct_tco`, `try_emit_direct_tco`) | tail self-call (token) | tail position, param count | jmp loop | target-indep. (ABI-aware) | call | MIR + backend legality |
| memory intrinsics (`emit_mem_copy_move/fill/eq/ld_w/st_w`) | `__mem_*` builtin (token) | width, direction | rep movs/stos or loop | x86-64 (rep) | loop | semantic intrinsic + target lowering |
| emitted-byte peepholes (`try_peep_setcc_jcc`, `try_peep_add_reg_imm8`, `try_peep_xor_shift`, `try_peep_binop_abs32`, `try_peep_add_lea`, `try_peep_add_lea_scaled`) | **emitted byte pattern** | instruction sequence | byte rewrite | x86-64 | none (optional) | backend peephole |
| stack compound (`try_stack_compound`, `try_stack_incdec_assign`) | compound assign (token) | var slot, op | stack-op bytes | x86-64 | generic | MIR + backend |
| loop inversion (`can_invert_loop`) | loop condition (token) | loop shape | inverted branch | target-indep. (branch cost) | normal loop | MIR / target-aware |
| LICM (`glicm_*`, `_loop_glicm_enter`) | invariant global read in call-free loop (token) | global read, no calls | hoisted load | target-indep. | reload/iter | MIR LICM |
| AVX2 auto-vectorizer (`_avx2_try_axpy`, `_avx2_try_stream`, `try_avx2_loop_vec`) | **exact AXPY/stream token shape** | exact token sequence, BSS tables, i64 | AVX2 ymm bytes | x86-64 (AVX2, CPUID-gated) | scalar loop | MIR vectorization legality + target-aware planning |

### 4.4 `80_arm64.core` — ARM64 backend (semantics repeated per target)

| Optimization | Trigger | Required facts | repr | tgt | fb | stage |
|---|---|---|---|---|---|---|
| ARM64 expression parsing (`a64_parse_*`) | `--arm64` target | full expression semantics | AArch64 bytes | ARM64 | none (separate path) | shared frontend + ARM backend |
| `a64_emit_i64_range_check` (f64→i64) | `i64(f64)` cast | range/NaN | AArch64 fcmp+bcond | ARM64 | panic | shared semantic + target lowering |

**Finding:** ARM64 re-implements expression parsing and semantic checks that x86-64 also
implements (e.g. `i64(f64)` range check exists on both). Confirms HardwareFirst.md §3.2.D
(semantics/lowering repeated per target → divergence risk).

---

## 5. Representative outputs (binary size + compiler `--xray`)

Same source compiled to x86-64 and ARM64 (`build/stratac`, `--xray` = compiler's own report):

| Program | x86-64 size | x86-64 `--xray` | ARM64 size | Notes |
|---|---:|---|---:|---|
| scalar (`add`, print) | 975 B | 1 fn, 0 AVX2, 975 B | 131080 B | ARM64 padded to 128 KB (see §6) |
| counted loop (accumulator over `table`) | 952 B | 1 fn, 0 AVX2, 952 B | 131080 B | reg promotion + cmp/jcc fusion fire |
| AXPY on BSS tables | 760 B | 1 fn, **0 AVX2** | 65544 B | **auto-vectorizer did NOT fire** on this shape |
| tensor matmul (`std.tensor`) | 177912 B | **423 fns**, 0 AVX2, 177912 B | **COMPILE FAIL** | ARM64 experimental subset lacks `std.tensor` |

**Findings:**
- The AVX2 **auto-vectorizer is a narrow token-pattern matcher**: a natural AXPY loop
  (`a.x[i] = a.x[i] + b.x[i]`) did **not** trigger it (0 AVX2 loops). It recognizes exact
  token sequences, not general loops — direct evidence for HardwareFirst.md §4/§7
  (vectorization legality must be decided from data-flow, not token shape).
- `std.tensor` inlines **423 functions** into one binary (177 KB) — the tensor path is a
  large inlined library, not a lowering pipeline.

---

## 6. Backend divergence (ELF layout)

For the *same* scalar source:

| | x86-64 | ARM64 |
|---|---|---|
| ELF program headers | 2 | 3 |
| ELF section headers | 0 | 0 |
| File size | 975 B | 131080 B |
| Segment layout | compact | LOAD segments at 64 KB-aligned offsets (0x10000, 0x20000) |

**Finding:** the code content is similar (~0.7 KB), but the ARM64 backend pads the file to
128 KB via 64 KB segment alignment while x86-64 emits a compact 975 B ELF. The two backends
use **independently implemented ELF-emission strategies** — concrete evidence of the
per-target realization divergence HardwareFirst.md §3.2.D warns about. (This is a layout
difference, not a semantic one.)

---

## 7. Known gaps (explicitly listed)

1. **No structured machine IR.** Optimizations operate on `tok[]` and the emitted `code[]`
   buffer; there is no CFG/SSA/def-use representation between parsing and emission.
2. **ARM64 is an experimental subset** (`docs/COMPATIBILITY.md`): rejects unsupported
   constructs, and `std.tensor`/SIMD kernels are x86-64-only (tensor matmul fails on ARM64).
3. **AVX2 auto-vectorizer is pattern-narrow** (token-shape matcher), not a general
   dependence/alias-based vectorizer.
4. **Backend ELF layout diverges** (x86-64 compact vs ARM64 64 KB-aligned padding).
5. **Semantic checks duplicated per target** (e.g. `i64(f64)` range check on x86-64 and
   ARM64 independently).
6. **Tensor path = large inlined library** (423 fns), not a semantic-tensor → kernel
   lowering pipeline.

---

## 8. Phase 0 exit criteria (HardwareFirst.md §14)

- [x] Every major optimization in `35`, `36`, `37` has an owner and classification (§4).
- [x] Representative x86-64 **and** ARM64 paths traced (§1, §5, §6).
- [x] Known gaps explicitly listed (§7).
- [x] Baseline commit + build identity recorded (header).
- [x] Representative binary-size / `--xray` outputs saved (§5).

**Open questions carried to Phase 1** (HardwareFirst.md §18): exact call graph from
`compile_program()` per path; which parser functions emit vs only update state; whether any
structured instruction buffer exists beyond `tok[]`+`code[]`; how register liveness/clobber
is represented today; the actual GPU/tensor lowering path.
