# Core 6 & Core 7 Class-Syntax Examples (`build/strata-c67`)

These **9 runnable examples** demonstrate the native **Core 6 / Core 7** surface syntax (`class`, `value class`, `soa class`, `interface`, `@shared class`, `deinit`, `with`, `weak`, `borrow`, `@no_rc`, `??`, `fused`) lowered via the standalone `build/strata-c67` pass into strict **Core 5** before compiling with `build/stratac`.

They intentionally live under `examples/c67/` rather than `examples/levels/` because `tests/test_core_levels.sh` compiles every `examples/levels/core*.core` file directly with `stratac` (which natively handles `Core 5 → Core 0`).

| File | Demonstrates |
| --- | --- |
| `core6_classes.core` | `interface Shape`, `class Rect : Shape`, `class Square : Shape`, dynamic dispatch, LIFO `with` + `deinit`, `??` on `std.arena` |
| `core6_value_soa.core` | Header-free `value class Vec2` on a static buffer + `soa class Particle` table layout |
| `core6_bank_ledger.core` | Stateful `class Account` with guarded `deposit`/`withdraw`, `??` overdraft limit fallback, audit `deinit` |
| `core6_state_machine.core` | Encapsulated finite state machine (`class TrafficLight`) stepping through `RED`/`GREEN`/`YELLOW` with `with` RAII |
| `core6_plugin_pipeline.core` | Polymorphic 3-stage pipeline: `interface Filter` + `ClampFilter`, `ScaleFilter`, `OffsetFilter`, LIFO `321` teardown |
| `core6_ecs_game.core` | All three Core 6 class kinds together: `value class Vec2` + `soa class Bullet` + arena `class Player` |
| `core7_shared_arc.core` | `@shared class Node` (ABA-safe slab ARC), `with n = arc`, `weak(n)`, `@no_rc` + `borrow` |
| `core7_packet_fused.core` | `@shared class Packet` + `weak`/`borrow` combined with a zero-alloc `fused` pipeline |
| `core7_weak_graph.core` | Cycle-safe `@shared class GraphNode` with 3 `weak` fields (`prev`, `next`, `parent`) and LIFO `deinit` |

## Build & Run

```sh
make c67 core-level

for ex in core6_classes core6_value_soa core6_bank_ledger core6_state_machine \
          core6_plugin_pipeline core6_ecs_game core7_shared_arc core7_packet_fused \
          core7_weak_graph; do
  ./build/strata-c67 "examples/c67/${ex}.core" -o "/tmp/${ex}.c5.core"
  ./build/strata-core-level --max-core=5 "/tmp/${ex}.c5.core"
  ./build/stratac "/tmp/${ex}.c5.core" "/tmp/${ex}"
  "/tmp/${ex}"
done
```
