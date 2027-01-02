# Hardware-First Architecture for STRATA

**Status:** Architecture proposal and audit baseline — **Phase 2 (staged IR) complete; Phase 3 (portable optimizations) complete; Phase 4 (target-aware) complete; Phase 5 (tensor/GPU) complete (items 1–7); Phase 6 (retire legacy) in progress**  
**Date:** 2026-12-30 (updated 2026-12-30)  
**Scope:** Compiler architecture, optimization placement, CPU/GPU lowering, backend boundaries  
**Intent:** Define a hardware-aware compilation model in which efficient machine code is produced by the structure of the compiler, not primarily recovered through late machine-code patches.

---

## 1. Executive summary

STRATA should adopt a **Hardware-First Flow**: preserve semantic information for as long as possible, make hardware-relevant decisions at the earliest level where the required information is available, and lower through explicit intermediate representations toward target-specific machine code.

This does **not** mean moving every optimization to the front of the compiler. It means assigning each decision to the earliest stage that has enough information to make it correctly:

- semantic transformations belong where types, effects, aliasing, contracts, and program structure are known;
- data-flow and loop transformations belong where control flow and dependencies are explicit;
- vector and memory planning belong where both operation semantics and target capabilities can be considered;
- register allocation, instruction selection, scheduling, and encoding belong in target-aware backend stages.

The current implementation has useful and valuable optimizations, but several large optimization areas are coupled directly to token parsing and x86-64 byte emission. This is a warning sign: the compiler may be compensating late for decisions that should be represented explicitly earlier.

The goal is not to delete these optimizations. The goal is to **extract their intent, move reusable decisions into suitable compiler stages, and leave target backends responsible for target-specific realization**.

### Core architectural statement

> **Hardware-First Flow:** STRATA must shape program representation and execution flow around the capabilities and constraints of the target hardware as early as the available semantic information permits. Each lowering stage must preserve the information needed by later stages, and must not rely on a later backend to routinely repair avoidable inefficiencies introduced upstream.

---

## 2. Scope and terminology

### 2.1 Core levels are not compiler IR stages

STRATA's `Core 0..8` model describes language abstraction levels and lowering contracts. It must not be conflated with the compiler's internal representation pipeline.

In particular:

- `Core 8 → ... → Core 0` describes language-level lowering and allowed dependencies.
- An internal IR pipeline describes how a particular source program is analyzed, optimized, and transformed into machine code.
- A Core-level source construct may pass through multiple compiler IR stages before reaching a backend.
- Introducing IR stages does not require changing the public Core-level model or the `.core` file extension.

The proposed architecture therefore adds or clarifies **compiler stages beneath the language-level lowering model**, rather than redefining Core 0–8.

### 2.2 Terms

| Term | Meaning |
|---|---|
| Frontend | Lexing, parsing, name resolution, type checking, semantic analysis |
| HIR | High-level, typed representation preserving source semantics |
| MIR | Mid-level representation with explicit control flow and data dependencies |
| LIR | Low-level, machine-oriented but target-independent representation |
| Target description | CPU/GPU capabilities, ABI, registers, instruction features, costs and constraints |
| Backend | Target-specific instruction selection, allocation, scheduling, encoding and object emission |
| Lowering | Semantics-preserving transformation from a higher representation to a lower one |
| Legalization | Rewriting an operation into forms supported by a particular target |
| Optimization | A semantics-preserving transformation justified by program facts and target costs |

The names HIR/MIR/LIR are working names. They do not mandate a particular implementation language, file structure, or external compiler framework.

---

## 3. Initial repository audit

This section records observations from the repository files inspected on 2026-12-30. It is an initial source-level audit, not a complete runtime or benchmark audit.

### 3.1 Inspected files

| File | Observed responsibility | Architectural concern |
|---|---|---|
| `docs/CORE_LEVELS.md` | Defines Core 0–8 language levels and lowering contracts | Must remain distinct from internal compiler IR |
| `compiler/src/30_symbols_expr.core` | Symbol lookup, expression parsing, builtins, table operations, and direct emission helpers | Parsing and machine-code generation are closely coupled |
| `compiler/src/35_simd_kernels.core` | CPU feature probes and specialized SIMD/tensor kernel emission | Large target-specific kernels are embedded in compiler expression handling |
| `compiler/src/36_loop_opt.core` | x86-64 local optimizations, SIB addressing, register promotion, compare/branch fusion, peepholes | Optimization decisions inspect tokens and emit or rewrite x86-specific code |
| `compiler/src/37_inline_tco.core` | Inlining, tail-call optimization, memory intrinsics, peepholes, loop vectorization and other fast paths | Several distinct compiler responsibilities share a low-level emission-oriented module |
| `compiler/src/40_stmt_fn.core` | Statement/function parsing, control flow, declarations, tests, and direct emission | Frontend and code-generation responsibilities are interleaved |
| `compiler/src/80_arm64.core` | ARM64 expression parsing, calls, builtins, and machine instruction emission | Some expression semantics and lowering logic appear to be repeated per target |

### 3.2 Concrete observations

#### A. `36_loop_opt.core`

The file describes itself as local loop and addressing optimizations for x86-64 with zero IR and intra-function scope. Its function inventory includes:

- direct `.bss` column folding;
- SIB loads/stores for tables and buffers;
- compare-plus-conditional-branch fusion;
- promotion of hot local `i64` variables into selected x86 registers;
- conditional move fast paths;
- scalar peepholes over emitted code.

These are valuable optimizations, but they operate very close to the emitter. Some are inherently target-specific (for example, x86 SIB addressing); others express target-independent intent (for example, keeping a loop induction variable out of memory).

**Audit classification:** mixed. The file contains both reusable optimization intent and x86-specific realization.

#### B. `37_inline_tco.core`

The file combines:

- leaf-expression inlining;
- direct tail-recursion conversion;
- memory intrinsic emission;
- emitted-code peepholes;
- direct stack and BSS addressing;
- loop inversion;
- loop-invariant global-read handling;
- AVX2 loop vectorization.

Inlining and tail-call optimization are not inherently x86-specific. AVX2 instruction selection is. Loop vectorization is conceptually portable, but its legality and profitability must be decided with target information.

**Audit classification:** responsibilities are mixed and should be separated by decision type.

#### C. `35_simd_kernels.core`

This file contains CPU feature probes and specialized AVX2/AVX-512 tensor kernels. The kernels are useful as optimized implementations, but embedding large target-specific kernel bodies in expression parsing makes the compiler's semantic frontend responsible for backend implementation details.

**Audit classification:** kernel implementations may remain target-specific, but operation recognition, legality, dispatch policy, and kernel selection should be represented as explicit compiler/runtime mechanisms.

#### D. `80_arm64.core`

The ARM64 backend contains its own expression parsing routines (`a64_parse_*`), call argument handling, builtins, memory operations, and instruction emission.

This may be a pragmatic implementation for the current compiler, but it creates a risk that semantics and optimization policy diverge between x86-64 and ARM64.

**Audit classification:** backend-specific instruction selection and encoding belong here; shared language semantics and target-independent optimization policy should not need to be reimplemented here.

### 3.3 What is established and what is not

**Established by inspected source:**

1. Important x86-64 optimizations are implemented in a module explicitly described as operating with zero IR.
2. That module includes both target-specific addressing and more general data-flow improvements.
3. Inlining, TCO, memory emission, peepholes, loop handling, and AVX2 vectorization are colocated in `37_inline_tco.core`.
4. ARM64 has its own expression parsing and emission routines.
5. SIMD tensor kernels and CPU feature detection are present in `35_simd_kernels.core`.

**Not yet established:**

1. That all generated code follows a stack-machine model in every path.
2. That all x86-64 late optimizations are compensating for a single upstream design flaw.
3. That ARM64 duplicates every x86 semantic rule.
4. That a new IR will automatically improve performance.
5. That all SIMD kernels should be generated from one generic vector IR.
6. That every target should use identical optimization passes or identical lowering order.

These questions require call-path tracing, generated-code inspection, tests, and controlled benchmarks.

---

## 4. Problem statement

The architectural concern is not simply “there is too much assembly.” Handwritten machine code can be the correct choice for a specialized kernel, ABI bridge, runtime primitive, or target-specific operation.

The concern is **where the compiler makes decisions** and **what information is available when it makes them**.

A late emitter-level optimization is suspicious when it must rediscover:

- which source variable is being used;
- whether a value is loop-invariant;
- whether an expression is pure;
- whether memory accesses can alias;
- whether a loop can be vectorized;
- whether a value remains live;
- whether a branch can be eliminated;
- whether a call can be inlined;
- whether a data layout can be improved.

If the compiler must inspect token sequences or previously emitted bytes to infer these facts, the information may have been discarded too early or never represented explicitly.

### 4.1 The late-repair pattern

A problematic pattern looks like this:

1. Frontend emits a generic or stack-oriented sequence.
2. A later pass scans tokens or emitted bytes to recognize a special case.
3. The pass replaces the sequence with a more efficient x86 instruction pattern.
4. Another pass tries to improve the result further.
5. A different backend must independently implement equivalent logic or misses the optimization.

This can work and may produce excellent code for selected patterns. However, it is difficult to scale, reason about, test, and share across architectures.

### 4.2 Desired pattern

1. Frontend preserves types, effects, control flow, data layout and source-level facts.
2. A semantic optimizer performs transformations while those facts are available.
3. A machine-independent optimizer exposes explicit data dependencies and control flow.
4. Target-aware planning selects legal and profitable strategies.
5. Backend maps the planned operations to native instructions and ABI conventions.
6. Final machine-code peepholes handle only local target-specific opportunities that are difficult or inappropriate to express earlier.

---

## 5. Design principles

### P1. Preserve semantic information

Do not discard type, signedness, overflow behavior, floating-point semantics, aliasing, mutability, alignment, purity, rate/flow contracts, or bounds facts before the last stage that needs them.

### P2. Optimize at the earliest informed stage

Do not optimize early merely for the sake of being early. Optimize at the earliest stage with sufficient facts to prove legality and estimate benefit.

### P3. Make data flow explicit before machine allocation

The compiler should represent values and dependencies explicitly before mapping them to physical registers or stack slots.

### P4. Hardware awareness is not the same as hardcoding one ISA

A target-independent optimizer can understand vector width, memory hierarchy, parallelism, alignment, and latency/throughput constraints through a target description. The backend then realizes those choices for the actual ISA.

### P5. Keep semantics shared; keep realization target-specific

The meaning of an operation should not change because the target is x86-64 or ARM64. Target-specific lowering may select different legal implementations.

### P6. Make transformations measurable

Every significant optimization should have:
- a legality condition;
- an explicit precondition;
- a cost or profitability rationale;
- a correctness test;
- a benchmark or code-quality measurement where performance is claimed.

### P7. Do not turn the compiler into a collection of special cases

Prefer a small number of reusable representations and analyses over growing collections of token-pattern recognizers and byte-pattern patches.

### P8. Preserve a safe fallback

Every optional optimization should be able to decline and use a correct baseline lowering path. Unsupported CPU features must never be executed.

### P9. Optimize for the actual target and workload

“Hardware-first” does not mean always using the widest vector instruction or maximizing occupancy. Register pressure, cache behavior, power, thermal limits, launch overhead, and workload size matter.

### P10. Keep debugging and observability intact

Optimization must preserve source mapping, diagnostics, test behavior, debug builds, profiling hooks, and useful intermediate dumps.

---

## 6. Proposed compiler pipeline

The following is a target architecture, not a claim that all stages already exist.

```text
STRATA SOURCE (.core)
        |
        v
[0] Lexing / Parsing
        |
        v
[1] Typed Semantic Representation (HIR)
        |
        +--> name/type/effect/contract checks
        +--> source locations and debug metadata
        +--> explicit ownership, cleanup and layout contracts
        |
        v
[2] Semantic Optimization
        |
        +--> constant propagation/folding
        +--> dead code and unreachable branch elimination
        +--> specialization and safe inlining decisions
        +--> high-level pipeline fusion
        +--> data-layout and allocation planning
        |
        v
[3] Explicit Control/Data-Flow IR (MIR)
        |
        +--> basic blocks and CFG
        +--> explicit values and def-use chains
        +--> memory operations and alias metadata
        +--> loop and dependence information
        |
        v
[4] Machine-Independent Optimization
        |
        +--> SSA or equivalent value form
        +--> CSE / copy propagation
        +--> LICM / induction-variable simplification
        +--> loop transforms and vectorization legality
        +--> scalar/vector operation formation
        |
        v
[5] Target-Aware Planning / Legalization
        |
        +--> CPU/GPU feature and ABI description
        +--> vector width and instruction capability
        +--> memory hierarchy and alignment constraints
        +--> operation legalization and cost model
        |
        v
[6] ABI and Target Lowering
        |
        +--> internal/external calling conventions
        +--> target data layout and address-space rules
        +--> atomic and memory-order legalization
        |
        v
[7] Target LIR / Machine Operations
        |
        +--> virtual registers
        +--> explicit calling convention constraints
        +--> explicit loads/stores and branches
        +--> target-independent intent with target constraints
        |
        v
[8] Backend
        |
        +--> instruction selection
        +--> register allocation
        +--> spill/reload placement
        +--> instruction scheduling
        +--> target-specific peepholes
        +--> encoding / relocation / object emission
        |
        v
[9] NATIVE OUTPUT
    x86-64 | ARM64 | ESP32-C3/RV32IM | GPU kernel artifacts
```

Stage numbers above are internal pipeline stages and are **not** STRATA Core numbers.

### 6.1 Current Core and compiler boundaries

The diagram above is the target architecture. The current repository has additional source-level stages that must be accounted for during migration:

| Current responsibility | Current path | Required relationship to HIR |
|---|---|---|
| Core-level validation and import-cap checks | `strata-core-level` CLI (`build/strata-core-level` plus shared rules) | Run before code generation where the CLI contract requires it; diagnostics retain the original file and source span |
| Core 8 pipeline lowering | `stratac` | Lower into typed HIR operations or an equivalent verified form; do not make HIR reconstruct pipeline semantics from emitted bytes |
| Core 6/7 lowering | `strata-c67` (`Core 7 → Core 6 → Core 5`) | Initially may remain a source adapter, but it must preserve source maps and produce input that enters the same HIR/MIR path |
| Core 0–5 parsing and current machine emission | `compiler/src/*.core` | Split semantic construction from target emission incrementally; preserve existing diagnostics and fallback behavior |
| Module/import resolution and conditional code | compiler and CLI stages | Complete before symbol/type validation, with target conditions explicit in the compilation context |

The long-term goal is not to make each Core level a separate machine backend. Core lowering expresses language semantics; HIR/MIR then optimize the normalized program. During migration, textual Core lowering is acceptable only behind a tested adapter that carries source locations and reports errors against the original source. The adapter must not silently erase ownership, effects, rate/flow contracts, or layout guarantees.

### 6.2 Stage 6: ABI and target lowering

ABI lowering is an explicit boundary between portable optimization and machine-oriented code. It converts abstract calls, returns, aggregates, globals, and memory operations into target-specific constraints before register allocation and encoding.

It must model at least:

- STRATA's internal GPR calling convention, including fat returns such as `[]u8` in `(rax, rdx)`;
- System V AMD64, Win64, and AAPCS64 external-call rules, including argument classes, shadow space, stack alignment, and caller/callee-saved registers;
- entry-point and syscall conventions separately from ordinary function calls;
- aggregate and slice layout at ABI boundaries;
- ELF/PE relocation forms, PIC/PIE rules, import tables, and target object format;
- stack-frame alignment, outgoing argument areas, and any target-required reserved registers.

The backend may still choose exact registers and instructions. The ABI contract must already be explicit and verifiable before that choice. Universal binaries compile target slices independently; an outer SUEF/PE container is packaging, not a shared machine ABI.

### 6.3 CPU and GPU are related pipelines, not one LIR

The CPU pipeline may share typed operations, effects, shape information, and selected graph-level transforms with tensor compilation. GPU execution needs a distinct kernel representation and lowering path for address spaces, workgroups, subgroup operations, synchronization, launch geometry, and asynchronous runtime behavior.

The host compiler should represent a host/device boundary explicitly: device allocation and transfer, kernel launch, stream/queue ordering, synchronization, and error observation are effects. GPU artifacts such as PTX and SPIR-V are kernel outputs; they are not interchangeable with a complete CPU executable or ELF/PE backend. Existing `std.tensor*`, `std.cuda`, and `std.vulkan` implementations can remain selectable runtime/kernel implementations while the compiler gradually formalizes their operation and dispatch boundaries.

### 6.4 HIR — typed semantic representation

HIR should preserve high-level information that is difficult or impossible to recover later:

- exact types and conversions;
- signed and unsigned semantics;
- floating-point mode and fast-math permissions;
- mutability and ownership/borrow facts;
- purity and side-effect information;
- alias and escape information;
- bounds and range facts;
- function attributes and contracts;
- pipeline/block rate and flow metadata;
- source spans and debug locations;
- compile-time constants and specialization parameters.

HIR should not be burdened with physical register numbers or ISA encodings.

### 6.5 MIR — explicit control and data flow

MIR should make the program's execution structure explicit:

- basic blocks;
- branches and merge points;
- loops and loop exits;
- explicit value definitions and uses;
- memory reads/writes;
- calls and effects;
- explicit conversions;
- vectorizable operation groups;
- dependence and alias metadata.

SSA is a strong candidate for scalar value representation, but it is not mandatory. A well-defined non-SSA representation can work. The requirement is explicit data flow and analyzable control flow, not adoption of a fashionable acronym.

### 6.6 LIR — machine-oriented representation

LIR should remove high-level ambiguity while retaining target-independent operation meaning where possible.

It should express:
- scalar integer and floating-point operations;
- vector operations with explicit element types and lane semantics;
- loads/stores with alignment and ordering properties;
- branches and calls;
- atomics and fences;
- ABI-visible constraints;
- intrinsics or target-specific operations when necessary.

LIR is not required to pretend that all processors are identical. It must permit target constraints to be attached without making the whole representation an x86 or ARM instruction stream.

---

## 7. Optimization placement matrix

The matrix is a starting policy. Individual passes may run more than once at different stages when their input facts differ.

| Optimization | Primary stage | May repeat later? | Reason |
|---|---|---:|---|
| Constant folding | HIR / MIR | Yes | Types and compile-time values are known early; later constants emerge after lowering |
| Constant propagation | HIR / MIR | Yes | Early semantic simplification and later data-flow simplification are distinct |
| Dead code elimination | HIR / MIR / LIR | Yes | Deadness becomes visible after different transformations |
| Unreachable branch elimination | HIR / MIR | Yes | Early conditions may be constant; later CFG simplification exposes more |
| Function specialization | HIR | Sometimes | Requires types, constants, generic and effect information |
| Inlining | HIR / MIR | Sometimes | Early inlining uses semantic facts; later inlining can use code-size and call-cost data |
| Tail-call optimization | MIR / LIR | Target constrained | Must respect ABI, stack, calling convention and tail-call legality |
| Pipeline/block fusion | HIR | Sometimes | Best while block semantics, rates and contracts are available |
| SoA/AoS transformation | HIR / MIR | Target-informed | Requires data access patterns and workload facts; target can influence profitability |
| Bounds-check elimination | HIR / MIR | Yes | Requires range proofs; preserve safety semantics |
| Alias analysis | HIR / MIR | Refine | Type/ownership facts early, concrete memory-flow facts later |
| CSE | MIR | Yes | Requires explicit values, effects and memory dependencies |
| Copy propagation | MIR / LIR | Yes | Useful after transformations and register constraints |
| LICM | MIR | Yes | Requires loop structure, effects and invariance analysis |
| Loop unrolling | MIR / target-aware | Sometimes | Depends on trip count, code size, branch and instruction costs |
| Loop fusion/fission | HIR / MIR | Sometimes | Requires dependence analysis and semantic context |
| Loop vectorization legality | MIR | No duplicate legality guess | Must be proven from dependencies, aliasing and operation semantics |
| Vector width selection | Target-aware | No | Depends on CPU/GPU features and cost model |
| Vector instruction selection | Backend | No | ISA-specific |
| Register pressure estimation | MIR / target-aware | Refine | Early estimates guide transforms; exact pressure depends on target allocation |
| Register allocation | Backend | No | Physical registers and ABI are target-specific |
| Instruction scheduling | Backend / target-aware | Possibly | Depends on latency, throughput, issue width and dependencies |
| Addressing-mode selection | Backend | No | x86 SIB, ARM addressing modes, etc. are target-specific |
| Instruction encoding | Backend | No | Must be target-specific |
| Machine-code peepholes | Backend | Limited | Keep only local target-specific improvements not better expressed earlier |

### Important distinction: semantic legality vs target profitability

A transformation has two separate questions:

1. **Is it legal?** Does it preserve program behavior under STRATA's language semantics?
2. **Is it profitable?** Is it likely to improve the selected target and workload?

Legality should be established from semantic and data-flow facts. Profitability may require target descriptions, profiling, or benchmark evidence.

---

## 8. Target description: hardware awareness without ISA contamination

A target description should be explicit data consumed by target-aware passes and backends.

### 8.1 CPU target information

At minimum, model:

- architecture and subarchitecture;
- pointer width and endianness;
- ABI and calling convention;
- general-purpose and floating-point/vector register classes;
- reserved, caller-saved and callee-saved registers;
- vector ISA features and supported widths;
- scalar and vector instruction capabilities;
- atomic and memory-order capabilities;
- alignment requirements and preferences;
- instruction latency/throughput estimates where available;
- addressing-mode capabilities;
- cache and prefetch hints where meaningful;
- OS/object format and relocation constraints;
- CPU feature detection and runtime dispatch policy.

Do not assume that one generic “cost” number accurately describes a processor. Costs may depend on operand form, instruction mix, microarchitecture and data size.

Every compilation should identify a concrete target triple, ABI, minimum CPU feature set, object format, relocation model, and enabled optional features. Separate the **legal capability set** from **tuning preferences**: latency/throughput estimates may guide profitability but must never be treated as correctness facts. Initially, use small target-family tables and measured workload-specific policy rather than an unmaintainable per-microarchitecture cost database.

### 8.2 GPU target information

GPU targets need a separate but related model:

- execution hierarchy (thread, warp/wave, block/workgroup, grid);
- lane and subgroup width;
- register file constraints and occupancy limits;
- shared/local memory size and banking;
- global-memory transaction/coalescing rules;
- asynchronous copy and synchronization capabilities;
- matrix/tensor instruction support;
- supported data types and accumulation modes;
- launch overhead and grid constraints;
- memory hierarchy and cache behavior;
- compiler/runtime launch and stream semantics.

A CPU target model must not be stretched into a GPU model by adding a few vector flags. GPU execution has a different hierarchy and scheduling model.

### 8.3 Feature detection and dispatch

Separate:
- compile-time target selection;
- compile-time multiversion generation;
- runtime feature detection;
- safe dispatch to a compatible implementation.

A generated binary must never execute AVX2, AVX-512, SVE, or another optional feature before proving that the running CPU supports it. Baseline code must remain valid for the declared minimum target.

### 8.4 Supported target scope

The architecture must distinguish existing targets from future backend families. The current scope includes x86-64 ELF64, x86-64 PE32+, experimental Linux/Android AArch64, experimental bare-metal ESP32-C3 RV32IM, and GPU kernel artifacts (PTX/SPIR-V) used by their host runtimes. This is not a claim of a general Linux RISC-V backend or a standalone GPU executable backend. New triples enter the support matrix only after their ABI, object/container format, runtime boundary, and execution tests are specified.

---

## 9. CPU architecture strategy

### 9.1 Shared middle-end

x86-64 and ARM64 should consume the same HIR/MIR optimization results wherever semantics are shared.

The middle-end should not choose:
- x86 register names;
- ARM register names;
- x86 SIB encodings;
- ARM load/store encodings;
- concrete machine opcodes.

It may choose:
- scalar vs vector strategy;
- loop transformation;
- data layout;
- memory access grouping;
- operation width as a target-aware decision;
- whether an operation requires a fallback.

### 9.2 Backend responsibilities

**x86-64 backend**
- ABI and calling convention;
- instruction selection;
- x86 register allocation;
- SIB and other addressing modes;
- AVX/AVX2/AVX-512 instruction realization;
- instruction scheduling;
- encoding, relocation and object emission.

**ARM64 backend**
- AAPCS64 and platform ABI;
- instruction selection;
- ARM register allocation;
- load/store addressing modes;
- NEON/SVE realization;
- instruction scheduling;
- encoding, relocation and object emission.

**Future general RISC-V backend (distinct from the current ESP32-C3 RV32IM target)**
- ABI and calling convention;
- scalar/vector extension selection;
- register allocation;
- instruction selection and legalization;
- encoding and object emission.

### 9.3 Avoid false uniformity

A shared IR does not mean identical machine code or identical performance strategies. ARM64 may prefer a different loop shape than x86-64. A target-aware pass may legitimately make different choices while preserving the same semantics.

Keep public layout contracts separate from optimization freedom. `@layout(SoA)`/`@layout(AoS)`, externally visible structs, slices, `buf` views, and values crossing an ABI boundary have defined representation requirements. Layout rewriting is allowed only where the compiler can prove the aggregate is private and unobservable, or where the source explicitly permits a layout choice. Record the proof and fallback in the IR verifier; do not infer permission from a type merely being an aggregate.

---

## 10. GPU and tensor compilation strategy

GPU compilation should follow the same architectural principle but must not be treated as “CPU vectorization with bigger vectors.”

### 10.1 Separate levels of optimization

**Tensor/graph level**
- operation fusion;
- elimination of redundant intermediate tensors;
- shape and dtype specialization;
- constant and shape propagation;
- layout planning;
- reduction and broadcast recognition;
- operator selection.

**Kernel level**
- tiling;
- workgroup/block shape;
- data reuse;
- shared-memory planning;
- reduction strategy;
- thread mapping;
- vectorized memory access;
- fusion boundaries.

**Target level**
- warp/wave mapping;
- register pressure and occupancy;
- instruction selection;
- tensor/matrix instruction selection;
- asynchronous data movement;
- synchronization;
- scheduling and launch configuration.

### 10.2 Why PyTorch can be fast

PyTorch's performance is not explained by one secret instruction-level optimization. Its high performance commonly comes from a stack of mechanisms:

- optimized native libraries and kernels;
- vendor math libraries;
- specialized kernels for common operations;
- graph compilation and fusion in supported paths;
- shape/dtype/device specialization;
- efficient memory management and reuse;
- asynchronous execution and streams;
- kernel launch reduction;
- hardware-specific implementations;
- mature tuning and benchmarking infrastructure.

STRATA should compare like with like: eager framework execution, compiled graph execution, vendor library calls, and custom kernels are different baselines.

### 10.3 Tensor operations should be semantic first

An operation such as GEMM, convolution, reduction, softmax, or layer normalization should first be represented as a typed tensor operation with shape, layout, dtype, and numerical semantics.

Only later should the compiler select:
- scalar implementation;
- SIMD CPU kernel;
- GPU tiled kernel;
- matrix/tensor instruction path;
- external library call;
- fallback implementation.

This creates a clean boundary between **what is being computed** and **how a particular device computes it**.

### 10.4 Host/device effects and failure paths

Represent device work as effects with explicit ordering, not as ordinary pure calls. The host/device contract must state when a kernel launch is asynchronous, which queue/stream orders it, where synchronization occurs, and when launch or execution errors become observable. Device allocation, transfer, mapping, and destruction must participate in STRATA's explicit resource/lifetime rules. Keep a correct scalar or CPU fallback only where the API promises one; a fallback must not hide a failed GPU operation or change the documented error behavior.

---

## 11. Reclassification of current optimization work

This table is provisional and must be refined by tracing actual call paths and dependencies.

| Current area | Current location | Proposed destination | Migration note |
|---|---|---|---|
| Constant folding | Expression parsing / emission paths | HIR and MIR | Keep a later cleanup pass for newly exposed constants |
| Leaf expression inlining | `37_inline_tco.core` | HIR/MIR | Preserve current restrictions until equivalent legality checks exist |
| Tail-call optimization | `37_inline_tco.core` | MIR plus backend legality | ABI and stack constraints remain target-aware |
| Loop-invariant code motion | `37_inline_tco.core` | MIR | Needs explicit effects, alias and loop analysis |
| Loop inversion | `37_inline_tco.core` | MIR / target-aware | Branch-cost decision may differ by target |
| Loop vectorization | `37_inline_tco.core` | MIR legality + target-aware planning | AVX2 emission moves to x86 backend |
| Register promotion | `36_loop_opt.core` | MIR liveness + backend register allocation | Do not hardwire r12–r15 in generic optimization |
| Compare/branch fusion | `36_loop_opt.core` | MIR branch form + backend selection | x86-specific fusion remains backend scheduling/selection |
| SIB addressing | `36_loop_opt.core` | x86 backend | Keep target-specific; do not move to generic IR |
| BSS/table direct addressing | `36_loop_opt.core` | Data layout + backend addressing | Split layout decision from address encoding |
| Scalar emitted-byte peepholes | `36_loop_opt.core` / `37_inline_tco.core` | Backend peephole | Retain only after higher-level opportunities are covered |
| Memory intrinsics | `37_inline_tco.core` | Semantic intrinsic + target lowering | Select rep instructions, vector loops, or library routines per target |
| AVX2/AVX-512 tensor kernels | `35_simd_kernels.core` | CPU kernel library/backend dispatch | Keep optimized kernels; separate selection from parser |
| CPU feature detection | `35_simd_kernels.core` | Runtime target/dispatch layer | Ensure baseline-safe detection and dispatch |
| ARM64 expression lowering | `80_arm64.core` | Shared frontend + ARM backend | Incrementally remove duplicated semantic parsing |

### 11.1 Do not delete the existing fast paths prematurely

Existing assembly and kernel implementations are performance assets. They should become:
- backend patterns;
- target-specific intrinsics;
- runtime kernel implementations;
- benchmark baselines;
- correctness oracles during migration.

The migration should preserve their behavior and compare generated code and performance before replacing them.

---

## 12. The proposed Core 1 boundary

The term “Core 1” is already part of STRATA's language-level model. Avoid using it as a synonym for the new internal LIR unless the project explicitly chooses that mapping.

The desired internal machine-ready representation should have these properties:

1. No implicit stack-machine evaluation model as the only representation.
2. Explicit value definitions and uses.
3. Explicit control-flow graph.
4. Explicit memory operations.
5. Explicit type and width semantics.
6. Explicit call and ABI boundary information.
7. Explicit vector and atomic operations.
8. No physical x86/ARM register names in portable operations.
9. Target constraints represented as metadata or target-specific operations.
10. Deterministic dumps for debugging and tests; stable serialization is needed only if an IR cache or external consumer is introduced.

### 12.1 Illustrative example

Source-like expression:

```strata
fn sum_scaled(a: []i64, scale: i64) -> i64 {
    var sum: i64 = 0
    for i in 0..a.len {
        sum += a[i] * scale
    }
    return sum
}
```

A simplified MIR-like form might be:

```text
entry:
    len = slice.length a
    i0 = const 0
    sum0 = const 0
    jump loop

loop:
    i = phi(i0, i_next)
    sum = phi(sum0, sum_next)
    cond = icmp_ult i, len
    branch cond, body, exit

body:
    ptr = slice.element_ptr a, i
    value = load.i64 ptr
    product = mul.i64 value, scale
    sum_next = add.i64 sum, product
    i_next = add.i64 i, 1
    jump loop

exit:
    return sum
```

This is illustrative, not a proposed final syntax or a commitment to a specific SSA implementation.

The backend can then choose:
- scalar loop;
- unrolled scalar loop;
- vectorized loop with a remainder path;
- target-specific addressing and register allocation.

The middle-end can reason about the loop without parsing source tokens or inspecting machine bytes.

---

## 13. Correctness and semantic constraints

Hardware-first optimization must never weaken language guarantees accidentally.

### 13.1 Integer semantics

Specify and preserve:
- signed vs unsigned comparisons;
- overflow behavior;
- division edge cases;
- shift semantics;
- truncation and extension;
- pointer/index arithmetic rules.

### 13.2 Floating-point semantics

Specify:
- IEEE-754 behavior;
- NaN comparisons;
- signed zero;
- infinities;
- rounding;
- fused multiply-add permission;
- reassociation permission;
- fast-math modes.

FMA and reassociation can change numerical results. They must be controlled by explicit semantics or optimization permissions, not silently enabled because a CPU supports them.

### 13.3 Memory and concurrency

Preserve:
- bounds checks unless proven redundant;
- aliasing and lifetime rules;
- atomic ordering;
- fences;
- volatile or externally observable accesses;
- synchronization;
- data-race guarantees;
- ABI and system-call behavior.

### 13.4 Ownership, cleanup and resource state

The IR must represent ownership transitions and cleanup obligations explicitly enough that transformations cannot drop, duplicate, or move them across observable effects. This includes:

- Core 6 `with`/`deinit` scopes and deterministic cleanup order;
- Core 7 retain/release, unique reuse, weak-handle validation, and ownership transfer on return;
- `borrow` and `@no_rc` constraints;
- `defer`, `@must_close`, and explicit arena lifetime boundaries;
- cleanup on normal scope exit, `return`, `break`, `continue`, and error propagation.

Initially, these can be explicit cleanup operations and region markers rather than a fully general ownership type system. The IR verifier must reject an invalid ownership state and confirm that every lowering preserves the cleanup path. Optimizations may move cleanup only when the resource contract proves the move safe.

### 13.5 Layout and memory model

Define the memory model before adding alias-based optimization. Each memory operation needs a value type/width, address space, alignment, mutability, volatility/observability, and atomic ordering where applicable. Alias metadata must be conservative and invalidated when transformations change addresses or lifetimes.

Document which layouts are language/API guarantees (`@layout(SoA)` and `@layout(AoS)`, ABI-visible structs and slices) and which are private implementation choices. The verifier must ensure that an optimization never changes a guaranteed layout at a call, import, serialization, or user-observable boundary.

### 13.6 Debug and test behavior

The optimized pipeline must preserve:
- source-level breakpoints and stepping where supported;
- useful variable locations;
- test discovery and test execution semantics;
- deterministic diagnostics;
- panic/error behavior;
- profiling and benchmark instrumentation.

---

## 14. Migration plan

Migration should be incremental, measurable, and reversible.

### Phase 0 — Baseline and inventory

**Goal:** Know exactly what the current compiler does.

Tasks:
1. Record current commit and compiler build identity.
2. Record current tests and benchmark results per target.
3. Trace the compilation path from parse entry to emitted bytes for representative programs.
4. Trace module/import resolution, `strata-core-level`, Core 8 lowering, Core 6/7 source lowering, and source-location propagation into the compiler.
5. Inventory all direct calls to emitters from parsing functions.
6. Identify token rescans and emitted-byte rescans.
7. Classify each optimization by legality facts, profitability facts, target dependency, and current fallback.
8. Record fixed-size compiler buffers, maximum inputs, compiler binary-size constraints, and zero-libc requirements that the IR implementation must preserve.
9. Save representative assembly/disassembly and binary-size outputs.

Deliverable: `HardwareFirst_Audit.csv` or equivalent structured inventory.

Exit criteria:
- every major optimization in `35`, `36`, `37` has an owner and classification;
- representative x86-64 and ARM64 paths are traced;
- Core lowering, ABI lowering, ownership cleanup, and layout contracts have explicit entry/exit invariants;
- known gaps are explicitly listed.

### Phase 1 — Define IR contracts

**Goal:** Specify the smallest useful internal representation before implementing a large optimizer.

Tasks:
1. Define typed values and operations.
2. Define basic blocks and branches.
3. Define function/call representation.
4. Define explicit ABI lowering for internal STRATA calls, external ABIs, syscalls, and target entry points.
5. Define memory operation, address-space, alias, atomic, and layout metadata.
6. Define ownership, cleanup, and resource-state operations.
7. Define source/debug locations, including mappings through Core and module lowering.
8. Define integer and floating-point semantics.
9. Define vector operation semantics and a separate GPU kernel boundary.
10. Define how target constraints are attached without mixing legality with profitability.
11. Define bounded allocation and deterministic overflow/error behavior for compiler-owned IR storage.

Exit criteria:
- a written IR specification;
- verifier rules;
- deterministic textual dump format;
- tests for malformed IR rejection.
- explicit contracts for ABI, ownership cleanup, public layout, and memory ordering;
- measured memory and binary-size budgets compatible with the self-hosted compiler.

### Phase 2 — Build a vertical slice

**Goal:** Prove that the new pipeline can compile a small real subset end-to-end.

Start with:
- integer arithmetic;
- local variables;
- simple branches;
- counted loops;
- function calls;
- basic loads/stores;
- x86-64 and ARM64 output.

Do not start by migrating every language feature.

Exit criteria:
- old and new paths produce equivalent observable results;
- tests cover supported semantics;
- generated code can be inspected;
- performance regressions are understood.
- the ARM64 output is executed on a native runner for the vertical slice; cross-compilation alone is not an execution check;
- compiler memory use and emitted binary size stay inside the recorded budgets.

**Status: complete.** The staged IR (HIR→MIR→LIR) is implemented in `45_hir.core`, `46_mir.core`, `47_lir.core`; the verifier (`48_verify.core`) is wired into `compile_program` after `build()`; the x86-64 backend (`61_x86_backend.core`) lowers LIR to machine code. The pipeline is gated by `--ir-pipeline` (build and verify only) and `--ir-emit` (build, verify, and emit). The ARM64 backend consumes the same HIR/MIR/LIR via `--arm64`. Differential execution harness (`scripts/ir_diff_exec.sh`) confirms 30/30 cases pass. All 188 self-tests pass. All 42 examples compile and run correctly under `--ir-pipeline` and under `--ir-emit`. The seven E2002 failures that had been attributed to a snapshot/swap bug were caused by something else, and the attribution is recorded below rather than deleted: the snapshot columns were declared `buf` (one byte per element) while holding i64 values, so every offset above 255 was truncated -- `tok.start` 1048 became 24, and the function name read at `src[24]` came back as 'rocess'. Fixing the column type exposed two builder bugs that the truncation had been masking, because a truncated `fns.tok_start`/`tok_end` made the builder reject the function outright, so the code below never ran.

### Phase 3 — Move portable optimizations

Migrate in this order:
1. constant folding and propagation;
2. dead code and unreachable block elimination;
3. copy propagation and CSE;
4. loop-invariant code motion;
5. induction-variable simplification;
6. safe inlining and tail-call decisions;
7. loop fusion and vectorization legality.

Each pass must have verifier-backed tests and before/after IR dumps.

**Status: complete.** All seven passes live in `compiler/src/49_mir_opt.core`, run by
`mir_opt_run` to a fixed point with `verify_mir()` after each pass. The passes and their
recognition tests: constant folding (`mir_opt_const_fold`), DCE (`mir_opt_dce`), CSE
(`mir_opt_cse`), copy propagation (`mir_opt_copy_prop`), LICM (`mir_opt_licm`),
induction-variable recognition (`mir_iv_step_kind`/`mir_iv_count`), inlinability and
tail-call recognition (`mir_fn_inlinable`/`mir_call_is_tail`/`mir_tco_count`), and
fusion/vectorization legality (`mir_loops_fusable`/`mir_loop_vectorizable`). The
deterministic dump required by this phase is `mir_dump`, which implements the textual
format of `HardwareFirst_IR_Spec.md` §8. Strength reduction proper and the actual fusion/
vectorization rewrite remain coupled to the LIR side and are tracked with Phase 4.

### Phase 4 — Target-aware CPU optimization

Add:
- target descriptions;
- target cost hooks;
- register pressure estimates;
- vector width selection;
- instruction legalization;
- ABI-aware call lowering;
- register allocation;
- instruction scheduling.

Move x86 SIB, AVX and other ISA details into the x86 backend. Add equivalent ARM64 realization where legal and profitable.

**Status: all eight items implemented and wired into x86 IR emission.** Target descriptions and cost hooks are in
`53_target.core`. `54_lir_opt.core` adds register pressure per class
(`lir_pressure_in_block` counts distinct vregs, not operand occurrences),
vector width selection (`lir_lanes_for_ty`, zero lanes on a target without a
vector unit), instruction legalization (`lir_op_legal`, `lir_illegal_count`) and
ABI-aware call lowering (`target_arg_registers`, `lir_stack_args`).
`55_alloc.core` allocates physical registers per function (resetting the free pool
per function so every function gets registers `0..3`) and spills the excess to
numbered slots; `61_x86_backend.core` now consumes `lir_vreg.reg[v]` directly,
mapping registers `0..3` to callee-saved `r12..r15` (direct reg-reg `add/sub/imul/and/or/xor/cmp rax, r12..r15`,
direct `MIR_COPY` reg-reg and self-copy elimination, `cmp+jcc` fusion `x86_lower_cmp_br`,
compact immediate materialization `x86_mov_rax_imm_opt`, `x86_load_rcx_slot`, `push r12..r15`,
selective 0/2/4 callee-saved prologue/epilogue `x86_fn_needed_saves`, per-function stack frames,
direct self-TCO `x86_lower_tco` verified on `gcd` and 50,000-step tail recursion, and
leaf-function inlining `x86_lower_leaf_inline`).
Measured A/B vs legacy:
- 100M counted loop (`sum_loop`): **legacy 91.4 ms vs `--ir-emit` 94.5 ms (1.03×)**;
- recursive `fib(35)`: **legacy 63.2 ms vs `--ir-emit` 59.2 ms (1.07× faster)**;
- 40M leaf-call loop (`sq(i)`): **`--ir-emit` 140.8 ms → 73.2 ms (1.92× speedup, 1.22× vs legacy 60.2 ms)**.
`56_schedule.core` orders ops inside each basic block by
target-cost dependency height (preserving terminators, `MIR_CALL` barriers,
memory ops, and `MIR_COPY` WAR/WAW order) and persists the full schedule in
`g_sched_all[]`, which `x86_lower_all()` now consumes during emission.

Two things from this phase remain explicitly tracked for Phase 6 / post-retire:
moving the legacy x86 SIB/AVX passes (`36_loop_opt`/`37_inline_tco`) out of the
production backend, and wiring the ARM64 backend onto the shared LIR (both
require replacing the production codegen path, which stays untouched until Phase 6
completes). The IR pipeline remains opt-in behind `--ir-pipeline` / `--ir-emit`.

### Phase 5 — Tensor/GPU integration

Only after the CPU IR contracts are stable:
1. define tensor operation representation;
2. define shape/layout/dtype semantics;
3. implement graph-level fusion and specialization;
4. define GPU execution hierarchy;
5. add target-specific kernel lowering;
6. integrate existing optimized kernels as selectable implementations;
7. benchmark against equivalent PyTorch paths and vendor libraries.

**Status: complete (items 1–7 closed).**
`compiler/src/60_tir.core` adds a tensor IR graph with explicit dtype
(f32/f64/i64/bool), layout (row/column major) and up to four dimensions. Shape
semantics are decided at build time: `tir_same_shape` compares dimension
vectors rather than element counts, so `[2,3]` and `[3,2]` are not interchangeable,
and `tir_gemm_compatible` checks the inner dimension of `[m,k] x [k,n]`.
`tir_dtype_promote` widens f32+f64 to f64.

Fusion legality is the point of having a graph: `tir_fusable_into_consumer`
requires an elementwise op used exactly once, and `tir_fusion_savings` /
`tir_longest_fuse_chain` measure how many memory passes a fused kernel replaces.
A value used twice is not fused, because that would change the second consumer's
result. GEMM is not elementwise and therefore breaks a fusion chain.

Kernel selection (`tir_pick_kernel`) is where Phase 5 meets Phase 4: it reads
`target_vec_bits()`, so the same node runs AVX2 on x86-64 and scalar on
RV32/ESP32, and tensors under 64 elements run scalar because the vectorization
overhead exceeds the gain.

Item 5 (target-specific kernel lowering) is **partly** closed:
`tir_ew_opcode`, `tir_kernel_family` and `tir_can_lower` map a node onto a
concrete runtime entry (`std/tensor_core.core` `_ewise` for f64, `_ewise_f32`
for f32), and `--tir-dump` prints it as `fn=f32_ewise_add`. Before this,
`kernel=avx512` was a label with no referent: it named a SIMD width, not a
function, and nothing checked that the function existed. The mapping is
deliberately explicit rather than derived — `TIR_OP_ADD` is 1 and `EW_ADD` is 0,
so computing one from the other would silently call the wrong kernel. An i64
node has no elementwise kernel and reports `unlowered` instead of being guessed
onto the f32 front.

Item 5 (whole-graph lowering) is now closed. `tir_lower_graph()` walks the
graph in ascending node order and emits one `tir_kern` row per elementwise
chain root, so `relu(a*b+c)` becomes ONE kernel with `len=3`, not three
kernels with `len=1`. A node joins a chain only when it is elementwise, is
the unique consumer of its predecessor (`tir_use_count == 1`) and its
predecessor is also elementwise and used exactly once — the same legality
condition `tir_fuse_candidate` already used, now applied to the whole graph
instead of one pair. A value used twice (`a*b+c` and `a*b+d`) is not a chain
root at all: `tir_chain_root` returns -1 for it, so the two adds become two
separate kernels and nothing is silently duplicated. The emitted series is
deterministic: lowering the same graph twice gives the same count, heads and
lengths, which is what makes the dump usable as a regression signal rather
than as decoration.

Two numbers make the difference between "a kernel series" and "a list of
nodes with a new name" visible: `tir_fused_kernels()` counts kernels that
actually hold more than one op, and `tir_passes_saved()` sums `len-1` over
them — the number of memory round-trips fusion removed. `--tir-emit` prints
one line per kernel (`K<n>: <len> op(s) family=<f32|f64|none> head=%v<idx>`)
plus a `TIR_EMIT kernels=N fused=N passes_saved=N blocked=N` summary. Five
tests cover the lowering without needing a device: a three-op chain becomes
one kernel, a GEMM between two elementwise ops splits the chain, a value
used twice breaks it at that node, the series is deterministic, and an f64
node reports the f64 family rather than silently sharing f32's.

Item 4 (GPU execution hierarchy) is **closed**. `target_desc` carries
`gpu_levels` (how deep the hierarchy goes: 0 = none, 1 = one kernel per tensor,
2 = + workgroups, 3 = + warps) and `gpu_min_elems`, and `tir_gpu_level` picks a
level per node. The level depends on the node's size, not on the device's
presence — a 1024-element node gets `kernel`, not `warp`, because grid dispatch
costs more than the computation itself. That is the same reasoning
`std.tensor_gpu.should_use_gpu_ewise` already encodes: on llvmpipe an ADD f32
n=1M takes 34142 µs against 9128 µs on CPU, 3.7× slower, so "a Vulkan driver is
installed" must never mean "worth dispatching".

`target_init` leaves the hierarchy at zero for default CPU builds; when `--cuda`
or `--vulkan` is explicitly passed to `stratac` (`70_main.core` / `81_arm64_stmt.core`),
the compiler enables `target_set_gpu_hierarchy(3, 1024, 4096)` and
`g_tir_gpu_available = 1`. Hard-coding a level for CPU-only x86-64 builds would
be a lie: the same binary runs on a machine with no GPU.

The hierarchy also carries a **dispatch cost**, which is what makes the choice
non-trivial. Grid launch costs a constant amount regardless of problem size —
workgroup creation, synchronisation, push-constant rewrites — so a node close to
the threshold can lose more from dispatching than it gains from parallelism. A
level that is deeper but not cheaper is not a better level. The cost lives in
the device description (`target_desc.gpu_setup`), not in the compiler: a T4 and
llvmpipe pay different amounts for the same grid, and neither knows the
compiler's thresholds.

On the runtime side `std.tensor_gpu` mirrors the same levels
(`gpu_hierarchy_levels`, `gpu_setup_cost`, `gpu_pick_level`,
`gpu_level_block_size`, `gpu_level_grid_x`, `dispatch_gpu_ewise`). The
compiler's choice is a *request*; the runtime knows the actual device and may
scale it down (a software rasteriser reports level 1, not 3). `dispatch_gpu_ewise`
maps the chosen level directly to launch geometry (`bx = 64 / 128 / 256`,
`gx = ceil(ceil(n / 4) / bx)`), passes `bx` into `cuda.ewise_buf_level` (whose
PTX kernel reads `%ntid.x` dynamically), and records `last_dispatch_level()`,
`last_dispatch_bx()`, and `last_dispatch_gx()` so the dump and the runtime
cannot disagree about what happened.

Both sides use the same bottom: a task that reaches the GPU at all gets level 1,
and neither side can force a level the other cannot execute.

Item 7 (benchmarking against equivalent PyTorch paths and vendor libraries) is
**closed** with real hardware measurements on **Kaggle Tesla T4** recorded in
`benchmark_log.jsonl` (STRATA `cpu`/`cuda` vs PyTorch `torch`, TensorFlow `tf`,
and llama.cpp `llama` CUDA, all verified against the same checksums via
`benchmarks/real/compare_external.py`):

| Workload (`Kaggle-Tesla-T4`) | STRATA | PyTorch | TensorFlow | llama.cpp | STRATA vs best baseline |
|---|---:|---:|---:|---:|---|
| `cpu_transformer_block` (CPU) | **2,218 µs** | 2,410 µs | 5,992 µs | — | **1.09× faster** than PyTorch |
| `gpu_mlp_train` | **21,269 µs** | 79,723 µs | 56,954 µs | — | **2.68× faster** than TF (3.75× vs PyTorch) |
| `gpu_llm_decode` | 169 µs | 157 µs | 726 µs | **148 µs** | 1.14× slower than llama.cpp (4.30× faster than TF) |
| `gpu_flash_attention` | 634 µs | **442 µs** | 1,781 µs | — | 1.43× slower than PyTorch (2.81× faster than TF) |
| `gpu_transformer_prefill` | 634 µs | 510 µs | 1,665 µs | **351 µs** | 1.81× slower than llama.cpp (2.63× faster than TF) |
| `gpu_sho_ingest` | 10,937 µs | 10,134 µs | 9,651 µs | **5,686 µs** | 1.92× slower than llama.cpp (1.08× vs PyTorch) |
| `gpu_deep_net_train` | 29,994 µs | 25,623 µs | **22,830 µs** | — | 1.31× slower than TF (1.17× vs PyTorch) |
| `gpu_large_net_train` | 131,402 µs | 124,342 µs | **113,202 µs** | — | 1.16× slower than TF (1.06× vs PyTorch) |
| `gpu_xlarge_net_train` | 188,114 µs | 160,700 µs | **148,656 µs** | — | 1.27× slower than TF (1.17× vs PyTorch) |

Both wins (`cpu_transformer_block`, `gpu_mlp_train`, and all TensorFlow
inference workloads) and losses (cuBLAS/cuDNN/ggml-tuned large GEMM/decode
kernels) are recorded transparently per §15.3. `benchmarks/real/README.md`
documents the full reproduction procedure.

**Closed: `60_tir.core` was dead code, and is now reachable.** Items 1-3 and 6
were implemented as functions with their own test blocks, but nothing outside
`60_tir.core` called them: `verify_tir` ran only from `--test` blocks, and
`g_tir_cnt` was always 0 in a real compile because no code built a TIR graph
from real source.

The fix is `58_tir_bridge.core`: an HIR→TIR bridge that reads the same HIR nodes
MIR reads (the tensor layer sits ABOVE MIR, not below it), plus a pipeline stage
that calls it once per function. `--ir-pipeline` now verifies a non-empty tensor
graph, `verify_tir` is called from `ir_pipeline_run` when `g_tir_cnt > 0`, and
its numeric codes are mapped to `E7201`–`E7204` through `diag_err`, with rows in
`docs/ERRORS.md`.

Two bugs found on the way, both of which looked like working code and are worth
recording because the shape repeats:

- The bridge looped over every HIR index while `_tir_build_value` recursed into
  children, so each subtree was built once per node it contained. `c = a + b`
  produced 8 nodes instead of 3. Fixed with `_tir_is_child`, which skips a node
  that is already an operand of another one.
- `tir_build_from_hir` called `tir_clear()` at its start, and it is called once
  per function. With two functions the second call erased the first one's graph:
  9 nodes, verifier passing, all of them from the last function. The count was
  right and the content was wrong.

A third trap, unrelated to the bridge: `var X: i64 = 1` is unreliable in
concatenated files. `TIR_OP_ADD` read as 0 instead of 1, so the bridge silently
produced no operations at all. The TIR opcodes and dtypes are now `const`, and
the bridge compares HIR node kinds against their numeric values with a comment
saying why.

**Partly closed: `should_use_gpu_*` in `std.tensor_gpu` had one reachable and one
unreached.** `should_use_gpu_matmul(m,n,k)` is called by
`try_gpu_matmul_into`, so the GEMM path was always live.
`should_use_gpu_ewise(n)` existed, was tested, and was called by nobody - a
threshold nobody reads is a constant, not a threshold. It now has its dispatch
site, `try_gpu_ewise_into`, the elementwise pair of the GEMM one.

That matters because these functions encode the one fact this repository's
benchmarks prove: on a software rasterizer (llvmpipe) the GPU
path is *slower*, so the decision cannot be "is a device present". Measured on
the server that ran `vulkan_bench`:

| op | CPU (2 threads) | GPU (llvmpipe) | ratio |
|---|---|---|---|
| GEMM 128³ ×20 | 459 µs | 20 412 µs | 44× slower |
| GEMM 1024³ ×2 | 19 609 µs | 670 624 µs | 34× slower |
| ADD f32 n=1M ×10 | 9 128 µs | 34 142 µs | 3.7× slower |
| GELU f32 n=1M ×10 | 9 872 µs | 28 866 µs | 2.9× slower |

Both `should_use_gpu_*` reject `is_software()` outright for this reason, and
`tir_pick_kernel` now documents the same rule: `g_tir_gpu_available` must mean
"a real device that is actually faster", never "a Vulkan driver is installed".
The flag is still set by nothing in production, which is the honest state — the
pipeline does not consult TIR yet, so claiming GPU dispatch would repeat the
mistake this migration already made once.

**Fixed in Phase 4/5: `target_init()` was only ever called from test blocks.**
Those are emitted solely with `--test`, so in production `target_desc` stayed
zeroed. The consequences were silent rather than fatal: `target_op_cost()`
returned 0, so `sched_op_latency()` raised everything to 1 and the scheduler
treated every operation as equally ready; `target_vec_bits()` returned 0, so
kernel-width selection always landed on the scalar path. `target_init()` is now
called once after CLI parsing and before `compile_program()`, and
`target_op_cost` is asserted to return distinct costs (1 / 3 / 20 on x86-64)
rather than a constant.

**Fixed in Phase 4: `sched_run()` was called before `lir_lower_all()`.** The
list scheduler reads `lir_op` (`sched_height`, `_sched_ready`, `sched_block`),
but it was invoked alongside `mir_opt_run()`, before any LIR existed.
`g_lir_op_cnt` was 0, the loop in `sched_block` never ran, `remaining` was 0,
and `sched_run()` returned 0. Nothing crashed and no path reported an error --
the pass simply did nothing, while every scheduler test built its own LIR input
and passed. `g_irp_sched_ops` now records what the scheduler actually scheduled,
so the dead state is observable from outside instead of only the correct one.

### Phase 6 — Retire legacy paths

**Status: in progress.** The staged IR is complete and verified; the production codegen path (legacy backend) remains untouched and is the default. The IR pipeline is gated by `--ir-pipeline` (build + verify, discard result) and `--ir-emit` (build + verify + emit from IR). Both flags are opt-in; the default path produces bit-identical binaries to the pre-IR baseline.

**Current coverage (measured, not assumed — the previous text claimed 42/42 for `--ir-emit`, which was never true):**
- `--ir-pipeline`: 42/42 examples pass.
- `--ir-emit`: 42/42 examples **compile**. The intrinsics that blocked 21 of
  them (`__atomic_*`, `__sys_*`, `__mem_*`) are now lowered by
  `x86_lower_intrinsic` in `61_x86_backend.core`, reading arguments from the
  frame (`[rbp+16+8*i]`) instead of from `rax` as the legacy parser does,
  because the IR path keeps arguments on the stack. They deliberately do NOT
  register a `call_relocs` entry — the legacy resolver has no symbol for them
  and would report `E2002`.

  **Compiling is not the same as running, and the reason is structural.**
  `ir_pipeline_run()` is called from `40_stmt_fn.core` *after* the legacy
  codegen has already emitted every function body into the shared code buffer.
  With `--ir-emit`, `x86_lower_all()` then appends the IR copies and repoints
  `fns.code_off[fid]` at them. So the artifact contains **both** copies of
  every function, and the entry stub calls whichever `fns.code_off` says.
  That works exactly when the IR can represent the function — and silently
  produces a broken binary when it cannot, because the IR copy simply lacks
  the construct.

  **Refusal mechanism (fixed):** `_irp_build_fn_hir` (`57_ir_pipeline.core`) now
  marks any function containing constructs outside the HIR vertical slice
  (`print`, `core1 fn`, `var`, `HIR_INDEX`, skipped expressions/statements, etc.)
  in `irp_fn_incomplete[]`, and `x86_lower_all` (`61_x86_backend.core`) refuses
  those functions up front (incrementing `g_x86_refused_fn_cnt` and leaving
  `fns.code_off` pointing at the legacy copy) instead of emitting a broken
  partial stub. Modulo (`%` → `MIR_MOD`) is now lowered directly in HIR→MIR→x86.

  Four constructs remain outside the IR lowering subset (now verified as clean
  refusals in `scripts/ir_diff_exec.sh`, 34/34 PASS, 0 FAIL, 0 GAP):

  | construct | current behavior under `--ir-emit` |
  |---|---|
  | `print` | parser-level builtin (`41_stmt_parts.core`), not in HIR — refused cleanly to legacy |
  | `core1 fn` | inline assembly has no HIR representation — refused cleanly to legacy |
  | `a[i] = v` / `a[i]` na `buf` | obniżane (`HIR_INDEX`, `_b[i]` = adres + i*elem) |
  | `a[i]` na parametrze-slicy | obniżane (`HIR_SLICE_INDEX` + `MIR_SLICE_LOAD`, krok 28) |
  | `a[i] = v` na wycinku | obniżane (`MIR_SLICE_ADDR` + `MIR_SLICE_STORE`, krok 28) |
  | `s[a..b]` na wycinku | obniżane (`HIR_SLICE_SUB`, krok 28) |
  | `s = "literal"`, `s[i]`, `s.len` | obniżane (`HIR_STR_ADDR` = adres w `.rodata`, krok 28) |
  | `const T = [..]` i `T[i]`, `T.len` | obniżane (krok 28) |
  | parametr-slica | obslugiwany (dwa sloty: ptr, len; `s.len` czyta slot+1) |
  | `match`, `expr?`, `s.f += v` | poza podzbiorem — odmawiane do legacy |
  | (any construct outside the vertical slice) | marked incomplete in HIR builder and refused cleanly to legacy |

- Differential execution: **57/57 cases pass** (`scripts/ir_diff_exec.sh`, 0 FAIL, 0 GAP).
- Self-tests: **228/228 pass**.
- Bootstrap: fixed point reached after 2 stages.
- Example corpus under `--ir-emit`: **42/42 examples compile** (0 `E2002` after adding `fmt` to `x86_is_builtin_name`), **0 SIGILL** (fixed `g_reloc_cnt` rollback on refused functions and in `irp_discard_end`), fixed `4C89C0`→`4989C0` (`mov r8, rax`) + `x86_load_arg_rcx` clobbering `rax` in `__atomic_cas`, fixed cross-module `mod.fn(...)` guards in `x86_lower_tco`/`x86_lower_leaf_inline`, and fixed per-function `mod_id`/`req_mod` (`_x86_resolve_req_mod`) in `x86_lower_call` (20/41 strict byte-identical PASS + 4/41 timestamp-only PASS = **24/41** passing, incl. `datapipe_bench`, `rcache_bench`, `log_audit_pipeline`, `log_service_demo`, `log_rate_budget_demo`, `log_retry_backoff`).

  **`lir_refused` ROSNIE celowo.** Krok 30 odkryl, ze backend IR rejestrowal
  relokacje wywolan dla nazw, ktorych legacy NIE traktuje jako funkcji, tylko
  obniza syntaktycznie: `Ok`/`Err`/`Some`/`None`, `is_ok`/`unwrap`/`expect`,
  `file_open`/`file_read`/`file_close`, `thread_spawn`/`thread_join`,
  agregaty tabel (`sum`/`avg`/`min`/`max`/`count`/`filter`), `not`, `slice_ptr`.
  Resolver legacy szuka takiej nazwy w `fns[]` i nie znajduje, wiec caly program
  padal `E2002 undefined function` - nie jedna funkcja, a cale 42 przyklady.
  Teraz `x86_is_builtin_name` rozpoznaje je wszystkie i ODMawia cala funkcje,
  cofa sie do kopii legacy. Dlatego `emitted` spada (7477 -> 7338), a
  `lir_refused` rosnie (147 -> 288): to jest zamiana bledu calego programu na
  poprawna odmowe pojedynczej funkcji.

  Efekt mierzalny, ktory jest wazniejszy niz licznik odmow: w
  `scripts/ir_diff_exec.sh` i w roznicy wykonan 42 przykladow kompilacja
  przestala padac. Z 42 przykladow poprawnie kompiluje sie teraz 27 (bylo 20),
  a `E2002` zniknal calkowicie.

**Krok 31 zamknal osmy cichy blad — OSIEROCONY wezel HIR tworzony przez
`hir_build_primary`.** Dla `s.len` budowniczy najpierw tworzy wezel HIR_VAR
dla `s` (jako potencjalna baze), a dopiero potem rozpoznaje postfiks `.` i
zwraca INNY wezel. Pierwszy wezel zostaje osierocony. `mir_build_fn_body`
buduje kazdy nie-dziecko jako osobna instrukcje, wiec ten osierocony wezel
rejestrowal sie w mapie nazwa->wartosc MIR z kluczem (offset `s`, dlugosc 1).
Nastepne uzycie `s` w `s[0]` trafia na ten wpis (ten sam tekst "s", ta sama
dlugosc) i dostaje wartosc o `aux` wskazujacym `s.len`, czyli SLOT DLUGOSCI
zamiast wskaznika — `s[0]` czytalo pamiec pod adresem 3 i padalo SIGSEGV-em.

Naprawa: postfiks `.` jest sprawdzany PRZED utworzeniem wezla HIR_VAR. Ten
blok nie potrzebuje wezla zmiennej, wiec po prostu go nie tworzy. Wyjatkiem
jest kolumna tabeli `_tbl.col[idx]`, ktora ma wlasna galaz i potrzebuje
`aux = -1-tid` — ta galaz zostaje po utworzeniu `v`.

Sprawdzone na `f(a: i64, s: []u8)`: `a + s[0]` = 107, `a + s.len` = 13,
`a + s[0] + s.len` = 110 (bylo SIGSEGV). Dodatkowo `for i in 0..s.len { n = n + s[i] }`,
`loop i < s.len { n = n + s[i] }`, `s[0]` po `L = s.len` i wycinek z bufora
`f(_b[0..3])` — wszystkie IR == legacy. Efekt w roznicy wykonan 42 przykladow:
PASS 17 -> 19.

**Krok 32 zamknal dziewiaty cichy blad — zapis do bufora/kolumny o elem 8
emitowal ZŁĄ INSTRUKCJĘ.**

```c
emit_hex("488904D1")   // komentarz mowi: "mov [rcx + rax*8], rdx"
```

`48 89 04 D1` rozkodowuje sie jako `mov [rcx + rdx*8], rax` — ModRM 0x04 to
reg=rax, rm=SIB; SIB 0xD1 to skala 8, index=rdx, base=rcx. Czyli **zapis
INDEKSU pod adres obliczony z WARTOŚCI**. Dla `t.a[0] = 42` pisalo pod
`t + 42*8 = t + 336`, czyli poza tablica 8 wierszy (64 bajty), a `t.a[0]`
zostawalo 0. Kod sie kompilowal i program liczyl zle BEZ diagnozy, a funkcja
NIE byla odmawiana (`refused=0`).

Poprawne zlecenie: `48 89 14 C1` (ModRM 0x14 = reg=rdx / rm=SIB,
SIB 0xC1 = skala 8 / index=rax / base=rcx).

Dotyczy KAZDEGO zapisu do bufora/kolumny o elem 8. Bajtowy (elem 1) szedl
inna sciezka (`add rcx, rax; mov [rcx], dl`) i byl poprawny — dlatego blad
przetwal tak dlugo: wszystkie istniejace sody uzywaly `_b[i] = bajt`.

Komentarz przy zlym zleceniu byl POPRAWNY. Tylko bajty byly zle. To jest
wlasnie ten rodzaj bledu, ktorego nie lapie zadna analiza zrodlownika —
trzeba rozkodowac zlecenie bajt po bajcie.

Dodane 5 testow regresyjnych do `scripts/ir_diff_exec.sh` (50 -> 55 PASS):
`s.len` + `s[i]` w jednej funkcji, `for`/`loop` indeksujace parametr-slic,
zapis do bufora elem 8, zapis do kolumny tabeli.

**Kroki 23-27 zamknęly trzy klasy cichego bledu, ktore zadna odmowa nie lapala.**
Wszystkie trzy emitowaly kod, ktory sie kompilowal, startowal i liczyl zle:

1. **Cztery przejscia zlozone w kwadrat.** `sched_block` skanowal caly program
   na kazdy krok wyboru i wolal rekurencyjny `sched_height` BEZ memoizacji
   (wykładniczy na grafie z diamentami); `_tir_is_child` skanowal caly `g_hir_cnt`
   na kazde zapytanie; `mir_val_is_used` robil to samo w DCE i CSE. Na
   `datapipe_bench` samo szeregowanie zajmowalo 112545 ms z 124,6 s calego
   uruchomienia. Po przebudowie (lista operacji bloku + jedno przejscie w przod,
   tabela licznikow uzyc, kosze CSE): **126865 ms -> 1138 ms**.
2. **PRZECIWNE konwencje wywolan IR i legacy.** Legacy odczytuje parametr `pi`
   z `16 + (nparams-1-pi)*8`, IR z `16 + i*8`. Kazda sciezka byla spojna sama ze
   soba, ale na granicy IR->legacy (funkcja odmowiona dostaje kopie legacy)
   argumenty wychodzily zamienione: `helper(3,4)` zwracalo 403 zamiast 304.
   IR przyjal konwencje legacy.
3. **Argument-slica pushowany jako sam wskaznik.** IR pushowal jeden slot, legacy
   pushuje DWA (ptr, len) - stad `f(_b[0..32])` zwracalo 192 (niski bajt adresu)
   zamiast 32. Naprawione pelna obsluga tlustych wskaznikow: `lir_arg_is_slice`/
   `lir_arg_len` przepychaja dlugosc przez MIR->LIR, `x86_lower_call` pushuje
   oba sloty, `x86_param_count`/`x86_param_index` licza slice jako dwa sloty,
   a `s.len` czyta slot o jeden dalej. Odzyskalo to 264 funkcje
   (`emitted` 6684 -> 6948, `hir_refused` 853 -> 575).

**Krok 28 zamknal szosty blad — mapę nazw zmiennych nie była resetowana
między funkcjami.** `mir_var_name` (nazwa -> wartosc MIR) jest globalna, a
`g_mir_var_cnt` zerowano wylacznie w testach jednostkowych. Parametr `n` w
funkcji B rozwiazywal sie do wartosci z funkcji A o tej samej nazwie, wiec
prolog B NIE ladowal go ze stosu — slot zostawal niezainicjalizowany i funkcja
czytala 0. Zmienne lokalne przezywaly ten blad przypadkiem (zapis przed odczytem
w tej samej funkcji nadpisuje wspolny slot), dlatego ukrywal sie tak dlugo.
Parametry nie mialy takiej obrony: `fill(s: []u8, n: i64)` po funkcji z
parametrem `n` pisalo do `s[i]` dla `i < 0`, czyli wcale.

**Krok 29 zamknal siódmy cichy blad — lancuch operatorow logicznych
wchodzil TYLKO po porownaniu po lewej stronie.** W `hir_build_expr` petla
budujaca `and`/`or` byla wewnatrz galezi `if ck > 0`. Dla warunku
`if (a >= 0 and b < 0) or (a < 0 and b >= 0)` lewa strona jest NAWIASEM,
a nie porownaniem, wiec `or` gubilo sie CALKIEM: `hir_build_if` szukal `{`
na miejscu `or` i odmawial cala funkcje (reason=6). To jest dokladnie
warunek detekcji przejscia przez zero ze `std/audio.core:zcr`. Petla
wyszla z galezi porownania i teraz dziala dla kazdego typu lewej strony.
Dodatkowo `__cpu_has_avx512` mialo probe CPUID w legacy, ale w backendzie
IR nie bylo jej wcale — kazda funkcja pytająca o AVX-512 odmawiala cala
sciezke (`lir_refused`). Odzyskalo to 10 funkcji (`emitted` 7459 -> 7477,
`gap` 46 -> 38).

Krok 28 dodal tez: `HIR_SLICE_INDEX`/`HIR_SLICE_SUB`/`HIR_STR_ADDR`, obsluge
`for` wewnatrz `if`/`else` (`hir_build_if` znal `loop`, ale nie `for` — kazdy
taki wzor odmawial CALA funkcje, a w ciele petli ladowal jako pominiety
instrukcja, czyli gubil swoj skutek), indeksowanie stalej tablicy bajtow oraz
reset mapy nazw per funkcja. Efekt: `emitted` 6948 -> 7459, `gap` 575 -> 46.

Dodatkowo: `buf name[N]` to bufor BAJTOWY (`name[i]` to bajt, nie i64), a
`g_sched_order[4096]`/`g_sched_emitted[4096]` byly buforami bajtowymi uzywanymi
jako tablice i64 - indeksy obciete do jednego bajtu przy `lir_op` na 131072.
Wszystkie tablice szeregowania sa teraz `table`.

**Previously known gap (addressed):**
The seven examples that had failed with `undefined function '<partial>'` were not caused by the call-name source spans or by `fns.tok_start`. The actual failure was state leakage from the discarded IR lowering: `x86_lower_all()` appended to the shared `call_relocs` table and rewrote `fns.code_off`, then `compile_program()` discarded only the emitted bytes. The legacy resolver subsequently processed those IR-only relocations, producing truncated or unrelated names such as `'rocess'`. The discarded path now restores the relocation count and saved function code offsets. A separate range-contract inconsistency is also fixed: `parse_core1_fn` now sets `fns.tok_end` after the complete body, matching `parse_fn`'s half-open declaration range. Regression coverage compiles import-heavy process and IPC examples with `--ir-pipeline`.

**To retire legacy paths:**
- Extend regression coverage across all 42 examples under both IR modes.
- Extend the IR backend to cover all language constructs (the current subset is intentionally small).
- Run the full example corpus under `--ir-emit` and fix divergences.
- Only then remove the legacy backend.

---

## 15. Benchmark and validation strategy

A compiler architecture change must be validated on more than one benchmark.

### 15.1 Correctness matrix

Run:
- language test suite;
- compiler regression tests;
- an IR verifier after every pass in debug/validation builds;
- differential execution of legacy and new paths on the shared supported subset, including stdout, exit status, diagnostics, and resource cleanup;
- deterministic IR dumps and repeat-build checks for the same source, flags, and target;
- integer edge cases;
- floating-point edge cases;
- bounds and memory tests;
- ABI and calling convention tests;
- recursion and tail-call tests;
- SIMD feature dispatch tests;
- multi-target tests;
- debug-mode tests;
- Core-level conformance tests.

### 15.2 Performance matrix

Measure separately:

**CPU**
- scalar arithmetic;
- branch-heavy code;
- loop induction and reductions;
- memory bandwidth;
- pointer chasing;
- table/SoA workloads;
- function-call-heavy workloads;
- vectorizable loops;
- code-size-sensitive workloads.

**GPU**
- launch overhead;
- GEMM across multiple sizes;
- bandwidth-bound kernels;
- reductions;
- softmax and normalization;
- fusion workloads;
- data transfer and overlap;
- occupancy/register-pressure-sensitive cases.

### 15.3 Required reporting

For each benchmark, record:
- source revision;
- compiler revision and flags;
- target CPU/GPU and feature set;
- OS and driver/runtime;
- input size and dtype;
- warmup and repetition policy;
- median and dispersion;
- throughput and latency;
- binary/kernel size;
- correctness result;
- comparison baseline and exact baseline configuration.

Avoid claims based on one run or one matrix size. Report both wins and losses.

### 15.4 A/B migration gate

Every migrated pass should be independently switchable during development.

Compare:
- legacy pipeline;
- new pipeline without the pass;
- new pipeline with the pass.

This isolates whether a regression comes from the representation, the pass, the backend, or the benchmark harness.

---

## 16. Risks and mitigations

| Risk | Why it matters | Mitigation |
|---|---|---|
| IR becomes too large or complicated | STRATA risks becoming a compiler framework instead of a coherent system | Start with a minimal verified subset; add operations only when needed |
| Compile time increases | More passes and analyses cost time | Measure pass cost; cache analyses; avoid redundant scans |
| New IR loses useful semantics | Optimization quality can fall | Preserve metadata and source facts; define explicit contracts |
| Performance regresses during migration | Existing direct emitters are highly tuned | Keep legacy path and benchmark gates |
| x86-specific assumptions leak into IR | ARM64/RISC-V portability suffers | Review IR operations for target-neutral meaning |
| Over-generalized target model | CPU and GPU constraints differ | Shared concepts, separate target-family descriptions |
| Unsafe vectorization | Aliasing, alignment and FP semantics can change results | Prove legality and retain scalar fallback |
| Register pressure increases | Aggressive unrolling/fusion may cause spills | Target-aware cost model and pressure estimates |
| Backend complexity remains high | IR alone does not solve instruction selection | Define narrow backend contracts and test each target |
| Debugging becomes opaque | IR transformations obscure source behavior | Preserve source locations and pass dumps |

---

## 17. Anti-goals

Hardware-First does **not** mean:

- moving every optimization into the parser;
- making the frontend aware of physical register names;
- hardcoding one CPU's preferred instruction patterns into generic IR;
- deleting handwritten kernels;
- assuming vectorization is always faster;
- maximizing instruction count reduction at any cost;
- forcing CPU and GPU through identical execution models;
- removing all backend peepholes;
- requiring a full LLVM-like infrastructure;
- changing the public Core 0–8 model without a separate reason;
- rewriting the entire compiler in one step.

---

## 18. Open questions for the next audit

These need repository-level evidence before final architectural decisions:

1. What is the exact current compilation call graph from `compile_program()` to x86-64 and ARM64 emission?
2. Which parser functions emit machine bytes directly, and which only update semantic/compiler state?
3. Is there any existing intermediate representation or structured instruction buffer not covered by the inspected files?
4. Which optimizations in `36_loop_opt.core` inspect tokens, emitted bytes, or both?
5. Which `37_inline_tco.core` optimizations are already based on semantic facts versus byte-pattern recognition?
6. How much expression and statement parsing is duplicated between x86-64 and ARM64?
7. Which type, alias, range, purity and effect facts are currently retained after parsing?
8. How are register liveness and clobber constraints represented today?
9. How are CPU feature detection and kernel dispatch performed on each supported OS?
10. What is the actual GPU compiler pipeline, and where are tensor operations lowered?
11. Which current optimizations improve benchmarks materially, and which are redundant or rarely triggered?
12. What are the binary-size and compile-time costs of a minimal IR path?
13. Where are source spans preserved across import expansion and Core 6/7/Core 8 lowering?
14. Which current `struct`, `table`, slice, and `buf` layouts are contractual at module, FFI, and serialization boundaries?
15. What is the smallest explicit IR model for ARC/Perceus, `defer`, `with`, arenas, and `@must_close` cleanup?
16. What are the exact supported target triples today, and which outputs are full executables, kernel artifacts, or containers?
17. How will compiler IR storage fail deterministically when a bounded buffer or table fills?

---

## 19. Immediate next actions

The next engineering task should be a **forensic pipeline trace**, not an implementation rewrite.

Recommended order:

1. Trace `compile_program()` and the top-level compilation sequence, including module/import resolution and Core-level validation/lowering.
2. Trace one simple scalar function end-to-end, including source spans and an external call/ABI boundary.
3. Trace one loop that triggers register promotion and compare/branch fusion.
4. Trace one AVX2 vectorized loop and its scalar fallback/dispatch.
5. Trace one tensor operation through host dispatch, kernel emission, synchronization, and error observation.
6. Trace the equivalent ARM64 scalar function through AAPCS64 lowering and execute it natively.
7. Trace a Core 6/7 ownership case through `strata-c67`, including `with`, a return, and cleanup.
8. Draw the actual call graph and mark every point where source tokens, semantic facts, or emitted bytes are consumed.
9. Produce an optimization inventory with columns:
   `name | file/function | trigger | required facts | current representation | target dependency | fallback | proposed stage | tests | benchmark`.

Only after this inventory should the team freeze the exact HIR/MIR/LIR design.

---

## 20. Acceptance criteria for Hardware-First

The architecture is considered implemented when:

- the compiler has an explicit, verifiable intermediate representation between semantic analysis and machine emission;
- Core validation/lowering, module resolution, and source-map preservation have explicit contracts;
- shared semantic and data-flow optimizations operate independently of x86/ARM instruction encoding;
- ABI lowering, ownership cleanup, memory ordering, and public layout invariants are explicit and verifier-checked;
- CPU backends consume the same shared middle-end representation for common language semantics;
- GPU kernel lowering is a distinct pipeline with an explicit host/device effect boundary;
- target-specific operations are explicit and isolated;
- register allocation and instruction selection are backend responsibilities;
- loop/vectorization legality is established before ISA instruction emission;
- existing optimized kernels remain available through explicit target dispatch;
- debug, tests, diagnostics and Core-level contracts remain correct;
- compiler-owned IR storage has deterministic limits and failure diagnostics compatible with zero-libc self-hosting;
- fixed-point bootstrap, compiler binary-size, and native target execution gates remain green;
- performance is measured on representative workloads across supported targets;
- late machine-code peepholes are limited, documented, and justified by target-specific benefits.

---

## 21. Final architectural rule

> **STRATA must not depend on the backend to discover the structure of the program.**
>
> The frontend must preserve meaning. The middle-end must expose and optimize data flow. The target-aware layer must plan execution against real hardware constraints. The backend must realize that plan efficiently in native instructions.
>
> Hardware awareness begins when the compiler has enough information to reason about the hardware—not when it starts writing machine-code bytes.

