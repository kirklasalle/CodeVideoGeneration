# Hands-On Lab: Factored Pure-Code Video Engines (Python & Rust)

This laboratory implements the theory in [Parts I–VI](../docs/01-first-principles-of-digital-video.md) with **zero external dependencies** across four integrated layers:

1. **`lab/engine/` + [pure_code_video.py](pure_code_video.py)** — Modular Python 3 stdlib engine with optional `ProcessPoolExecutor` parallelism, streaming RIFF/AVI output, and optional `--pipe-ffmpeg` compressed export.
2. **`lab/rust_engine/`** — Zero-crate native Rust (`std` only) multi-threaded streaming HD engine (`AviStreamWriter<W>`, `wav.rs` multi-format WAV mixer, `ffmpeg.rs` pipe, hardened JSON IR parser, 16 `#[test]` unit tests) rendering faster than real time (`640×360 @ 30 fps` with `4×` motion blur in ~3.25s on 4 CPU cores).
3. **`lab/artifact_to_video.py` + `lab/engine/artifacts.py` + `lab/engine/vision_llm.py`** — Universal Artifact-to-Scene-IR compiler (`document`, `code`, `data`, `audio` w/ WAV passthrough/ducking, `image`, `binary` fallback) with optional deterministic dual-backend local VLM enrichment (`Ollama` / `llama.cpp`, loopback-only SSRF guards).
4. **`lab/studio_server.py` + `lab/studio/`** — Hardened zero-dependency local 4-step Web Studio (`v0.6.0`: per-session CSRF token, `Host`/`Origin`/CSP checks, isolated uploads, safe DOM rendering, serialized atomic renders, inline MP4 `<video>` player, FFmpeg format/codec & WAV audio-mode selectors, and `mmap`+Pillow / FFmpeg keyframe extraction).

---

## Cleaning Pass Upgrades (v0.1 → v0.2)

Six root-cause visual and audio improvements were applied identically across both engines:

1. **Analytical Sub-Pixel Antialiased Grid:** Replaced hard binary thresholds with continuous `smoothstep` distance filtering (`aa = 0.75 px`) and a soft radial spotlight mask—eliminating crawling/flickering during drift.
2. **Compact $C^1$ Smooth-Zero Glow Kernel:** Multiplied exponential glow by $(1 - (d/R)^2)^2$ clamped to $d < R$, mathematically hitting exact `0.0` with zero slope before bounding-box edges—eliminating rectangular halo seams.
3. **Linear HDR Post-Processing Stage:** Radial vignette → **ACES Filmic tone mapping** (Narkowicz fit) → IEC 61966-2-1 linear→sRGB transfer → deterministic **Interleaved Gradient Noise (IGN) dithering** ($\pm 0.5 / 255$)—eliminating clipped additive highlights and 8-bit dark-gradient banding.
4. **Refined Composition, Lighting & Physics:** Non-singular spring intro (`0.18 + 0.82 * spring_damped`) with smooth fade-in/out; elevated orbital center (`0.46 * H`) with generous clearance above the bottom HUD; elliptical orbit path guides; tapering angular motion trails; pseudo-3D Lambertian + Blinn-Phong specular + Fresnel rim shading on SDF spheres; smoothly rotating beveled center emblem; and a refined progress pill with 120 BPM beat ticks and glowing playhead dot.
5. **$180^\circ$ Shutter-Angle Motion Blur:** Linear-light averaging of `S` sub-frame samples across `[t, t + 0.5 / fps]` before tone mapping (`S = 4` default in Rust HD master; configurable via `--samples` / `--motion-blur-samples`).
6. **Stereo 48 kHz Procedural DSP Audio:** Stereo-widened Cmaj9 pad (fundamental + gentle 2nd harmonic), orbital stereo shimmer tone, tight beat-locked sub-bass kick, cosine fade-in/out, and soft `tanh` mastering limiter.

---

## Factored Module Architecture

Both engines share the exact same 8-module decomposition:

| Responsibility | Python (`lab/engine/`) | Rust (`lab/rust_engine/src/`) |
| :--- | :--- | :--- |
| Math, easing, 2D rotation & spring ODE | `math_easing.py` | `math.rs` |
| sRGB ↔ linear, ACES Filmic, IGN dither | `color.py` | `color.rs` |
| Analytical 2D SDFs & $C^1$ glow kernel | `sdf.py` | `sdf.rs` |
| Linear HDR framebuffer & 4B row stride | `framebuffer.py` | `framebuffer.rs` |
| Vignette → ACES → sRGB → dither → BGR24 | `postprocess.py` | `postprocess.rs` |
| Frame-pure scene + shutter motion blur | `scene.py` | `scene.rs` |
| Stereo 48 kHz PCM beat-locked synth | `audio.py` | `audio.rs` |
| Binary RIFF/AVI 1.0 muxer (`idx1`) | `avi_muxer.py` | `avi.rs` |
| CLI & parallel frame dispatcher | [pure_code_video.py](pure_code_video.py) | `main.rs` |

Standalone verifier: [verify_avi.py](verify_avi.py) (supports mono/stereo 16-bit PCM, `idx1` verification, exact A/V sync checks, and optional Python out-of-order frame re-rendering).

---

## Quick Start & Verified Benchmarks

From `d:\Projects\CodeVideoGeneration`:

### 1. Native Rust HD Master (Zero Crates)

```powershell
# Build release binary (LTO enabled, 0 warnings)
cargo build --release --manifest-path lab\rust_engine\Cargo.toml

# Render 640x360 @ 30 fps, 4.0s, 4x motion blur, stereo 48 kHz PCM + determinism check
.\lab\rust_engine\target\release\pure_code_video_rs.exe `
  --width 640 --height 360 --fps 30 --duration 4.0 --samples 4 `
  --output lab\output\pure_code_demo.avi --check-determinism

# Verify RIFF/AVI container, stereo audio sync & idx1 table
python lab\verify_avi.py lab\output\pure_code_demo.avi --no-python-recheck
```

*Verified output:* **3.90s (30.8 fps)** → `79.84 MB`, `0.0000 ms` A/V sync diff, `240` `idx1` entries verified, frames `[73, 11, 73]` bit-exact match.

### 2. Factored Python Reference Engine (Stdlib Only)

```powershell
# Render 320x180 @ 24 fps, 2.0s, stereo 48 kHz PCM using 4 worker processes
python lab\pure_code_video.py --width 320 --height 180 --fps 24 --duration 2.0 --workers 4 `
  --output lab\output\pure_code_demo_py.avi

# Verify container + out-of-order Python bit-exact frame determinism
python lab\verify_avi.py lab\output\pure_code_demo_py.avi
```

*Verified output:* **4.86s (9.9 fps)** → `8.28 MB`, `0.0000 ms` A/V sync diff, `96` `idx1` entries verified, frames `[41, 7, 41]` bit-exact match.

---

## Playback & Optional Transcoding

Open `lab/output/pure_code_demo.avi` directly in VLC, mpv, or Windows Media Player. Once FFmpeg is installed, you can compress the uncompressed BGR24 master down by ~98% with minimal perceptual loss:

```powershell
# H.264 MP4 with faststart
ffmpeg -i lab\output\pure_code_demo.avi -c:v libx264 -crf 18 -pix_fmt yuv420p -c:a aac -b:a 192k -movflags +faststart lab\output\pure_code_demo.mp4

# AV1 MKV (10-bit royalty-free next-gen codec)
ffmpeg -i lab\output\pure_code_demo.avi -c:v libsvtav1 -crf 26 -pix_fmt yuv420p10le -c:a libopus lab\output\pure_code_demo.mkv
```
