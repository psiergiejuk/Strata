# STRATA Language Reference (`0.9.0`)

Authoritative specification for the `.core` language as implemented by the Stage 2 self-hosted compiler (`compiler/src/*.core`, zero `libc`, zero GC, zero VM). For the frozen Core 2 ABI and W^X invariants, see [CORE2_CONTRACT.md](CORE2_CONTRACT.md).

---

## 1. Execution Model & Program Structure

STRATA lowers source code through five layers in a single compiler:

```text
Core 4 (Ergonomics, UFCS, Tests, Contracts)
  → Core 3 (Scoped Arenas, Struct SROA, Nominal Handles)
  → Core 2 (Frozen Portable Anchor: i64/f64, SoA/AoS, Result/Option)
  → Core 1 (Structured x86-64 / AAPCS64 Assembly, AVX2/AVX-512 SIMD)
  → Core 0 (Machine Code → ELF64 / PE32+ / SUEF v1)
```

A `.core` file contains top-level declarations (`import`, `const`, `type`, `enum`, `struct`, `table`, `buf`, `var`, `fn`, `pub fn`, `core1 fn`, `extern`, `test`, `gui_test`) and optional executable top-level statements. There is no mandatory `main()` wrapper. If execution falls off the end of top-level code without calling `exit(code)`, the compiler emits an implicit `exit(0)`.

> **`fn main()` is never called for you (`v0.9.99`):** a declaration named `main` is an ordinary function. Since there is no implicit entry point, declaring `fn main` and nothing else produces a program that executes no code and exits `0`. The compiler now emits `warning: fn 'main' is declared but never called … [W1001]` so this cannot go unnoticed.

---

## 2. Lexical Structure

### Comments & Doc-Comments
- `# ...` — line comment (to end of line)
- `// ...` — line comment
- `/// ...` — item doc-comment (consumed by `strata-doc` and doctests)
- `//! ...` — module doc-comment

### Identifiers & Literals
- **Identifiers:** `[A-Za-z_][A-Za-z0-9_]*`
- **Integer literals:** decimal (`42`, `-7`), hexadecimal (`0xFF`, `0x140000000`), signed `i64` range
- **Floating-point literals (`f64`):** IEEE-754 binary64 (e.g. `3.14159`, `0.5`, parsed with 0-ULP accuracy)
- **Character literals:** single byte `'a'`, `'\n'`, `'\r'`, `'\t'`, `'\\'`, `'\''`, `'\0'`
- **String literals:** double-quoted UTF-8 byte slices `"hello\n"` (type `[]u8`), placed in `.rodata` (`R+X` on ELF64, `R--` `.rdata` on PE32+); with `--protect`, XOR-obfuscated and decoded on the stack
- **Boolean literals:** `true` (`1`), `false` (`0`)
- **Statement separators:** newlines terminate statements; `;` is accepted between short statements in some compiler/stdlib contexts, though newline-per-statement is canonical and recommended for user code.

### Operators & Punctuation

| Category | Tokens |
| --- | --- |
| Arithmetic | `+`, `-`, `*`, `/`, `%` (integer-only `i64` `idiv`, truncating toward zero) |
| Bitwise & shifts | `&`, `|`, `^`, `<<`, `>>` (arithmetic shift right, count masked `& 63`) |
| Comparisons | `==`, `!=`, `<`, `<=`, `>`, `>=` |
| Logical | `and`, `or` (short-circuit), `not` |
| Assignment | `=`, `+=`, `-=`, `*=`, `/=`, `%=` |
| Arrows & delimiters | `->`, `=>`, `..`, `(`, `)`, `{`, `}`, `[`, `]`, `,`, `:`, `.`, `?` |
| Casts | `expr as T` — `T` ∈ `i64`, `u8`, `u32`, `f64` (postfix, binds tighter than `*`; unknown target is `E8026`) |

---

## 3. Types & Memory Representations

| Type | Representation | Notes |
| --- | --- | --- |
| `i8`, `i16`, `i32`, `i64` | 64-bit register/slot (two's complement) | Narrow stores truncate; wrapping modulo $2^{64}$ on `+`, `-`, `*` |
| `u8`, `u16`, `u32`, `u64` | 64-bit register/slot (`u8` loads zero-extended) | `buf[i]` stores `v & 0xFF` |
| `bool` | `i64` (`0` or `1`) | Interoperable with integer conditions |
| `f64` | IEEE-754 binary64 (64-bit bit-pattern in GPR; SSE2 `xmm0`–`xmm1` ops) | `%` modulo is rejected for `f64` at compile time |
| `[]u8` | Fat slice `(ptr: i64, len: i64)` | Non-owning view into `.rodata`, `argv`, or caller arena/buf; returned in `(rax, rdx)`. Negative `len` clamps to `0` |
| `enum E { A, B }` | `i64` discriminant (`0, 1, ...`) | Referenced as `E.A`, `E.B` |
| `struct S { ... }` | Scalar Replacement of Aggregates (SROA) | Supports both multi-line and single-line (`struct Pt { x: i64, y: i64 }`). Zero heap overhead |
| `type Name = i64` | Nominal handle type (zero runtime cost) | Module-scoped and distinct at calls, returns, assignments, `scope`, and `for ... in` (`0` literal allowed) |
| `Option<T>` | Tagged pair `(val, tag)` in `(rax, rdx)` | `Some(v)` (`tag = 0`), `None` (`tag = 1`) |
| `Result<T, E>` | Tagged pair `(val_or_err, tag)` in `(rax, rdx)` | `Ok(v)` (`tag = 0`), `Err(e)` (`tag = 1`). Must-use enforced |
| `table name[N] { ... }` | Deterministic `mmap`/`munmap` arena | `@layout(SoA)` default (column stride 8 B, AVX2-eligible) or `@layout(AoS)` |
| `table name[N] = [...]` | Static 1-column `v: i64` SoA table | Accessed via `name.v[i]`; supports hex, negative ints, multiline, trailing comma |
| `buf name[N]` | Contiguous zero-initialized byte arena | `name.ptr` gives raw `i64` pointer; `name[i]` reads/writes `u8` |

### Numeric Casts (`expr as T`, since `v0.9.33`)

`as` is a **postfix** operator that binds tighter than every binary operator and looser than
postfix forms, so `p.x as u8`, `f(a) as i64` and `255 as u8 * 2` (= `(255 as u8) * 2` = `510`)
all mean what they look like. Before `v0.9.33` the word `as` was just an identifier in the token
stream and every cast died on `E1001 unexpected token`.

| Cast | Emitted code | Result |
| --- | --- | --- |
| `x as u8` | `movzx eax, al` | low 8 bits, upper bits **zeroed** (`300 as u8` → `44`, `-1 as u8` → `255`) |
| `x as u32` | `mov eax, eax` | low 32 bits, upper 32 bits zeroed (`-1 as u32` → `4294967295`) |
| `x as i64` (from `f64`) | `cvttsd2si` | truncation **toward zero** (`3.9` → `3`, `-2.7` → `-2`) |
| `x as i64` (from integer) | nothing | identity — integers are already `i64` slots |
| `x as f64` (from integer) | `cvtsi2sd` | IEEE-754 binary64 bit-pattern in the GPR (`as f64` is free on an `f64`) |

Notes that save debugging time:

- The only accepted targets are `i64`, `u8`, `u32` and `f64`; anything else (including `i8`,
  `i16`, `u16`, `u64` and `[]u8`) is a hard `E8026` — narrow integer *types* are storage widths,
  not cast targets.
- A cast needs a type name: `x as` and `x as 7` are `E8026` too, not a silent no-op.
- An unknown target consumes one token before the error, so `x as u16` reports **one** diagnostic
  instead of an `E1001` cascade.
- Casts work inside interpolation (`"{v as u8}"`, `"{9 as f64 / 2 as f64}"` → `4.500000`),
  in call arguments, in `if` conditions and on table/`buf` elements (`b[0] as u8`).
- `f64` values travel as bit-patterns in GPRs, so `print(1 as f64)` prints the **pattern**
  (`4607182418800017408`), exactly like `print(1.5)` does today. Use interpolation to format:
  `print("x={1 as f64}")` → `x=1.000000`. (Pre-existing `f64` printing behaviour, not a cast rule.)

### Constants & Globals
- **Integer constant:** `const LIMIT = 1024` (must fit signed `i64`), and since `v0.9.23` the value is
  a full **constant expression**: literals, earlier `const`s, parentheses and `+ - * / % << >> & |`
  with normal precedence — `const C = 2 * 3 + 1` is `7`, `const D = (2 + 3) * 4` is `20`,
  `const E = 1 << 6` is `64`. Anything else is a hard error `E8034`; before `v0.9.23` the parser read
  only `val [op val]` and silently dropped the tail (`2 * 3 + 1` became `6`).
- **Constant expressions size declarations too (`v0.9.23`):** `buf ring[LOG_CAP * LOG_SLOT]`,
  `table slots[LANES * 2] { … }` and `var a: [A * 2]i64` all go through the same evaluator. Before,
  each read a single token, so `buf ring[A * B]` was allocated with `0` bytes and failed on first write,
  and `table t[MAX]` with a named bound was `E2003`/garbage.
- **Octal and character literals:** `0o755` is `493` and `'A'` is `65` (`'\n'`, `'\t'` too).
  Octal was silently `0` before `v0.9.23` (the lexer read `0` and then a separate identifier `o755`).
- **Qualified constant:** `mod.NAME` (`blocks.MODE_SLUG`, `game.BTN_LEFT`) — a module
  prefix may qualify a `const`, so named limits/tags do not have to be re-typed as magic numbers.
  Constants live in one flat namespace, so the prefix is for readability, not isolation.
- **`buf`/`table` storage is pooled (`v0.9.24`):** all global `buf`/`table` declarations share **one**
  `mmap` at startup; each gets its own `base + offset` slice of it. A program with 50 buffers emits
  one `mmap` instead of 50 (and is ~2 KB smaller, because every `mmap` was ~30 bytes of code).
  Local `buf` inside a function body still maps its own memory on entry — a function may be called
  in a loop and recursion is not forbidden, so local storage cannot be shared.
- **`.rodata` byte array constant:** `const LUT = [0x01, 0x02, 0x03]` (immutable, stored in `.rodata`).
- **`buf` as a `[]u8` value (since `v0.9.7`):** a whole `buf` may be passed where `[]u8` is expected —
  `f(b)` passes `(ptr, len = buf size)`, no `b[0..N]` slicing needed. Passing a `buf` where a scalar is
  expected is `E8025`; `return b` from a `-> []u8` function is `E8027` (the storage dies with the frame).
- **`.rodata` is read-only — and that is now a compile error (`E8030`, since `v0.9.14`):** a string
  literal and a `const [..]` array live in `.rodata` (mapped `RX`), so passing one to a parameter
  that the callee writes through is an immediate SIGSEGV with no message. The compiler scans every
  function body of the file and refuses the call:
  ```strata
  fn set1(s: []u8) -> i64 { s[0] = 88  return s.len }
  set1("abc")          # error[E8030]: argument is read-only .rodata, but that parameter is written
  ```
  The check also follows wrappers (`fn fwd(s: []u8) { return set1(s) }` → `fwd("abc")`) and sees
  calls inside `"{...}"` interpolation. **What it does not see** (honest limits, all measured):
  a slice *variable* first assigned a literal (`sl = "abc"  set1(sl)` still compiles and SIGSEGVs —
  that needs dataflow, not a token scan) and calls written as `mod.fn("abc")` across modules
  (modules compile separately, so the callee's body is not in this file). Pass a `buf`.
- **A comparison is a value too (`v0.9.20`; before that it was silently dropped):** every value
  context (`return`, `x = …`, a `fn f() -> i64 = …` body, a call argument) now parses the full
  expression ladder, so `== != < > <= >=` produce a real `0`/`1`:
  ```strata
  fn is3(a: i64) -> i64 = a == 3          # 1 / 0
  x = v >= 1 and v <= 5                   # 0 / 1 (and/or are normalized, not raw operands)
  fn flag(v: i64) -> i64 = ((v & 32) != 0)  # 0/1, not the mask
  take(a == 3)                            # works since v0.9.20 (was E1001 "expected ')'")
  f(s).len                                # postfix on a call result (was silently ignored)
  ```
  Until `v0.9.19` the comparison was **dropped silently** in those positions — `return a == 3`
  returned `a`, `x = a != 3` stored `a`, and `f(s).len` left the pointer in `RAX`. `E8031` remains as
  a guard rail: if a value expression still ends with an unconsumed comparison operator (e.g. a
  chained `a == b == c`, which the grammar does not associatively chain), it is a hard error
  instead of a wrong value.
- **`and` / `or` / `not` as values (`v0.9.20`):** `x = a > 1 and b < 2` stores `0`/`1`. Normalization
  happens only when the expression actually contains `and`/`or`, so plain `x = a + 4` stays `7`.
- **`var s: []T` needs a function body (`E8033`, since `v0.9.23`):** the `(ptr, len)` pair lives in a
  frame, so a *global* slice variable read from inside a function returned garbage (silently `0`).
  Declare it inside a function, or use `buf b[N]` for storage that must outlive a call.
- **`var s: []T = …` is a real slice declaration (`v0.9.21`; `v0.9.19` made it `E8032`):** the pair
  `(ptr, len)` lives in two frame slots, exactly like the plain `s = <slice>` binding, so `.len`,
  `.ptr`, `s[i]` and passing it to a `[]u8` parameter all work. Accepted initializers:
  ```strata
  var s: []u8 = "abcdef"                 # literal (minted into rodata)
  var s: []u8 = b[1..4]                  # buffer sub-slice
  var s: []u8 = slice_from_raw(p, n)     # any expression producing a (ptr, len) pair
  var s: []u8 = t                        # copy of another slice variable
  var st: []i64 = b[0..4]                # element type is carried, `.len` counts elements
  ```
  Without an initializer (`var s: []u8` alone) it is still `E8032` — an unbound pair would be a
  silent zero-length slice, and the old `var a: [N]i64` branch used to eat it.
- **Slices are values, not only arguments (`v0.9.21`):** `x = t`, `s = t` and `t.ptr` now work.
  Before, a bare slice variable in a value position was `E2001 undeclared variable`, and
  `t.<anything>` returned the *length* — so `t.ptr` silently equalled `t.len`. Ranges in value
  position (`b[1..4].len`) also return the sub-slice instead of the byte at the start index.
- **A `[]u8` parameter is writable (`v0.9.22` — it always was, the docs were wrong):** `d[i] = v`
  inside the callee writes through to the caller's buffer, including inside loops over `d.len`,
  through two levels of calls, for `[]i64` element types, and for a `s = d[0..4]` slice variable:
  ```strata
  fn fill(d: []u8, v: i64) -> i64 { for i in 0..d.len { d[i] = v }  return d.len }
  fill(B[0..4], 88)          # B[0..3] == 88
  ```
  `std/mem.core` used to document this as `E2003 unknown buffer 'd'` and therefore exposed every
  mutating helper as `(dst: i64, cap: i64)`. That note was stale; the pointer signatures are now
  kept only for raw pointers (arena memory, `os.argv`), and slice-native variants exist:
  `mem.copy_slice(dst, src)`, `mem.fill_slice(dst, v)`, `mem.zero_slice(dst)`,
  `string.copy_slice(dst, src)`, `string.to_upper_slice(s)`, `string.to_lower_slice(s)`.
- **`std.*` byte API (`v0.9.21`):** text kept as a raw `(ptr, len)` pair no longer needs private
  loops in each app — `mem.eq_bytes(a, b, n)`, `mem.copy_bytes(dst, src, n)`, `mem.find_byte(p, n,
  ch)`, `string.eq_bytes(ptr, n, "GET")`, `string.find_byte(ptr, n, ch)`,
  `string.contains_bytes(ptr, n, needle)` and `string.trim_bytes(ptr, n)` (returns
  `(offset << 40) | length`). StrataCommander dropped four local helpers (`_eq_cstr`, `_c_len`,
  `_ut_has`, `_ap_trim`) and 1.2 KB of code as a result.
- **Global scalars:** `var counter: i64 = 10` or grouped `var a, b, c: i64` / `var x, y: i64 = 7` (stored in `.rwdata`, `PT_LOAD #2` `R+W`).

> **Cross-module constants work since `v0.9.3`:** `net.POLLIN`, `wayland.KEY_ESC` and `blocks.MODE_SLUG`
> are ordinary expressions (`mod.CONST` in `parse_primary`). Before that they needed a duplicated literal,
> which is why this note used to say otherwise.

---

## 4. Expressions & String Interpolation

- **`if` expression:** `label = if x > 0 { 1 } else { 0 }` (supports `else if` chains and nesting).
- **`when` expression:** multi-branch conditional expression:
  ```strata
  tier = when {
      score >= 90 => 3,
      score >= 70 => 2,
      else => 1
  }
  ```
- **Casts in expressions (`v0.9.33`):** `x as u8`, `x as u32`, `x as i64`, `x as f64` — see
  [Numeric Casts](#numeric-casts-expr-as-t-since-v0933). `as` needs no parentheses and is
  understood by `print`/`fmt` interpolation (`"{v as u8}"`).
- **Slice equality:** `s == "lit"`, `s != "lit"`, `"lit" == s` work directly on `[]u8` slice variables and parameters.
- **Raw slice construction:** `slice_from_raw(ptr, len) -> []u8`.
- **`print(...)` interpolation:** automatically appends `\n` (omit trailing `\n`). `{expr}` interpolates integers, `f64`, `[]u8`, calls, comparisons, and bitwise ops while preserving JSON braces (`{"k":1}`).
- **Zero-heap `fmt(dst, cap, "...{expr}...") -> i64`:** writes formatted bytes into caller buffer `dst` (up to `cap`) and returns bytes written (supports sub-slices).

---

## 5. Statements & Control Flow

- **Conditionals:** `if cond { ... } else if cond2 { ... } else { ... }` (supports parenthesized `(a and b) or c`).
- **Early-exit guard:** `guard cond else { return -1 }`.
- **Loops:**
  - `loop cond { ... }` or bare infinite `loop { ... }`
  - `for i in start..end { ... }` (half-open `[start, end)`)
  - Collection & zero-copy text loops (Core 5a):
    - `for x in list(l) { ... }` (`std.list.List`)
    - `for fx in flist(l) { ... }` (`std.flist.FList`)
    - `for s in strlist(l) { ... }` (`std.strlist.StrList`)
    - `for k, v in dict(d) { ... }` (`std.dict.Dict`, tombstone-safe)
    - `for ln in lines(doc) { ... }` (strips trailing `\r`)
    - `for part in split(s, delim) { ... }`
  - `break` and `continue` (unwind `scope` arenas opened inside the loop, **not** `defer`).
- **Pattern matching (`match`):** **no `=>` and no commas** between arms:
  ```strata
  match cmd {
      case "build" | "b" { print("building") }
      case "test" | "t" { print("testing") }
      else { print("unknown") }
  }
  match res {
      Ok(v) { print("ok={v}") }
      Err(e) { print("err={e}") }
  }
  match opt {
      Some(v) { print("some={v}") }
      None { print("none") }
  }
  ```
- **`match` as an expression (since `v0.9.28`):** the statement form above stays, and a `match`
  block may also stand where a value is expected — `r = match n { ... }` and `return match n { ... }`.
  In expression position every arm body is a single expression `{ <expr> }`:
  ```strata
  r = match n {
      case 0 { 100 }
      case 1 | 2 | 3 { 200 }      # `|` alternatives
      case 10..20 { 300 }         # inclusive range `a..b`
      else { 400 }
  }
  ```
  Supported patterns in expression position: numeric literals (negative too), `|` alternatives,
  `a..b` ranges and `else`. Structural patterns (`Ok`/`Err`/`Some`/`None`, string literals, enum
  variants, `x =>` bindings) are **statement-only** — using them here is a hard error pointing at
  the statement form, never a silent miscompile.
- **Cross-module `pub enum` / `pub struct` (since `v0.9.28`):** a type exported from another module
  is reachable with its module prefix — `kinds.Kind.B` for an enum variant and
  `p = kinds.Point(3, 4)` for a struct constructor; fields then read normally (`p.x`). The prefix is
  documentation only (enums/structs live in one flat namespace), so `Kind.B` bare also still works
  when the enum is in the current module.
- **Cleanup (`defer`):** executes in LIFO order on every exit path from the enclosing function or scope (files, sockets, handles).
- **Scoped arena rewind (`scope a { ... }`):** saves arena cursor `[a + 16]` on entry and resets LIFO on fall-through, nested scopes, early `return`, `break`/`continue`, and `?` (max nesting `< 32`). Under `-g`, freed bytes are poisoned with `0xDD` (0 B overhead in release) and escaping `[]u8` slices emit a compile-time warning.
- **Return:** `return expr`, or bare `return` in void functions.

---

## 6. Functions, Static UFCS & Calling Convention

```strata
pub fn add(a: i64, b: i64) -> i64 {
    return a + b
}

# Single-expression shorthand
fn abs_v(v: i64) -> i64 = if v < 0 { 0 - v } else { v }
```

- **`var` initializer (`E2009`):** a module-level `var` accepts **one** token — an integer literal, a hex literal, an `f64` literal, either with a leading `-`, or the name of a `const`. Anything else (`var t = "abc"`, `var g = foo()`, `var g = 5 + 3`, `var p = Point(1, 2)`) is a hard `E2009`; before `v0.9.2` those silently became `0` (and `5 + 3` became `5`). For anything richer use a plain assignment inside a function (`t = "abc"`) — locals are ordinary values, and `const` names now resolve to their real value instead of `0`.
- **Visibility:** `pub fn` exports a function from a module; unreachable functions and unused global buffers/tables are removed by whole-program BFS tree-shaking.
- **Static UFCS Level A (value-lowering):**
  ```strata
  struct Point {
      x: i64
      y: i64
  }
  fn Point.sum(self: Point) -> i64 = self.x + self.y
  fn Point.move(self: Point, dx: i64, dy: i64) -> Point {
      self.x += dx
      self.y += dy
      return self
  }
p = Point(1, 2)
p.move(3, 4)          # lowers to p = Point.move(p, 3, 4)
s = p.sum()           # or Point.sum(p)
  ```
- **Internal ABI:** args 1..6 in `rdi`, `rsi`, `rdx`, `rcx`, `r8`, `r9`; args 7+ on stack right-to-left. Scalar return in `rax`; fat return (`[]u8`, `Option<T>`, `Result<T, E>`) in `(rax, rdx)`. `f64` values travel as 64-bit IEEE-754 bit-patterns in GPRs for internal calls.
- **Struct as a return value (`v0.9.31`):** a function may return a `struct` — the value is built
  into the caller's slots through a **hidden `sret` argument** (address of field 0, pushed *last*
  so the callee reads it from `[rbp+16]`; every real parameter therefore sits 8 bytes higher):
  ```strata
  struct Vec2 { x: i64  y: i64 }
  fn make(a: i64, b: i64) -> Vec2 { return Vec2(a, b) }
  p = make(3, 4)          # p.x == 3, p.y == 4 — `p` is a real struct variable
  print("{p.x},{p.y}")
  ```
  `return Vec2(...)`, `return <struct var>` and re-assignment (`p = make(10, 20)`) all work, and a
  returned value can be used like any other struct (`p.sum()`, `p.x`, passing it to `@table`).
  Using the call **as a value** (`make().x`, `f(make())`) is a hard `E8025` — assign it to a struct
  variable first; that is what keeps the ABI honest. A struct as a **parameter** is still rejected
  (`struct-by-value parameters are not supported`) — pass the fields instead. Before `v0.9.31` a
  struct-returning function compiled but the value was garbage: `p.x` was `E2003` and using `p` as a
  value segfaulted.

---

## 7. Error Handling & Resource Safety

- **`Result<T, E>` & `Option<T>`:** zero heap, zero `.eh_frame`, `(rax, rdx)` representation.
- **`must_use`:** discarding a `Result<T, E>` return value is a compile-time error.
- **`?` try operator:** propagates `Err`/`None` after running `scope`/`defer` cleanup; works inside `fn` and at **top level** (exits with `Err` code or `1` when `rax == 0`). `?` wraps **function calls only** (`foo()?`, `mod.foo()?`), never bare variables (`m?`), and cannot mix `Option<T>` with `Result<T, E>`.
- **Lazy/explicit helpers:** `unwrap_or(r, fallback)`, `unwrap_err(r)`, `expect(r, "msg")`.
- **`@must_close` (declarative, *not* enforced in `0.9.0`):** the annotation is parsed, accepted and preserved
  for tooling, but **no diagnostic is produced if you leak the handle** — `strata check` reports the file as `OK`.
  There is no `E2002` must-close error (`E2002` is *"undefined function"*). Deterministic cleanup today comes from
  `scope` / `defer` / explicit `free`-style APIs (e.g. `gfx.shutdown()`, `jpeg.free_rgba()`, `arena` scopes).
  Enforcement of `@must_close` is tracked as an open item in [ROADMAP.md](ROADMAP.md).

---

## 8. Contracts, Attributes & Low-Level Descent

> **Unknown annotations are rejected (`v0.9.99`):** an attribute name the compiler does not know
> used to be skipped in silence, so a typo such as `@no_aloc` or `@puure` compiled exactly like the
> real contract (no diagnostic, no effect). `parse_stmt` now emits `E1006 unknown annotation '@…'`
> with the hint listing the supported set. Note that `@no_alloc` / `@no_io` / `@no_syscall` /
> `@must_close` are still **declared-only** (see the table below) — rejecting unknown names does not
> make the known ones enforced.

> **`assert` is call-like (`v0.9.99`):** write `assert(expr)`, not `assert expr`. The parenthesis-free
> form used to be parsed by swallowing the next token, which produced `expected ')', got ','` pointing
> at a comma inside an unrelated call, plus a wrong "unclosed `(`" hint. It now reports
> `E1001 assert requires parentheses: write assert(expr)`.

| Attribute / Construct | Effect |
| --- | --- |
| `@no_alloc` | **Declared only in `0.9.0`** — *not* enforced: an `@no_alloc` fn that allocates a `buf` still compiles |
| `@no_io` | **Declared only in `0.9.0`** — *not* enforced: an `@no_io` fn may call `print` |
| `@no_syscall` | **Declared only in `0.9.0`** — *not* enforced: an `@no_syscall` fn may call `sys.write` |
| `@pure` | **Declared only in `0.9.0`** — *not* enforced (neither the syscall/alloc part nor global writes) |
| `@no_recurse` | **Enforced** — `error: @no_recurse function 'f' participates in or reaches recursion cycle`; feeds `--stack-budget` |
| `@must_close` | **Declared only in `0.9.0`** — *not* enforced, see §7 |
| `@layout(SoA)` / `@layout(AoS)` | Explicit memory layout on `table` declarations (`SoA` is default) |
| `@target(linux)` / `@target(windows)` | OS-conditional compilation (dead branch omitted completely) |
| `@arch(x86_64)` | Gates inline `core1 fn` assembly blocks |

> **Honesty note (`0.9.0`).** Of the effect/ownership attributes, only `@no_recurse` is currently verified by the
> compiler. `@pure`, `@no_alloc`, `@no_io`, `@no_syscall` and `@must_close` are **declarations of intent that the
> compiler accepts and then ignores** (`compiler/src/40_stmt_fn.core` skips unrecognised annotations, so nothing is
> checked transitively). Use them for documentation and for future tooling, never as a safety guarantee; enforce the
> real invariant with an explicit `check`/`assert` in the function body.
| `@mutate` / `@mutate(N)` | Minimum mutation score contract enforced by `strata test` (0 B in prod) |
| `@tag("name")` / `@skip("reason")` | Test filtering metadata (`--tag`, `--exclude-tag`, `--filter`) |
| `extern "<DLL>" fn ...` | Windows Win64 ABI DLL import — a dynamic PE32+ IAT entry (see §8.1) |
| `core1 fn ... clobbers(...) { ... }` | Inline x86-64 assembly + `syscall` inside the same `.core` file |
| `__sys_wx_exec(ptr, size, arg0)` | Atomic Linux `mprotect(RX) → call → mprotect(RW)` execution (returns `-1` off Linux or if unaligned) |
| `__atomic_*` | Hardware lock-free atomics (`std.atomic`) |

### 8.1 `extern "<DLL>" fn ...` (windows-x86_64)

```strata
@target(windows)
extern "KERNEL32.dll" fn GetTickCount64() -> i64

@target(windows)
extern "ws2_32.dll" fn WSAStartup(wVersionRequested: i64, lpWSAData: i64) -> i64

@target(windows)
extern "KERNEL32.dll" fn CompareStringOrdinal(a: i64, al: i64, b: i64, bl: i64, ci: i64) -> i64
```

A declaration emits **no code**. It registers `(DLL, symbol, arity)` in the import table, and a call site is lowered
to the Win64 ABI: parameters 0–3 go to `rcx`/`rdx`/`r8`/`r9`, the rest on the stack above a 32-byte shadow space,
`rsp` 16-byte aligned, and the call itself is `call qword ptr [rip + IAT slot]` — the address is filled by the
Windows loader, so no `LoadLibrary`/`GetProcAddress` and no import library are involved. Any number of DLLs and
symbols is supported; `.rdata` (IDT/ILT/IAT, Hint/Name, DLL names) is laid out per compilation.

Rules: all parameters are scalars (`i64`, one stack slot each), at most 12 of them; a `[]u8` parameter would need
`(ptr, len)` and is currently rejected (`E2004`); `-> f64` is refused (`E9006`) because `xmm0` returns are not
lowered; passing the wrong number of arguments is a compile error, never a silently corrupted stack. Addresses of
buffers can be passed with `buf_name.ptr`. On non-Windows targets the declaration is inert, so wrap it together with
its callers in `@target(windows)`.

---

## 9. Tables & AVX2 SIMD Queries

On `@layout(SoA)` tables, the compiler automatically lowers vectorized queries to 256-bit AVX2 (with scalar fallback via runtime CPUID dispatch):

- `tbl.count(col op rhs)` — `rhs` is a **column** (SIMD kernel; only `>`, `<`, `==`) or an
  **integer constant** (since `v0.9.32`, scalar loop, all six operators `== != < <= > >=` and a
  negative literal). Before `v0.9.32` a constant was misread as a column name and died with
  `E2003 unknown table column '5'`.
- `tbl.sum(col)`
- `tbl.min(col)` / `tbl.max(col)`
- `tbl.avg(col)` — integer mean over **all rows** (`sum / rows`), implemented in `v0.9.32` with a
  scalar loop (the AVX2 hsum + `div` upgrade is a later optimisation, not a semantics change).
  Before `v0.9.32` `avg` was documented here and named in the `E8036` message but had no
  implementation at all (`E2003 unknown table column 'avg'`).
- `tbl.filter(col op rhs).sum(col2)` — fused single-pass pipeline; same `rhs` rule as `count`
  (column → SIMD kernel with `>`, `<`, `==`; integer constant → scalar loop, all six operators).

### Column element widths (`v0.9.25`)

A `table t[N] { ... }` column declared `u8` is stored as **1 byte** per row, `u32` as **4 bytes**,
and every other column type as 8 bytes. Row offsets are packed cumulatively
(`col_off = sum(rows * elem)`), so a 285 KB `i64` table of bytes becomes ~36 KB.

```strata
table T[3] {
    k: u8        # 1 B / row, loaded with `movzx`
    v: u32       # 4 B / row, loaded with `mov eax`
    w: i64       # 8 B / row
}
T.k[i] = 200      # store: `mov [rcx], al`  (`+=` -> `add`, `-=` -> `sub`)
x = T.k[i]        # read:   `movzx rax, byte [rcx]`
```

Rules that come with the narrow widths:

- **Stores truncate.** `T.k[0] = 1000` keeps `1000 & 0xFF` = 232 — a `u8` cell is one byte, exactly
  like a `u8` field anywhere else. There is no silent 8-byte widening.
- **`+=` / `-=` work on `u8`/`u32` cells** (`add [rcx], al` / `sub [rcx], eax`); `*=` is a hard
  **E8036** error — read the cell, compute, assign.
- **AVX2 aggregates need 8-byte columns.** `t.sum(c)`, `t.min(c)`, `t.max(c)`, `t.avg(c)`,
  `t.count(...)` and `filter(...).sum(...)` run the 8-byte SIMD/scalar kernels, so on a `u8`/`u32`
  column they are rejected with **E8036** instead of returning garbage. Widen the column to `i64`
  (or loop manually) if you need aggregates.
- The `table t[N] = [1, 2, 3]` shorthand always creates 8-byte elements (it has no column types).

> **Since v0.9.26** a constant that does not fit the column is reported instead of being
> truncated silently: `T.k[0] = 1000` on a `u8` column prints
> `warning: value 1000 does not fit a `u8` column; the store keeps the low 8 bits` and stores 232.
> It is a warning, not an error — the value is still the low N bits, exactly as before.

### Contract: where a local `buf` lives (`v0.9.26`)

`buf name[N]` inside a function body is **not** a global and **not** an arena — it is storage for
the whole invocation. Where it is placed is a compiler decision; the language guarantees are:

| declaration | storage | cost |
|---|---|---|
| `buf x[N]`, `N <= 4096`, outside a loop, function without TCO | **stack** (`sub rsp`, `rep stosq` zeroes it) | one `sub` per call |
| same, but inside a loop, in a TCO function, or `N > 4096` (up to 262144 B) | **function frame** (`lea rax, [rbp - frame]`) | frame grows by `N`; **0 syscalls** |
| global `buf` / `table` | `.bss` (a `PT_LOAD` segment with `memsz`) | 0 syscalls at run time |
| Windows / ARM64 / RISC-V targets | unchanged (`mmap` at the declaration) | 1 syscall per call |

What that means in practice:

- **`buf` contents are private to the call.** Recursion is safe: every invocation sees its own
  copy, and a buffer read *after* a recursive call still holds that invocation's data.
  (Before `v0.9.26` the large / in-loop cases shared one slot, so `fn chk(n) { buf t[8192];
  ...; k = chk(n-1); if t[0] != n { return -1 } }` returned `-1`.)
- **A `buf` declared inside a loop is allocated once per call**, not once per iteration —
  `loop i < 2000 { buf t[64]; ... }` does not leak (799 920 KB → 4 KB of resident memory).
- **Both are zero-filled** at the declaration point, like a fresh `mmap`.
- **`buf` above 262144 B inside a function is rejected (E8037)** — a frame that large cannot be
  trusted on a normal stack. Use a global `buf` or a `table` for the big ones. Since `v0.9.30` the
  error goes through the regular diagnostic path, so it carries `file:line:col`, the code `E8037`,
  a caret on the **buffer name** and a hint — and in machine mode it lands in the JSON `error` field
  instead of being printed as loose text (before: `error: local buffer of 300000 B ...` with no
  location, no code, and `{"code":"E1000","error":"compile error"}` in `--json`).
- `--stack-budget` counts the frame bytes (`fns.frame_bytes`), so a deep call chain with big
  local buffers shows up there.
- Local `buf` is still **not** visible at top level (`E2003`); top-level `buf` is a global.

---

## 10. Built-In Testing & Mocking

Strictly Core 4 only — type-checked in all builds, lowered only under `--test`, **0 bytes** in production binaries:

- `test "description" { ... }`
- `gui_test "description" { ... }` (executed with `--tag gui`)
- `benchmark "description" { ... }` (run by `strata bench <file>` / `stratac --bench`, reports
  `BENCH <name>: <ns> ns (<iters> iters)`; never emitted into a production binary)
- `benchmark "description" { ... }` (run by `strata bench <file>` / `stratac --bench`, reports
  `BENCH <name>: <ns> ns (<iters> iters)`; never emitted into a production binary)
- `benchmark "description" { ... }` (run by `strata bench <file>` / `stratac --bench`, reports
  `BENCH <name>: <ns> ns (<iters> iters)`; never emitted into a production binary)
- `assert(cond)`
- `with mock orig_fn = fake_fn { ... }` (static compile-time DI override scoped to block)
- `@tag("std")` / `@skip("reason")` / `@mutate(100)`

---

## 11. Modules & Imports

```strata
import std.net
import std.arena
import mylib               # resolved relative to file dir, exe dir, -I, or --dep name=dir
```

- Accessed via module alias: `arena.new(...)`, `net.tcp_listen(...)`, `mod.table`, `mod.gvar`.
- Diamond imports are deduplicated by FNV-1a path hash; `mod_id` prevents flat-namespace collisions.
- Whole-program BFS tree-shaking removes unused functions and arenas (0 B / 0 `mmap`).

---

## 12. Built-In Functions

| Built-in | Purpose |
| --- | --- |
| `print(x)` / `print("...{expr}...")` | Writes value/interpolated text + `\n` to stdout |
| `fmt(dst, cap, "...{expr}...") -> i64` | Zero-heap formatted write into buffer |
| `exit(code)` | Terminates process (`exit_group` on Linux, `ExitProcess` on Windows) |
| `file_open(path, mode) -> i64` | Modes: `"r"`, `"w"`, `"a"`, `"wx"` (`0o755`); returns fd `< 0` on error. On `windows-x86_64`: `CreateFileA` (`OPEN_EXISTING`/`CREATE_ALWAYS`/`OPEN_ALWAYS`) |
| `file_read(fd, buf, max) -> i64` | Reads up to `max` bytes into `buf` (Windows: `ReadFile`) |
| `file_write(fd, str)` / `file_write_buf(fd, buf, n)` | Writes slice or buffer bytes (Windows: `WriteFile`); statement position only for `file_write` |
| `file_close(fd)` | Closes descriptor (Windows: `CloseHandle`, returns `0`/`-1`) |
| `slice_from_raw(ptr, len) -> []u8` | Builds non-owning fat slice view |
| `buf.ptr` | Raw `i64` base address of a `buf` |
| `unwrap_or(r, fb)` / `unwrap_err(r)` / `expect(r, msg)` | `Result`/`Option` extraction helpers |
| `assert(cond)` | Assertion inside `test` / `gui_test` |

---

## 13. Static Compiler Limits (`compiler/src/00_state.core`)

| Resource | Limit |
| --- | --- |
| Source buffer (`src`) | 1 MiB (`1,048,576` B; legacy `bin/stratac` seed: 512 KiB) |
| Emitted machine code (`code`) | 1 MiB (`1,048,576` B) |
| `.rodata` buffer | 128 KiB (`131,072` B) |
| `.rwdata` buffer | 16 KiB (`16,384` B) |
| Output binary buffer (`elf`) | 2 MiB (`2,097,152` B) |
| Tokens (`tok`) | 131,072 |
| Local variables (`vars`) / global scalars (`gvars`) | 2,048 / 1,024 |
| Functions (`fns`) / call relocs | 1,024 / 16,384 |
| Structs / fields / struct vars | 256 / 1,024 / 1,024 |
| Tables / columns / buffers | 256 / 1,024 / 256 |
| Constants / `.rodata` arrays / enums | 512 / 64 / 512 |
| Nominal handle types (`ntypes`) | 128 |
| Modules (`mods`) / file imports | 256 / 256 |
| `defer` stack / `scope` nesting | 512 / 32 |
| `match` ends / multi-pattern hits | 128 / 64 |
| REPL functions / REPL variables | 64 / 511 |
| ARM64 experimental functions / locals | 64 / 32 |
| `--icon` `.ico` file / image entries | 512 KiB / 1–32 images |
| `--dep` / `-I` include entries | 32 in `stratac` (`64` in `strata_cli` / `strata.toml`) |

---

## 14. Not Yet Supported

Do **not** expect or generate:
- `generics` (user-defined generic functions/structs)
- struct-by-value **parameters** (`fn f(v: Vec2)` — fields only; returns *are* supported since `v0.9.31`)
- full `tuples` (only 2-element `(i64, i64)` exists)
- `closures` / lambdas / function pointers as first-class values
- `async` / `await`
- Garbage collection or implicit `malloc`
- cast targets other than `i64` / `u8` / `u32` / `f64` (no `i8`, `i16`, `u16`, `u64`, no pointer/
  `[]u8` casts — use `slice_from_raw(p, n)`), `E8026`
- `scope arena(N) as a { ... }` or `with arena { ... }` (use explicit `a = arena.new(N)`, `scope a { ... }`, `arena.destroy(a)`)
- Variable try syntax (`m?`) or mixing `Option<T>` and `Result<T, E>` in one function
- `let` / local `const` bindings inside a function body (`let x: i64 = 1` is `E1001`; use
  `x = 1` for a frame slot or `var x: i64 = 1` for an explicit declaration)
- exceptions (`try`/`catch`), `class ... extends ...` inheritance and runtime `eval()`: rejected
  as non-goals — the parser stops with `E1001`/`E2002`, and `strata core-level` reports `E6900`
- `let` / local `const` bindings inside a function body (`let x: i64 = 1` is `E1001`; use
  `x = 1` for a frame slot or `var x: i64 = 1` for an explicit declaration)
- exceptions (`try`/`catch`), `class ... extends ...` inheritance and runtime `eval()`: rejected
  as non-goals — the parser stops with `E1001`/`E2002`, and `strata core-level` reports `E6900`
- `let` / local `const` bindings inside a function body (`let x: i64 = 1` is `E1001`; use
  `x = 1` for a frame slot or `var x: i64 = 1` for an explicit declaration)
- exceptions (`try`/`catch`), `class ... extends ...` inheritance and runtime `eval()`: rejected
  as non-goals — the parser stops with `E1001`/`E2002`, and `strata core-level` reports `E6900`

---

## 15. `stratac` & `strata` CLI Flags Quick Reference

**`stratac` direct flags (before `<input.core> [output_bin]`):**
`--check`, `--test`, `--bench`, `--xray`, `--ir`, `--layer <L>`, `-g`, `--windows`, `--arm64`, `--android`, `--rv32`, `--target linux-x86_64|windows-x86_64|linux-arm64|android-arm64|esp32-c3`, `--icon <file.ico>` / `--icon=<file.ico>`, `--json`, `--protect`, `--emit-seccomp`, `--stack-budget <N|Nk|Nm>` / `--stack-budget=<N|Nk|Nm>` (obie formy działają od `v0.9.27`; forma z `=` była wcześniej cicho ignorowana), `--vulkan` / `--link-dl`, `--coverage`, `--cov-out <p>`, `--tag <T>`, `--exclude-tag <T>`, `--filter <S>`, `--warn-unused`, `-I <dir>`, `--dep name=dir`, `--log-path=`, `--log-level=`, `--log-cmd=`, `--log-size=`, `--log-format=`.

> **Machine mode (`--json`) contract (`v0.9.30`):** with `--json` (and `--ir`, which implies it) the
> compiler writes **only JSON on stdout and nothing on stderr** — every diagnostic, warning and hint
> travels inside the JSON. Three paths used to bypass this (`narrow_store_warn`, `emit_frame_buf`,
> `_an_warn_global_write`); `scripts/test.sh` group `[35/36]` now asserts an empty stderr for all of
> them, so a new loose `file_write(2, ...)` in a warning path fails the build instead of quietly
> polluting a harness. Known remaining exceptions (hard aborts that still print text and `exit(2)`
> without JSON): target rejects `linux-arm64`/`esp32-c3` and the compiler-limit abort
> (`table ... is full`) — tracked, not forgotten.

Structured diagnostics (`compiler/src/31_diag.core`): error codes `E1001` (syntax / unclosed delimiters), `E2001`–`E2006` (symbols, arity, types, imports), and `E2008` (scope nesting), with Levenshtein `"did you mean"` hints and JSON output (`code`, `file`, `line`, `col`, `error`, `snippet`, `hint`). See [TOOLS_REFERENCE.md](TOOLS_REFERENCE.md).

**`strata` subcommands (34 commands incl. `core-level`, `fuzz` and the `project` alias):**
`check`, `verify`, `build`, `run`, `test`, `mutate`, `bench`, `xray`, `ir`, `doc`, `debug`, `new`, `clean`, `fetch`, `sync`, `update`, `add`, `remove`, `list`, `tree`, `cache`, `search`, `pkg`, `features`, `sign`, `verify-sig`, `inspect`, `exec`, `repl`, `log`, `dev`, `core-level`, `fuzz`, `project`.
- **Writing through a `[]u8` parameter (since `v0.9.9`):** `d[i] = val` inside a function works when `d` is a
  `[]u8` parameter or local — the store goes through the slice pointer with a runtime bound taken from `len`
  (`-g` turns the bound into a `PANIC: index out of bounds`; without `-g` it is unchecked, like `buf[i]`).
  The compiler does **not** know whether the memory is writable: passing a string literal or a `const [..]`
  array to a function that writes gives a store into read-only `.rodata` (segfault, same class as C's cast
  away `const`). Pass a `buf`.
- **`buf` names are scoped per function (since `v0.9.9`):** two functions may each declare `buf tmp[8]` and
  `buf tmp[64]`; each gets its own slot and size. Before, the first declaration in the file won and the second
  function silently wrote into the first one's frame slot.
- **Slice assignment copies pointer *and* length (since `v0.9.27`):** `q = p` where `p` is a slice
  variable (`[]u8` from `os.argv(i)`, a `buf[a..b]` sub-slice, a literal) gives `q` the same
  pointer and length — `q.len == p.len` and `q[i]` reads the same byte. Before `v0.9.27` only the
  pointer was stored, so `q.len` read an uninitialised slot and returned `0`
  (`p = os.argv(0)` → 22 chars → `q = p` → `q.len` = 0). Sub-slices were always fine.
- **`var a: [N]i64` — fixed-size scalar array (since `v0.9.11`):** `var a: [64]i64` gives N
  eight-byte elements; `a[i]` reads 64 bits, `a[i] = v` writes 64 bits, `a.len` is N, and the
  bounds check (`-g`) is against N, not against bytes. Storage is one `mmap` per array, like a
  `buf`, so there is no hidden allocator and no growth. `var b: [N]u8` is `E1005` — byte storage
  is `buf b[N]`. Before `v0.9.11` the declaration parsed as an ordinary scalar and only the
  first `a[i] = v` failed, with `E2003 unknown buffer`.

## 16. Core 8 — Blocks, `@rate` & `|>` Pipelines

- **`block` & `@rate(in:, out:)`:** a `block` is a compiled `fn` with a mandatory `@rate(in: <R>, out: <R>)` annotation (`R1`, `R10`, `R100`, `R1K`, `R10K`, `R100K`, `R1M`; missing or invalid rate is `E8024`) returning `Outcome[T]` (`Ok(v)`, `Buffered(d)`, `Dropped(e)`).
- **Pipeline operator `|>`:** `a |> f` calls `f(a)` and propagates non-`Ok` tags automatically with zero runtime queue or allocation; `a |> f(b, c)` binds the piped value to parameter 1. Producer/consumer rate mismatches are rejected statically with `E8020`; invalid targets are `E8021`; passing a `[]u8` slice to a scalar pipeline is `E8025`.
- **Standard block library:** `import std.blocks` provides 117 `@rate`-checked blocks. Full reference in [CORE8.md](CORE8.md) and [BLOCKS_REFERENCE.md](BLOCKS_REFERENCE.md).
