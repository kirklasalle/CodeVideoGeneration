#!/usr/bin/env python3
"""CodeVideoGeneration GPU Worker Server (`v0.8.5`) — Colab Pro / Remote Open-Weight Node.

Exposes a Bearer-token-protected FastAPI server for:
  - GET  /v1/health   : GPU telemetry, VRAM free/total, loaded capabilities
  - POST /v1/tts      : Zero-shot voice cloning / neural TTS (Chatterbox / Kokoro)
  - POST /v1/image    : Protagonist-consistent keyframe synthesis (Flux Kontext / SDXL)
  - POST /v1/video    : Image-to-Video photorealistic & 2D motion (Wan 2.1 / LTX-Video)
  - POST /v1/lipsync  : Audio-driven lip-sync (LatentSync / passthrough fallback)

Run on Google Colab Pro (L4 24 GB / A100 40–80 GB) or any CUDA workstation:
  CVG_WORKER_TOKEN=<secret> uvicorn cvg_worker_server:app --host 127.0.0.1 --port 8899
"""

from __future__ import annotations

import base64
import gc
import hmac
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel

WORKER_TOKEN = os.environ.get("CVG_WORKER_TOKEN", "").strip()
ENABLE_TTS = os.environ.get("CVG_ENABLE_TTS", "1") == "1"
ENABLE_IMAGE = os.environ.get("CVG_ENABLE_IMAGE", "1") == "1"
ENABLE_VIDEO = os.environ.get("CVG_ENABLE_VIDEO", "1") == "1"
ENABLE_LIPSYNC = os.environ.get("CVG_ENABLE_LIPSYNC", "0") == "1"

app = FastAPI(title="CodeVideoGeneration GPU Worker", version="0.8.5")

# Lazy pipeline cache (cleared between heavy stages to prevent OOM on 24 GB L4)
_CACHE: Dict[str, Any] = {}


def _require_auth(authorization: Optional[str] = Header(default=None)) -> None:
    if not WORKER_TOKEN:
        raise HTTPException(status_code=503, detail="CVG_WORKER_TOKEN is not configured on worker.")
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing Bearer token.")
    provided = authorization[len("Bearer ") :].strip()
    if not hmac.compare_digest(provided, WORKER_TOKEN):
        raise HTTPException(status_code=401, detail="Invalid Bearer token.")


def _free_vram() -> None:
    gc.collect()
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:
        pass


def _gpu_info() -> Dict[str, Any]:
    try:
        import torch

        if torch.cuda.is_available():
            props = torch.cuda.get_device_properties(0)
            free_b, total_b = torch.cuda.mem_get_info(0)
            return {
                "gpu_name": props.name,
                "vram_total_gb": round(total_b / (1024**3), 2),
                "vram_free_gb": round(free_b / (1024**3), 2),
            }
    except Exception:
        pass
    return {"gpu_name": "CPU Only", "vram_total_gb": 0.0, "vram_free_gb": 0.0}


class TtsReq(BaseModel):
    text: str
    voice_preset: str = "hero_baritone"
    voice_sample_b64: Optional[str] = None


class ImageReq(BaseModel):
    prompt: str
    style_prompt: str = ""
    reference_image_b64: Optional[str] = None
    width: int = 1280
    height: int = 720
    seed: int = 42


class VideoReq(BaseModel):
    keyframe_b64: Optional[str] = None
    prompt: str
    duration_s: float = 4.0
    fps: int = 24
    audio_b64: Optional[str] = None
    lipsync_route: str = "joint_audio_video"
    seed: int = 42


class LipsyncReq(BaseModel):
    video_b64: str
    audio_b64: str
    lipsync_route: str = "human_driver"


@app.get("/v1/health")
def health(_: None = Depends(_require_auth)) -> Dict[str, Any]:
    caps = []
    if ENABLE_TTS:
        caps.append("tts")
    if ENABLE_IMAGE:
        caps.append("image")
    if ENABLE_VIDEO:
        caps.append("video")
    if ENABLE_LIPSYNC:
        caps.append("lipsync")
    return {
        "ok": True,
        "version": "0.8.5",
        **_gpu_info(),
        "capabilities": caps,
        "models": {
            "tts": os.environ.get("CVG_TTS_MODEL", "chatterbox / kokoro"),
            "image": os.environ.get("CVG_IMAGE_MODEL", "black-forest-labs/FLUX.1-Kontext-dev"),
            "video": os.environ.get("CVG_VIDEO_MODEL", "Lightricks/LTX-Video"),
            "lipsync": os.environ.get("CVG_LIPSYNC_MODEL", "latentsync"),
        },
    }


@app.post("/v1/tts")
def tts(req: TtsReq, _: None = Depends(_require_auth)) -> Dict[str, Any]:
    if not ENABLE_TTS:
        raise HTTPException(status_code=501, detail="TTS disabled on this worker.")
    _CACHE.clear()
    _free_vram()
    with tempfile.TemporaryDirectory() as td:
        out_wav = Path(td) / "out.wav"
        ref_wav = Path(td) / "ref.wav"
        if req.voice_sample_b64:
            ref_wav.write_bytes(base64.b64decode(req.voice_sample_b64))
        try:
            import torch
            import torchaudio
            from chatterbox.tts import ChatterboxTTS

            model = ChatterboxTTS.from_pretrained(device="cuda" if torch.cuda.is_available() else "cpu")
            wav = model.generate(
                req.text,
                audio_prompt_path=str(ref_wav) if ref_wav.exists() else None,
            )
            torchaudio.save(str(out_wav), wav, model.sr)
            dur_s = float(wav.shape[-1]) / float(model.sr)
            engine = "chatterbox_tts"
            del model
            _free_vram()
            return {
                "wav_b64": base64.b64encode(out_wav.read_bytes()).decode("ascii"),
                "duration_s": round(dur_s, 4),
                "engine": engine,
            }
        except ImportError as exc:
            raise HTTPException(
                status_code=501,
                detail=f"Install chatterbox-tts + torchaudio in Colab for /v1/tts ({exc}).",
            ) from exc


@app.post("/v1/image")
def generate_image(req: ImageReq, _: None = Depends(_require_auth)) -> Dict[str, Any]:
    if not ENABLE_IMAGE:
        raise HTTPException(status_code=501, detail="Image generation disabled on this worker.")
    _CACHE.clear()
    _free_vram()
    try:
        import torch
        from diffusers import AutoPipelineForText2Image
        from io import BytesIO
        from PIL import Image

        model_id = os.environ.get("CVG_IMAGE_MODEL", "stabilityai/sdxl-turbo")
        pipe = AutoPipelineForText2Image.from_pretrained(
            model_id,
            torch_dtype=torch.float16 if torch.cuda.is_available() else torch.float32,
        )
        pipe = pipe.to("cuda" if torch.cuda.is_available() else "cpu")
        prompt = f"{req.style_prompt} {req.prompt}".strip()
        w = max(256, min(1280, (req.width // 8) * 8))
        h = max(256, min(1280, (req.height // 8) * 8))
        gen = torch.Generator(device=pipe.device).manual_seed(int(req.seed))
        result = pipe(prompt=prompt, width=w, height=h, num_inference_steps=4, guidance_scale=0.0, generator=gen)
        img: Image.Image = result.images[0]
        buf = BytesIO()
        img.save(buf, format="PNG")
        del pipe
        _free_vram()
        return {
            "image_b64": base64.b64encode(buf.getvalue()).decode("ascii"),
            "engine": model_id,
        }
    except ImportError as exc:
        raise HTTPException(
            status_code=501,
            detail=f"Install diffusers + transformers + accelerate in Colab for /v1/image ({exc}).",
        ) from exc


@app.post("/v1/video")
def generate_video(req: VideoReq, _: None = Depends(_require_auth)) -> Dict[str, Any]:
    if not ENABLE_VIDEO:
        raise HTTPException(status_code=501, detail="Video generation disabled on this worker.")
    _CACHE.clear()
    _free_vram()
    with tempfile.TemporaryDirectory() as td:
        kf_path = Path(td) / "keyframe.png"
        out_mp4 = Path(td) / "shot.mp4"
        if req.keyframe_b64:
            kf_path.write_bytes(base64.b64decode(req.keyframe_b64))
        try:
            import torch
            from diffusers import LTXImageToVideoPipeline
            from diffusers.utils import export_to_video
            from PIL import Image

            model_id = os.environ.get("CVG_VIDEO_MODEL", "Lightricks/LTX-Video")
            pipe = LTXImageToVideoPipeline.from_pretrained(model_id, torch_dtype=torch.bfloat16)
            pipe.enable_model_cpu_offload()
            img = Image.open(kf_path).convert("RGB")
            num_frames = max(25, min(161, int(round(req.duration_s * req.fps)) | 1))
            out = pipe(
                image=img,
                prompt=req.prompt,
                negative_prompt="blurry, low quality, distorted anatomy, flicker",
                num_frames=num_frames,
                width=704,
                height=480,
                num_inference_steps=30,
                generator=torch.Generator("cuda").manual_seed(int(req.seed)),
            )
            export_to_video(out.frames[0], str(out_mp4), fps=int(req.fps))
            del pipe
            _free_vram()
            return {
                "video_b64": base64.b64encode(out_mp4.read_bytes()).decode("ascii"),
                "engine": model_id,
                "has_audio": False,
            }
        except ImportError as exc:
            raise HTTPException(
                status_code=501,
                detail=f"Install diffusers>=0.32 + imageio[ffmpeg] in Colab for /v1/video ({exc}).",
            ) from exc


@app.post("/v1/lipsync")
def lipsync(req: LipsyncReq, _: None = Depends(_require_auth)) -> Dict[str, Any]:
    if not ENABLE_LIPSYNC:
        raise HTTPException(status_code=501, detail="Lip-sync disabled on this worker.")
    # Safe passthrough mux fallback until LatentSync weights are attached
    with tempfile.TemporaryDirectory() as td:
        in_v = Path(td) / "in.mp4"
        in_a = Path(td) / "in.wav"
        out_v = Path(td) / "out.mp4"
        in_v.write_bytes(base64.b64decode(req.video_b64))
        in_a.write_bytes(base64.b64decode(req.audio_b64))
        proc = subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-i",
                str(in_v),
                "-i",
                str(in_a),
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-shortest",
                str(out_v),
            ],
            check=False,
        )
        if proc.returncode != 0 or not out_v.exists():
            raise HTTPException(status_code=500, detail="FFmpeg mux fallback failed.")
        return {
            "video_b64": base64.b64encode(out_v.read_bytes()).decode("ascii"),
            "engine": "ffmpeg_mux_passthrough",
        }
