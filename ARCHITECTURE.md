# System Architecture & Architecture Decision Records

This document specifies the **actually implemented `v0.6.0` architecture** of the mirrored Python and Rust pure-code video engines, Universal Artifact-to-Video Compiler, Dual-Backend Local VLM client, WAV Audio Mixer, Direct FFmpeg Streaming Pipe, and Hardened Local Web Studio in `lab/`. For the broader industry blueprint (including `wgpu`, Skia/Vello, NVDEC/NVENC AV1, and neuro-symbolic studio architectures), see [Part IV: Engine Architecture](docs/04-software-architecture-for-code-video-engines.md).

---

## 1. High-Level System Architecture

```mermaid
flowchart LR
    CLI["CLI Dispatcher\n(main.rs / pure_code_video.py)"] --> Par["Parallel Frame Pool\n(thread::scope / ProcessPool)"]
    CLI --> Acc["Rational A/V Clock\nround((i+1)*sr*den/num)"]

    Par --> Sub["Sub-Frame Evaluator\nrender_subframe(t)"]
    Sub --> Prim["Math + 2D SDFs + C1 Glow\n(math / sdf / color)"]
    Prim --> FB["Linear HDR FrameBuffer\n(f32/f64 R, G, B)"]
    FB --> Blur["180-deg Shutter Integrator\n(linear-light average)"]
    Blur --> Post["Post-Process Pipeline\nVignette -> ACES -> sRGB -> IGN"]
    Post --> Pack["Bottom-Up BGR24\n(4-byte row stride)"]

    Acc --> DSP["Stereo 48 kHz DSP Synth\n(Cmaj9 + kick + tanh limiter)"]

    Pack --> Mux["RIFF / AVI 1.0 Muxer\nhdrl + movi (00db/01wb) + idx1"]
    DSP --> Mux
    Mux --> Ver["Binary & Determinism Verifier\n(verify_avi.py / --check-determinism)"]
```

## 2. Core Pipeline Stages & Dataflow

### Stage 1: Frame-Pure Temporal Evaluation
Every output frame index $n \in [0, N-1]$ maps deterministically to timestamp $t_n = n / \text{fps}$. Zero mutable state persists between frames. Parallel workers receive disjoint frame indices and produce identical byte buffers regardless of execution order.

### Stage 2: Linear HDR Rendering & Compositing
All scene layers render into a top-down floating-point `LinearFrameBuffer` (`r`, `g`, `b` planes). Colors decoded from sRGB via IEC 61966-2-1 allow linear-light addition exceeding `1.0` without clipping:
1. **Backdrop & AA Grid:** Radial linear gradient + analytical sub-pixel `smoothstep` grid lines masked by radial spotlight falloff.
2. **Orbit Guides:** Gradient-normalized approximate ellipse SDFs rendered with subtle additive glow.
3. **Central Ring:** Analytical circle-band SDF with compact $C^1$ smooth-zero halo.
4. **Satellites:** Tapering angular motion trail segments + center tether + compact $C^1$ glow + pseudo-3D Lambertian/Blinn-Phong/Fresnel sphere shading.
5. **Center Emblem:** Rotated rounded-box SDF with diagonal sheen and inner cyan stroke.
6. **HUD Progress Pill:** Track pill with specular top rim, beat tick marks aligned to `BEAT_HZ = 2.0`, fill pill, and glowing playhead dot.

### Stage 3: Shutter-Angle Temporal Supersampling
When `samples > 1`, `render_frame` evaluates `S` sub-frames across `[t, t + 0.5 / fps]` (a $180^\circ$ cinema shutter interval) and averages them linearly in `LinearFrameBuffer` **before** tone mapping.

### Stage 4: Post-Processing & Quantization
`encode_bgr24_bottom_up` executes per pixel:
1. **Radial vignette** (`smoothstep(0.45, 1.25, dist)` scaled by `vignette_strength = 0.28`).
2. **ACES Filmic tone mapping** (Narkowicz fit) rolling HDR highlights cleanly into `[0, 1]`.
3. **IEC 61966-2-1 linear → sRGB transfer** (direct in Rust `f32`; 4096-entry LUT in Python).
4. **Deterministic Interleaved Gradient Noise (IGN)** (`[-0.5, +0.5]` per pixel `(x, y)`) before rounding to `u8`, breaking up dark-gradient banding with zero temporal flicker.
5. **Scanline re-orientation & alignment:** flips top-down `y_top` to bottom-up `y_bottom = height - 1 - y_top`, packs `B, G, R`, and pads rows to `stride = (width * 3 + 3) & ~3`.

### Stage 5: Synchronized Audio & Rational Accumulator
For frame index `i`:
```text
target_samples = round((i + 1) * sample_rate * fps_den / fps_num)
chunk_samples  = target_samples - emitted_samples
```
`render_audio_chunk` synthesizes exact sample frames locked to `BEAT_HZ = 2.0` (120 BPM) with stereo Cmaj9 pad, orbital shimmer pan, tight kick pulse, cosine fades, and soft `tanh` mastering limiter.

### Stage 6: RIFF / AVI 1.0 Binary Layout Invariants
```text
RIFF (total_size - 8) 'AVI '
├── LIST 'hdrl'
│   ├── 'avih' (56 B: AVIMAINHEADER, flags=0x110 AVIF_HASINDEX|AVIF_ISINTERLEAVED)
│   ├── LIST 'strl' (video)
│   │   ├── 'strh' (56 B: 'vids'/'DIB ', dwScale=fps_den, dwRate=fps_num)
│   │   └── 'strf' (40 B: BITMAPINFOHEADER, biCompression=0 BI_RGB, biHeight>0 bottom-up)
│   └── LIST 'strl' (audio)
│       ├── 'strh' (56 B: 'auds', dwScale=1, dwRate=sample_rate, dwSampleSize=block_align)
│       └── 'strf' (18 B: WAVEFORMATEX, wFormatTag=1 PCM, wBitsPerSample=16, cbSize=0)
├── LIST 'movi'
│   ├── '00db' (frame 0 BGR24) + optional 0x00 pad if odd size
│   ├── '01wb' (chunk 0 PCM)   + optional 0x00 pad if odd size
│   └── ... (interleaved pairs)
└── 'idx1' (16 B per chunk: FourCC, dwFlags=0x10, dwChunkOffset rel. to 'movi' FourCC, dwChunkSize)
```

## 3. Python ↔ Rust Module Parity Contract

| Subsystem | Python (`lab/engine/`) | Rust (`lab/rust_engine/src/`) | Parity Note |
| :--- | :--- | :--- | :--- |
| Math & Spring | `math_easing.py` | `math.rs` | Identical formulas; Python uses `f64`, Rust uses `f32` |
| Color & Dither | `color.py` | `color.rs` | Python uses 4096-entry sRGB LUT; Rust evaluates `powf` directly |
| SDF & Glow | `sdf.py` | `sdf.rs` | Exact formula parity |
| Framebuffer | `framebuffer.py` | `framebuffer.rs` | Identical `stride` & blending algebra |
| Post-Process | `postprocess.py` | `postprocess.rs` | Identical vignette/ACES/sRGB/IGN order |
| Scene | `scene.py` | `scene.rs` | Exact layout, colors, constants & layer order |
| Audio | `audio.py` | `audio.rs` | Identical `f64` DSP synthesis in both languages |
| AVI Muxer | `avi_muxer.py` | `avi.rs` | Identical binary header & `idx1` layout; Rust streams via `BufWriter` |

*(Minor $\pm 1$ LSB differences between Python and Rust renders are expected due to `f64`/LUT vs. `f32`/direct `powf`, while **each engine is strictly bit-exact with itself** across arbitrary thread/process schedules.)*

## 4. Architecture Decision Records (ADRs)

### ADR-001: Zero External Dependencies for Core Lab
- **Context:** Readers should run and study pure-code video generation without installing `ffmpeg`, `blender`, `numpy`, or crates.
- **Decision:** Restrict `lab/engine/` to Python 3 stdlib and `lab/rust_engine/` to Rust `std` only.
- **Consequence:** Instant reproducibility everywhere; compressed MP4/AV1 output is deferred to optional FFmpeg post-transcoding or `v0.4.0`.

### ADR-002: Uncompressed RIFF/AVI 1.0 as Learning Container
- **Context:** `MP4/ISOBMFF` requires complex box trees and compressed bitstreams; raw `.y4m` omits audio.
- **Decision:** Implement spec-compliant RIFF/AVI 1.0 supporting uncompressed `BI_RGB` video, `PCM` audio, and full `idx1` indexing.
- **Consequence:** Under ~150 lines of readable binary packing code; plays natively in VLC/mpv/WMP; trade-off is large disk footprints (`~80 MB` for 4s `640×360`).

### ADR-003: Frame-Pure Analytical Evaluation Over Stateful Integration
- **Context:** Iterative Euler physics (`x += v * dt`) breaks random access and parallel frame sharding.
- **Decision:** Use closed-form analytical solutions (`spring_damped`, trigonometric orbits, `t`-indexed noise/trails).
- **Consequence:** $O(1)$ seeking, effortless multi-core sharding, and bit-exact determinism.

### ADR-004: Linear HDR + ACES Filmic + IGN Dithering
- **Context:** v0.1.0 direct additive clamping clipped bright overlaps and banded dark gradients.
- **Decision:** Standardize on linear HDR accumulation followed by vignette, Narkowicz ACES Filmic curve, sRGB transfer, and deterministic IGN dithering.
- **Consequence:** Clean highlight roll-off and banding-free dark backgrounds with negligible CPU overhead.

### ADR-005: Mirrored Python Reference + Rust Native HD Engines
- **Context:** Python is ideal for readable research prototyping; Rust provides production-grade CPU throughput without changing semantics.
- **Decision:** Maintain identical 8-module decomposition in both Python and Rust.
- **Consequence:** Python delivers ~10 fps at `320×180 (1×)`; Rust delivers ~31 fps at `640×360 (4× blur)`—roughly **~50× higher sub-pixel throughput** on the same 4-core CPU.

### ADR-006: LLVM-Style Canonical Scene IR for Universal Artifact Compilation (`v0.3.0`)
- **Context:** The ultimate goal is compiling *any and all artifacts* into deterministic video without coupling every input parser directly to pixel rasterization code.
- **Decision:** Introduce a strict two-stage compiler pipeline:
  1. **Universal Frontend (`lab/engine/artifacts.py` + `lab/artifact_to_video.py`):** Auto-classifies any file (`document`, `code`, `data`, `audio`, `image`, `binary` fallback), extracts exact ground-truth structure/metrics, computes a length-prefixed SHA-256 `seed_hash`, and emits `scene_ir.json`.
  2. **Native HD IR Backend (`json_ir.rs` + `font.rs` + `ir_scene.rs`):** Parses the canonical JSON IR with zero external crates (bounded nesting depth, strict RFC 8259 numbers, UTF-16 surrogate pairs) and streams multi-act HD video via `AviStreamWriter` in `O(threads)` RAM.
- **Consequence:** New artifact types (PDF, Git diffs, glTF, neural b-roll) only need a small frontend adapter targeting the same IR, and future GPU/web backends (`wgpu`, Remotion, Manim) can render the exact same `scene_ir.json`.

### ADR-007: Dual-Backend Local VLM & Hardened Local Web Studio (`v0.4.0–v0.5.1`)
- **Context:** Interactive artifact curation, keyframe visual QA, and image captioning benefit from local VLMs (`Ollama` and `llama.cpp`) inside strict 4 GB VRAM limits without exposing the host to local-web attack chains.
- **Decision:**
  - `lab/engine/vision_llm.py` enforces loopback-only `http`/`https` URL validation (no redirects, size cap), `temperature=0.0` with `seed=42`, MIME-sniffed data URIs, `<think>...</think>` stripping across both backends, and reliable Ollama VRAM eviction (`keep_alive: 0`) even in `"auto"` mode.
  - `lab/studio_server.py` isolates uploads outside `OUTPUT_DIR`, enforces per-session `X-CSRF-Token`, `Host`/`Origin`, and `Content-Type: application/json` checks, confines input paths to explicit allowlisted roots, restricts `os.startfile` strictly to `.avi` files directly inside `OUTPUT_DIR`, serializes renders with atomic file replacement, and pairs with zero-`.innerHTML` DOM rendering + strict CSP headers in `lab/studio/app.js`.
- **Consequence:** Local Studio remains zero-dependency while closing XSS, VLM prompt-injection RCE, LFI, SSRF, DNS-rebinding, and CSRF attack paths.

### ADR-012: Smart Folder Ingestion, Categorized Asset Library & Zero-Clip Splitter (`v0.9.0`)
- **Context:** Manually uploading individual scripts, portraits, scores, and datasets into separate forms slows down real multi-asset production, and fixed/narrow CSS gutters risk clipping controls on smaller viewports.
- **Decision:** Add `lab/engine/folder_classifier.py` to recursively classify dropped folders (`screenplay`, `character_notes`, `protagonist_image`, `scene_image`, `voice_sample`, `music_score`, `sfx_audio`, `data_artifact`, `code_artifact`) and auto-populate Studio profile, protagonist, script, dialogue, score, voice sample, tags & slides queue with manual role override (`assign-asset`). Enforce full-viewport flex layout (`100vh`), `min-width: 0` wrapping, and a `12px` mouse/pointer/touch draggable center splitter (`body.is-resizing` lock).
- **Consequence:** Users drop a single project folder and immediately get an organized, render-ready workspace with zero clipped buttons across all window sizes and scales.

### ADR-011: Unified Compute Provider Plugins & Colab Pro GPU Worker (`v0.8.5`)
- **Context:** Local 4 GB Pascal GPUs excel at directing, Local 2.5D animation, local SAPI TTS, VLM critique, and FFmpeg mastering—but cannot natively run frontier photorealistic DiT video models or zero-shot neural voice cloning.
- **Decision:** Introduce `SynthesisProvider` (`lab/engine/providers/`) behind pure stdlib REST adapters (`HttpWorkerProvider` for `colab`/`remote`, `GoogleVeoProvider` for `cloud_google`, `FalProvider` for `cloud_fal`) paired with a Bearer-authenticated FastAPI worker + Colab Pro L4/A100 notebook (`lab/colab/`). Secrets live locally in gitignored `_secrets/providers.json` (or env vars) and are strictly masked in browser APIs. `local` remains the default backend and automatic fallback.
- **Consequence:** Users can seamlessly upgrade any project from free Local 2.5D previz to Google Colab Pro, self-hosted GPU workstations, or frontier Cloud APIs without changing `StoryIR`, project files, or mastering code.

### ADR-010: Durable Local Project Management & Asset Promotion (`v0.8.0`)
- **Context:** Uploaded temp files inside `%TEMP%\codevideo_studio_uploads` do not persist reliably across reboots, and users managing multi-episode stories across all 3 Studio profiles need durable organization, versioning, render history, and portable backups.
- **Decision:** Store each project in `<projects_dir>/<project_id>/` (`lab/projects/` on `D:`, gitignored) with atomic `project.json` (`cvg.project/v1`) and a dedicated `assets/` directory. On create/save, uploaded temp files are promoted into `assets/` automatically, while `projects_dir` is added to `allowed_input_roots`. Duplicate clones assets with path remapping; Export streams a portable `.cvg.zip` with relative `assets/` paths.
- **Consequence:** Projects are completely self-contained, resilient across restarts, safely confined against path traversal, and integrated with automated render-history recording and Studio's slide-over Project Hub + `Project & History` inspector tab.

### ADR-009: Tri-Profile Studio, `StoryIR` & Local 2.5D Animation Default (`v0.7.0`)
- **Context:** Animated slides serve telemetry/explainer decks well, whereas storytellers need character-driven 2D animation and photorealistic cinema directed deterministically from one protagonist image, story/action text, and dialogue—with free, offline **Local 2.5D production as the default** on consumer hardware (`GTX 1050 Ti 4 GB`).
- **Decision:**
  - Introduce `cvg.story_ir/v1` (`lab/engine/story_ir.py`) defining curated style/animation catalogs (`parallax_25d` default, `on_twos_cel` 12 fps stepped, `dialogue_cutout`, `generative_2d_i2v`), compute backends (`local` default, plus Phase 3+ slots for `colab`, `remote`, `cloud_google`, `cloud_fal`), dual-route lip-sync routing (`human_driver` vs. `joint_audio_video`), and a deterministic screenplay/story parser.
  - Add audio-first local voice synthesis (`lab/engine/voice_engine.py`, Windows `System.Speech` via static env-var parameterized PowerShell + FFmpeg mastering, with pure-Python fallback) and RMS speech envelope extraction.
  - Add `lab/engine/cinema_assembler.py` composing 3-plane parallax shots (1.28× atmospheric backdrop, feathered hero plate with voice-locked illumination pulse, foreground parallax particles), timed subtitles, direct RGB24 streaming into FFmpeg, and sidechain-ducked score/synth mastering.
  - Surface all three profiles (`Animated Slides`, `2D Animation`, `True Video Production`) behind one hardened local Studio UI (`lab/studio/`) with zero `.innerHTML` and full CSRF + path-allowlist enforcement.
- **Consequence:** Users can produce voiced, music-scored 2.5D animated shorts and cinema previz locally today with zero cloud spend, while keeping the exact same `StoryIR` contract ready for Phase 2–5 GPU/Colab/Cloud upgrades.

### ADR-008: Direct FFmpeg Streaming Pipe & Native WAV Audio Mixing (`v0.6.0`)
- **Context:** Uncompressed `BGR24` AVI files rapidly consume scarce SSD space (`~80 MB` for 4s at `360p`; `~760 MB` for 9.6s at `720p`), and `audio` artifacts previously ignored input WAV waveforms during rendering.
- **Decision:**
  - Generalize `AviStreamWriter<W: Write>` to stream either to disk (strict 4 GiB RIFF limit) or directly into `ffmpeg -f avi -i pipe:0` (`ffmpeg.rs` / `ffmpeg_pipe.py`) with streaming overflow header saturation, background stderr draining (zero pipe deadlock), odd-dimension padding (`pad=ceil(iw/2)*2:ceil(ih/2)*2`), automatic `h264_nvenc -> libx264` fallback, and `ffprobe` verification.
  - Implement a zero-crate WAV decoder & linear-interpolating stereo resampler (`wav.rs`) supporting PCM 8/16/24/32-bit LE, IEEE float 32/64-bit LE, and `WAVE_FORMAT_EXTENSIBLE`, integrated into `audio.rs` with `mix` (80 ms sidechain ducking to `0.18`), `passthrough` (unity-gain WAV playback), and `synth` modes.
  - Validate every `source_path` inside hand-edited Scene IR JSON against `allowed_input_roots` in `studio_server.py`.
- **Consequence:** Compressed `.mp4`/`.mkv` outputs shrink ~98% with zero intermediate `.avi` bytes written to disk, real WAV audio plays cleanly inside rendered films, and `ADR-001` zero-dependency core builds remain untouched.
