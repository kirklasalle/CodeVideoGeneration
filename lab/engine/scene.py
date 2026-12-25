"""
Cleaned Procedural Scene Renderer (Frame-Pure)
==============================================
Upgrades from v1:
  - Analytical sub-pixel antialiased coordinate grid with radial spotlight mask.
  - Compact C1 smooth-zero glow kernels (zero rectangular halo cutoffs).
  - Non-singular spring intro + gentle ease fade-in/out.
  - Elevated orbital composition with generous clearance above the bottom HUD.
  - Subtle elliptical orbit path guides & tapering angular motion trails.
  - Pseudo-3D Lambertian + Phong specular + rim-lit shading on SDF spheres.
  - Smoothly rotating beveled center emblem with crisp inner stroke.
  - Refined bottom progress pill with beat ticks and glowing playhead dot.
  - 180-degree shutter-angle temporal supersampling in linear HDR light.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Tuple

from .color import srgb_to_linear
from .framebuffer import LinearFrameBuffer
from .math_easing import clamp, ease_in_out_cubic, lerp, rotate_2d, smoothstep, spring_damped
from .postprocess import encode_bgr24_bottom_up
from .sdf import sd_circle, sd_ellipse_approx, sd_rounded_box, sd_segment, smooth_glow_kernel

BEAT_HZ = 2.0  # 120 BPM master clock shared with stereo audio synthesizer
ORBIT_ECCENTRICITY_X = 1.24
ORBIT_ECCENTRICITY_Y = 0.70

SATELLITES: Tuple[Tuple[float, float, float, float, Tuple[float, float, float]], ...] = (
    # (speed_rad_s, phase_offset, orbit_scale, size_scale, srgb_color)
    (1.45, 0.25, 0.34, 0.052, (0.98, 0.46, 0.30)),   # Warm coral
    (-1.05, 2.34, 0.27, 0.042, (0.66, 0.50, 0.99)),  # Soft violet
    (2.05, 4.42, 0.40, 0.035, (0.28, 0.90, 0.68)),   # Crisp mint
)


@dataclass(frozen=True)
class SceneConfig:
    width: int = 640
    height: int = 360
    fps: float = 30.0
    total_frames: int = 120
    motion_blur_samples: int = 1


def _shade_sphere(
    px: float,
    py: float,
    cx: float,
    cy: float,
    r: float,
    base_col: Tuple[float, float, float],
) -> Tuple[float, float, float]:
    """Pseudo-3D Lambertian + Blinn-Phong specular + Fresnel rim lighting."""
    nx = (px - cx) / max(r, 1e-5)
    ny = (py - cy) / max(r, 1e-5)
    r2 = nx * nx + ny * ny
    nz = math.sqrt(max(0.0, 1.0 - r2))

    # Key light from upper-left front
    lx, ly, lz = -0.52, -0.56, 0.646
    ndotl = max(0.0, nx * lx + ny * ly + nz * lz)

    # Halfway vector for Blinn-Phong specular (view = (0, 0, 1))
    hx, hy, hz = lx, ly, lz + 1.0
    h_len = math.hypot(hx, hy, hz)
    ndoth = max(0.0, (nx * hx + ny * hy + nz * hz) / max(h_len, 1e-5))
    spec = (ndoth ** 28.0) * 1.15

    # Soft cool rim highlight near grazing angles
    rim = ((1.0 - nz) ** 2.6) * 0.45

    ambient = 0.24
    lit = ambient + 0.88 * ndotl
    return (
        base_col[0] * lit + spec + rim * 0.55,
        base_col[1] * lit + spec + rim * 0.78,
        base_col[2] * lit + spec + rim * 1.05,
    )


def render_subframe(t: float, duration: float, width: int, height: int) -> LinearFrameBuffer:
    """Render one frame-pure instant `t` into a linear-light HDR framebuffer."""
    fb = LinearFrameBuffer(width, height)
    r_buf, g_buf, b_buf = fb.r, fb.g, fb.b

    progress = clamp(t / max(duration, 1e-6), 0.0, 1.0)
    beat_phase = (t * BEAT_HZ) % 1.0
    pulse = math.exp(-beat_phase * 5.2)

    # Smooth non-singular intro spring and fade envelope
    intro = 0.18 + 0.82 * spring_damped(t, stiffness=110.0, damping=13.5)
    fade_in = smoothstep(0.0, 0.25, t)
    fade_out = smoothstep(duration, max(duration - 0.28, 0.0), t) if duration > 0.6 else 1.0
    master_alpha = fade_in * fade_out

    # Elevated orbital center leaves crisp room above bottom HUD pill
    cx = width * 0.5
    cy = height * 0.46
    min_dim = min(width, height)
    inv_diag = 1.0 / max(math.hypot(cx, cy), 1.0)

    # ------------------------------------------------------------------
    # Layer 1: Smooth radial backdrop + analytical sub-pixel AA grid
    # ------------------------------------------------------------------
    grid_step = max(min_dim * 0.125, 16.0)
    grid_drift_x = t * min_dim * 0.11
    grid_drift_y = t * min_dim * 0.055
    aa_half = 0.75

    bg_inner = (srgb_to_linear(0.075), srgb_to_linear(0.135), srgb_to_linear(0.285))
    bg_outer = (srgb_to_linear(0.018), srgb_to_linear(0.028), srgb_to_linear(0.072))

    # Precompute smooth grid line coverage across X once per frame
    gx_cov = [0.0] * width
    for x in range(width):
        px_g = ((x + 0.5 + grid_drift_x) % grid_step) - grid_step * 0.5
        d_gx = abs(abs(px_g) - grid_step * 0.5)
        gx_cov[x] = 1.0 - smoothstep(0.0, aa_half, d_gx - 0.25)

    for y in range(height):
        row_off = y * width
        py = y + 0.5
        dy = py - cy
        py_g = ((py + grid_drift_y) % grid_step) - grid_step * 0.5
        d_gy = abs(abs(py_g) - grid_step * 0.5)
        gy_c = 1.0 - smoothstep(0.0, aa_half, d_gy - 0.25)

        for x in range(width):
            dx = (x + 0.5) - cx
            dist_norm = math.hypot(dx, dy) * inv_diag
            rad = 1.0 - smoothstep(0.0, 1.05, dist_norm)

            r = bg_outer[0] + (bg_inner[0] - bg_outer[0]) * rad
            g = bg_outer[1] + (bg_inner[1] - bg_outer[1]) * rad
            b = bg_outer[2] + (bg_inner[2] - bg_outer[2]) * rad

            # Union of smooth X/Y grid coverage masked by soft radial spotlight
            gc = max(gx_cov[x], gy_c)
            if gc > 0.0:
                spot = smoothstep(1.05, 0.15, dist_norm)
                g_strength = gc * spot * 0.032
                r += g_strength * 0.45
                g += g_strength * 0.85
                b += g_strength * 1.35

            idx = row_off + x
            r_buf[idx] = r
            g_buf[idx] = g
            b_buf[idx] = b

    ring_col = (srgb_to_linear(0.24), srgb_to_linear(0.76), srgb_to_linear(0.99))

    # ------------------------------------------------------------------
    # Layer 2: Faint elliptical orbital path guides (analytical AA)
    # ------------------------------------------------------------------
    for _, _, orbit_scale, _, srgb_col in SATELLITES:
        rx = min_dim * orbit_scale * intro * ORBIT_ECCENTRICITY_X
        ry = min_dim * orbit_scale * intro * ORBIT_ECCENTRICITY_Y
        if rx < 2.0 or ry < 2.0:
            continue
        col = (srgb_to_linear(srgb_col[0]), srgb_to_linear(srgb_col[1]), srgb_to_linear(srgb_col[2]))
        pad = 3
        x0 = max(0, int(cx - rx - pad))
        x1 = min(width, int(cx + rx + pad) + 1)
        y0 = max(0, int(cy - ry - pad))
        y1 = min(height, int(cy + ry + pad) + 1)
        for y in range(y0, y1):
            row_off = y * width
            py = y + 0.5
            for x in range(x0, x1):
                de = abs(sd_ellipse_approx(x + 0.5, py, cx, cy, rx, ry)) - 0.45
                if de < 1.1:
                    cov = (1.0 - smoothstep(-0.6, 0.85, de)) * 0.09 * master_alpha
                    fb.blend_additive(row_off + x, col[0], col[1], col[2], cov)

    # ------------------------------------------------------------------
    # Layer 3: Central glowing SDF ring with C1 compact smooth-zero halo
    # ------------------------------------------------------------------
    ring_radius = min_dim * (0.205 * intro + 0.022 * pulse)
    ring_thick = max(min_dim * 0.013, 1.5)
    glow_max = min_dim * 0.16 + 6.0
    glow_sigma = min_dim * 0.048
    glow_int = (0.34 + 0.36 * pulse) * master_alpha

    x0 = max(0, int(cx - ring_radius - ring_thick - glow_max))
    x1 = min(width, int(cx + ring_radius + ring_thick + glow_max) + 1)
    y0 = max(0, int(cy - ring_radius - ring_thick - glow_max))
    y1 = min(height, int(cy + ring_radius + ring_thick + glow_max) + 1)

    for y in range(y0, y1):
        row_off = y * width
        py = y + 0.5
        for x in range(x0, x1):
            d_ring = abs(sd_circle(x + 0.5, py, cx, cy, ring_radius)) - ring_thick
            idx = row_off + x
            if d_ring < glow_max:
                halo = smooth_glow_kernel(d_ring, glow_sigma, glow_max) * glow_int
                if halo > 0.0:
                    fb.blend_additive(idx, ring_col[0], ring_col[1], ring_col[2], halo)
            cov = 1.0 - smoothstep(-0.65, 0.65, d_ring)
            if cov > 0.0:
                fb.blend_over(idx, 0.88, 0.97, 1.08, cov * 0.94 * master_alpha)

    # ------------------------------------------------------------------
    # Layer 4: Orbiting shaded SDF spheres with tapering motion trails
    # ------------------------------------------------------------------
    trail_steps = 10
    trail_span_s = 0.24

    for speed, phase, orbit_scale, size_scale, srgb_col in SATELLITES:
        col = (srgb_to_linear(srgb_col[0]), srgb_to_linear(srgb_col[1]), srgb_to_linear(srgb_col[2]))
        orbit_r = min_dim * orbit_scale * intro
        rx = orbit_r * ORBIT_ECCENTRICITY_X
        ry = orbit_r * ORBIT_ECCENTRICITY_Y

        angle = phase + t * speed
        sx = cx + math.cos(angle) * rx
        sy = cy + math.sin(angle) * ry
        sat_r = max(min_dim * size_scale * (0.90 + 0.14 * pulse) * (0.6 + 0.4 * intro), 3.0)

        # Tapering angular motion trail behind each satellite
        prev_x, prev_y = sx, sy
        for step in range(1, trail_steps + 1):
            frac = step / trail_steps
            ta = phase + (t - frac * trail_span_s) * speed
            tx = cx + math.cos(ta) * rx
            ty = cy + math.sin(ta) * ry
            seg_half = sat_r * (1.0 - frac) * 0.55 + 0.4
            pad = seg_half + 2.0
            lx0 = max(0, int(min(prev_x, tx) - pad))
            lx1 = min(width, int(max(prev_x, tx) + pad) + 1)
            ly0 = max(0, int(min(prev_y, ty) - pad))
            ly1 = min(height, int(max(prev_y, ty) + pad) + 1)
            fade = ((1.0 - frac) ** 2.0) * 0.34 * master_alpha
            for y in range(ly0, ly1):
                row_off = y * width
                py = y + 0.5
                for x in range(lx0, lx1):
                    ds = sd_segment(x + 0.5, py, prev_x, prev_y, tx, ty) - seg_half
                    if ds < 1.1:
                        a = (1.0 - smoothstep(-0.6, 0.9, ds)) * fade
                        fb.blend_additive(row_off + x, col[0], col[1], col[2], a)
            prev_x, prev_y = tx, ty

        # Subtle tether segment to center emblem
        lx0 = max(0, int(min(cx, sx) - 3))
        lx1 = min(width, int(max(cx, sx) + 3) + 1)
        ly0 = max(0, int(min(cy, sy) - 3))
        ly1 = min(height, int(max(cy, sy) + 3) + 1)
        for y in range(ly0, ly1):
            row_off = y * width
            py = y + 0.5
            for x in range(lx0, lx1):
                ds = sd_segment(x + 0.5, py, cx, cy, sx, sy) - 0.5
                if ds < 1.1:
                    a = (1.0 - smoothstep(-0.6, 0.9, ds)) * 0.14 * master_alpha
                    fb.blend_additive(row_off + x, col[0], col[1], col[2], a)

        # Compact C1 smooth-zero glow + pseudo-3D lit sphere
        sat_glow_max = sat_r * 3.4 + 4.0
        sat_glow_sigma = sat_r * 0.95
        bx0 = max(0, int(sx - sat_r - sat_glow_max))
        bx1 = min(width, int(sx + sat_r + sat_glow_max) + 1)
        by0 = max(0, int(sy - sat_r - sat_glow_max))
        by1 = min(height, int(sy + sat_r + sat_glow_max) + 1)

        for y in range(by0, by1):
            row_off = y * width
            py = y + 0.5
            for x in range(bx0, bx1):
                px = x + 0.5
                dc = sd_circle(px, py, sx, sy, sat_r)
                idx = row_off + x
                if dc < sat_glow_max:
                    glow = smooth_glow_kernel(dc, sat_glow_sigma, sat_glow_max) * (0.48 + 0.28 * pulse) * master_alpha
                    if glow > 0.0:
                        fb.blend_additive(idx, col[0], col[1], col[2], glow)
                cov = 1.0 - smoothstep(-0.65, 0.65, dc)
                if cov > 0.0:
                    sr, sg, sb = _shade_sphere(px, py, sx, sy, sat_r, col)
                    fb.blend_over(idx, sr, sg, sb, cov * master_alpha)

    # ------------------------------------------------------------------
    # Layer 5: Rotating beveled center emblem with subtle inner stroke
    # ------------------------------------------------------------------
    emblem_angle = t * 0.55 + math.sin(t * math.pi * BEAT_HZ * 0.5) * 0.08
    box_half = max(min_dim * (0.056 + 0.011 * pulse) * (0.35 + 0.65 * ease_in_out_cubic(min(t * 1.8, 1.0))), 2.5)
    box_corner = box_half * 0.34
    emblem_glow_max = box_half * 2.2 + 4.0
    box_pad = int(box_half * 1.45 + emblem_glow_max) + 2

    bx0 = max(0, int(cx - box_pad))
    bx1 = min(width, int(cx + box_pad) + 1)
    by0 = max(0, int(cy - box_pad))
    by1 = min(height, int(cy + box_pad) + 1)
    emblem_base = (srgb_to_linear(0.92), srgb_to_linear(0.96), srgb_to_linear(1.0))

    for y in range(by0, by1):
        row_off = y * width
        dy = (y + 0.5) - cy
        for x in range(bx0, bx1):
            dx = (x + 0.5) - cx
            rx_p, ry_p = rotate_2d(dx, dy, -emblem_angle)
            db = sd_rounded_box(rx_p, ry_p, 0.0, 0.0, box_half, box_half, box_corner)
            idx = row_off + x
            if db < emblem_glow_max:
                g_e = smooth_glow_kernel(db, box_half * 0.7, emblem_glow_max) * 0.25 * master_alpha
                if g_e > 0.0:
                    fb.blend_additive(idx, ring_col[0], ring_col[1], ring_col[2], g_e)
            cov = 1.0 - smoothstep(-0.6, 0.6, db)
            if cov > 0.0:
                # Subtle top-left bevel sheen + inner border stroke
                sheen = clamp(0.88 - (rx_p + ry_p) / max(box_half * 4.5, 1.0), 0.65, 1.2)
                inner_d = abs(db + box_half * 0.22) - max(box_half * 0.06, 0.6)
                stroke = 1.0 - smoothstep(-0.5, 0.5, inner_d)
                er = lerp(emblem_base[0] * sheen, ring_col[0] * 0.9, stroke * 0.55)
                eg = lerp(emblem_base[1] * sheen, ring_col[1] * 0.9, stroke * 0.55)
                eb = lerp(emblem_base[2] * sheen, ring_col[2] * 0.9, stroke * 0.55)
                fb.blend_over(idx, er, eg, eb, cov * master_alpha)

    # ------------------------------------------------------------------
    # Layer 6: Refined bottom progress pill + beat ticks + playhead dot
    # ------------------------------------------------------------------
    bar_margin_x = width * 0.09
    bar_w = width - 2.0 * bar_margin_x
    bar_h = max(height * 0.024, 4.0)
    bar_cy = height - max(height * 0.085, 14.0)
    track_col = (srgb_to_linear(0.14), srgb_to_linear(0.20), srgb_to_linear(0.32))
    fill_w = max(bar_w * progress, 0.0)
    head_x = bar_margin_x + fill_w
    head_r = bar_h * 0.95

    by0 = max(0, int(bar_cy - head_r * 3.2 - 3))
    by1 = min(height, int(bar_cy + head_r * 3.2 + 3) + 1)
    bx0 = max(0, int(bar_margin_x - head_r * 3.2 - 3))
    bx1 = min(width, int(bar_margin_x + bar_w + head_r * 3.2 + 3) + 1)

    num_beats = max(int(round(duration * BEAT_HZ)), 1)
    for y in range(by0, by1):
        row_off = y * width
        py = y + 0.5
        for x in range(bx0, bx1):
            px = x + 0.5
            idx = row_off + x
            dt = sd_rounded_box(px, py, cx, bar_cy, bar_w * 0.5, bar_h * 0.5, bar_h * 0.5)
            if dt < 1.2:
                cov = 1.0 - smoothstep(-0.55, 0.65, dt)
                fb.blend_over(idx, track_col[0], track_col[1], track_col[2], cov * 0.85 * master_alpha)
                # Subtle specular top rim highlight
                rim = smoothstep(-0.3, -1.6, py - (bar_cy - bar_h * 0.45)) * cov
                fb.blend_additive(idx, 0.35, 0.48, 0.68, rim * 0.14 * master_alpha)

            if fill_w > 0.5:
                df = sd_rounded_box(
                    px, py,
                    bar_margin_x + fill_w * 0.5, bar_cy,
                    fill_w * 0.5, bar_h * 0.5, bar_h * 0.5,
                )
                if df < 1.0:
                    cov_f = 1.0 - smoothstep(-0.55, 0.55, df)
                    fb.blend_over(idx, ring_col[0], ring_col[1], ring_col[2], cov_f * master_alpha)

            # Subtle beat tick marks along track
            for b_idx in range(1, num_beats):
                tx = bar_margin_x + bar_w * (b_idx / num_beats)
                if abs(px - tx) < 1.4 and abs(py - bar_cy) < bar_h * 0.9:
                    tick_cov = (1.0 - smoothstep(0.0, 0.6, abs(px - tx) - 0.3)) * (1.0 - smoothstep(bar_h * 0.4, bar_h * 0.8, abs(py - bar_cy)))
                    fb.blend_additive(idx, 0.65, 0.82, 0.98, tick_cov * 0.18 * master_alpha)

            # Glowing playhead indicator dot
            dh = sd_circle(px, py, head_x, bar_cy, head_r)
            hg_max = head_r * 2.8 + 2.0
            if dh < hg_max:
                hg = smooth_glow_kernel(dh, head_r * 0.85, hg_max) * 0.55 * master_alpha
                if hg > 0.0:
                    fb.blend_additive(idx, ring_col[0], ring_col[1], ring_col[2], hg)
            cov_h = 1.0 - smoothstep(-0.55, 0.55, dh)
            if cov_h > 0.0:
                fb.blend_over(idx, 0.98, 1.0, 1.04, cov_h * master_alpha)

    return fb


def render_frame(
    frame_idx: int,
    total_frames: int,
    width: int,
    height: int,
    fps: float,
    motion_blur_samples: int = 1,
) -> bytes:
    """
    Pure function: maps frame parameters -> bottom-up 4-byte-aligned BGR24 bytes.
    When motion_blur_samples > 1, integrates across a 180-degree shutter interval
    in linear HDR light before ACES tone mapping and IGN dithering.
    """
    duration = total_frames / max(fps, 1e-6)
    base_t = frame_idx / fps
    samples = max(int(motion_blur_samples), 1)

    if samples == 1:
        fb = render_subframe(base_t, duration, width, height)
    else:
        shutter_dt = 0.5 / fps  # 180-degree cinema shutter angle
        accum = LinearFrameBuffer(width, height)
        inv_s = 1.0 / samples
        for s in range(samples):
            sub_t = base_t + ((s + 0.5) / samples) * shutter_dt
            accum.accumulate_scaled(render_subframe(sub_t, duration, width, height), inv_s)
        fb = accum

    return encode_bgr24_bottom_up(fb)
