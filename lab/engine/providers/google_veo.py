"""Google Gemini / Veo Cloud API adapter (pure Python 3 stdlib)."""

from __future__ import annotations

import base64
import mimetypes
import time
import wave
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..tracing import TraceLogger
from .base import SynthesisProvider, http_download_bytes, http_json_request

_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"


def _mime_for(path: Path) -> str:
    m, _ = mimetypes.guess_type(str(path))
    return m or "image/png"


class GoogleVeoProvider(SynthesisProvider):
    """REST client for Gemini Image, Gemini TTS, and Veo video generation."""

    provider_id = "cloud_google"

    def __init__(
        self,
        api_key: str,
        *,
        models: Optional[Dict[str, str]] = None,
        tracer: Optional[TraceLogger] = None,
    ) -> None:
        self._api_key = (api_key or "").strip()
        if not self._api_key:
            raise ValueError("GEMINI_API_KEY is required for cloud_google provider.")
        m = models or {}
        self.image_model = str(m.get("image") or "gemini-2.5-flash-image-preview")
        self.video_model = str(m.get("video") or "veo-3.0-generate-preview")
        self.tts_model = str(m.get("tts") or "gemini-2.5-flash-preview-tts")
        self.tracer = tracer

    def _headers(self) -> Dict[str, str]:
        return {"x-goog-api-key": self._api_key}

    def health_check(self) -> Dict[str, Any]:
        t0 = time.perf_counter()
        data = http_json_request("GET", f"{_BASE_URL}/models", headers=self._headers(), timeout=15.0)
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        names = [str(m.get("name", "")).replace("models/", "") for m in (data.get("models") or [])]
        caps: List[str] = []
        if any("veo" in n for n in names):
            caps.append("video")
        if any("image" in n for n in names):
            caps.append("image")
        if any("tts" in n for n in names):
            caps.append("tts")
        return {
            "online": True,
            "provider_id": self.provider_id,
            "gpu_name": "Google Cloud (Gemini / Veo)",
            "vram_total_gb": 0.0,
            "vram_free_gb": 0.0,
            "capabilities": caps or ["image", "video", "tts"],
            "models": {"image": self.image_model, "video": self.video_model, "tts": self.tts_model},
            "latency_ms": latency_ms,
            "message": f"Authenticated ({len(names)} models visible, {latency_ms} ms)",
        }

    def synthesize_voice(
        self,
        text: str,
        out_wav: Path,
        *,
        voice_preset: str = "hero_baritone",
        voice_sample_path: Optional[str] = None,
    ) -> Dict[str, Any]:
        _ = voice_sample_path
        voice_map = {
            "hero_baritone": "Charon",
            "classic_narrator": "Orus",
            "bright_adventurer": "Puck",
            "gravelly_mentor": "Fenrir",
            "gentle_companion": "Aoede",
        }
        vname = voice_map.get(voice_preset, "Charon")
        payload = {
            "contents": [{"parts": [{"text": text}]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {
                    "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": vname}}
                },
            },
        }
        data = http_json_request(
            "POST",
            f"{_BASE_URL}/models/{self.tts_model}:generateContent",
            headers=self._headers(),
            payload=payload,
            timeout=90.0,
        )
        b64_pcm = ""
        for cand in data.get("candidates") or []:
            for part in (cand.get("content") or {}).get("parts") or []:
                inline = part.get("inlineData") or {}
                if inline.get("data"):
                    b64_pcm = str(inline["data"])
                    break
        if not b64_pcm:
            raise RuntimeError("Gemini TTS returned no audio data.")
        pcm = base64.b64decode(b64_pcm)
        out_wav = Path(out_wav)
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        # Gemini TTS returns 24 kHz mono PCM16 LE
        with wave.open(str(out_wav), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(24000)
            wf.writeframes(pcm)
        dur = len(pcm) / (24000.0 * 2.0)
        return {"wav_path": str(out_wav.resolve()), "duration_s": round(dur, 4), "engine": "gemini_tts"}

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
        _ = width, height, seed
        parts: List[Dict[str, Any]] = []
        if reference_image_path and Path(reference_image_path).is_file():
            rp = Path(reference_image_path)
            parts.append(
                {
                    "inlineData": {
                        "mimeType": _mime_for(rp),
                        "data": base64.b64encode(rp.read_bytes()).decode("ascii"),
                    }
                }
            )
        full_prompt = f"{style_prompt}\n{prompt}".strip()
        parts.append({"text": full_prompt})
        payload = {
            "contents": [{"parts": parts}],
            "generationConfig": {"responseModalities": ["IMAGE"]},
        }
        data = http_json_request(
            "POST",
            f"{_BASE_URL}/models/{self.image_model}:generateContent",
            headers=self._headers(),
            payload=payload,
            timeout=120.0,
        )
        b64_img = ""
        for cand in data.get("candidates") or []:
            for part in (cand.get("content") or {}).get("parts") or []:
                inline = part.get("inlineData") or {}
                if inline.get("data"):
                    b64_img = str(inline["data"])
                    break
        if not b64_img:
            raise RuntimeError("Gemini Image returned no image data.")
        out_png = Path(out_png)
        out_png.parent.mkdir(parents=True, exist_ok=True)
        out_png.write_bytes(base64.b64decode(b64_img))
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
        _ = fps, audio_path, lipsync_route, seed
        instance: Dict[str, Any] = {"prompt": prompt}
        if keyframe_path and Path(keyframe_path).is_file():
            kp = Path(keyframe_path)
            instance["image"] = {
                "bytesBase64Encoded": base64.b64encode(kp.read_bytes()).decode("ascii"),
                "mimeType": _mime_for(kp),
            }
        dur_int = max(4, min(8, int(round(duration_s))))
        payload = {
            "instances": [instance],
            "parameters": {"durationSeconds": dur_int},
        }
        op = http_json_request(
            "POST",
            f"{_BASE_URL}/models/{self.video_model}:predictLongRunning",
            headers=self._headers(),
            payload=payload,
            timeout=90.0,
        )
        op_name = str(op.get("name") or "")
        if not op_name:
            raise RuntimeError("Veo did not return an operation name.")

        # Poll operation up to ~5 minutes
        deadline = time.time() + 300.0
        result: Dict[str, Any] = {}
        while time.time() < deadline:
            time.sleep(5.0)
            st = http_json_request("GET", f"{_BASE_URL}/{op_name}", headers=self._headers(), timeout=30.0)
            if st.get("done"):
                if st.get("error"):
                    raise RuntimeError(f"Veo generation error: {st['error']}")
                result = st
                break
        if not result:
            raise RuntimeError("Veo generation timed out after 300s.")

        samples = (
            ((result.get("response") or {}).get("generateVideoResponse") or {}).get("generatedSamples")
            or []
        )
        uri = str(((samples[0] if samples else {}).get("video") or {}).get("uri") or "")
        if not uri:
            raise RuntimeError("Veo operation completed without video URI.")
        video_bytes = http_download_bytes(uri, headers=self._headers(), timeout=180.0)
        out_mp4 = Path(out_mp4)
        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        out_mp4.write_bytes(video_bytes)
        return {"video_path": str(out_mp4.resolve()), "engine": self.video_model, "has_audio": True}
