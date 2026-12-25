# Technical Glossary

> **Navigation:** [README](../README.md) · [Part I](01-first-principles-of-digital-video.md) · [Part III](03-code-vs-neural-llm-video-generation.md) · [API Reference](API_REFERENCE.md)

A reference glossary of core concepts across digital video engineering, color science, procedural graphics, audio DSP, and neural/neuro-symbolic video generation.

---

## Digital Video, Codecs & Containers

- **AV1:** Royalty-free, open-source next-generation video codec (AOMedia) delivering ~30% better compression efficiency than HEVC/VP9 at equal visual quality. Hardware encoding available via `av1_nvenc` (NVIDIA Ada/Blackwell) and Intel Arc.
- **B-Frame (Bidirectional Frame):** Inter-frame referencing both past and future frames for maximum compression efficiency; introduces decoder reordering latency (`DTS ≠ PTS`).
- **BI_RGB:** Windows `BITMAPINFOHEADER` compression code (`0`) indicating uncompressed RGB/BGR pixel scanlines (stored bottom-up when `biHeight > 0`).
- **CBR / VBR / CRF / CQP:** Video rate-control modes: Constant Bitrate (streaming), Variable Bitrate (size-targeted VOD), Constant Rate Factor (perceptual quality target—default choice), Constant Quantization Parameter (fixed step size).
- **CFR / VFR:** Constant Frame Rate (every frame has identical duration—ideal for programmatic rendering) vs. Variable Frame Rate (common in screen recordings).
- **Chroma Subsampling (`4:4:4`, `4:2:2`, `4:2:0`):** Storing brightness (`Y'`) at full resolution while reducing color (`Cb`, `Cr`) resolution. `4:2:0` halves color both horizontally and vertically, saving 50% bandwidth but blurring thin saturated text.
- **Container (MP4, MKV, WebM, AVI, Y4M):** Binary wrapper format storing track metadata, timestamps, indices, and multiplexed media streams—distinct from the codec compressing the frames.
- **DCT (Discrete Cosine Transform):** Spatial frequency transform converting pixel blocks into frequency coefficients so high-frequency details can be quantized away.
- **DTS / PTS:** Decoding Timestamp (when compressed packet enters decoder) vs. Presentation Timestamp (when decoded frame is displayed).
- **Faststart (`-movflags +faststart`):** Placing the MP4 `moov` metadata atom *before* the `mdat` payload so browsers can start progressive playback immediately.
- **FourCC:** Four-Character Code identifying RIFF/AVI chunk types (`RIFF`, `AVI `, `hdrl`, `movi`, `00db`, `01wb`, `idx1`).
- **GOP (Group of Pictures):** Span between consecutive keyframes (I-frames).
- **I-Frame / P-Frame:** Intra-coded keyframe (self-contained) vs. Predicted frame (references earlier frames via motion vectors).
- **`idx1`:** AVI 1.0 random-access index table storing chunk FourCC, flags (`0x10 = AVIIF_KEYFRAME`), byte offset relative to the `'movi'` FourCC, and byte size.
- **ISOBMFF (ISO/IEC 14496-12):** Box/atom binary container standard underlying `.mp4` and `.mov`.
- **NV12 / P010:** Two-plane GPU hardware video formats (full `Y` plane + interleaved `UV` plane at 8-bit or 10-bit). Preferred zero-copy format for `NVDEC` and `NVENC`.
- **NVDEC / NVENC:** NVIDIA dedicated hardware video decoding and encoding silicon blocks on RTX GPUs.
- **Rational Timebase:** Exact integer fraction (`num / den`, e.g., `1001/30000` for 29.97 fps) preventing floating-point timestamp drift.
- **Row Stride:** Total bytes separating consecutive image scanlines in memory, including alignment padding (e.g., 4-byte padding for `BI_RGB` via `(width * 3 + 3) & ~3`).
- **VMAF / SSIM / PSNR:** Perceptual and signal-level video quality metrics used for golden-frame CI regression tests and codec benchmarking.

## Color Science & Post-Processing

- **ACES Filmic Tone Mapping:** Industry-standard filmic curve (commonly approximated by the Narkowicz 2015 fit) smoothly compressing HDR values `> 1.0` into displayable `[0, 1]` SDR without harsh clipping.
- **BT.709 / BT.2020:** Standard ITU-R color spaces defining primaries, white point, and RGB↔YCbCr matrices for HD SDR (`BT.709`) and UHD/HDR (`BT.2020`).
- **HDR (High Dynamic Range):** Scene-referred linear values exceeding `1.0` during lighting/glow accumulation, or display-referred `PQ`/`HLG` wide-luminance delivery.
- **IGN (Interleaved Gradient Noise):** Deterministic hash-like spatial noise pattern (Jimenez 2014) added at `±0.5/255` before 8-bit quantization to eliminate gradient banding without temporal shimmer.
- **Linear Light:** Radiometric color space where light intensities add physically (`0.5 + 0.5 = 1.0`). All blending, glow, blur, and lighting must occur in linear light.
- **Limited (TV) vs. Full (PC) Range:** Luma range `[16..235]` vs. `[0..255]`; mismatch causes washed-out grays or crushed blacks.
- **PQ / HLG:** HDR electro-optical transfer functions—Perceptual Quantizer (`SMPTE ST 2084`, absolute nits) and Hybrid Log-Gamma (`ARIB STD-B67`, relative).
- **Premultiplied Alpha:** Storing `(R*a, G*a, B*a, a)` so Porter-Duff `source-over` blending and bilinear texture filtering stay free of dark edge fringes.
- **sRGB (IEC 61966-2-1):** Standard nonlinear display transfer encoding allocating extra precision to dark tones perceptible by human eyes.
- **Vignette:** Subtle radial brightness attenuation near frame borders that focuses viewer attention toward the center composition.

## Procedural Graphics, Animation & Audio DSP

- **Blinn-Phong Shading:** Fast specular reflection model using the halfway vector `H = normalize(L + V)` raised to a shininess exponent.
- **Compact $C^1$ Glow Kernel:** Bounded falloff multiplying exponential decay by `(1 - (d/R)^2)^2` so glow hits both `0` value and `0` slope at radius `R` (zero bounding-box seams).
- **CSG / Smooth-Min (`smin`):** Constructive Solid Geometry combining SDFs via union (`min`), intersection (`max`), subtraction, or smooth polynomial blending (`smin`).
- **Damped Harmonic Oscillator:** Closed-form analytical spring ODE solution returning displacement at any timestamp `t` with zero iterative frame state.
- **Frame-Purity (Referential Transparency):** Architectural invariant guaranteeing `render_frame(n)` depends solely on `n` and immutable inputs—enabling $O(1)$ scrubbing, lock-free parallelism, and bit-exact determinism.
- **Fresnel Rim Lighting:** Grazing-angle edge highlight proportional to `(1 - N·V)^p`, giving 2D SDF spheres tactile 3D separation.
- **HarfBuzz / `cosmic-text`:** Production text-shaping engines handling kerning, ligatures, RTL scripts, and emoji fallback.
- **LUT (Lookup Table):** Precomputed array trading tiny memory for fast function evaluation (e.g., 4096-entry linear→sRGB table).
- **LUFS / LKFS:** Loudness Units relative to Full Scale; standard integrated audio loudness targets (`-14 LUFS` web, `-23 LUFS` broadcast).
- **PCM (Pulse-Code Modulation):** Uncompressed linear audio waveform representation (e.g., 16-bit signed little-endian at `48000 Hz`).
- **Rational Accumulator:** Integer-drift-free formula computing audio samples per video frame: `round((i+1) * sample_rate * fps_den / fps_num) - emitted`.
- **Raymarching (Sphere Tracing):** Rendering 3D SDF scenes by stepping along camera rays by exact distance `d(p)` until hitting a surface.
- **SDF (Signed Distance Field):** Function `d(p)` returning shortest distance to a shape's boundary (negative inside, zero on edge, positive outside).
- **Shutter-Angle Motion Blur:** Integrating multiple sub-frame samples across a fraction of a frame interval (e.g., $180^\circ$ = `0.5 / fps`) in linear light to mimic cinema exposure.
- **`wgpu` / WGSL:** Cross-platform Rust WebGPU implementation and its modern shading language for GPU compute and graphics pipelines.

## Neural & Neuro-Symbolic Video Generation

- **Autoregressive (AR) Video Model:** Sequential visual-token predictor modeling $P(x_t \mid x_{<t}, c)$; excels at narrative logic/interactivity, susceptible to error accumulation over long horizons.
- **DiT (Diffusion Transformer):** Dominant 2026 neural video architecture combining Transformer scalability with iterative latent denoising / flow matching inside a 3D VAE latent space.
- **Error Accumulation (Exposure Bias):** Drift phenomenon in autoregressive models where minor artifacts in frame `t` compound across subsequent frames.
- **Flow Matching:** Straight-trajectory generative training objective widely used alongside diffusion in modern video Transformers for faster, cleaner sampling.
- **Neuro-Symbolic Video Generation:** Hybrid paradigm where an LLM plans narrative/structure and emits executable deterministic code (Manim, Remotion, Blender `bpy`, SVG, Scene IR), verified by compilers or VLM critics before deterministic rendering.
- **Symbol Ledger:** Structured memory tracking mathematical variables, object IDs, and visual entities across LLM-generated scenes to prevent cross-frame inconsistency (popularized by *LLM2Manim*, 2026).
- **WebCodecs:** Native browser API exposing hardware-accelerated video/audio encoders and decoders (H.264, VP9, AV1, AAC) directly to JavaScript/TypeScript.
