"""Analytical 2D Signed Distance Fields (SDFs) and C1 compact glow kernel."""

from __future__ import annotations

import math

from .math_easing import clamp


def sd_circle(px: float, py: float, cx: float, cy: float, r: float) -> float:
    return math.hypot(px - cx, py - cy) - r


def sd_rounded_box(
    px: float,
    py: float,
    cx: float,
    cy: float,
    half_w: float,
    half_h: float,
    radius: float,
) -> float:
    qx = abs(px - cx) - half_w + radius
    qy = abs(py - cy) - half_h + radius
    mx = qx if qx > 0.0 else 0.0
    my = qy if qy > 0.0 else 0.0
    return math.hypot(mx, my) + min(max(qx, qy), 0.0) - radius


def sd_segment(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    pax = px - ax
    pay = py - ay
    bax = bx - ax
    bay = by - ay
    denom = bax * bax + bay * bay
    h = 0.0 if denom == 0.0 else clamp((pax * bax + pay * bay) / denom, 0.0, 1.0)
    return math.hypot(pax - bax * h, pay - bay * h)


def sd_ellipse_approx(px: float, py: float, cx: float, cy: float, rx: float, ry: float) -> float:
    """
    Gradient-normalized approximate signed distance to an axis-aligned ellipse.
    Smooth and accurate near the boundary for crisp antialiased orbital guides.
    """
    if rx <= 0.0 or ry <= 0.0:
        return math.hypot(px - cx, py - cy)
    x = px - cx
    y = py - cy
    nx = x / rx
    ny = y / ry
    k0 = math.hypot(nx, ny)
    if k0 < 1e-6:
        return -min(rx, ry)
    k1 = math.hypot(nx / rx, ny / ry)
    return k0 * (k0 - 1.0) / max(k1, 1e-6)


def smooth_glow_kernel(dist: float, sigma: float, max_radius: float) -> float:
    """
    Compact C1 smooth-zero glow kernel:
        exp(-d / sigma) * (1 - (d / R)^2)^2  for d < R, else 0.0.
    Guarantees zero value AND zero slope at dist == max_radius so halos never
    show rectangular bounding-box clipping seams.
    """
    if max_radius <= 0.0 or dist >= max_radius:
        return 0.0
    d = 0.0 if dist < 0.0 else dist
    u = d / max_radius
    w = 1.0 - u * u
    return math.exp(-d / max(sigma, 1e-6)) * (w * w)
