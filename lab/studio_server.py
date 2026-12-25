#!/usr/bin/env python3
"""
CodeVideo Studio Local Web Server (`v0.6.0`)
============================================
Zero-dependency Python 3 stdlib ThreadingHTTPServer serving the clean, modern,
resizable, Dark/Light 4-step Studio UI (`lab/studio/`) and a hardened REST API
wrapping the Universal Artifact-to-Video Compiler, native Rust HD renderer,
binary AVI verifier, and dual Ollama / llama.cpp Vision LLM client.

Run:
  python lab/studio_server.py
  python lab/studio_server.py --port 8765 --no-open
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import mmap
import os
import re
import secrets
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
STUDIO_DIR = SCRIPT_DIR / "studio"
OUTPUT_DIR = SCRIPT_DIR / "output"
UPLOAD_DIR = Path(tempfile.gettempdir()) / "codevideo_studio_uploads"
KEYFRAMES_DIR = OUTPUT_DIR / "_studio_keyframes"
_RUST_EXE_NAME = "pure_code_video_rs.exe" if os.name == "nt" else "pure_code_video_rs"
RUST_BIN = SCRIPT_DIR / "rust_engine" / "target" / "release" / _RUST_EXE_NAME
VERIFY_SCRIPT = SCRIPT_DIR / "verify_avi.py"

MAX_JSON_BYTES = 2 * 1024 * 1024
MAX_UPLOAD_BYTES = 100 * 1024 * 1024
MAX_QUEUED_RENDERS = 4
MAX_JOBS_RETAINED = 50
RUST_TIMEOUT_S = 300
VERIFY_TIMEOUT_S = 120

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_CSP_HEADER = (
    "default-src 'self'; "
    "img-src 'self' data:; "
    "media-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "script-src 'self'; "
    "object-src 'none'; "
    "base-uri 'none'; "
    "frame-ancestors 'none'"
)
_ALLOWED_MEDIA_EXTS = frozenset({".avi", ".mp4", ".mkv"})
_VALID_OUTPUT_FORMATS = frozenset({"mp4_h264", "mp4_hevc", "mkv_av1", "avi_raw"})
_VALID_AUDIO_MODES = frozenset({"mix", "passthrough", "synth"})

if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from engine.artifacts import _classify, collect_artifact_paths, compile_artifacts_to_ir  # noqa: E402
from engine.ffmpeg_pipe import (  # noqa: E402
    extract_keyframes_ffmpeg,
    probe_ffmpeg_capabilities,
    verify_compressed_media,
)
from engine.vision_llm import (  # noqa: E402
    DEFAULT_LLAMACPP_URL,
    DEFAULT_OLLAMA_URL,
    VlmConfig,
    analyze_image,
    probe_backends,
    unload_ollama_model,
    validate_vlm_url,
)

# ---------------------------------------------------------------------------
# Errors, Helpers & Safe Path Handling
# ---------------------------------------------------------------------------

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


class _HttpError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


def _safe_filename(name: str, fallback: str = "artifact.bin") -> str:
    base = Path(name).name.strip()
    cleaned = _SAFE_NAME_RE.sub("_", base).strip("._")
    return cleaned or fallback


def _is_within(path: Path, root: Path) -> bool:
    try:
        return path.resolve().is_relative_to(root.resolve())
    except Exception:
        return False


def _is_within_any(path: Path, roots: Sequence[Path]) -> bool:
    resolved = path.resolve()
    for root in roots:
        try:
            if resolved.is_relative_to(root.resolve()):
                return True
        except Exception:
            continue
    return False


def _validate_input_path(raw_entry: Any, allowed_roots: Sequence[Path]) -> Path:
    text = str(raw_entry).strip().strip('"')
    if not text:
        raise _HttpError(400, "Empty artifact path.")
    p = Path(text)
    if not p.is_absolute():
        p = (REPO_ROOT / p).resolve()
    else:
        p = p.resolve()
    if not _is_within_any(p, allowed_roots):
        raise _HttpError(403, f"Path outside allowed directories: {text}")
    return p


def _validate_edited_ir_paths(edited_ir: Dict[str, Any], allowed_roots: Sequence[Path]) -> None:
    """Ensure hand-edited Scene IR JSON cannot reference arbitrary files via source_path."""
    acts = edited_ir.get("acts")
    if not isinstance(acts, list):
        return
    for idx, act in enumerate(acts):
        if not isinstance(act, dict):
            continue
        src = act.get("source_path")
        if src is None or src == "":
            continue
        if not isinstance(src, str):
            raise _HttpError(400, f"Act {idx + 1} source_path must be a string.")
        _validate_input_path(src, allowed_roots)


def _resolve_output_target(
    output_dir: Path,
    payload: Dict[str, Any],
    ffmpeg_caps: Dict[str, Any],
) -> Tuple[Path, str, bool, str]:
    """Resolve (out_path, output_format, use_ffmpeg, ffmpeg_codec) from render payload."""
    raw_fmt = str(payload.get("output_format") or "").strip().lower()
    raw_name_in = str(payload.get("output_name") or "").strip()
    inferred_ext = Path(raw_name_in).suffix.lower() if raw_name_in else ""

    if raw_fmt in _VALID_OUTPUT_FORMATS:
        fmt = raw_fmt
    elif inferred_ext == ".mp4":
        fmt = "mp4_h264"
    elif inferred_ext == ".mkv":
        fmt = "mkv_av1"
    else:
        fmt = "avi_raw"

    ext_map = {
        "mp4_h264": ".mp4",
        "mp4_hevc": ".mp4",
        "mkv_av1": ".mkv",
        "avi_raw": ".avi",
    }
    target_ext = ext_map[fmt]
    default_name = f"studio_film{target_ext}"
    safe = _safe_filename(raw_name_in or default_name, default_name)
    stem = Path(safe).stem or "studio_film"
    out_name = f"{stem}{target_ext}"
    out_path = output_dir / out_name

    if fmt == "avi_raw":
        return out_path, fmt, False, ""
    if not ffmpeg_caps.get("available"):
        raise RuntimeError(
            "FFmpeg is required for compressed MP4/MKV export. "
            "Install FFmpeg (G:\\Program Files\\FFmpeg\\bin) or select AVI."
        )
    if fmt == "mp4_hevc":
        codec = "hevc_nvenc" if ffmpeg_caps.get("hevc_nvenc") else "auto"
    elif fmt == "mkv_av1":
        codec = "libsvtav1"
    else:
        codec = "auto"
    return out_path, fmt, True, codec


def _parse_audio_mode(raw: Any) -> str:
    mode = str(raw or "mix").strip().lower()
    if mode not in _VALID_AUDIO_MODES:
        raise _HttpError(400, f"Invalid audio_mode: {mode!r} (expected mix, passthrough, or synth).")
    return mode
def _parse_host_only(host_header: str) -> str:
    raw = host_header.strip().lower()
    if not raw:
        return ""
    if raw.startswith("["):
        end = raw.find("]")
        return raw[1:end] if end != -1 else ""
    return raw.split(":", 1)[0]


def _atomic_write_text(dest: Path, text: str) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(f".{dest.name}.{uuid.uuid4().hex[:8]}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, dest)


def _gpu_telemetry() -> Dict[str, Any]:
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.used,memory.total",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            timeout=3,
        ).strip()
        parts = [p.strip() for p in out.splitlines()[0].split(",")]
        return {
            "available": True,
            "name": parts[0],
            "vram_used_mib": int(parts[1]),
            "vram_total_mib": int(parts[2]),
        }
    except Exception:
        return {
            "available": False,
            "name": "CPU Only",
            "vram_used_mib": 0,
            "vram_total_mib": 0,
        }


def _describe_artifact(path: Path) -> Dict[str, Any]:
    return {
        "id": uuid.uuid4().hex[:10],
        "name": path.name,
        "path": str(path.resolve()),
        "kind": _classify(path),
        "size_bytes": path.stat().st_size,
    }


def _build_vlm_cfg(raw: Optional[Dict[str, Any]], *, allow_remote: bool = False) -> Optional[VlmConfig]:
    if not raw or not isinstance(raw, dict):
        return None
    backend = str(raw.get("backend") or "none").lower()
    if backend == "none":
        return None
    if backend not in ("auto", "ollama", "llamacpp"):
        raise ValueError(f"Unsupported VLM backend: {backend!r}")
    url_raw = (raw.get("url") or "").strip()
    url = validate_vlm_url(url_raw, allow_remote=allow_remote) if url_raw else None
    model = str(raw.get("model") or "qwen3-vl:2b").strip()
    num_ctx = max(512, min(16384, int(raw.get("num_ctx") or 2048)))
    max_dim = max(128, min(2048, int(raw.get("max_dim") or 640)))
    return VlmConfig(
        backend=backend,
        base_url=url,
        model=model,
        num_ctx=num_ctx,
        max_image_dim=max_dim,
        max_tokens=160,
        allow_remote_url=allow_remote,
    )


def _extract_act_keyframes(
    avi_path: Path,
    ir: Dict[str, Any],
    job_id: str,
    keyframes_dir: Path,
) -> List[Dict[str, Any]]:
    """Extract one PNG keyframe from the midpoint of each act using mmap + Pillow raw BGR decode."""
    try:
        from PIL import Image
    except ImportError:
        return []

    file_len = avi_path.stat().st_size
    if file_len < 12:
        return []

    out_dir = keyframes_dir / job_id
    out_dir.mkdir(parents=True, exist_ok=True)

    results: List[Dict[str, Any]] = []
    with avi_path.open("rb") as fh, mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as data:
        pos = 12
        movi_start = movi_end = None
        while pos + 8 <= file_len:
            fcc = data[pos : pos + 4]
            sz = struct.unpack_from("<I", data, pos + 4)[0]
            if fcc == b"LIST" and data[pos + 8 : pos + 12] == b"movi":
                movi_start, movi_end = pos + 12, min(pos + 8 + sz, file_len)
                break
            pos += 8 + sz + (sz & 1)
        if movi_start is None or movi_end is None:
            return []

        frame_offsets: List[int] = []
        p = movi_start
        while p + 8 <= movi_end:
            fcc = data[p : p + 4]
            sz = struct.unpack_from("<I", data, p + 4)[0]
            if fcc == b"00db":
                frame_offsets.append(p + 8)
            p += 8 + sz + (sz & 1)

        total_frames = len(frame_offsets)
        if total_frames == 0:
            return []

        width = int(ir.get("width") or 640)
        height = int(ir.get("height") or 360)
        fps = float(ir.get("fps") or 30)
        act_dur = float(ir.get("act_duration_s") or 2.4)
        stride = (width * 3 + 3) & ~3
        frame_bytes = stride * height
        acts = ir.get("acts") or []

        for idx, act in enumerate(acts):
            mid_t = (idx + 0.5) * act_dur
            f_idx = min(max(int(round(mid_t * fps)), 0), total_frames - 1)
            start = frame_offsets[f_idx]
            if start + frame_bytes > file_len:
                continue
            raw = data[start : start + frame_bytes]
            img = Image.frombytes("RGB", (width, height), raw, "raw", "BGR", stride, -1)
            fname = f"act_{idx + 1:02d}_{f_idx:04d}.png"
            fpath = out_dir / fname
            img.save(fpath)
            results.append(
                {
                    "act": idx + 1,
                    "kind": str(act.get("kind") or "binary"),
                    "title": str(act.get("title") or f"ACT {idx + 1}"),
                    "frame_idx": f_idx,
                    "timestamp_s": round(f_idx / max(fps, 1.0), 2),
                    "url": f"/keyframes/{job_id}/{fname}",
                    "path": str(fpath.resolve()),
                }
            )
    return results


# ---------------------------------------------------------------------------
# Thread-Safe Bounded Render Job Manager
# ---------------------------------------------------------------------------

class JobStore:
    def __init__(self, output_dir: Path, max_jobs: int = MAX_JOBS_RETAINED) -> None:
        self._lock = threading.Lock()
        self._jobs: Dict[str, Dict[str, Any]] = {}
        self._order: List[str] = []
        self._max_jobs = max(1, max_jobs)
        self.output_dir = output_dir
        self.latest_ir_path: Path = output_dir / "scene_ir.json"

    def create(self, output_path: Path) -> str:
        job_id = uuid.uuid4().hex[:12]
        with self._lock:
            self._jobs[job_id] = {
                "job_id": job_id,
                "status": "running",
                "stage": "ingest",
                "progress": 5,
                "logs": [],
                "started_at": time.time(),
                "elapsed_s": 0.0,
                "output_path": str(output_path.resolve()),
                "output_name": output_path.name,
                "media_url": None,
                "codec_used": None,
                "ir_path": str(self.latest_ir_path.resolve()),
                "render_fps": None,
                "file_size_mb": None,
                "verify_passed": False,
                "av_sync_ms": None,
                "idx1_entries": None,
                "determinism_ok": False,
                "keyframes": [],
                "ffmpeg_h264": "",
                "ffmpeg_av1": "",
                "error": None,
            }
            self._order.append(job_id)
            while len(self._order) > self._max_jobs:
                evict_id = self._order[0]
                evict_job = self._jobs.get(evict_id)
                if evict_job and evict_job["status"] == "running":
                    break
                self._order.pop(0)
                self._jobs.pop(evict_id, None)
        return job_id

    def update(self, job_id: str, **kwargs: Any) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return
            job.update(kwargs)
            job["elapsed_s"] = round(time.time() - job["started_at"], 2)

    def log(self, job_id: str, line: str) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return
            job["logs"].append(line)
            if len(job["logs"]) > 80:
                job["logs"] = job["logs"][-80:]
            job["elapsed_s"] = round(time.time() - job["started_at"], 2)

    def get(self, job_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return None
            copy = dict(job)
            copy["logs"] = list(job["logs"])
            copy["keyframes"] = list(job["keyframes"])
            if job["status"] == "running":
                copy["elapsed_s"] = round(time.time() - job["started_at"], 2)
            return copy


def _run_render_job(
    server: "StudioServer",
    job_id: str,
    payload: Dict[str, Any],
    out_path: Path,
    use_ffmpeg: bool,
    ffmpeg_codec: str,
) -> None:
    tmp_out_path = server.output_dir / f".tmp_{job_id}{out_path.suffix.lower()}"
    try:
        server.output_dir.mkdir(parents=True, exist_ok=True)
        ir_path = server.output_dir / f"scene_ir_{job_id}.json"

        width = max(160, min(3840, int(payload.get("width") or 640)))
        height = max(120, min(2160, int(payload.get("height") or 360)))
        fps = max(12, min(120, int(payload.get("fps") or 30)))
        samples = max(1, min(8, int(payload.get("samples") or 2)))
        act_dur = max(0.8, min(15.0, float(payload.get("act_duration_s") or 2.4)))
        audio_mode = _parse_audio_mode(payload.get("audio_mode"))
        title = str(payload.get("title") or "CodeVideo Studio Film").strip() or "CodeVideo Studio Film"
        vlm_cfg = _build_vlm_cfg(payload.get("vlm"), allow_remote=server.allow_remote_vlm)

        # Stage 1: Ingest & Canonical Scene IR
        server.jobs.update(job_id, stage="ingest", progress=12, ir_path=str(ir_path.resolve()))
        edited_ir = payload.get("scene_ir")
        if isinstance(edited_ir, dict) and isinstance(edited_ir.get("acts"), list) and edited_ir["acts"]:
            _validate_edited_ir_paths(edited_ir, server.allowed_input_roots)
            ir = dict(edited_ir)
            ir["width"] = width
            ir["height"] = height
            ir["fps"] = fps
            ir["audio_mode"] = audio_mode
            raw_ed_dur = ir.get("act_duration_s")
            try:
                ed_dur = float(raw_ed_dur) if raw_ed_dur is not None else act_dur
                ir["act_duration_s"] = max(0.8, min(15.0, ed_dur))
            except (TypeError, ValueError):
                ir["act_duration_s"] = act_dur
            server.jobs.log(job_id, f"[IR] Using edited Scene IR ({len(ir['acts'])} acts, audio={audio_mode}).")
        else:
            raw_entries = payload.get("paths") or []
            if not raw_entries:
                raise ValueError("No artifact paths provided.")
            validated_paths = [
                _validate_input_path(entry, server.allowed_input_roots) for entry in raw_entries
            ]
            server.jobs.log(
                job_id,
                f"[INGEST] Compiling {len(validated_paths)} artifact path(s) (audio={audio_mode})...",
            )
            ir = compile_artifacts_to_ir(
                validated_paths,
                title=title,
                width=width,
                height=height,
                fps=fps,
                act_duration_s=act_dur,
                vlm_cfg=vlm_cfg,
                unload_ollama=(vlm_cfg is not None),
                audio_mode=audio_mode,
            )

        ir_text = json.dumps(ir, indent=2)
        _atomic_write_text(ir_path, ir_text)
        _atomic_write_text(server.output_dir / "scene_ir.json", ir_text)
        server.jobs.latest_ir_path = ir_path
        server.jobs.log(
            job_id,
            f"[IR] Wrote {len(ir['acts'])} act(s), seed={ir.get('seed_hash', 'n/a')} -> {ir_path.name}",
        )

        with server.render_lock:
            # Stage 2: Native Rust HD Render (serialized, atomic output replace)
            server.jobs.update(job_id, stage="render", progress=35)
            if not RUST_BIN.exists():
                raise FileNotFoundError(
                    f"Rust renderer binary not found at {RUST_BIN}. Run: "
                    "cargo build --release --manifest-path lab/rust_engine/Cargo.toml"
                )

            cmd = [
                str(RUST_BIN),
                "--scene-ir", str(ir_path),
                "--width", str(width),
                "--height", str(height),
                "--fps", str(fps),
                "--samples", str(samples),
                "--audio-mode", audio_mode,
                "--output", str(tmp_out_path),
                "--check-determinism",
            ]
            if use_ffmpeg:
                cmd.extend(["--pipe-ffmpeg", "--ffmpeg-codec", ffmpeg_codec])
            pipe_label = f" -> FFmpeg ({ffmpeg_codec})" if use_ffmpeg else " -> AVI"
            server.jobs.log(
                job_id,
                f"[RENDER] Launching Rust HD backend ({width}x{height} @ {fps} fps, {samples}x blur, audio={audio_mode}){pipe_label}...",
            )
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                check=False,
                timeout=RUST_TIMEOUT_S,
            )
            codec_used = "BI_RGB BGR24"
            for ln in (proc.stdout or "").splitlines():
                server.jobs.log(job_id, ln)
                m_fps = re.search(r"\((\d+(?:\.\d+)?)\s*fps\)", ln)
                if m_fps:
                    server.jobs.update(job_id, render_fps=float(m_fps.group(1)))
                m_ff = re.search(r"-> FFmpeg ([A-Za-z0-9_]+)", ln)
                if m_ff:
                    codec_used = m_ff.group(1)
                if "BIT-EXACT MATCH" in ln:
                    server.jobs.update(job_id, determinism_ok=True)
            if proc.returncode != 0:
                err_tail = (proc.stderr or proc.stdout or "").strip()
                raise RuntimeError(f"Rust render failed (exit {proc.returncode}): {err_tail}")

            # Stage 3: Verify container & A/V sync before final atomic move
            server.jobs.update(job_id, stage="verify", progress=78)
            av_sync_ms = None
            idx1_entries = None
            if use_ffmpeg:
                server.jobs.log(job_id, "[VERIFY] Running ffprobe compressed container & A/V sync check...")
                expected_frames = int(round(len(ir["acts"]) * float(ir["act_duration_s"]) * fps))
                vinfo = verify_compressed_media(tmp_out_path, width, height, expected_frames, float(fps))
                av_sync_ms = vinfo["av_sync_ms"]
                codec_used = vinfo["video_codec"]
                server.jobs.log(
                    job_id,
                    f"[VERIFY] {vinfo['video_codec']}/{vinfo['audio_codec']} {vinfo['width']}x{vinfo['height']} "
                    f"{vinfo['duration_s']:.3f}s, A/V sync diff: {av_sync_ms:.2f} ms",
                )
            else:
                server.jobs.log(job_id, "[VERIFY] Running binary RIFF/AVI & idx1 verification...")
                vproc = subprocess.run(
                    [sys.executable, str(VERIFY_SCRIPT), str(tmp_out_path), "--no-python-recheck"],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=VERIFY_TIMEOUT_S,
                )
                verify_ok = vproc.returncode == 0
                for ln in (vproc.stdout or "").splitlines():
                    server.jobs.log(job_id, ln)
                    m_sync = re.search(r"A/V sync diff:\s*(\d+(?:\.\d+)?)\s*ms", ln)
                    if m_sync:
                        av_sync_ms = float(m_sync.group(1))
                    m_idx = re.search(r"Index \(idx1\):\s*(\d+)\s*entries", ln)
                    if m_idx:
                        idx1_entries = int(m_idx.group(1))
                if not verify_ok:
                    raise RuntimeError(f"AVI verification failed: {(vproc.stderr or vproc.stdout).strip()}")

            os.replace(tmp_out_path, out_path)
            size_mb = round(out_path.stat().st_size / (1024.0 * 1024.0), 2)
            server.jobs.update(
                job_id,
                file_size_mb=size_mb,
                codec_used=codec_used,
                media_url=f"/media/{out_path.name}",
                verify_passed=True,
                av_sync_ms=av_sync_ms,
                idx1_entries=idx1_entries,
                progress=88,
            )

        # Stage 4: Extract Keyframe Filmstrip
        server.jobs.update(job_id, stage="keyframes", progress=92)
        if use_ffmpeg:
            kfs = extract_keyframes_ffmpeg(out_path, ir, job_id, server.keyframes_dir)
        else:
            kfs = _extract_act_keyframes(out_path, ir, job_id, server.keyframes_dir)
        server.jobs.log(job_id, f"[QA] Extracted {len(kfs)} act keyframe PNG thumbnail(s).")

        stem = out_path.with_suffix("")
        ffmpeg_h264 = (
            f'ffmpeg -i "{out_path}" -c:v libx264 -crf 18 -preset slow '
            f'-pix_fmt yuv420p -c:a aac -b:a 192k -movflags +faststart "{stem}.mp4"'
        )
        ffmpeg_av1 = (
            f'ffmpeg -i "{out_path}" -c:v libsvtav1 -crf 26 '
            f'-pix_fmt yuv420p10le -c:a libopus -b:a 160k "{stem}.mkv"'
        )

        server.jobs.update(
            job_id,
            status="completed",
            stage="done",
            progress=100,
            keyframes=kfs,
            ffmpeg_h264=ffmpeg_h264,
            ffmpeg_av1=ffmpeg_av1,
        )
        server.jobs.log(
            job_id,
            f"[DONE] Studio render complete -> {out_path.name} ({size_mb:.2f} MB, codec={codec_used})",
        )
    except Exception as exc:
        server.jobs.log(job_id, f"[ERROR] {exc}")
        server.jobs.update(job_id, status="error", stage="error", error=str(exc))
    finally:
        tmp_out_path.unlink(missing_ok=True)
        with server.slot_lock:
            server.active_or_queued_renders = max(0, server.active_or_queued_renders - 1)


# ---------------------------------------------------------------------------
# Hardened Server & HTTP Request Handler
# ---------------------------------------------------------------------------

class StudioServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(
        self,
        server_address: Tuple[str, int],
        *,
        bind_host: str,
        output_dir: Path,
        upload_dir: Path,
        keyframes_dir: Path,
        allowed_input_roots: Sequence[Path],
        allow_remote_vlm: bool,
    ) -> None:
        super().__init__(server_address, StudioHandler)
        self.bind_host = bind_host
        self.csrf_token = secrets.token_urlsafe(32)
        self.output_dir = output_dir.resolve()
        self.upload_dir = upload_dir.resolve()
        self.keyframes_dir = keyframes_dir.resolve()
        self.allowed_input_roots = tuple(p.resolve() for p in allowed_input_roots)
        self.allow_remote_vlm = allow_remote_vlm
        self.jobs = JobStore(self.output_dir, max_jobs=MAX_JOBS_RETAINED)
        self.render_lock = threading.Lock()
        self.slot_lock = threading.Lock()
        self.active_or_queued_renders = 0


class StudioHandler(BaseHTTPRequestHandler):
    server: StudioServer  # type: ignore[assignment]

    def log_message(self, fmt: str, *args: Any) -> None:
        return  # Keep terminal output calm and readable

    def _send_security_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", _CSP_HEADER)

    def _check_host(self) -> None:
        host_hdr = self.headers.get("Host") or ""
        req_host = _parse_host_only(host_hdr)
        if not req_host:
            raise _HttpError(403, "Missing Host header.")
        bind = self.server.bind_host.lower()
        if bind in _LOOPBACK_HOSTS:
            if req_host not in _LOOPBACK_HOSTS:
                raise _HttpError(403, "Forbidden Host header.")
        elif req_host != bind and req_host not in _LOOPBACK_HOSTS:
            raise _HttpError(403, "Forbidden Host header.")

    def _check_post_security(self, *, require_json: bool) -> None:
        self._check_host()
        origin = self.headers.get("Origin")
        if origin is not None:
            parsed_orig = urllib.parse.urlparse(origin.strip())
            host_hdr = (self.headers.get("Host") or "").strip().lower()
            if parsed_orig.scheme not in ("http", "https") or parsed_orig.netloc.lower() != host_hdr:
                raise _HttpError(403, "Cross-origin POST rejected.")

        token = self.headers.get("X-CSRF-Token") or ""
        if not token or not secrets.compare_digest(token, self.server.csrf_token):
            raise _HttpError(403, "Missing or invalid CSRF token.")

        if require_json:
            ctype = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
            if ctype != "application/json":
                raise _HttpError(415, "Content-Type must be application/json.")

    def _send_json(self, code: int, obj: Dict[str, Any]) -> None:
        raw = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self._send_security_headers()
        self.end_headers()
        self.wfile.write(raw)

    def _parse_content_length(self, max_bytes: int) -> int:
        raw_len = self.headers.get("Content-Length")
        if raw_len is None or not raw_len.strip():
            return 0
        try:
            length = int(raw_len.strip())
        except ValueError as exc:
            raise _HttpError(400, "Invalid Content-Length header.") from exc
        if length < 0:
            raise _HttpError(400, "Negative Content-Length header.")
        if length > max_bytes:
            raise _HttpError(413, f"Request body exceeds {max_bytes} byte limit.")
        return length

    def _read_json(self, max_bytes: int = MAX_JSON_BYTES) -> Dict[str, Any]:
        length = self._parse_content_length(max_bytes)
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        try:
            obj = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise _HttpError(400, f"Invalid JSON payload: {exc}") from exc
        if not isinstance(obj, dict):
            raise _HttpError(400, "JSON body must be an object.")
        return obj

    def _serve_file(self, path: Path, download_name: Optional[str] = None) -> None:
        if not path.exists() or not path.is_file():
            self._send_json(404, {"error": "File not found"})
            return
        mime, _ = mimetypes.guess_type(str(path))
        data = path.read_bytes()
        if path.name == "index.html" and _is_within(path, STUDIO_DIR):
            html = data.decode("utf-8")
            meta_tag = f'<meta name="cvg-csrf" content="{self.server.csrf_token}">'
            if '<meta charset="UTF-8">' in html:
                html = html.replace('<meta charset="UTF-8">', f'<meta charset="UTF-8">\n  {meta_tag}', 1)
            else:
                html = meta_tag + "\n" + html
            data = html.encode("utf-8")
            mime = "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", mime or "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        if download_name:
            self.send_header("Content-Disposition", f'attachment; filename="{download_name}"')
        self.send_header("Cache-Control", "no-store")
        self._send_security_headers()
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        try:
            self._check_host()
            parsed = urllib.parse.urlparse(self.path)
            route = parsed.path
            qs = urllib.parse.parse_qs(parsed.query)

            if route == "/api/health":
                self._send_json(
                    200,
                    {
                        "studio_version": "0.6.0",
                        "python_version": sys.version.split()[0],
                        "rust_ready": RUST_BIN.exists(),
                        "rust_bin": str(RUST_BIN),
                        "output_dir": str(self.server.output_dir),
                        "gpu": _gpu_telemetry(),
                        "ffmpeg": probe_ffmpeg_capabilities(),
                    },
                )
                return

            if route == "/api/vlm/probe":
                ol_url = (qs.get("ollama_url", [DEFAULT_OLLAMA_URL])[0]).strip()
                lc_url = (qs.get("llamacpp_url", [DEFAULT_LLAMACPP_URL])[0]).strip()
                try:
                    probed = probe_backends(
                        ollama_url=ol_url,
                        llamacpp_url=lc_url,
                        allow_remote=self.server.allow_remote_vlm,
                    )
                except ValueError as exc:
                    raise _HttpError(400, str(exc)) from exc
                self._send_json(
                    200,
                    {
                        "recommended_model_4gb": "qwen3-vl:2b",
                        "ollama": probed["ollama"],
                        "llamacpp": probed["llamacpp"],
                    },
                )
                return

            if route == "/api/render/status":
                job_id = (qs.get("job_id", [""])[0]).strip()
                job = self.server.jobs.get(job_id)
                if not job:
                    self._send_json(404, {"error": "Job not found"})
                    return
                self._send_json(200, job)
                return

            if route == "/api/ir/download":
                target = self.server.jobs.latest_ir_path
                if not target.exists():
                    target = self.server.output_dir / "scene_ir.json"
                if not _is_within(target, self.server.output_dir):
                    self._send_json(403, {"error": "Forbidden path"})
                    return
                self._serve_file(target, download_name="scene_ir.json")
                return

            if route.startswith("/keyframes/"):
                rel = route[len("/keyframes/") :]
                target = (self.server.keyframes_dir / rel).resolve()
                if not _is_within(target, self.server.keyframes_dir):
                    self._send_json(403, {"error": "Forbidden path"})
                    return
                self._serve_file(target)
                return

            if route.startswith("/media/"):
                rel = urllib.parse.unquote(route[len("/media/") :])
                safe = Path(rel).name
                if safe != rel or Path(safe).suffix.lower() not in _ALLOWED_MEDIA_EXTS:
                    self._send_json(403, {"error": "Forbidden media path"})
                    return
                target = (self.server.output_dir / safe).resolve()
                if target.parent != self.server.output_dir.resolve() or not target.is_file():
                    self._send_json(404, {"error": "Media file not found"})
                    return
                self._serve_file(target)
                return

            # Static files under lab/studio/
            rel_static = "index.html" if route == "/" else route.lstrip("/")
            target = (STUDIO_DIR / rel_static).resolve()
            if not _is_within(target, STUDIO_DIR):
                self._send_json(403, {"error": "Forbidden path"})
                return
            self._serve_file(target)
        except _HttpError as err:
            self._send_json(err.status, {"error": err.message})
        except Exception as exc:
            self._send_json(500, {"error": str(exc)})

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        route = parsed.path

        try:
            if route == "/api/artifacts/upload":
                self._check_post_security(require_json=False)
                self.server.upload_dir.mkdir(parents=True, exist_ok=True)
                raw_name = urllib.parse.unquote(self.headers.get("X-Filename") or "artifact.bin")
                safe = _safe_filename(raw_name)
                length = self._parse_content_length(MAX_UPLOAD_BYTES)
                if length <= 0:
                    raise _HttpError(400, "Invalid upload size (must be 1 B - 100 MB).")
                body = self.rfile.read(length)
                dest = self.server.upload_dir / f"{uuid.uuid4().hex[:6]}_{safe}"
                dest.write_bytes(body)
                info = _describe_artifact(dest)
                info["name"] = safe  # Display clean original filename
                self._send_json(200, info)
                return

            self._check_post_security(require_json=True)
            payload = self._read_json()

            if route == "/api/artifacts/samples":
                samples = [
                    REPO_ROOT / "PRD.md",
                    SCRIPT_DIR / "rust_engine" / "src" / "scene.rs",
                    SCRIPT_DIR / "sample_artifacts" / "video_benchmarks.csv",
                    SCRIPT_DIR / "sample_artifacts" / "pipeline_spec.json",
                ]
                items = [_describe_artifact(p) for p in samples if p.exists()]
                self._send_json(200, {"artifacts": items})
                return

            if route == "/api/artifacts/from-paths":
                raw_list = payload.get("paths") or []
                if not isinstance(raw_list, list):
                    raise _HttpError(400, "'paths' must be a list.")
                resolved = [
                    _validate_input_path(entry, self.server.allowed_input_roots)
                    for entry in raw_list
                ]
                files = collect_artifact_paths(resolved, max_artifacts=12)
                self._send_json(200, {"artifacts": [_describe_artifact(f) for f in files]})
                return

            if route == "/api/compile-ir":
                raw_list = payload.get("paths") or []
                if not isinstance(raw_list, list) or not raw_list:
                    raise _HttpError(400, "Add at least one artifact first.")
                raw_paths = [
                    _validate_input_path(entry, self.server.allowed_input_roots)
                    for entry in raw_list
                ]
                try:
                    vlm_cfg = _build_vlm_cfg(
                        payload.get("vlm"), allow_remote=self.server.allow_remote_vlm
                    )
                except ValueError as exc:
                    raise _HttpError(400, str(exc)) from exc
                ir = compile_artifacts_to_ir(
                    raw_paths,
                    title=str(payload.get("title") or "CodeVideo Studio Film"),
                    width=max(160, min(3840, int(payload.get("width") or 640))),
                    height=max(120, min(2160, int(payload.get("height") or 360))),
                    fps=max(12, min(120, int(payload.get("fps") or 30))),
                    act_duration_s=max(0.8, min(15.0, float(payload.get("act_duration_s") or 2.4))),
                    vlm_cfg=vlm_cfg,
                    unload_ollama=(vlm_cfg is not None),
                    audio_mode=_parse_audio_mode(payload.get("audio_mode")),
                )
                ir_file = self.server.output_dir / "scene_ir.json"
                _atomic_write_text(ir_file, json.dumps(ir, indent=2))
                self._send_json(200, {"scene_ir": ir, "ir_path": str(ir_file.resolve())})
                return

            if route == "/api/render":
                _parse_audio_mode(payload.get("audio_mode"))
                edited_ir = payload.get("scene_ir")
                has_edited_ir = (
                    isinstance(edited_ir, dict)
                    and isinstance(edited_ir.get("acts"), list)
                    and bool(edited_ir["acts"])
                )
                if has_edited_ir:
                    _validate_edited_ir_paths(edited_ir, self.server.allowed_input_roots)
                else:
                    raw_list = payload.get("paths") or []
                    if not isinstance(raw_list, list) or not raw_list:
                        raise _HttpError(400, "No artifact paths provided.")
                    for entry in raw_list:
                        _validate_input_path(entry, self.server.allowed_input_roots)

                try:
                    _build_vlm_cfg(payload.get("vlm"), allow_remote=self.server.allow_remote_vlm)
                except ValueError as exc:
                    raise _HttpError(400, str(exc)) from exc

                ffmpeg_caps = probe_ffmpeg_capabilities()
                try:
                    out_path, _fmt, use_ffmpeg, ffmpeg_codec = _resolve_output_target(
                        self.server.output_dir, payload, ffmpeg_caps
                    )
                except RuntimeError as exc:
                    raise _HttpError(400, str(exc)) from exc

                with self.server.slot_lock:
                    if self.server.active_or_queued_renders >= MAX_QUEUED_RENDERS:
                        raise _HttpError(429, "Render queue is full; please wait for active jobs.")
                    self.server.active_or_queued_renders += 1

                try:
                    job_id = self.server.jobs.create(out_path)
                    worker = threading.Thread(
                        target=_run_render_job,
                        args=(self.server, job_id, payload, out_path, use_ffmpeg, ffmpeg_codec),
                        daemon=True,
                    )
                    worker.start()
                except Exception:
                    with self.server.slot_lock:
                        self.server.active_or_queued_renders = max(
                            0, self.server.active_or_queued_renders - 1
                        )
                    raise
                self._send_json(202, {"job_id": job_id, "output_path": str(out_path.resolve())})
                return

            if route == "/api/critic":
                kf_path = Path(str(payload.get("keyframe_path") or "")).resolve()
                if not _is_within(kf_path, self.server.keyframes_dir) or not kf_path.exists():
                    raise _HttpError(400, "Invalid or missing keyframe image path.")
                try:
                    vlm_cfg = _build_vlm_cfg(
                        {
                            "backend": payload.get("backend") or "auto",
                            "url": payload.get("url"),
                            "model": payload.get("model") or "qwen3-vl:2b",
                            "num_ctx": payload.get("num_ctx") or 2048,
                            "max_dim": payload.get("max_dim") or 640,
                        },
                        allow_remote=self.server.allow_remote_vlm,
                    )
                except ValueError as exc:
                    raise _HttpError(400, str(exc)) from exc
                if vlm_cfg is None:
                    raise _HttpError(400, "Select a VLM backend (Ollama, llama.cpp, or Auto).")
                prompt = str(
                    payload.get("prompt")
                    or (
                        "Inspect this rendered video frame concisely in 2 short sentences: "
                        "(1) describe the main visual elements and readable text/numbers, "
                        "(2) flag any clipping, overlap, or truncation defects."
                    )
                )
                res = analyze_image(kf_path, prompt, vlm_cfg)
                gpu = _gpu_telemetry()
                if res.backend == "ollama":
                    unload_ollama_model(
                        res.model,
                        vlm_cfg.base_url or DEFAULT_OLLAMA_URL,
                        allow_remote=self.server.allow_remote_vlm,
                    )
                self._send_json(
                    200,
                    {
                        "backend": res.backend,
                        "model": res.model,
                        "text": res.text,
                        "wall_s": round(res.wall_s, 2),
                        "prompt_tps": round(res.prompt_tps, 1),
                        "eval_tps": round(res.eval_tps, 1),
                        "vram_used_mib": gpu["vram_used_mib"],
                    },
                )
                return

            if route == "/api/system/open":
                target_type = str(payload.get("target") or "folder")
                raw_p = Path(str(payload.get("path") or self.server.output_dir)).resolve()
                out_root = self.server.output_dir.resolve()

                if target_type == "file":
                    # Strict anti-RCE check: only safe media files directly inside output_dir
                    if (
                        raw_p.parent != out_root
                        or not raw_p.is_file()
                        or raw_p.suffix.lower() not in _ALLOWED_MEDIA_EXTS
                    ):
                        raise _HttpError(
                            403,
                            "Only .avi/.mp4/.mkv files directly inside output dir can be opened.",
                        )
                elif target_type == "folder":
                    if not _is_within(raw_p, out_root):
                        raise _HttpError(403, "Only folders inside output dir can be opened.")
                else:
                    raise _HttpError(400, f"Invalid target type: {target_type!r}")

                if sys.platform == "win32":
                    if target_type == "file":
                        os.startfile(str(raw_p))  # type: ignore[attr-defined]
                    elif raw_p.is_file() and raw_p.parent == out_root:
                        subprocess.Popen(["explorer", f"/select,{raw_p}"])
                    else:
                        out_root.mkdir(parents=True, exist_ok=True)
                        os.startfile(str(raw_p if raw_p.exists() else out_root))  # type: ignore[attr-defined]
                elif sys.platform == "darwin":
                    if target_type == "file":
                        subprocess.Popen(["open", str(raw_p)])
                    elif raw_p.is_file():
                        subprocess.Popen(["open", "-R", str(raw_p)])
                    else:
                        out_root.mkdir(parents=True, exist_ok=True)
                        subprocess.Popen(["open", str(raw_p if raw_p.exists() else out_root)])
                elif sys.platform.startswith("linux"):
                    target_dir = raw_p.parent if raw_p.is_file() else raw_p
                    out_root.mkdir(parents=True, exist_ok=True)
                    subprocess.Popen(["xdg-open", str(raw_p if target_type == "file" else target_dir)])
                else:
                    raise _HttpError(501, f"Open not supported on platform: {sys.platform}")
                self._send_json(200, {"ok": True})
                return

            self._send_json(404, {"error": f"Unknown endpoint: {route}"})
        except _HttpError as err:
            self._send_json(err.status, {"error": err.message})
        except Exception as exc:
            self._send_json(500, {"error": str(exc)})


def create_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    *,
    output_dir: Optional[Path] = None,
    upload_dir: Optional[Path] = None,
    keyframes_dir: Optional[Path] = None,
    allowed_input_roots: Optional[Sequence[Path]] = None,
    allow_remote_vlm: bool = False,
) -> StudioServer:
    resolved_out = (output_dir or OUTPUT_DIR).resolve()
    resolved_up = (upload_dir or UPLOAD_DIR).resolve()
    resolved_kf = (keyframes_dir or (resolved_out / "_studio_keyframes")).resolve()
    roots: List[Path] = [resolved_up, REPO_ROOT]
    if allowed_input_roots:
        roots.extend(allowed_input_roots)
    return StudioServer(
        (host, port),
        bind_host=host,
        output_dir=resolved_out,
        upload_dir=resolved_up,
        keyframes_dir=resolved_kf,
        allowed_input_roots=roots,
        allow_remote_vlm=allow_remote_vlm,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="CodeVideo Studio local web server (zero dependencies).")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765)")
    parser.add_argument("--no-open", action="store_true", help="Do not auto-open the browser.")
    parser.add_argument(
        "--allow-dir",
        action="append",
        type=Path,
        default=[],
        help="Additional host directory allowlisted for local path ingestion (repeatable).",
    )
    parser.add_argument(
        "--allow-remote-vlm",
        action="store_true",
        help="Allow non-loopback VLM server URLs (disabled by default for SSRF protection).",
    )
    args = parser.parse_args()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    server = create_server(
        args.host,
        args.port,
        allowed_input_roots=args.allow_dir,
        allow_remote_vlm=args.allow_remote_vlm,
    )
    url = f"http://{args.host}:{args.port}"
    print(f"CodeVideo Studio v0.6.0 running at {url}")
    print("Press Ctrl+C to stop.")
    if not args.no_open:
        threading.Timer(0.35, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down CodeVideo Studio...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
