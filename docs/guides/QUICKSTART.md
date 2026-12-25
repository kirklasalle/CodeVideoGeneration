# Quick Start Guide: Zero to HD Pure-Code Video

> **Navigation:** [README](../../README.md) · [Lab README](../../lab/README.md) · [API Reference](../API_REFERENCE.md) · [Troubleshooting](TROUBLESHOOTING_AND_FAQ.md)

Get a crisp, beat-synchronized, motion-blurred HD video playing locally in **under 60 seconds**—with **zero `pip` installs, zero crates, and no `ffmpeg` required**.

---

## 1. Prerequisites

Check what is installed on your machine (Windows PowerShell):

```powershell
python --version   # Python 3.10+ (tested on 3.15.3)
rustc --version    # Optional for native Rust HD engine (tested on 1.100.1)
cargo --version
```

---

## 2. Launch the Local Web Studio (Easiest!)

Open the clean, resizable, **Dark/Light** 4-step Web Studio in your browser (zero `npm` install, zero GPU VRAM stolen from `qwen3-vl:2b`):

```powershell
python lab\studio_server.py
```

Drag-and-drop any files (or click **Load Sample Pack (4)**), pick a preset, click **Compile & Render Video**, inspect act keyframes, and run your local VLM Visual Critic—all from `http://127.0.0.1:8765`.

---

## 3. CLI Option A — Native Rust HD Master (Fastest)

From the repository root (`d:\Projects\CodeVideoGeneration`):

```powershell
# 1. Compile release binary with LTO (0 external crates, ~6 seconds)
cargo build --release --manifest-path lab\rust_engine\Cargo.toml

# 2. Render 640x360 @ 30 fps, 4.0s, 4x shutter-angle blur, stereo 48 kHz PCM
.\lab\rust_engine\target\release\pure_code_video_rs.exe `
  --width 640 --height 360 --fps 30 --duration 4.0 --samples 4 `
  --output lab\output\pure_code_demo.avi --check-determinism

# 3. Verify RIFF/AVI binary structure, A/V sync & idx1 table
python lab\verify_avi.py lab\output\pure_code_demo.avi --no-python-recheck
```

Expected output:
- Renders in **~3.9s (30.8 fps)** on 4 CPU cores → `lab\output\pure_code_demo.avi` (`79.84 MB`).
- `Determinism [Rust]: frames [73, 11, 73] re-rendered out of order -> BIT-EXACT MATCH`
- `A/V sync diff: 0.0000 ms` · `ALL CHECKS PASSED`.

### Try 720p HD!

```powershell
.\lab\rust_engine\target\release\pure_code_video_rs.exe `
  --width 1280 --height 720 --fps 30 --duration 3.0 --samples 2 `
  --output lab\output\pure_code_720p.avi --check-determinism
```

---

## 4. CLI Option B — Factored Python Reference Engine (Stdlib Only)

```powershell
# 1. Render 320x180 @ 24 fps, 2.0s, stereo 48 kHz PCM using 4 parallel processes
python lab\pure_code_video.py `
  --width 320 --height 180 --fps 24 --duration 2.0 --workers 4 `
  --output lab\output\pure_code_demo_py.avi

# 2. Verify container + out-of-order Python bit-exact frame determinism
python lab\verify_avi.py lab\output\pure_code_demo_py.avi
```

Expected output:
- Renders in **~4.9s (9.9 fps)** → `lab\output\pure_code_demo_py.avi` (`8.28 MB`).
- `Determinism: Frames [41, 7, 41] re-rendered out of order -> BIT-EXACT MATCH`
- `ALL CHECKS PASSED`.

*(On macOS/Linux bash, replace backslashes `\` with `/`, PowerShell line continuations `` ` `` with `\`, and omit the `.exe` suffix on `pure_code_video_rs`.)*

---

## 5. Playback

Open `lab/output/pure_code_demo.avi` directly in:
- **VLC Media Player** (best cross-platform playback)
- **mpv** (`mpv lab/output/pure_code_demo.avi`)
- **Windows Media Player / Movies & TV**

---

## 6. Direct Compressed MP4 / AV1 Export (`v0.6.0`, Zero Intermediate AVI)

FFmpeg 9.1 is installed at `G:\Program Files\FFmpeg\bin` (on User `PATH`). Passing an `.mp4` or `.mkv` output path (or `--pipe-ffmpeg`) streams raw frames and PCM audio **directly into FFmpeg** with zero uncompressed AVI bytes written to disk (~98% smaller):

```powershell
# Rust HD direct to H.264 MP4 (auto-probes h264_nvenc, falls back cleanly to libx264)
.\lab\rust_engine\target\release\pure_code_video_rs.exe `
  --width 640 --height 360 --fps 30 --duration 4.0 --samples 4 `
  --output lab\output\pure_code_demo.mp4 --check-determinism

# Universal Artifact Compiler with WAV audio ducked mix -> MP4
python lab\artifact_to_video.py PRD.md path\to\clip.wav `
  --pipe-ffmpeg --audio-mode mix `
  --output lab\output\artifacts_compiled.mp4 --check-determinism

# 10-bit AV1 MKV (royalty-free, preserves smooth dark gradients)
python lab\artifact_to_video.py PRD.md `
  --pipe-ffmpeg --ffmpeg-codec libsvtav1 `
  --output lab\output\artifacts_compiled.mkv
```

---

## 7. Next Steps

- Customize geometry, physics & audio → [SCENE_AUTHORING_GUIDE.md](SCENE_AUTHORING_GUIDE.md)
- Master visual/audio quality → [CLEANING_PASS_AND_QUALITY_GUIDE.md](CLEANING_PASS_AND_QUALITY_GUIDE.md)
- Benchmark & verify changes → [BENCHMARKING_AND_VERIFICATION_GUIDE.md](BENCHMARKING_AND_VERIFICATION_GUIDE.md)
- Study the theory → [Part I: First Principles](../01-first-principles-of-digital-video.md)
