"""Pure-Python zero-dependency programmatic video engine & artifact compiler."""

from .artifacts import compile_artifacts_to_ir
from .audio import render_audio_chunk
from .vision_llm import VlmConfig, analyze_image, probe_backends, unload_ollama_model
from .avi_muxer import write_avi
from .color import aces_filmic, ign_dither, linear_to_srgb, srgb_to_linear
from .ffmpeg_pipe import (
    extract_keyframes_ffmpeg,
    find_media_tool,
    probe_ffmpeg_capabilities,
    stream_avi_to_ffmpeg,
    verify_compressed_media,
)
from .framebuffer import LinearFrameBuffer, row_stride_bgr24
from .math_easing import clamp, ease_in_out_cubic, lerp, rotate_2d, smoothstep, spring_damped
from .postprocess import encode_bgr24_bottom_up
from .scene import SceneConfig, render_frame, render_subframe
from .sdf import sd_circle, sd_ellipse_approx, sd_rounded_box, sd_segment, smooth_glow_kernel

__all__ = [
    "LinearFrameBuffer",
    "SceneConfig",
    "VlmConfig",
    "aces_filmic",
    "analyze_image",
    "clamp",
    "compile_artifacts_to_ir",
    "ease_in_out_cubic",
    "encode_bgr24_bottom_up",
    "extract_keyframes_ffmpeg",
    "find_media_tool",
    "ign_dither",
    "lerp",
    "linear_to_srgb",
    "probe_backends",
    "probe_ffmpeg_capabilities",
    "render_audio_chunk",
    "render_frame",
    "render_subframe",
    "rotate_2d",
    "row_stride_bgr24",
    "sd_circle",
    "sd_ellipse_approx",
    "sd_rounded_box",
    "sd_segment",
    "smooth_glow_kernel",
    "smoothstep",
    "spring_damped",
    "srgb_to_linear",
    "stream_avi_to_ffmpeg",
    "unload_ollama_model",
    "verify_compressed_media",
    "write_avi",
]
