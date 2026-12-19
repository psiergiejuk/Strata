# STRATA

**STRATA** is a layered programming system designed to bridge high-level ergonomics and bare-metal hardware control without crossing language boundaries or paying FFI costs.

Instead of a monolithic compiler making a single leap from abstract syntax to machine code, STRATA lowers programs step-by-step through a canonical nanopass tower (**Core 4 → Core 3 → Core 2 → Core 1 → Core 0**), anchored by a single unified memory and type contract.

## Core Principles

- **One Memory Model, Zero Internal FFI:** Every layer shares the same physical data primitives (explicit `AoS`/`SoA` layouts, slices, allocators, and handles). High-level code and inline `core1` assembly operate on the exact same memory with zero marshalling.
- **Core 2 as the Portable Anchor:** Everything above Core 2 is hardware-independent; Core 1 and Core 0 target specific CPU architectures with predictable lowering.
- **No Global GC, No Borrow Checker:** Memory safety and predictability come from explicit allocators, scoped arenas, slot-map handles, optional local ARC, and compile-time contracts (`@no_alloc`, `@bounded_memory`).
- **Full Observability (`strata xray`):** Inspect the exact transformation of any function across every layer—from Core 4 source down to native registers and SIMD diagnostics.

## Current Status

Early experimental prototype (Python bootstrap targeting Linux x86-64 ELF64) built incrementally from `exit(42)` and `Hello World` upwards, backed by JSON IR schema validation, differential tests, and mutation testing.
