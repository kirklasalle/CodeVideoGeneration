# Part II: Complete Taxonomy of Pure-Code Video Generation Engines

> **Series Navigation:** [Overview](../README.md) · [Part I: First Principles](01-first-principles-of-digital-video.md) · **Part II** · [Part III: Code vs. Neural](03-code-vs-neural-llm-video-generation.md) · [Part IV: Architecture](04-software-architecture-for-code-video-engines.md) · [Part V: Roadmap](05-curriculum-research-agenda-and-roadmap.md)

"Generating video with pure software code" is not a single tool—it is a rich ecosystem spanning **six distinct architectural paradigms**, from writing raw bytes directly to disk up to headless GPU raymarching and distributed React rendering farms.

---

## 1. The Six Paradigms of Pure-Code Video Generation

### Paradigm 1: Raw Framebuffers & Native Systems Pipelines
- **Core Idea:** Your application allocates memory (or GPU textures), writes pixel values directly via loops, SIMD, or graphics APIs, and hands frames straight to a media library or encoder.
- **Key Technologies:** C / C++ / Rust / Python stdlib, `libavcodec` / `libavformat` / `libswscale`, FFmpeg CLI pipes, GStreamer, hardware SDKs (`NVENC`, `VA-API`, `VideoToolbox`).
- **Strengths:** Lowest overhead, zero browser bloat, total control over memory layout, pixel formats, color tagging, and zero-copy GPU execution.
- **Weaknesses:** You must build (or import) your own typography, layout, animation graph, and easing abstractions.
- **Best For:** Custom video engines, high-throughput rendering infrastructure, scientific visualization, real-time compositors, and first-principles learning (see [lab/pure_code_video.py](../lab/pure_code_video.py)).

### Paradigm 2: 2D Vector, Procedural & Mathematical Animation Engines
- **Core Idea:** Describe shapes, Bézier paths, equations, graphs, and diagrams symbolically as code objects, then animate their properties over time with smooth vector rasterization.
- **Key Technologies:**
  - **Manim (Manim Community Edition / ManimGL):** Python engine created for *3Blue1Brown*. Native LaTeX formula morphing, coordinate planes, 3D math objects, MIT license.
  - **Motion Canvas:** TypeScript framework pioneered around **generator functions (`yield*`)** and reactive signals for razor-sharp technical explainers (MIT license; slower core release cadence).
  - **Revideo:** MIT-licensed TypeScript evolution/fork of Motion Canvas specifically hardened for **automated headless server-side rendering** with a React player component.
  - **Low-level 2D vector rasterizers:** **Skia** (Google; powers Chrome/Android), **Cairo** (C), **Tiny-Skia** (Rust CPU), **Vello** (Rust GPU compute-shader 2D vector engine), **ThorVG** (Lottie/vector engine).
  - **Interchange Vector Formats:** SVG, Lottie (JSON), Rive (state-machine vector runtime).
- **Strengths:** Infinite resolution scaling, flawless mathematical notation, expressive choreography.
- **Weaknesses:** CPU rasterizers (Cairo/Manim default) bottleneck at 4K/60fps; complex web UI layouts take more manual math than CSS Flexbox.

### Paradigm 3: Web / DOM / React-as-Video & Browser Media Engines
- **Core Idea:** Treat every video frame as a declarative web page. Use the entire CSS, SVG, Canvas, WebGL, and component ecosystem you already know—then step time frame-by-frame to export video.
- **Key Technologies:**
  - **Remotion:** React/TypeScript framework where components query `useCurrentFrame()` and map time via `interpolate()` or `spring()`. Features Remotion Studio (live scrubber), AWS Lambda distributed rendering, and strong AI-agent templates. *(License note: source-available—free for individuals and teams up to 3 employees; paid Company License for larger organizations.)*
  - **Headless Chromium / Playwright / Puppeteer frame-stepping:** Virtualized clocks capture DOM screenshots directly into FFmpeg.
  - **WebCodecs + `OffscreenCanvas` + WebGPU:** Native browser standard APIs providing direct hardware-accelerated encode/decode (H.264, VP9, AV1, AAC) *entirely client-side* without spinning up a headless browser or remote render farm.
- **Strengths:** Unmatched ecosystem reuse (Tailwind, D3, KaTeX, Three.js, Lottie, Web Fonts); ideal for data-driven SaaS marketing, personalized onboarding, and UI mockups.
- **Weaknesses:** Headless Chromium carries significant RAM/startup overhead compared to native Rust/Skia pipelines; browser rendering determinism requires careful font pinning and waiting for async images/network fonts.

### Paradigm 4: Shader, Raymarching & Demoscene Video Synthesis
- **Core Idea:** Write pure parallel GPU programs (fragment/compute shaders) that compute the color of every pixel independently from `(fragCoord, resolution, time)` using mathematics alone—zero polygonal meshes or textures required.
- **Key Technologies:** GLSL, WGSL (WebGPU Shading Language), HLSL, Shadertoy, Slang, **Demoscene toolchains** (4KB / 64KB executables that synthesize entire audio-visual worlds procedurally!).
- **Core Mathematical Toolkit:**
  - **Signed Distance Fields (SDFs):** Functions $d(p)$ returning exact shortest distance to a surface (negative inside, zero on boundary, positive outside).
  - **Constructive Solid Geometry (CSG):** Union $\min(a,b)$, intersection $\max(a,b)$, subtraction $\max(a,-b)$, and polynomial **smooth-min** (`smin`) for organic blending.
  - **Raymarching (Sphere Tracing):** Stepping along a camera ray by distance $d(p)$ until $|d(p)| < \epsilon$, computing analytical normals via central differences $\nabla d$.
  - **Deterministic Noise Fields:** Value, Perlin, Simplex, Worley (cellular), curl noise, and Fractal Brownian Motion (fBM) for clouds, terrain, water, and fire.
- **Strengths:** Blazing GPU speed (often faster than real-time at 4K/60fps), infinitely smooth mathematical curves, surreal generative aesthetics, tiny source code footprints.
- **Weaknesses:** Steep mathematical learning curve; poor fit for complex multi-paragraph typography or standard UI layouts unless composited with a 2D engine.

### Paradigm 5: Procedural 3D, Physics & Simulation Engines
- **Core Idea:** Programmatically construct 3D geometry, shaders, lighting rigs, cameras, and physics simulations, then render offline or in real time.
- **Key Technologies:**
  - **Blender Python (`bpy`) + Geometry Nodes:** Run headless via `blender --background --python scene.py`. Production path tracing (`Cycles`) and real-time PBR (`EEVEE`).
  - **Three.js / Babylon.js (WebGL / WebGPU + TSL):** Scriptable 3D scenes in TypeScript, easily embedded inside Remotion or headless renderers.
  - **OpenUSD (Pixar):** Composable, non-destructive hierarchical 3D scene description standard for film and digital twins.
  - **Differentiable & GPU Physics:** **Taichi**, **NVIDIA Warp**, **MuJoCo**, **Genesis**—simulate fluids, cloth, soft bodies, and robotics directly in code.
  - **Unreal Engine Movie Render Queue (MRQ) / Houdini (VEX/PDG):** Studio-grade procedural worlds and cinematic lighting driven by Python/node graphs.
- **Strengths:** True 3D perspective, physically based lighting/global illumination, shadows, reflections, and rigid/fluid dynamics.
- **Weaknesses:** Highest compute cost per frame (Cycles path tracing can take seconds to minutes per 4K frame); heavy container images for cloud deployment.

### Paradigm 6: Programmatic NLE, Compositing & Media Graph Engines
- **Core Idea:** Rather than generating raw pixels from scratch, code orchestrates cuts, trims, speed ramps, color grades, transitions, picture-in-picture overlays, subtitles, and audio ducking across existing clips and procedural assets.
- **Key Technologies:**
  - **FFmpeg `filter_complex`:** Declarative DAG of video/audio filters.
  - **GStreamer:** Production C/Rust plugin-based media pipeline framework for low-latency streaming and transcoding.
  - **OpenTimelineIO (OTIO, Pixar):** Format-agnostic JSON interchange schema representing timelines, tracks, clips, transitions, and rational time ranges.
  - **VapourSynth / AviSynth:** Scriptable Python frame-serving DAGs beloved for video restoration and batch mastering.
  - **PyAV / MoviePy / MLT / Shotcut:** Higher-level Python/C++ bindings for programmatic timeline assembly.
- **Strengths:** The "glue" layer of real-world video factories; seamlessly combines pure-code overlays, live-action footage, and AI-generated b-roll.

---

## 2. Language × Ecosystem Comparison Matrix

| Language | Flagship Frameworks | Typical License | Performance Profile | Best-Fit Domains |
| :--- | :--- | :--- | :--- | :--- |
| **Python** | ManimCE, Blender `bpy`, PyAV, MoviePy, VapourSynth, Taichi, Warp | MIT / GPL (`bpy`) | Slow per-pixel loops; fast when delegating to C/CUDA/GPU | STEM explainers, data science, 3D scene automation, ML/neuro-symbolic pipelines |
| **TypeScript / JS** | Remotion, Revideo, Motion Canvas, Three.js, WebCodecs | Source-Available (Remotion) / MIT (Revideo, Motion Canvas, Three.js) | Fast dev loop; Chromium memory overhead for DOM rendering; fast via WebGPU/WebCodecs | UI/SaaS product videos, marketing automation, personalized dynamic clips, browser editors |
| **Rust** | `wgpu`, Vello, Tiny-Skia, `ffmpeg-next`, GStreamer-rs, Bevy | MIT / Apache-2.0 | Near-C++ speed, memory safety, fearless parallel frame rendering | Custom production video engines, zero-copy cloud renderers, real-time compositors |
| **C / C++** | `libav*` (FFmpeg), Skia, Cairo, Vulkan/DirectX, GStreamer, OpenUSD | LGPL/GPL (`libav`) / BSD (Skia) / Apache-2.0 (USD) | Peak bare-metal throughput & hardware SDK access | Broadcast engines, codecs, NLE cores (Resolve/Premiere-class systems) |
| **GLSL / WGSL / HLSL** | WebGPU, Vulkan, Shadertoy, Slang, Three.js TSL | Open Standards | Massively parallel GPU throughput (hundreds–thousands of fps) | Procedural backgrounds, SDF scenes, transitions, color grading, particle simulations |

---

## 3. Side-by-Side Comparison of Animation Programming Models

Every programmatic video engine forces you to think about **time** in one of three ways. Understanding these idioms is essential when choosing—or designing—a framework.

### Model A: Pure Functional `f(frame)` (Remotion / Shader Style)
Time is an **explicit input**. Every frame is computed purely from its frame index—maximum parallelism and random access.

```tsx
// Declarative & frame-pure: no mutable animation timeline state
export const TitleCard: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const progress = spring({ frame, fps, config: { damping: 14, stiffness: 120 } });
  const opacity = interpolate(frame, [0, 15], [0, 1], { extrapolateRight: 'clamp' });
  const translateY = interpolate(progress, [0, 1], [60, 0]);

  return (
    <div style={{ opacity, transform: `translateY(${translateY}px)` }}>
      Deterministic Video
    </div>
  );
};
```

*Trade-off:* Easy to shard across 100 workers and scrub backward; slightly more verbose when chaining complex sequential beats ("move A, wait 0.4s, morph B while C fades").

### Model B: Coroutine / Generator `yield*` (Motion Canvas / Revideo Style)
Time reads like **imperative choreography** using JavaScript generators. A scheduler advances the coroutine frame-by-frame.

```ts
// Sequential readability with parallel combinators (all / chain / waitFor)
export default makeScene2D(function* (view) {
  const circle = createRef<Circle>();
  view.add(<Circle ref={circle} size={120} fill="#38bdf8" opacity={0} />);

  yield* all(
    circle().opacity(1, 0.5),
    circle().position.x(250, 0.8, easeInOutCubic),
  );
  yield* waitFor(0.4);
  yield* circle().scale(1.6, 0.6);
});
```

*Trade-off:* Feels like writing a screenplay with exact timing; harder to seek to an arbitrary frame `t` without fast-forwarding or caching checkpoints.

### Model C: Imperative Scene-Graph & Interpolation (Manim / Blender `bpy` Style)
You construct persistent geometric objects in a scene graph and issue high-level animation commands or insert keyframes.

```python
# Expressive mathematical object manipulation
class TransformDemo(Scene):
    def construct(self):
        eq1 = MathTex(r"V(x, y, t)")
        eq2 = MathTex(r"\nabla \cdot \mathbf{E} = \frac{\rho}{\varepsilon_0}")
        self.play(Write(eq1), run_time=1.2)
        self.wait(0.5)
        self.play(TransformMatchingTex(eq1, eq2), run_time=1.5)
```

*Trade-off:* Phenomenal for math, geometry, and structured storytelling; global mutable scene state can make refactoring and out-of-order frame evaluation more complex.

---

## 4. Which Pure-Code Paradigm Should You Pick?

- Building a **personalized SaaS video API** with web UI components? → **Remotion** (small team/paid license) or **Revideo** (MIT).
- Building **math, physics, or CS educational videos**? → **ManimCE** (Python) or **Revideo / Motion Canvas** (TS).
- Building **high-throughput, custom zero-copy cloud video infrastructure**? → **Rust + `wgpu` + Skia/Vello + `libav`/NVENC**.
- Building **surreal procedural art, intros, or transitions**? → **GLSL / WGSL SDF shaders** composited via WebGPU.
- Building **photorealistic deterministic product renders or robotics sims**? → **Blender `bpy` + Geometry Nodes** or **OpenUSD / MuJoCo / Warp**.
- Assembling **mixed footage, code overlays, and AI b-roll**? → **OpenTimelineIO + FFmpeg / GStreamer**.
