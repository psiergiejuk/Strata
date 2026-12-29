# Core 8 — Superblocks

Status: **phases 1-3 shipped in `v0.9.0` (`main`)** (`block`, `@rate`, `|>`, Outcome
tri-state, E8020/E8021/E8024/E8025; 117 blocks in `std/blocks.core`, 14 pipelines in `examples/level8/`). Phases 4-6 (`Ctx` threading, `app`, `policy`) are design only — see §10.

Two runnable companions:

```
./build/strata run examples/level8/doc_pipeline.core      # Core 5 syntax, hand-written tags
level8 batches=2 rendered=2 buffered=6 dropped=0 rejected=1 wire=0 fixed=1 pool=1 class=R100

./build/strata run examples/level8/doc_pipeline_c8.core   # Core 8 syntax: block/@rate/|>/match
level8c8 batches=2 rendered=2 buffered=6 dropped=1 limited=1 calls=9
```

Levels 9 (Business) and 10 (Enterprise) are commercial layers on top of Core 8 and are only
**reserved** here (§11) — no implementation, no syntax.

---

## 1. What a superblock is

A superblock is a **named unit of work with four declared faces**:

```
                  ┌──────────────────────────── superblock ────────────────────────────┐
  in: T  ──────►  │  fn(ctx: Ctx, in: T) -> Outcome<Out>                                │  ──────►  Out
                  │    · reads  ctx.arena        (request memory, never owned)          │           or  Buffered
                  │    · reads  own state        (block arena, survives requests)       │           or  Dropped(e)
                  │    · writes Out              (or Buffered / Dropped, see §4)        │
                  └────────────────────────────────────────────────────────────────────┘
                       @rate(in: R?, out: R?)          declared, checked at compile time
                       policy: ...                     from strata.toml (§8)
```

Four faces, all statically visible at the call site:

1. **Context** — where memory and correlation data come from (`Ctx`).
2. **Value** — one input, one output, both explicit in the signature.
3. **Outcome** — the output is `Outcome<Out>`, i.e. it can say "not yet" without failing.
4. **Rate** — the class of its input and output, as an order on 5 magnitudes.

Everything else a superblock may do internally (allocation, syscalls, threads, GPU) is either
declared as an attribute and checked, or it is invisible — but it cannot *change* the four faces
above.

A superblock is **not** a framework object: there is no scheduler, no queue, no registration
table, no vtable, no heap-allocated block instance. `a |> f |> g` is nested calls (§3).

---

## 2. The five declarations

### 2.1 `Ctx` — request context, not a god object

```strata
struct Ctx {
    arena:       Arena      // request-scoped bump arena; caller owns it, blocks never free it
    trace_id:    i64        // correlation id, propagated implicitly by |>
    deadline_ns: i64        // 0 = no deadline; only reducers/boundaries may read it
}
```

Rules enforced by the compiler:

* **E8022** *(design — **not implemented**; the table in §14 marks it `phase 4`, the compiler does
  not check it yet)* — a block may not `destroy`/`reset` `ctx.arena`, nor store a pointer derived
  from it into persistent state. Write code as if it were enforced, but do not expect a diagnostic.
* A block **may** allocate from `ctx.arena`; the allocation dies when the caller's scope ends.
  Therefore anything that must outlive the request (batches, caches, counters) lives in the
  block's **own** arena, created in `init` and released in `deinit` (§6). This is the single most
  important rule in Core 8: `ctx.arena` is *scratch*, block state is *owned*.
* `Ctx` is passed by handle. It is not growable: extending it is a breaking change of the core
  version, not a knob.

### 2.2 `Outcome<T>` — Ok / Buffered / Dropped

```strata
enum Outcome<T> {
    Ok(T)
    Buffered(i64)      // accepted, not complete; carries a queue depth / progress count
    Dropped(i64)       // refused on purpose; carries a reason code (400, 413, 429, 507, ...)
}
```

`Result<T, E>` is **not** used, and it is not a stylistic choice:

* `?` on `Result` treats *any* non-`Ok` as failure and propagates it out of the pipeline. Under
  backpressure that turns "slow down" into "abort the request" — the exact opposite of intent.
* `Buffered` and `Dropped` are not errors: they are successful decisions. They must be
  *answerable* at the boundary (HTTP 202 / 429), not unwound.
* Only `Dropped` is an error path for the caller, and even then the pipeline is still healthy.

`?` in Core 8 is defined on `Outcome`: it short-circuits **only** `Dropped`, and returns
`Buffered` unchanged. That is one rule, and it is why a batcher can sit in the middle of a
pipeline (`|>` in §3) without the pipeline knowing.

### 2.3 `@rate` — a declared class, and it is checked

Five magnitudes, total order:

| class | order | meaning (default policy)               |
|-------|-------|----------------------------------------|
| `R1`    | 0   | ≤ 1 op/s                               |
| `R10`   | 1   | ≤ 10 op/s                              |
| `R100`  | 2   | ≤ 100 op/s                             |
| `R1K`   | 3   | ≤ 1 000 op/s                           |
| `R10K`  | 4   | ≤ 10 000 op/s                          |

Rules:

* `@rate` is **mandatory** on every block, including stateless ones. A stateless helper that
  imposes no rate writes `@rate(in: R, out: R)` — it inherits its caller's class.
* The check is a single comparison on integers: `producer.out <= consumer.in`. That is the whole
  of **E8020**. It is provable statically because the pipeline is a chain of calls, not a runtime
  graph.
* `@rate` is *not* a promise about wall-clock timing; it is a promise about the shape of the
  pipeline. If it were not enforced, it would be a comment. **If Core 8 cannot enforce it, it
  must not add it** — a decorator that is parsed and ignored is how `@no_alloc` and `@must_close`
  are today (parsed, ignored, `strata check` says OK), and that is a bug to fix, not to copy.
* Where a rate is only known at runtime (a worker pool, an external feed), the block is a
  **boundary**: it declares the class of its slowest input and gets a runtime guard (§5.4).

### 2.4 `app` — lifecycle, ordered and LIFO

```strata
app doc_pipeline {
    ctx:   Ctx
    block validate_doc @rate(in: R100, out: R100)
    block batcher      @rate(in: R100, out: R1)   state: DocBatcher
    block render_pdf   @rate(in: R1)              rate_limited: true   // sink
}
```

* `init` runs in **declaration order**; `deinit` runs in **reverse** order. Failure in any `init`
  aborts startup with a code and unwinds only what already started (the example returns `201`
  when the batcher's arena cannot be created).
* Wiring in `app` is checked at compile time against `@rate`; there is no runtime registry.
* `app` does not own the process: `main` still exists and decides when to start/stop. There are no
  global constructors (`@no_ctor` by construction).

### 2.5 `policy` — configuration, in `strata.toml`

```toml
[app.doc_pipeline]
max_batch = 4           # batcher capacity
rate      = "R1"        # render_pdf boundary class
on_overflow = "drop"    # drop | buffered | 429
```

`policy` is **not** a language construct. It is a build-time configuration table that `stratac`
resolves into constants (G6: no hidden allocation, no reflection), validated against the declared
blocks. Declaring policy inline in `.core` is the thing to avoid: it makes the library
non-reusable and it hides a constant in a description.

---

## 3. How it is used

Everything in this section compiles and runs on branch `core8-superblocks` — the snippets are
transcribed from `examples/level8/doc_pipeline_c8.core` and `tests/core8/test_superblocks.core`.

### 3.1 Declaration

```strata
var pending: i64                      // block state lives in module state, owned by the block
var cap: i64

@rate(in: R100, out: R100)            // mandatory: without it the declaration is E8024
block validate_doc(doc: i64) -> Outcome[i64] {
    if doc < 0 { return Dropped(400) }
    if doc > 4096 { return Dropped(413) }
    return Ok(doc)
}

@rate(in: R100, out: R1)              // reducer: 100 inputs collapse into 1 output
block batcher(doc: i64) -> Outcome[i64] {
    pending = pending + 1
    if pending < cap { return Buffered(pending) }   // accepted, batch not full yet
    n = pending
    pending = 0
    return Ok(n)
}

@rate(in: R1, out: R1)                // boundary block: only here may a clock/syscall be read
block render(batch: i64) -> Outcome[i64] {
    if batch > 64 { return Dropped(429) }
    return Ok(batch)
}
```

Declaration rules:

| element | rule |
|---|---|
| header | `block <name>(<param>: i64, ...) -> Outcome[i64]` — parameter 1 is the piped value, the rest are explicit (§3.4) |
| `@rate(in:, out:)` | mandatory on `block`; class in `R1 R10 R100 R1K R10K`, otherwise **E8024** |
| body | an ordinary `fn` — no executor, no `async`, no callback, no context object |
| return | `Ok(v)` (tag 0) · `Buffered(d)` (tag 1) · `Dropped(code)` (tag 2) — the `(rax, rdx)` pair |
| state | module `var`/`table`; **never** in request memory (§6). Written by hand today, gets `state:` in phase 5 |
| `block` as a word | a keyword only in declaration position — `block = 3` still works as a name |

### 3.2 Use

```strata
// 1. the chain: each step is a plain call plus a tag test
r = size |> validate_doc |> batcher |> render

// 2. the boundary decides what 202 and 429 mean
match r {
    Ok(n) { batches = batches + 1 }
    Buffered(d) { held = held + 1 }
    Dropped(e) { refused = refused + 1 }
}

// 3. a block is not privileged: it is a function, callable directly
r2 = render(4)
```

Measured (`demo.core`: 9 requests, `cap = 4`, one 5000 B request):

```
docs=8 batches=2 held=6 refused=1
```

- 8 valid documents -> 2 batches of 4 -> 2x `Ok`, 6x `Buffered` (the chain stopped at the batcher,
  `render` was never called),
- 1 document > 4096 -> `Dropped(413)` already at validation, it never reached the batcher.

That is the whole semantics: **`|>` has no runtime of its own**, which is why E8020 can be proven
statically and why a pipeline reads like nested calls.

#### 3.2.1 What counts as a tag (and what does not)

`|>` tests `rdx` only where the compiler can prove the left side produced a tag. Everything else
is a bare value: the chain still computes, but nothing short-circuits.

| left side of `|>` | tag test | wire class for E8020 |
|---|---|---|
| `block` call (`@rate`) | yes | the block's declared `out:` |
| plain fn whose declared return type is `Outcome` / `Result` / `Option` | yes | none — no class is declared |
| `Ok(x)` `Some(x)` `Buffered(d)` `Dropped(e)` `Err(e)` `None` | yes | none |
| arithmetic (`a / b`, `a + b`), shifts, comparisons | no — `idiv`/`imul` use `rdx` as scratch | none |
| bitwise `a | b` | no | none |
| plain fn returning `i64` (or any untagged type) | no | none |
| a **local variable** assigned from a tagged expression (`t = parse(x)?`) | yes — the variable gets its own stack slot for the tag | the stored `out:` class |
| a `table` row / global `var` holding a value | no — tables and globals have no tag slot | none |

Three consequences that are easy to get wrong:

1. **A plain fn in the middle of a chain drops the tag but keeps the wire class.** `a |> wide |>
   mid |> narrow` still has to satisfy `wide.out <= narrow.in` — E8020 looks through `mid`. This
   is why the class is tracked separately from the tag (`g_pipe_cls` vs `g_last_tagged` in the
   compiler) and why the two cannot share one "is this an Outcome" flag.
2. **The tag belongs to the value, not to the last call.** Since `v0.9.2` every local variable
   that receives a tagged expression stores the tag in its own frame slot, so `a = ok(); b = bad();
   match a` sees `Ok` and `match b` sees `Dropped` (before, both read whatever `rdx` held after the
   second call — a silent wrong arm). The same slot carries the `@rate` class, so `t = fast(v)?`
   followed by `t |> slow` is still `E8020`; previously an ordinary assignment switched the whole
   Core 8 check off. A variable that never held a tagged value is matched as tag `0` (`Ok`),
   never as stack garbage.
3. **`match` over a plain `i64`-returning call is meaningless.** `rdx` is whatever the callee left
   in it, so `match f(x) { Ok(v) { ... } ... }` with `fn f(...) -> i64` takes a garbage arm. If a
   function has a tri-state result, declare it `-> Outcome[i64]` (or `-> Result[...]`) and the tag
   is honest; otherwise do not `match` on it.


### 3.3 A real pipeline: popup -> read -> parse -> filter -> save

`examples/level8/csv_pipeline.core` (real file I/O, runs on Linux) is the shape applications
actually need — five stages, two boundaries, one reducer:

| # | block | `@rate` | why that class |
|---|---|---|---|
| 1 | `file_select` | `R1 -> R1` | a human picks at most once a second (**boundary**: async dialog) |
| 2 | `read_file` | `R1 -> R10` | one pick yields many lines downstream |
| 3 | `parse_csv` | `R10 -> R10` | row-wise, imposes nothing |
| 4 | `filter_rows` | `R10 -> R1` | **reducer**: 10 000 rows collapse into one file |
| 5 | `save_file` | `R1 -> R1` | one write per second (**boundary**: disk) |

The two mistakes this ladder catches, both with E8020 pointing at the offending `|>`:

```
filter_rows declared out: R10   ->  error at `|> save_file`    (the reducer class is missing)
read_file   declared out: R100  ->  error at `|> parse_csv`    (R100 > R10)
```

And the tri-state carries three different meanings, none of them an exception:

```strata
r = job |> file_select |> read_file |> parse_csv |> filter_rows |> save_file
match r {
    Ok(n) { saved = n }                 // n rows written
    Buffered(d) { /* dialog still open: nothing ran, resume at stage 2 */ }
    Dropped(e) { /* 499 cancelled, 404 missing, 422 malformed, 204 nothing matched, 507 unwritable */ }
}
```

`Buffered` from an async dialog is why `Result` would be wrong: the pipeline is not failing, it is
*not finished*. The caller resumes at `read_file` when the user answers — the same five blocks, no
state machine. Measured: `csv8 popup=1 resumed=1 saved=2 cancelled=499 verify=1` (checks the saved
bytes against the expected CSV).

### 3.4 More than one input

A block may declare as many parameters as it needs; `|>` binds the piped value to **parameter 1**
and the caller spells out the rest:

```strata
@rate(in: R10, out: R1)
block filter_rows(job: i64, min_amt: i64, max_amt: i64) -> Outcome[i64] { … }

r = job |> parse_csv |> filter_rows(lo, hi) |> save_file     // == filter_rows(job, lo, hi)
```

Only parameter 1 is a *stream*; the extra arguments are **values**, so they carry no `@rate` and
E8020 stays a per-edge comparison (`producer.out <= block.in`). Arity is checked like any call
(E2004), including the piped value: `1 |> g` where `g(v, k)` takes two is `expects 2 arguments, got 1`.

That is the whole multi-input story *as long as no queue is needed*. The four shapes, and what each
one costs:

| shape | example | needs a runtime? |
|---|---|---|
| value inputs (implemented) | `a \|> f(x, y)` | no — args are pushed on the stack like any call |
| context input (phase 4) | `block f(ctx: Ctx, in: T)`, `a \|> f` -> `f(ctx, a)` | no — `ctx` is one more argument |
| lockstep pairing | `a \|> zip(b)`, both values exist at that point | no — it is a 2-input block, evaluated eagerly |
| asynchronous merge of `k` streams | `a \|> collect` with `Buffered(depth)` | **yes, but it is a boundary block**, not a language feature |
| multiple outputs | — | not provided: write into state and return a count/handle (as the examples do) |

The last two rows are where `Outcome` earns its keep: a collector block owns a ring of pending
inputs, answers `Buffered(depth)` while it waits for more, and `Ok(n)` when the batch is complete —
exactly `batcher` in `examples/level8/doc_pipeline_c8.core`, declared `@rate(in: R100, out: R1)` and
checked by the n-aware fan-in rule (§5.2). `merge` is therefore a *declaration* problem, not a
scheduler: the compiler proves the rate, the block owns the queue, the boundary answers 202.

### 3.5 A DAG, not a chain: `A -> B -> {C, D} -> E`

```
A --> B --+--> C --+
          |        +--> E
          +--> D --+
```

`|>` is a chain, so the diamond is written as **one `match` per fork plus a two-input join** —
`examples/level8/diamond.core` (runs, asserts every branch):

```strata
r_b = req |> A |> B                       // B runs ONCE; its Ok value feeds both branches
match r_b {
    Ok(rows) {
        match rows |> C {                 // left branch first: branch order is the policy
            Ok(cv) {
                match rows |> D {
                    Ok(dv)      { return cv |> E(dv) }   // E is `block E(count, sum)`
                    Buffered(d) { return Buffered(d) }
                    Dropped(e)  { return Dropped(e) }
                }
            }
            Buffered(d) { return Buffered(d) }            // C is not ready -> D never starts
            Dropped(e)  { return Dropped(e) }
        }
    }
    Buffered(d) { return Buffered(d) }
    Dropped(e)  { return Dropped(e) }
}
```

Three things this makes explicit that a "graph language" would hide:

1. **Fan-out is free, fan-in is not.** `B` is called once and its value feeds `C` and `D`; the join
   is a block with two parameters (§3.4). No queue is created anywhere.
2. **The fork needs a policy.** `C` before `D` means a non-`Ok` from `C` wins and `D` never runs —
   measured: 4 diamonds, `c_runs=4`, `d_runs=3`. The other order, or "run both and combine", are
   different programs, not different syntax.
3. **The join's rate is the fan-in rule.** `C` and `D` are `out: R1`, so `E` must declare
   `in: merge_class(R1, 2) = R10` (§5.2). Declaring `in: R1` is the mistake the rule exists to catch.

If `C` and `D` do not need to be independent, **fuse them** (`block CD`) and the diamond becomes a
chain again: `req |> A |> B |> CD |> E1`. Same results on the same inputs, one third of the code —
worth trying before reaching for a graph.

**Known gap (verified).** E8020 compares the class of the *immediately preceding call* on the pipe
edge. Once a value is stored in a variable (`cv = … |>`), its class is forgotten, so the join edge
`cv |> E(dv)` is **not** checked: declaring `E` as `in: R1` instead of `R10` builds cleanly today,
while the same mistake spelled as a chain (`rows |> B |> E(dv)`, B is `R100`) is caught. Closing it
needs either flow-sensitive classes on variables or a call-graph pass (§10.1) — not a bigger table.

### 3.6 The same graph as **data** („coś jak JSON")

If the shape should be loadable rather than written in source, `examples/level8/flow_graph.core`
encodes the §3.5 diamond in three tables and runs it with one generic driver:

```
table g_block[8]  v   // node i runs block id g_block[i]
table g_a[8]      v   // input 1 of node i comes from node g_a[i]  (g_n = the graph's request)
table g_b[8]      v   // input 2, or -1
table g_in[8]     v   // declared input class  (0=R1 1=R10 2=R100 3=R10K)
table g_out[8]    v   // declared output class
```

```strata
g_a.v[0] = 5      // A <- request
g_a.v[1] = 0      // B <- A
g_a.v[2] = 1      // C <- B
g_a.v[3] = 1      // D <- B     <- the same slot twice: this is the fork
g_a.v[4] = 2      // E <- C
g_b.v[4] = 3      // E <- D     <- second input: this is the join
```

`run_graph` then walks the nodes in topological order, reads its two inputs from slots, dispatches
on the block id and writes the result back into slot `i`:

```strata
fn dispatch(bid: i64, x: i64, y: i64) -> Outcome[i64] {
    if bid == 0 { return x |> A }
    if bid == 1 { return x |> B }
    …
    if bid == 4 { return x |> E(y) }
    return Dropped(501)
}
```

Measured — the same numbers as the hand-written diamond, from data only, plus a chain through the
same driver:

```
graph ok=7 d1=422 buf=1 big=16 c_runs=4 d_runs=3 chain=3 nodes=3 rej=902
```

What the data encoding buys: **one driver for any DAG**, fork and join for free (a repeated index
and a second column), and the graph can be generated, diffed or loaded at run time. What it costs,
concretely:

1. **Every E8020 check disappears.** Each edge now carries an `i64`, and §3.5's "known gap" applies
   to *all* edges, not just the join. Verified: declaring `E` as `in: R1` instead of `R10` in
   `flow_graph.core` still passes `strata check` (and runs, because the class table is hand-copied),
   while the identical mistake in chain form is rejected on the spot:

   ```
   badchain2.core:5:42: error: '|>' rate mismatch: producer class is faster than the block's
     declared input class [E8020]
   ```

2. **The rate rule has to be re-implemented at run time.** `cls_ok(i)` rebuilds it from the two
   class columns (`need = max(producer classes)`, `+ceil(log10 k)` for `k` inputs, then
   `in >= need`), and answers `902` instead of failing the build. It is a weaker check: it runs only
   on the paths that are actually executed, and it trusts two numbers that were copied by hand from
   the `@rate` annotations. Change a `@rate` and forget the table and the graph silently accepts a
   class mismatch.

3. **Nothing is fused.** `dispatch` on a runtime id is opaque, so Core 7 fusion can never fire and
   per-edge inlining is gone. The chain is now a table walk.

So the honest split is by **who owns the class information**:

| the graph is… | write it as | rate checking |
|---|---|---|
| known at build time, classes matter | syntax: `|>`, `match`, two-input join | E8020, per edge, at compile time |
| loaded/generated (plugins, workflows from a file) | data: index columns + driver | `cls_ok` at run time — after the class table is *derived*, not typed |

The second row only becomes safe once the compiler can derive a block's class from its declared
id — the same call-graph pass that closes the §3.5 gap (§10.1). With it, `strata check graph.json`
could validate a loaded DAG statically; without it, "JSON workflows" means "unchecked workflows".

A note on the other reading of "something like JSON" — a *nested literal in source* rather than
tables, e.g. `A |> B |> fork { c: C, d: D } |> E`. That is sugar with a fixed lowering: `fork`
expands to exactly the `match` tree in §3.5 and `join` to the two-input block, so it adds no
semantics and no runtime — only parser surface. It is not implemented; the examples in §3.5 remain
what the compiler accepts today.

### 3.7 What phases 4-5 add

Today `|>` passes **one** argument, so `Ctx` does not travel in the signature — the examples keep
context in module state. The target shape (phase 4):

```strata
@rate(in: R100, out: R1) state: DocBatcher
block batcher(ctx: Ctx, in: Document) -> Outcome<i64> { … }   // ctx wstrzykiwany przez |>
```

and then `a |> batcher` means `batcher(ctx, a)`. Phase 5 adds `app { … }` (init in declaration
order, deinit LIFO) and `policy` from `strata.toml` (§8). Nothing in §3.1-3.2 changes: `block`,
`@rate`, `|>`, `match` and the tri-state stay as they are.

---

## 4. What the reference pipeline actually demonstrates

`examples/level8/doc_pipeline.core` (287 lines, Core 5 syntax, hand-written tags) and
`examples/level8/doc_pipeline_c8.core` (Core 8 syntax: `block`, `@rate`, `|>`, `match`) and `examples/level8/csv_pipeline.core` (popup -> read -> parse -> filter -> save, real file I/O)
execute the same pipeline. The Core 5 one makes the encoding visible; the Core 8 one is what a
user writes. Both assert every row below and exit non-zero on a mismatch:

| Core 8 concept | how it appears in the example | asserted result |
|---|---|---|
| `Ctx` | `ctx_t[0]` = arena + trace_id + deadline | arena is created/destroyed by `main`, never by a block |
| `Outcome<T>` as values | `out_t[slot]` with `tag` 0/1/2 | 2× `Ok`, 6× `Buffered`, 0× `Dropped` |
| stateless block | `validate_doc` | rejects nothing (all 8 docs valid) |
| stateful block + own arena | `batcher_call` / `batcher_init` / `batcher_deinit` | capacity 4 → 2 batches out of 8 docs |
| reducer rate | `wire_ok(R1, R1) == 1` | `fixed=1` |
| E8020 counter-example | `wire_ok(R100, R1) == 0` | `wire=0` — `R100 |> render(R1)` must not compile |
| n-aware fan-in | `merge_class(R1, 100) == R100` | `pool=1` (100 callers + `@shared`, not "+1 threshold") |
| boundary guard | `rate_allow` (capacity-1 bucket, 1 token / window) | second render in the same R1 window → `Dropped(429)` → `rejected=1` |
| LIFO deinit | `app_start` / `app_stop` | batcher arena freed before the request arena |

Exit code is `0` only if every row above holds; mismatches return `3`–`9` with the failing
invariant.

### 4.1 What the example cannot express, and why it matters

Writing it surfaced two limits of the front-end as it stood in **`v0.9.0`** (the phase-3 design):

* a `struct` value **could not be passed as a function argument** — `fn f(p: P)` + `f(p)` was
  `E2001`; only UFCS (`p.method()`) worked, and
* fields of a struct **returned from a call** were unreadable — `o = mk(); o.tag` was
  `E2003 unknown struct`.

> **Both limits are gone.** Struct **returns** shipped in `v0.9.31` (hidden `sret` pointer),
> struct-by-value **parameters** and value copies (`q = p`) in `v0.9.106` (`E2052` on type mixing),
> and **function pointers** (`fn(...) -> T`, address of a function, indirect call, callbacks) in
> `v0.9.107` — see [LANGUAGE_REFERENCE.md §6](LANGUAGE_REFERENCE.md). The reasoning below is kept
> because it explains why this example threads `i64` handles instead of struct values: that choice
> is still what the lowering pass would generate, and it costs nothing at runtime.

So the advertised `fn(ctx: Ctx, in: T) -> Outcome<Out>` signature is not expressible in today's
Core 5. The example therefore threads **`i64` handles into SoA tables** (`ctx_t`, `docs`, `out_t`,
`batch`, `bucket`) — which is, not by coincidence, exactly what a lowering pass would generate for
`-> Out` (write to a slot, return the tag). Consequence for the plan in §10: either Core 8 makes
value-structs passable (a front-end change we would otherwise avoid), or `strata-c8` lowers the
declared surface to handles and nobody pays for it at runtime. The second option is cheaper and is
what §2.4's "bodies are ordinary `fn`s" already implies.

---

## 5. Rates, guards, and what is checked when

### 5.1 E8020 — wiring

For every edge `a |> b`: `a.@rate.out <= b.@rate.in`.

```
http (R100) |> render_pdf (R1)              E8020  R100 > R1
http (R100) |> batcher (R100 → R1) |> render_pdf (R1)   OK
```

Boundary blocks (`rate_limited: true`) accept a *lower* class than their input as well: they are
the place where the guard is allowed to say no.

### 5.2 Fan-in is n-aware, not "+1"

Reducing `k` streams of class `r` needs class `r + ceil(log10 k)`, clamped at `R10K`:

```strata
c = r
n = k
loop n > 1 {
    c = c + 1
    n = (n + 9) / 10
}
```

Verified numbers (executed, not estimated):

| `r` | `k` | result | why |
|---|---|---|---|
| `R1` | 1 | `R1` | no fan-in |
| `R1` | 2 | `R10` | `ceil(log10 2) = 1` |
| `R1` | 10 | `R10` | `ceil(log10 10) = 1` |
| `R1` | 100 | `R100` | `ceil(log10 100) = 2` |
| `R1` | 1 000 | `R1K` | `ceil(log10 1 000) = 3` |
| `R100` | 100 | `R10K` | `2 + 2`, clamped at the top |

This is why `merge_class(R1, 100) == R100` in the example. A flat "+1 threshold" would reject 99
legitimate fans and accept 10 000 illegitimate ones; one class per order of magnitude is the only
rule that matches the window table in §2.3.

### 5.3 A pool proves a declaration, not throughput

`pool(100, worker)` with `@shared` checks that all 100 callers agree on the worker's rate class and
that the result class matches the merge rule **on paper**. It does not measure anything, and the
docs must not imply that it does. Enforcement at runtime is the bucket (§5.4), and it is one block,
not one per request.

### 5.4 The guard is a boundary, and it is the only clock read

`rate_allow` in the example is a capacity-1 token bucket whose window is derived from the class
(`R1` → 1e9 ns, `R10` → 1e8, … `R10K` → 1e5). Only source and sink blocks may call it; reading a
clock inside an ordinary block is an E8023-class anti-pattern, because it makes the block
untestable and makes `@rate` unprovable. In the example the timestamp is a parameter, so the whole
pipeline is deterministic — and one render deliberately lands in the same window to show
`Dropped(429)` instead of a silently growing queue.

---

## 6. State and lifetime

* **Ownership.** `ctx.arena` — scratch, request-scoped, caller-owned (E8022 forbids freeing it).
  Block arena — owned by the block, created in `init`, released in `deinit`.
* **No state in `ctx`.** A batcher that stores a pending document in `ctx.arena` and returns
  `Buffered` hands back a dangling pointer, because the caller's `scope` ends before the batch is
  flushed. This is the bug the first draft of the spec had; the example fixes it by allocating the
  pending record in `batch.own_arena`.
* **Unwind order.** `deinit` is LIFO and unconditional: it runs on normal shutdown, on `panic`,
  and after a failed `init` (only for blocks that started).
* **No hidden allocation.** Every allocation is `arena.*`, `buf.*`, `table` storage, or a
  `state` arena created in `init`. Core 8 adds no runtime type that allocates (G6).

---

## 7. Errors and limits

| code | meaning | state |
|---|---|---|
| `E8020` | rate wiring: `producer.out > consumer.in` | implemented |
| `E8021` | `\|>` applied to something that is not a block or a struct method | implemented |
| `E8022` | block frees or escapes `ctx.arena`, or keeps request-derived pointer in state | phase 4 |
| `E8023` | clock/syscall inside a non-boundary block | phase 4 |
| `E8024` | `block` without `@rate`, or an unknown rate class (`R5`) | implemented |
| `E8025` | slice/`i64` shape mismatch: a `[]u8` (2 stack slots) on either side of a call or `\|>`, or a string literal that would continue an expression | implemented |
| `E8026` | cast `expr as T` with an unknown or missing target `T` (only `i64`, `u8`, `u32`, `f64`; `v0.9.33`) | implemented |
| `E8027` | `return buf` from a `-> []u8` function: the buffer lives in the callee frame, so the returned slice would dangle — copy into a caller-provided `dst` or use `scope arena(N)` |
| `E8030` | `.rodata` write: a string literal or a `const [..]` array (mapped `RX`) passed to a parameter the callee writes through — either directly, through a forwarding wrapper, or inside `"{...}"` interpolation. The old behaviour was a bare SIGSEGV. Slice variables that only *start* as a literal are not tracked (dataflow, not a token scan) | implemented |

**`E8025` — one value, one shape.** `i64` takes one stack slot; `[]u8` takes two (`ptr`, `len`).
The two are not interchangeable, and mixing them used to be *silent*: `f("abc")` against
`fn f(v: i64)` pushed two slots for a one-slot parameter, so the callee read a pointer fragment
(`v + 1` printed `5`) and every later argument was shifted; `"Ahoj" |> blk` compiled to nothing at
all, and the `match` built on the result printed **no arm** — not `Ok`, not `Buffered`, not
`Dropped`. All of it is now a compile error:

```strata
fn f(v: i64) -> i64 { return v + 1 }
f("abc")                 // E8025: parameter expects a scalar (i64), got a []u8
fn g(s: []u8) -> i64 { return s.len }
n = 7
g(n)                     // E8025: parameter expects a []u8, got a scalar
"Ahoj" |> blk            // E8025: '|>' got a []u8 on the left
x = "ab" |> blk          // E8025: a string literal ends the statement
```

The correct spellings are explicit: `p.ptr` / `p.len` for the halves, a `buf` + slice for a
buffer, and a string literal only where both halves are known to exist (a call argument, `print`,
a slice comparison). A `[]u8` parameter still receives both slots — that direction is pinned by a
test (`c8_sl_len("Ahoj") == 4`).

A block may not: free `ctx.arena`; store `ctx`-derived pointers in state; spawn detached threads
(E8023-adjacent: `@shared` state plus threads requires an explicit `atomic:` declaration); block on
I/O without `rate_limited: true`; or read the clock outside a boundary.

---

## 8. Policy resolution

`strata.toml` values are resolved at compile time, into constants, with the type and the range of
the field they configure. Unknown keys are errors, not warnings. Precedence:
attribute (structural, in `.core`) > `policy` (tunable, in `strata.toml`) > default (core).
A `policy` key may never change a `@rate` — that is structural.

---

## 9. What Core 8 deliberately is not

* not `async`/`await`, no futures, no executor, no runtime;
* no traits/generics beyond `Outcome<T>` (monomorphised);
* no dynamic registration (`app` is a compile-time graph);
* no automatic backpressure propagation into the runtime — the boundary answers 202/429;
* no framework object, no heap block instance, no vtable, no scheduler.

---

## 10. Implementation status and remaining phases

Built on `stratac` (no separate `strata-c8` front-end), branch `core8-superblocks`, base round 9.
Everything below is opt-in syntax: codegen for programs that do not use `|>`/`@rate`/`block` is
unchanged.

| phase | content | state |
|---|---|---|
| 1 | `Outcome` as a tri-state on the existing `(rax, rdx)` fat-return; `Buffered(x)` / `Dropped(x)` constructors | **done** |
| 2 | `\|>` desugaring to a call + implicit propagation of a non-zero tag (E8021) | **done** |
| 3 | `@rate(in:, out:)`, mandatory on `block`, checked on pipe edges (E8020, E8024) | **done** |
| 3b | `match` arms `Buffered`/`Dropped` (tag 1 / 2); `Err`/`None` stay catch-alls | **done** |
| 4 | `Ctx` threading (`a \|> f` -> `f(ctx, a)`), E8022 (arena escape), E8023 (clock in a block) | next |
| 5 | `app` block with ordered `init` / LIFO `deinit` | next |
| 6 | `policy` resolved from `strata.toml` | next |

Cost actually paid: +6.5 KB of `stratac` (616 KB budget, raised from 612 with justification in
`scripts/check_golden.sh`), +123 lines in `compiler/src/30_symbols_expr.core` (G5 ratchet
2850 -> 3030), +~90 lines in `compiler/src/40_stmt_fn.core`. Stage0/stage1/stage2 stay
byte-identical. No runtime library, no new ABI.

### 10.1 What is deliberately not in v0

* `a |> f` passes the piped value as the **only** argument, so `Ctx` does not travel in the
  signature yet; the examples keep context in state (`ctx_t` / `ctx_*`). This is the gap phase 4
  closes, and it is the reason `example/level8/doc_pipeline_c8.core` still reads a global clock.
* E8020 is checked **between consecutive stages of a pipe chain** (and against the call
  immediately to the left of the first `|>`). It is not yet a whole-program call-graph check.
* `@rate` is not compared across a plain call boundary (`f(g())` where both declare rates); only
  `|>` edges are wired.
* `block` is recognised only in declaration position (`block name(`), so `block` remains usable as
  an ordinary identifier — existing code that used `block` as a variable keeps compiling (this
  was found by the test suite: `tests/std/test_archive.core` names a local `block`).

## 11. Level 9 (Business) and Level 10 (Enterprise) — reserved

Documented later; **not part of Core 8**, no syntax allocated here. What is already decided by the
shape above (so that Core 8 does not have to be redesigned when they arrive):

* Level 9 must be **additive**: `app` graphs, `policy` tables and the `Outcome` boundary are the
  extension points. Nothing in Level 9 may require changing a Core 8 block signature.
* Level 10 must not require a runtime: whatever it adds (multi-node fan-in, budgets, SLOs) has to
  be checkable from declarations, in the spirit of E8020.

Sections to be filled: §11.1 Business blocks; §11.2 Enterprise topology; §11.3 SLA/SLO attributes.
Reserved, deliberately empty.

---

## 12. Open questions

1. `Outcome<T>` over `enum` — does a three-variant enum with one payload case stay 2 words
   (`tag`, payload) in codegen, and does that meet the "no overhead vs `fn`" claim? (Verify at
   phase 1 on today's `enum` support.)
2. `Buffered(depth)` — is a depth count enough, or does a batcher need a flush handle at the
   boundary? Today's example treats `Buffered(n)` as progress only.
3. Do we need `ctx.deadline_ns` at all in Core 8, or is a deadline just another boundary guard?
4. `E8020` with `k` streams whose classes differ — the rule above is per-edge; a mixed fan-in
   should probably take the worst producer, not the merge of each.
5. Value-struct arguments (§4.1): **resolved in the front-end** — struct-by-value parameters
   (`v0.9.106`) and function pointers (`v0.9.107`); handles stay the surface this example uses.
6. Fan-out (§13.3): recommendation is Qt semantics (all slots, declaration order, `emit` returns
   void) with short-circuit expressed as a `|>` chain. Confirm before the parser work starts, since
   the opposite choice would make `emit` a value-producing operation and change every signature.
7. Are `.limit()` (shed the excess) and `.coalesce()` (keep the newest) two gates or one gate with
   a policy flag (§13.5-13.6)? They differ only in whether the dropped item is the old or new one.
8. Payload layering (§13.2): is `Outcome[Result[Doc, i64]]` the target — transport outside, verdict
   inside — or should a verdict be a *named port* (`parsed` / `rejected`) with no `Result` in the
   payload at all? The first keeps `.ok`/`.err` derivation as proposed; the second removes `Result`
   from the signal surface and makes every verdict an explicit signal. `signals_out.core` shows the
   second is already expressible with a side table, pending a decision.
9. Per-edge mailboxes (§13.4): where does a `Buffered` retry state live — on the edge, in the
   emitter, or in a block? `signals_out.core` keeps it in the emitter loop; a real graph needs the
   edge to own it, which is the first piece of runtime the design has admitted so far.
10. `needs` / `emits` inside the block (§14): to be confirmed before parser work — is `emit` terminal
   (one signal per exit, tail call, E8030 tractable) or may a block emit mid-body like Qt? The
   terminal rule is what makes the exhaustiveness check and the flat-stack chain possible, but it is
   a narrower language than Qt and it is the one place the proposal must deliberately diverge.

## 13. Signals and slots (Qt-style), resolved statically

Proposal under review, **not implemented** — no `class`, `signal`, `emit` or `.to()` exists. What
follows is the lowering into today's syntax, verified by `examples/level8/signals_out.core`, the
one decision the proposal cannot defer (what several slots on one signal mean), and the layering
mistake that has to be settled *before* either: **a signal carries data, not a verdict.**

### 13.1 What lowers to what

| Qt-style | today's Core 8 | note |
|---|---|---|
| `a.to(f)` returning the right block, so chains compose | `a \|> f` | same argument order, same tri-state short-circuit |
| `signal orders(Req)` / `parsed(Doc)` | a block whose body calls its sinks in declaration order | the wiring *is* the body; the port type is the **payload** |
| `self.s.emit(v)` | `v \|> sink1` then `v \|> sink2` … | no registry, no callback table, nothing allocated |
| `f.ok.to(g)` / `f.err.to(h)` | `match` on the **payload** (`Result`) | derived from the return type, as proposed |
| `class X { signal … fn … }` | module `var`/`table` + plain `fn`s | phase 5 `state:`; no `class` keyword today |
| `parsed.limit(R10).to(render)` | a **stateful gate block** answering `Dropped(429)` | the only non-erasable piece — §13.5 |
| `parsed.coalesce().to(render)` | a depth-1 mailbox answering `Buffered(1)` | GUI variant — §13.6 |

Because nothing is registered at run time, the whole wiring is a compile-time construct and
`.to(parse_doc)` **must** be a port name, never a variable. That is not a restriction: STRATA has no
function values at all (`docs/LANGUAGE_REFERENCE.md` §13), so there is no alternative — and it is
also why the wiring can never be loaded from data (block ids that exist only at run time are exactly
what kills E8020, §3.6).

### 13.2 `out` is data; the tag is transport

An earlier draft of this section (`examples/level8/signals.core`) encoded business verdicts into the
transport state — `Dropped(400)` for "malformed document", `Dropped(409)` for "write conflict". That
is wrong: `out` is the **directory name, the file contents, the `Req`** — what the signal delivers.
Whether it was *accepted* is orthogonal bookkeeping. Two layers, never mixed:

| layer | carrier | values | who reads it |
|---|---|---|---|
| **transport** | the `(rax, rdx)` tag of the delivery | `Ok(v)` accepted · `Buffered(d)` not now, come back · `Dropped(e)` shed at a gate (429) | the *wiring*: it decides retry / park / count |
| **payload** | the value the signal carries | `Doc`, `Req`, file contents — or a `Result<Doc, i64>` when the slot produces a *verdict* | the *next slot*: `.ok`/`.err` are payload ports |

Consequences, all visible in `signals_out.core`:

* **A domain rejection is a successful delivery.** `parse` answers transport `Ok(id)` and puts
  `Err(400)` in the payload; the `.err` port then emits `rejected(400)`, its own signal with its own
  rate class. Measured `rejected=6` — a domain count, not an error code smuggled through a tag.
* **A slot may emit from its own body.** `store` calls `conflict(id)` when `id % 7 == 0` and still
  returns transport `Ok` (it *did* take the item; the verdict went out on another wire).
  Measured `conflict=6, stored=43` of 49.
* **`Buffered` is not an error and not a verdict.** `store` answers `Buffered(1)` for `id % 11 == 0`
  (busy), measured `busy=5`; the item is retried, not rejected.
* **`Dropped` belongs to gates only.** The only legitimate producer is `.limit()` — flow control that
  refuses work. If a business rule needs to reject, it emits a signal; it does not answer `Dropped`.

Target type, once the front-end has nested generics: `signal parsed(Doc)` with delivery typed
`Outcome[Result[Doc, i64]]` — transport outside, verdict inside. Today blocks are `-> Outcome[i64]`,
so the payload is an `i64` handle and the verdict tag sits in a side table (`verdict`/`vcode` in
`signals_out.core`). That is the only deviation from the target shape.

### 13.3 Fan-out: all slots always, `emit` returns void

Same 100-request stream, `parse.ok` feeding `store` and `audit`, `store` busy on 5 of 49:

```
out per-edge: ok=49 stored=43 conflict=6 busy=5 audit=49
out naive   : audit=54  (5 duplicated deliveries)
```

Recommendation: **every connected slot runs, in declaration order, `emit` returns nothing.**

1. **A broadcast has no single result.** With the layering of §13.2 the point is sharp: one slot's
   *transport* state (busy → `Buffered`, shed → `Dropped`) is bookkeeping about that slot, not a
   verdict about the value. Aggregating it into an `emit` return would make a busy sink cancel other
   sinks' deliveries. If an aggregate is genuinely wanted, declare it: `signal s(T) -> Outcome<T>`,
   whose slots then run *in order* — i.e. it is the chain case.
2. **Short-circuit couples unrelated sinks.** In the pre-correction run (`signals.core`) the audit
   counter moved 49 → 43 purely because `store` rejected conflicts. One slot's error rate becomes
   another slot's workload, invisible at the call site.
3. **The sequential form already exists.** "And stop" is what `|>` means for the tri-state. One
   mechanism, two shapes, no flag.

### 13.4 Retry must be per edge, or the broadcast duplicates

The moment a sink can answer `Buffered`, fan-out gains a second decision: what is retried? In
`signals_out.core`, `store` is busy for 5 of 49 documents:

| retry unit | `store` | `audit` |
|---|---|---|
| per edge (only the slot that said `Buffered`) | 43 stored + 6 conflict | **49** |
| whole `emit` (all slots re-run) | 43 stored + 6 conflict | **54** — 5 duplicated deliveries |

So per-edge mailboxes are not an optimisation, they are what keeps a broadcast exactly-once per
sink. Whole-emit retry is at-least-once and silently doubles load on every *healthy* slot, which is
also why `Buffered` must be answered *per edge* rather than by one shared "try again later" flag.

### 13.5 `.limit(R)` is a stateful gate, not a check

Without a gate the edge is simply wrong:

```
nolimit.core:4:41: error: '|>' rate mismatch: producer class is faster than the block's
  declared input class [E8020]
```

With `.limit(R1)` it compiles, because a gate now sits on the edge — and a gate is *state*: it counts
and it throws work away. Measured, `parse` at `R100` feeding a `R1` sink (K = ratio of classes,
`R100 -> R1` is 100, `R100 -> R10` is 10):

| gate | forwarded | shed (`Dropped(429)`) |
|---|---|---|
| `.limit(R10)` (K=10) | 4 of 49 | 45 |
| `.limit(R1)` (K=100) | **0** of 49 | 49 |

At the declared classes a 49-item window renders **nothing**. Arithmetically correct, semantically
dangerous — so `.limit` earns three rules: it may appear only **on an edge** (never inherited,
never defaulted), its gate is an **addressable block** with its own counters (`gate_tick`,
`n_shed`), and its accounting is asserted like any other output. It is also the one construct in the
proposal that cannot be erased into a direct call: a token bucket is a variable, not a link.

Note what a shed is *not*: not a verdict. A dropped item leaves no domain trace, so if "which
documents were refused" matters, the gate must report on a separate accounting signal — the same
reasoning as §13.2.

### 13.6 GUI (`std.ui`) wants the opposite gate: `.coalesce()`

`btn_save.clicked.to(form.validate)` is a block whose source is the event loop: `clicked` carries a
click id, the emitter is the poll loop, sinks are direct calls. The trap is the rate direction — GUI
events arrive at `R10K`, `store.put` is `R100`, so the edge needs a limiter, and `.limit()` would
silently discard 99% of clicks.

So GUI edges need `.coalesce()`: keep the newest, supersede the stale. That is a depth-1 mailbox,
i.e. exactly `Buffered(1)` in §3.4's vocabulary. Measured in `signals_out.core`, mailbox drained once
per 10 ticks with 49 arrivals:

```
render=10  superseded=39
```

10 renders (one per drain) and 39 superseded — freshness instead of count, against `.limit`'s 4-of-49
oldest-first. Same shape, opposite policy; both are boundary blocks, neither is a scheduler.
Supersession is silent by construction, so the mailbox — not the sink — has to count it.

### 13.7 What today's front-end blocks

* `fn parse_doc(ctx: Ctx, r: Req)` — in `v0.9.0` a struct value as an argument was `E2001` (§4.1,
  since lifted by `v0.9.106`), and fields of a
  call result are unreadable. The proposed signature needs phase 4 (or an `i64` handle now).
* `class` does not exist; `signal` / `emit` / `.to()` do not exist; no function values (§13.1).
* `Outcome[T]` with a non-`i64` payload (let alone `Outcome[Result[Doc, i64]]`) is not expressible:
  blocks are `-> Outcome[i64]`, so verdicts ride in a side table today (§13.2).
* `@rate(R1)` shorthand: the implemented spelling is `@rate(in:, out:)`. A signal's class is an
  **out** class, so the shorthand is well-defined as `@rate(out: R100)` — but a signal with several
  sinks is checked once per edge, so the single number is a *bound*, not a fact.

---

## 14. Block-local wiring: `needs` and `emits` inside the block

The Qt mechanism the proposal actually needs: a block declares **what it requires** (slots) and
**what it emits when it finishes** (signals), *inside the block*, instead of at the call site.
Not implemented — verified lowering in `examples/level8/block_io_decl.core`.

```strata
@rate(in: R100, out: R100)
block parse(job: Job)
    needs { }                                        // slots it will call
    emits { parsed(Doc), rejected(code) }            // exactly one per exit path
{
    if job.body.len == 0 { rejected.emit(400) }      // terminal: emit is this path's end
    parsed.emit(Doc(job.id, job.body))
}
```

### 14.1 Lowering

| declaration | becomes | verified in |
|---|---|---|
| `needs { store, audit }` | extra block parameters, bound in declaration order (§3.4) | `emit_parsed` |
| `emits { parsed(Doc), rejected(code) }` | one `enum ParseEmitted` with a variant per signal | payload codes 1xxx/2xxx |
| `parsed.emit(doc)` | `return Ok(tag_parsed, doc)` — **the payload carries the verdict, the tag stays transport** (§13.2) | `return Ok(1000 + id)` |
| `Buffered(d)` / `Dropped(e)` | unchanged transport, *not* in the enum, never a verdict | `return Buffered(1)` |
| `job \|> parse` at the call site | `match` on the payload tag, then call the slot bound to that variant | `wire` |

Measured:

```
decl parsed=49 rejected=6 parked=5 stored=43 conflict=6 audited=49 | noemit done=50 missing=50
```

Note the second half: `buggy` declares `emits { done }` and then returns `Ok(0)` on the other half of
its paths. **Today nothing complains** — the compiler has no idea a signal was expected, so the
wiring's own guard has to count it (`missing=50` of 100). That is exactly the hole `emits` closes.

### 14.2 Why this is the piece that fixes E8020

A block's parameter carries no rate class today (verified: a block declared `in: R1` that calls a
block declared `in: R100` builds clean), so *block-to-block* edges escape the check, exactly like the
variable case in §3.5. `needs` closes that from the other side: the block states the class it will
call at, so

* the body is checkable **in isolation** — every call target is declared, and an undeclared call is
  `E8031`;
* the wiring only has to check **need ↔ provider** per edge, which is the same
  `producer.out <= consumer.in` comparison E8020 already does, now with a declared left-hand side;
* and a block becomes **polymorphic over its sinks**: the same `parse` wired to two different
  providers, checked per binding. A `|>` chain cannot express that — which is the real reason to
  reintroduce a Qt-shaped declaration.

### 14.3 New checks this needs

| code | rule | today |
|---|---|---|
| `E8030` | every reachable exit path emits **exactly one** declared signal (transport `Buffered`/`Dropped` excepted) | silent: `missing=50` |
| `E8031` | a declared `needs` entry is never bound, or the body calls something not declared | n/a |
| `E8032` | a binding's class mismatches the need's declared class | partially E8020 |
| `E8033` | `emit` of a signal not in `emits` | n/a |

Exhaustiveness is only tractable if `emit` is **terminal**: it ends that path, nothing runs after it
in the same block. That is a deliberate narrowing of Qt (where `emit` may appear anywhere), and it is
what buys rule 1 and the tail call in §14.4.

### 14.4 What the terminal-emit rule buys

`emit` lowers to a return of `(tag, payload)`, so the sink runs **after** the block has returned — the
emitting frame is already dead. A chain of N blocks therefore does not grow the stack: each step is a
tail call written by hand, and with `needs` the compiler could emit an actual `jmp` per edge. This is
also why `Buffered` has to travel as transport: a signal is a *finished* block handing over a value,
while `Buffered` means the block is *not* finished, and those are different lifetimes.

### 14.5 Open points recorded for later

* `needs { store(in: ?) }` — a need that inherits the caller's class, the `@rate` "R = inherits"
  idea; unresolved and probably unnecessary while `@shared` (§5.3) exists.
* One signal per path, or several? Recommendation: one — fan-out belongs to the *signal's* wiring
  (§13.3), not to the emitting block, otherwise "exactly one" loses its meaning.
* Does `needs` also cover the `ctx` input of phase 4? Probably yes: `needs { ctx }` and the piped
  value stays parameter 1.

---

## 15. A block that needs two signals: `takes`

The step after §14: `needs` lists the *slots* a block calls, `takes` lists the *signals* it waits for.
A block runs when all of its `takes` are available, unless the rule says otherwise. Not implemented —
verified lowering in `examples/level8/join_two.core`.

```strata
@rate(in: R10, out: R1)
block settle(order: Req, payment: Payment)
    needs { audit }                                  // slots it calls
    takes { order, payment }                         // signals it waits for — ALL by default
    emits { settled(Receipt), expired(id) }
{ … }

# usage: one slot bound to two signals — whoever arrives second fires it
orders.to(settle)
payments.to(settle)
```

### 15.0 What the usage actually means

`orders.to(settle)` and `payments.to(settle)` are **two call sites**, not one wiring point. A signal
is a call; two signals on one slot means that slot is called twice, once per signal, and each call
carries one value. The block cannot ask who called it, so the *edge* has to say which parameter it
fills — that is the only reason the hand-lowered version needs two thin wrappers
(`take_order` / `take_payment`) around one `meet()`.

The block then does exactly one of two things (trace in `examples/level8/takes_trace.core`):

```
o7=Buffered(1)      # order 7, kwota 8  -> jedna strona, zaparkowana w wierszu 7
p7=Ok(24)           # payment 7, kwota 16 -> para pełna, settled(24), wiersz wyzerowany
o9=Buffered(1)      # order 9, payment nigdy nie przyszedł
-> expired(9)       # granica okna zamyka niedomkniętą parę
```

Crucially, **the body of `settle` does not contain any of that mailbox code**. In the target syntax
the body sees both values and is written as if they were always there:

```strata
block settle(order: Req, payment: Payment) takes { order, payment }
    emits { settled(Receipt), expired(id) }
{
    if order.currency != payment.currency { expired.emit(order.id) }
    settled.emit(Receipt(order.id, order.amount + payment.amount))
}
```

The mailbox, the `Buffered(depth)` answer, the key table and the expiry sweep are **generated by the
compiler** from `takes`. `join_two.core` is what that generated code looks like today — which is why
it reads nothing like the usage: the boilerplate is the thing the keyword is supposed to delete.

### 15.1 "Both available" means a keyed mailbox, not a counter

`order 7` and `payment 7` must meet; `order 7` + `payment 9` is not a meeting. So the key is part of
the declaration (`takes { order(id), payment(id) }`, or the shared parameter name implies it), and
the block owns one mailbox slot per key. Until the pair is complete the block answers
`Buffered(depth)` — that is the only "I am waiting" mechanism Core 8 has (§3.4), and the queue is
block state, never a scheduler.

Measured, 12 orders, payments missing for `id % 4 == 3`, delivery order alternating:

```
join and settled=9 by_order=6 by_payment=3 expired=3 sum=162
```

`by_order=6 / by_payment=3` is the point of a rendezvous: **which signal completes the pair is not
fixed**, so neither `order` nor `payment` can own the continuation. Order of arrival changed nothing
about the result.

### 15.2 "Unless specified otherwise" — the rule variants

| declaration | fires when | good for |
|---|---|---|
| `takes { a, b }` | **all** present (default, AND) | order + payment, request + config |
| `takes any { a, b }` | **first** present (OR) | "whichever comes first", degradable work |
| `takes { a, b } quorum 1` | N of K | replicated answers, 2-of-3 votes |
| `takes { a required, b latest }` | as soon as `a` arrives, using the **last known** `b` | GUI: click + current form state |
| `takes { a, b } within 500ms on_expire expired` | all, but only inside a window | anything with a deadline |

OR is measured in the same example, and it is the one to be careful with:

```
join any fired=12 sum=114 ignored=9
```

All 12 fire immediately, **48 less money** than the AND run's 162, because half of them settled using
one side only (`ignored=9`: the second signal arrived after the verdict). OR is a *policy*, not a
shortcut — it must be written explicitly, which is exactly why the default is AND.

Note also that `within 500ms` needs a clock, and in this model there is exactly one legitimate place
to read it: the boundary (§5.4). In the example the deadline is a `sweep()` at the edge of the window,
which emits `expired(id)` for the 3 pairs that never completed (`expired=3`). No timer lives in a
block.

### 15.3 The rate declaration becomes a lie — measured

Both signals are wired as **two one-argument blocks** (`take_order`, `take_payment`) sharing one state
table. Each edge is single-input, so the fan-in rule `merge_class(r, k)` (§5.2) never fires: both
blocks are declared `@rate(in: R10, out: R1)` and both checks pass.

But the real coupling is in the state, not on an edge. A two-input join declared honestly would need
`in: merge_class(R10, 2) = R100`. So the split version is *cheaper to declare and weaker to check* —
the same theme as §3.6 and §13.4: whatever lives in state escapes the rate algebra. A `takes`
declaration is what would let the compiler see it again (one declaration, one class, one check), and
it is the main reason to introduce the keyword rather than keep hand-rolling mailboxes.

### 15.4 Consequences to settle before implementation

* **Capacity and expiry are mandatory.** An unfinished pair holds memory forever. `takes` needs
  `capacity(n)` and a sweep policy, or `expired` never fires and the table grows (§7 limits).
* **Duplicate delivery.** The same signal delivered twice for one key is an at-least-once artefact
  (§13.4). `takes` must define it: second push ignored (`any_done` here) or `E8034` at wiring.
* **Ordering inside one key.** If three signals are required, "all present" says nothing about the
  order; the block body must not depend on it, or the declaration needs `takes { a then b }`.
* **Where the mailbox lives.** In `join_two.core` it is a module table, so two different `settle`
  instances would collide. Real `takes` needs per-instance state — that is phase 5 `state:` (§3.7),
  and it is the second piece of runtime the design has had to admit (§12, question 9).

---

## 16. Starter block library (`std.blocks`)

One hundred and eight blocks, importable as `import std.blocks` (full table:
[BLOCKS_REFERENCE.md](BLOCKS_REFERENCE.md), tests: `tests/std/test_blocks.core`, 22 tests). They are
ordinary `block`s — `-> Outcome[i64]` with a mandatory `@rate` — so nothing in this section adds
semantics; the library is what the existing syntax is *sufficient* for.

Blocks 1–50 are one-per-concept (§5–§15). Blocks 51–100 are the pack that turns the library into
something an application can actually be written against: dialog/UI events, login and sessions,
charts and reports, ASCII text shaping, and a stepped scheduler (§16.1).

| group | blocks | the concept it pins down |
|---|---|---|
| A. shape | `pass` `reject` `clamp` `abs_v` `negate` `scale2` `sign_of` `floor_to_10` | the trivial block is a `fn`; `pass` is the identity a chain must not need |
| B. validation | `require_pos` `require_nonzero` `not_negative` `max_val` `in_range` `even_only` `odd_only` `mod_k` | refusing work is a transport `Dropped(code)`, not a domain verdict (§13.2) |
| C. rate gates | `hold` `rate_gate` `budget` `retry_once` `throttle_half` `shed_gt` | `Buffered`/`Dropped(429)` are the only flow-control answers; `.limit` is `rate_gate` (§13.5) |
| D. aggregation | `acc_sum` `acc_count` `acc_min` `acc_max` `acc_avg` `batch` `first_only` `dedup` | a reducer owns its queue; `batch` is the boundary pattern of §3.4 |
| E. class algebra | `class_for_hz` `merge_class` `wire_ok` `class_ns` `fanin_ok` `clamp_class` | §5.2's fan-in rule as executable code, so examples can assert it instead of quoting it |
| F. diamond | `join_sum` `join_max` `join_ratio` `tee_l` `tee_r` `pair_left` `pair_right` | a join is a two-input block (§3.5); `pair_*` is the keyed rendezvous of §15 |
| G. digits | `digits_sum` `digits_count` `ascii_upper` `hex_nibble` `hex_digit` `is_digit` `hash_djb2` | payloads are `i64` handles today, so "text" blocks are digit arithmetic |
| H. dialog/UI | `dialog_open` `dialog_modal` `dialog_title` `dialog_body` `dialog_buttons` `dialog_choice` `dialog_busy` `dialog_close` `menu_item` `hotkey` | a UI event is a *shape*: kind 0..3, 1..3 buttons. `dialog_busy` is the modal gate — `Buffered`, never `Dropped`, because "a window is open" is not a mistake (§13.3) |
| I. login/session | `user_shape` `pass_shape` `login_pair` `token_issue` `token_check` `session_open` `session_close` `role_of` `attempt_budget` `lockout_reset` | `login_pair(u, p)` is the two-input block of §3.4 done without a mailbox: both inputs are shaped before the hash exists. `token_check` is §13.4's at-least-once artefact answered with `Dropped(409)`, `attempt_budget` is `rate_gate`'s shape (§13.5) |
| J. charts/reports | `bar_height` `axis_ticks` `plot_point` `legend_label` `pct_of` `histogram_bin` `series_len` `report_cols` `spark_char` `chart_scale` | every chart coordinate is one `i64`; clamping is a shape guard (413), not a rendering opinion. `pct_of` refuses `total <= 0` with 422 instead of inventing 0% |
| K. text | `lower_ascii` `drop_space` `slug_char` `truncate_at` `join_pair` `split_hi` `split_lo` `rot13` `checksum8` `is_alpha` | `drop_space`/`slug_char` show the honest use of `Dropped(204)`: the character is *filtered out* of the stream, which is a no-match, not an error. `join_pair`/`split_*` pack two coordinates into one payload — the concrete cost of an `i64`-only ABI (§14.1) |
| L. scheduling | `tick_ms` `debounce` `cooldown` `backoff` `window_open` `window_close` `heartbeat` `deadline_ok` `next_slot` `cron_min` | time is a *step counter*, never a clock (§13.5): `debounce` passes every second signal, `cooldown` closes the gate for one step, `heartbeat` answers `Buffered(gap)` when beats are late |

### 16.1 The UI pack in practice (`examples/level8/ui_flow.core`)

`ui_flow.core` wires one login dialog out of the H and I groups and renders the tally with the J
group, so the two halves of the library meet in one pipeline:

```strata
match blocks.dialog_busy(1)      { Ok(v) { } Buffered(d) { return deny(503) } Dropped(e) { return deny(e) } }
match blocks.dialog_open(spec)   { Ok(v) { } ... }
match blocks.user_shape(u)       { Ok(v) { } ... }
match blocks.pass_shape(p)       { Ok(v) { } ... }
match blocks.login_pair(u, p)    { Ok(h) { hh = h } ... }
match blocks.token_check(hh)     { Ok(t) { } ... }
match blocks.role_of(1)          { Ok(r) { last_role = r } ... }
match blocks.dialog_close(1)     { Ok(v) { } ... }
```

Measured output for six attempts `[(42,12), (0,12), (42,4), (1000000,12), (7,128), (42,12)]`:

```
ui accepted=2 denied=4 codes=400:2,409:1,413:1,422:0 buffered=0
ui chart rows=2 bar=8 spark=9603 cols=40 role=1
ui session ninth=1008 (1000+d = czeka, nie odrzucone)
```

Both `400`s are *range* failures (missing user, password shorter than 8) — `pass_shape` answers 400,
not 422, because 422 is reserved for malformed values such as a negative length. The example itself
returns `0 / 1000+d / 2000+e` instead of inventing an HTTP-looking `503` for `Buffered`: the
tri-state is the transport, and user code must not rename it.

Two things it makes visible that prose hides:

1. **A rejected attempt must close its dialog.** The first version of the example forgot
   `dialog_close` on the rejection paths and every later attempt got `503` — the modal gate is real
   state, so `Buffered` is a consequence of the pipeline's own history, not of the input.
2. **`bar_height(20, 40) = 8`** and `spark_char(2) = 9603` (▃): the same two numbers the test file
   asserts (`test_blocks.core`, group J), so the example cannot drift from the library silently.

### 16.2 Worked example: `job.to(login)`

`examples/level8/login_flow.core` composes five library blocks into one `block login(user)` — the
body has **no `match`**, because `?` carries the tri-state (`blocks.require_pos(user)?` returns
`Dropped`/`Buffered` upward). Then:

```
jobs.to(login)                    ≡  job |> login
login.token.to(session.open)      ≡  match r { Ok(token) { … } }
login.denied.to(audit.reject)     ≡  Dropped(code) { … }
```

Measured on 12 attempts with `budget` = 2: `ok=2 denied=10 codes=400:3,429:7 tokens 46504 46510`,
and behind a `hold` block the same stream gives `wait=12 ok=0 denied=0` — `Buffered` parks,
`Dropped` refuses, and the two are never confused. Full table: [BLOCKS_REFERENCE.md](BLOCKS_REFERENCE.md).

Three consequences worth stating out loud:

1. **The library is a single instance.** State lives in module `var`/`table`, so `reset_all()` must be
   called between independent runs. Per-instance state is phase 5 `state:` (§3.7) — the same gap
   recorded in §15.4.
2. **`pair_left`/`pair_right` demonstrate the honest-class problem, not a solution.** Two
   one-argument blocks sharing a table keep every edge single-input, so `merge_class` never fires and
   both pass as `R1` while the real join is `R10`. §15.3 explains why `takes` is the fix.
3. **The tests encode the tri-state in one integer** (`1_000_000 + v` / `2_000_000 + depth` /
   `3_000_000 + code`), because `Outcome[i64]` cannot be passed as a parameter (E1001) — only
   returned. Every assertion therefore checks the value *and* whether the block rejected or merely
   waited.

### 16.3 Instances: `*_h` variants (`std.blocks`, `v0.9.2`)

Every stateful block without a suffix is a **singleton**: its counter lives in a module-level `var`
and `reset_all()` clears it. That is enough for one pipeline, but two independent batches, dedups or
rate gates in the same program used to share a single counter — the honest verdict was "copy the
block under another name".

Eight blocks now take an extra trailing handle `h` (0–7) and keep their state in the row `h` of
`table blk_h_reg[8]` (or in their own 32-key slice of `blk_h_dedup_*`):

| block | state per instance | notes |
|---|---|---|
| `rate_gate_h(v, k, h)` | tick counter | `Ok` every `k`-th, otherwise `Buffered(n)` |
| `batch_h(v, k, h)` | pending + sum | `Ok(sum)` once `k` values arrive |
| `dedup_h(v, h)` | 32 keys per instance | second identical key in the same instance is `Dropped(409)` |
| `debounce_h(v, h)` | last value + seen flag | repeat is `Dropped(204)` |
| `acc_sum_h(v, h)` | running sum | `Ok(sum so far)` |
| `acc_avg_h(v, h)` | running sum + count | `Ok(average)` |
| `budget_h(v, cap, h)` | used counter | `Dropped(429)` after `cap` |
| `first_only_h(v, h)` | seen flag | later values are `Dropped(204)` |

Helpers: `reset_h(h)` clears one instance (registers + its keys) and returns `0`; `acc_take_h(h)`
returns the sum and clears the accumulator. `reset_all()` clears the instances too. An out-of-range
handle is `Dropped(400)` — a shape error, not a silent `0`.

The handle is a plain `i64`: no new syntax, no allocation, no runtime. Two instances of the same
block are simply two handles, which is why the recenzja's "copy the block under another name" is no
longer necessary:

```strata
import std.blocks
blocks.reset_all()
fast = 0                                  # instancja A: batch po 2
slow = 1                                  # instancja B: batch po 5
a = 7 |> blocks.batch_h(2, fast)          # Buffered(1)
b = 8 |> blocks.batch_h(2, fast)          # Ok(15)   <- A domknięty
c = 9 |> blocks.batch_h(5, slow)          # Buffered(1) <- B ma własny licznik
```

Verified end to end (`stratac` 591 876 B): the program prints `batch fast sum=15` and `batch slow B=1`.

Known limit, stated plainly: the handle is **not** a nominal type (`type Gate = i64` is available if
you want one), instances are capped at 8, and `dedup_h` remembers 32 keys per instance. Blocks still
carry `i64` payload only — passing a struct or a `[]u8` through a block remains an open item
(ROADMAP), and the Core 8 `|>` chain still cannot hold two live `Outcome` values *unless* each is
stored in a variable (fixed in `v0.9.2`, see §3.2.1).

### 16.4 Service blocks: parsing, clock, queue (`std.blocks`, `v0.9.2`)

The recenzja's sharpest point was that the library did no *work*: every block took an `i64` and
did arithmetic on it, so a real program still hand-wrote its CSV loop, its JSON sanity check, its
HTTP status parse and its rate limiter. Nine blocks now do that work.

They are still blocks in the Core 8 sense — `-> Outcome[i64]`, mandatory `@rate`, an ordinary `fn`
body — and they still allocate nothing. **I/O stays outside**: you read the file once with
`std.file` into a `buf` and hand the blocks a `(ptr, len)` pair. What they remove is the boring,
copy-pasted part: parsing and state.

| block | what it does | `Ok` | `Buffered` | `Dropped` |
|---|---|---|---|---|
| `csv_rows(src, len)` | rows in a CSV/TSV buffer | row count | — | `400` empty input, `413` > 100 000 rows, `422` no rows |
| `csv_fields(src, len, delim)` | fields in the header row | field count | — | `400` empty, `422` bad `delim` / no fields |
| `csv_header(src, len, delim, want)` | header width must equal `want` | `want` | — | `400` empty/`want<=0`, `422` width mismatch |
| `csv_cell(src, len, row, col, delim, out, cap)` | unescaped cell into `out[0..cap]` | bytes written | — | `400` no such row/column, `413` does not fit `cap` |
| `json_check(src, len)` | bracket/quote balance, max depth | depth | — | `400` empty, `422` unbalanced |
| `http_status(src, len)` | status code of the first response line | code | — | `400` too short, `422` not `HTTP…` / code outside 100–599 |
| `clock_gate_h(now_ms, per_ms, h)` | **real** time gate: one event per `per_ms` | `now_ms` | ms still to wait | `400` bad handle/period |
| `queue_push_h(v, h)` | FIFO, 16 slots per instance | depth | — | `400` bad handle, `413` full |
| `queue_pop_h(h)` | FIFO pop | value | `0` when empty | `400` bad handle |

Two details worth stating plainly, because they are exactly where a home-grown helper goes wrong:

* `csv_cell` distinguishes "there is no such cell" from "it does not fit" **before** writing: it
  resolves the row with `csv.row_offset` and counts the row's fields first, because
  `csv.get_field` returns `-1` for both. Measured both ways: row 9 of a 3-row buffer → `Dropped(400)`;
  the same cell with `cap = 1` → `Dropped(413)`.
* `clock_gate_h` takes `now_ms` **as an argument** and does not call the clock itself. `std.blocks`
  stays deterministic and testable, and the caller decides which clock it means
  (`time.monotonic_ms()` in a program, a literal in a test). It is a genuine time gate — unlike
  `rate_gate`, which counts calls.

All `Dropped` codes here are **shape/rate guards** (empty buffer, wrong `delim`, malformed status
line, full queue), not domain judgments — the library has no opinion about your data.

Verified end to end (file read through `std.file`, clock through `std.time`, `stratac` 591 876 B — bez zmian, bo `std` jest tree-shake'owany):

```strata
import std.blocks
import std.file
import std.time

buf csv_buf[4096]
buf cell[64]

# `?` forwards the tag, so a caller does not need to know csv_rows exists.
@rate(in: R100, out: R1)
block rows_of(src: i64, len: i64) -> Outcome[i64] {
    return csv_rows(src, len)?
}

fn main() -> i64 {
    blocks.reset_all()
    n = file.read_all("data.csv", csv_buf.ptr, 4096)
    if n < 0 { print("brak pliku")  return 1 }
    match rows_of(csv_buf.ptr, n) {
        Ok(r) { print("wiersze: {r}") }
        Buffered(d) { print("czekam") }
        Dropped(k) { print("odrzucone {k}") }
    }
    match csv_cell(csv_buf.ptr, n, 2, 0, 44, cell.ptr, 64) {
        Ok(len) { print("komorka: {len} B") }
        Buffered(d) { print("--") }
        Dropped(k) { print("D{k}") }
    }
    match clock_gate_h(time.monotonic_ms(), 1000, 0) {
        Ok(t) { print("przepuszczone") }
        Buffered(w) { print("jeszcze {w} ms") }
        Dropped(k) { print("D{k}") }
    }
    return 0
}
exit(main())
```

with `data.csv` = `a,b,c\n1,2,3\n45,5,6\n` the program prints:

```
wiersze: 3
komorka: 2 B
przepuszczone
```

Known limits, stated plainly: `json_check` validates **structure** only (balance, quoting, depth) —
it is not a JSON parser and does not check types or commas; `http_status` reads the first line only
and is not an HTTP client; `csv_*` works on a buffer you provide, so the maximum file size is your
`buf`; queues hold 16 values per instance and instances are capped at 8.

### 16.5 Words: helpers over `[]u8` (`std.blocks`, `v0.9.3`)

The rule from §7 (`E8025`: `i64` is one slot, `[]u8` is two) makes blocks safe, but it also puts a
loop between you and a word. Seven **functions** — not blocks — close that gap. They take a slice,
drive the blocks internally and hand back a length:

| helper | returns |
|---|---|
| `word_map(s, mode, dst, cap)` | bytes written to `dst` (NUL-terminated), or `-1`: unknown mode, `cap <= 0`, or the result does not fit |
| `word_count(s, mode)` | how many characters would survive the same filter, writing nothing |
| `word_pack(s)` | the word as one `i64` (big-endian, first 8 bytes) |
| `word_unpack(v, dst)` | bytes written back from an `i64` (max 8), `-1` for a negative value |
| `word_eq(a, b)` / `word_has(s, c)` / `word_len(s)` | `1`/`0`, `1`/`0`, length |

Modes are named constants, not magic numbers — and `mod.NAME` now resolves for `const`, so
`blocks.MODE_SLUG` is a real expression (before `v0.9.3` it was `E2003`):

| mode | rule |
|---|---|
| `MODE_LOWER` | upper case → lower, everything else unchanged |
| `MODE_SLUG` | lower case + only `[a-z0-9-]`: spaces and punctuation drop out |
| `MODE_ROT13` | letters shifted by 13 |
| `MODE_NOSPACE` | drops spaces, tabs, CR/LF |

Verified (`stratac`, whole program in `bloki-tekst.core`):

```strata
import std.blocks
buf o[64]
n = blocks.word_map("Hello, World!", blocks.MODE_SLUG, o.ptr, 64)   // 10
print("{o[0..n]}")                                                  // helloworld
blocks.word_count("Hello, World!", blocks.MODE_SLUG)                // 10 (nic nie zapisuje)
blocks.word_map("Hello World", blocks.MODE_LOWER, o.ptr, 4)         // -1 (za mały bufor)
blocks.word_pack("Hello")                                           // 310939249775
blocks.word_unpack(310939249775, o.ptr)                             // 5 -> "Hello"
blocks.word_eq("abc", "abd")                                        // 0
```

Two properties worth knowing: `-1` is the only error channel (no tri-state to `match`, because
`Outcome[i64]` still cannot be a parameter), and `word_map` writes a NUL after the result, so
`o[0..n]` and `o` are both usable.

Limits are the same as anywhere else: 8 bytes per `i64`, so `word_pack` silently keeps the first
eight bytes — `"Hello, World!"` has 13, and `MODE_SLUG` output is 10, of which only 8 fit a packed
number. Longer text stays in a `buf` and travels as `(ptr, len)`.
