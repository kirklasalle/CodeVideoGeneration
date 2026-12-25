# Troubleshooting & Technical FAQ

> **Navigation:** [README](../../README.md) · [Quick Start](QUICKSTART.md) · [Glossary](../GLOSSARY.md) · [Part III: Code vs. Neural](../03-code-vs-neural-llm-video-generation.md)

---

## Part A: Troubleshooting

### 1. My `.avi` file is huge (`~80 MB` for 4 seconds). Is something wrong?
No—that is expected for **uncompressed `BGR24` video** (`640 × 360 × 3 bytes × 120 frames = 82.9 MB` raw, ~79.8 MiB + stereo PCM). Uncompressed AVI is used intentionally so the lab needs **zero external codecs or `ffmpeg`**. Once FFmpeg is installed, transcoding to H.264/AV1 shrinks it by **~98%** (`~1–2 MB`).

### 2. A media player refuses to play or seek the `.avi`.
- Use **VLC** or **mpv**, which handle `BI_RGB` uncompressed bottom-up `BGR24` + `WAVE_FORMAT_PCM` flawlessly.
- Run `python lab\verify_avi.py <path> --no-python-recheck` to confirm `idx1` entries and RIFF size match byte-for-byte.

### 3. `verify_avi.py` fails with `Frame X bytes differ from stored AVI payload!`
Two common causes:
- **You passed a Rust-rendered AVI without `--no-python-recheck`.** Python uses `f64` + 4096-entry sRGB LUT while Rust uses `f32` + direct `powf`, causing harmless $\pm 1$ LSB differences across languages. Use `--no-python-recheck` for Rust AVIs and `--check-determinism` inside Rust itself.
- **You rendered Python with `--motion-blur-samples N` (N > 1)** and forgot to pass `--samples N` to `verify_avi.py`.

### 4. Windows `ProcessPoolExecutor` crashes or hangs with `--workers > 1`
Windows uses `spawn` (not `fork`). Ensure any custom worker function is defined at **module top-level** (never a lambda or nested closure) and entry code stays wrapped in `if __name__ == "__main__":`.

### 5. `python` fails with `ModuleNotFoundError: No module named 'engine'`
Run `python lab\pure_code_video.py` directly (the script automatically inserts `lab/` onto `sys.path`). When importing manually, add `lab` to `PYTHONPATH` or run from inside `lab/`.

### 6. Thin colored text looks blurry after transcoding to `.mp4`
That is **`4:2:0` chroma subsampling** (see [Part I §3](../01-first-principles-of-digital-video.md#chroma-subsampling-pitfalls-for-code-generated-video)). Fixes: increase luminance contrast, avoid 1px saturated strokes, or encode masters in `4:4:4` (`-pix_fmt yuv444p` / `ProRes 4444`).

---

## Part B: Strategic FAQ (Pure Code vs. Video Generation LLMs)

### Q1: Will Video Generation LLMs make pure-code video engines obsolete?
No. Neural diffusion models (DiT) and pure code occupy **complementary niches**. Neural models excel at photorealistic lighting, organic motion, and open-world b-roll, but struggle with bit-exact reproducibility, exact text/equations, real-time data binding, and unit economics (`\$1.80–\$24.00+/min` raw vs. `\$0.01–\$0.05/min` serverless code). The winning production architecture is **neuro-symbolic**: LLMs write/orchestrate code, neural models supply optional b-roll, and deterministic code owns layout, text, data, timing, and final muxing.

### Q2: Should I learn Manim, Remotion, Revideo, or Rust `wgpu` first?
- **Math / STEM explainers:** Start with **ManimCE** (Python, MIT) or **Revideo** (TS, MIT).
- **UI / SaaS / marketing automation:** **Remotion** (free for individuals / teams ≤3) or **Revideo** (MIT).
- **High-throughput custom video engines / infrastructure:** **Rust + `wgpu` + Skia/Vello + `libav`/NVENC**.
- **True first-principles mastery:** Run and extend this repo's `lab/engine/` and `lab/rust_engine/` first!

### Q3: Why build a custom Rust engine instead of piping pixels to FFmpeg?
For low-volume scripts, piping frames into FFmpeg CLI is great. For **high-volume cloud rendering** (`1080p`/`4K` at `60+ fps`), eliminating CPU↔GPU round-trips by keeping decoded `NVDEC` frames, `wgpu`/Skia compositing, and `av1_nvenc` hardware encoding **entirely inside GPU VRAM** yields orders-of-magnitude lower cost and latency.

### Q4: How do I handle variable-length scripts or avoid overlapping text in LLM-generated videos?
Use **two defenses**: (1) a constraint layout engine (**Taffy** or **Yoga**) plus a **symbol ledger** (see *LLM2Manim*, 2026) so elements reflow dynamically instead of using hardcoded `(x, y)` coordinates, and (2) an automated **compile + bounding-box collision / VLM visual critic loop** on preview keyframes before committing to the full-resolution render.
