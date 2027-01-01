# Hardware-First — Phase 1: IR Contracts (HIR / MIR / LIR)

Companion to [HardwareFirst.md](HardwareFirst.md) and the
[Phase 0 audit](HardwareFirst_Audit.md). This document **freezes the IR design** before any
optimizer is implemented (HardwareFirst.md §14 Phase 1, §19: "only after this inventory
should the team freeze the exact HIR/MIR/LIR design").

**Status:** Design specification (Phase 1 deliverable). No compiler code is changed yet;
the table schemas below are the implementation target for Phase 2.
**Date:** 2026-12-30
**Baseline:** `952e3a8`, `strata 0.9.110` (see [audit](HardwareFirst_Audit.md) header).

---

## 1. Purpose

Insert an explicit, verifiable representation between parsing and machine emission so that
the facts the Phase 0 audit found being rediscovered too late (types, signedness, FP mode,
purity/effects, aliasing, loop-invariance, def-use, source location) are **carried
explicitly** instead of re-inferred from `tok[]` or the emitted `code[]` buffer.

The IR is **not** the public Core 0–8 model (HardwareFirst.md §2.1). It is an internal
compiler pipeline beneath language-level lowering.

---

## 2. STRATA-specific design constraints

These are hard constraints the IR must satisfy (they shape every schema below):

1. **SoA tables, zero heap.** The IR is stored in static **SoA `table`s** in
   `compiler/src/00_state.core`, exactly like the existing `tok`/`fns`/`vars` tables. No
   `malloc`, no GC, no pointer-chasing. Each column is `i64`.
2. **Self-hosting / bootstrap.** The IR must be written in STRATA and bootstrap to a fixed
   point (`make bootstrap`): legacy seed compiles it → it compiles itself → fixed point.
   Phase 1 adds **only table declarations** (no passes), so the bootstrap is unaffected.
3. **Deterministic dump.** Every level has a stable textual dump (for tests, diffs,
   reproducibility). No addresses, no iteration-order dependence.
4. **Verifier-first.** A verifier rejects malformed IR with stable `E71xx` codes **before**
   any optimization or emission runs.
5. **Source-hygiene ratchet (G5).** New IR code lives in new files (`45_hir`, `46_mir`,
   `47_lir`, `48_verify`) so each stays under the anti-monster ratchet; `00_state.core`
   gains only the table declarations. (Binary-size budget G7 is **deferred** for this work.)

---

## 3. Type system

A small, explicit type id space (encoded as `i64`; a `hir_type` table carries the detail):

| id | type | notes |
|---|---|---|
| 0 | `void` | |
| 1 | `i64` | signedness carried as a flag, not a separate type |
| 2 | `f64` | IEEE-754; FP mode (fast-math) is a flag |
| 3 | `bool` | i1 stored in i64 |
| 4 | `slice` | `[]u8` fat (ptr,len) |
| 5 | `ptr` | raw address |
| 6 | `vec.i64x4` | AVX2 256-bit (4×i64) |
| 7 | `vec.f64x4` | AVX2 256-bit (4×f64) |
| 8 | `struct` | nominal; fields in a side table |

Signedness, FP-fast-math permission, alignment and mutability are **flags on the
value/op**, never re-inferred later (preserves HardwareFirst.md P1).

---

## 4. HIR — typed semantic representation

Preserves everything hard to recover later (HardwareFirst.md §6.1): exact types,
signedness, FP mode, mutability/ownership, purity/effects, alias/escape, bounds/range,
contracts, source spans, compile-time constants.

```strata
table hir_node[32768] {
    kind: i64       # node kind (expr / stmt / decl — see below)
    type: i64       # result type id
    a: i64          # operand node (-1 if none)
    b: i64          # operand node (-1 if none)
    aux: i64        # const index / name offset / arity
    src_tok: i64    # source location (token index) for debug + diagnostics
    flags: i64      # bit0 pure, bit1 mut, bit2 signed, bit3 fast-math, bit4 no-escape
}
table hir_type[1024] {
    kind: i64       # type id (§3)
    lanes: i64      # 1 = scalar
    elem: i64       # element type id (slice/vec)
    width: i64      # bits
}
```

Node kinds (initial): `HIR_CONST, HIR_VAR, HIR_BINOP, HIR_UNOP, HIR_CMP, HIR_CALL,
HIR_INDEX (slice/table elem), HIR_SLICE_LEN, HIR_ADDR, HIR_IF, HIR_LOOP, HIR_ASSIGN,
HIR_RET, HIR_BLOCK`. HIR is **tree-shaped** (source-faithful); control flow becomes explicit
only at MIR.

---

## 5. MIR — explicit control & data flow

Basic blocks + CFG + explicit def-use (HardwareFirst.md §6.2). Values are defined once
(SSA-style single-def; `phi` only at loop headers). This is the level where portable
optimizations (const fold/prop, DCE, CSE, LICM, IV simplification, inlining/TCO legality,
vectorization legality) operate — **independent of x86/ARM encoding**.

```strata
table mir_fn[2048] {
    name: i64       # rodata offset
    ret_type: i64
    nparams: i64
    entry: i64      # entry block index
    first_val: i64  # first param value id
}
table mir_block[8192] {
    first: i64      # first op index in block
    last: i64       # last op index in block
    succ_t: i64     # true successor block (-1 if none)
    succ_f: i64     # false successor block (-1 if none)
    loop_hdr: i64   # back-edge source if this is a loop header, else -1
}
table mir_op[131072] {
    op: i64         # opcode (below)
    type: i64       # result type id
    dst: i64        # dest value id (-1 if none)
    a: i64          # operand a (value id / const index / block)
    b: i64          # operand b
    next: i64       # next op in block (-1 at end)
    block: i64      # owning block
    src_tok: i64    # source location
}
table mir_value[131072] {
    def_op: i64     # defining op (-1 for params/consts)
    type: i64
    kind: i64       # 0 = op-result, 1 = param, 2 = const
    aux: i64        # param index / const index
}
```

MIR opcodes (initial set): `CONST, ADD, SUB, MUL, DIV(s), UDIV, MOD(s), AND, OR, XOR,
SHL, SHR(s), USHR, NEG, NOT, CMP_EQ, CMP_NE, CMP_SLT, CMP_SLE, CMP_ULT, CMP_ULE, FADD,
FSUB, FMUL, FDIV, FCMP, LOAD, STORE, ADDR, SLICE_LEN, CALL, BR, JUMP, RET, PHI, F2I, I2F,
COPY`. Signed/unsigned and FP are **explicit op variants**, never a re-inferred property.

---

## 6. LIR — machine-oriented, target-independent

Removes high-level ambiguity while staying target-neutral (HardwareFirst.md §6.3): virtual
registers (not physical), explicit loads/stores/branches, ABI constraints as metadata,
vector ops with explicit lane semantics. **No x86/ARM register names here** — those appear
only in the backend (§9).

```strata
table lir_vreg[131072] {
    type: i64       # scalar/vector type id
    class: i64      # target-neutral class: 0=gpr, 1=fpr, 2=vector
}
table lir_op[131072] {
    op: i64         # machine-oriented opcode
    dst: i64        # dest vreg (-1 if none)
    a: i64          # operand vreg / imm
    b: i64
    next: i64
    block: i64
    flags: i64      # alignment, memory ordering, ABI-constraint bits
    src_tok: i64
}
```

LIR is where **target-aware planning/legalization** attaches constraints (vector width,
alignment, calling-convention) as `flags`/target ops — without becoming an x86 or ARM
instruction stream (HardwareFirst.md §6.3, §8).

---

## 7. Verifier rules (codes `E7100`–`E7109`)

The verifier runs after each construction/lowering step and before optimization/emission.
Free block confirmed against the codes already reserved by the toolchain (checked at Phase-1 time;
the live index is `docs/ERRORS.md`).

| Code | Rule |
|---|---|
| `E7100` | value used before its defining op (dominance violation) |
| `E7101` | block missing a terminator (`BR`/`JUMP`/`RET`) |
| `E7102` | type mismatch (operand type ≠ opcode expectation) |
| `E7103` | invalid branch target (successor out of range, or back-edge without `loop_hdr`) |
| `E7104` | physical register name in MIR/LIR (target-independence violation) |
| `E7105` | duplicate def (SSA single-def violation) |
| `E7106` | dangling operand / value id out of range |
| `E7107` | missing source location (`src_tok` < 0) on a user-visible op |
| `E7108` | malformed block linkage (`next`/`block`/`first`/`last` inconsistent) |
| `E7109` | target constraint attached at the wrong level (e.g. physical reg in MIR) |

These codes must be registered in `docs/ERRORS.md` and exist in `compiler/src` so the
`docs_doctor` gate (`test.sh [41/50]`) passes.

---

## 8. Deterministic textual dump format

Each level dumps a stable, address-free text form (one line per op, sorted by
function→block→op order). Example (MIR), matching HardwareFirst.md §12.1:

```text
fn sum_scaled(a: []i64, scale: i64) -> i64
entry:
  %v0 = slice_len %a            : i64
  %v1 = const 0                 : i64
  %v2 = const 0                 : i64
  jump loop
loop:
  %v3 = phi [%v1, entry], [%v7, body]   : i64
  %v4 = phi [%v2, entry], [%v8, body]   : i64
  %v5 = cmp_ult %v3, %v0        : bool
  br %v5, body, exit
body:
  %v6 = addr %a, %v3            : ptr
  %v7 = load %v6                : i64
  %v8 = add %v4, %v7            : i64     # (×scale elided for brevity)
  %v9 = add %v3, %v1            : i64
  jump loop
exit:
  ret %v4
```

Rules: values printed as `%vN` in def order; operands in operand order; no absolute
addresses; identical input → identical text (reproducibility). The dump is the oracle for
A/B migration tests (HardwareFirst.md §15.4).

---

## 9. Backend boundary (what LIR must *not* contain)

LIR/MIR carry **target-neutral** operations + `flags`. The backends (x86-64
`10_emit_helpers`/`50_emitters`, ARM64 `78`–`81`, RV32 `77`) consume LIR and own:
instruction selection, physical register allocation, addressing-mode choice (x86 SIB, ARM
load/store), vector instruction realization (AVX2/AVX-512/NEON/SVE), scheduling, encoding,
relocation, object emission. The Phase 0 audit found these currently mixed into parsing
(`36`/`37`/`80`); the target state isolates them here.

---

## 10. Minimal vertical-slice subset (Phase 2 target)

Per HardwareFirst.md §14 Phase 2, implement end-to-end first for:

- types: `i64`, `f64`, `bool`, `slice` (element address + load/store)
- ops: `const`, `add/sub/mul`, `cmp_*`, `br/jump`, counted `loop` (`phi`), `call`, `ret`
- emission: **x86-64 and ARM64** only
- flag: `--ir-pipeline` (default = legacy path; legacy stays the fallback, P8)

Do **not** migrate every language feature in Phase 2.

---

## 11. Bootstrap strategy (Phase 1 → 2)

- **Phase 1 (now):** add only the `table` declarations (§4–§6) to `00_state.core` and write
  this spec. Declarations compile with the legacy seed, self-host, reach a fixed point —
  no behavior change, no new pass.
- **Phase 2:** add `45_hir.core` (build HIR from `tok[]`), `46_mir.core` (HIR→MIR +
  verifier), `47_lir.core` (MIR→LIR + verifier), `48_verify.core` (shared verifier) behind
  `--ir-pipeline`. Each new file must bootstrap to a fixed point and pass
  `scripts/test.sh` + `make test-core-levels` + Golden Rules (G7 deferred).
  **Done so far:** `48_verify.core` (verifier, codes `E7100`–`E7109` emitted only under the
  flag), IR tables in `00_state.core`, `--ir-pipeline` CLI flag (default legacy), and the
  hook at the end of `compile_program()`. The verifier is currently a no-op on the legacy
  path and on well-formed (empty) IR tables; it becomes meaningful when `45_hir`/`46_mir`/
  `47_lir` start filling them.

  **Phase 4 — target descriptions (done):** `53_target.core` is the foundation the rest of
  Phase 4 stands on: a per-target description (`target_desc` table) carrying GPR/FPR/vector
  register counts, vector width, FPU presence and per-operation costs for the five targets
  the compiler already emits (`linux-x86_64`, `windows-x86_64`, `linux-arm64`,
  `android-arm64`, `esp32-c3`). `target_active()` picks the description from the existing
  `g_rv32`/`g_arm64`/`g_android`/`g_win64` flags, so the target model is data, not a second
  source of truth. The cost hooks (`target_op_cost`) and the legalization predicates
  (`target_has_fpu`, `target_vec_bits`, `target_gpr_count`) are the Phase 4 entry points:
  the numbers are real (x86-64 14 usable GPR, ARM64 31, RV32 32 with no FPU and no vector
  unit), not placeholders. Still to do in Phase 4: register-pressure estimates, vector-width
  selection driven by `target_vec_bits`, instruction legalization, ABI-aware call lowering,
  register allocation and scheduling — each of which now has the data it needs.

  **Phase 3 — portable optimizations (done, first tranche):** `49_mir_opt.core` implements
  the first three items of the Phase 3 migration order — constant folding/propagation,
  dead-code elimination, and CSE plus copy propagation — plus the deterministic MIR dump of
  §8 that serves as the A/B oracle. Dead code is marked with a `MIR_NOP` sentinel rather
  than by compacting the tables, because compacting would invalidate the
  `mir_value.def_op` back-pointers that the verifier relies on. `mir_opt_run()` iterates to
  a fixed point (max 4 passes) and re-verifies. Remaining Phase 3 items (LICM, induction
  variable simplification, inlining/TCO legality, loop fusion and vectorization legality)
  are the next tranche.

  **MIR builder (done):** `46_mir.core` lowers HIR → MIR: explicit basic blocks with
  `first`/`last`/`next` chains, CFG successors, and SSA single-def values (`mir_value.def_op`
  points at the defining op, `-1` for params and consts). Two invariants are enforced by
  construction, because the verifier rejects their absence:
  - *def before use* (E7100): operands are lowered recursively before the op that consumes
    them, so `mir_op` order is dominance order.
  - *every block has a terminator* (E7101): `mir_build_fn` always appends a `RET`.
  Opcodes are the explicit signed/unsigned/FP variants from §5 (`ADD`/`FADD`,
  `CMP_SLT`/`CMP_SLT` for `i64`, `FCMP` for `f64`) — never a re-inferred property.
  `phi` (E7102) is specified for loop headers with two predecessors, which fits `mir_op.a`
  and `mir_op.b`; no extra table is needed for the vertical slice. Eight `test "..."`
  blocks cover const/var/binop/cmp lowering, the FP-vs-int opcode split, refusal of
  unsupported nodes, the terminator, and a full-program build that the verifier accepts.

  **HIR builder (done):** `45_hir.core` builds the HIR tree as a *second pass over `tok[]`*.
  The existing parser is single-pass and emits machine code while parsing, so HIR cannot be
  hooked into it — it re-walks the token stream. Scope is the vertical-slice subset (§10):
  `i64`/`f64`/`bool`/`slice`, `const`/`add`/`sub`/`mul`/`cmp_*`. Anything outside the subset
  is refused with `-1` rather than silently mis-built. Node kinds, types and flags follow
  §3–§4 exactly. Six `test "..."` blocks cover literal/identifier/binop/cmp construction,
  refusal of unsupported tokens, and the 32768-node table overflow guard; they run in the
  same `[51/50]` self-test group and are mutation-checked (changing the literal the test
  asserts on turns it red).

  **Malformed-IR tests (done):** `48_verify.core` carries ten `test "..."` blocks that build
  a broken MIR/LIR by hand in the IR tables and assert the verifier returns the right
  `E71xx` code. They are emitted only with `--test` (production compiles them to zero bytes,
  verified: `stratac` stays 805 648 B with and without them). They run through a dedicated
  group in `scripts/test.sh` (`[51/50]`) that compiles the whole concat with `--test` and
  runs the resulting binary — because a single `compiler/src/*.core` file cannot be
  type-checked alone (it needs the globals/tables of `00_state.core`). For the same reason
  `compiler/` is excluded from `strata test --all` per-file discovery (`_td_skip_dir` in
  `tools/strata_cli.core`). Mutation-checked: breaking the E7106 range check turns the
  matching test red, so the tests are not vacuous.

---

## 12. Phase 1 exit criteria (HardwareFirst.md §14)

- [x] Written IR specification (this document): HIR/MIR/LIR schemas, types, opcodes.
- [x] Verifier rules defined (`E7100`–`E7109`).
- [x] Deterministic textual dump format defined (§8).
- [x] Malformed-IR test plan defined (§7 + §10; tests implemented in Phase 2).
- [x] STRATA constraints honored: SoA tables, bootstrap, determinism, G5 file split.
- [x] Table declarations added to `00_state.core` + E-codes registered in `docs/ERRORS.md`.

**Open design questions carried to Phase 2:** exact `phi` vs non-SSA choice for loop
carried values; whether LIR is a distinct level or MIR+vregs for the vertical slice; alias
metadata granularity (type-based vs memory-flow); how `struct` (SROA) enters MIR.

---

## 13. Compiler bug found while wiring the verifier (must-fix before Phase 3)

While adding `--ir-pipeline` (a 13-char flag) the flag did not match although the byte
sequence and length were verified correct. Narrowing it down reproduced a **pre-existing
bug in the compiler's string-literal byte indexing**, present in the official seed
(`bin/linux/stratac`) as well as in self-hosted builds:

- `s[1] == 45` and `s[0] == 45` work, but `s[2] == 45` on the *same* literal silently
  evaluates false (and `print(s[2])` prints a byte that is not `s[2]`).
- The failure is value- and index-dependent, not length-dependent: it reproduces with
  `s[2] == 45` on a 17-char string, and with `s[2] == 105` on a 14-char one.
- A **loop** over the string (`loop i < s.len { if s[i] != want[i] ... }`) reads the bytes
  correctly, which is why `flag_eq()` in `70_main.core` compares flags byte-by-byte in a
  loop instead of the `and`-chain idiom used by the older arms.

This matters for the IR work because MIR/LIR construction will index into `tok[]` and into
the IR tables heavily. Until it is understood, prefer loops over long index expressions
when indexing into string literals. It is tracked here as a Phase-2/3 blocker, not fixed
in this change.

## 14. Migration status (living section, updated per phase)

This section is the only part of this document that changes without re-freezing the spec.

**Phase 2 — staged IR (complete).** `45_hir.core`, `46_mir.core`, `47_lir.core` build the
three levels and share the same value/operand encoding, so values survive each boundary
unchanged. `48_verify.core` implements the rules of §7 and is wired into `compile_program`
after `build()`, so every compilation verifies the staged IR before printing `OK`. The
production codegen path is untouched and the pipeline stays gated by `--ir-pipeline`.
`61_x86_backend.core` lowers LIR to x86-64 machine code; `--ir-emit` makes the backend
actually emit (default is to discard). The ARM64 backend consumes the same HIR/MIR/LIR.

**Phase 3 — portable optimizations on MIR (complete).** `49_mir_opt.core` implements the
seven passes in the migration order of `HardwareFirst.md` §13:

1. constant folding/propagation (`mir_opt_const_fold`);
2. dead code + unreachable block elimination (`mir_opt_dce`);
3. copy propagation + CSE (`mir_opt_cse`, `mir_opt_copy_prop`);
4. loop-invariant code motion (`mir_opt_licm`);
5. induction-variable simplification — recognition and count (`mir_iv_step_kind`,
   `mir_iv_count`); strength reduction proper lands with the LIR side;
6. safe inlining + tail-call decisions — inlinability test and tail-call recognition
   (`mir_fn_inlinable`, `mir_call_is_tail`, `mir_tco_count`);
7. loop fusion + vectorization legality (`mir_loops_fusable`, `mir_loop_vectorizable`).

Every pass is verifier-backed: `mir_opt_run` re-verifies the MIR after the fixed point and
reports `E7109` if a pass broke an invariant. The deterministic dump of §8 is implemented
as `mir_dump` so before/after comparisons of a pass are reproducible text.

**Phase 4 — target-aware optimization (complete).** `53_target.core` provides the target
descriptions of `HardwareFirst.md` §14: register counts, vector width, FPU presence and per-op
costs for the five supported targets, with `--arm64`/`--android`/`--rv32-esp32` selecting the
active description. `54_lir_opt.core` adds register pressure per class, vector width
selection, instruction legalization and ABI-aware call lowering. `55_alloc.core` allocates
physical registers with a linear scan and spills the excess to numbered slots.
`56_schedule.core` orders ops inside a basic block by dependency height computed from the
target's per-op costs.

### Compiler bugs found while implementing this spec

Three bugs are recorded here because they affect any code that reads IR tables or string
literals, and all were hit while building the verifier and the optimization passes:

- **String-literal indexing past index 1** (§13 above). Unfixed; the IR code avoids long
  index chains into string literals.
- **A stale block counter silently skips the last block.** `mir_opt_licm` walks
  `hdr < g_mir_blk_cnt`; a fixture that declared three blocks while building four made the
  pass report zero hoists even though every condition held. The lesson for the remaining
  phases: any loop over `g_mir_blk_cnt`/`g_mir_op_cnt` must be checked against the number of
  `mir_block_add`/`mir_new_op` calls actually made, and the verifier should eventually reject
  a counter that does not match the reachable block count.
- **`parse_core1_fn` snapshot bug (E2002 on 7 examples).** `irp_swap_in`/`irp_swap_out`
  restore `tok.kind/start/length/ival` and `fns.tok_start/tok_end`, but the snapshot is
  taken at a point where `fns.tok_end` for `parse_core1_fn` functions is still equal to
  `fns.tok_start` (the name token), not the end of the function body. The fix (`28fb15c`)
  corrected `fns.tok_start` to point at the `fn` keyword, but `fns.tok_end` is still not
  set correctly for `parse_core1_fn` functions. The header-skip logic in
  `_irp_build_fn_hir` then reads garbage tokens, producing bogus HIR and E2002 errors.
  This affects 7/42 examples under `--ir-pipeline` and `--ir-emit`.
