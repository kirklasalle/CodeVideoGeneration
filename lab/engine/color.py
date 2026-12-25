"""Color science: IEC 61966-2-1 sRGB <-> linear light, ACES Filmic, IGN dither."""

from __future__ import annotations

import math

from .math_easing import clamp


def srgb_to_linear(c: float) -> float:
    c = clamp(c, 0.0, 1.0)
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def linear_to_srgb(l: float) -> float:
    l = clamp(l, 0.0, 1.0)
    if l <= 0.0031308:
        return 12.92 * l
    return 1.055 * (l ** (1.0 / 2.4)) - 0.055


def aces_filmic(x: float) -> float:
    """Narkowicz (2015) ACES Filmic tone-mapping curve for smooth highlight roll-off."""
    if x <= 0.0:
        return 0.0
    a = 2.51
    b = 0.03
    c = 2.43
    d = 0.59
    e = 0.14
    return clamp((x * (a * x + b)) / (x * (c * x + d) + e), 0.0, 1.0)


def ign_dither(x: int, y: int) -> float:
    """
    Deterministic Interleaved Gradient Noise (Jimenez 2014) centered in [-0.5, +0.5].
    Breaks up 8-bit dark gradient banding without temporal flicker or random state.
    """
    v = 52.9829189 * ((0.06711056 * x + 0.00583715 * y) % 1.0)
    return (v % 1.0) - 0.5


def linear_to_srgb_lut_4096() -> tuple[float, ...]:
    """Optional float sRGB LUT for fast post-processing before IGN dithering."""
    return tuple(linear_to_srgb(i / 4095.0) for i in range(4096))


# Precompute 4096-entry LUT mapping linear [0..1] -> sRGB float [0..1]
LINEAR_TO_SRGB_LUT: tuple[float, ...] = linear_to_srgb_lut_4096()


def fast_linear_to_srgb(l: float) -> float:
    if l <= 0.0:
        return 0.0
    if l >= 1.0:
        return 1.0
    pos = l * 4095.0
    idx = int(pos)
    if idx >= 4095:
        return LINEAR_TO_SRGB_LUT[4095]
    frac = pos - idx
    a = LINEAR_TO_SRGB_LUT[idx]
    b = LINEAR_TO_SRGB_LUT[idx + 1]
    return a + (b - a) * frac
