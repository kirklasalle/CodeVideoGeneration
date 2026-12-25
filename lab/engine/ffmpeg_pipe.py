"""Optional FFmpeg subprocess pipe, capability probing, ffprobe verification & keyframe extraction.

Keeps core `lab/engine/` strictly zero-dependency (Python 3 stdlib only). When `ffmpeg`
is installed on PATH (or at `G:\\Program Files\\FFmpeg\\bin` on Windows), enables direct
streaming compressed export (`h264_nvenc`, `hevc_nvenc`, `libx264`, `libsvtav1`) with
zero intermediate `.avi` files written to disk.
"""

from __future__ import annotations

import json
import os
import shutil
import struct
import subprocess
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from .framebuffer import row_stride_bgr24

WINDOWS_FFMPEG_FALLBACK_DIR = Path(r"G:\Program Files\FFmpeg\bin")

_CAP_CACHE: Optional[Dict[str, Any]] = None
_CAP_LOCK = threading.Lock()


def find_media_tool(name: str = "ffmpeg") -> Optional[Path]:
    """Locate `ffmpeg` or `ffprobe` on PATH or the Windows G: portable install directory."""
    found = shutil.which(name)
    if found:
        return Path(found)
    if os.name == "nt":
        exe = name if name.lower().endswith(".exe") else f"{name}.exe"
        candidate = WINDOWS_FFMPEG_FALLBACK_DIR / exe
        if candidate.exists():
            return candidate
    return None


def _probe_encoder(ffmpeg_bin: Path, encoder: str, width: int = 320, height: int = 180) -> bool:
    ew = width + (width & 1)
    eh = height + (height & 1)
    try:
        if encoder in ("h264_nvenc", "hevc_nvenc"):
            proc = subprocess.run(
                [
                    str(ffmpeg_bin),
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    f"color=black:s={ew}x{eh}:d=0.04",
                    "-frames:v",
                    "1",
                    "-c:v",
                    encoder,
                    "-f",
                    "null",
                    "-",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=8,
                check=False,
            )
            return proc.returncode == 0
        proc = subprocess.run(
            [str(ffmpeg_bin), "-hide_banner", "-encoders"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        return proc.returncode == 0 and encoder in (proc.stdout or "")
    except Exception:
        return False


def probe_ffmpeg_capabilities(*, force_refresh: bool = False) -> Dict[str, Any]:
    """Cached probe of local FFmpeg/ffprobe paths and encoder support."""
    global _CAP_CACHE
    with _CAP_LOCK:
        if _CAP_CACHE is not None and not force_refresh:
            return dict(_CAP_CACHE)

        ffmpeg_bin = find_media_tool("ffmpeg")
        ffprobe_bin = find_media_tool("ffprobe")
        if ffmpeg_bin is None:
            caps: Dict[str, Any] = {
                "available": False,
                "ffmpeg_path": None,
                "ffprobe_path": str(ffprobe_bin) if ffprobe_bin else None,
                "h264_nvenc": False,
                "hevc_nvenc": False,
                "libx264": False,
                "libsvtav1": False,
                "libaom_av1": False,
            }
        else:
            caps = {
                "available": True,
                "ffmpeg_path": str(ffmpeg_bin),
                "ffprobe_path": str(ffprobe_bin) if ffprobe_bin else None,
                "h264_nvenc": _probe_encoder(ffmpeg_bin, "h264_nvenc"),
                "hevc_nvenc": _probe_encoder(ffmpeg_bin, "hevc_nvenc"),
                "libx264": _probe_encoder(ffmpeg_bin, "libx264"),
                "libsvtav1": _probe_encoder(ffmpeg_bin, "libsvtav1"),
                "libaom_av1": _probe_encoder(ffmpeg_bin, "libaom-av1"),
            }
        _CAP_CACHE = caps
        return dict(caps)


def _select_encoder(ffmpeg_bin: Path, width: int, height: int, codec: str) -> str:
    req = (codec or "auto").strip().lower()
    if req == "auto":
        if _probe_encoder(ffmpeg_bin, "h264_nvenc", width, height):
            return "h264_nvenc"
        return "libx264"
    if req in ("h264_nvenc", "hevc_nvenc"):
        if not _probe_encoder(ffmpeg_bin, req, width, height):
            raise RuntimeError(f"{req} is unavailable on this GPU/driver/FFmpeg build.")
        return req
    if req in ("libx264", "x264", "h264"):
        return "libx264"
    if req in ("libsvtav1", "av1"):
        if _probe_encoder(ffmpeg_bin, "libsvtav1"):
            return "libsvtav1"
        if _probe_encoder(ffmpeg_bin, "libaom-av1"):
            return "libaom-av1"
        raise RuntimeError("Neither libsvtav1 nor libaom-av1 is available in this FFmpeg build.")
    raise ValueError(f"Unsupported FFmpeg codec: {codec!r}")


def _build_avi_header_bytes(
    width: int,
    height: int,
    fps_num: int,
    fps_den: int,
    sample_rate: int,
    num_frames: int,
    total_audio_bytes: int,
    max_audio_chunk: int,
    movi_body_len: int,
    audio_channels: int,
) -> bytes:
    def _chunk(fourcc: bytes, payload: bytes) -> bytes:
        hdr = fourcc + struct.pack("<I", len(payload))
        return hdr + payload + (b"\x00" if (len(payload) & 1) else b"")

    def _list(ltype: bytes, body: bytes) -> bytes:
        return _chunk(b"LIST", ltype + body)

    stride = row_stride_bgr24(width)
    frame_size = stride * height
    fps = fps_num / fps_den
    us_per_frame = int(round(1_000_000 * fps_den / fps_num))
    bits_per_sample = 16
    block_align = audio_channels * (bits_per_sample // 8)
    audio_bytes_per_sec = sample_rate * block_align
    total_audio_samples = total_audio_bytes // block_align
    max_bytes_per_sec = min(0xFFFF_FFFF, int(round(frame_size * fps + audio_bytes_per_sec)))

    avih = struct.pack(
        "<14I",
        us_per_frame,
        max_bytes_per_sec,
        0,
        0x00000110,
        num_frames,
        0,
        2,
        frame_size,
        width,
        height,
        0, 0, 0, 0,
    )
    v_strh = struct.pack(
        "<4s4sIHH8I4h",
        b"vids", b"DIB ", 0, 0, 0, 0, fps_den, fps_num, 0, num_frames, frame_size, 0, 0,
        0, 0, width, height,
    )
    v_strf = struct.pack(
        "<IiiHHIIiiII", 40, width, height, 1, 24, 0, frame_size, 0, 0, 0, 0
    )
    v_strl = _list(b"strl", _chunk(b"strh", v_strh) + _chunk(b"strf", v_strf))

    a_strh = struct.pack(
        "<4s4sIHH8I4h",
        b"auds", b"\x00\x00\x00\x00", 0, 0, 0, 0, 1, sample_rate, 0,
        total_audio_samples, max_audio_chunk, 0, block_align,
        0, 0, 0, 0,
    )
    a_strf = struct.pack(
        "<HHIIHHH", 1, audio_channels, sample_rate, audio_bytes_per_sec, block_align, bits_per_sample, 0
    )
    a_strl = _list(b"strl", _chunk(b"strh", a_strh) + _chunk(b"strf", a_strf))
    hdrl = _list(b"hdrl", _chunk(b"avih", avih) + v_strl + a_strl)

    idx1_len = num_frames * 32
    avi_payload_len = 4 + len(hdrl) + 12 + movi_body_len + 8 + idx1_len
    riff_u32 = min(avi_payload_len, 0xFFFF_FFFF)
    movi_u32 = min(movi_body_len + 4, 0xFFFF_FFFF)
    return (
        b"RIFF" + struct.pack("<I", riff_u32) + b"AVI "
        + hdrl
        + b"LIST" + struct.pack("<I", movi_u32) + b"movi"
    )


def stream_avi_to_ffmpeg(
    output_path: Path,
    *,
    width: int,
    height: int,
    fps_num: int,
    fps_den: int,
    sample_rate: int,
    video_frames: Sequence[bytes],
    audio_chunks: Sequence[bytes],
    audio_channels: int = 2,
    codec: str = "auto",
    crf: Optional[int] = None,
) -> str:
    """Stream raw BGR24 frames + PCM audio directly into FFmpeg over stdin. Returns encoder used."""
    ffmpeg_bin = find_media_tool("ffmpeg")
    if ffmpeg_bin is None:
        raise FileNotFoundError(
            r"FFmpeg not found on PATH (or G:\Program Files\FFmpeg\bin\ffmpeg.exe)."
        )
    if len(video_frames) != len(audio_chunks):
        raise ValueError("video_frames and audio_chunks counts must match")

    encoder = _select_encoder(ffmpeg_bin, width, height, codec)
    if crf is None:
        crf = 20 if encoder in ("h264_nvenc", "hevc_nvenc") else (26 if encoder in ("libsvtav1", "libaom-av1") else 18)

    ext = output_path.suffix.lower()
    is_mp4 = ext in (".mp4", ".mov", ".m4v")
    output_path.parent.mkdir(parents=True, exist_ok=True)

    cmd: List[str] = [
        str(ffmpeg_bin),
        "-y", "-hide_banner", "-nostats", "-loglevel", "error",
        "-f", "avi", "-i", "pipe:0",
        "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2",
    ]
    if encoder == "h264_nvenc":
        cmd += ["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", str(crf), "-b:v", "0", "-pix_fmt", "yuv420p"]
    elif encoder == "hevc_nvenc":
        cmd += ["-c:v", "hevc_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", str(crf), "-b:v", "0", "-pix_fmt", "yuv420p", "-tag:v", "hvc1"]
    elif encoder == "libsvtav1":
        cmd += ["-c:v", "libsvtav1", "-preset", "8", "-crf", str(crf), "-pix_fmt", "yuv420p10le"]
    elif encoder == "libaom-av1":
        cmd += ["-c:v", "libaom-av1", "-cpu-used", "6", "-row-mt", "1", "-crf", str(crf), "-b:v", "0", "-pix_fmt", "yuv420p10le"]
    else:
        cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", str(crf), "-pix_fmt", "yuv420p"]

    if encoder in ("libsvtav1", "libaom-av1") and not is_mp4:
        cmd += ["-c:a", "libopus", "-b:a", "160k"]
    else:
        cmd += ["-c:a", "aac", "-b:a", "192k"]

    if is_mp4:
        cmd += ["-movflags", "+faststart"]
    cmd.append(str(output_path))

    movi_body_len = 0
    total_audio_bytes = 0
    max_audio_chunk = 0
    for v_data, a_data in zip(video_frames, audio_chunks):
        total_audio_bytes += len(a_data)
        max_audio_chunk = max(max_audio_chunk, len(a_data))
        movi_body_len += 8 + len(v_data) + (len(v_data) & 1)
        movi_body_len += 8 + len(a_data) + (len(a_data) & 1)

    header = _build_avi_header_bytes(
        width, height, fps_num, fps_den, sample_rate,
        len(video_frames), total_audio_bytes, max_audio_chunk, movi_body_len, audio_channels,
    )

    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    stderr_chunks: List[bytes] = []

    def _drain_stderr() -> None:
        if proc.stderr is not None:
            stderr_chunks.append(proc.stderr.read())

    err_thread = threading.Thread(target=_drain_stderr, daemon=True)
    err_thread.start()

    try:
        assert proc.stdin is not None
        proc.stdin.write(header)
        emit_idx1 = movi_body_len <= 0xFFFF_FFFF
        idx1_entries: List[bytes] = []
        offset_from_movi = 4
        for v_data, a_data in zip(video_frames, audio_chunks):
            proc.stdin.write(b"00db" + struct.pack("<I", len(v_data)))
            proc.stdin.write(v_data)
            if len(v_data) & 1:
                proc.stdin.write(b"\x00")
            if emit_idx1:
                idx1_entries.append(struct.pack("<4sIII", b"00db", 0x10, offset_from_movi, len(v_data)))
                offset_from_movi += 8 + len(v_data) + (len(v_data) & 1)

            proc.stdin.write(b"01wb" + struct.pack("<I", len(a_data)))
            proc.stdin.write(a_data)
            if len(a_data) & 1:
                proc.stdin.write(b"\x00")
            if emit_idx1:
                idx1_entries.append(struct.pack("<4sIII", b"01wb", 0x10, offset_from_movi, len(a_data)))
                offset_from_movi += 8 + len(a_data) + (len(a_data) & 1)

        if emit_idx1:
            proc.stdin.write(b"idx1" + struct.pack("<I", len(idx1_entries) * 16))
            for entry in idx1_entries:
                proc.stdin.write(entry)
        proc.stdin.flush()
    finally:
        if proc.stdin is not None:
            proc.stdin.close()

    rc = proc.wait(timeout=300)
    err_thread.join(timeout=5)
    if rc != 0:
        err_txt = b"".join(stderr_chunks).decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"FFmpeg encode failed (exit {rc}): {err_txt}")
    return encoder


def verify_compressed_media(
    media_path: Path,
    expected_width: int,
    expected_height: int,
    expected_frames: int,
    expected_fps: float,
) -> Dict[str, Any]:
    """Inspect a compressed .mp4/.mkv via ffprobe and verify streams + A/V sync."""
    ffprobe_bin = find_media_tool("ffprobe")
    if ffprobe_bin is None:
        raise FileNotFoundError(
            r"ffprobe not found on PATH (or G:\Program Files\FFmpeg\bin\ffprobe.exe)."
        )
    proc = subprocess.run(
        [
            str(ffprobe_bin),
            "-v", "error",
            "-show_format",
            "-show_streams",
            "-of", "json",
            str(media_path),
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {(proc.stderr or proc.stdout).strip()}")

    info = json.loads(proc.stdout)
    streams = info.get("streams") or []
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if v_stream is None:
        raise AssertionError("Compressed output missing video stream.")
    if a_stream is None:
        raise AssertionError("Compressed output missing audio stream.")

    pad_w = expected_width + (expected_width & 1)
    pad_h = expected_height + (expected_height & 1)
    actual_w = int(v_stream.get("width") or 0)
    actual_h = int(v_stream.get("height") or 0)
    if actual_w != pad_w or actual_h != pad_h:
        raise AssertionError(f"Dimension mismatch: got {actual_w}x{actual_h}, expected {pad_w}x{pad_h}")

    fmt_dur = float((info.get("format") or {}).get("duration") or 0.0)
    v_dur = float(v_stream.get("duration") or fmt_dur)
    a_dur = float(a_stream.get("duration") or fmt_dur)
    expected_dur = expected_frames / max(expected_fps, 1e-6)
    sync_ms = abs(v_dur - a_dur) * 1000.0
    if abs(v_dur - expected_dur) > 0.25:
        raise AssertionError(f"Video duration mismatch: got {v_dur:.3f}s, expected {expected_dur:.3f}s")
    if sync_ms > 120.0:
        raise AssertionError(f"Compressed A/V sync drift too high: {sync_ms:.2f} ms")

    return {
        "video_codec": str(v_stream.get("codec_name") or "unknown"),
        "audio_codec": str(a_stream.get("codec_name") or "unknown"),
        "width": actual_w,
        "height": actual_h,
        "duration_s": round(fmt_dur, 3),
        "av_sync_ms": round(sync_ms, 2),
    }


def extract_keyframes_ffmpeg(
    media_path: Path,
    ir: Dict[str, Any],
    job_id: str,
    keyframes_dir: Path,
) -> List[Dict[str, Any]]:
    """Extract one PNG keyframe from the midpoint of each act using FFmpeg."""
    ffmpeg_bin = find_media_tool("ffmpeg")
    if ffmpeg_bin is None:
        return []

    out_dir = keyframes_dir / job_id
    out_dir.mkdir(parents=True, exist_ok=True)
    fps = float(ir.get("fps") or 30)
    act_dur = float(ir.get("act_duration_s") or 2.4)
    acts = ir.get("acts") or []
    total_dur = len(acts) * act_dur

    results: List[Dict[str, Any]] = []
    for idx, act in enumerate(acts):
        mid_t = min((idx + 0.5) * act_dur, max(total_dur - 0.05, 0.0))
        f_idx = max(int(round(mid_t * fps)), 0)
        fname = f"act_{idx + 1:02d}_{f_idx:04d}.png"
        fpath = out_dir / fname
        proc = subprocess.run(
            [
                str(ffmpeg_bin),
                "-y", "-hide_banner", "-loglevel", "error",
                "-ss", f"{mid_t:.4f}",
                "-i", str(media_path),
                "-frames:v", "1",
                str(fpath),
            ],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if proc.returncode == 0 and fpath.exists():
            results.append(
                {
                    "act": idx + 1,
                    "kind": str(act.get("kind") or "binary"),
                    "title": str(act.get("title") or f"ACT {idx + 1}"),
                    "frame_idx": f_idx,
                    "timestamp_s": round(mid_t, 2),
                    "url": f"/keyframes/{job_id}/{fname}",
                    "path": str(fpath.resolve()),
                }
            )
    return results
