//! Analytical 2D Signed Distance Fields (SDFs) and compact C1 glow kernel.

use crate::math::clamp;

#[inline]
pub fn sd_circle(px: f32, py: f32, cx: f32, cy: f32, r: f32) -> f32 {
    (px - cx).hypot(py - cy) - r
}

#[inline]
pub fn sd_rounded_box(
    px: f32,
    py: f32,
    cx: f32,
    cy: f32,
    half_w: f32,
    half_h: f32,
    radius: f32,
) -> f32 {
    let qx = (px - cx).abs() - half_w + radius;
    let qy = (py - cy).abs() - half_h + radius;
    let mx = qx.max(0.0);
    let my = qy.max(0.0);
    mx.hypot(my) + qx.max(qy).min(0.0) - radius
}

#[inline]
pub fn sd_segment(px: f32, py: f32, ax: f32, ay: f32, bx: f32, by: f32) -> f32 {
    let pax = px - ax;
    let pay = py - ay;
    let bax = bx - ax;
    let bay = by - ay;
    let denom = bax * bax + bay * bay;
    let h = if denom == 0.0 {
        0.0
    } else {
        clamp((pax * bax + pay * bay) / denom, 0.0, 1.0)
    };
    (pax - bax * h).hypot(pay - bay * h)
}

/// Gradient-normalized approximate signed distance to an axis-aligned ellipse.
#[inline]
pub fn sd_ellipse_approx(px: f32, py: f32, cx: f32, cy: f32, rx: f32, ry: f32) -> f32 {
    if rx <= 0.0 || ry <= 0.0 {
        return (px - cx).hypot(py - cy);
    }
    let nx = (px - cx) / rx;
    let ny = (py - cy) / ry;
    let k0 = nx.hypot(ny);
    if k0 < 1e-6 {
        return -rx.min(ry);
    }
    let k1 = (nx / rx).hypot(ny / ry);
    k0 * (k0 - 1.0) / k1.max(1e-6)
}

/// Compact C1 smooth-zero glow kernel: exp(-d / sigma) * (1 - (d / R)^2)^2.
/// Guarantees zero value AND zero slope at dist == max_radius (no box seams).
#[inline]
pub fn smooth_glow_kernel(dist: f32, sigma: f32, max_radius: f32) -> f32 {
    if max_radius <= 0.0 || dist >= max_radius {
        return 0.0;
    }
    let d = dist.max(0.0);
    let u = d / max_radius;
    let w = 1.0 - u * u;
    (-d / sigma.max(1e-6)).exp() * (w * w)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn glow_kernel_c1_zero_at_boundary() {
        let r = 20.0;
        let sigma = 6.0;
        assert_eq!(smooth_glow_kernel(r, sigma, r), 0.0);
        assert_eq!(smooth_glow_kernel(r + 5.0, sigma, r), 0.0);
        let eps = 0.01;
        let near = smooth_glow_kernel(r - eps, sigma, r);
        assert!(near >= 0.0 && near < 1e-6);
    }
}
