# Part I: First Principles of Digital & Programmatic Video

> **Series Navigation:** [Overview](../README.md) · **Part I** · [Part II: Taxonomy](02-taxonomy-of-code-video-engines.md) · [Part III: Code vs. Neural](03-code-vs-neural-llm-video-generation.md) · [Part IV: Architecture](04-software-architecture-for-code-video-engines.md) · [Part V: Roadmap](05-curriculum-research-agenda-and-roadmap.md)

To build world-class programmatic video systems, you must first stop thinking of video as a "media file" and start thinking of it as **a sampled, quantized, compressed, and multiplexed pair of deterministic mathematical signals**.

This volume covers the physics, linear algebra, color science, timing math, compression theory, and binary container anatomy that every software video engine stands upon.

---

## 1. The Mathematical Model of Programmatic Video

At the purest level, an uncompressed video with audio is a pair of continuous functions over space and time:

$$V : [0, W) \times [0, H) \times [0, D) \to \mathbb{R}^C$$

$$A : [0, D) \to \mathbb{R}^M$$

where:
- $W, H$ are frame width and height in pixels (or normalized coordinates),
- $D$ is total duration in seconds,
- $C$ is color channel count (typically $3$ for RGB/YCbCr or $4$ for RGBA with alpha),
- $M$ is audio channel count ($1$ mono, $2$ stereo, $6$ for 5.1 surround).

Digital video generation is the process of **evaluating** these continuous functions at discrete spatiotemporal samples:
- Video frame index $n \in \{0, 1, \dots, N-1\}$ sampled at $t_n = n \cdot \frac{T_{\text{num}}}{T_{\text{den}}}$ (or integrated over a shutter interval $[t_n, t_n + \Delta_{\text{shutter}}]$ for motion blur).
- Audio sample index $k \in \{0, 1, \dots, K-1\}$ sampled at $t_k = \frac{k}{f_s}$ (commonly $f_s = 48{,}000\text{ Hz}$).

### Frame-Purity and Referential Transparency

The single most powerful architectural property of software video generation is **frame-purity**:

$$\text{render\_frame}(n, \theta) \equiv \text{render\_frame}(n, \theta) \quad \forall n, \theta$$

where $\theta$ is the immutable program source, asset manifest, and random seed. A pure video function has **no dependence on previously rendered frames**. This unlocks three superpowers unavailable to sequential neural decoders or stateful video editors:

1. **Embarrassingly Parallel Sharding:** Frame `0..999` can be rendered simultaneously across 100 cloud workers or GPU lanes with zero inter-node communication.
2. **Instant Random-Access Scrubbing:** Jumping to frame `n = 14,320` costs $O(1)$ evaluation time rather than simulating frames `0..14,319`.
3. **Bit-Exact Reproducibility:** Re-rendering a scene six months later produces identical byte hashes (given pinned software, fonts, and IEEE-754/GPU rules).

*(When a scene contains stateful simulation—particles, cloth, rigid bodies, fluids—you either bake/cache checkpoints every $K$ frames or use deterministic fixed-timestep stepping from a known seed.)*

---

## 2. Framebuffers, Memory Layout & Pixel Formats

A rendered frame lives in memory as a flat, contiguous byte array (or GPU texture). Misunderstanding layout causes the classic bugs of programmatic video: sheared diagonal images, swapped red/blue channels, and crushed contrast.

### Row Stride and Alignment Padding

Images are rarely stored as tightly packed `width * height * bytes_per_pixel` arrays in hardware or native APIs. Hardware decoders, SIMD instructions (AVX2/NEON), and formats like Windows DIB (`BI_RGB` in AVI) require each scanline to start on an aligned memory boundary (4, 16, 64, or 256 bytes):

```text
stride = ceil((width * bytes_per_pixel) / alignment) * alignment
buffer_size = stride * height
```

For example, in 24-bit BGR (`BI_RGB`) with 4-byte alignment:
- If `width = 256`: `256 * 3 = 768` (already divisible by 4 → `stride = 768`).
- If `width = 255`: `255 * 3 = 765` → padded with `3` trailing zero bytes → `stride = 768`.

Furthermore, **origin convention** differs across stacks:
- Top-left origin (`y = 0` at top): Web Canvas, Skia, PNG, FFmpeg, most shaders.
- Bottom-left origin (`y = 0` at bottom): OpenGL textures, standard Windows `BITMAPINFOHEADER` (`BI_RGB`) when `biHeight > 0`. Passing a negative `biHeight` signals top-down in some APIs, though bottom-up remains the most universally compatible AVI 1.0 convention.

### Common Pixel Formats

| Format | Layout | Bits/Pixel | Primary Use | Notes |
| :--- | :--- | :---: | :--- | :--- |
| `RGBA8` | Interleaved `R,G,B,A` | 32 | Web, Skia, Compositing | Standard 8-bit graphics target; beware sRGB vs. linear |
| `BGRA8` | Interleaved `B,G,R,A` | 32 | Windows/D3D/CoreGraphics | Native swapchain order on many GPUs |
| `BGR24` | Interleaved `B,G,R` | 24 | Uncompressed AVI (`BI_RGB`) | Requires 4-byte row stride; no alpha |
| `RGBA16F` | Half-float `R,G,B,A` | 64 | HDR, Bloom, VFX Compositing | Linear light with headroom > 1.0 (no clipping before tone mapping) |
| `YUV420p` (`I420`) | 3 planes: `Y`, `U` (¼), `V` (¼) | 12 | Software encoders (x264/AV1) | Half the bandwidth of RGB24; blurs fine color edges |
| `NV12` | 2 planes: `Y`, interleaved `UV` (¼) | 12 | Hardware decoders/encoders (NVDEC/NVENC) | De facto zero-copy GPU 8-bit video format |
| `P010` | 2 planes: 10-bit `Y`, `UV` in 16-bit slots | 24 | 10-bit SDR/HDR (`BT.2020`, `PQ`) | Eliminates 8-bit gradient banding in dark skies/glows |

---

## 3. Color Science, Linear-Light Compositing & Chroma Subsampling

### Why Blending in sRGB Is Wrong

Most monitors, PNGs, and CSS hex colors store values in **sRGB**—a nonlinear perceptual encoding that devotes more precision to dark tones (where human vision is most sensitive) than bright ones.

If you interpolate halfway between pure red `(1, 0, 0)` and pure green `(0, 1, 0)` directly in sRGB, you get `(0.5, 0.5, 0)`—which emits only **21.4%** of the physical light energy of white, producing muddy, dark halos around antialiased text, glows, and motion blur!

**Correct rule:** Always decode to **linear light** before blending, blurring, lighting, or resizing, and encode back to **sRGB** only at final display/output write.

Exact IEC 61966-2-1 sRGB transfer functions (for normalized channel $c \in [0, 1]$):

$$\text{sRGB\_to\_Linear}(c) = \begin{cases} c / 12.92 & c \le 0.04045 \\ \left(\frac{c + 0.055}{1.055}\right)^{2.4} & c > 0.04045 \end{cases}$$

$$\text{Linear\_to\_sRGB}(l) = \begin{cases} 12.92 \cdot l & l \le 0.0031308 \\ 1.055 \cdot l^{1/2.4} - 0.055 & l > 0.0031308 \end{cases}$$

*(In software renderers, precompute a 256-entry LUT for `sRGB8 -> float` and a 4096-entry or piecewise LUT for `float -> sRGB8` to eliminate `pow()` calls from inner pixel loops.)*

### Straight vs. Premultiplied Alpha (Porter-Duff `source-over`)

When compositing a foreground pixel $(R_s, G_s, B_s, \alpha_s)$ over a background $(R_d, G_d, B_d, \alpha_d)$:

- **Straight (unassociated) alpha:** RGB stores full unattenuated color. Naive bilinear filtering between an opaque red pixel and a transparent black pixel `(0, 0, 0, 0)` leaks dark fringes!
- **Premultiplied (associated) alpha:** RGB is already multiplied by alpha: $(r_s, g_s, b_s) = (R_s \alpha_s, G_s \alpha_s, B_s \alpha_s)$. The Porter-Duff `source-over` operator becomes linear, associative, and fringe-free:

$$c_{\text{out}} = c_s + c_d \cdot (1 - \alpha_s), \qquad \alpha_{\text{out}} = \alpha_s + \alpha_d \cdot (1 - \alpha_s)$$

**Rule of thumb:** Always composite and filter textures in **linear, premultiplied RGBA**.

### Color Spaces, HDR, and YCbCr Conversion

Video encoders do not compress RGB directly; they convert to **luma + chroma** ($Y', C_b, C_r$) because the human visual system perceives fine spatial detail in brightness ($Y'$) far more acutely than in hue/saturation ($C_b, C_r$).

For **HD SDR (`ITU-R BT.709`)**, using normalized $R', G', B' \in [0, 1]$:

$$Y' = 0.2126 R' + 0.7152 G' + 0.0722 B'$$

$$C_b = \frac{B' - Y'}{1.8556}, \qquad C_r = \frac{R' - Y'}{1.5748}$$

*(Be meticulous about **Limited/TV range** `[16..235]` for luma and `[16..240]` for chroma vs. **Full/PC range** `[0..255]`, and tag the bitstream metadata correctly. Mixing them causes washed-out grays or crushed blacks!)*

For **HDR / Wide Gamut (`BT.2020`)**, codecs switch to wider color primaries and perceptual transfer curves:
- **PQ (`SMPTE ST 2084`)**: Absolute luminance encoding up to $10{,}000\text{ cd/m}^2$ (nits), standard for Dolby Vision / HDR10.
- **HLG (`ARIB STD-B67`)**: Relative, backwards-compatible broadcast HDR.

### Chroma Subsampling Pitfalls for Code-Generated Video

- **4:4:4:** Full chroma resolution (1 `Cb,Cr` per pixel). Best for UI screencasts, crisp colored typography, and terminal recordings.
- **4:2:2:** Horizontal chroma halved. Standard for broadcast/ProRes mezzanine workflows.
- **4:2:0:** Both horizontal and vertical chroma halved (one `Cb,Cr` pair per `2×2` pixel block). Standard for H.264/HEVC/AV1 delivery because it saves 50% raw bandwidth.

> **Programmatic Video Warning:** Thin 1-pixel saturated red or blue text over a dark background looks razor-sharp in your `RGBA8` framebuffer, then suddenly turns blurry and smeared after `4:2:0` encoding! **Mitigations:** ensure high luminance contrast, use slightly heavier font weights (avoid 1px strokes), render master archives in `4:4:4` (or `ProRes 4444`), and downscale from supersampled `2×` buffers using high-quality filters.

---

## 4. Temporal Mechanics & Zero-Drift A/V Synchronization

### Rational Timebases, PTS, and DTS

Never track video frame timestamps with floating-point seconds (`t += 1/29.97`). Over a 2-hour film, IEEE-754 rounding drift causes frames to drop, duplicate, or fall out of lip sync.

Video containers use **exact rational integers**:
- A stream defines a **timebase** $\frac{1}{T_b}$ (e.g., MPEG-TS uses `1/90000`, MP4 often uses `1/12800`, `1/30000`, or `1/48000`).
- **NTSC fractional frame rates** are exact rationals: `29.97 fps = 30000/1001`, `23.976 fps = 24000/1001`, `59.94 fps = 60000/1001`.
- **CFR (Constant Frame Rate):** Every frame has identical duration $\Delta \text{PTS}$. Simplest and preferred for programmatic rendering.
- **VFR (Variable Frame Rate):** Frame durations vary (common in screen captures); harder to edit and seek precisely.
- **PTS (Presentation Timestamp):** When the decoded frame should be shown on screen.
- **DTS (Decoding Timestamp):** When the packet must enter the decoder. With B-frames (which reference future frames), `DTS ≠ PTS`, requiring a decoder reorder buffer.

### Exact Audio-Video Clock Synchronization

Suppose audio is sampled at $f_s = 48{,}000\text{ Hz}$:
- At **24 fps**: $48000 / 24 = 2000$ samples/frame (exact integer!)
- At **25 fps**: $48000 / 25 = 1920$ samples/frame (exact integer!)
- At **30 fps**: $48000 / 30 = 1600$ samples/frame (exact integer!)
- At **60 fps**: $48000 / 60 = 800$ samples/frame (exact integer!)
- At **29.97 fps (`30000/1001`)**: $48000 \times 1001 / 30000 = 1601.6$ samples/frame (**non-integer!**)

If you naively truncate `1601.6 -> 1601` samples per frame, your audio drifts ahead by **~1.3 seconds per hour**. The correct solution is a **rational accumulator**:

```text
target_total_samples(frame_idx) = round((frame_idx + 1) * sample_rate * fps_den / fps_num)
chunk_samples(frame_idx)        = target_total_samples(frame_idx) - emitted_samples_so_far
```

This guarantees cumulative drift never exceeds $\pm 0.5$ audio samples ($\approx 10\ \mu\text{s}$ at 48 kHz), even over a 100-hour video.

---

## 5. Video Compression, Codecs & Container Internals

Uncompressed `1920×1080` `RGB24` at `60 fps` requires:
$$1920 \times 1080 \times 3 \times 60 = 373{,}248{,}000\text{ bytes/sec} \approx 2.99\text{ Gbps} \approx 1.34\text{ TB/hour}$$

Modern codecs achieve **100× to 500× compression** by exploiting three kinds of redundancy:
1. **Perceptual redundancy:** Chroma subsampling (`4:2:0`) and masking high-frequency noise.
2. **Spatial redundancy (Intra-frame):** Splitting frames into blocks/superblocks (up to `128×128` in AV1), predicting pixels from neighboring blocks, applying a 2D transform (**DCT / DST / ADST**), and **quantizing** high-frequency coefficients (controlled by the QP / CRF parameter).
3. **Temporal redundancy (Inter-frame):** Motion estimation finds where a block moved relative to past/future reference frames and encodes only the **motion vector + residual error**.

### Frame Types & GOP Structure

- **I-Frame (Intra / Keyframe):** Self-contained, decodable alone. Enables random seeking; largest byte size.
- **P-Frame (Predicted):** References previous I/P frames via forward motion vectors.
- **B-Frame (Bidirectional):** References both past and future frames; highest compression efficiency, introduces reordering latency (`DTS ≠ PTS`).
- **GOP (Group of Pictures):** Distance between keyframes (e.g., 2 seconds = 48–120 frames for streaming delivery, or `All-Intra` for editing).

### Rate Control Modes

| Mode | Full Name | How It Works | When to Use |
| :--- | :--- | :--- | :--- |
| `CQP` | Constant Quantization Parameter | Fixed quantizer step for every frame | Quick testing, lossless (`QP=0`) intermediates |
| `CRF` | Constant Rate Factor | Perceptually adapts QP to motion/complexity | **Default choice** for local archival & web exports |
| `CBR` | Constant Bitrate | Forces steady bits/sec via buffer control | Live streaming (RTMP/WebRTC/SRT) |
| `VBR` | Variable Bitrate (1/2-pass) | Hits target average file size, bursts on hard scenes | Bandwidth-capped distribution & VOD |

### Major Codecs Landscape

- **`H.264 / AVC`:** Universal hardware decode across virtually every device on earth. Mature software (`x264`) and hardware (`h264_nvenc`, `VideoToolbox`).
- **`H.265 / HEVC`:** ~30–40% better efficiency than H.264 at 4K/HDR; licensing/browser fragmentation persists.
- **`VP9`:** Royalty-free, ubiquitous in Chrome/YouTube/WebM; supports alpha channel (`yuva420p`) natively!
- **`AV1`:** Royalty-free next-gen standard (AOMedia). ~30% smaller than HEVC/VP9 at equal VMAF. Fast hardware encoding via `av1_nvenc` (NVIDIA Ada/Blackwell), Intel Arc, AMD RDNA3+; top software encoder is `SVT-AV1`.
- **`Apple ProRes` / `DNxHR`:** All-Intra mezzanine codecs designed for fast NLE scrubbing and multi-generation grading (`ProRes 4444` carries lossless alpha).
- **`FFV1`:** Lossless archival intra/inter codec with CRC error resilience.

### Container Formats (Binary Wrapper vs. Codec)

A **container** is not a codec; it is the binary index, timing, and multiplexing format that holds compressed or uncompressed video, audio, and subtitle tracks:

- **`MP4 / ISOBMFF` (`.mp4`, `.mov`):** Tree of length-prefixed **boxes (atoms)**: `ftyp` (file type), `moov` (metadata index, track tables, sample offsets), `mdat` (media payloads). *Critical for web:* run `-movflags +faststart` to move `moov` **before** `mdat` so browsers can begin progressive playback immediately.
- **`Matroska / WebM` (`.mkv`, `.webm`):** EBML binary tree; flexible codec support, robust streaming/crash recovery; WebM restricts codecs to VP8/VP9/AV1 + Vorbis/Opus.
- **`RIFF / AVI` (`.avi`):** Classic simple chunk-based format (`RIFF 'AVI '`, `LIST 'hdrl'`, `LIST 'movi'`, `idx1`). Ideal for learning binary muxing from scratch (used in [lab/pure_code_video.py](../lab/pure_code_video.py)) because it supports uncompressed `BI_RGB` video and `PCM` audio with trivial fixed-size headers.
- **`YUV4MPEG2` (`.y4m`):** Ultra-simple plain-text header + raw planar YUV frames—the favorite pipe format for encoder research.

---

## 6. End-to-End Deterministic Pixel-to-Container Pipeline

```mermaid
flowchart LR
    T["Frame Clock\n(Rational PTS: n * den/num)"] --> Eval["Scene Evaluator\nV(x, y, t) + A(t)"]
    Eval --> Color["Linear-Light RGBA\nPremultiplied Compositing"]
    Color --> Transfer["Tone Map & Transfer\nLinear -> sRGB / PQ"]
    Transfer --> Sub["Color Convert\nRGB -> YCbCr (4:4:4 / 4:2:0)"]
    Sub --> Enc["Codec Encoder\nDCT / Motion / Quant (AV1, H.264)"]
    Eval --> Audio["PCM Audio DSP\n(48 kHz Rational Accum.)"]
    Audio --> AEnc["Audio Encoder\n(AAC / Opus / PCM)"]
    Enc --> Mux["Container Muxer\n(MP4 faststart / MKV / AVI)"]
    AEnc --> Mux
```

Every programmatic video tool—whether a 300-line Python script, Remotion on AWS Lambda, or a Rust `wgpu` + NVENC AV1 engine—is simply a different optimization of this exact pipeline.
