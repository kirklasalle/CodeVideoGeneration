"""Linear HDR post-processing: vignette -> ACES Filmic -> sRGB -> IGN dither -> BGR24."""

from __future__ import annotations

import math

from .color import aces_filmic, fast_linear_to_srgb, ign_dither
from .framebuffer import LinearFrameBuffer, row_stride_bgr24
from .math_easing import clamp, smoothstep


def encode_bgr24_bottom_up(fb: LinearFrameBuffer, vignette_strength: float = 0.28) -> bytes:
    """
    Convert a top-down linear HDR framebuffer into a bottom-up, 4-byte-row-aligned
    24-bit BGR (BI_RGB) byte buffer ready for RIFF AVI '00db' chunks.
    """
    width = fb.width
    height = fb.height
    stride = row_stride_bgr24(width)
    out = bytearray(stride * height)

    r_buf = fb.r
    g_buf = fb.g
    b_buf = fb.b

    cx = width * 0.5
    cy = height * 0.48
    inv_max_r = 1.0 / max(math.hypot(cx, cy), 1.0)

    for y_top in range(height):
        src_row = y_top * width
        y_bottom = height - 1 - y_top
        dst_row = y_bottom * stride
        dy = (y_top + 0.5 - cy) * inv_max_r

        for x in range(width):
            idx = src_row + x
            dx = (x + 0.5 - cx) * inv_max_r
            dist = math.hypot(dx, dy)
            vig = 1.0 - vignette_strength * smoothstep(0.45, 1.25, dist)

            # Vignette -> ACES Filmic tone mapping -> sRGB transfer -> IGN dither
            r = fast_linear_to_srgb(aces_filmic(r_buf[idx] * vig))
            g = fast_linear_to_srgb(aces_filmic(g_buf[idx] * vig))
            b = fast_linear_to_srgb(aces_filmic(b_buf[idx] * vig))

            dither = ign_dither(x, y_top)
            p = dst_row + x * 3
            out[p] = int(clamp(b * 255.0 + dither + 0.5, 0.0, 255.0))      # B
            out[p + 1] = int(clamp(g * 255.0 + dither + 0.5, 0.0, 255.0))  # G
            out[p + 2] = int(clamp(r * 255.0 + dither + 0.5, 0.0, 255.0))  # R

    return bytes(out)
