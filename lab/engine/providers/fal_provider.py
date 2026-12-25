"""fal.ai Serverless Queue API adapter (pure Python 3 stdlib)."""

from __future__ import annotations

import base64
import time
from pathlib import Path
from typing import Any, Dict, Optional

from ..tracing import TraceLogger
from .base import SynthesisProvider, http_download_bytes, http_json_request

_QUEUE_BASE = "https://queue.fal.run"


def _data_uri(path: Optional[str | Path], mime: str) -> Optional[str]:
    if not path:
        return None
    p = Path(path)
    if not p.is_file():
        return None
    return f"data:{mime};base64,{base64.b64encode(p.read_bytes()).decode('ascii')}"


class FalProvider(SynthesisProvider):
    """Serverless GPU adapter for Flux Kontext, Wan I2V, F5-TTS & LatentSync on fal.ai."""

    provider_id = "cloud_fal"

    def __init__(
        self,
        api_key: str,
        *,
        models: Optional[Dict[str, str]] = None,
        tracer: Optional[TraceLogger] = None,
    ) -> None:
        self._api_key = (api_key or "").strip()
        if not self._api_key:
            raise ValueError("FAL_KEY is required for cloud_fal provider.")
        m = models or {}
        self.image_model = str(m.get("image") or "fal-ai/flux-pro/kontext")
        self.video_model = str(m.get("video") or "fal-ai/wan-i2v")
        self.tts_model = str(m.get("tts") or "fal-ai/f5-tts")
        self.lipsync_model = str(m.get("lipsync") or "fal-ai/latentsync")
        self.tracer = tracer

    def _headers(self) -> Dict[str, str]:
        return {"Authorization": f"Key {self._api_key}"}

    def _run_queue(self, endpoint: str, payload: Dict[str, Any], timeout_s: float = 240.0) -> Dict[str, Any]:
        sub = http_json_request(
            "POST",
            f"{_QUEUE_BASE}/{endpoint.lstrip('/')}",
            headers=self._headers(),
            payload=payload,
            timeout=60.0,
        )
        status_url = str(sub.get("status_url") or "")
        response_url = str(sub.get("response_url") or "")
        if not status_url or not response_url:
            return sub
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            time.sleep(3.0)
            st = http_json_request("GET", status_url, headers=self._headers(), timeout=30.0)
            status = str(st.get("status") or "").upper()
            if status == "COMPLETED":
                return http_json_request("GET", response_url, headers=self._headers(), timeout=60.0)
            if status in ("FAILED", "ERROR", "CANCELLED"):
                raise RuntimeError(f"fal.ai job {status}: {st}")
        raise RuntimeError(f"fal.ai job timed out after {timeout_s}s.")

    def health_check(self) -> Dict[str, Any]:
        return {
            "online": True,
            "provider_id": self.provider_id,
            "gpu_name": "fal.ai Serverless GPU",
            "vram_total_gb": 0.0,
            "vram_free_gb": 0.0,
            "capabilities": ["image", "video", "tts", "lipsync"],
            "models": {
                "image": self.image_model,
                "video": self.video_model,
                "tts": self.tts_model,
                "lipsync": self.lipsync_model,
            },
            "latency_ms": 0.0,
            "message": "FAL_KEY configured (verified on first job submission)",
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
        _ = width, height
        body: Dict[str, Any] = {
            "prompt": f"{style_prompt} {prompt}".strip(),
            "seed": int(seed),
        }
        ref_uri = _data_uri(reference_image_path, "image/png")
        if ref_uri:
            body["image_url"] = ref_uri
        res = self._run_queue(self.image_model, body, timeout_s=150.0)
        imgs = res.get("images") or []
        url = str((imgs[0] if imgs else {}).get("url") or (res.get("image") or {}).get("url") or "")
        if not url:
            raise RuntimeError("fal.ai image returned no URL.")
        out_png = Path(out_png)
        out_png.parent.mkdir(parents=True, exist_ok=True)
        out_png.write_bytes(http_download_bytes(url, timeout=120.0))
        return {"image_path": str(out_png.resolve()), "engine": self.image_model}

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
        _ = duration_s, fps, audio_path, lipsync_route
        body: Dict[str, Any] = {
            "prompt": prompt,
            "seed": int(seed),
        }
        kf_uri = _data_uri(keyframe_path, "image/png")
        if kf_uri:
            body["image_url"] = kf_uri
        res = self._run_queue(self.video_model, body, timeout_s=300.0)
        url = str((res.get("video") or {}).get("url") or "")
        if not url:
            raise RuntimeError("fal.ai video returned no URL.")
        out_mp4 = Path(out_mp4)
        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        out_mp4.write_bytes(http_download_bytes(url, timeout=180.0))
        return {"video_path": str(out_mp4.resolve()), "engine": self.video_model, "has_audio": False}

    def apply_lipsync(
        self,
        video_path: Path,
        audio_path: Path,
        out_mp4: Path,
        *,
        lipsync_route: str = "human_driver",
    ) -> Dict[str, Any]:
        _ = lipsync_route
        body = {
            "video_url": _data_uri(video_path, "video/mp4"),
            "audio_url": _data_uri(audio_path, "audio/wav"),
        }
        res = self._run_queue(self.lipsync_model, body, timeout_s=300.0)
        url = str((res.get("video") or {}).get("url") or "")
        if not url:
            raise RuntimeError("fal.ai lipsync returned no URL.")
        out_mp4 = Path(out_mp4)
        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        out_mp4.write_bytes(http_download_bytes(url, timeout=180.0))
        return {"video_path": str(out_mp4.resolve()), "engine": self.lipsync_model}
