# STRATA — Error Code Index

Every diagnostic STRATA emits carries a stable code (`E1001`–`E9006`, plus the `W1xxx` warnings
below). Codes are part of the JSON protocol (`"code"` in every `--json` answer), so they are
**append-only**: a code never changes meaning, and retired codes are not reused.

This file is checked automatically (`scripts/docs_doctor.sh`, check 10): the set of codes listed here
must equal the set the toolchain actually emits. A new `E####` in `compiler/src/` without a row here
turns the documentation gate red — that is the point, because a code without a meaning is a code
nobody can act on.

| Range | Area |
| --- | --- |
| `E1xxx` | lexing & syntax |
| `E2xxx` | symbols, types, values, safety traps |
| `E8xxx` | lowering edges: Core 8 pipelines, slices, `.rodata`, compiler limits |
| `E9xxx` | targets & experimental backends |

## E1xxx — lexer and parser

| Code | Fires when |
| --- | --- |
| `E1000` | internal emitter error — should never reach a user; if it does, it is a compiler bug |
| `E1001` | syntax error: a token in the wrong place, missing `)`, a `filter`/aggregate written wrong, `let`/closure syntax we do not have |
| `E1005` | `var b: [N]u8` — byte arrays are `buf b[N]` (8-byte elements are `var a: [N]i64`) |
| `E1006` | unknown `@annotation` |
| `E1040` | unterminated string literal: the closing quote is missing (a string cannot span a line) |

## E2xxx — symbols, types and values

| Code | Fires when |
| --- | --- |
| `E2001` | a symbol used the wrong way: undeclared variable, a struct where one scalar is expected (`print(p)`), an undeclared slot |
| `E2002` | undefined function — including a call without the module's `import` (the hint names the module) |
| `E2003` | unknown struct field, buffer, table column or module member |
| `E2004` | wrong number of arguments for a **direct** function call (function pointers use `E2053`) |
| `E2005` | type mismatch — including `type Name = ...` with anything other than `i64` |
| `E2006` | malformed `import` (module identifier expected) |
| `E2008` | `scope` nesting deeper than 32 levels |
| `E2009` | module-level `var` initialized with something that is not one integer/f64/hex literal, a `-literal`, or a `const` name |
| `E2010` | duplicate module-level `var`/`buf` name across modules (module-level `var` and `buf` share one namespace; rename one to avoid silent corruption) |
| `E2011` | effect contract violation: `@no_alloc`, `@no_io`, `@no_syscall`, or `@pure` function directly or transitively performs a forbidden effect (OS allocation, I/O, syscall, or global write) |
| `E2030` | an `i64` parameter (or field) given an `f64` value — `f64 → i64` is never implicit |
| `E2031` | an `f64` parameter (or field) given an `i64` value — `i64 → f64` is never implicit |
| `E2032` | a `fn` that declares a return type has no `return` |
| `E2033` | integer literal does not fit in `i64` |
| `E2034` | `f64` literal parses to infinity |
| `E2035` | `fn main` is declared but never called (STRATA has no implicit entry point) |
| `E2036` | constant index past the last row of a `table` |
| `E2037` | `break`/`continue` outside a loop |
| `E2038` | division by a literal zero (the divisor is known at compile time) |
| `E2039` | shift count out of range (≥ 64 or negative) |
| `E2040` | assignment to a `const` |
| `E2041` | `exit` without an exit code |
| `E2042` | `+`/`-` with a string or slice (STRATA has no string concatenation) |
| `E2043` | array literal `[...]` used as a value (only `const NAME = [...]` makes a `.rodata` array) |
| `E2044` | wrong number of arguments for a struct constructor — every field is explicit |
| `E2045` | `f64` literal that does not fit in `i64` inside an explicit cast |
| `E2046` | `i64("...")` — parsing text is `string.parse_i64(s)` |
| `E2047` | slicing a numeric array (`var a: [N]i64`) would give a `[]u8` byte view |
| `E2048` | constant index out of bounds for a `buf`/`[N]i64` |
| `E2049` | a container operation on a single value (`.len`, `[i]`, `+=` on a plain scalar) |
| `E2050` | assigning an `f64` into a `buf` byte slot (would truncate) |
| `E2051` | stray closing bracket (`}`, `)`, `]`) with nothing open at that level |
| `E2052` | struct value type mismatch: copy between different struct types, scalar for a struct parameter, struct for a scalar parameter (`v0.9.106`) |
| `E2053` | function-pointer misuse: unsupported `fn(...)` signature, wrong arity of an indirect call, a non-function initializer, a callback whose arity/shape does not match the parameter type (`v0.9.107`) |

## E8xxx — lowering edges and compiler limits

| Code | Fires when |
| --- | --- |
| `E8020` | `\|>` rate mismatch: the producer class is faster than the block's declared input class |
| `E8021` | `\|>` needs a block or function name |
| `E8024` | `block` without a valid `@rate(in: C, out: C)` declaration |
| `E8025` | scalar/`[]u8` argument mismatch (pass `p.ptr`/`p.len`), or a struct-returning call used as a value |
| `E8026` | `as` with an unsupported target type (`i64`, `u8`, `u32`, `f64` only) |
| `E8027` | returning a `[]u8` backed by a local `buf` (the storage dies with the frame) |
| `E8030` | a read-only `.rodata` argument passed to a parameter the callee writes |
| `E8031` | a comparison that is not evaluated as a value (missing parentheses) |
| `E8032` | `var x: []u8` without a usable initializer |
| `E8033` | `var s: []T` at global scope (the `(ptr, len)` pair lives in a frame) |
| `E8034` | a constant expression that is not constant |
| `E8036` | aggregate (`sum`/`min`/`max`/`avg`) over a `u8`/`u32` column |
| `E8037` | a local buffer above the 256 KiB per-function limit |

## E9xxx — targets and experimental backends

| Code | Fires when |
| --- | --- |
| `E9001` | the `linux-arm64` backend refuses a construct it does not lower (including `fn(...)` function pointers since `v0.9.107`) |
| `E9002` | the `esp32-c3` (RV32IM) subset refuses an identifier or construct |
| `E9003` | `windows-x86_64` refuses a Linux-only construct (e.g. `extern` fn returning `f64`) |
| `E9004` | an internal compiler limit was reached (table capacity) — reported as a first-class diagnostic with a location |
| `E9006` | `extern "DLL" fn ... -> f64` on PE32+ (the `xmm0` return is not lowered) |

## E71xx — Hardware-First IR verifier (experimental, `--ir-pipeline`)

These fire only on the IR pipeline (`--ir-pipeline`), which is not the default yet. They come from
the MIR/LIR verifier described in [HardwareFirst_IR_Spec.md](HardwareFirst_IR_Spec.md) §7: a
malformed IR program — a use before its definition, a block without a terminator, an out-of-range
operand, an SSA phi whose operand count does not match its predecessor count — is reported instead
of silently corrupting the backend.

| Code | Fires when |
| --- | --- |
| `E7100` | IR value used before its defining operation (dominance / use-before-def) |
| `E7101` | MIR block has no terminator, or its terminator is missing from the op table |
| `E7102` | SSA `phi` operand count does not match the block's predecessor count |
| `E7103` | jump / branch successor or predecessor index is out of range |
| `E7104` | physical register or stack slot referenced in MIR (belongs to LIR only) |
| `E7105` | IR operation operand count or kind does not match the opcode |
| `E7106` | operand, block or value index is out of range |
| `E7107` | an IR operation lacks a source location (`src_tok`), so a backend diagnostic would be unattributable |
| `E7108` | LIR virtual register defined twice, or used before its definition |
| `E7109` | target-specific constraint checked at the wrong IR level |

### E72xx — Tensor IR verifier (Phase 5, `--ir-pipeline`)

The tensor layer sits **above** MIR, so its codes are `E72xx` and not another block of `E71xx`:
`E71xx` describes scalar/control IR, `E72xx` describes the tensor graph. These fire only when the
HIR→TIR bridge (`58_tir_bridge.core`) actually produced nodes; a program without tensors has an
empty graph and no code fires.

| Code | Fires when |
| --- | --- |
| `E7201` | a TIR node has a shape that cannot be derived (elementwise operands with different shapes, or a GEMM whose inner dimensions disagree) |
| `E7202` | a TIR node has a dtype that cannot be promoted (for example mixing a boolean with an unsupported kind) |
| `E7203` | a TIR operand is used before it is defined, or its index is out of range (same rule as `E7100`, at the tensor level) |
| `E7204` | a TIR node has an opcode or arity that no kernel implements |

## Warnings

| Code | Fires when |
| --- | --- |
| `W1002` | a new variable looks like a typo of an existing one (`lossN` vs `loss`) |
| `W1004` | unreachable code after `return` |

## What is intentionally *not* a code

`must_use` violations, `@no_recurse` cycles and the "struct returned by a call used as a value"
(`E8025`) are checked as hard errors, but they are reported through their own paths; the list above
covers every code the compiler and the tools can put in the `"code"` field. See
[LANGUAGE_REFERENCE.md §14](LANGUAGE_REFERENCE.md) for what the language does not have at all, and
[COMPATIBILITY.md](COMPATIBILITY.md) for per-target behaviour.
