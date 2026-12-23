# Building 2D Games in STRATA (Zero-libc, `@no_alloc`)

This tutorial walks step-by-step from an empty `.core` file to a **deterministic 2D platformer simulation** with coyote time, jump buffering, easing/juice, ring-buffer particles, decaying camera shake, software frame snapshots, and a **64 B/instance GPU Vulkan SSBO layout** ready for Android `NativeActivity` or desktop Vulkan.

Everything in this guide compiles with **zero `libc`, zero GC, zero heap allocation (`@no_alloc`), and zero C/GLSL**.

> Need exact function signatures? See [STDLIB_REFERENCE.md](STDLIB_REFERENCE.md) (`std.game`, `std.physics2d`, `std.particles`, `std.tween`, `std.math`, `std.vec`, `std.gfx`, `std.audio`, `std.image`, `std.png`, `std.spirv`).
> Full runnable source for this tutorial: [`examples/game_platformer_demo.core`](../examples/game_platformer_demo.core).

---

## Architecture: How STRATA Separates Simulation & Rendering

| Layer | Module(s) | Cost / Target |
|---|---|---|
| **Loop, Input, Camera, Pool, GPU Packers** | `std.game` | `@no_alloc`, Linux / Windows / Android |
| **Collision & Platformer Controller** | `std.physics2d` | `@no_alloc`, byte tilemap + swept X/Y AABB |
| **Easing, Damping & Juice** | `std.tween` | `@no_alloc`, 13 curves + frame-rate-independent `damp` |
| **Particle Ring Buffer** | `std.particles` | `@no_alloc`, caller-backed pool, direct SSBO export |
| **Math, PRNG & Vectors** | `std.math`, `std.rand`, `std.vec` | `@no_alloc`, Cody-Waite trig, `Mat4`, quaternions |
| **Procedural SFX & Music** | `std.audio` | WAV export, oscillators, envelopes, mixing |
| **Sprites & Headless Previews** | `std.image`, `std.png`, `std.gfx` | PNG encode/decode, XRGB8888 canvas, PPM snapshots |
| **GPU 2D Instanced Rendering** | `std.spirv` + `examples/android_ui/native_vulkan.core` | SPIR-V 1.3 `TRIANGLE_STRIP`, 0 VBO, 64 B SSBO |

### Four STRATA Syntax Rules to Remember

1. **Cross-module constants are getter functions**, not `mod.CONST`: write `game.btn_jump()`, `physics2d.hit_ground()`, `tween.curve_back_out()` (same convention as `math.pi()`).
2. **Float constants use zero-arg `fn` getters**, not `const X = 16.0`: `stratac` stores float `const` values as raw IEEE-754 `i64` bits. Write `fn tile_sz() -> f64 = 16.0` (and keep `const` for integers only).
3. **Function declarations stay on a single line**: put all parameters on the `fn name(...)` line.
4. **Boolean operators, casts & strings**: use `and` / `or` (not `&&` / `||`), `i64(x)` / `f64(x)` (not `as`), avoid semicolons (`;`), avoid `if ... else ...` expressions returning strings, and keep `{expr}` string interpolation inside `print(...)` (format text into a byte `buf` for `image.draw_text`).

> **Complete playable games:**
> - [`examples/strata_hop.core`](../examples/strata_hop.core) — 2D platformer with 6 bobbing coins, 2 patrolling slimes (stomp + knockback/invulnerability), goal flag, `STAGE CLEAR!` / `GAME OVER` banners, 2× RGBA8 PNG keyframes (`std.image` + `std.png`), procedural WAV SFX (`std.audio`), and interactive terminal play (`--play`).
> - [`examples/breakout_2d.core`](../examples/breakout_2d.core) — native Linux Wayland (`std.wayland` + `std.gfx` XRGB8888, 60 FPS continuous keyboard via `wayland.held_key()` + mouse tracking) & headless-testable 2D Breakout arcade game with SoA SIMD `bricks` table and `gui_test` pixel/hash verification.

---

## Step 1: Allocate Explicit Fixed Buffers (Zero Heap)

Every game subsystem takes caller-owned memory (`buf name[N]`), so frame memory usage is 100% static and predictable:

```strata
import std.game
import std.physics2d
import std.particles
import std.tween
import std.math
import std.sys
import std.gfx

const MAP_W    = 20
const MAP_H    = 12
const VIEW_W_I = 320
const VIEW_H_I = 192
const MAX_PART = 32

fn tile_sz() -> f64 = 16.0
fn view_w() -> f64 = 320.0
fn view_h() -> f64 = 192.0
fn fixed_dt() -> f64 = 0.0166666666666667   # 60 Hz simulation step

buf g_map[240]      # 20 * 12 bytes (0 = empty, non-zero = solid)
buf g_body[64]      # PlatBody: 8 x f64 [x, y, w, h, vx, vy, coyote, jump_buf]
buf g_cfg[64]       # PlatCfg:  8 x f64 tuning parameters
buf g_clk[32]       # Clock:    [fixed_dt, max_dt, accum, alpha]
buf g_inp[16]       # Input:    [prev_mask, curr_mask]
buf g_cam[88]       # Camera:   position, viewport, world bounds, shake state
buf g_phdr[16]      # Particle ring header: [cap, cursor]
buf g_ppool[3072]   # 32 particles * 96 B/particle
buf g_ssbo[4096]    # 64 GPU instances * 64 B/instance (Vulkan SSBO ABI)
```

Initialize every buffer once at startup:

```strata
mp    = sys.slice_ptr(g_map[0..240])
bp    = sys.slice_ptr(g_body[0..64])
cp    = sys.slice_ptr(g_cfg[0..64])
clkp  = sys.slice_ptr(g_clk[0..32])
inpp  = sys.slice_ptr(g_inp[0..16])
camp  = sys.slice_ptr(g_cam[0..88])
phdr  = sys.slice_ptr(g_phdr[0..16])
ppool = sys.slice_ptr(g_ppool[0..3072])
ssbo  = sys.slice_ptr(g_ssbo[0..4096])

physics2d.plat_cfg_default(cp)
physics2d.plat_init(bp, 32.0, 120.0, 12.0, 20.0)
game.clock_init(clkp, fixed_dt(), 0.05)   # clamps frame spikes to 50 ms
game.input_init(inpp)
game.cam_init(camp, view_w(), view_h(), f64(MAP_W) * tile_sz(), f64(MAP_H) * tile_sz())
particles.init(phdr, ppool, MAX_PART)
```

---

## Step 2: Build a Byte Tilemap

Row-major byte arrays keep level data tiny and cache-friendly:

```strata
fn build_level() {
    for i in 0..(MAP_W * MAP_H) { g_map[i] = 0 }
    for x in 0..MAP_W {
        g_map[10 * MAP_W + x] = 1   # solid ground
        g_map[11 * MAP_W + x] = 1
    }
    for y in 0..MAP_H {
        g_map[y * MAP_W + 0] = 1            # left wall
        g_map[y * MAP_W + (MAP_W - 1)] = 1  # right wall
    }
    for x in 5..9   { g_map[8 * MAP_W + x] = 1 }  # ledge 1
    for x in 11..15 { g_map[6 * MAP_W + x] = 1 }  # ledge 2
}
```

---

## Step 3: Fixed-Timestep Loop + Edge-Triggered Input + Physics

A fixed-timestep accumulator decouples physics determinism from display refresh rate (`60`, `90`, `120`, `144 Hz`):

```strata
fn rd_f64(ptr: i64, idx: i64) -> f64 = f64_from_bits(__mem_ld64(ptr + idx * 8))

# Inside your frame loop (replace raw_mask with Wayland / Win32 / Android touch input):
game.input_update(inpp, raw_mask)
game.clock_push(clkp, frame_dt)

loop game.clock_step(clkp) == 1 {
    move_x = 0.0
    if game.input_held(inpp, game.btn_left()) == 1  { move_x = move_x - 1.0 }
    if game.input_held(inpp, game.btn_right()) == 1 { move_x = move_x + 1.0 }

    jh = game.input_held(inpp, game.btn_jump())
    jp = game.input_pressed(inpp, game.btn_jump())

    hits = physics2d.plat_step(bp, cp, mp, MAP_W, MAP_H, tile_sz(), fixed_dt(), move_x, jh, jp)
    on_ground = 0
    if (hits & physics2d.hit_ground()) != 0 { on_ground = 1 }

    # Jump dust burst
    if jp == 1 {
        particles.burst(phdr, ppool, 6, rd_f64(bp, 0) + 6.0, rd_f64(bp, 1) + 20.0,
                        25.0, 70.0, 0.35, 5.0, 0.5, 1.0, 0.85, 0.4)
    }

    # Landing juice: damped camera shake + dust puff
    if on_ground == 1 and was_ground == 0 {
        game.cam_shake(camp, 3.5, 12.0)
        particles.burst(phdr, ppool, 8, rd_f64(bp, 0) + 6.0, rd_f64(bp, 1) + 20.0,
                        20.0, 60.0, 0.4, 4.0, 0.4, 0.9, 0.95, 1.0)
    }
    was_ground = on_ground

    _alive = particles.step(phdr, ppool, fixed_dt(), 240.0, 1.5)
    game.cam_follow(camp, rd_f64(bp, 0) + 6.0, rd_f64(bp, 1) + 10.0, 8.0, fixed_dt())
}
```

### Why `plat_step` Feels Good Out of the Box

- **Coyote time (`0.11 s`)**: player can still jump right after stepping off a ledge.
- **Jump buffering (`0.12 s`)**: pressing jump slightly before landing triggers automatically on touchdown.
- **Variable jump height**: releasing jump mid-ascent trims upward velocity (`* 0.85`) for crisp short hops vs full jumps.
- **Separate X then Y tile sweep**: prevents corner-snagging on flat tile seams.

---

## Step 4: Add Easing & Juice with `std.tween`

Use `std.tween` for squash-and-stretch, popup badges, health bar smoothing, and UI transitions:

```strata
# Frame-rate-independent smooth bar follow
hud_hp = tween.damp(hud_hp, real_hp, 10.0, fixed_dt())

# Overshoot pop-in scale when collecting a coin (t in 0.0..1.0)
scale = tween.back_out(anim_t)

# Generic dispatcher (curves 0..12)
y = tween.lerp(start_y, end_y, tween.eval(tween.curve_bounce_out(), anim_t))
```

---

## Step 5: Pack One GPU Instanced Batch (64 B per Entity)

STRATA's GPU 2D shaders avoid vertex buffers completely (`0 VBO`, `TRIANGLE_STRIP`, 4 verts/instance). Both shaders read a `NonWritable` SSBO at `set=0, binding=0` with **64 bytes (`16 × f32`) per instance**:

### Option A — SDF Rounded Rects & Particles (`emit_ui_batch_vert` / `emit_ui_batch_frag`)

```strata
inst_n = 0
px = game.cam_screen_x(camp, rd_f64(bp, 0) + 6.0)
py = game.cam_screen_y(camp, rd_f64(bp, 1) + 10.0)

# Player capsule
game.pack_ui_rect(ssbo, inst_n, px, py, 6.0, 10.0, 3.0, 1.0,
                  0.98, 0.45, 0.25, 1.0,   # fill RGBA
                  1.0, 1.0, 1.0, 1.0)      # border RGBA
inst_n = inst_n + 1

# Append all alive particles in the exact same 64 B SSBO buffer
part_n = particles.emit_batch_instances(phdr, ppool, rd_f64(camp, 0), rd_f64(camp, 1),
                                        ssbo + inst_n * 64, 32)
inst_n = inst_n + part_n
# Vulkan draw call: vkCmdDraw(cmd, 4, inst_n, 0, 0) with push constants [view_w, view_h]
```

### Option B — Textured, Rotated Sprites (`emit_sprite_uv_vert` / `emit_sprite_uv_frag`)

```strata
# set=0 binding=0: SSBO (64 B/sprite)
# set=0 binding=1: combined image sampler (OpTypeSampledImage 2D)
game.pack_sprite_uv(ssbo, 0, px, py, 16.0, 16.0,
                    0.0, 0.0, 0.25, 0.25,  # UV atlas tile
                    1.0, 1.0, 1.0, 1.0,    # RGBA tint
                    0.35, 0.0)             # angle_rad, flags
```

---

## Step 6: Headless Rendering & Deterministic Testing

You can render any frame headless to a PPM image (`std.gfx`) and run deterministic gameplay tests with `./build/strata test`:

```strata
_g = gfx.init(320, 192, 1)
_c = gfx.fill_rect(0, 0, 320, 192, 0x161B2E)
_p = gfx.fill_rect(i64(px) - 6, i64(py) - 10, 12, 20, 0xFA7340)
_t = gfx.draw_str(20, 12, "STRATA 2D DEMO", 0xE6EEF8, 1)
_s = gfx.save_ppm("/tmp/frame.ppm")
```

Run the demo and all 4 game stdlib test suites:

```bash
./build/strata run examples/game_platformer_demo.core
./build/strata test tests/std/test_tween.core
./build/strata test tests/std/test_physics2d.core
./build/strata test tests/std/test_particles.core
./build/strata test tests/std/test_game.core
```

*(Note: `std.gfx.save_ppm` writes a binary P6 PPM matching the active `w×h` dimensions initialized by `gfx.init(w, h, scale)`. For compact PNG sprite/screenshot export, use `std.image.save_png(img, path)` — which wraps `std.png.write_rgba_png(fd, w, h, rgba_ptr)`. Also note `strata run` does not currently forward runtime CLI flags such as `--play`, `--no-files`, or `--out-dir` to the compiled program; compile with `./build/stratac <file> <out>` and invoke `<out>` directly when passing runtime arguments.)*

---

## Step 7: Add Procedural Audio & Run on Android Vulkan

- **Sound effects (`std.audio`)**: synthesize jump sweeps, coin chimes, and hit thuds into caller-owned PCM buffers and save as WAV (`save_wav` / `save_wav24`).
- **Android Hardware Vulkan (`arm64-v8a`)**: build the live 6-widget alpha-blended SSBO instanced `NativeActivity` shared library (0 VBO, `emit_ui_batch_vert` + `emit_ui_batch_frag`) with:

```bash
./examples/android_ui/build_app.sh --vulkan
# Produces build/libstrata_vulkan.so (64 KB PT_LOAD alignment, zero libc/NDK/GLSL/Java)
```

See [ANDROID_VULKAN.md](ANDROID_VULKAN.md) for APK packaging (`zipalign -P 16`), descriptor set bindings, and CI validation (`spirv-val` + Mesa Lavapipe).
