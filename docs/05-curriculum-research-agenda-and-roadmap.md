# Part V: Study Curriculum, Open Research Frontier & Bibliography

> **Series Navigation:** [Overview](../README.md) · [Part I: First Principles](01-first-principles-of-digital-video.md) · [Part II: Taxonomy](02-taxonomy-of-code-video-engines.md) · [Part III: Code vs. Neural](03-code-vs-neural-llm-video-generation.md) · [Part IV: Architecture](04-software-architecture-for-code-video-engines.md) · **Part V**

This final volume turns research into mastery: a **12-week progressive build curriculum**, **8 open research problems** worth publishing on or building startups around, and a **curated primary bibliography**.

---

## 1. 12-Week Self-Study & Build Curriculum

Every phase culminates in a concrete, verifiable artifact you build yourself.

| Phase | Weeks | Core Study Topics | Hands-On Build Project | Verification Milestone |
| :--- | :---: | :--- | :--- | :--- |
| **Phase 1: Bytes, Color & Time** | **1–2** | Framebuffers, stride padding, sRGB vs. linear light, premultiplied alpha, rational PTS/DTS, RIFF/AVI & Y4M containers | Run and extend [lab/pure_code_video.py](../lab/pure_code_video.py): add cubic Bézier easing, a second harmonic voice, and motion blur via 4× temporal supersampling | `verify_avi.py` passes; transcode `.avi` to H.264/AV1 `.mp4` (once FFmpeg is installed) and compare `4:2:0` vs `4:4:4` text sharpness |
| **Phase 2: Vector Graphics & Math Choreography** | **3–4** | Bézier curves, signed distance fields (SDFs), smooth-min CSG, damped harmonic springs, HarfBuzz text shaping, Flexbox layout | Build a 60-second **automated technical explainer** in **ManimCE** (Python) or **Revideo** (TypeScript, MIT) explaining an algorithm or equation with synced narration | Git-versioned video source renders deterministically from CLI with zero overlapping labels |
| **Phase 3: GPU Shaders & Procedural 3D** | **5–7** | GLSL/WGSL compute & fragment shaders, sphere-tracing raymarching, Perlin/Simplex/Worley/fBM noise, PBR lighting, Blender `bpy` Geometry Nodes | Create a 15-second **procedural 3D/SDF title sequence** driven purely by math & WGSL shaders (or headless Blender `bpy` script) at 1080p/60fps | Exported with shutter-angle motion blur and verified color metadata (`BT.709` tags) |
| **Phase 4: Systems Video Engine (Rust)** | **8–10** | `wgpu`, Vello/Tiny-Skia, `cosmic-text`, Taffy layout, `libavcodec`/`libavformat` (or GStreamer), NVDEC/NVENC AV1 zero-copy, cloud chunking | Build a **minimal Rust programmatic renderer** consuming a JSON Scene IR, rendering shapes/text on GPU, synthesizing 48 kHz audio, and encoding `MP4 +faststart` | Benchmarks >100 fps render throughput at 1080p with CI golden-frame `SSIM` tests |
| **Phase 5: Neuro-Symbolic Video Studio** | **11–12** | Constrained LLM code generation, symbol ledgers, VLM layout critics, hybrid compositing of Veo/Wan/Kling b-roll inside deterministic timelines | Build an **end-to-end LLM-to-Video studio** (Blueprint C from Part IV): prompt → typed Scene IR → auto-compile → keyframe VLM critique → parallel final render | Generates a coherent 2-minute explainer with exact equations/data, 0 collisions, and total cost under \$0.50 |

---

## 2. Eight Frontier Open Research Problems

If you want to contribute original research—or create defensible technical IP—these are the sharpest unsolved problems at the intersection of software code and neural video generation:

1. **Differentiable Programmatic Video Rendering**
   - *Problem:* Standard rendering engines (Manim, Remotion, Skia, Blender Cycles) are non-differentiable black boxes regarding text layout, branching timelines, and discrete topology changes.
   - *Opportunity:* Gradient-friendly vector/shader IRs (building on DiffVG / Slang / Taichi) enabling automated gradient descent optimization of easing curves, camera paths, lighting rigs, and color palettes to match a target aesthetic or audio beat energy.

2. **Formal Spatial & Temporal Collision Verification for Neuro-Symbolic Video**
   - *Problem:* As *TheoremExplainBench* (2025) demonstrated, even strong reasoning LLMs writing valid Manim code frequently produce **overlapping text, clipped margins, illegible contrast, or awkwardly timed transitions**.
   - *Opportunity:* Instrument scene graphs with exact bounding-box sweep tests, z-order occlusion queries, and WCAG luminance-contrast checks as **hard compiler diagnostics** fed back to the LLM—catching errors far more reliably and cheaply than pixel-based VLM critics alone.

3. **Typed Temporal Intermediate Representations (IR) for AI Code Generation**
   - *Problem:* General-purpose languages (React, Python) give LLMs too many ways to shoot themselves in the foot with async races, mutable state, or non-deterministic randomness.
   - *Opportunity:* Design a compact, formally verified, strictly frame-pure **Temporal Scene DSL/IR** optimized specifically for token efficiency, static layout guarantees, and zero-shot LLM reliability.

4. **Cross-Vendor Bit-Exact GPU Determinism**
   - *Problem:* Cloud rendering across heterogeneous hardware (NVIDIA, AMD, Apple Silicon, CPU fallback) suffers subtle pixel drift from transcendental shader approximations and compiler fusions.
   - *Opportunity:* Standardized deterministic math profiles inside WebGPU/WGSL and software-reference certification harnesses for verifiable distributed video rendering.

5. **Inverse Graphics: Video-to-Code Compilation**
   - *Problem:* Turning an existing motion-graphics video, UI recording, or screencast back into clean, editable, parameterized code (e.g., Remotion/Revideo/SVG animations).
   - *Opportunity:* Multimodal VLMs paired with optical-flow tracking, vector curve fitting, and symbolic program synthesis—effectively creating a "decompiler for motion graphics."

6. **Hybrid Procedural Shader + Neural Texture / Light-Field Synthesis**
   - *Problem:* Pure shaders excel at sharp mathematical structure but struggle with rich organic surface weathering; pure diffusion excels at organic detail but lacks rigid geometric consistency.
   - *Opportunity:* Bind lightweight neural appearance models directly onto deterministic SDF/3D geometry rendered by a classical engine—zero geometric hallucination with cinema-grade surface richness.

7. **Browser-Native Zero-Copy WebGPU + WebCodecs NLEs**
   - *Problem:* Most programmatic video SaaS products still pay cloud server costs to spin up headless Chromium + FFmpeg workers.
   - *Opportunity:* Push the entire render + encode pipeline into the user's browser using `OffscreenCanvas` + WebGPU compute compositing + WebCodecs hardware AV1/H.264 encode + OPFS (Origin Private File System), collapsing backend render bills to **\$0.00**!

8. **Semantic Git-Style Diffing & Review for Generated Video**
   - *Problem:* Code diffs show `damping: 12 -> 18`, but reviewers think in perceptual changes ("title card settles 0.2s faster with less bounce").
   - *Opportunity:* Automated perceptual + AST diff engines that pair structural code changes with side-by-side affected keyframe ranges, SSIM delta maps, and audio waveform diffs directly inside pull requests.

---

## 3. Curated Primary Bibliography & References

### Graphics, Shaders & Rendering Foundations
- **Inigo Quilez** — *Articles on Signed Distance Functions (2D & 3D), Smooth Minimum CSG, Raymarching & Noise* (`iquilezles.org/articles/`) — the canonical reference for procedural SDF synthesis.
- **Thomas Porter & Tom Duff** (1984) — *Compositing Digital Images*, SIGGRAPH — foundational paper on premultiplied alpha and `source-over` compositing algebra.
- **IEC 61966-2-1** — *Multimedia Systems and Equipment: Colour Measurement and Management (sRGB)* — exact transfer function specification.
- **Akenine-Möller, Haines, Hoffman et al.** — *Real-Time Rendering* (4th ed.) — authoritative reference on PBR, color science, anti-aliasing, and GPU pipelines.
- **Matt Pharr, Wenzel Jakob, Greg Humphreys** — *Physically Based Rendering: From Theory to Implementation* (`pbr-book.org`) — open-access classic on sampling, radiometry, and ray tracing.

### Digital Video, Codecs & Containers
- **ITU-R BT.709 & BT.2020** — Parameter values for HDTV and UHDTV/HDR color spaces, matrices, and transfer curves.
- **SMPTE ST 2084 (PQ)** & **ARIB STD-B67 (HLG)** — High Dynamic Range electro-optical transfer functions.
- **AOMedia AV1 Bitstream & Decoding Process Specification** — Open royalty-free next-generation video coding standard.
- **ISO/IEC 14496-12 (ISOBMFF)** — Binary box/atom specification underlying `.mp4` and `.mov`.
- **FFmpeg Documentation & `libavcodec` / `libavformat` Guides** — Plus **Leandromoreira's `digital_video_introduction`** (hands-on visual intro to video coding concepts).
- **NVIDIA Video Codec SDK Documentation** — Hardware zero-copy `NVDEC` and `NVENC` (including `av1_nvenc`) programming guides.

### Programmatic Video Frameworks & Open Standards
- **Remotion** (`remotion.dev`) — React/TypeScript programmatic video with Remotion Studio & Lambda distributed rendering.
- **Revideo** (`re.video`) & **Motion Canvas** (`motioncanvas.io`) — MIT-licensed generator-based TypeScript animation engines.
- **Manim Community Edition** (`manim.community`) — MIT-licensed Python mathematical animation engine.
- **Vello** (`github.com/linebender/vello`) & **Skia** (`skia.org`) — GPU compute and production 2D vector rasterizers.
- **`wgpu`** (`wgpu.rs`) & **W3C WebGPU / WebCodecs Specifications** — Next-gen cross-platform GPU compute and native browser media encoding.
- **OpenTimelineIO** (`opentimelineio.readthedocs.io`) & **OpenUSD** (`openusd.org`) — Pixar's open interchange standards for editorial timelines and 3D scene composition.
- **Blender Python API (`bpy`)** & **Geometry Nodes** — Headless procedural 3D generation and path tracing.

### Neural Video & Neuro-Symbolic Research Papers (2024–2026)
- **TheoremExplainAgent & TheoremExplainBench** (arXiv, May 2025) — Long-form (>5 min) multimodal theorem explanation video generation via agentic Manim planning.
- **LLM2Manim: Pedagogy-Aware AI Generation of STEM Animations** (arXiv, April 2026) — Constrained templates, symbol ledgers, and targeted code-block regeneration for reliable educational video.
- **HeisenVec & vHector** (NeurIPS 2025) — 2.2M SVG dataset and tokenization pipeline for large-scale LLM vector graphics generation.
- **Chat2SVG** (CVPR) — Bridging LLM SVG code generation with latent/control-point diffusion optimization.
- **A Challenge to Build Neuro-Symbolic Video Agents** (arXiv, May 2025) — Framework for decomposing temporal video synthesis into validated atomic events.
- **Surveys on Neuro-Symbolic LLMs** (IJCAI / arXiv, 2025–2026) — Mapping *Neuro → Symbolic → Neuro* architectures for deterministic visual and code execution.
- **2026 Production Benchmarks:** Industry comparisons across Google Veo 3.1, Runway Gen-4.5, Kling 3.0+, Alibaba Wan, and Tencent HunyuanVideo alongside serverless Remotion/FFmpeg Lambda cost telemetry.
