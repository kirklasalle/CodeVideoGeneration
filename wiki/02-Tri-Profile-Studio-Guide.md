# 02 — Tri-Profile Studio Guide

> **Navigation:** [← 01 Getting Started](01-Getting-Started-and-Launcher.md) · **02 Tri-Profile Studio** · [03 System Architecture →](03-System-Architecture-and-Engines.md)

**CodeVideo Studio (`v0.8.5`)** is a zero-dependency local web application (pure ES Modules, strict CSP, zero `.innerHTML`, Dark/Light theme, `S`/`M`/`L` scale toggle, draggable/keyboard-accessible split-pane resizer) organized around **three distinct production profiles**.

---

## Real Studio Screenshot

![CodeVideo Studio Interface Screenshot](../docs/screencapture/cvg_01.png)

*CodeVideo Studio running locally at `http://127.0.0.1:8765`, showing the Keyframe Filmstrip, Local 4 GB VLM Visual Critic, Inline Video Preview, and Right Keyframe Inspector with live GPU telemetry (`GTX 1050 Ti · 4096 MiB`).*

---

## Profile Comparison Matrix

| Feature | Profile 1: `Animated Slides` | Profile 2: `2D Animation` | Profile 3: `True Video Production` |
| :--- | :--- | :--- | :--- |
| **Best For** | Tech decks, code reviews, CSV/JSON metrics, docs, WAV visualizers | Stylized storytelling, fantasy/kids shorts (e.g., *Sir Mouse-A-Lot*), illustrated explainers | Real-world cinema from 1 protagonist image + story/action + dialogue |
| **Primary Engine** | Zero-crate Rust HD (`ir_scene.rs`) + FFmpeg pipe | Local 2.5D Multi-Plane (`cinema_assembler.py`) or Remote I2V | Local Voiced 2.5D Previz (default) or Colab/Veo/fal.ai Photorealistic I2V |
| **IR Schema** | `cvg.scene_ir` (`v0.6.0`) | `cvg.story_ir/v1` | `cvg.story_ir/v1` |
| **Audio Pipeline** | Procedural Cmaj9 synth + `wav.rs` mix/passthrough | Audio-first TTS (`local_sapi` / cloning) + sidechain-ducked score | Audio-first TTS / Joint Audio-Video DiT + sidechain-ducked score |
| **Output Formats** | `MP4 H.264`, `MP4 HEVC`, `MKV AV1`, `AVI Raw` | `MP4 H.264`, `MP4 HEVC`, `MKV AV1` | `MP4 H.264`, `MP4 HEVC`, `MKV AV1` |
| **Default Cost** | **\$0.00** (100% local) | **\$0.00** (100% local) | **\$0.00** local previz · optional GPU burst |

---

## Profile 1 — Animated Slides (`slides`)

Turn any file—or entire folder—into a crisp, deterministic, multi-act HD presentation film:

1. **Auto-Classified Artifact Frontends (`lab/engine/artifacts.py`):**
   - `document` (`.md`, `.txt`, `.rst`): extracts headings, word/line/section counts, and outline weight bar.
   - `code` (`.py`, `.rs`, `.js`, `.ts`, `.c`, `.cpp`, `.go`, `.java`, etc.): extracts language metrics, function/class counts, comment density, and syntax distribution.
   - `data` (`.csv`, `.tsv`, `.json`): parses tabular/numeric fields (handling negative values cleanly via signed bar charts).
   - `audio` (`.wav`): extracts RMS waveform envelope AND feeds the real audio directly into `wav.rs` (`mix`, `passthrough`, or `synth`).
   - `image` (`.png`, `.jpg`, `.webp`, `.bmp`): builds 16-bin luminance histogram + optional local VLM caption (`Ollama` / `llama.cpp`).
   - `binary` (universal fallback): computes exact Shannon entropy (`0.00–8.00 bits/byte`) and 16-bin byte frequency spectrum.
2. **Controls in Step 2:** Title, resolution preset (`360p Fast`, `480p`, `720p HD`, `9:16 Vertical`), FPS (`24`/`30`/`60`), shutter blur (`1×`/`2×`/`4×`), seconds/act slider, output codec, WAV audio mode, optional 4 GB VLM settings, and an inline **Canonical Scene IR JSON Editor**.

---

## Profile 2 — 2D Animation (`animation_2d` · Local 2.5D Default)

Built specifically for stylized character storytelling—from *Sir Mouse-A-Lot* adventures to botanical watercolor shorts—with **Local 2.5D Animation running completely offline by default**.

### Live 6-Style 2D Visual Matrix

All six thumbnails below were rendered **directly by `lab/engine/cinema_assembler.py`** using the exact preset palettes, saturation, contrast, ink-edge masks, and cel posterization levels shipped in `v0.8.5`:

![Profile 2 Curated 2D Image Style Matrix](assets/style_matrix_2d.png)

| Style ID | Name | Visual Treatment | Default Env Pairing |
| :--- | :--- | :--- | :--- |
| `don_bluth_cel` | **Classic Cel / Don Bluth** *(Default)* | Rich emerald/amber warmth, `1.24×` sat, `1.14×` contrast, `0.30` ink-edge accent | Forest / Bridge |
| `ghibli_watercolor` | **Botanical Watercolor** | Luminous airy washes, warm sunlit glow, gentle `0.12` contour edges | Meadow / Sunset |
| `cinema_anime` | **Modern Cinema Anime** | Crisp `1.20×` contrast, cyan-magenta atmospheric rim light, `0.36` linework | Night / City |
| `graphic_novel` | **Graphic Novel / Ink & Wash** | `4`-level cel posterization, bold `0.65` dark ink edges, moody chiaroscuro | Castle / Rain |
| `storybook_gouache` | **Storybook Gouache** | Matte ochre & forest tones, tactile painterly softness, `0.18` grain | Forest / Hearth |
| `editorial_vector` | **Clean Editorial Vector** | `3`-level flat geometric color planes, crisp teal/sky accents, zero grain | Ocean / Modern |

### 4 Curated Animation Styles

| Style ID | Label | Local PC Behavior | GPU Backend Behavior |
| :--- | :--- | :--- | :--- |
| `parallax_25d` | **2.5D Camera & Depth Parallax** *(Default)* | Smooth `24 fps` 3-plane parallax (`1.0×` backdrop, `1.35×` hero, `1.75×` particles) | Remote keyframe + I2V motion |
| `on_twos_cel` | **Classic On-Twos Cel (12 fps)** | Authentic stepped `12 fps` hand-drawn cadence inside a `24 fps` container (**2× faster local encode!**) | Stepped I2V or Local On-Twos |
| `dialogue_cutout` | **Audio-Driven Dialogue Acting** | Boosted speech-RMS breathing lift, warm illumination pulse, and live vocal activity bar | Audio-driven acting / lip-sync |
| `generative_2d_i2v` | **Full 2D Generative Motion (I2V)** | Automatically falls back cleanly to `parallax_25d` when backend is `local` | Full Diffusion Transformer I2V (`LTX-Video` / `Wan` / `Veo`) |

---

## Profile 3 — True Video Production (`video_production`)

Designed around the single-protagonist cinema workflow: **1 Reference Image + Written Story/Action + Spoken Dialogue → Multi-Shot Voiced Cinema**.

- **4 Cinema Looks:** `natural_35mm` *(Default)*, `golden_hour`, `moody_anamorphic`, `documentary_real` — paired with subtle widescreen letterbox bars (`6%` top/bottom).
- **Local PC Default (Voiced Previz):** Renders a full widescreen, voiced, music-ducked 2.5D previz film locally so you lock script pacing, camera cuts, and voice performance for **\$0.00** before running paid or Colab GPU renders.
- **Upgrade Path:** Switch **Compute Backend** in Step 2 to **`colab`**, **`remote`**, **`cloud_google`**, or **`cloud_fal`** to synthesize real keyframes, photorealistic I2V shots, and neural voice cloning through the exact same `StoryIR` timeline.

---

## Dual-Route Lip-Sync Architecture

Traditional 68-landmark human face lip-syncers break badly on animal muzzles, whiskers, and stylized creatures (like *Sir Mouse-A-Lot*). CVG solves this deterministically inside `story_ir.resolve_lipsync_route(species_type, lipsync_mode)`:

```mermaid
flowchart LR
    Char["Protagonist Character\n(species_type + lipsync_mode)"] --> Gate{"lipsync_mode == 'auto'?"}
    Gate -- "human_driver" --> HD["Human Facial Driver Route\n(LatentSync / Hallo3 / OmniHuman)"]
    Gate -- "joint_audio_video" --> JAV["Joint Audio-Video DiT Route\n(Veo 3.1 / Kling / Wan-S2V / Hedra)"]
    Gate -- "auto" --> Species{"species_type?"}
    Species -- "'human'" --> HD
    Species -- "'anthropomorphic'\nor 'animal'" --> JAV
```

---

## Keyboard Shortcuts & Accessibility

| Shortcut | Action |
| :--- | :--- |
| **`Alt + 1` .. `Alt + 4`** | Jump directly to Steps 1–4 |
| **`Ctrl + S` / `Cmd + S`** | Save active project immediately (durable asset promotion) |
| **`Escape`** | Close the slide-over Project Hub Drawer |
| **`←` / `→` (on resizer)** | Resize right inspector pane via keyboard (double-click to reset) |
| **Topbar `S` / `M` / `L`** | Switch global font & UI scale (`12.5px` / `14px` / `16px`) |
| **Topbar `☀` / `☾`** | Toggle Dark / Light WCAG AA theme |

---

> **Navigation:** [← 01 Getting Started](01-Getting-Started-and-Launcher.md) · [03 — System Architecture & Engines →](03-System-Architecture-and-Engines.md)
