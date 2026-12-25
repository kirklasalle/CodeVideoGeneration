"""Linear HDR floating-point framebuffer with straight-alpha source-over & additive compositing."""

from __future__ import annotations

from typing import List


def row_stride_bgr24(width: int) -> int:
    """Windows BI_RGB requires each scanline to be padded to a 4-byte boundary."""
    return (width * 3 + 3) & ~3


class LinearFrameBuffer:
    """Top-down linear-light HDR RGB framebuffer (values may exceed 1.0 before tone map)."""

    __slots__ = ("width", "height", "r", "g", "b")

    def __init__(self, width: int, height: int) -> None:
        self.width = width
        self.height = height
        n = width * height
        self.r: List[float] = [0.0] * n
        self.g: List[float] = [0.0] * n
        self.b: List[float] = [0.0] * n

    def blend_additive(self, idx: int, cr: float, cg: float, cb: float, weight: float) -> None:
        self.r[idx] += cr * weight
        self.g[idx] += cg * weight
        self.b[idx] += cb * weight

    def blend_over(self, idx: int, cr: float, cg: float, cb: float, alpha: float) -> None:
        inv = 1.0 - alpha
        self.r[idx] = cr * alpha + self.r[idx] * inv
        self.g[idx] = cg * alpha + self.g[idx] * inv
        self.b[idx] = cb * alpha + self.b[idx] * inv

    def accumulate_scaled(self, other: "LinearFrameBuffer", scale: float) -> None:
        r_dst, g_dst, b_dst = self.r, self.g, self.b
        r_src, g_src, b_src = other.r, other.g, other.b
        for i in range(len(r_dst)):
            r_dst[i] += r_src[i] * scale
            g_dst[i] += g_src[i] * scale
            b_dst[i] += b_src[i] * scale
