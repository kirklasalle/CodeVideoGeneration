//! Frame-pure multi-act HD renderer for Canonical Universal Scene IR JSON.
//! Reuses the v0.2.0 cleaning pass: linear HDR, AA grid, C1 smooth-zero glows,
//! ACES Filmic tone mapping, IGN dithering, and 180-deg shutter motion blur.

use crate::color::srgb_to_linear;
use crate::font::{draw_text, measure_text_px, truncate_to_width};
use crate::framebuffer::LinearFrameBuffer;
use crate::json_ir::{ActIr, SceneIr};
use crate::math::{clamp, lerp, rotate_2d, smoothstep, spring_damped};
use crate::postprocess::encode_bgr24_bottom_up;
use crate::sdf::{sd_circle, sd_rounded_box, smooth_glow_kernel};

const BEAT_HZ: f32 = 2.0;

fn fmt_val(v: f64) -> String {
    let av = v.abs();
    if av >= 1_000_000.0 {
        format!("{:.1}M", v / 1_000_000.0)
    } else if av >= 10_000.0 {
        format!("{:.1}K", v / 1_000.0)
    } else if (av - av.round()).abs() < 1e-6 {
        format!("{}", v.round() as i64)
    } else if av >= 100.0 {
        format!("{v:.0}")
    } else if av >= 10.0 {
        format!("{v:.1}")
    } else {
        format!("{v:.2}")
    }
}

#[allow(clippy::too_many_arguments)]
fn draw_rounded_panel(
    fb: &mut LinearFrameBuffer,
    x0: f32,
    y0: f32,
    pw: f32,
    ph: f32,
    radius: f32,
    fill_col: (f32, f32, f32),
    fill_alpha: f32,
    border_col: (f32, f32, f32),
    border_alpha: f32,
) {
    let cx = x0 + pw * 0.5;
    let cy = y0 + ph * 0.5;
    let bx0 = (x0 - 3.0).max(0.0) as usize;
    let bx1 = ((x0 + pw + 3.0) as usize + 1).min(fb.width);
    let by0 = (y0 - 3.0).max(0.0) as usize;
    let by1 = ((y0 + ph + 3.0) as usize + 1).min(fb.height);

    for y in by0..by1 {
        let row_off = y * fb.width;
        let py = y as f32 + 0.5;
        for x in bx0..bx1 {
            let px = x as f32 + 0.5;
            let d = sd_rounded_box(px, py, cx, cy, pw * 0.5, ph * 0.5, radius);
            if d < 1.2 {
                let idx = row_off + x;
                let cov = 1.0 - smoothstep(-0.6, 0.7, d);
                fb.blend_over(idx, fill_col.0, fill_col.1, fill_col.2, cov * fill_alpha);
                if border_alpha > 0.001 {
                    let bd = (d + 0.5).abs() - 0.55;
                    if bd < 1.0 {
                        let bcov = 1.0 - smoothstep(-0.5, 0.65, bd);
                        fb.blend_additive(idx, border_col.0, border_col.1, border_col.2, bcov * border_alpha);
                    }
                }
            }
        }
    }
}

#[allow(clippy::too_many_arguments)]
fn draw_glow_bar(
    fb: &mut LinearFrameBuffer,
    x0: f32,
    y0: f32,
    bw: f32,
    bh: f32,
    radius: f32,
    col: (f32, f32, f32),
    alpha: f32,
    glow_strength: f32,
) {
    if bw < 1.0 || bh < 1.0 || alpha <= 0.001 {
        return;
    }
    let cx = x0 + bw * 0.5;
    let cy = y0 + bh * 0.5;
    let g_max = (bh.min(bw) * 0.9 + 5.0).min(16.0);
    let bx0 = (x0 - g_max).max(0.0) as usize;
    let bx1 = ((x0 + bw + g_max) as usize + 1).min(fb.width);
    let by0 = (y0 - g_max).max(0.0) as usize;
    let by1 = ((y0 + bh + g_max) as usize + 1).min(fb.height);

    for y in by0..by1 {
        let row_off = y * fb.width;
        let py = y as f32 + 0.5;
        for x in bx0..bx1 {
            let px = x as f32 + 0.5;
            let d = sd_rounded_box(px, py, cx, cy, bw * 0.5, bh * 0.5, radius.min(bw * 0.5).min(bh * 0.5));
            let idx = row_off + x;
            if glow_strength > 0.001 && d < g_max {
                let g = smooth_glow_kernel(d, g_max * 0.35, g_max) * glow_strength * alpha;
                if g > 0.0 {
                    fb.blend_additive(idx, col.0, col.1, col.2, g);
                }
            }
            if d < 1.0 {
                let cov = 1.0 - smoothstep(-0.55, 0.55, d);
                // Brighter subtle top sheen for crisp dimensional bars
                let sheen = lerp(0.88, 1.18, clamp(1.0 - (py - y0) / bh.max(1.0), 0.0, 1.0));
                fb.blend_over(idx, col.0 * sheen, col.1 * sheen, col.2 * sheen, cov * alpha);
            }
        }
    }
}

fn draw_backdrop(
    fb: &mut LinearFrameBuffer,
    t: f32,
    accent: (f32, f32, f32),
) {
    let w = fb.width;
    let h = fb.height;
    let w_f = w as f32;
    let h_f = h as f32;
    let cx = w_f * 0.5;
    let cy = h_f * 0.44;
    let min_dim = w_f.min(h_f);
    let inv_diag = 1.0 / cx.hypot(cy).max(1.0);

    let grid_step = (min_dim * 0.125).max(18.0);
    let gx_drift = t * min_dim * 0.08;
    let gy_drift = t * min_dim * 0.04;

    let bg_inner = (
        srgb_to_linear(0.055) + accent.0 * 0.032,
        srgb_to_linear(0.095) + accent.1 * 0.028,
        srgb_to_linear(0.205) + accent.2 * 0.035,
    );
    let bg_outer = (srgb_to_linear(0.016), srgb_to_linear(0.024), srgb_to_linear(0.062));

    let mut gx_cov = vec![0.0_f32; w];
    for (x, slot) in gx_cov.iter_mut().enumerate() {
        let px_g = (x as f32 + 0.5 + gx_drift).rem_euclid(grid_step) - grid_step * 0.5;
        let d_gx = (px_g.abs() - grid_step * 0.5).abs();
        *slot = 1.0 - smoothstep(0.0, 0.75, d_gx - 0.25);
    }

    for y in 0..h {
        let row_off = y * w;
        let py = y as f32 + 0.5;
        let dy = py - cy;
        let py_g = (py + gy_drift).rem_euclid(grid_step) - grid_step * 0.5;
        let d_gy = (py_g.abs() - grid_step * 0.5).abs();
        let gy_c = 1.0 - smoothstep(0.0, 0.75, d_gy - 0.25);

        for (x, &gx_c) in gx_cov.iter().enumerate() {
            let dx = (x as f32 + 0.5) - cx;
            let dist_norm = dx.hypot(dy) * inv_diag;
            let rad = 1.0 - smoothstep(0.0, 1.08, dist_norm);

            let mut r = bg_outer.0 + (bg_inner.0 - bg_outer.0) * rad;
            let mut g = bg_outer.1 + (bg_inner.1 - bg_outer.1) * rad;
            let mut b = bg_outer.2 + (bg_inner.2 - bg_outer.2) * rad;

            let gc = gx_c.max(gy_c);
            if gc > 0.0 {
                let spot = smoothstep(1.05, 0.15, dist_norm);
                let s = gc * spot * 0.026;
                r += s * (0.45 + accent.0 * 0.5);
                g += s * (0.75 + accent.1 * 0.4);
                b += s * (1.15 + accent.2 * 0.3);
            }
            let idx = row_off + x;
            fb.r[idx] = r;
            fb.g[idx] = g;
            fb.b[idx] = b;
        }
    }
}

#[allow(clippy::too_many_arguments)]
fn draw_metric_pills(
    fb: &mut LinearFrameBuffer,
    act: &ActIr,
    sx: f32,
    sy: f32,
    y_top: f32,
    accent: (f32, f32, f32),
    alpha: f32,
    local_t: f32,
) {
    if act.metrics.is_empty() {
        return;
    }
    let count = act.metrics.len().min(3);
    let margin_x = 28.0 * sx;
    let gap = 14.0 * sx;
    let total_w = fb.width as f32 - 2.0 * margin_x;
    let pill_w = (total_w - gap * (count as f32 - 1.0)) / count as f32;
    let pill_h = 44.0 * sy;
    let panel_bg = (srgb_to_linear(0.055), srgb_to_linear(0.088), srgb_to_linear(0.165));
    let label_col = (srgb_to_linear(0.56), srgb_to_linear(0.68), srgb_to_linear(0.84));
    let val_col = (0.98, 1.0, 1.04);
    let sc_lbl = (sy.round() as usize).max(1);
    let sc_val = ((2.0 * sy).round() as usize).max(1);

    for (i, m) in act.metrics.iter().take(count).enumerate() {
        let enter = spring_damped((local_t - i as f32 * 0.06).max(0.0), 140.0, 16.0, 1.0);
        let px0 = margin_x + i as f32 * (pill_w + gap);
        let py0 = y_top + (1.0 - enter) * 14.0 * sy;
        draw_rounded_panel(fb, px0, py0, pill_w, pill_h, 7.0 * sy, panel_bg, 0.80 * alpha, accent, 0.22 * alpha);
        let lbl = truncate_to_width(&m.label, (pill_w - 18.0 * sx).max(20.0) as usize, sc_lbl);
        let val = truncate_to_width(&m.value, (pill_w - 18.0 * sx).max(20.0) as usize, sc_val);
        draw_text(fb, (px0 + 11.0 * sx) as i32, (py0 + 8.0 * sy) as i32, &lbl, sc_lbl, label_col, alpha, false);
        draw_text(fb, (px0 + 11.0 * sx) as i32, (py0 + 21.0 * sy) as i32, &val, sc_val, val_col, alpha, true);
    }
}

#[allow(clippy::too_many_arguments)]
fn draw_overview_body(
    fb: &mut LinearFrameBuffer,
    act: &ActIr,
    seed_value: u64,
    local_t: f32,
    sx: f32,
    sy: f32,
    accent: (f32, f32, f32),
    alpha: f32,
) {
    // Left side: metric pills + artifact manifest panel
    draw_metric_pills(fb, act, sx, sy, 68.0 * sy, accent, alpha, local_t);
    let panel_bg = (srgb_to_linear(0.045), srgb_to_linear(0.075), srgb_to_linear(0.145));
    let left_x = 28.0 * sx;
    let left_w = 352.0 * sx;
    let box_y = 126.0 * sy;
    let box_h = 166.0 * sy;
    draw_rounded_panel(fb, left_x, box_y, left_w, box_h, 9.0 * sy, panel_bg, 0.82 * alpha, accent, 0.20 * alpha);

    let sc_hdr = (sy.round() as usize).max(1);
    draw_text(
        fb,
        (left_x + 14.0 * sx) as i32,
        (box_y + 12.0 * sy) as i32,
        "COMPILED ARTIFACT MANIFEST",
        sc_hdr,
        accent,
        alpha,
        false,
    );
    let max_line_px = (left_w - 28.0 * sx) as usize;
    for (i, line) in act.lines.iter().take(6).enumerate() {
        let enter = spring_damped((local_t - 0.12 - i as f32 * 0.05).max(0.0), 140.0, 17.0, 1.0);
        let txt = truncate_to_width(line, max_line_px, sc_hdr);
        let ly = box_y + (34.0 + i as f32 * 21.0) * sy;
        let lx = left_x + 14.0 * sx + (1.0 - enter) * 16.0 * sx;
        let col = if i == 0 {
            (0.95, 0.98, 1.04)
        } else {
            (srgb_to_linear(0.76), srgb_to_linear(0.84), srgb_to_linear(0.94))
        };
        draw_text(fb, lx as i32, ly as i32, &txt, sc_hdr, col, alpha * enter.min(1.0), true);
    }

    // Right side: deterministic orbital physics emblem seeded by SHA-256 hash
    let orb_cx = 508.0 * sx;
    let orb_cy = 208.0 * sy;
    let base_r = 56.0 * sx.min(sy);
    let phase_seed = ((seed_value & 0xFFFF) as f32) * 0.001;
    let beat_phase = (local_t * BEAT_HZ).rem_euclid(1.0);
    let pulse = (-beat_phase * 5.0).exp();
    let intro = 0.25 + 0.75 * spring_damped(local_t, 110.0, 13.5, 1.0);
    let ring_r = base_r * (intro + 0.07 * pulse);
    let g_max = 36.0 * sx.min(sy);

    let bx0 = (orb_cx - ring_r - g_max).max(0.0) as usize;
    let bx1 = ((orb_cx + ring_r + g_max) as usize + 1).min(fb.width);
    let by0 = (orb_cy - ring_r - g_max).max(0.0) as usize;
    let by1 = ((orb_cy + ring_r + g_max) as usize + 1).min(fb.height);
    for y in by0..by1 {
        let row_off = y * fb.width;
        let py = y as f32 + 0.5;
        for x in bx0..bx1 {
            let d = sd_circle(x as f32 + 0.5, py, orb_cx, orb_cy, ring_r).abs() - 3.0 * sx.min(sy);
            let idx = row_off + x;
            if d < g_max {
                let h = smooth_glow_kernel(d, 14.0 * sx.min(sy), g_max) * (0.36 + 0.24 * pulse) * alpha;
                if h > 0.0 {
                    fb.blend_additive(idx, accent.0, accent.1, accent.2, h);
                }
            }
            let cov = 1.0 - smoothstep(-0.6, 0.6, d);
            if cov > 0.0 {
                fb.blend_over(idx, 0.88, 0.97, 1.06, cov * 0.92 * alpha);
            }
        }
    }

    // Orbiting mini dots
    let colors = [
        (srgb_to_linear(0.98), srgb_to_linear(0.46), srgb_to_linear(0.30)),
        (srgb_to_linear(0.66), srgb_to_linear(0.50), srgb_to_linear(0.99)),
        (srgb_to_linear(0.28), srgb_to_linear(0.90), srgb_to_linear(0.68)),
    ];
    for (i, &c) in colors.iter().enumerate() {
        let ang = phase_seed + (i as f32) * 2.094 + local_t * (1.5 + i as f32 * 0.45);
        let px = orb_cx + ang.cos() * ring_r * 1.28;
        let py = orb_cy + ang.sin() * ring_r * 0.84;
        let sr = (8.0 - i as f32) * sx.min(sy);
        let sg = sr * 3.0 + 3.0;
        let x0 = (px - sg).max(0.0) as usize;
        let x1 = ((px + sg) as usize + 1).min(fb.width);
        let y0 = (py - sg).max(0.0) as usize;
        let y1 = ((py + sg) as usize + 1).min(fb.height);
        for y in y0..y1 {
            let row_off = y * fb.width;
            let pyf = y as f32 + 0.5;
            for x in x0..x1 {
                let d = sd_circle(x as f32 + 0.5, pyf, px, py, sr);
                let idx = row_off + x;
                if d < sg {
                    let g = smooth_glow_kernel(d, sr * 0.9, sg) * 0.48 * alpha;
                    if g > 0.0 {
                        fb.blend_additive(idx, c.0, c.1, c.2, g);
                    }
                }
                let cov = 1.0 - smoothstep(-0.6, 0.6, d);
                if cov > 0.0 {
                    fb.blend_over(idx, c.0 * 1.1, c.1 * 1.1, c.2 * 1.1, cov * alpha);
                }
            }
        }
    }

    // Rotating central cube emblem
    let ea = local_t * 0.65 + phase_seed;
    let bh = 16.0 * sx.min(sy);
    let bp = bh * 1.8 + 4.0;
    let x0 = (orb_cx - bp).max(0.0) as usize;
    let x1 = ((orb_cx + bp) as usize + 1).min(fb.width);
    let y0 = (orb_cy - bp).max(0.0) as usize;
    let y1 = ((orb_cy + bp) as usize + 1).min(fb.height);
    for y in y0..y1 {
        let row_off = y * fb.width;
        let dy = y as f32 + 0.5 - orb_cy;
        for x in x0..x1 {
            let dx = x as f32 + 0.5 - orb_cx;
            let (rx, ry) = rotate_2d(dx, dy, -ea);
            let db = sd_rounded_box(rx, ry, 0.0, 0.0, bh, bh, bh * 0.32);
            if db < 1.0 {
                let cov = 1.0 - smoothstep(-0.6, 0.6, db);
                fb.blend_over(row_off + x, 0.92, 0.97, 1.05, cov * alpha);
            }
        }
    }
}

#[allow(clippy::too_many_arguments)]
fn draw_document_body(
    fb: &mut LinearFrameBuffer,
    act: &ActIr,
    local_t: f32,
    sx: f32,
    sy: f32,
    accent: (f32, f32, f32),
    alpha: f32,
) {
    draw_metric_pills(fb, act, sx, sy, 68.0 * sy, accent, alpha, local_t);
    let panel_bg = (srgb_to_linear(0.045), srgb_to_linear(0.075), srgb_to_linear(0.145));
    let sc = (sy.round() as usize).max(1);

    // Left panel: Document outline headings
    let lx = 28.0 * sx;
    let lw = 350.0 * sx;
    let by = 126.0 * sy;
    let bh = 166.0 * sy;
    draw_rounded_panel(fb, lx, by, lw, bh, 9.0 * sy, panel_bg, 0.84 * alpha, accent, 0.22 * alpha);
    draw_text(fb, (lx + 14.0 * sx) as i32, (by + 12.0 * sy) as i32, "OUTLINE & HEADINGS", sc, accent, alpha, false);

    let max_px = (lw - 38.0 * sx) as usize;
    for (i, line) in act.lines.iter().take(6).enumerate() {
        let enter = spring_damped((local_t - 0.1 - i as f32 * 0.06).max(0.0), 150.0, 17.0, 1.0);
        let ry = by + (36.0 + i as f32 * 21.0) * sy;
        draw_glow_bar(fb, lx + 14.0 * sx, ry + 1.0 * sy, 4.0 * sx, 8.0 * sy, 2.0 * sy, accent, alpha * enter.min(1.0), 0.25);
        let txt = truncate_to_width(line, max_px, sc);
        draw_text(fb, (lx + 24.0 * sx + (1.0 - enter) * 10.0 * sx) as i32, ry as i32, &txt, sc, (0.94, 0.97, 1.02), alpha * enter.min(1.0), true);
    }

    // Right panel: Section word-count profile bars
    let rx = 392.0 * sx;
    let rw = 220.0 * sx;
    draw_rounded_panel(fb, rx, by, rw, bh, 9.0 * sy, panel_bg, 0.84 * alpha, accent, 0.22 * alpha);
    draw_text(fb, (rx + 14.0 * sx) as i32, (by + 12.0 * sy) as i32, "SECTION WEIGHT", sc, accent, alpha, false);

    if !act.bars.is_empty() {
        let max_v = act.bars.iter().map(|b| b.value).fold(1.0_f64, f64::max);
        let n = act.bars.len().min(8);
        let chart_x = rx + 16.0 * sx;
        let chart_w = rw - 32.0 * sx;
        let chart_bot = by + bh - 20.0 * sy;
        let chart_h = bh - 56.0 * sy;
        let slot = chart_w / n as f32;
        let bar_w = (slot * 0.66).max(6.0 * sx);
        for (i, b) in act.bars.iter().take(n).enumerate() {
            let enter = spring_damped((local_t - 0.14 - i as f32 * 0.05).max(0.0), 130.0, 15.0, 1.0);
            let frac = clamp((b.value / max_v) as f32, 0.06, 1.0) * enter;
            let h_px = (chart_h * frac).max(3.0 * sy);
            let bx = chart_x + i as f32 * slot + (slot - bar_w) * 0.5;
            draw_glow_bar(fb, bx, chart_bot - h_px, bar_w, h_px, 3.0 * sy, accent, alpha, 0.28);
        }
    }
}

#[allow(clippy::too_many_arguments)]
fn draw_code_body(
    fb: &mut LinearFrameBuffer,
    act: &ActIr,
    local_t: f32,
    sx: f32,
    sy: f32,
    accent: (f32, f32, f32),
    alpha: f32,
) {
    draw_metric_pills(fb, act, sx, sy, 68.0 * sy, accent, alpha, local_t);
    let panel_bg = (srgb_to_linear(0.036), srgb_to_linear(0.058), srgb_to_linear(0.118));
    let sc = (sy.round() as usize).max(1);

    // Top main code excerpt panel
    let lx = 28.0 * sx;
    let lw = 584.0 * sx;
    let by = 126.0 * sy;
    let bh = 124.0 * sy;
    draw_rounded_panel(fb, lx, by, lw, bh, 9.0 * sy, panel_bg, 0.90 * alpha, accent, 0.24 * alpha);
    draw_text(fb, (lx + 14.0 * sx) as i32, (by + 10.0 * sy) as i32, "SOURCE EXCERPT (VERBATIM)", sc, accent, alpha, false);

    let max_px = (lw - 46.0 * sx) as usize;
    let num_col = (srgb_to_linear(0.45), srgb_to_linear(0.55), srgb_to_linear(0.72));
    for (i, line) in act.lines.iter().take(6).enumerate() {
        let enter = smoothstep(0.06 + i as f32 * 0.06, 0.28 + i as f32 * 0.06, local_t);
        let ry = by + (30.0 + i as f32 * 14.5) * sy;
        draw_text(fb, (lx + 14.0 * sx) as i32, ry as i32, &format!("{:02}", i + 1), sc, num_col, alpha * enter, false);
        let txt = truncate_to_width(line, max_px, sc);
        draw_text(fb, (lx + 34.0 * sx) as i32, ry as i32, &txt, sc, (0.90, 0.94, 1.02), alpha * enter, false);
    }

    // Bottom 16-bucket structural rhythm / line-length histogram
    let hy = 258.0 * sy;
    let hh = 38.0 * sy;
    draw_rounded_panel(fb, lx, hy, lw, hh, 7.0 * sy, panel_bg, 0.80 * alpha, accent, 0.18 * alpha);
    draw_text(fb, (lx + 14.0 * sx) as i32, (hy + 15.0 * sy) as i32, "LINE DENSITY", sc, accent, alpha, false);
    if !act.bars.is_empty() {
        let max_v = act.bars.iter().map(|b| b.value).fold(1.0_f64, f64::max);
        let n = act.bars.len().min(16);
        let cx0 = lx + 112.0 * sx;
        let cw = lw - 126.0 * sx;
        let slot = cw / n as f32;
        let bw = (slot * 0.72).max(5.0 * sx);
        let cbot = hy + hh - 7.0 * sy;
        let ch = hh - 14.0 * sy;
        for (i, b) in act.bars.iter().take(n).enumerate() {
            let enter = spring_damped((local_t - 0.1 - i as f32 * 0.02).max(0.0), 150.0, 16.0, 1.0);
            let frac = clamp((b.value / max_v) as f32, 0.08, 1.0) * enter;
            let h_px = (ch * frac).max(3.0 * sy);
            let bx = cx0 + i as f32 * slot + (slot - bw) * 0.5;
            draw_glow_bar(fb, bx, cbot - h_px, bw, h_px, 2.0 * sy, accent, alpha * 0.92, 0.22);
        }
    }
}

#[allow(clippy::too_many_arguments)]
fn draw_data_body(
    fb: &mut LinearFrameBuffer,
    act: &ActIr,
    local_t: f32,
    sx: f32,
    sy: f32,
    accent: (f32, f32, f32),
    alpha: f32,
) {
    draw_metric_pills(fb, act, sx, sy, 68.0 * sy, accent, alpha, local_t);
    let panel_bg = (srgb_to_linear(0.042), srgb_to_linear(0.070), srgb_to_linear(0.138));
    let sc = (sy.round() as usize).max(1);

    let lx = 28.0 * sx;
    let lw = 584.0 * sx;
    let by = 126.0 * sy;
    let bh = 168.0 * sy;
    draw_rounded_panel(fb, lx, by, lw, bh, 9.0 * sy, panel_bg, 0.86 * alpha, accent, 0.24 * alpha);

    let bars = &act.bars;
    if bars.is_empty() {
        return;
    }
    let n = bars.len().min(6);
    let max_v = bars.iter().take(n).map(|b| b.value.abs()).fold(1e-6_f64, f64::max);
    let has_negative = bars.iter().take(n).any(|b| b.value < 0.0);
    let neg_accent = (srgb_to_linear(0.98), srgb_to_linear(0.46), srgb_to_linear(0.30));

    let row_top = by + 16.0 * sy;
    let row_h = (bh - 28.0 * sy) / n as f32;
    let label_x = lx + 16.0 * sx;
    let label_w = 138.0 * sx;
    let bar_x = label_x + label_w + 10.0 * sx;
    let bar_max_w = lw - label_w - 118.0 * sx;
    let bar_h = (row_h * 0.54).clamp(8.0 * sy, 16.0 * sy);
    let track_bg = (srgb_to_linear(0.10), srgb_to_linear(0.15), srgb_to_linear(0.24));
    let zero_x = bar_x + bar_max_w * 0.5;

    for (i, b) in bars.iter().take(n).enumerate() {
        let enter = spring_damped((local_t - 0.08 - i as f32 * 0.06).max(0.0), 125.0, 15.0, 1.0);
        let ry = row_top + i as f32 * row_h;
        let bar_y = ry + (row_h - bar_h) * 0.5;
        let text_y = bar_y + (bar_h - 7.0 * sc as f32) * 0.5;

        let lbl = truncate_to_width(&b.label, label_w as usize, sc);
        draw_text(fb, label_x as i32, text_y as i32, &lbl, sc, (0.86, 0.92, 1.0), alpha, false);

        // Background track bar
        draw_glow_bar(fb, bar_x, bar_y, bar_max_w, bar_h, bar_h * 0.45, track_bg, 0.72 * alpha, 0.0);

        // Animated foreground value bar (signed zero-baseline when negative values exist)
        let frac = clamp((b.value.abs() / max_v) as f32, 0.02, 1.0) * enter;
        if has_negative {
            let half_w = bar_max_w * 0.5;
            let fg_w = (half_w * frac).max(3.0 * sx);
            let (fg_x, fg_col) = if b.value < 0.0 {
                (zero_x - fg_w, neg_accent)
            } else {
                (zero_x, accent)
            };
            draw_glow_bar(fb, fg_x, bar_y, fg_w, bar_h, bar_h * 0.45, fg_col, 0.96 * alpha, 0.28);
        } else {
            let fg_w = (bar_max_w * frac).max(3.0 * sx);
            draw_glow_bar(fb, bar_x, bar_y, fg_w, bar_h, bar_h * 0.45, accent, 0.96 * alpha, 0.28);
        }

        // Exact numeric readout
        let val_str = fmt_val(b.value);
        draw_text(
            fb,
            (bar_x + bar_max_w + 12.0 * sx) as i32,
            text_y as i32,
            &val_str,
            sc,
            (0.98, 1.0, 1.04),
            alpha * enter.min(1.0),
            true,
        );
    }

    if has_negative {
        let ix = zero_x.round() as usize;
        let y0 = (by + 12.0 * sy).max(0.0) as usize;
        let y1 = ((by + bh - 12.0 * sy) as usize).min(fb.height);
        if ix < fb.width {
            for y in y0..y1 {
                fb.blend_additive(y * fb.width + ix, 0.72, 0.86, 1.0, 0.42 * alpha);
            }
        }
    }
}

#[allow(clippy::too_many_arguments)]
fn draw_spectrum_body(
    fb: &mut LinearFrameBuffer,
    act: &ActIr,
    local_t: f32,
    sx: f32,
    sy: f32,
    accent: (f32, f32, f32),
    alpha: f32,
) {
    draw_metric_pills(fb, act, sx, sy, 68.0 * sy, accent, alpha, local_t);
    let panel_bg = (srgb_to_linear(0.042), srgb_to_linear(0.070), srgb_to_linear(0.138));
    let sc = (sy.round() as usize).max(1);

    let lx = 28.0 * sx;
    let lw = 584.0 * sx;
    let by = 126.0 * sy;
    let bh = 168.0 * sy;
    draw_rounded_panel(fb, lx, by, lw, bh, 9.0 * sy, panel_bg, 0.86 * alpha, accent, 0.24 * alpha);

    let hdr = if act.kind == "audio" {
        "PCM RMS WAVEFORM ENVELOPE"
    } else if act.kind == "image" {
        "LUMINANCE DISTRIBUTION & VISUAL SUMMARY"
    } else {
        "UNIVERSAL BYTE DISTRIBUTION SPECTRUM"
    };
    draw_text(fb, (lx + 16.0 * sx) as i32, (by + 12.0 * sy) as i32, hdr, sc, accent, alpha, false);

    if !act.bars.is_empty() {
        let max_v = act.bars.iter().map(|b| b.value).fold(1.0_f64, f64::max);
        let n = act.bars.len().min(24);
        let cx0 = lx + 18.0 * sx;
        let cw = lw - 36.0 * sx;
        let chart_bot = by + bh - 40.0 * sy;
        let chart_h = bh - 76.0 * sy;
        let slot = cw / n as f32;
        let bw = (slot * 0.72).max(5.0 * sx);
        let beat_mod = 0.90 + 0.14 * (-(local_t * BEAT_HZ).rem_euclid(1.0) * 5.0).exp();

        for (i, b) in act.bars.iter().take(n).enumerate() {
            let enter = spring_damped((local_t - 0.05 - i as f32 * 0.025).max(0.0), 140.0, 15.0, 1.0);
            let frac = clamp((b.value / max_v) as f32, 0.06, 1.0) * enter * beat_mod;
            let h_px = (chart_h * frac).max(3.0 * sy).min(chart_h);
            let bx = cx0 + i as f32 * slot + (slot - bw) * 0.5;
            draw_glow_bar(fb, bx, chart_bot - h_px, bw, h_px, 2.5 * sy, accent, 0.94 * alpha, 0.28);
        }
    }

    if let Some(info) = act.lines.first() {
        let txt = truncate_to_width(info, (lw - 32.0 * sx) as usize, sc);
        draw_text(
            fb,
            (lx + 16.0 * sx) as i32,
            (by + bh - 22.0 * sy) as i32,
            &txt,
            sc,
            (srgb_to_linear(0.75), srgb_to_linear(0.84), srgb_to_linear(0.95)),
            alpha,
            false,
        );
    }
}

pub fn render_ir_subframe(
    ir: &SceneIr,
    t: f32,
    duration: f32,
    width: usize,
    height: usize,
) -> LinearFrameBuffer {
    let num_acts = ir.acts.len();
    let act_dur = ir.act_duration_s as f32;
    let act_idx = ((t / act_dur).floor() as usize).min(num_acts - 1);
    let local_t = t - (act_idx as f32 * act_dur);
    let act = &ir.acts[act_idx];

    let accent = (
        srgb_to_linear(act.accent_rgb.0),
        srgb_to_linear(act.accent_rgb.1),
        srgb_to_linear(act.accent_rgb.2),
    );

    // Smooth per-act enter/exit envelope
    let fade_in = smoothstep(0.0, 0.26, local_t);
    let fade_out = smoothstep(act_dur, (act_dur - 0.24).max(0.0), local_t);
    let alpha = fade_in * fade_out;

    let mut fb = LinearFrameBuffer::new(width, height);
    draw_backdrop(&mut fb, t, accent);

    let sx = width as f32 / 640.0;
    let sy = height as f32 / 360.0;
    let sc_sm = (sy.round() as usize).max(1);
    let sc_md = ((2.0 * sy).round() as usize).max(1);

    // ------------------------------------------------------------------
    // Top Header: Kind Badge Pill + Truncated Title + Act Counter
    // ------------------------------------------------------------------
    let kind_label = act.kind.to_ascii_uppercase();
    let badge_w = measure_text_px(&kind_label, sc_sm) as f32 + 20.0 * sx;
    let badge_h = 20.0 * sy;
    let hdr_y = 20.0 * sy;
    draw_glow_bar(&mut fb, 28.0 * sx, hdr_y, badge_w, badge_h, 5.0 * sy, accent, 0.92 * alpha, 0.30);
    draw_text(
        &mut fb,
        (28.0 * sx + 10.0 * sx) as i32,
        (hdr_y + (badge_h - 7.0 * sc_sm as f32) * 0.5) as i32,
        &kind_label,
        sc_sm,
        (0.015, 0.025, 0.05),
        alpha,
        false,
    );

    let act_counter = format!("ACT {}/{}", act_idx + 1, num_acts);
    let ctr_w = measure_text_px(&act_counter, sc_sm) as f32;
    draw_text(
        &mut fb,
        (width as f32 - 28.0 * sx - ctr_w) as i32,
        (hdr_y + 6.0 * sy) as i32,
        &act_counter,
        sc_sm,
        (srgb_to_linear(0.70), srgb_to_linear(0.80), srgb_to_linear(0.94)),
        alpha,
        false,
    );

    let title_x = 28.0 * sx + badge_w + 14.0 * sx;
    let title_max_px = (width as f32 - title_x - 28.0 * sx - ctr_w - 14.0 * sx).max(40.0) as usize;
    let title_txt = truncate_to_width(&act.title, title_max_px, sc_md);
    draw_text(&mut fb, title_x as i32, (hdr_y + 2.0 * sy) as i32, &title_txt, sc_md, (0.98, 1.0, 1.04), alpha, true);

    if !act.subtitle.is_empty() {
        let sub_max_px = (width as f32 - 56.0 * sx) as usize;
        let sub_txt = truncate_to_width(&act.subtitle, sub_max_px, sc_sm);
        draw_text(
            &mut fb,
            (28.0 * sx) as i32,
            (hdr_y + 26.0 * sy) as i32,
            &sub_txt,
            sc_sm,
            (srgb_to_linear(0.62), srgb_to_linear(0.73), srgb_to_linear(0.88)),
            alpha,
            false,
        );
    }

    // ------------------------------------------------------------------
    // Main Canvas: Specialized per-artifact deterministic visual layout
    // ------------------------------------------------------------------
    match act.kind.as_str() {
        "overview" => draw_overview_body(&mut fb, act, ir.seed_value, local_t, sx, sy, accent, alpha),
        "document" => draw_document_body(&mut fb, act, local_t, sx, sy, accent, alpha),
        "code" => draw_code_body(&mut fb, act, local_t, sx, sy, accent, alpha),
        "data" => draw_data_body(&mut fb, act, local_t, sx, sy, accent, alpha),
        _ => draw_spectrum_body(&mut fb, act, local_t, sx, sy, accent, alpha),
    }

    // ------------------------------------------------------------------
    // Bottom Timeline HUD with Act Dividers & Glowing Playhead
    // ------------------------------------------------------------------
    let progress = clamp(t / duration.max(1e-6), 0.0, 1.0);
    let bar_x = 28.0 * sx;
    let bar_w = width as f32 - 56.0 * sx;
    let bar_h = 8.0 * sy;
    let bar_cy = height as f32 - 26.0 * sy;
    let track_col = (srgb_to_linear(0.14), srgb_to_linear(0.20), srgb_to_linear(0.32));
    draw_glow_bar(&mut fb, bar_x, bar_cy - bar_h * 0.5, bar_w, bar_h, bar_h * 0.5, track_col, 0.85, 0.0);
    draw_glow_bar(&mut fb, bar_x, bar_cy - bar_h * 0.5, (bar_w * progress).max(2.0), bar_h, bar_h * 0.5, accent, 0.96, 0.20);

    // Act boundary ticks
    for b_idx in 1..num_acts {
        let tx = bar_x + bar_w * (b_idx as f32 / num_acts as f32);
        let ix = tx as usize;
        let y0 = (bar_cy - bar_h * 1.1).max(0.0) as usize;
        let y1 = ((bar_cy + bar_h * 1.1) as usize + 1).min(height);
        if ix < width {
            for y in y0..y1 {
                fb.blend_additive(y * width + ix, 0.72, 0.86, 1.0, 0.45);
            }
        }
    }

    // Glowing playhead dot
    let hx = bar_x + bar_w * progress;
    let hr = 7.0 * sy;
    let hg = hr * 3.0 + 2.0;
    let x0 = (hx - hg).max(0.0) as usize;
    let x1 = ((hx + hg) as usize + 1).min(width);
    let y0 = (bar_cy - hg).max(0.0) as usize;
    let y1 = ((bar_cy + hg) as usize + 1).min(height);
    for y in y0..y1 {
        let row_off = y * width;
        let py = y as f32 + 0.5;
        for x in x0..x1 {
            let d = sd_circle(x as f32 + 0.5, py, hx, bar_cy, hr);
            let idx = row_off + x;
            if d < hg {
                let g = smooth_glow_kernel(d, hr * 0.85, hg) * 0.52;
                if g > 0.0 {
                    fb.blend_additive(idx, accent.0, accent.1, accent.2, g);
                }
            }
            let cov = 1.0 - smoothstep(-0.55, 0.55, d);
            if cov > 0.0 {
                fb.blend_over(idx, 0.98, 1.0, 1.04, cov);
            }
        }
    }

    fb
}

pub fn render_ir_frame(
    ir: &SceneIr,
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
        render_ir_subframe(ir, base_t, duration, width, height)
    } else {
        let shutter_dt = 0.5 / fps;
        let act_dur = ir.act_duration_s as f32;
        let act_idx = ((base_t / act_dur).floor() as usize).min(ir.acts.len() - 1);
        let act_start = act_idx as f32 * act_dur;
        let act_end = (act_start + act_dur - 1e-4).max(act_start);
        let mut accum = LinearFrameBuffer::new(width, height);
        let inv_s = 1.0 / samples as f32;
        for s in 0..samples {
            let sub_t = (base_t + ((s as f32 + 0.5) / samples as f32) * shutter_dt)
                .clamp(act_start, act_end);
            let sub = render_ir_subframe(ir, sub_t, duration, width, height);
            accum.accumulate_scaled(&sub, inv_s);
        }
        accum
    };

    encode_bgr24_bottom_up(&fb, 0.24)
}
