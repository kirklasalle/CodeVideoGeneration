//! Color science: IEC 61966-2-1 sRGB <-> linear light, ACES Filmic, IGN dither.

use crate::math::clamp;

#[inline]
pub fn srgb_to_linear(c: f32) -> f32 {
    let c = clamp(c, 0.0, 1.0);
    if c <= 0.04045 {
        c / 12.92
    } else {
        ((c + 0.055) / 1.055).powf(2.4)
    }
}

#[inline]
pub fn linear_to_srgb(l: f32) -> f32 {
    let l = clamp(l, 0.0, 1.0);
    if l <= 0.003_130_8 {
        12.92 * l
    } else {
        1.055 * l.powf(1.0 / 2.4) - 0.055
    }
}

/// Narkowicz (2015) ACES Filmic tone-mapping curve for smooth highlight roll-off.
#[inline]
pub fn aces_filmic(x: f32) -> f32 {
    if x <= 0.0 {
        return 0.0;
    }
    let a = 2.51;
    let b = 0.03;
    let c = 2.43;
    let d = 0.59;
    let e = 0.14;
    clamp((x * (a * x + b)) / (x * (c * x + d) + e), 0.0, 1.0)
}

/// Deterministic Interleaved Gradient Noise (Jimenez 2014) in [-0.5, +0.5].
/// Breaks up 8-bit dark gradient banding with zero flicker or random state.
#[inline]
pub fn ign_dither(x: usize, y: usize) -> f32 {
    let v = 52.982_918 * ((0.067_110_56 * (x as f32) + 0.005_837_15 * (y as f32)).fract());
    v.fract() - 0.5
}
