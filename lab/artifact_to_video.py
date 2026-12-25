#!/usr/bin/env python3
"""
Universal Artifact-to-Video Compiler CLI (Zero External Dependencies)
=====================================================================
Compiles ANY combination of files or directories (Markdown, source code, CSV,
JSON, WAV audio, or arbitrary binaries) into a Canonical Scene IR JSON file,
then invokes the zero-crate native Rust HD renderer to produce a verified,
audio-visual multi-act AVI film.

Usage:
  python lab/artifact_to_video.py PRD.md lab/rust_engine/src/scene.rs lab/sample_artifacts/video_benchmarks.csv lab/sample_artifacts/pipeline_spec.json --output lab/output/artifacts_compiled.avi --check-determinism
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from engine.artifacts import compile_artifacts_to_ir  # noqa: E402
from engine.vision_llm import VlmConfig  # noqa: E402


def main() -> None:
    default_ir = SCRIPT_DIR / "output" / "scene_ir.json"
    default_avi = SCRIPT_DIR / "output" / "artifacts_compiled.avi"
    rust_exe = "pure_code_video_rs.exe" if os.name == "nt" else "pure_code_video_rs"
    default_rust_bin = SCRIPT_DIR / "rust_engine" / "target" / "release" / rust_exe

    parser = argparse.ArgumentParser(
        description="Compile ANY artifacts into a Canonical Scene IR JSON and deterministic HD video."
    )
    parser.add_argument("artifacts", nargs="+", type=Path, help="Input artifact files or directories.")
    parser.add_argument("--title", default="CodeVideoGeneration Film", help="Film title shown in Act 1 overview.")
    parser.add_argument("--width", type=int, default=640, help="Output video width (default: 640)")
    parser.add_argument("--height", type=int, default=360, help="Output video height (default: 360)")
    parser.add_argument("--fps", type=int, default=30, help="Output frame rate (default: 30)")
    parser.add_argument("--act-duration", type=float, default=2.4, help="Seconds per act (default: 2.4)")
    parser.add_argument("--samples", type=int, default=2, help="Motion-blur sub-frame samples (default: 2)")
    parser.add_argument("--ir-out", type=Path, default=default_ir, help=f"Output Scene IR JSON (default: {default_ir})")
    parser.add_argument("--output", type=Path, default=default_avi, help=f"Output AVI path (default: {default_avi})")
    parser.add_argument("--rust-bin", type=Path, default=default_rust_bin, help="Path to native Rust renderer binary")
    parser.add_argument("--ir-only", action="store_true", help="Emit Canonical Scene IR JSON only without rendering.")
    parser.add_argument("--check-determinism", action="store_true", help="Run Rust out-of-order determinism check.")
    parser.add_argument(
        "--vlm-backend",
        choices=("none", "auto", "ollama", "llamacpp"),
        default="none",
        help="Optional local Vision LLM backend to enrich image artifacts (default: none).",
    )
    parser.add_argument("--vlm-url", default=None, help="Override local VLM server base URL.")
    parser.add_argument("--vlm-model", default="qwen3-vl:2b", help="Local VLM model name (default: qwen3-vl:2b).")
    parser.add_argument("--vlm-num-ctx", type=int, default=2048, help="Context size cap for 4 GB VRAM safety (default: 2048).")
    parser.add_argument("--vlm-max-dim", type=int, default=640, help="Max image side sent to VLM (default: 640).")
    parser.add_argument(
        "--audio-mode",
        choices=("mix", "passthrough", "synth"),
        default="mix",
        help="Audio handling for WAV artifacts: mix (ducked synth bed), passthrough, or synth (default: mix).",
    )
    parser.add_argument(
        "--pipe-ffmpeg",
        action="store_true",
        help="Stream directly to FFmpeg (auto-enabled for .mp4/.mkv/.mov/.webm outputs).",
    )
    parser.add_argument(
        "--ffmpeg-codec",
        choices=("auto", "h264_nvenc", "hevc_nvenc", "libx264", "libsvtav1"),
        default="auto",
        help="Video encoder for --pipe-ffmpeg (default: auto = h264_nvenc with libx264 fallback).",
    )
    parser.add_argument(
        "--crf",
        type=int,
        default=None,
        help="Optional quality target (CQ/CRF 0..63) for FFmpeg encoding.",
    )
    parser.add_argument(
        "--vlm-allow-remote",
        action="store_true",
        help="Allow non-loopback VLM URLs (disabled by default for SSRF protection).",
    )
    args = parser.parse_args()

    vlm_cfg = None
    if args.vlm_backend != "none":
        vlm_cfg = VlmConfig(
            backend=args.vlm_backend,
            base_url=args.vlm_url,
            model=args.vlm_model,
            num_ctx=args.vlm_num_ctx,
            max_image_dim=args.vlm_max_dim,
            allow_remote_url=args.vlm_allow_remote,
        )

    ir = compile_artifacts_to_ir(
        args.artifacts,
        title=args.title,
        width=args.width,
        height=args.height,
        fps=args.fps,
        act_duration_s=args.act_duration,
        vlm_cfg=vlm_cfg,
        unload_ollama=(vlm_cfg is not None),
        audio_mode=args.audio_mode,
    )

    args.ir_out.parent.mkdir(parents=True, exist_ok=True)
    args.ir_out.write_text(json.dumps(ir, indent=2), encoding="utf-8")
    print(
        f"Compiled {ir['artifact_count']} artifact(s) ({len(ir['acts'])} acts, "
        f"seed={ir['seed_hash']}) -> {args.ir_out}"
    )

    if args.ir_only:
        return

    if not args.rust_bin.exists():
        print(
            f"Native Rust binary not found at {args.rust_bin}. "
            "Build it with: cargo build --release --manifest-path lab\\rust_engine\\Cargo.toml",
            file=sys.stderr,
        )
        sys.exit(1)

    cmd = [
        str(args.rust_bin),
        "--scene-ir", str(args.ir_out),
        "--width", str(args.width),
        "--height", str(args.height),
        "--fps", str(args.fps),
        "--samples", str(args.samples),
        "--audio-mode", str(args.audio_mode),
        "--output", str(args.output),
    ]
    if args.pipe_ffmpeg or args.output.suffix.lower() in (".mp4", ".mkv", ".mov", ".webm"):
        cmd.extend(["--pipe-ffmpeg", "--ffmpeg-codec", str(args.ffmpeg_codec)])
    if args.crf is not None:
        cmd.extend(["--crf", str(args.crf)])
    if args.check_determinism:
        cmd.append("--check-determinism")

    print(f"Dispatching to Rust HD backend: {' '.join(cmd)}")
    proc = subprocess.run(cmd, check=False)
    sys.exit(proc.returncode)


if __name__ == "__main__":
    main()
