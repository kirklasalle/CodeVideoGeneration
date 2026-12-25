"""Core scalar math, easing curves, 2D rotation, and analytical spring ODE."""

from __future__ import annotations

import math
from typing import Tuple


def clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    if x < lo:
        return lo
    if x > hi:
        return hi
    return x


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def smoothstep(edge0: float, edge1: float, x: float) -> float:
    if edge1 == edge0:
        return 0.0
    t = clamp((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def ease_in_out_cubic(t: float) -> float:
    t = clamp(t, 0.0, 1.0)
    if t < 0.5:
        return 4.0 * t * t * t
    p = -2.0 * t + 2.0
    return 1.0 - (p * p * p) / 2.0


def rotate_2d(x: float, y: float, angle_rad: float) -> Tuple[float, float]:
    c = math.cos(angle_rad)
    s = math.sin(angle_rad)
    return (x * c - y * s, x * s + y * c)


def spring_damped(
    t: float,
    stiffness: float = 110.0,
    damping: float = 13.5,
    mass: float = 1.0,
) -> float:
    """
    Analytical step response of a damped harmonic oscillator starting at 0
    with zero initial velocity, settling toward 1.0. Frame-pure (no state).
    """
    if t <= 0.0:
        return 0.0
    omega0 = math.sqrt(stiffness / mass)
    zeta = damping / (2.0 * math.sqrt(stiffness * mass))
    if zeta < 1.0:
        s_term = math.sqrt(1.0 - zeta * zeta)
        omega_d = omega0 * s_term
        env = math.exp(-zeta * omega0 * t)
        return 1.0 - env * (math.cos(omega_d * t) + (zeta / s_term) * math.sin(omega_d * t))
    if zeta == 1.0:
        return 1.0 - math.exp(-omega0 * t) * (1.0 + omega0 * t)
    s = math.sqrt(zeta * zeta - 1.0)
    r1 = -omega0 * (zeta - s)
    r2 = -omega0 * (zeta + s)
    c1 = r2 / (r2 - r1)
    c2 = -r1 / (r2 - r1)
    return 1.0 - (c1 * math.exp(r1 * t) + c2 * math.exp(r2 * t))
