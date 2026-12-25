# Product Requirements Document (PRD): Code Video Generation Research & Engine Platform

| Metadata | Value |
| :--- | :--- |
| **Product Name** | CodeVideoGeneration — Deep Research Compendium & Pure-Code Video Engine |
| **Current Version** | `v0.6.0` |
| **Status** | Active Development (v0.1.0–v0.6.0 Shipped) |
| **Author / Owner** | Kirk LaSalle |
| **Last Updated** | 2026-12-24 |
| **Repository Root** | `d:\Projects\CodeVideoGeneration` |

---

## 1. Executive Summary & Vision

Modern video generation spans two distinct paradigms—**pure software application code** and **large trained neural video models (DiT / autoregressive LLMs)**—with **neuro-symbolic hybrid systems** emerging as the pragmatic synthesis.

**Ultimate Vision:** Build a **Universal Artifact-to-Video Compiler**—an LLVM-style deterministic software platform where **pure code can ingest any and all artifacts** (documents, source code, CSV/JSON data, audio, images, 3D assets, binaries, or entire directories), compile them into a canonical frame-pure Scene IR, and deterministically render crisp, verified, audio-visual HD video.

## 2. Problem Statement

1. **Fragmented Educational Resources:** Developers interested in programmatic video must stitch together disparate documentation across color science, codecs, shaders, animation math, audio DSP, and media containers.
2. **Unclear Code vs. Neural Trade-offs:** Marketing claims around video LLMs obscure real production trade-offs in determinism, exact typography, unit economics (`\$0.01–\$0.05/min` serverless code vs. `\$1.80–\$24.00+/min` raw neural APIs), latency, and IP/vendor risk.
3. **Black-Box Dependencies:** Learning tutorials immediately invoke `ffmpeg`, `chromium`, or heavy frameworks, hiding how framebuffers, stride alignment, linear-light blending, A/V clock sync, and binary containers actually work.
4. **Quality Gap in Raw Code Demos:** Minimal code-generated demos often suffer from aliased lines, rectangular glow clipping, 8-bit gradient banding, strobing motion, and flat unshaded geometry.

## 3. Target Personas

| Persona | Primary Goal | Key Deliverables Used |
| :--- | :--- | :--- |
| **First-Principles Learner** | Understand how bytes become synchronized video and audio without magic wrappers. | [Part I](docs/01-first-principles-of-digital-video.md), [QUICKSTART.md](docs/guides/QUICKSTART.md), `lab/engine/` |
| **Systems & Graphics Engineer** | Build high-throughput, deterministic, zero-copy rendering pipelines. | [Part IV](docs/04-software-architecture-for-code-video-engines.md), [ARCHITECTURE.md](ARCHITECTURE.md), `lab/rust_engine/` |
| **AI / Neuro-Symbolic Researcher** | Study DiT vs. symbolic code trade-offs and advance open research frontiers. | [Part III](docs/03-code-vs-neural-llm-video-generation.md), [Part V](docs/05-curriculum-research-agenda-and-roadmap.md), [GLOSSARY.md](docs/GLOSSARY.md) |
| **Media Platform Builder** | Choose the right stack (Remotion, Revideo, Manim, Rust `wgpu`, Veo/Wan) for production cost and reliability. | [Part II](docs/02-taxonomy-of-code-video-engines.md), [Part III Decision Flowchart](docs/03-code-vs-neural-llm-video-generation.md), [PRD.md](PRD.md) |

## 4. Goals & Non-Goals

### Goals
- Deliver a publication-grade 5-part research monograph comparing Pure Code, Neural Video Models/LLMs, and Neuro-Symbolic Hybrids.
- Provide two mirrored, cleanly factored, **zero-external-dependency** engines (Python 3 stdlib reference + native Rust `std` HD engine) demonstrating broadcast-grade cleaning-pass visuals and stereo audio.
- Enforce **bit-exact frame-pure determinism** and **sub-millisecond A/V synchronization** through automated binary verification.
- Establish a clear technical roadmap from pure-CPU uncompressed AVI toward JSON Scene IR, `wgpu`/NVENC AV1, and neuro-symbolic LLM-to-code studios.

### Explicit Non-Goals (Core `lab/engine/` & `lab/rust_engine/`)
- Not a full non-linear timeline video editor (Premiere/Resolve replacement); `lab/studio/` provides a lightweight local 4-step workflow frontend only.
- Not a proprietary neural video model trainer or cloud API wrapper.
- Not dependent on third-party packages (`pip`, `crates.io`) or pre-installed system binaries (`ffmpeg`, `blender`) for the core lab.

## 5. Functional Requirements

| ID | Requirement | Target Release | Status |
| :--- | :--- | :---: | :---: |
| **FR-01** | Five-part deep research monograph covering first principles, 6-paradigm taxonomy, 16-dimension Code vs. Neural comparison, 7-subsystem engine architecture, 12-week curriculum, 8 open problems, and bibliography. | `v0.1.0` | **Shipped** |
| **FR-02** | Zero-dependency Python 3 stdlib pure-code video + audio generator writing valid RIFF/AVI 1.0 containers (`BI_RGB` + `WAVE_FORMAT_PCM` + `idx1`). | `v0.1.0` | **Shipped** |
| **FR-03** | Standalone binary container verifier (`verify_avi.py`) validating envelope, stream headers, stride padding, A/V duration sync, `idx1` byte offsets, and out-of-order determinism. | `v0.1.0` | **Shipped** |
| **FR-04** | Cleanly factored 8-module architecture (`math`, `color`, `sdf`, `framebuffer`, `postprocess`, `scene`, `audio`, `avi`) mirrored identically across Python (`lab/engine/`) and Rust (`lab/rust_engine/src/`). | `v0.2.0` | **Shipped** |
| **FR-05** | Visual Cleaning Pass: analytical sub-pixel AA grid, compact $C^1$ smooth-zero glow kernels, radial vignette, ACES Filmic tone mapping, IEC 61966-2-1 sRGB transfer, and deterministic IGN dithering. | `v0.2.0` | **Shipped** |
| **FR-06** | Scene & Lighting Polish: non-singular spring intro, elliptical orbital path guides, tapering motion trails, pseudo-3D Lambertian + Blinn-Phong + Fresnel rim shading on SDF spheres, rotating beveled emblem, and beat-tick progress pill. | `v0.2.0` | **Shipped** |
| **FR-07** | $180^\circ$ shutter-angle temporal supersampling (linear-light motion blur) configurable via CLI (`--samples` / `--motion-blur-samples`). | `v0.2.0` | **Shipped** |
| **FR-08** | Stereo 48 kHz procedural DSP synthesizer (widened Cmaj9 pad, orbital shimmer pan, beat-locked kick, cosine fade envelope, soft `tanh` mastering limiter) with rational accumulator sync. | `v0.2.0` | **Shipped** |
| **FR-09** | Multi-core CPU parallelism (`std::thread::scope` in Rust; `ProcessPoolExecutor` in Python) preserving bit-exact output regardless of worker scheduling order. | `v0.2.0` | **Shipped** |
| **FR-10** | Declarative Canonical JSON Scene Intermediate Representation (IR) with built-in zero-dependency crisp typography (`font.rs`) and multi-act layout renderer (`ir_scene.rs`). | `v0.3.0` | **Shipped** |
| **FR-11** | Direct codec encoding pipeline (streaming `--pipe-ffmpeg` for `h264_nvenc` / `hevc_nvenc` / `libx264` / `libsvtav1` MP4 & MKV with zero intermediate `.avi` bytes on disk). | `v0.6.0` | **Shipped** |
| **FR-12** | Neuro-Symbolic Studio prototype: LLM prompt → typed Scene IR → compile check → VLM collision critic loop → parallel final render. | `v1.0.0` | Planned |
| **FR-13** | Universal Artifact Ingestion Frontends (`artifacts.py` + `artifact_to_video.py`): auto-classifies and parses `document`, `code`, `data` (CSV/TSV/JSON), `audio` (WAV RMS waveform), `image` (luminance histogram + optional local VLM caption), and `binary` (universal fallback with Shannon entropy + byte histogram) into deterministic `scene_ir.json`. | `v0.3.0–v0.4.0` | **Shipped** |
| **FR-14** | Dual-Backend Local Vision LLM Client (`vision_llm.py` + `vlm_benchmark_and_critic.py`): supports both **Ollama** (`/api/chat`) and **llama.cpp** (`/v1/chat/completions`) with 4 GB VRAM safety guardrails (`num_ctx=2048`, `max_dim=640`, auto-unload `keep_alive: 0`). | `v0.4.0` | **Shipped** |
| **FR-16** | Native WAV Audio Passthrough & Sidechain-Ducked Mixing (`wav.rs`, `audio.rs` `--audio-mode {mix,passthrough,synth}`): decodes PCM 8/16/24/32-bit LE, IEEE float 32/64-bit, and `WAVE_FORMAT_EXTENSIBLE` WAVs with linear resampling and cosine fades. | `v0.6.0` | **Shipped** |

## 6. Non-Functional Requirements & Verified Metrics

| ID | Category | Target Requirement | Verified `v0.2.0` Actual |
| :--- | :--- | :--- | :--- |
| **NFR-01** | **Determinism** | Out-of-order re-render produces bit-exact identical bytes. | **PASS** — Rust `[73, 11, 73]`, Python `[41, 7, 41]` bit-exact |
| **NFR-02** | **Dependencies** | Core lab builds & runs with 0 external crates / 0 pip packages / 0 external binaries. | **PASS** — Python stdlib + Rust `std` only |
| **NFR-03** | **A/V Sync** | Cumulative audio-video duration drift $< 1.0\text{ ms}$. | **PASS** — `0.0000 ms` across both engines |
| **NFR-04** | **Throughput** | Native HD render (`640×360`, 4× blur) $\ge 24\text{ fps}$ on 4 CPU cores. | **PASS** — **30.8 fps** (3.90s for 120 frames / 480 sub-frames) |
| **NFR-05** | **Build Quality** | Release compile completes with 0 warnings and 0 errors. | **PASS** — `cargo build --release` 5.65s, 0 warnings |
| **NFR-06** | **Color Accuracy** | All compositing, glow, lighting, and blur performed in linear light before sRGB encoding. | **PASS** — `LinearFrameBuffer` + ACES Filmic + IGN dither |
| **NFR-07** | **Container Compliance** | Valid RIFF/AVI 1.0 supporting arbitrary widths (including odd widths via 4B stride padding). | **PASS** — verified `255×144` (`768B` stride), `320×180`, `640×360` |
| **NFR-08** | **Docs Integrity** | Zero broken internal markdown links; zero unescaped literal `$` prices. | **PASS** — enforced by automated integrity audit |

## 7. Release Milestones & Acceptance Criteria

- **`v0.1.0` — Research Monograph & Raw Python Lab *(Shipped 2026-12-24)*:** 5-volume monograph + monolithic stdlib Python AVI generator + binary verifier passing all checks.
- **`v0.2.0` — Cleaning Pass & Modular Factored Engines *(Shipped 2026-12-24)*:** 8-module architecture mirrored in Python & zero-crate Rust; 6-point visual/audio cleaning pass; faster-than-real-time HD render; verified keyframe visual QA.
- **`v0.3.0` — Typed Scene IR & Universal Artifact Compiler *(Shipped 2026-12-24)*:** Load scenes from JSON IR without recompiling; zero-crate JSON parser, embedded 5×7 font, and multi-act HD renderer.
- **`v0.4.0–v0.5.1` — Local VLM Client & Hardened Web Studio *(Shipped 2026-12-24)*:** Dual-backend `Ollama`/`llama.cpp` client tuned for 4 GB VRAM, local 4-step Web Studio, streaming `AviStreamWriter`, and full CSRF/XSS/LFI/SSRF/RCE hardening.
- **`v0.6.0` — Streaming FFmpeg Pipe, WAV Audio Mixing & Proprietary License *(Shipped 2026-12-25)*:** Direct `--pipe-ffmpeg` (`h264_nvenc`/`hevc_nvenc`/`libx264`/`libsvtav1`) eliminating intermediate `.avi` disk bloat, native multi-format WAV passthrough/ducked mixing (`--audio-mode`), inline MP4 Studio playback, portable FFmpeg 9.1 on `G:`, Proprietary `LICENSE`, and unstaged Git init.
- **`v0.7.0` — Fractional NTSC Rates & Richer Frontends *(Planned)*:** Support fractional NTSC frame rates (`30000/1001`) via CLI, PDF/DOCX/Git-diff/glTF adapters.
- **`v1.0.0` — GPU Zero-Copy & Neuro-Symbolic Studio *(Planned)*:** `wgpu` WGSL compositor, `cosmic-text` typography, optional `av1_nvenc` hardware encode, and LLM-to-IR pipeline with automated collision detection.

## 8. Key Risks & Mitigations

| Risk | Impact | Mitigation |
| :--- | :---: | :--- |
| Uncompressed AVI file sizes grow rapidly (`~80 MB` for 4s at `640×360`). | Medium | Documented optional FFmpeg H.264/AV1 transcode commands (`~98%` size reduction); `.gitignore` excludes `lab/output/*.avi`; `v0.3.0` adds pipe/compressed export. |
| Python CPU rendering slows at high resolutions or high blur sample counts. | Low | Provide mirrored zero-crate Rust HD engine (`~3×` faster than Python even at `4×` higher pixel count and `4×` motion-blur samples). |
| Cross-vendor floating-point divergence when moving to GPU (`wgpu`). | Medium | Maintain CPU reference backend for exact CI baselines; use `SSIM >= 0.995` / `VMAF >= 95` for cross-GPU golden tests. |
| Neural video API pricing/sunset churn (e.g., Sora API sunset in 2026). | High | Keep deterministic code engine as the master compositor; treat neural video APIs strictly as swappable asset adapters. |
