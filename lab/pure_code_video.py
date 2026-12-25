#!/usr/bin/env python3
"""
Factored Pure-Code Video & Audio CLI (Zero External Dependencies)
=================================================================
Thin command-line wrapper over the modular `lab/engine/` package.

Usage:
  python lab/pure_code_video.py
  python lab/pure_code_video.py --width 320 --height 180 --fps 24 --duration 2.0 --workers 4
  python lab/pure_code_video.py --motion-blur-samples 4 --output lab/output/blurred_py.avi
"""

from __future__ import annotations

import argparse
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import List, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from engine import (  # noqa: E402
    render_audio_chunk,
    render_frame,
    row_stride_bgr24,
    stream_avi_to_ffmpeg,
    write_avi,
)

__all__ = ["render_audio_chunk", "render_frame", "row_stride_bgr24", "write_avi"]


def _render_frame_worker(args: Tuple[int, int, int, int, float, int]) -> bytes:
    """Top-level worker required for Windows ProcessPoolExecutor ('spawn')."""
    frame_idx, total_frames, width, height, fps, motion_blur_samples = args
    return render_frame(frame_idx, total_frames, width, height, fps, motion_blur_samples)


def main() -> None:
    default_out = SCRIPT_DIR / "output" / "pure_code_demo_py.avi"
    parser = argparse.ArgumentParser(
        description="Zero-dependency factored pure-Python video & stereo audio AVI generator."
    )
    parser.add_argument("--width", type=int, default=320, help="Video width in pixels (default: 320)")
    parser.add_argument("--height", type=int, default=180, help="Video height in pixels (default: 180)")
    parser.add_argument("--fps", type=int, default=24, help="Frames per second (default: 24)")
    parser.add_argument("--duration", type=float, default=2.0, help="Duration in seconds (default: 2.0)")
    parser.add_argument("--sample-rate", type=int, default=48000, help="Audio sample rate in Hz (default: 48000)")
    parser.add_argument("--channels", type=int, choices=(1, 2), default=2, help="Audio channels (default: 2)")
    parser.add_argument(
        "--motion-blur-samples",
        type=int,
        default=1,
        help="Sub-frame temporal samples across 180-deg shutter (default: 1)",
    )
    parser.add_argument("--workers", type=int, default=1, help="Parallel worker processes (default: 1)")
    parser.add_argument(
        "--pipe-ffmpeg",
        action="store_true",
        help="Stream frames directly to FFmpeg (auto-enabled for .mp4/.mkv/.mov/.webm outputs).",
    )
    parser.add_argument(
        "--ffmpeg-codec",
        choices=("auto", "h264_nvenc", "hevc_nvenc", "libx264", "libsvtav1"),
        default="auto",
        help="Video encoder for --pipe-ffmpeg (default: auto).",
    )
    parser.add_argument("--crf", type=int, default=None, help="Optional CQ/CRF target for FFmpeg encoding.")
    parser.add_argument("--output", type=Path, default=default_out, help=f"Output path (default: {default_out})")
    args = parser.parse_args()

    fps_num = args.fps
    fps_den = 1
    total_frames = int(round(args.duration * fps_num / fps_den))
    total_samples = int(round(total_frames * args.sample_rate * fps_den / fps_num))

    print(
        f"Rendering [Python] {args.width}x{args.height} @ {args.fps} fps, {args.duration:.2f}s "
        f"({total_frames} frames, {args.motion_blur_samples}x blur, "
        f"{args.channels}ch {args.sample_rate} Hz, {args.workers} worker(s))..."
    )
    t0 = time.perf_counter()

    tasks = [
        (i, total_frames, args.width, args.height, float(args.fps), args.motion_blur_samples)
        for i in range(total_frames)
    ]

    if args.workers > 1:
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            video_frames = list(pool.map(_render_frame_worker, tasks))
    else:
        video_frames = [_render_frame_worker(task) for task in tasks]

    audio_chunks: List[bytes] = []
    emitted_samples = 0
    for i in range(total_frames):
        target_samples = int(round((i + 1) * args.sample_rate * fps_den / fps_num))
        chunk_samples = target_samples - emitted_samples
        audio_chunks.append(
            render_audio_chunk(chunk_samples, args.sample_rate, emitted_samples, total_samples, args.channels)
        )
        emitted_samples += chunk_samples

    use_ffmpeg = args.pipe_ffmpeg or args.output.suffix.lower() in (".mp4", ".mkv", ".mov", ".webm")
    if use_ffmpeg:
        enc = stream_avi_to_ffmpeg(
            args.output,
            width=args.width,
            height=args.height,
            fps_num=fps_num,
            fps_den=fps_den,
            sample_rate=args.sample_rate,
            video_frames=video_frames,
            audio_chunks=audio_chunks,
            audio_channels=args.channels,
            codec=args.ffmpeg_codec,
            crf=args.crf,
        )
        print(f"Encoded directly via FFmpeg ({enc}) with zero intermediate AVI on disk.")
    else:
        write_avi(
            args.output,
            width=args.width,
            height=args.height,
            fps_num=fps_num,
            fps_den=fps_den,
            sample_rate=args.sample_rate,
            video_frames=video_frames,
            audio_chunks=audio_chunks,
            audio_channels=args.channels,
        )

    elapsed = time.perf_counter() - t0
    size_mb = args.output.stat().st_size / (1024 * 1024)
    print(f"Done in {elapsed:.2f}s ({total_frames / max(elapsed, 1e-6):.1f} fps) -> {args.output} ({size_mb:.2f} MB)")


if __name__ == "__main__":
    main()
