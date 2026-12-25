//! Linear HDR post-processing: vignette -> ACES Filmic -> sRGB -> IGN dither -> BGR24.

use crate::color::{aces_filmic, ign_dither, linear_to_srgb};
use crate::framebuffer::{row_stride_bgr24, LinearFrameBuffer};
use crate::math::{clamp, smoothstep};

pub fn encode_bgr24_bottom_up(fb: &LinearFrameBuffer, vignette_strength: f32) -> Vec<u8> {
    let w = fb.width;
    let h = fb.height;
    let stride = row_stride_bgr24(w);
    let mut out = vec![0u8; stride * h];

    let cx = w as f32 * 0.5;
    let cy = h as f32 * 0.48;
    let inv_max_r = 1.0 / cx.hypot(cy).max(1.0);

    for y_top in 0..h {
        let src_row = y_top * w;
        let y_bottom = h - 1 - y_top;
        let dst_row = y_bottom * stride;
        let dy = (y_top as f32 + 0.5 - cy) * inv_max_r;

        for x in 0..w {
            let idx = src_row + x;
            let dx = (x as f32 + 0.5 - cx) * inv_max_r;
            let dist = dx.hypot(dy);
            let vig = 1.0 - vignette_strength * smoothstep(0.45, 1.25, dist);

            let r = linear_to_srgb(aces_filmic(fb.r[idx] * vig));
            let g = linear_to_srgb(aces_filmic(fb.g[idx] * vig));
            let b = linear_to_srgb(aces_filmic(fb.b[idx] * vig));

            let dither = ign_dither(x, y_top);
            let p = dst_row + x * 3;
            out[p] = clamp(b * 255.0 + dither + 0.5, 0.0, 255.0) as u8;
            out[p + 1] = clamp(g * 255.0 + dither + 0.5, 0.0, 255.0) as u8;
            out[p + 2] = clamp(r * 255.0 + dither + 0.5, 0.0, 255.0) as u8;
        }
    }

    out
}
