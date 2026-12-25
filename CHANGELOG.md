# Changelog

All notable changes to **CodeVideoGeneration** are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [Unreleased]

### Planned
- PDF/DOCX/Git-diff/glTF frontend adapters targeting the Canonical Scene IR.
- CLI flags for rational fractional frame rates (e.g., `29.97 fps = 30000/1001`, `23.976 fps = 24000/1001`).
- Optional `.y4m` / FFmpeg pipe export for compressed `MP4` (`H.264`, `AV1 +faststart`).
- Prototype `wgpu` WGSL GPU compute compositor backend with `cosmic-text` vector typography.
- Optional LLM Director pass for narration/pacing while preserving ground-truth IR data integrity.

---

## [0.9.0] - 2026-12-25

### Added
- **Smart Folder Drag-and-Drop & Intelligent Asset Library (`lab/engine/folder_classifier.py`):**
  - Drag and drop any project folder from Explorer (recursive `webkitGetAsEntry()`), pick via `<input webkitdirectory>`, or import an allowlisted local folder path directly inside the Project Hub.
  - Classifies files into semantic roles (`screenplay`, `character_notes`, `protagonist_image`, `scene_image`, `voice_sample`, `music_score`, `sfx_audio`, `data_artifact`, `code_artifact`, `other_asset`) with confidence scores, informing profile, cast, script, dialogue, style, score, voice sample, tags & slide queue automatically.
  - Added `POST /api/projects/import-local-folder`, `POST /api/projects/<id>/ingest-batch`, `POST /api/projects/<id>/assign-asset`, **6 clean generic templates**, and 1-click role reassignment (`Set Hero`, `Set Score`, `Set Voice`, `Load Script`) in the `Project & History` inspector.
- **Draggable 12px Center Splitter & Zero-Clip Responsive UI (`lab/studio/styles.css`, `app.js`):**
  - Full-viewport flex layout (`100vh`), grab-friendly 12px `.resizer` with visible grip pill, pointer + mouse fallback, `body.is-resizing` lock, and `min-width: 0` / `flex-wrap: wrap` across all bars, chips, cards, and buttons so zero elements clip at any window width or scale.

### Changed
- Replaced all test demo names/references with 100% original generic fixtures (*Lantern Valley Crossing*, *Botanical Fable*, *Coastal Crossing*, *Wild Horizon Mini-Doc*) and regenerated clean generic GUI/animation assets.

---

## [0.8.5] - 2026-12-25

### Added
- **Unified Compute Provider Layer (`lab/engine/providers/`):**
  - Pure stdlib `SynthesisProvider` interface, SSRF-safe redirect-blocked HTTP client (`validate_provider_url` blocking metadata IPs, `file://`, credentials & remote `http://`), and `ProviderSettingsStore` (`_secrets/providers.json` + env-var fallback, masked `****xxxx` status).
  - Implemented `HttpWorkerProvider` (`colab` & `remote`), `GoogleVeoProvider` (`cloud_google`: Gemini Image / Veo / Gemini TTS), `FalProvider` (`cloud_fal`: Flux Kontext / Wan I2V / LatentSync), and `build_provider()` registry.
- **Turnkey Google Colab Pro GPU Worker (`lab/colab/`):**
  - Added `cvg_worker_server.py` (Bearer-token FastAPI server with lazy VRAM cleanup across `/v1/health`, `/v1/tts`, `/v1/image`, `/v1/video`, `/v1/lipsync`) and valid nbformat 4 notebook `cvg_gpu_worker.ipynb` (L4/A100 GPU + Cloudflare HTTPS quick tunnel).
- **Pipeline & Studio Integration:** Added `GET /api/providers/status`, `POST /api/providers/config`, `POST /api/providers/test`, Step 2 dynamic **Backend Connection Panel** (`Save Connection` + `Test Connection`), and remote clip normalization/concat/audio mastering in `cinema_assembler.py` with automatic Local 2.5D fallback (keeping `local` as default!).

---

## [0.8.0] - 2026-12-25

### Added
- **Durable Project Management (`lab/engine/projects.py`):**
  - Stores projects under `lab/projects/<id>/` (gitignored, on `D:`) with atomic `project.json` (`cvg.project/v1`) and promoted durable `assets/` copies (surviving OS temp cleanup/reboots).
  - Supports 6 starter templates (`animated_adventure_2d`, `watercolor_fable_2d`, `cinema_short`, `documentary_nature`, `slides_showcase`, `blank`), pinning, search, profile/status filters, archiving, duplication (with path remapping), portable `.cvg.zip` export, tags, director notes, and per-project render history (capped at 25).
- **Project Management REST API (`lab/studio_server.py`):** Added `GET /api/projects`, `GET /api/projects/<id>`, `GET /api/projects/<id>/asset/<file>`, `GET /api/projects/<id>/export`, `POST /api/projects`, `/save`, `/duplicate`, and `/delete` with full CSRF + path-allowlist hardening and automatic render-history recording on completion.
- **Studio Project Hub UI/UX (`lab/studio/`):** Added active-project top strip with dirty indicator + `Save (Ctrl+S)`, debounced auto-save (`2.5s`), accessible slide-over Project Hub Drawer (cards grid, quick create, search/filter, inline 2-click delete confirm), and a `Project & History` right-inspector tab with one-click `Open in Review`.

---

## [0.7.1] - 2026-12-25

### Fixed
- **Cross-Drive `[WinError 17]` Move Failure (`lab/engine/cinema_assembler.py`, `lab/engine/voice_engine.py`):** Created temp working dirs inside `output_path.parent` (same drive as output) and added `_atomic_move_file` with `EXDEV`/`WinError 17` staged copy-and-replace fallback.

### Added
- **Structured Trace Logging (`lab/engine/tracing.py`):** Rotating `cvg_trace.jsonl`, human-readable `cvg_trace.log`, per-job `jobs/<id>.jsonl`, secret redaction, full tracebacks, `errno`/`winerror` capture, span timings, `GET /api/logs/recent`, `GET /api/logs/download`, Studio Step 3 trace toolbar, and `start_cvg.bat` menu `[8]`.

---

## [0.7.0] - 2026-12-25

### Added
- **Tri-Profile CodeVideo Studio (`v0.7.0`):**
  - Added top-level 3-profile switcher (`Animated Slides` | `2D Animation` | `True Video Production`) while keeping 100% backwards compatibility with Profile 1 (`v0.6.0`).
  - Made **Local PC (`2.5D Animation & Local Voice`)** the explicit **default** compute backend across Profiles 2 & 3, with selectable slots for Google Colab Pro, Remote GPU Worker, Google Veo / Gemini API, and fal.ai (Phase 3+).
- **Canonical `StoryIR` & Screenplay Compiler (`lab/engine/story_ir.py`):**
  - Defined `cvg.story_ir/v1` schema with 6 curated 2D image styles (`don_bluth_cel` default, `ghibli_watercolor`, `cinema_anime`, `graphic_novel`, `storybook_gouache`, `editorial_vector`), 4 animation styles (`parallax_25d` default, `on_twos_cel` 12 fps stepped, `dialogue_cutout`, `generative_2d_i2v`), 4 cinema looks, dual-route lip-sync routing (`human_driver` vs. `joint_audio_video`), 6 voice presets, screenplay/story parser, and 1-click *Lantern Valley Crossing* demo story.
- **Audio-First Local Voice Engine (`lab/engine/voice_engine.py`):**
  - Zero-pip-dependency local voice synthesis via built-in Windows `System.Speech.Synthesis.SpeechSynthesizer` (env-var parameterized static PowerShell command — zero command injection) polished through FFmpeg to 48 kHz stereo PCM WAV, plus pure-Python cadence fallback and per-frame RMS speech envelope extraction.
- **Local 2.5D Multi-Plane Animation Production Engine (`lab/engine/cinema_assembler.py`):**
  - Synthesizes 3-plane parallax shots (1.28× atmospheric environment backdrop, feathered RGBA/matte protagonist hero plate with breathing & voice-synced illumination pulse, foreground parallax particles/rain/fireflies), optional 12 fps `On-Twos` cel cadence, cinema letterbox, timed dialogue subtitles, direct RGB24 streaming into FFmpeg, multi-track sidechain-ducked score/synth mastering, `ffprobe` verification, and per-shot PNG keyframes.
- **Hardened Story REST API & Tests:** Added `GET /api/story/catalog`, `GET /api/story/ir/download`, `POST /api/story/compile`, `POST /api/story/render`, and `POST /api/story/read-script` with full CSRF + path-allowlist enforcement and expanded `lab/test_studio_api.py`.

---

## [0.6.0] - 2026-12-25

### Added
- **Proprietary License (`LICENSE`):** Added `CodeVideoGeneration — Proprietary Software License` (`Copyright (c) 2026 Kirk LaSalle. All rights reserved.`).
- **Direct Streaming FFmpeg Pipe (`--pipe-ffmpeg`, `FR-11`):**
  - Generalized Rust `AviStreamWriter<W: Write>` to stream directly to `ffmpeg -f avi -i pipe:0` (`lab/rust_engine/src/ffmpeg.rs`) with streaming >4 GiB overflow headers, background stderr drain thread, even-dimension padding, and zero intermediate `.avi` bytes on disk.
  - Added `lab/engine/ffmpeg_pipe.py` with `find_media_tool()` (PATH + `G:\Program Files\FFmpeg\bin` fallback), `probe_ffmpeg_capabilities()`, `stream_avi_to_ffmpeg()`, `verify_compressed_media()` (`ffprobe`), and `extract_keyframes_ffmpeg()`.
  - Auto-enables `--pipe-ffmpeg` when `--output` ends in `.mp4`, `.mkv`, `.mov`, or `.webm` across Rust CLI, `lab/artifact_to_video.py`, and `lab/pure_code_video.py`; probes `h264_nvenc` (falls back cleanly to `libx264`) and `libsvtav1` (falls back cleanly to `libaom-av1` on FFmpeg Essentials builds). *(Measured on GTX 1050 Ti driver `582.78`: FFmpeg `9.1` requires NVENC API `13.1` / driver `610.00+`, so `auto` selects `libx264`.)*
- **Native WAV Audio Passthrough & Sidechain-Ducked Mixing (`FR-16`):**
  - Added zero-crate `lab/rust_engine/src/wav.rs` supporting PCM 8/16/24/32-bit LE, IEEE float 32/64-bit LE, and `WAVE_FORMAT_EXTENSIBLE`, with linear resampling interpolation and 40 ms cosine boundary fades.
  - Upgraded `lab/rust_engine/src/audio.rs` (`render_ir_audio_chunk`, `AudioMode::{Mix, Passthrough, Synth}`) with smooth 80 ms sidechain ducking (`mix`), unity-gain WAV playback (`passthrough`), and IR schema `v0.6.0` (`audio_mode`, `source_path`).
- **Web Studio `v0.6.0` Upgrades:**
  - Added `Output Format & Codec` (`mp4_h264`, `mp4_hevc`, `mkv_av1`, `avi_raw`), `WAV Audio Handling` (`mix`, `passthrough`, `synth`), inline `<video>` MP4 preview (`GET /media/<filename>`, CSP `media-src 'self'`), and `edited_ir` `source_path` allowlist validation (`SEC-02`).
  - Allowed opening `.mp4`/`.mkv`/`.avi` directly inside `output_dir` while keeping `.bat`/`.exe`/uploads strictly blocked (`403`).
- **Expanded Verification:** 16/16 Rust unit tests (added `wav`, `audio`, and pipe-overflow `avi` tests) and expanded `lab/test_studio_api.py` covering WAV passthrough, direct MP4 streaming, `/media/`, and `edited_ir` `source_path` traversal rejection.

---

## [0.5.1] - 2026-12-24

### Security
- **Closed Studio RCE chain (`SEC-01`):** Moved default `UPLOAD_DIR` outside `OUTPUT_DIR` (into system temp dir) and restricted `POST /api/system/open` (`target="file"`) strictly to `.avi` files residing directly inside `OUTPUT_DIR`.
- **Closed LFI, SSRF, XSS & CSRF gaps (`SEC-02`–`SEC-05`):**
  - Enforced per-session `X-CSRF-Token` (injected via `<meta name="cvg-csrf">`), `Host` (anti-DNS-rebinding), `Origin`, `Content-Type: application/json`, and bounded body sizes (`2 MiB` JSON / `100 MiB` upload) in `lab/studio_server.py`.
  - Confined `/api/artifacts/from-paths`, `/api/compile-ir`, and `/api/render` paths to explicit allowlisted roots (`UPLOAD_DIR`, `REPO_ROOT`, optional `--allow-dir`).
  - Added `validate_vlm_url` (loopback-only `http`/`https`, no credentials), disabled HTTP redirects, and capped response size in `lab/engine/vision_llm.py`.
  - Replaced all dynamic `.innerHTML` writes in `lab/studio/app.js` with safe DOM creation (`.textContent` / `replaceChildren()`), validated keyframe URLs, and added `Content-Security-Policy`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, and `Referrer-Policy: no-referrer`.
- **Updated `.gitignore` (`SEC-06`):** Excluded `lab/output/` wholesale so `scene_ir*.json` and Studio temp directories are never accidentally committed.

### Fixed
- **Streaming & overflow-safe AVI 1.0 muxing (`CORR-01`, `PERF-01`):** Added `AviStreamWriter` in Rust (`O(threads)` RAM streaming batches) with checked `u64`/`u32` bounds rejecting >4 GiB outputs cleanly (warning >2 GiB); converted Python `avi_muxer.py` to streaming writes and `verify_avi.py` / keyframe extraction to read-only `mmap` (+ Pillow C-speed raw BGR decode).
- **Rust CLI & custom JSON parser hardening (`CORR-02`):** Clean error exits for missing/invalid CLI flags and non-positive values; added `MAX_DEPTH=64`, strict RFC 8259 numbers rejecting non-finite floats, UTF-16 surrogate pair decoding, unescaped control byte rejection, `O(1)` UTF-8 decoding, and char-safe `seed_hash` slicing.
- **Artifact compiler & VLM determinism (`CORR-03`, `CORR-04`, `CORR-05`):** Switched binary fallback histogram to uniform 16 bins (with C-speed `raw.count(b)`); stripped live `tok/s` from rendered image subtitles; defaulted `VlmConfig.temperature=0.0` with `seed=42`; removed raw `thinking`/`reasoning_content` fallback; added `<think>` stripping & MIME sniffing to `_call_llamacpp`; fixed `auto`-mode Ollama VRAM unload; added signed zero-baseline negative data bars, negative integer formatting, cross-act motion-blur clamping, analytical kick phase integration, interpolated sRGB LUT, length-prefixed `seed_hash`, multi-bit WAV RMS decoding, and `edited_ir["act_duration_s"]` preservation.
- **Reliability & cross-platform parity (`ARCH-01`, `ARCH-02`):** Serialized Studio renders with atomic temp-file replacement, subprocess timeouts, bounded `JobStore` eviction, cross-platform binary suffix detection, `daemon_threads = True`, `#[cfg(test)]` Rust unit tests, and isolated temp-dir Studio functional + security regression tests.
- **Documentation sync (`DOC-01`, `DOC-02`):** Aligned `README.md`, `PRD.md`, `ARCHITECTURE.md`, `API_REFERENCE.md`, `lab/README.md`, `QUICKSTART.md`, `06-universal-artifact-to-video-compiler.md`, `LOCAL_VLM_4GB_HARDWARE_GUIDE.md`, `Cargo.toml`, and framebuffer docstrings to `v0.5.1`.

---

## [0.5.0] - 2026-12-24

### Added
- **Local Web Studio (`lab/studio_server.py` + `lab/studio/`):**
  - Zero-dependency Python 3 `ThreadingHTTPServer` (default host `127.0.0.1:8765`) with raw binary file uploads (`X-Filename` header, Python 3.15 compatible without removed `cgi`).
  - Clean, modern, WCAG 2.1 AA, responsive 4-step workflow UI (`1. Feed Artifacts -> 2. Direct & VLM -> 3. Compile & Render -> 4. Review & Export`) with draggable & keyboard-accessible split-pane resizer (`role="separator"`).
  - **Dark / Light Theme Toggle** (`prefers-color-scheme` aware, persisted in `localStorage`) and **UI Scale Toggle (`S / M / L`)**.
  - Live GPU/VRAM telemetry pill, `Ollama` + `llama.cpp` server health badges, resolution presets (`360p Fast`, `480p`, `720p HD`, `9:16 Vertical`), collapsible Scene IR JSON editor, live 4-stage render tracker, extracted act keyframe filmstrip, one-click local VLM Visual Critic, and copyable FFmpeg H.264/AV1 commands.
  - End-to-end automated API test suite (`lab/test_studio_api.py`): 9/9 checks passing including async Rust HD render (`321.7 fps` at `320×180`, `0.0000 ms` A/V sync, PNG keyframe serving, traversal block).

---

## [0.4.0] - 2026-12-24

### Added
- **Dual-Backend Local Vision LLM Integration (`Ollama` + `llama.cpp`):**
  - `lab/engine/vision_llm.py`: zero-dependency client supporting `Ollama` (`POST /api/chat`), `llama-server` (`POST /v1/chat/completions`), and `auto` probing with automatic `max_dim=640` image downscaling, explicit `num_ctx=2048` VRAM cap, `<think>...</think>` stripping, and `keep_alive: 0` VRAM cleanup.
  - `lab/vlm_benchmark_and_critic.py`: real hardware benchmark & visual critic CLI sampling `nvidia-smi` VRAM and `ollama ps` GPU/CPU offload splits, plus `--self-test-protocol` mock HTTP verification for **both** backends.
  - New `image` artifact adapter in `lab/engine/artifacts.py` (luminance spectrum + optional VLM semantic caption) and `--vlm-backend` / `--vlm-url` / `--vlm-model` / `--vlm-num-ctx` / `--vlm-max-dim` CLI flags in `lab/artifact_to_video.py`.
  - Dedicated `"image"` act header label in `lab/rust_engine/src/ir_scene.rs`.
- **Hardware Guide & Live GTX 1050 Ti 4 GB Benchmarks:**
  - Added [docs/guides/LOCAL_VLM_4GB_HARDWARE_GUIDE.md](docs/guides/LOCAL_VLM_4GB_HARDWARE_GUIDE.md) documenting real measured results: **`qwen3-vl:2b`** (`100% GPU`, `3357 MiB` peak, **`99.9 tok/s` prompt**, **`49.5 tok/s` decode**) vs. `moondream:latest` (`100% GPU`, `11.7 tok/s`) vs. `qwen3-vl:4b` (`44% CPU / 56% GPU` DDR3 spill, `12.4 tok/s`).

---

## [0.3.0] - 2026-12-24

### Added
- **Universal Artifact-to-Video Compiler Architecture:**
  - New Monograph Volume: [docs/06-universal-artifact-to-video-compiler.md](docs/06-universal-artifact-to-video-compiler.md) defining the LLVM-style compiler thesis, 8-class universal artifact taxonomy, and Canonical Scene IR specification.
  - Added `ADR-006` in [ARCHITECTURE.md](ARCHITECTURE.md) and `FR-13` in [PRD.md](PRD.md).
- **Zero-Dependency Multi-Artifact Compiler Frontend (Python stdlib):**
  - `lab/engine/artifacts.py`: auto-classifies and parses any file or directory into `document`, `code`, `data` (CSV/TSV/JSON), `audio` (WAV RMS waveform), or universal `binary` fallback (magic bytes, Shannon entropy, byte-distribution histogram), outputting deterministic `scene_ir.json` with SHA-256 `seed_hash`.
  - `lab/artifact_to_video.py`: end-to-end CLI compiling arbitrary artifacts into `scene_ir.json` and invoking the native Rust HD backend.
  - Sample structured artifacts in `lab/sample_artifacts/` (`video_benchmarks.csv`, `pipeline_spec.json`).
- **Zero-Crate Native Rust HD Scene IR Backend (`lab/rust_engine/src/`):**
  - `json_ir.rs`: recursive-descent zero-crate JSON parser + typed `SceneIr` / `ActIr` / `MetricItem` / `BarItem` deserializers.
  - `font.rs`: crisp zero-dependency 5×7 bitmap glyph engine with pixel-width measurement and `truncate_to_width` overflow prevention.
  - `ir_scene.rs`: frame-pure multi-act HD renderer featuring act header badges, overview orbital motif, document outline cards, code excerpt + line-length spectrum, spring-eased data bar charts with `RECORDS`/`MEAN`/`MAX` pills, audio/binary spectrum visualizers, smooth act transitions, and act-segmented timeline HUD.
  - Updated `main.rs` with `--scene-ir <path>` mode while preserving v0.2.0 standalone demo mode unchanged.

---

## [0.2.0] - 2026-12-24

### Added
- **Zero-Crate Native Rust HD Engine (`lab/rust_engine/`):**
  - 8 modular source files (`math.rs`, `color.rs`, `sdf.rs`, `framebuffer.rs`, `postprocess.rs`, `scene.rs`, `audio.rs`, `avi.rs`) + `main.rs` parallel CLI using `std::thread::scope`.
  - Release build profile with `opt-level = 3`, `lto = true`, `codegen-units = 1` (compiles in 5.65s, 0 warnings, 0 external crates).
  - `--check-determinism` flag validating bit-exact out-of-order re-rendering (`[73, 11, 73]`).
  - Verified faster-than-real-time render: `640×360 @ 30 fps, 4.00s, 4× motion blur, stereo 48 kHz` in **3.90s (30.8 fps)** → `79.84 MB`, `0.0000 ms` A/V sync diff.
- **Modular Python Engine (`lab/engine/`):**
  - Factored monolithic script into 8 stdlib-only modules (`math_easing.py`, `color.py`, `sdf.py`, `framebuffer.py`, `postprocess.py`, `scene.py`, `audio.py`, `avi_muxer.py`) + `__init__.py`.
  - Added `--workers` (`ProcessPoolExecutor`) and `--motion-blur-samples` and `--channels` flags to `lab/pure_code_video.py`.
- **Visual & Audio Cleaning Pass (Applied Identically in Python & Rust):**
  - Analytical sub-pixel antialiased coordinate grid (`smoothstep`, `aa = 0.75 px`) with radial spotlight mask.
  - Compact $C^1$ smooth-zero glow kernel (`exp(-d/sigma) * (1 - (d/R)^2)^2`) eliminating rectangular halo cutoffs.
  - Linear HDR post-processing stage: radial vignette → **ACES Filmic tone mapping** (Narkowicz fit) → IEC 61966-2-1 sRGB transfer → deterministic **Interleaved Gradient Noise (IGN) dithering**.
  - Pseudo-3D Lambertian + Blinn-Phong specular + Fresnel rim shading on SDF spheres, elliptical orbital path guides, tapering angular motion trails, smoothly rotating beveled center emblem with inner stroke, and bottom progress pill with 120 BPM beat ticks and glowing playhead dot.
  - $180^\circ$ shutter-angle temporal supersampling (linear-light motion blur).
  - Stereo 48 kHz procedural DSP audio (stereo-widened Cmaj9 pad with 2nd harmonic, orbital shimmer pan, tight sub-bass kick, cosine fade-in/out, soft `tanh` mastering limiter).
- **Complete Documentation Suite:**
  - Added [PRD.md](PRD.md), [ARCHITECTURE.md](ARCHITECTURE.md), [CHANGELOG.md](CHANGELOG.md), [CONTRIBUTING.md](CONTRIBUTING.md), `.gitignore`.
  - Added [docs/API_REFERENCE.md](docs/API_REFERENCE.md) and [docs/GLOSSARY.md](docs/GLOSSARY.md).
  - Added 5 practical guides under `docs/guides/`: Quickstart, Scene Authoring, Cleaning Pass & Quality, Benchmarking & Verification, Troubleshooting & FAQ.

### Changed
- `lab/pure_code_video.py` refactored into a thin CLI wrapper re-exporting public APIs from `lab/engine/`.
- `lab/verify_avi.py` upgraded to support both mono (`1`) and stereo (`2`) 16-bit PCM streams, plus `--no-python-recheck` (for Rust AVIs) and `--samples` flags.
- `lab/README.md` updated to document the factored module architecture, cleaning pass upgrades, and verified v0.2.0 benchmarks.

### Fixed
- Eliminated grid-line aliasing/shimmering during sub-pixel drift.
- Eliminated square rectangular bounding-box glow cutoff seams.
- Eliminated additive highlight clipping and dark-gradient 8-bit contour banding.
- Eliminated frame-0 zero-radius geometric singularity.
- Elevated orbital center (`0.46 * H`) with clean clearance above bottom progress HUD.

---

## [0.1.0] - 2026-12-24

### Added
- **5-Volume Deep Research Monograph (`docs/01`–`05` + `README.md`):**
  - Part I: First Principles of Digital & Programmatic Video.
  - Part II: Taxonomy of Pure-Code Video Generation Engines (6 paradigms + language/license matrix + 3 animation idioms).
  - Part III: Deep Comparative Analysis — Pure Software Code vs. Video Generation LLMs (2026 DiT/AR landscape, neuro-symbolic papers, 16-dimension matrix, decision flowchart).
  - Part IV: Software Architecture for Code Video Engines (7 subsystems + 3 Mermaid blueprints).
  - Part V: 12-Week Study Curriculum, 8 Open Research Problems & Curated Bibliography.
- **Zero-Dependency Python 3 Video Lab:**
  - Monolithic `lab/pure_code_video.py` (`256×144 @ 24 fps, 3.00s`, mono 48 kHz PCM, RIFF/AVI 1.0 muxer with `idx1`).
  - Standalone `lab/verify_avi.py` binary container & determinism verifier.
  - Verified output: 6.78s (10.6 fps), `7.87 MB`, `0.0000 ms` A/V sync diff, odd-width stride padding (`255×144 -> 768B`) passing all checks.

### Fixed
- Corrected `AVISTREAMHEADER` (`strh`) `struct` format string from `<4s4sIHHIII4IIII4h` to `<4s4sIHH8I4h` (exact 56-byte layout) in both generator and verifier.
