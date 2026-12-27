# STRATA Core 4 & Core 5 Guide (with Python, Java & Rust Comparisons)

**Core 4** (Round 37) and **Core 5** (Rounds 38–39) add everyday collection, text, error-handling, scoped-memory, and static-method ergonomics **without** GC, hidden heap allocation, `class` hierarchies, `vtable`s, RAII destructors, or new keywords.

Runnable verified examples in this repository:
- [`examples/core4_demo.core`](../examples/core4_demo.core) — explicit `std.arena`, `list`, `flist`, `strlist`, `strbuf`, `dict`, `O(n)` string cursors, `unwrap_or` / `unwrap_err` / `expect`, `s == "lit"`.
- [`examples/core5_demo.core`](../examples/core5_demo.core) — `slice_from_raw`, zero-copy `strlist.get` / `strbuf.slice`, `for ... in` iterators, `scope a { ... }`, static UFCS Level A (`Point`), top-level `?`.

Run them with:

```bash
./build/strata run examples/core4_demo.core
./build/strata run examples/core5_demo.core
```

---

## Quick API Reference

### Core 4 (`std/*.core` + `compiler/src/*.core`, Round 37)

| Area | API | Notes |
| --- | --- | --- |
| `std.list` (`i64`) | `make`, `push`, `pop`, `get`, `set`, `clear`, `find`, `has_val`, `total`, `remove_at`, `swap_remove`, `insert_at`, `reverse`, `sort` | Arena-backed, iterative Shell sort (zero recursion, zero heap) |
| `std.flist` (`f64`) | `make`, `count`, `max_len`, `empty`, `push`, `pop`, `get`, `set`, `clear`, `reverse`, `sum` | Contiguous IEEE-754 `f64` via `f64_bits`/`f64_from_bits` (zero boxing) |
| `std.strlist` (`[]u8`) | `make`, `count`, `max_len`, `empty`, `used_bytes`, `push`, `get_ptr`, `get_len`, `get`, `get_eq`, `copy_out`, `write_fd`, `find`, `contains`, `clear` | Flat byte slab + `(off, len)` table; zero per-item `malloc` |
| `std.strbuf` | `from_arena`, `from_buf`, `ptr`, `len`, `cap`, `overflow`, `clear`, `push_byte`, `push_str`, `push_cstr`, `push_i64`, `push_hex`, `push_line`, `cstr`, `slice`, `eq_str`, `write_fd` | Explicit bounded builder with `overflow` flag; `put_hex` omits `0x` |
| `std.dict` (`i64 -> i64`) | `init`, `rehash`, `entries`, `buckets`, `put`, `fetch`, `contains_key`, `remove`, `wipe`, `next_slot`, `slot_key`, `slot_val` | Open addressing; `next_slot(d, -1)` skips empty & tombstone slots |
| `std.string` | `next_line_end`, `next_line` (strips `\r`), `next_split_end`, `next_split`, `to_lower_into`, `to_upper_into`, `replace_into` | `O(n)` zero-copy cursors; transforms null-terminate into caller buffers |
| Error helpers | `unwrap_or(r, fallback)`, `unwrap_err(r)`, `expect(r, "msg")` | `unwrap_or` is lazy; `expect` writes `PANIC: <msg>\n` to stderr & exits `101` |
| Slice equality | `s == "lit"`, `s != "lit"`, `"lit" == s` | Works on `[]u8` locals and parameters (`emit_slice_eq_ro`) |

### Core 5 (`compiler/src/*.core` + zero-copy `std` views, Rounds 38–39)

| Feature | Syntax | Semantics |
| --- | --- | --- |
| Raw slice | `slice_from_raw(ptr, len)` | Builds a fat `[]u8` `(ptr, len)` view; enables `strlist.get(l, i)` & `strbuf.slice(sb)` |
| Collection loops | `for x in list(l)`, `for fx in flist(l)`, `for s in strlist(l)`, `for k, v in dict(d)` | Inline x86-64, `break`/`continue`-safe, null-handle (`0`) safe, tombstone-safe for `dict` |
| Text loops | `for ln in lines(doc)`, `for part in split(s, delim)` | `O(n)` zero-copy cursors; `lines` strips trailing `\r` |
| Scoped arena | `scope a { ... }` | Saves `[a + 16]` cursor on entry; LIFO reset on fall-through, nested scopes, early `return`, `break`/`continue`, and `?`; under `-g` poisons freed payload with `0xDD` (0 B in `--release`) and warns on escaping `[]u8` slices |
| Nominal handles | `type Name = i64` | Zero-cost module-scoped handle types (`arena.Arena`, `list.List`, `flist.FList`, `strlist.StrList`, `strbuf.StrBuf`, `dict.Dict`); type-checked at calls, returns, assignments, `scope`, and `for ... in` (`0` literal remains valid) |
| Static UFCS Level A | `fn Type.method(self: Type, ...) [-> Type]` | `p.sum()`, `Point.sum(p)`, `q = p.move(...)` (copy), `p.move(...)` (lowers to `p = Point.move(p, ...)`); any field count `1..N` via stack `out_ptr` |
| Top-level `?` | `port = load_port("8080")?` | Unified `emit_try_prop()`: runs `scope`/`defer` cleanup; inside `fn` returns `Err`/`None`; at top level exits with `Err` code (or `1` when `rax == 0`) |

### Known Syntax Notes (Verified on `examples/core4_demo.core` & `core5_demo.core`)
- `print("...")` automatically appends a newline — omit trailing `\n`.
- `print("...{expr}...")` and `fmt(...)` support `f64` returns, `[]u8` slice returns, calls with string literals, comparisons, and bitwise operators directly while preserving JSON braces (`{"k":1}`).
- `for ... in list(l)` / `flist(l)` / `strlist(l)` / `dict(d)` takes the explicit collection wrapper (no hidden RTTI or boxing) and statically verifies the nominal handle type.

---

## Side-by-Side Comparisons: Core 4 vs Core 5 vs Python vs Java vs Rust

### 1. Parse Lines, Filter, Store Strings & Join (Zero-Copy vs Heap)

**STRATA Core 4 (explicit cursor + explicit `write_fd`):**
```core
a = arena.new(16384)
doc = "alpha\r\nbeta\ngamma\n"
names = strlist.make(a, 8, 128)
pos = 0
loop pos < doc.len {
    ln = string.next_line(doc, pos)
    if ln != "" and ln != "beta" { strlist.push(names, ln) }
    pos = string.next_line_end(doc, pos) + 1
}
sb = strbuf.from_arena(a, 128)
i = 0
loop i < strlist.count(names) {
    strbuf.push_str(sb, strlist.get(names, i))
    strbuf.push_byte(sb, 32)
    i += 1
}
strbuf.write_fd(sb, 1)
arena.destroy(a)
```

**STRATA Core 5 (`scope` + `for ... in` + zero-copy `slice()`):**
```core
a = arena.new(16384)
scope a {
    names = strlist.make(a, 8, 128)
    for ln in lines("alpha\r\nbeta\ngamma\n") {
        if ln == "beta" or ln == "" { continue }
        strlist.push(names, ln)
    }
    sb = strbuf.from_arena(a, 128)
    for s in strlist(names) {
        strbuf.push_str(sb, s)
        strbuf.push_byte(sb, 32)
    }
    joined = strbuf.slice(sb)
    print("{joined}")
}
arena.destroy(a)
```

**Python:**
```python
names = [ln for ln in "alpha\r\nbeta\ngamma\n".splitlines() if ln and ln != "beta"]
print(" ".join(names))
```

**Java (21+):**
```java
var names = "alpha\r\nbeta\ngamma\n".lines()
    .filter(ln -> !ln.isEmpty() && !ln.equals("beta"))
    .toList();
System.out.println(String.join(" ", names));
```

**Rust:**
```rust
let names: Vec<&str> = "alpha\r\nbeta\ngamma\n"
    .lines()
    .filter(|ln| !ln.is_empty() && *ln != "beta")
    .collect();
println!("{}", names.join(" "));
```

> **Takeaway:** Python/Java allocate a heap object per string; Rust uses `Vec<&str>` (zero-copy views) backed by the global allocator; STRATA Core 5 keeps **one explicit arena** with automatic `scope` rewind and zero heap calls.

---

### 2. Integer Lists, Float Lists & Tombstone-Safe Dict Iteration

**STRATA Core 4:**
```core
nums = list.make(a, 8)
list.push(nums, 30)
list.push(nums, 10)
list.push(nums, 20)
list.sort(nums)
slot = dict.next_slot(scores, -1)
dsum = 0
loop slot >= 0 {
    dsum = dsum + dict.slot_val(scores, slot)
    slot = dict.next_slot(scores, slot)
}
```

**STRATA Core 5:**
```core
nums = list.make(a, 8)
list.push(nums, 30)
list.push(nums, 10)
list.push(nums, 20)
list.sort(nums)
nsum = 0
for x in list(nums) { nsum = nsum + x }

dsum = 0
for k, v in dict(scores) { dsum = dsum + k * 1000 + v }
```

**Python:**
```python
nums = sorted([30, 10, 20])
nsum = sum(nums)
dsum = sum(k * 1000 + v for k, v in scores.items())
```

**Java:**
```java
var nums = new ArrayList<>(List.of(30, 10, 20));
Collections.sort(nums);
int nsum = nums.stream().mapToInt(Integer::intValue).sum();
long dsum = scores.entrySet().stream()
    .mapToLong(e -> e.getKey() * 1000L + e.getValue()).sum();
```

**Rust:**
```rust
let mut nums = vec![30i64, 10, 20];
nums.sort();
let nsum: i64 = nums.iter().sum();
let dsum: i64 = scores.iter().map(|(k, v)| k * 1000 + v).sum();
```

---

### 3. Error Handling (`Result`, `unwrap_or`, `expect`, Top-Level `?`)

**STRATA Core 4 / Core 5:**
```core
import std.string

fn load_port(raw: []u8) -> Result[i64, i64] {
    if raw == "" { return Err(1) }
    p = string.parse_i64(raw)
    if p <= 0 or p > 65535 { return Err(2) }
    return Ok(p)
}

p_ok  = expect(load_port("8080"), "invalid port")   # exits 101 + stderr on Err
p_fb  = unwrap_or(load_port("99999"), 3000)         # lazy fallback
p_err = unwrap_err(load_port(""))                   # returns 1 (or 0 on Ok)
port  = load_port("8080")?                          # Core 5 top-level ?: Err(e) -> exit(e)
```

**Python:**
```python
def load_port(raw: str) -> int:
    if not raw:
        raise ValueError("empty")
    p = int(raw)
    if not (0 < p <= 65535):
        raise ValueError("range")
    return p

port = load_port("8080")
```

**Java:**
```java
static int loadPort(String raw) {
    if (raw.isEmpty()) throw new IllegalArgumentException("empty");
    int p = Integer.parseInt(raw);
    if (p <= 0 || p > 65535) throw new IllegalArgumentException("range");
    return p;
}
```

**Rust:**
```rust
fn load_port(raw: &str) -> Result<i64, i64> {
    if raw.is_empty() { return Err(1); }
    let p: i64 = raw.parse().map_err(|_| 2)?;
    if !(1..=65535).contains(&p) { return Err(2); }
    Ok(p)
}

fn main() -> Result<(), i64> {
    let p_ok = load_port("8080").expect("invalid port");
    let p_fb = load_port("99999").unwrap_or(3000);
    let p_err = load_port("").unwrap_err();
    let port = load_port("8080")?;
    Ok(())
}
```

---

### 4. Value Types & Static Methods (UFCS Level A)

**STRATA Core 5 (no `class`, no `vtable`, no inheritance, no RAII):**
```core
struct Point {
    x: i64
    y: i64
}

fn Point.sum(self: Point) -> i64 { return self.x + self.y }

fn Point.move(self: Point, dx: i64, dy: i64) -> Point {
    self.x += dx
    self.y += dy
    return self
}

p = Point(3, 4)
q = p.move(10, 20)      # value copy: p stays (3, 4), q is (13, 24)
p.move(10, 20)          # lowers to: p = Point.move(p, 10, 20)
s = Point.sum(p)        # static call works identically to p.sum()
```

**Python:**
```python
@dataclass
class Point:
    x: int
    y: int
    def sum(self) -> int: return self.x + self.y
    def move(self, dx: int, dy: int) -> "Point":
        return Point(self.x + dx, self.y + dy)
```

**Java:**
```java
record Point(long x, long y) {
    long sum() { return x + y; }
    Point move(long dx, long dy) { return new Point(x + dx, y + dy); }
}
```

**Rust:**
```rust
#[derive(Clone, Copy)]
struct Point { x: i64, y: i64 }
impl Point {
    fn sum(self) -> i64 { self.x + self.y }
    fn moved(self, dx: i64, dy: i64) -> Self { Self { x: self.x + dx, y: self.y + dy } }
}
```

---

## Trade-Off Summary

| Dimension | STRATA Core 4 | STRATA Core 5 | Python | Java | Rust |
| --- | --- | --- | --- | --- | --- |
| Memory model | Explicit `arena`/stack | Explicit `arena` + `scope` | Refcount + cyclic GC | Tracing GC | Ownership / borrow checker |
| Hidden heap / boxing | None | None | Everywhere | Boxed generics (`Integer`) | Explicit (`Box`, `Vec`) |
| Typical binary / runtime | ~57 KB static ELF (no libc) | ~57 KB static ELF (no libc) | Interpreter + stdlib | JVM (~200+ MB) | Static/dynamic native (~300 KB–few MB) |
| OOP / polymorphism | None | Level A static UFCS only | Full dynamic classes | Full classes/interfaces | Traits + `dyn` vtables |
| Generics | Specialized (`list`/`flist`/`strlist`) | Specialized + `for ... in` wrappers | Dynamic | Type-erased | Monomorphized |
| Compile speed | Milliseconds (single-pass) | Milliseconds (single-pass) | N/A | Fast-moderate | Slowest (LLVM + borrowck) |
| Error model | `Result`/`Option`, `unwrap_or`, `expect` | Same + top-level `?` + `scope` unwind | Exceptions | Exceptions | `Result`/`Option` + `?` |
| Best fit | Zero-dep systems, tools, deterministic loops | Clean everyday scripts/CLI/apps without GC | Rapid prototyping | Large enterprise ecosystems | Large-scale safe systems software |
