# 06 — Compute Backends & Colab Pro

> **Navigation:** [← 05 Project Management](05-Project-Management-and-Workflows.md) · **06 Compute Backends & Colab Pro** · [07 Observability, Tracing & Security →](07-Observability-Tracing-and-Security.md)

**CodeVideoGeneration (`v0.8.5`)** decouples story direction and audio mastering from heavy GPU pixel synthesis using the **`SynthesisProvider`** plugin layer (`lab/engine/providers/`). You keep **100% free Local 2.5D production as the default**, and turn on **Google Colab Pro**, **self-hosted GPU servers**, or **Cloud APIs** whenever you want full photorealistic I2V or zero-shot `.wav` voice cloning.

---

## Compute Economics & GPU VRAM Tier Map

![Compute Economics & GPU VRAM Tier Architecture](assets/chart_unit_economics.png)

*Why a pluggable hybrid wins: direct, iterate, voice-time, and critique locally for **\$0.00**, then fire heavy photorealistic shots at an **L4/A100** Colab runtime or pay-per-second API only once your edit is locked.*

---

## All 5 Compute Backends Compared

| Backend ID | Implementation | Models / Capabilities | Auth / Secret | Default Fallback |
| :--- | :--- | :--- | :--- | :--- |
| **`local`** *(Default)* | `cinema_assembler.py` + `voice_engine.py` | 3-plane 2.5D, On-Twos 12 fps cel, Windows SAPI TTS, FFmpeg mastering | None (100% offline) | Built-in |
| **`colab`** | `HttpWorkerProvider` + `lab/colab/cvg_gpu_worker.ipynb` | SDXL / Flux Kontext, LTX-Video I2V, Chatterbox voice cloning, LatentSync | Bearer Token (`CVG_COLAB_TOKEN`) | Local 2.5D / SAPI |
| **`remote`** | `HttpWorkerProvider` + `lab/colab/cvg_worker_server.py` | Same open-weight worker on RunPod / Modal / LAN CUDA workstation | Bearer Token (`CVG_REMOTE_TOKEN`) | Local 2.5D / SAPI |
| **`cloud_google`** | `GoogleVeoProvider` (`google_veo.py`) | Gemini Image keyframes, Veo long-running I2V, Gemini TTS | `GEMINI_API_KEY` (`x-goog-api-key`) | Local 2.5D / SAPI |
| **`cloud_fal`** | `FalProvider` (`fal_provider.py`) | Flux Kontext, Wan I2V, F5-TTS, LatentSync via `queue.fal.run` | `FAL_KEY` (`Authorization: Key`) | Local 2.5D / SAPI |

> **Zero Secret Leaks:** Credentials saved in Studio Step 2 are written atomically to gitignored `lab/output/_secrets/providers.json` (or read from env vars). `GET /api/providers/status` **never** returns raw keys or tokens—only masked hints like `****9876`.

---

## Step-by-Step: Connecting Your Google Colab Pro GPU (`L4` / `A100`)

```mermaid
sequenceDiagram
    participant Studio as Local Studio (GTX 1050 Ti)
    participant Tunnel as Cloudflare HTTPS Quick Tunnel
    participant Colab as Colab Pro (L4 24 GB / A100)
    participant Models as Chatterbox / SDXL / LTX-Video

    Colab->>Colab: Cell 1-2: Check GPU, install deps + cloudflared
    Colab->>Tunnel: Cell 3: Start uvicorn :8899 + cloudflared tunnel
    Tunnel-->>Colab: Print https://xxxx.trycloudflare.com + Bearer Token
    Note over Studio,Colab: User pastes URL + Token into Studio Step 2
    Studio->>Tunnel: POST /api/providers/test -> GET /v1/health (Bearer)
    Tunnel->>Colab: Constant-time hmac.compare_digest check
    Colab-->>Studio: {online: true, gpu_name: "NVIDIA L4", capabilities: [...]}
    Studio->>Tunnel: POST /v1/tts -> /v1/image -> /v1/video (lazy VRAM cleanup)
    Colab->>Models: Load -> Infer -> gc.collect() -> torch.cuda.empty_cache()
    Colab-->>Studio: Base64 WAV / PNG / MP4 -> FFmpeg normalize & master
```

### Launch Steps
1. Open [lab/colab/cvg_gpu_worker.ipynb](../lab/colab/cvg_gpu_worker.ipynb) in Google Colab (https://colab.research.google.com/).
2. Select **Runtime → Change runtime type → L4 GPU** (24 GB VRAM) or **A100** (40–80 GB VRAM).
3. Run **Cell 1** (checks CUDA, enables `TTS`, `IMAGE`, `VIDEO`, generates a random 24-byte `CVG_WORKER_TOKEN`).
4. Run **Cell 2** (installs FastAPI, Diffusers, Chatterbox TTS, and `cloudflared`).
5. Run **Cell 3** (downloads/starts `cvg_worker_server.py` on `127.0.0.1:8899`, opens HTTPS quick tunnel, and prints both values).
6. In **CodeVideo Studio → Step 2 → Compute Backend**, select **`Google Colab Pro GPU Worker (L4 / A100)`**, paste the **Worker HTTPS URL** and **Bearer Token**, click **`Save Connection`**, then **`Test Connection`**.

---

## Self-Hosted Remote GPU Worker Protocol (`cvg_worker_server.py`)

Run the exact same server on any Linux/Windows CUDA host (RunPod, Modal, Paperspace, or LAN workstation):

```bash
export CVG_WORKER_TOKEN="replace-with-long-random-secret"
export CVG_ENABLE_TTS=1 CVG_ENABLE_IMAGE=1 CVG_ENABLE_VIDEO=1 CVG_ENABLE_LIPSYNC=0
uvicorn lab.colab.cvg_worker_server:app --host 127.0.0.1 --port 8899
```

### Wire Protocol Endpoints (All require `Authorization: Bearer <token>`)

| Method & Path | Request JSON Fields | Response JSON Fields |
| :--- | :--- | :--- |
| **`GET /v1/health`** | *(none)* | `{ok, version, gpu_name, vram_total_gb, vram_free_gb, capabilities[], models{}}` |
| **`POST /v1/tts`** | `{text, voice_preset, voice_sample_b64?}` | `{wav_b64, duration_s, engine}` |
| **`POST /v1/image`** | `{prompt, style_prompt, reference_image_b64?, width, height, seed}` | `{image_b64, engine}` |
| **`POST /v1/video`** | `{keyframe_b64?, prompt, duration_s, fps, audio_b64?, lipsync_route, seed}` | `{video_b64, engine, has_audio}` |
| **`POST /v1/lipsync`** | `{video_b64, audio_b64, lipsync_route}` | `{video_b64, engine}` |

> **VRAM Safety:** `cvg_worker_server.py` clears `_CACHE` and calls `gc.collect()` + `torch.cuda.empty_cache()` between every stage so 24 GB **L4** GPUs do not crash with OOM when switching from Flux/SDXL → LTX-Video → Chatterbox TTS.

---

> **Navigation:** [← 05 Project Management](05-Project-Management-and-Workflows.md) · [07 — Observability, Tracing & Security →](07-Observability-Tracing-and-Security.md)
