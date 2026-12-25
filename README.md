![CodeVideoGeneration v0.8.5 Banner](docs/assets/readme_banner.png)

<p align="center">
  <img alt="Release v0.8.5" src="https://img.shields.io/badge/release-v0.8.5-38bdf8?style=flat-square">
  <img alt="Rust 0 Crates" src="https://img.shields.io/badge/Rust-0%20crates%20%C2%B7%200%20unsafe-f97316?style=flat-square">
  <img alt="Python Stdlib Core" src="https://img.shields.io/badge/Python-stdlib%20core-34d399?style=flat-square">
  <img alt="Local 2.5D Default" src="https://img.shields.io/badge/Local%202.5D-default%20%240.00-f59e0b?style=flat-square">
  <a href="wiki/Home.md"><img alt="Illustrated Wiki" src="https://img.shields.io/badge/Wiki-10%20illustrated%20pages-a78bfa?style=flat-square"></a>
  <a href="LICENSE"><img alt="Proprietary License" src="https://img.shields.io/badge/License-Proprietary-64748b?style=flat-square"></a>
</p>

# CodeVideoGeneration — Tri-Profile Video Production Studio & Pure-Code Engine

**A First-Principles Deep Research Compendium, Tri-Profile Project Studio & Video Compiler (`v0.8.5`)**  
*Prepared for Kirk LaSalle · December 2026 · Proprietary License — see [LICENSE](LICENSE)*

> **The Ultimate Goal:** *Code as the deterministic film director, continuity engine, and master compositor—supporting **Animated Slides** (`v0.6.0`), **2D Animation** with **Local 2.5D multi-plane production as default** (`v0.7.0`), and **True Video Production** (voiced local previz today; pluggable **Google Colab Pro / Remote / Cloud** photorealistic I2V & cloning in `v0.8.5`).*

> **Official Illustrated Wiki (`v0.8.5`):** Start at **[wiki/Home.md](wiki/Home.md)** for live engine animations, the 6-style 2D visual matrix, benchmark & unit-economics charts, Google Colab Pro setup, `StoryIR`/`SceneIR` specs, Project Management workflows, Trace Logging, and Security Threat Model.

---

## Live Engine Animations & Studio GUI Showcase

### Real Rendered Outputs (Generated Directly by This Repo)

| Pure-Code Rust HD Engine (`0` Crates · FFmpeg Pipe) | Local 2.5D Multi-Plane Animation (Default) |
| :---: | :---: |
| ![Pure-Code Rust HD Animation](wiki/assets/anim_pure_code_pipeline.gif) | ![Local 2.5D Parallax Animation](wiki/assets/anim_local_25d_parallax.gif) |
| *Analytical SDFs, linear HDR compositing, 180° shutter motion blur, ACES Filmic & IGN dithering.* | *Overscanned `1.28×` backdrop, breathing hero plate, foreground fireflies & RMS voice-locked cadence.* |

### CodeVideo Studio GUI (`v0.8.5` Architecture & Live Capture)

| `v0.8.5` Tri-Profile Studio, Project Hub & Trace UI | Live Studio Capture (`127.0.0.1:8765`, `GTX 1050 Ti`) |
| :---: | :---: |
| ![CodeVideo Studio v0.8.5 UI Showcase](docs/assets/gui_studio_v085_showcase.png) | ![Live CodeVideo Studio Screenshot](docs/screencapture/cvg_01.png) |
| *Profile switcher, active Project strip, 6-style grid, Colab/Cloud panel, Trace Toolbar & Render History.* | *Real local capture running the Keyframe Filmstrip, 4 GB VLM Critic, Inline Video Preview & GPU Telemetry.* |

### Profile 2 — 6 Curated 2D Image Styles (Live Engine Output)

![Profile 2 Curated 2D Image Style Matrix](wiki/assets/style_matrix_2d.png)

### Verified Throughput & Direct-Pipe Compression Benchmarks

![Verified Engine Benchmarks](wiki/assets/chart_benchmarks.png)

---

Modern video generation has bifurcated into two fundamentally distinct computational paradigms—and is rapidly converging on a third:

1. **Pure Software Code (Symbolic / Procedural Video):** Video is defined as a deterministic, version-controlled program that evaluates pixel colors $V(x, y, t)$ and audio waveforms $A(t)$ using mathematics, vector graphics, shaders, 3D scene graphs, and hardware codecs.
2. **Neural Video Models & Video Generation LLMs (Connectionist / Stochastic Video):** Video is sampled from large trained generative models—predominantly Diffusion Transformers (DiT) with flow matching, and hybrid autoregressive world models—that synthesize photorealistic pixels and synchronized audio directly from multimodal latent spaces.
3. **Neuro-Symbolic Hybrid Video (The Emerging Synthesis):** Large Language Models (LLMs) act as semantic planners and code generators writing deterministic programs (Manim, Remotion, Blender `bpy`, Three.js, SVG, or typed Scene IRs), while deterministic engines guarantee exact layout, typography, math, and temporal coherence—optionally compositing isolated neural diffusion b-roll clips.

---

## Conceptual Map of the Research & Platform

```mermaid
flowchart TD
    Root["CodeVideoGeneration (v0.8.5)"]
    Root --> Launch["start_cvg.bat\n(8-Point Preflight + Menu)"]
    Root --> Studio["Tri-Profile Studio UI\n(Slides · 2D Local 2.5D · Cinema)"]
    Root --> Proj["Project Hub & Tracing\n(lab/projects/ · _logs/)"]
    Root --> Wiki["Illustrated Wiki\n(wiki/ - 10 Pages + GIFs/Charts)"]
    Root --> Mono["6-Part Research Monograph\n(docs/01 - 06)"]
    Root --> Providers["Compute Providers\n(Local · Colab L4 · Veo · fal.ai)"]
    Root --> Compiler["Universal Artifact Compiler\n(lab/artifact_to_video.py)"]
    Root --> PyLab["Factored Python Engine\n(lab/engine/ - stdlib core)"]
    Root --> RsLab["Native Rust HD Engine\n(lab/rust_engine/ - zero crates)"]

    Launch --> Studio
    Studio --> Proj
    Studio --> Providers
    Studio --> Compiler
    Compiler --> PyLab
    Compiler --> RsLab
    PyLab --> Ver["Binary & ffprobe Verifier\n(lab/verify_avi.py · ffprobe)"]
    RsLab --> Ver
```

### The Three Paradigms at a Glance

| Dimension | Pure Software Code | Video Generation LLMs / DiT | Neuro-Symbolic Hybrid |
| :--- | :--- | :--- | :--- |
| **Core Mechanism** | Deterministic AST / math / shader execution | Learned latent denoising / token prediction | LLM writes code / Scene IR; engine renders |
| **Determinism** | Bit-exact & reproducible (`f(x,y,t)`) | Stochastic (seed/API/weight-sensitive) | High (deterministic render of LLM output) |
| **Text, Math & UI** | Sub-pixel crisp, exact glyphs & formulas | Prone to spelling, kerning & math errors | Crisp & exact (rendered symbolically) |
| **Photorealism** | Expensive (3D path tracing / assets) | Native strengths (lighting, faces, nature) | Best-of-both (code overlay + neural b-roll) |
| **Coherent Duration** | Unbounded (minutes to hours) | Typically 5–30s native shots | Unbounded (multi-minute structured scenes) |
| **Unit Economics (2026)** | **\$0.01 – \$0.05 / min** (serverless compute) | **\$1.80 – \$24.00+ / min** (raw; 2×–5× w/ retries) | **\$0.03 – \$0.50 / min** (LLM tokens + CPU/GPU render) |
| **Diff & Editability** | Line-level Git diff, instant parameter tweak | Prompt re-roll / inpainting mask | Edit generated code block directly |
| **Best Use Case** | Data viz, STEM explainers, UI, ads, tools | Cinema b-roll, avatars, open-world visuals | Scalable explainers, studios, AI video editors |

---

## Complete Documentation Index

### 1. Research Monograph (`docs/01`–`06`)

| Volume | Document | Core Focus |
| :--- | :--- | :--- |
| **Part I** | [docs/01-first-principles-of-digital-video.md](docs/01-first-principles-of-digital-video.md) | Framebuffers, stride, linear-light color science, chroma subsampling, rational timebases, A/V sync, compression (DCT/motion/GOP), codecs, and container binaries (`MP4`, `MKV`, `AVI`, `Y4M`). |
| **Part II** | [docs/02-taxonomy-of-code-video-engines.md](docs/02-taxonomy-of-code-video-engines.md) | All 6 pure-code paradigms (raw framebuffers, 2D vector/math, web/React-as-video, SDF shaders/demoscene, procedural 3D/physics, NLE graphs), language × license matrix, and 3 animation idioms. |
| **Part III** | [docs/03-code-vs-neural-llm-video-generation.md](docs/03-code-vs-neural-llm-video-generation.md) | 2026 neural models (Veo, Runway, Kling, Wan, HunyuanVideo, Sora sunset), DiT vs. AR, neuro-symbolic papers, 16-dimension matrix, and decision flowchart. |
| **Part IV** | [docs/04-software-architecture-for-code-video-engines.md](docs/04-software-architecture-for-code-video-engines.md) | Principal-engineer design of 7 core subsystems (Scene IR, spring ODEs, backends, typography, DSP audio, zero-copy `NVDEC -> wgpu/Skia -> av1_nvenc`, CI) + 3 blueprints. |
| **Part V** | [docs/05-curriculum-research-agenda-and-roadmap.md](docs/05-curriculum-research-agenda-and-roadmap.md) | 12-week progressive study-and-build curriculum, 8 open research problems, and curated primary bibliography. |
| **Part VI** | [docs/06-universal-artifact-to-video-compiler.md](docs/06-universal-artifact-to-video-compiler.md) | **The Ultimate Goal:** LLVM-style Universal Artifact-to-Video Compiler, 8-class artifact taxonomy, Canonical Scene IR spec, and live multi-artifact proof. |

### 2. Product, Architecture & Governance

| Document | Purpose |
| :--- | :--- |
| [PRD.md](PRD.md) | Product Requirements Document — vision, personas, `FR-01..12`, `NFR-01..08`, verified KPIs, milestones (`v0.1.0`–`v1.0.0`), and risk matrix. |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Implemented `v0.2.0` system architecture, RIFF/AVI binary layout, Python ↔ Rust parity contract, and 5 ADRs (`ADR-001`–`005`). |
| [CHANGELOG.md](CHANGELOG.md) | Semantic-versioned release history (`[Unreleased]`, `v0.2.0`, `v0.1.0`). |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Contribution rules, parity discipline, documentation quality standards, and verification gate checklist. |

### 3. Reference & Practical Guides

| Document | Purpose |
| :--- | :--- |
| [docs/API_REFERENCE.md](docs/API_REFERENCE.md) | Complete CLI flags and function signatures across all 8 mirrored Python & Rust modules. |
| [docs/GLOSSARY.md](docs/GLOSSARY.md) | 45+ technical definitions covering codecs, color science, SDFs, audio DSP, and neuro-symbolic AI. |
| [docs/guides/QUICKSTART.md](docs/guides/QUICKSTART.md) | Zero-to-HD video quick start (Rust master, Python reference, playback & optional FFmpeg transcode). |
| [docs/guides/SCENE_AUTHORING_GUIDE.md](docs/guides/SCENE_AUTHORING_GUIDE.md) | Authoring frame-pure SDF scenes, smooth-min CSG, damped springs, and beat-locked stereo audio. |
| [docs/guides/CLEANING_PASS_AND_QUALITY_GUIDE.md](docs/guides/CLEANING_PASS_AND_QUALITY_GUIDE.md) | Playbook for the 6-point visual/audio cleaning pass + keyframe extraction & visual QA checklist. |
| [docs/guides/BENCHMARKING_AND_VERIFICATION_GUIDE.md](docs/guides/BENCHMARKING_AND_VERIFICATION_GUIDE.md) | `verify_avi.py` internals, determinism tests, odd-width stride checks, and verified `v0.2.0` benchmarks. |
| [docs/guides/LOCAL_VLM_4GB_HARDWARE_GUIDE.md](docs/guides/LOCAL_VLM_4GB_HARDWARE_GUIDE.md) | **GTX 1050 Ti 4 GB Guide:** `Ollama` vs. `llama.cpp`, real measured benchmarks (`qwen3-vl:2b` at `49.5 tok/s`, 100% GPU), CUDA vs. Vulkan, and exact VRAM flags. |
| [docs/guides/TROUBLESHOOTING_AND_FAQ.md](docs/guides/TROUBLESHOOTING_AND_FAQ.md) | Common issues, cross-language LSB notes, and strategic FAQ on Pure Code vs. Video LLMs. |
| [lab/README.md](lab/README.md) | Lab overview, module table, cleaning pass summary, and exact run commands. |

---

## Quick Start (`v0.8.5` — One-Click Launcher, Local 2.5D & Colab Pro)

```powershell
# 0. One-click Launcher (8-point preflight checks + interactive menu [1]-[8])
.\start_cvg.bat
# Press [1] (or Enter) to open CodeVideo Studio v0.8.5 at http://127.0.0.1:8765

# Or launch Studio directly without the menu:
python lab\studio_server.py

# 1. Build the zero-crate native Rust HD renderer (supports demo, --scene-ir, --pipe-ffmpeg & WAV audio)
cargo build --release --manifest-path lab\rust_engine\Cargo.toml

# 2. UNIVERSAL ARTIFACT COMPILER: feed ANY artifacts (+ WAV audio!) -> compressed MP4 (~98% smaller!)
python lab\artifact_to_video.py `
  PRD.md `
  lab\rust_engine\src\scene.rs `
  lab\sample_artifacts\video_benchmarks.csv `
  lab\sample_artifacts\pipeline_spec.json `
  --pipe-ffmpeg --audio-mode mix `
  --output lab\output\artifacts_compiled.mp4 --check-determinism

# 3. Standalone Orbital Physics HD Demo (AVI 1.0 raw master or .mp4 via --pipe-ffmpeg)
.\lab\rust_engine\target\release\pure_code_video_rs.exe `
  --width 640 --height 360 --fps 30 --duration 4.0 --samples 4 `
  --output lab\output\pure_code_demo.mp4 --check-determinism
```

*Verified `v0.2.0` performance:* Rust renders `640×360 @ 30 fps` with `4×` motion blur **faster than real time in 3.90s (30.8 fps)** with **`0.0000 ms` A/V sync diff** and **bit-exact out-of-order determinism**.

---

## Reading Guide by Goal

- **Learn:** Start with [Part I](docs/01-first-principles-of-digital-video.md) and [Quick Start](docs/guides/QUICKSTART.md), then step through `lab/engine/`.
- **Study:** Read [Part II](docs/02-taxonomy-of-code-video-engines.md), [Part III](docs/03-code-vs-neural-llm-video-generation.md), and the [Glossary](docs/GLOSSARY.md).
- **Research:** Dive into [Part III §2](docs/03-code-vs-neural-llm-video-generation.md#2-the-third-paradigm-neuro-symbolic--code-generating-llms) and the 8 open problems in [Part V §2](docs/05-curriculum-research-agenda-and-roadmap.md#2-eight-frontier-open-research-problems).
- **Develop:** Study [ARCHITECTURE.md](ARCHITECTURE.md), [Part IV](docs/04-software-architecture-for-code-video-engines.md), [API Reference](docs/API_REFERENCE.md), and the [Scene Authoring](docs/guides/SCENE_AUTHORING_GUIDE.md) & [Cleaning Pass](docs/guides/CLEANING_PASS_AND_QUALITY_GUIDE.md) guides.
