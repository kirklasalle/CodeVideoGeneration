# API & CLI Reference (`v0.6.0`)

> **Navigation:** [README](../README.md) · [Architecture](../ARCHITECTURE.md) · [PRD](../PRD.md) · [Glossary](GLOSSARY.md)

Complete reference for every module in the mirrored zero-dependency engines: Python (`lab/engine/`) and Rust (`lab/rust_engine/src/`), plus all CLI tools.

---

## 1. CLI Reference

### `lab/pure_code_video.py` (Python Reference Engine)

| Flag | Type | Default | Description |
| :--- | :---: | :---: | :--- |
| `--width` | `int` | `320` | Output frame width in pixels (supports arbitrary/odd widths via 4B stride). |
| `--height` | `int` | `180` | Output frame height in pixels. |
| `--fps` | `int` | `24` | Constant frame rate (frames per second). |
| `--duration` | `float` | `2.0` | Total video duration in seconds. |
| `--sample-rate` | `int` | `48000` | PCM audio sample rate in Hz. |
| `--channels` | `1 \| 2` | `2` | Audio channel count (`1` mono, `2` stereo). |
| `--motion-blur-samples` | `int` | `1` | Sub-frame temporal samples across $180^\circ$ shutter interval. |
| `--workers` | `int` | `1` | Parallel worker processes (`ProcessPoolExecutor`). |
| `--output` | `path` | `lab/output/pure_code_demo_py.avi` | Destination `.avi` file path. |

### `pure_code_video_rs` (Rust Native HD Engine; `.exe` on Windows)

| Flag | Type | Default | Description |
| :--- | :---: | :---: | :--- |
| `--width` | `usize` | `640` | Output frame width in pixels (`1..=32767`). |
| `--height` | `usize` | `360` | Output frame height in pixels (`1..=32767`). |
| `--fps` | `u32` | `30` | Constant frame rate (`1..=240`). |
| `--duration` | `f64` | `4.0` | Total video duration in seconds (ignored when `--scene-ir` is set). |
| `--sample-rate` | `u32` | `48000` | PCM audio sample rate in Hz (`1..=192000`). |
| `--channels` | `u16` | `2` | Audio channel count (`1` mono, `2` stereo). |
| `--samples` | `usize` | `4` | Sub-frame temporal samples across $180^\circ$ shutter interval (`1..=64`). |
| `--scene-ir` | `path` | `none` | Optional Canonical Scene IR JSON file for multi-act rendering mode. |
| `--pipe-ffmpeg` | `flag` | `false` | Stream directly into FFmpeg over stdin (auto-enabled for `.mp4`/`.mkv`/`.mov`/`.webm` output). |
| `--ffmpeg-codec` | `enum` | `auto` | `auto` (`h264_nvenc` with `libx264` fallback), `h264_nvenc`, `hevc_nvenc`, `libx264`, or `libsvtav1`. |
| `--ffmpeg-bin` | `path` | `auto` | Optional custom path to `ffmpeg` executable. |
| `--crf` | `u32` | `auto` | Quality target (`0..=63`; defaults: `20` NVENC, `18` `libx264`, `26` `libsvtav1`). |
| `--audio-mode` | `enum` | `ir` / `mix` | WAV artifact audio mode: `mix` (80 ms ducked synth bed), `passthrough`, or `synth`. |
| `--output` | `path` | `lab/output/pure_code_demo.avi` | Destination path (`.avi` streams via `AviStreamWriter`; `.mp4`/`.mkv` pipe directly through FFmpeg). |
| `--check-determinism` | `flag` | `false` | Retains probe frames (`[73, 11, 73]`), re-renders out of order, and asserts bit-exact equality. |

### `lab/verify_avi.py` (Container & Determinism Verifier)

| Argument / Flag | Type | Default | Description |
| :--- | :---: | :---: | :--- |
| `path` | `path` (positional) | `lab/output/pure_code_demo.avi` | Path to the `.avi` file to inspect. |
| `--no-python-recheck` | `flag` | `false` | Skip Python `render_frame` byte comparison (use for Rust-rendered AVIs). |
| `--samples` | `int` | `1` | Motion-blur sample count matching the Python render command. |

### `lab/engine/vision_llm.py` (Dual-Backend Local VLM Client)

- **`VlmConfig(backend="auto", base_url=None, model="qwen3-vl:2b", num_ctx=2048, max_tokens=220, temperature=0.0, seed=42, max_image_dim=640, timeout_s=90.0, keep_alive="2m", disable_thinking=True, allow_remote_url=False)`**
- **`validate_vlm_url(url, *, allow_remote=False) -> str`** — requires `http`/`https`, forbids embedded credentials, enforces loopback host unless `allow_remote=True`.
- **`probe_backends(ollama_url, llamacpp_url, timeout_s=2.0, *, allow_remote=False) -> dict`** — non-blocking health/model discovery for both Ollama (`/api/tags`) and `llama-server` (`/health`, `/v1/models`).
- **`analyze_image(image_path, prompt, cfg) -> VlmResponse`** — downscales image to `max_image_dim`, sniffs MIME magic, sends base64 image with redirects disabled to Ollama (`/api/chat`) or `llama-server` (`/v1/chat/completions`), strips `<think>...</think>` wrappers on **both** backends, and returns parsed timings (`prompt_tps`, `eval_tps`, `wall_s`).
- **`unload_ollama_model(model, base_url, *, allow_remote=False) -> None`** — evicts Ollama model from VRAM immediately (`keep_alive: 0`).

### `lab/engine/artifacts.py` (Universal Artifact-to-Scene-IR Frontend)

- **`compile_artifacts_to_ir(inputs, title=..., width=640, height=360, fps=30, act_duration_s=2.4, max_artifacts=12, vlm_cfg=None, unload_ollama=False, max_file_bytes=128 MiB) -> dict`** — classifies `document`, `code`, `data` (CSV/TSV/JSON), `audio` (8/16/24/32-bit PCM WAV RMS envelope), `image` (luminance histogram + optional deterministic VLM caption), and universal `binary` fallback (16-bin uniform byte distribution + Shannon entropy), computes length-prefixed SHA-256 `seed_hash`, and unloads Ollama whenever used (including `"auto"` fallback).

### `lab/artifact_to_video.py` (Universal Artifact Compiler CLI)

- Accepts one or more files/directories (`document`, `code`, `data`, `audio`, `image`, `binary` fallback).
- Optional VLM flags: `--vlm-backend {none,auto,ollama,llamacpp}`, `--vlm-url`, `--vlm-model`, `--vlm-num-ctx` (`2048`), `--vlm-max-dim` (`640`), `--vlm-allow-remote`.

### `lab/engine/ffmpeg_pipe.py` (Optional Streaming Compression & Verification)

- **`find_media_tool(name="ffmpeg") -> Path | None`** — checks `PATH`, then `G:\Program Files\FFmpeg\bin` on Windows.
- **`probe_ffmpeg_capabilities() -> dict`** — cached capability matrix (`available`, `ffmpeg_path`, `ffprobe_path`, `h264_nvenc`, `hevc_nvenc`, `libx264`, `libsvtav1`).
- **`stream_avi_to_ffmpeg(...) -> str`** — streams raw BGR24 + PCM audio directly into FFmpeg stdin with zero intermediate `.avi` on disk; returns active encoder.
- **`verify_compressed_media(media_path, expected_width, expected_height, expected_frames, expected_fps) -> dict`** — verifies streams, dimensions, duration, and A/V sync via `ffprobe`.
- **`extract_keyframes_ffmpeg(media_path, ir, job_id, keyframes_dir) -> list[dict]`** — extracts midpoint PNG keyframes per act from `.mp4`/`.mkv`.

### `lab/studio_server.py` (Hardened Local Web Studio REST API, `v0.6.0`)

- **CLI Flags:** `--host` (`127.0.0.1`), `--port` (`8765`), `--no-open`, `--allow-dir <path>` (repeatable), `--allow-remote-vlm`.
- **Security Contract:** All responses include `Content-Security-Policy` (with `media-src 'self'`), `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, and `Referrer-Policy: no-referrer`. Every request validates `Host`; every `POST` validates `Origin` (if present), `X-CSRF-Token` (injected via `<meta name="cvg-csrf">`), body size (`2 MiB` JSON / `100 MiB` upload), and `Content-Type: application/json` (except binary upload). Hand-edited `scene_ir` `source_path` entries are validated against `allowed_input_roots`. Uploads are stored outside `OUTPUT_DIR`.
- **`GET` Endpoints:** `/`, `/api/health` (includes `ffmpeg` caps), `/api/vlm/probe`, `/api/render/status?job_id=...`, `/api/ir/download`, `/keyframes/<job_id>/<file>.png`, `/media/<file>.{mp4,mkv,avi}`.
- **`POST` Endpoints:** `/api/artifacts/upload` (`X-Filename`), `/api/artifacts/samples`, `/api/artifacts/from-paths`, `/api/compile-ir` (`audio_mode`), `/api/render` (`output_format`, `audio_mode`), `/api/critic`, `/api/system/open` (strictly `.avi`/`.mp4`/`.mkv` directly inside `output_dir` for `target="file"`).

### `lab/vlm_benchmark_and_critic.py` (VLM Benchmark & Protocol Tester)

- Flags: `--image <path>`, `--backend {auto,ollama,llamacpp,both}`, `--models <csv>`, `--ollama-url`, `--llamacpp-url`, `--num-ctx`, `--max-dim`, `--unload-after`, `--self-test-protocol`.

---

## 2. Module API Reference

### Module 1: Math & Easing (`math_easing.py` / `math.rs`)

| Function | Python Signature | Rust Signature | Description |
| :--- | :--- | :--- | :--- |
| `clamp` | `(x: float, lo=0.0, hi=1.0) -> float` | `(x: f32, lo: f32, hi: f32) -> f32` | Clamps scalar into `[lo, hi]`. |
| `lerp` | `(a: float, b: float, t: float) -> float` | `(a: f32, b: f32, t: f32) -> f32` | Linear interpolation `a + (b - a) * t`. |
| `smoothstep` | `(edge0: float, edge1: float, x: float) -> float` | `(edge0: f32, edge1: f32, x: f32) -> f32` | Cubic Hermite interpolation `3t^2 - 2t^3` on `[edge0, edge1]`. |
| `ease_in_out_cubic` | `(t: float) -> float` | `(t: f32) -> f32` | Symmetric cubic S-curve easing on `[0, 1]`. |
| `rotate_2d` | `(x: float, y: float, angle_rad: float) -> (float, float)` | `(x: f32, y: f32, angle_rad: f32) -> (f32, f32)` | Counter-clockwise 2D vector rotation. |
| `spring_damped` | `(t: float, stiffness=110.0, damping=13.5, mass=1.0) -> float` | `(t: f32, stiffness: f32, damping: f32, mass: f32) -> f32` | Closed-form damped harmonic oscillator step response (0 → 1). Handles underdamped, critical, and overdamped regimes analytically. |

### Module 2: Color Science (`color.py` / `color.rs`)

| Function | Python Signature | Rust Signature | Description |
| :--- | :--- | :--- | :--- |
| `srgb_to_linear` | `(c: float) -> float` | `(c: f32) -> f32` | Exact IEC 61966-2-1 sRGB EOTF (`[0, 1]` → linear). |
| `linear_to_srgb` | `(l: float) -> float` | `(l: f32) -> f32` | Exact IEC 61966-2-1 sRGB OETF (linear → `[0, 1]`). |
| `fast_linear_to_srgb` | `(l: float) -> float` | *(direct `linear_to_srgb`)* | 4096-entry LUT lookup accelerating Python post-processing. |
| `aces_filmic` | `(x: float) -> float` | `(x: f32) -> f32` | Narkowicz (2015) ACES Filmic HDR→SDR tone-mapping fit. |
| `ign_dither` | `(x: int, y: int) -> float` | `(x: usize, y: usize) -> f32` | Deterministic Interleaved Gradient Noise centered in `[-0.5, +0.5]`. |

### Module 3: 2D SDFs & Glow (`sdf.py` / `sdf.rs`)

| Function | Python Signature | Rust Signature | Description |
| :--- | :--- | :--- | :--- |
| `sd_circle` | `(px, py, cx, cy, r) -> float` | `(px, py, cx, cy, r) -> f32` | Exact signed distance to a circle centered at `(cx, cy)`. |
| `sd_rounded_box` | `(px, py, cx, cy, half_w, half_h, radius) -> float` | `(px, py, cx, cy, half_w, half_h, radius) -> f32` | Exact signed distance to an axis-aligned rounded rectangle. |
| `sd_segment` | `(px, py, ax, ay, bx, by) -> float` | `(px, py, ax, ay, bx, by) -> f32` | Exact unsigned distance to line segment `AB`. |
| `sd_ellipse_approx` | `(px, py, cx, cy, rx, ry) -> float` | `(px, py, cx, cy, rx, ry) -> f32` | Gradient-normalized approximate signed distance to an ellipse. |
| `smooth_glow_kernel` | `(dist, sigma, max_radius) -> float` | `(dist, sigma, max_radius) -> f32` | Compact $C^1$ glow kernel `exp(-d/sigma) * (1 - (d/R)^2)^2`, exact `0.0` at `dist >= max_radius`. |

### Module 4: Linear HDR Framebuffer (`framebuffer.py` / `framebuffer.rs`)

- **`row_stride_bgr24(width)`** → `(width * 3 + 3) & ~3` (4-byte aligned `BI_RGB` scanline size).
- **`LinearFrameBuffer(width, height)`** — holds separate `r`, `g`, `b` float planes (`width * height` pixels, top-down origin).
  - `blend_additive(idx, cr, cg, cb, weight)` — linear light accumulation (`c += src * weight`).
  - `blend_over(idx, cr, cg, cb, alpha)` — linear `source-over` blending (`c = src * a + c * (1 - a)`).
  - `accumulate_scaled(other, scale)` — sums scaled sub-frames for shutter-angle motion blur.

### Module 5: Post-Processing (`postprocess.py` / `postprocess.rs`)

- **`encode_bgr24_bottom_up(fb, vignette_strength=0.28)`**
  - Pipeline order: radial vignette → ACES Filmic → linear→sRGB → IGN dither → bottom-up BGR24 with 4-byte row stride padding.
  - Returns `bytes` (Python) or `Vec<u8>` (Rust) of exact length `row_stride_bgr24(width) * height`.

### Module 6: Scene Renderer (`scene.py` / `scene.rs`)

- **Constants:** `BEAT_HZ = 2.0` (120 BPM master clock), `ORBIT_ECCENTRICITY_X = 1.24`, `ORBIT_ECCENTRICITY_Y = 0.70`, `SATELLITES` (3 orbital bodies).
- **`render_subframe(t, duration, width, height) -> LinearFrameBuffer`** — evaluates all 6 visual layers purely from timestamp `t`.
- **`render_frame(frame_idx, total_frames, width, height, fps, motion_blur_samples=1) -> bytes / Vec<u8>`** — integrates across `[t, t + 0.5 / fps]` when `motion_blur_samples > 1`, then calls `encode_bgr24_bottom_up`.

### Module 7: Procedural Audio DSP (`audio.py` / `audio.rs`)

- **`render_audio_chunk(num_samples, sample_rate, start_sample_idx, total_samples, channels=2) -> bytes / Vec<u8>`**
  - Synthesizes 16-bit signed little-endian interleaved PCM locked to `BEAT_HZ = 2.0`.
  - Uses `f64` precision in both Python and Rust for phase-accurate continuity across chunk boundaries.
  - Includes widened Cmaj9 pad (+ 2nd harmonic), orbital shimmer tone, tight sub-bass kick, 0.15s cosine fade-in/out, and `tanh` soft limiter (`±29000` headroom).

### Module 8: Binary RIFF/AVI 1.0 Muxer (`avi_muxer.py` / `avi.rs`)

- **Python:** `write_avi(output_path, width, height, fps_num, fps_den, sample_rate, video_frames, audio_chunks, audio_channels=2) -> None`
- **Rust:** `write_avi(output_path: &Path, spec: &AviSpec, video_frames: &[Vec<u8>], audio_chunks: &[Vec<u8>]) -> io::Result<()>`
- Writes word-aligned `00db` / `01wb` interleaved chunks inside `LIST 'movi'` and complete `idx1` offset table relative to the `'movi'` FourCC.
