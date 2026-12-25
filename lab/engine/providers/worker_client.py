"""Bearer-authenticated HTTP client for Google Colab Pro & Remote GPU Workers."""

from __future__ import annotations

import base64
import time
from pathlib import Path
from typing import Any, Dict, Optional

from ..tracing import TraceLogger
from .base import SynthesisProvider, http_json_request, validate_provider_url


def _b64_file(path: Optional[str | Path]) -> Optional[str]:
    if not path:
        return None
    p = Path(path)
    if not p.is_file():
        return None
    return base64.b64encode(p.read_bytes()).decode("ascii")


def _write_b64(out_path: Path, b64_str: str) -> None:
    if not b64_str:
        raise RuntimeError("Worker returned empty media payload.")
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(base64.b64decode(b64_str))


class HttpWorkerProvider(SynthesisProvider):
    """Connects Studio to `lab/colab/cvg_worker_server.py` (Colab Pro or any Remote GPU)."""

    def __init__(
        self,
        provider_id: str,
        worker_url: str,
        token: str,
        *,
        tracer: Optional[TraceLogger] = None,
        timeout: float = 240.0,
    ) -> None:
        self.provider_id = provider_id
        self.worker_url = validate_provider_url(worker_url)
        self._token = (token or "").strip()
        if not self._token:
            raise ValueError(f"Bearer token required for {provider_id} worker.")
        self.tracer = tracer
        self.timeout = timeout

    def _headers(self) -> Dict[str, str]:
        return {"Authorization": f"Bearer {self._token}"}

    def health_check(self) -> Dict[str, Any]:
        t0 = time.perf_counter()
        data = http_json_request(
            "GET",
            f"{self.worker_url}/v1/health",
            headers=self._headers(),
            timeout=15.0,
        )
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        return {
            "online": True,
            "provider_id": self.provider_id,
            "gpu_name": str(data.get("gpu_name") or "Unknown GPU"),
            "vram_total_gb": float(data.get("vram_total_gb") or 0.0),
            "vram_free_gb": float(data.get("vram_free_gb") or 0.0),
            "capabilities": list(data.get("capabilities") or []),
            "models": dict(data.get("models") or {}),
            "latency_ms": latency_ms,
            "message": f"Connected to {data.get('gpu_name', 'GPU worker')} ({latency_ms} ms)",
        }

    def synthesize_voice(
        self,
        text: str,
        out_wav: Path,
        *,
        voice_preset: str = "hero_baritone",
        voice_sample_path: Optional[str] = None,
    ) -> Dict[str, Any]:
        body: Dict[str, Any] = {
            "text": text,
            "voice_preset": voice_preset,
            "voice_sample_b64": _b64_file(voice_sample_path),
        }
        data = http_json_request(
            "POST",
            f"{self.worker_url}/v1/tts",
            headers=self._headers(),
            payload=body,
            timeout=self.timeout,
        )
        _write_b64(out_wav, str(data.get("wav_b64") or ""))
        return {
            "wav_path": str(Path(out_wav).resolve()),
            "duration_s": float(data.get("duration_s") or 0.0),
            "engine": str(data.get("engine") or f"{self.provider_id}_tts"),
        }

    def generate_shot_keyframe(
        self,
        prompt: str,
        out_png: Path,
        *,
        reference_image_path: Optional[str] = None,
        style_prompt: str = "",
        width: int = 1280,
        height: int = 720,
        seed: int = 42,
    ) -> Dict[str, Any]:
        body: Dict[str, Any] = {
            "prompt": prompt,
            "style_prompt": style_prompt,
            "reference_image_b64": _b64_file(reference_image_path),
            "width": int(width),
            "height": int(height),
            "seed": int(seed),
        }
        data = http_json_request(
            "POST",
            f"{self.worker_url}/v1/image",
            headers=self._headers(),
            payload=body,
            timeout=self.timeout,
        )
        _write_b64(out_png, str(data.get("image_b64") or ""))
        return {
            "image_path": str(Path(out_png).resolve()),
            "engine": str(data.get("engine") or f"{self.provider_id}_image"),
        }

    def generate_shot_video(
        self,
        keyframe_path: Path,
        prompt: str,
        out_mp4: Path,
        *,
        duration_s: float = 4.0,
        fps: int = 24,
        audio_path: Optional[Path] = None,
        lipsync_route: str = "joint_audio_video",
        seed: int = 42,
    ) -> Dict[str, Any]:
        body: Dict[str, Any] = {
            "keyframe_b64": _b64_file(keyframe_path),
            "prompt": prompt,
            "duration_s": float(duration_s),
            "fps": int(fps),
            "audio_b64": _b64_file(audio_path),
            "lipsync_route": lipsync_route,
            "seed": int(seed),
        }
        data = http_json_request(
            "POST",
            f"{self.worker_url}/v1/video",
            headers=self._headers(),
            payload=body,
            timeout=max(self.timeout, 300.0),
        )
        _write_b64(out_mp4, str(data.get("video_b64") or ""))
        return {
            "video_path": str(Path(out_mp4).resolve()),
            "engine": str(data.get("engine") or f"{self.provider_id}_video"),
            "has_audio": bool(data.get("has_audio", False)),
        }

    def apply_lipsync(
        self,
        video_path: Path,
        audio_path: Path,
        out_mp4: Path,
        *,
        lipsync_route: str = "human_driver",
    ) -> Dict[str, Any]:
        body: Dict[str, Any] = {
            "video_b64": _b64_file(video_path),
            "audio_b64": _b64_file(audio_path),
            "lipsync_route": lipsync_route,
        }
        data = http_json_request(
            "POST",
            f"{self.worker_url}/v1/lipsync",
            headers=self._headers(),
            payload=body,
            timeout=max(self.timeout, 300.0),
        )
        _write_b64(out_mp4, str(data.get("video_b64") or ""))
        return {
            "video_path": str(Path(out_mp4).resolve()),
            "engine": str(data.get("engine") or f"{self.provider_id}_lipsync"),
        }
