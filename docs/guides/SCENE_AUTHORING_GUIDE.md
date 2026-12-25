# Procedural Scene, Physics & Audio Authoring Guide

> **Navigation:** [README](../../README.md) · [API Reference](../API_REFERENCE.md) · [Quick Start](QUICKSTART.md) · [Cleaning Pass Guide](CLEANING_PASS_AND_QUALITY_GUIDE.md)

This guide shows how to design new **frame-pure, broadcast-clean** animations and synchronized audio inside `lab/engine/` (Python) and `lab/rust_engine/src/` (Rust).

---

## 1. The Golden Rule: Think in Pure Functions of `t`

Never write:
```python
# BAD: breaks random access, parallel sharding, and determinism!
x += velocity * dt
```

Always write:
```python
# GOOD: frame-pure evaluation from timestamp t
t = frame_idx / fps
x = start_x + (target_x - start_x) * spring_damped(t, stiffness=110.0, damping=13.5)
```

Every property—position, radius, angle, glow intensity, fade envelope, audio phase—must be evaluated directly from `t` (or integer sample index `k`).

---

## 2. Coordinate & Color Conventions

- **Pixel center sampling:** Sample pixel `(x, y)` at `(x + 0.5, y + 0.5)` so shapes stay centered symmetrically regardless of even/odd dimensions.
- **Scale relative to `min_dim = min(width, height)`:** Define radii, stroke widths, glow sigmas, and grid spacing as fractions of `min_dim` so your scene looks identical at `320×180`, `640×360`, and `1920×1080`.
- **Top-down working space:** Inside `render_subframe`, `y = 0` is the **top** of the screen. `encode_bgr24_bottom_up` automatically flips scanlines to bottom-up `BGR24` during final packing.
- **Linear HDR colors:** Always convert hex/sRGB colors once with `srgb_to_linear(c)` before writing to `LinearFrameBuffer`. Values `> 1.0` are welcome—ACES Filmic tone mapping handles highlight roll-off cleanly.

---

## 3. Adding New SDF Shapes & Smooth-Min CSG

Combine existing primitives from `sdf.py` / `sdf.rs`:

```python
# Union: sharp join
d_union = min(d_a, d_b)

# Subtraction: cut shape B out of A
d_cut = max(d_a, -d_b)

# Smooth-min (liquid organic blending with blend radius k)
def smin(a: float, b: float, k: float = 12.0) -> float:
    h = clamp(0.5 + 0.5 * (b - a) / k, 0.0, 1.0)
    return lerp(b, a, h) - k * h * (1.0 - h)
```

**Bounding-box clipping tip:** Always compute a tight pixel bounding box `(x0..x1, y0..y1)` around each shape's `radius + glow_max`. Never loop over all `width * height` pixels for a small satellite!

---

## 4. Tuning Analytical Damped Springs

`spring_damped(t, stiffness, damping, mass=1.0)` solves $m\ddot{x} + c\dot{x} + kx = 0$ analytically:

| Feel | `stiffness` | `damping` | Damping Ratio $\zeta$ | Visual Character |
| :--- | :---: | :---: | :---: | :--- |
| Snappy UI pop | `180` | `15` | `0.56` | Energetic, ~12% overshoot |
| Smooth editorial | `110` | `13.5` | `0.64` | Confident, ~7% overshoot *(default)* |
| Critically damped | `140` | `23.66` | `1.00` | Fastest settle, **zero** overshoot |
| Heavy cinematic | `45` | `16` | `1.19` | Slow, deliberate overdamped glide |

*(Avoid collapsing Frame 0 to radius `0.0`: blend `0.18 + 0.82 * spring_damped(t)` so the viewer sees a balanced frame immediately at `t = 0`.)*

---

## 5. Locking Audio to Visual Motion

Both `scene` and `audio` share `BEAT_HZ = 2.0` (120 BPM). To trigger a new visual pulse whenever a sound plays:
1. Define the event timestamp list or beat frequency in a shared constant (e.g., `BEAT_HZ`).
2. Drive visual envelope with `exp(-((t * BEAT_HZ) % 1.0) * decay)`.
3. Drive audio kick/pluck with the exact same `beat_t = ((t * BEAT_HZ) % 1.0) / BEAT_HZ`.
4. Always use `k = start_sample_idx + i; t = k / sample_rate` so waveform phase is mathematically continuous across frame chunks.
5. Pass final stereo signal through `math.tanh(...) * 29000.0` (soft limiter leaving headroom below `32767`).

---

## 6. Checklist Before Mirroring to Rust

1. Prototype your scene change in `lab/engine/scene.py` and test quickly at `320×180`.
2. Verify frame purity with `python lab/verify_avi.py`.
3. Port the exact formulas and constants to `lab/rust_engine/src/scene.rs` (remember `f32` literals).
4. Build and visually inspect keyframes from the HD Rust output (`640×360`, `4×` motion blur).
