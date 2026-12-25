# 03 — System Architecture & Engines

> **Navigation:** [← 02 Tri-Profile Studio](02-Tri-Profile-Studio-Guide.md) · **03 System Architecture** · [04 StoryIR & SceneIR →](04-StoryIR-and-SceneIR-Specification.md)

This chapter examines how CVG transforms mathematical formulas, raw artifacts, and `StoryIR` timelines into bit-exact, broadcast-clean, synchronized audio-visual media.

---

## 1. Mirrored Zero-Dependency Core Engines (Profile 1)

`lab/engine/` (Python 3 stdlib) and `lab/rust_engine/src/` (Rust `std`, **0 crates**, **0 `unsafe`**) implement an identical modular architecture:

```mermaid
classDiagram
    class MathEasing {
        +clamp(v, lo, hi)
        +smoothstep(e0, e1, x)
        +spring_damped(t, damping, omega)
        +rotate_2d(x, y, angle)
    }
    class ColorPipeline {
        +srgb_to_linear(c)
        +linear_to_srgb(c)
        +aces_filmic(x)
        +ign_dither(x, y)
    }
    class SdfPrimitives {
        +sd_circle(px, py, r)
        +sd_ellipse_approx(px, py, rx, ry)
        +sd_rounded_box(px, py, bx, by, r)
        +smooth_glow_kernel(d, radius)
    }
    class LinearFrameBuffer {
        +r: Vec~f32~
        +g: Vec~f32~
        +b: Vec~f32~
        +row_stride_bgr24(w)
    }
    class AudioEngine {
        +render_audio_chunk(...)
        +render_ir_audio_chunk(AudioMode)
        +wav_decoder: pcm8/16/24/32/f32/f64
    }
    class AviStreamWriter~W~ {
        +write_header()
        +write_video_frame(bgr24)
        +write_audio_chunk(pcm16)
        +finish()
    }
    MathEasing --> SdfPrimitives
    ColorPipeline --> LinearFrameBuffer
    SdfPrimitives --> LinearFrameBuffer
    LinearFrameBuffer --> AviStreamWriter
    AudioEngine --> AviStreamWriter
```

### The Six-Stage Linear-Light Cleaning Pass
1. **Frame-Pure Evaluation:** Every frame `n ∈ [0, N-1]` maps purely to $t_n = n \cdot \text{fps\_den} / \text{fps\_num}$. Zero mutable state persists between frames, guaranteeing **bit-exact identical bytes** regardless of thread/process scheduling order.
2. **Linear HDR Accumulation:** Colors are decoded from sRGB via IEC 61966-2-1 so additive glow overlaps exceed `1.0` cleanly without hard clipping.
3. **Compact $C^1$ Smooth-Zero Glow Kernels:** Eliminates rectangular bounding-box clipping artifacts seen in naive inverse-square glows.
4. **180° Shutter Temporal Supersampling:** When `samples > 1`, evaluates `S` sub-frames across $[t, t + 0.5 / \text{fps}]$ and averages them in linear light **before** tone mapping.
5. **ACES Filmic Tone Mapping + Radial Vignette:** Narkowicz ACES curve smoothly compresses HDR highlights into `[0, 1]`.
6. **Deterministic Interleaved Gradient Noise (IGN):** Adds pixel-seeded noise in `[-0.5, +0.5]` before `u8` quantization, eliminating 8-bit dark-gradient banding with zero temporal flicker.

### Rational Accumulator A/V Clock (Zero Cumulative Drift)
Naive float addition (`t += 1/fps`) drifts over long videos. Both engines compute exact integer sample counts per frame using a rational accumulator:

```text
target_samples(i) = round((i + 1) * sample_rate * fps_den / fps_num)
chunk_samples(i)  = target_samples(i) - emitted_samples
```

Result: **`0.0000 ms` cumulative A/V duration drift** verified independently by `lab/verify_avi.py`.

### Streaming `AviStreamWriter<W: Write>` & Zero-Disk FFmpeg Pipe
- Writing uncompressed `720p` video for 9.6s consumes `~760 MB` of disk.
- Generalizing `AviStreamWriter<W: Write>` lets the Rust engine stream raw RIFF/AVI packets straight into `ffmpeg -f avi -i pipe:0` with a background `stderr` drain thread (preventing OS pipe buffer deadlock), streaming >4 GiB header saturation, and even-dimension padding (`pad=ceil(iw/2)*2:ceil(ih/2)*2`).
- **Important EOF Invariant (`main.rs`):** `avi_writer.finish().map(|_| ())` explicitly drops `BufWriter<ChildStdin>` **before** `ff_proc.finish()` waits on FFmpeg, guaranteeing clean stdin EOF with zero deadlock.

### Zero-Crate Multi-Format WAV Decoder & Sidechain Ducking (`wav.rs` + `audio.rs`)
- Decodes PCM `8`/`16`/`24`/`32`-bit LE, IEEE float `32`/`64`-bit LE, and `WAVE_FORMAT_EXTENSIBLE`.
- Linear resampling interpolation + `40 ms` cosine boundary fades prevent clicks/pops.
- Three `AudioMode` variants:
  - `mix`: smooth `80 ms` sidechain ducking attenuates the procedural Cmaj9 bed to `0.18` whenever input WAV audio is active.
  - `passthrough`: unity-gain WAV playback with zero synth bleed.
  - `synth`: pure procedural DSP bed only.

---

## 2. Audio-First Cinema & Local 2.5D Engine (Profiles 2 & 3)

Profiles 2 & 3 flip traditional slide rendering on its head: **audio is synthesized FIRST** so every shot's exact frame count matches the actor's spoken cadence, pauses, and breath marks.

```mermaid
sequenceDiagram
    participant UI as Studio Browser UI
    participant Srv as studio_server.py
    participant IR as story_ir.py
    participant TTS as voice_engine.py (or Provider)
    participant Mix as FFmpeg Audio Master
    participant Comp as 3-Plane 2.5D / Provider Video
    participant Probe as ffprobe Verifier

    UI->>Srv: POST /api/story/render (StoryIR + project_id)
    Srv->>IR: compile_story_to_ir() + seed_hash
    loop For each dialogue shot
        Srv->>TTS: synthesize_dialogue_wav() -> 48 kHz WAV
        TTS-->>Srv: exact duration_s + per-frame RMS envelope
        Note over Srv: Shot duration = max(2.2, 0.45 + speech_dur + 0.55)
    end
    Srv->>Mix: Dialogue stems (adelay) + sidechaincompress score/synth bed
    Mix-->>Srv: master_audio.wav (48 kHz stereo PCM16)
    Srv->>Comp: Stream RGB24 frames (or normalize remote MP4 clips)
    Comp->>Probe: verify_compressed_media(W, H, frames, fps)
    Probe-->>Srv: codec, duration, av_sync_ms
    Srv->>Srv: _atomic_move_file() (same-drive EXDEV-safe)
    Srv-->>UI: Completed job + media_url + keyframes + Project History update
```

### Mathematical Model of the 3-Plane Local 2.5D Compositor

Given normalized shot progress $u = \frac{f}{N - 1} \in [0, 1]$, eased progress $e = 3u^2 - 2u^3$, global time $t_g$, and per-frame normalized speech amplitude $\text{rms}(f) \in [0, 1]$:

| Layer | Overscan / Scale | Parallax Multiplier | Dynamic Animation |
| :--- | :--- | :---: | :--- |
| **Plane 0: Environment Backdrop** | `1.28×` canvas | `1.0×` | Multi-stop gradient + optional defocused protagonist ambient bleed + sun/moon glow + light shafts + dual silhouette ridges |
| **Plane 1: Protagonist Hero Plate** | Aspect-fitted to `0.78 × H` | `1.35×` | Soft feathered matte (opaque) or directional rim glow (RGBA cutout) + breathing $\sin(2.8 t_g) \cdot 0.008$ + voice-locked lift & brightness pulse (`+14%` in `dialogue_cutout`) |
| **Plane 2: Foreground Atmosphere** | `1.0×` canvas | `1.75×` | Seeded drifting fireflies / golden dust motes / slanted rain streaks + opening title fade (`1.8s`) + timed wrapped subtitles + `6%` letterbox (Profile 3) + radial vignette |

### True `On-Twos` Stepped Cel Optimization
When `animation_style == "on_twos_cel"`, even frames (`lf % 2 == 0`) run the full 3-plane compositor and cache `raw_bytes`; odd frames re-emit the cached buffer straight to FFmpeg's stdin—achieving **authentic 12 fps hand-drawn animation inside a 24 fps master** at **~2× faster local render speed**.

---

> **Navigation:** [← 02 Tri-Profile Studio](02-Tri-Profile-Studio-Guide.md) · [04 — StoryIR & SceneIR Specification →](04-StoryIR-and-SceneIR-Specification.md)
