# Contributing & Extension Guide

Thank you for contributing research notes, procedural scenes, DSP instruments, or engine optimizations to **CodeVideoGeneration**.

---

## 1. Core Principles

1. **Zero Dependencies in `lab/`:** Keep `lab/engine/` strictly Python 3 standard library and `lab/rust_engine/` strictly Rust `std` (zero crates in `Cargo.toml`). Future GPU/codec experiments (`wgpu`, `libav`) belong in separate opt-in crates or `experiments/` directories.
2. **Preserve Frame-Purity:** Every scene evaluator must be a pure function of `(t, duration, width, height)` with no hidden global mutable state or unseeded randomness (`Math.random()` / `random.random()`).
3. **Python ↔ Rust Parity:** When changing core visual math, color pipelines, scene constants, or binary AVI headers, update **both** `lab/engine/` and `lab/rust_engine/src/` so they remain structurally mirrored.
4. **Verify Before Declaring Done:** Every code or doc change must pass the verification gates below.

---

## 2. Adding a New Feature

- **New SDF primitive:** Add to both `lab/engine/sdf.py` and `lab/rust_engine/src/sdf.rs`, export in `lab/engine/__init__.py`, and document the signature in [docs/API_REFERENCE.md](docs/API_REFERENCE.md).
- **New scene / effect:** Follow [docs/guides/SCENE_AUTHORING_GUIDE.md](docs/guides/SCENE_AUTHORING_GUIDE.md). Always operate in linear light (`LinearFrameBuffer`) and use compact smooth-zero glow kernels (`smooth_glow_kernel`).
- **New research paper / framework entry:** Cite primary venues/dates in [docs/03-code-vs-neural-llm-video-generation.md](docs/03-code-vs-neural-llm-video-generation.md) and [docs/05-curriculum-research-agenda-and-roadmap.md](docs/05-curriculum-research-agenda-and-roadmap.md).

---

## 3. Documentation Standards

- **KaTeX Safety:** Always escape literal dollar prices in prose as `\$` (e.g., `\$0.01–\$0.05/min`). Inside backticks write `$` bare. Never leave two unescaped currency `$` signs in the same paragraph.
- **Mermaid Safety:** Always quote node labels containing parentheses, brackets, or colons (e.g., `A["NVENC (AV1)"]`).
- **Relative Links:** Use repo-relative links inside markdown files (`../README.md`, `docs/API_REFERENCE.md`, etc.) so links work seamlessly on GitHub and locally.
- **Changelog Entries:** Record meaningful changes under `[Unreleased]` in [CHANGELOG.md](CHANGELOG.md) following Keep a Changelog categories (`Added`, `Changed`, `Fixed`, `Removed`).

---

## 4. Mandatory Verification Checklist

Run these checks from `d:\Projects\CodeVideoGeneration` before committing:

```powershell
# 1. Rust compiles cleanly with zero warnings
cargo build --release --manifest-path lab\rust_engine\Cargo.toml

# 2. Rust HD render + bit-exact determinism + binary container check
.\lab\rust_engine\target\release\pure_code_video_rs.exe `
  --width 640 --height 360 --fps 30 --duration 4.0 --samples 4 `
  --output lab\output\pure_code_demo.avi --check-determinism
python lab\verify_avi.py lab\output\pure_code_demo.avi --no-python-recheck

# 3. Factored Python render + bit-exact out-of-order re-render check
python lab\pure_code_video.py --width 320 --height 180 --fps 24 --duration 2.0 --workers 4 `
  --output lab\output\pure_code_demo_py.avi
python lab\verify_avi.py lab\output\pure_code_demo_py.avi

# 4. Odd-width 4-byte stride padding check
python lab\pure_code_video.py --width 255 --height 144 --duration 0.25 --output lab\output\_tmp_odd.avi
python lab\verify_avi.py lab\output\_tmp_odd.avi
Remove-Item -ErrorAction SilentlyContinue lab\output\_tmp_odd.avi
```

For visual changes, also extract and inspect at least 3 keyframes (`start`, `mid`, `end`) following [docs/guides/CLEANING_PASS_AND_QUALITY_GUIDE.md](docs/guides/CLEANING_PASS_AND_QUALITY_GUIDE.md).
