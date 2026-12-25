![CodeVideoGeneration v0.8.5 Official Wiki](assets/hero_banner.png)

> **Welcome to the Official CodeVideoGeneration Wiki (`v0.8.5`).**  
> CodeVideoGeneration (CVG) is a **neuro-symbolic, tri-profile video production studio and deterministic pure-code rendering platform** designed to compile artifacts, stories, protagonist reference images, and dialogue into synchronized HD video—starting **100% locally for free** and scaling seamlessly to **Google Colab Pro (`L4`/`A100`)**, **self-hosted GPU workers**, and **frontier Cloud APIs**.

---

## Live Engine Animations

Every animation below was rendered **directly by this repository's engines**—not stock footage or external mockups:

| Pure-Code Rust HD Engine (`v0.6.0` Pipe) | Local 2.5D Multi-Plane Animation (`v0.7.0` Default) |
| :---: | :---: |
| ![Pure-Code Rust HD Engine Live Animation](assets/anim_pure_code_pipeline.gif) | ![Local 2.5D 3-Plane Parallax Animation](assets/anim_local_25d_parallax.gif) |
| *Zero-crate Rust SDFs, linear HDR compositing, 180° shutter motion blur, ACES Filmic tone mapping, and IGN dithering streamed directly to FFmpeg.* | *Overscanned `1.28×` atmospheric backdrop + breathing hero plate + foreground parallax fireflies + RMS voice-locked cadence & timed subtitles.* |

---

## Complete Wiki Directory

| Chapter | Title | What You'll Master | Audience |
| :---: | :--- | :--- | :--- |
| **[01](01-Getting-Started-and-Launcher.md)** | **Getting Started & Launcher** | Prerequisites, hardware tiers, `start_cvg.bat` 8-point preflight, first 3 films walkthrough, and troubleshooting. | Everyone |
| **[02](02-Tri-Profile-Studio-Guide.md)** | **Tri-Profile Studio Guide** | Deep walkthrough of **Animated Slides**, **2D Animation (6-style matrix + 4 motion modes)**, and **True Video Production**, plus dual-route lip-sync. | Creators & Directors |
| **[03](03-System-Architecture-and-Engines.md)** | **System Architecture & Engines** | Mirrored Python/Rust zero-dep cores, RIFF/AVI rational clocks, streaming FFmpeg pipe, `wav.rs` sidechain ducking, and 3-plane 2.5D math. | Engineers |
| **[04](04-StoryIR-and-SceneIR-Specification.md)** | **StoryIR & SceneIR Specification** | Full JSON schemas (`cvg.story_ir/v1` & `cvg.scene_ir`), screenplay parser grammar, camera formulas, and SHA-256 `seed_hash` determinism. | Builders & Integrators |
| **[05](05-Project-Management-and-Workflows.md)** | **Project Management & Workflows** | Durable `lab/projects/<id>/` storage, temp-to-asset promotion, 4 templates, debounced auto-save, render history replay, and `.cvg.zip` backups. | Producers |
| **[06](06-Compute-Backends-and-Colab-Pro.md)** | **Compute Backends & Colab Pro** | Unit economics, GPU VRAM tier map, turnkey `cvg_gpu_worker.ipynb` (`L4`/`A100`), Remote worker wire protocol, Google Veo, and fal.ai adapters. | Power Users & ML |
| **[07](07-Observability-Tracing-and-Security.md)** | **Observability, Tracing & Security** | Structured rotating `TraceLogger` (`jsonl`/human/per-job), span durations, tracebacks, CSRF/CSP/LFI/RCE/SSRF threat model & mitigations. | Security & SRE |
| **[08](08-API-CLI-and-Benchmarks-Reference.md)** | **API, CLI & Benchmarks Reference** | Verified FPS & compression charts, complete REST API matrix, all CLI flags, release history (`v0.1.0`–`v0.8.5`), and `v1.0.0` roadmap. | Developers |

---

## High-Level Platform Architecture

```mermaid
flowchart TD
    User["Creator / Engineer\n(Browser UI or CLI)"] --> Launcher["start_cvg.bat\n(8-Point Preflight + Menu)"]
    Launcher --> Studio["CodeVideo Studio v0.8.5\n(lab/studio_server.py + ES Module UI)"]

    Studio --> Hub["Project Manager\n(lab/projects/<id>/ + assets/)"]
    Studio --> Trace["TraceLogger\n(_logs/cvg_trace.jsonl + jobs/)"]
    Studio --> Sec["Security Boundary\n(CSRF · CSP · Allowlist · SSRF)"]

    Studio --> P1["Profile 1: Animated Slides\n(artifacts.py -> Scene IR -> Rust HD)"]
    Studio --> P2["Profile 2: 2D Animation\n(story_ir.py -> Local 2.5D Default)"]
    Studio --> P3["Profile 3: True Video Production\n(Voiced Previz -> Photorealistic I2V)"]

    P1 --> Rust["Native Rust Engine\n(0 crates · Linear HDR · wav.rs)"]
    P2 --> Local25D["Local 2.5D Assembler\n(voice_engine.py + 3-Plane PIL)"]
    P3 --> Router{"Compute Backend"}

    Router -- "local (Default)" --> Local25D
    Router -- "colab / remote" --> Worker["Colab Pro / Remote GPU\n(cvg_worker_server.py)"]
    Router -- "cloud_google" --> Veo["Google Gemini / Veo API"]
    Router -- "cloud_fal" --> Fal["fal.ai Serverless Queue"]

    Rust --> FF["Direct FFmpeg Pipe / Master Mux\n(H.264 · HEVC · AV1 · AAC/Opus)"]
    Local25D --> FF
    Worker --> FF
    Veo --> FF
    Fal --> FF

    FF --> QA["Verification & QA\n(verify_avi.py · ffprobe · 4 GB VLM Critic)"]
```

---

## 30-Second Quick Start

```powershell
# Double-click start_cvg.bat in the repo root, or run:
start_cvg.bat
# Press [1] (or Enter) to launch CodeVideo Studio v0.8.5 at http://127.0.0.1:8765
```

Or run headless preflight checks without starting the interactive menu:

```powershell
start_cvg.bat --preflight
```

---

## The Eleven Architectural Principles (`ADR-001` – `ADR-011`)

| ADR | Principle | Why It Matters |
| :---: | :--- | :--- |
| **ADR-001** | **Zero External Core Dependencies** | `lab/engine/` uses Python 3 stdlib (+ optional `PIL`/`ffmpeg`); `lab/rust_engine/` uses Rust `std` only (`0` crates, `0` `unsafe`). |
| **ADR-002** | **Spec-Compliant RIFF/AVI 1.0 Learning Container** | Readable binary muxer (`hdrl` + `movi` + `idx1`) with arbitrary odd-width stride padding. |
| **ADR-003** | **Frame-Pure Analytical Evaluation** | Closed-form `f(frame)` math enables `O(1)` seeking, lock-free parallelism, and bit-exact determinism. |
| **ADR-004** | **Linear HDR + ACES Filmic + IGN Dithering** | Eliminates highlight clipping and 8-bit dark-gradient banding. |
| **ADR-005** | **Mirrored Python + Rust Engines** | Readable Python prototype + native Rust HD throughput (~50× higher sub-pixel throughput on 4 cores). |
| **ADR-006** | **LLVM-Style Canonical Scene IR** | Decouples artifact parsers from pixel rasterizers (`document`, `code`, `data`, `audio`, `image`, `binary`). |
| **ADR-007** | **Hardened Local Web Studio & 4 GB VLM Critic** | Loopback `Ollama`/`llama.cpp` client with VRAM eviction + full CSRF/CSP/LFI/RCE/SSRF hardening. |
| **ADR-008** | **Direct FFmpeg Streaming Pipe & Native WAV Mixing** | ~98% smaller `.mp4`/`.mkv` outputs with zero intermediate `.avi` bloat + 80 ms sidechain ducking. |
| **ADR-009** | **Tri-Profile Studio & Local 2.5D Default** | Unifies Slides, 2D Animation, and True Video Production under `cvg.story_ir/v1` with zero-cost offline defaults. |
| **ADR-010** | **Durable Local Project Management** | Self-contained `lab/projects/<id>/` with automatic temp-to-asset promotion and `.cvg.zip` portability. |
| **ADR-011** | **Unified Compute Provider Plugins** | Swappable `local`, `colab`, `remote`, `cloud_google`, and `cloud_fal` backends behind masked local secrets. |

---

> **Next:** [01 — Getting Started & Launcher →](01-Getting-Started-and-Launcher.md)
