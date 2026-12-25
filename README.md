# Pure Software Code Video Generation vs. Video Generation LLMs

**A First-Principles Deep Research Compendium, Tri-Profile Project Studio & Video Compiler (`v0.8.5`)**  
*Prepared for Kirk LaSalle · December 2026 · Proprietary License — see [LICENSE](LICENSE)*

> **The Ultimate Goal:** *Code as the deterministic film director, continuity engine, and master compositor—supporting **Animated Slides** (`v0.6.0`), **2D Animation** with **Local 2.5D multi-plane production as default** (`v0.7.0`), and **True Video Production** (voiced local previz today; pluggable Colab/Remote/Cloud photorealistic I2V & cloning in Phase 3+).*

> **Official Illustrated Wiki (`v0.8.5`):** Start at **[wiki/Home.md](wiki/Home.md)** for live engine animations, the 6-style 2D visual matrix, benchmark & unit-economics charts, Google Colab Pro setup, `StoryIR`/`SceneIR` specs, Project Management workflows, Trace Logging, and Security Threat Model.

Modern video generation has bifurcated into two fundamentally distinct computational paradigms—and is rapidly converging on a third:

1. **Pure Software Code (Symbolic / Procedural Video):** Video is defined as a deterministic, version-controlled program that evaluates pixel colors $V(x, y, t)$ and audio waveforms $A(t)$ using mathematics, vector graphics, shaders, 3D scene graphs, and hardware codecs.
2. **Neural Video Models & Video Generation LLMs (Connectionist / Stochastic Video):** Video is sampled from large trained generative models—predominantly Diffusion Transformers (DiT) with flow matching, and hybrid autoregressive world models—that synthesize photorealistic pixels and synchronized audio directly from multimodal latent spaces.
3. **Neuro-Symbolic Hybrid Video (The Emerging Synthesis):** Large Language Models (LLMs) act as semantic planners and code generators writing deterministic programs (Manim, Remotion, Blender `bpy`, Three.js, SVG, or typed Scene IRs), while deterministic engines guarantee exact layout, typography, math, and temporal coherence—optionally compositing isolated neural diffusion b-roll clips.

---

## Conceptual Map of the Research & Platform

```mermaid
flowchart TD
    Root["CodeVideoGeneration (v0.6.0)"]
    Root --> Studio["Local Web Studio UI\n(lab/studio/ - Dark/Light + S/M/L)"]
    Root --> Mono["6-Part Research Monograph\n(docs/01 - 06)"]
    Root --> Compiler["Universal Artifact Compiler\n(lab/artifact_to_video.py)"]
    Root --> EngDocs["Product, Arch & Reference\n(PRD, ARCHITECTURE, API, GLOSSARY)"]
    Root --> Guides["6 Practical Guides\n(docs/guides/)"]
    Root --> PyLab["Factored Python Engine\n(lab/engine/ - stdlib only)"]
    Root --> RsLab["Native Rust HD Engine\n(lab/rust_engine/ - zero crates)"]

    Mono --> Compiler
    Compiler --> PyLab
    Compiler --> RsLab
    EngDocs --> RsLab
    PyLab --> Ver["Binary & Determinism Verifier\n(lab/verify_avi.py)"]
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

## Quick Start (`v0.6.0` — Streaming MP4/MKV/AVI & WAV Audio Mixing)

```powershell
# 0. Launch the Local Web Studio (Clean 4-step UI, Dark/Light toggle, S/M/L sizing, Drag-and-Drop, inline MP4 player)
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
