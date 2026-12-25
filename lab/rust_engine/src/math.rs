//! Core scalar math, easing curves, 2D rotation, and analytical spring ODE.

#[inline]
pub fn clamp(x: f32, lo: f32, hi: f32) -> f32 {
    x.clamp(lo, hi)
}

#[inline]
pub fn lerp(a: f32, b: f32, t: f32) -> f32 {
    a + (b - a) * t
}

#[inline]
pub fn smoothstep(edge0: f32, edge1: f32, x: f32) -> f32 {
    if edge1 == edge0 {
        return 0.0;
    }
    let t = clamp((x - edge0) / (edge1 - edge0), 0.0, 1.0);
    t * t * (3.0 - 2.0 * t)
}

#[inline]
pub fn ease_in_out_cubic(t: f32) -> f32 {
    let t = clamp(t, 0.0, 1.0);
    if t < 0.5 {
        4.0 * t * t * t
    } else {
        let p = -2.0 * t + 2.0;
        1.0 - (p * p * p) * 0.5
    }
}

#[inline]
pub fn rotate_2d(x: f32, y: f32, angle_rad: f32) -> (f32, f32) {
    let (s, c) = angle_rad.sin_cos();
    (x * c - y * s, x * s + y * c)
}

/// Analytical step response of a damped harmonic oscillator starting at 0
/// with zero initial velocity, settling toward 1.0. Frame-pure (no state).
pub fn spring_damped(t: f32, stiffness: f32, damping: f32, mass: f32) -> f32 {
    if t <= 0.0 {
        return 0.0;
    }
    let omega0 = (stiffness / mass).sqrt();
    let zeta = damping / (2.0 * (stiffness * mass).sqrt());
    if zeta < 1.0 {
        let s_term = (1.0 - zeta * zeta).sqrt();
        let omega_d = omega0 * s_term;
        let env = (-zeta * omega0 * t).exp();
        1.0 - env * ((omega_d * t).cos() + (zeta / s_term) * (omega_d * t).sin())
    } else if zeta == 1.0 {
        1.0 - (-omega0 * t).exp() * (1.0 + omega0 * t)
    } else {
        let s = (zeta * zeta - 1.0).sqrt();
        let r1 = -omega0 * (zeta - s);
        let r2 = -omega0 * (zeta + s);
        let c1 = r2 / (r2 - r1);
        let c2 = -r1 / (r2 - r1);
        1.0 - (c1 * (r1 * t).exp() + c2 * (r2 * t).exp())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn spring_regimes_settle_to_one() {
        assert_eq!(spring_damped(0.0, 110.0, 13.5, 1.0), 0.0);
        // Underdamped
        assert!((spring_damped(5.0, 110.0, 13.5, 1.0) - 1.0).abs() < 1e-3);
        // Critically damped (zeta = 1.0 when c = 2*sqrt(k*m))
        let crit = spring_damped(5.0, 100.0, 20.0, 1.0);
        assert!((crit - 1.0).abs() < 1e-3);
        // Overdamped
        let over = spring_damped(5.0, 100.0, 30.0, 1.0);
        assert!((over - 1.0).abs() < 1e-2);
    }
}
