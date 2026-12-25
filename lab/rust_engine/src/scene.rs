//! Cleaned frame-pure procedural scene renderer (matching lab/engine/scene.py).

use crate::color::srgb_to_linear;
use crate::framebuffer::LinearFrameBuffer;
use crate::math::{clamp, ease_in_out_cubic, lerp, rotate_2d, smoothstep, spring_damped};
use crate::postprocess::encode_bgr24_bottom_up;
use crate::sdf::{sd_circle, sd_ellipse_approx, sd_rounded_box, sd_segment, smooth_glow_kernel};

pub const BEAT_HZ: f32 = 2.0; // 120 BPM master clock
const ORBIT_ECCENTRICITY_X: f32 = 1.24;
const ORBIT_ECCENTRICITY_Y: f32 = 0.70;

struct Satellite {
    speed: f32,
    phase: f32,
    orbit_scale: f32,
    size_scale: f32,
    srgb: (f32, f32, f32),
}

const SATELLITES: [Satellite; 3] = [
    Satellite { speed: 1.45, phase: 0.25, orbit_scale: 0.34, size_scale: 0.052, srgb: (0.98, 0.46, 0.30) },
    Satellite { speed: -1.05, phase: 2.34, orbit_scale: 0.27, size_scale: 0.042, srgb: (0.66, 0.50, 0.99) },
    Satellite { speed: 2.05, phase: 4.42, orbit_scale: 0.40, size_scale: 0.035, srgb: (0.28, 0.90, 0.68) },
];

#[inline]
fn shade_sphere(px: f32, py: f32, cx: f32, cy: f32, r: f32, base: (f32, f32, f32)) -> (f32, f32, f32) {
    let inv_r = 1.0 / r.max(1e-5);
    let nx = (px - cx) * inv_r;
    let ny = (py - cy) * inv_r;
    let r2 = nx * nx + ny * ny;
    let nz = (1.0 - r2).max(0.0).sqrt();

    let (lx, ly, lz) = (-0.52_f32, -0.56_f32, 0.646_f32);
    let ndotl = (nx * lx + ny * ly + nz * lz).max(0.0);

    let (hx, hy, hz) = (lx, ly, lz + 1.0);
    let h_len = (hx * hx + hy * hy + hz * hz).sqrt().max(1e-5);
    let ndoth = ((nx * hx + ny * hy + nz * hz) / h_len).max(0.0);
    let spec = ndoth.powf(28.0) * 1.15;

    let rim = (1.0 - nz).powf(2.6) * 0.45;
    let lit = 0.24 + 0.88 * ndotl;
    (
        base.0 * lit + spec + rim * 0.55,
        base.1 * lit + spec + rim * 0.78,
        base.2 * lit + spec + rim * 1.05,
    )
}

pub fn render_subframe(t: f32, duration: f32, width: usize, height: usize) -> LinearFrameBuffer {
    let mut fb = LinearFrameBuffer::new(width, height);
    let w_f = width as f32;
    let h_f = height as f32;

    let progress = clamp(t / duration.max(1e-6), 0.0, 1.0);
    let beat_phase = (t * BEAT_HZ).rem_euclid(1.0);
    let pulse = (-beat_phase * 5.2).exp();

    let intro = 0.18 + 0.82 * spring_damped(t, 110.0, 13.5, 1.0);
    let fade_in = smoothstep(0.0, 0.25, t);
    let fade_out = if duration > 0.6 {
        smoothstep(duration, (duration - 0.28).max(0.0), t)
    } else {
        1.0
    };
    let master_alpha = fade_in * fade_out;

    let cx = w_f * 0.5;
    let cy = h_f * 0.46;
    let min_dim = w_f.min(h_f);
    let inv_diag = 1.0 / cx.hypot(cy).max(1.0);

    // Layer 1: Smooth radial backdrop + analytical sub-pixel AA grid
    let grid_step = (min_dim * 0.125).max(16.0);
    let grid_drift_x = t * min_dim * 0.11;
    let grid_drift_y = t * min_dim * 0.055;
    let aa_half = 0.75;

    let bg_inner = (srgb_to_linear(0.075), srgb_to_linear(0.135), srgb_to_linear(0.285));
    let bg_outer = (srgb_to_linear(0.018), srgb_to_linear(0.028), srgb_to_linear(0.072));

    let mut gx_cov = vec![0.0_f32; width];
    for (x, slot) in gx_cov.iter_mut().enumerate() {
        let px_g = (x as f32 + 0.5 + grid_drift_x).rem_euclid(grid_step) - grid_step * 0.5;
        let d_gx = (px_g.abs() - grid_step * 0.5).abs();
        *slot = 1.0 - smoothstep(0.0, aa_half, d_gx - 0.25);
    }

    for y in 0..height {
        let row_off = y * width;
        let py = y as f32 + 0.5;
        let dy = py - cy;
        let py_g = (py + grid_drift_y).rem_euclid(grid_step) - grid_step * 0.5;
        let d_gy = (py_g.abs() - grid_step * 0.5).abs();
        let gy_c = 1.0 - smoothstep(0.0, aa_half, d_gy - 0.25);

        for (x, &gx_c) in gx_cov.iter().enumerate() {
            let dx = (x as f32 + 0.5) - cx;
            let dist_norm = dx.hypot(dy) * inv_diag;
            let rad = 1.0 - smoothstep(0.0, 1.05, dist_norm);

            let mut r = bg_outer.0 + (bg_inner.0 - bg_outer.0) * rad;
            let mut g = bg_outer.1 + (bg_inner.1 - bg_outer.1) * rad;
            let mut b = bg_outer.2 + (bg_inner.2 - bg_outer.2) * rad;

            let gc = gx_c.max(gy_c);
            if gc > 0.0 {
                let spot = smoothstep(1.05, 0.15, dist_norm);
                let g_strength = gc * spot * 0.032;
                r += g_strength * 0.45;
                g += g_strength * 0.85;
                b += g_strength * 1.35;
            }

            let idx = row_off + x;
            fb.r[idx] = r;
            fb.g[idx] = g;
            fb.b[idx] = b;
        }
    }

    let ring_col = (srgb_to_linear(0.24), srgb_to_linear(0.76), srgb_to_linear(0.99));

    // Layer 2: Faint elliptical orbital path guides
    for sat in &SATELLITES {
        let rx = min_dim * sat.orbit_scale * intro * ORBIT_ECCENTRICITY_X;
        let ry = min_dim * sat.orbit_scale * intro * ORBIT_ECCENTRICITY_Y;
        if rx < 2.0 || ry < 2.0 {
            continue;
        }
        let col = (srgb_to_linear(sat.srgb.0), srgb_to_linear(sat.srgb.1), srgb_to_linear(sat.srgb.2));
        let pad = 3.0;
        let x0 = (cx - rx - pad).max(0.0) as usize;
        let x1 = ((cx + rx + pad) as usize + 1).min(width);
        let y0 = (cy - ry - pad).max(0.0) as usize;
        let y1 = ((cy + ry + pad) as usize + 1).min(height);

        for y in y0..y1 {
            let row_off = y * width;
            let py = y as f32 + 0.5;
            for x in x0..x1 {
                let de = sd_ellipse_approx(x as f32 + 0.5, py, cx, cy, rx, ry).abs() - 0.45;
                if de < 1.1 {
                    let cov = (1.0 - smoothstep(-0.6, 0.85, de)) * 0.09 * master_alpha;
                    fb.blend_additive(row_off + x, col.0, col.1, col.2, cov);
                }
            }
        }
    }

    // Layer 3: Central glowing SDF ring with C1 compact smooth-zero halo
    let ring_radius = min_dim * (0.205 * intro + 0.022 * pulse);
    let ring_thick = (min_dim * 0.013).max(1.5);
    let glow_max = min_dim * 0.16 + 6.0;
    let glow_sigma = min_dim * 0.048;
    let glow_int = (0.34 + 0.36 * pulse) * master_alpha;

    let x0 = (cx - ring_radius - ring_thick - glow_max).max(0.0) as usize;
    let x1 = ((cx + ring_radius + ring_thick + glow_max) as usize + 1).min(width);
    let y0 = (cy - ring_radius - ring_thick - glow_max).max(0.0) as usize;
    let y1 = ((cy + ring_radius + ring_thick + glow_max) as usize + 1).min(height);

    for y in y0..y1 {
        let row_off = y * width;
        let py = y as f32 + 0.5;
        for x in x0..x1 {
            let d_ring = sd_circle(x as f32 + 0.5, py, cx, cy, ring_radius).abs() - ring_thick;
            let idx = row_off + x;
            if d_ring < glow_max {
                let halo = smooth_glow_kernel(d_ring, glow_sigma, glow_max) * glow_int;
                if halo > 0.0 {
                    fb.blend_additive(idx, ring_col.0, ring_col.1, ring_col.2, halo);
                }
            }
            let cov = 1.0 - smoothstep(-0.65, 0.65, d_ring);
            if cov > 0.0 {
                fb.blend_over(idx, 0.88, 0.97, 1.08, cov * 0.94 * master_alpha);
            }
        }
    }

    // Layer 4: Orbiting pseudo-3D shaded SDF spheres with tapering motion trails
    let trail_steps = 10;
    let trail_span_s = 0.24_f32;

    for sat in &SATELLITES {
        let col = (srgb_to_linear(sat.srgb.0), srgb_to_linear(sat.srgb.1), srgb_to_linear(sat.srgb.2));
        let orbit_r = min_dim * sat.orbit_scale * intro;
        let rx = orbit_r * ORBIT_ECCENTRICITY_X;
        let ry = orbit_r * ORBIT_ECCENTRICITY_Y;

        let angle = sat.phase + t * sat.speed;
        let sx = cx + angle.cos() * rx;
        let sy = cy + angle.sin() * ry;
        let sat_r = (min_dim * sat.size_scale * (0.90 + 0.14 * pulse) * (0.6 + 0.4 * intro)).max(3.0);

        let mut prev_x = sx;
        let mut prev_y = sy;
        for step in 1..=trail_steps {
            let frac = step as f32 / trail_steps as f32;
            let ta = sat.phase + (t - frac * trail_span_s) * sat.speed;
            let tx = cx + ta.cos() * rx;
            let ty = cy + ta.sin() * ry;
            let seg_half = sat_r * (1.0 - frac) * 0.55 + 0.4;
            let pad = seg_half + 2.0;

            let lx0 = (prev_x.min(tx) - pad).max(0.0) as usize;
            let lx1 = ((prev_x.max(tx) + pad) as usize + 1).min(width);
            let ly0 = (prev_y.min(ty) - pad).max(0.0) as usize;
            let ly1 = ((prev_y.max(ty) + pad) as usize + 1).min(height);
            let fade = (1.0 - frac) * (1.0 - frac) * 0.34 * master_alpha;

            for y in ly0..ly1 {
                let row_off = y * width;
                let py = y as f32 + 0.5;
                for x in lx0..lx1 {
                    let ds = sd_segment(x as f32 + 0.5, py, prev_x, prev_y, tx, ty) - seg_half;
                    if ds < 1.1 {
                        let a = (1.0 - smoothstep(-0.6, 0.9, ds)) * fade;
                        fb.blend_additive(row_off + x, col.0, col.1, col.2, a);
                    }
                }
            }
            prev_x = tx;
            prev_y = ty;
        }

        // Subtle tether segment to center emblem
        let lx0 = (cx.min(sx) - 3.0).max(0.0) as usize;
        let lx1 = ((cx.max(sx) + 3.0) as usize + 1).min(width);
        let ly0 = (cy.min(sy) - 3.0).max(0.0) as usize;
        let ly1 = ((cy.max(sy) + 3.0) as usize + 1).min(height);
        for y in ly0..ly1 {
            let row_off = y * width;
            let py = y as f32 + 0.5;
            for x in lx0..lx1 {
                let ds = sd_segment(x as f32 + 0.5, py, cx, cy, sx, sy) - 0.5;
                if ds < 1.1 {
                    let a = (1.0 - smoothstep(-0.6, 0.9, ds)) * 0.14 * master_alpha;
                    fb.blend_additive(row_off + x, col.0, col.1, col.2, a);
                }
            }
        }

        let sat_glow_max = sat_r * 3.4 + 4.0;
        let sat_glow_sigma = sat_r * 0.95;
        let bx0 = (sx - sat_r - sat_glow_max).max(0.0) as usize;
        let bx1 = ((sx + sat_r + sat_glow_max) as usize + 1).min(width);
        let by0 = (sy - sat_r - sat_glow_max).max(0.0) as usize;
        let by1 = ((sy + sat_r + sat_glow_max) as usize + 1).min(height);

        for y in by0..by1 {
            let row_off = y * width;
            let py = y as f32 + 0.5;
            for x in bx0..bx1 {
                let px = x as f32 + 0.5;
                let dc = sd_circle(px, py, sx, sy, sat_r);
                let idx = row_off + x;
                if dc < sat_glow_max {
                    let glow = smooth_glow_kernel(dc, sat_glow_sigma, sat_glow_max)
                        * (0.48 + 0.28 * pulse)
                        * master_alpha;
                    if glow > 0.0 {
                        fb.blend_additive(idx, col.0, col.1, col.2, glow);
                    }
                }
                let cov = 1.0 - smoothstep(-0.65, 0.65, dc);
                if cov > 0.0 {
                    let (sr, sg, sb) = shade_sphere(px, py, sx, sy, sat_r, col);
                    fb.blend_over(idx, sr, sg, sb, cov * master_alpha);
                }
            }
        }
    }

    // Layer 5: Rotating beveled center emblem with subtle inner stroke
    let emblem_angle = t * 0.55 + (t * std::f32::consts::PI * BEAT_HZ * 0.5).sin() * 0.08;
    let box_half = (min_dim * (0.056 + 0.011 * pulse) * (0.35 + 0.65 * ease_in_out_cubic((t * 1.8).min(1.0)))).max(2.5);
    let box_corner = box_half * 0.34;
    let emblem_glow_max = box_half * 2.2 + 4.0;
    let box_pad = box_half * 1.45 + emblem_glow_max + 2.0;

    let bx0 = (cx - box_pad).max(0.0) as usize;
    let bx1 = ((cx + box_pad) as usize + 1).min(width);
    let by0 = (cy - box_pad).max(0.0) as usize;
    let by1 = ((cy + box_pad) as usize + 1).min(height);
    let emblem_base = (srgb_to_linear(0.92), srgb_to_linear(0.96), srgb_to_linear(1.0));

    for y in by0..by1 {
        let row_off = y * width;
        let dy = (y as f32 + 0.5) - cy;
        for x in bx0..bx1 {
            let dx = (x as f32 + 0.5) - cx;
            let (rx_p, ry_p) = rotate_2d(dx, dy, -emblem_angle);
            let db = sd_rounded_box(rx_p, ry_p, 0.0, 0.0, box_half, box_half, box_corner);
            let idx = row_off + x;
            if db < emblem_glow_max {
                let g_e = smooth_glow_kernel(db, box_half * 0.7, emblem_glow_max) * 0.25 * master_alpha;
                if g_e > 0.0 {
                    fb.blend_additive(idx, ring_col.0, ring_col.1, ring_col.2, g_e);
                }
            }
            let cov = 1.0 - smoothstep(-0.6, 0.6, db);
            if cov > 0.0 {
                let sheen = clamp(0.88 - (rx_p + ry_p) / (box_half * 4.5).max(1.0), 0.65, 1.2);
                let inner_d = (db + box_half * 0.22).abs() - (box_half * 0.06).max(0.6);
                let stroke = 1.0 - smoothstep(-0.5, 0.5, inner_d);
                let er = lerp(emblem_base.0 * sheen, ring_col.0 * 0.9, stroke * 0.55);
                let eg = lerp(emblem_base.1 * sheen, ring_col.1 * 0.9, stroke * 0.55);
                let eb = lerp(emblem_base.2 * sheen, ring_col.2 * 0.9, stroke * 0.55);
                fb.blend_over(idx, er, eg, eb, cov * master_alpha);
            }
        }
    }

    // Layer 6: Refined bottom progress pill + beat ticks + glowing playhead dot
    let bar_margin_x = w_f * 0.09;
    let bar_w = w_f - 2.0 * bar_margin_x;
    let bar_h = (h_f * 0.024).max(4.0);
    let bar_cy = h_f - (h_f * 0.085).max(14.0);
    let track_col = (srgb_to_linear(0.14), srgb_to_linear(0.20), srgb_to_linear(0.32));
    let fill_w = (bar_w * progress).max(0.0);
    let head_x = bar_margin_x + fill_w;
    let head_r = bar_h * 0.95;

    let by0 = (bar_cy - head_r * 3.2 - 3.0).max(0.0) as usize;
    let by1 = ((bar_cy + head_r * 3.2 + 3.0) as usize + 1).min(height);
    let bx0 = (bar_margin_x - head_r * 3.2 - 3.0).max(0.0) as usize;
    let bx1 = ((bar_margin_x + bar_w + head_r * 3.2 + 3.0) as usize + 1).min(width);
    let num_beats = (duration * BEAT_HZ).round().max(1.0) as usize;

    for y in by0..by1 {
        let row_off = y * width;
        let py = y as f32 + 0.5;
        for x in bx0..bx1 {
            let px = x as f32 + 0.5;
            let idx = row_off + x;
            let dt = sd_rounded_box(px, py, cx, bar_cy, bar_w * 0.5, bar_h * 0.5, bar_h * 0.5);
            if dt < 1.2 {
                let cov = 1.0 - smoothstep(-0.55, 0.65, dt);
                fb.blend_over(idx, track_col.0, track_col.1, track_col.2, cov * 0.85 * master_alpha);
                let rim = smoothstep(-0.3, -1.6, py - (bar_cy - bar_h * 0.45)) * cov;
                fb.blend_additive(idx, 0.35, 0.48, 0.68, rim * 0.14 * master_alpha);
            }

            if fill_w > 0.5 {
                let df = sd_rounded_box(
                    px,
                    py,
                    bar_margin_x + fill_w * 0.5,
                    bar_cy,
                    fill_w * 0.5,
                    bar_h * 0.5,
                    bar_h * 0.5,
                );
                if df < 1.0 {
                    let cov_f = 1.0 - smoothstep(-0.55, 0.55, df);
                    fb.blend_over(idx, ring_col.0, ring_col.1, ring_col.2, cov_f * master_alpha);
                }
            }

            for b_idx in 1..num_beats {
                let tx = bar_margin_x + bar_w * (b_idx as f32 / num_beats as f32);
                if (px - tx).abs() < 1.4 && (py - bar_cy).abs() < bar_h * 0.9 {
                    let tick_cov = (1.0 - smoothstep(0.0, 0.6, (px - tx).abs() - 0.3))
                        * (1.0 - smoothstep(bar_h * 0.4, bar_h * 0.8, (py - bar_cy).abs()));
                    fb.blend_additive(idx, 0.65, 0.82, 0.98, tick_cov * 0.18 * master_alpha);
                }
            }

            let dh = sd_circle(px, py, head_x, bar_cy, head_r);
            let hg_max = head_r * 2.8 + 2.0;
            if dh < hg_max {
                let hg = smooth_glow_kernel(dh, head_r * 0.85, hg_max) * 0.55 * master_alpha;
                if hg > 0.0 {
                    fb.blend_additive(idx, ring_col.0, ring_col.1, ring_col.2, hg);
                }
            }
            let cov_h = 1.0 - smoothstep(-0.55, 0.55, dh);
            if cov_h > 0.0 {
                fb.blend_over(idx, 0.98, 1.0, 1.04, cov_h * master_alpha);
            }
        }
    }

    fb
}

pub fn render_frame(
    frame_idx: usize,
    total_frames: usize,
    width: usize,
    height: usize,
    fps: f32,
    motion_blur_samples: usize,
) -> Vec<u8> {
    let duration = total_frames as f32 / fps.max(1e-6);
    let base_t = frame_idx as f32 / fps;
    let samples = motion_blur_samples.max(1);

    let fb = if samples == 1 {
        render_subframe(base_t, duration, width, height)
    } else {
        let shutter_dt = 0.5 / fps; // 180-degree shutter angle
        let mut accum = LinearFrameBuffer::new(width, height);
        let inv_s = 1.0 / samples as f32;
        for s in 0..samples {
            let sub_t = base_t + ((s as f32 + 0.5) / samples as f32) * shutter_dt;
            let sub = render_subframe(sub_t, duration, width, height);
            accum.accumulate_scaled(&sub, inv_s);
        }
        accum
    };

    encode_bgr24_bottom_up(&fb, 0.28)
}
