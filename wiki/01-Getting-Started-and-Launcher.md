# 01 — Getting Started & Launcher

> **Navigation:** [Home](Home.md) · **01 Getting Started** · [02 Tri-Profile Studio →](02-Tri-Profile-Studio-Guide.md)

This chapter covers everything needed to install, verify, launch, and troubleshoot **CodeVideoGeneration (`v0.8.5`)**—from zero-cost local rendering on a **4 GB GTX 1050 Ti** all the way up to **Google Colab Pro (`L4`/`A100`)**.

---

## 1. System Prerequisites & Hardware Tiers

CodeVideoGeneration is engineered to run gracefully across dramatically different hardware profiles without forcing heavy local ML installs on Python `3.15`.

| Tier | Hardware Example | What Runs | Recommended Setup |
| :--- | :--- | :--- | :--- |
| **Core Pure-Code** | Any CPU (2+ cores, 4 GB RAM) | Profile 1 (`Animated Slides`), Python & Rust engines, `verify_avi.py` | Python 3.10+ (tested on `3.15.3`), Rust toolchain (optional prebuilt binary included) |
| **Local Default** | 4-Core CPU + `GTX 1050 Ti (4 GB)` | **Everything above** + Profile 2 (`2D Animation` Local 2.5D & On-Twos Cel) + Profile 3 Voiced Previz + `local_sapi` TTS + FFmpeg MP4/MKV + `qwen3-vl:2b` Critic | Add Pillow (`PIL`) + portable FFmpeg `9.1` (`G:\Program Files\FFmpeg\bin` or `PATH`) + optional Ollama |
| **Colab Pro Burst** | Google Colab `L4 (24 GB)` / `A100 (40–80 GB)` | Open-weight Flux/SDXL keyframes, LTX-Video I2V, Chatterbox zero-shot `.wav` voice cloning | Open [cvg_gpu_worker.ipynb](../lab/colab/cvg_gpu_worker.ipynb) and paste URL + Bearer token into Step 2 |
| **Cloud Frontier** | Any PC + Internet | Google Gemini / Veo native audio-video cinema, fal.ai Flux Kontext / Wan I2V / LatentSync | Configure `GEMINI_API_KEY` or `FAL_KEY` in Step 2 (stored locally in gitignored `_secrets/`) |

> **Important Windows Disk Note:** Keep all large outputs and projects on your high-capacity data drive (`D:` or `G:`). Beginning in `v0.7.1`, CVG places all temporary synthesis WAV stems and FFmpeg encode buffers right inside `output_path.parent` (e.g., `D:\Projects\CodeVideoGeneration\lab\output\.cvg_cinema_*`), keeping `C:` clean and eliminating cross-drive `[WinError 17]` errors.

---

## 2. Launching with `start_cvg.bat`

The root launcher [start_cvg.bat](../start_cvg.bat) is a pure-ASCII, `CRLF`-enforced Windows `cmd.exe` script (protected by [.gitattributes](../.gitattributes) `*.bat text eol=crlf`). Double-click it in Explorer or run it from a terminal.

### The 8-Point Preflight Checklist

Every launch executes 8 automated diagnostics before displaying the menu:

| Step | Check | What It Verifies | Status Levels |
| :-: | :--- | :--- | :--- |
| `[1/8]` | **Python 3 Runtime** | `python --version` confirms Python 3.x is on `PATH`. | `OK` / `FAIL` (fatal) |
| `[2/8]` | **Pillow (`PIL`)** | Confirms `import PIL` and prints version (required for Local 2.5D & PNG keyframes). | `OK` / `WARN` |
| `[3/8]` | **FFmpeg & `ffprobe`** | Probes `PATH`; if missing, automatically prepends `G:\Program Files\FFmpeg\bin` into the session `PATH`. | `OK` / `WARN` |
| `[4/8]` | **Native Rust HD Binary** | Verifies `lab\rust_engine\target\release\pure_code_video_rs.exe` exists and checks `cargo` availability. | `OK` / `WARN` |
| `[5/8]` | **GPU Telemetry** | Runs `nvidia-smi --query-gpu=name,memory.total` (comma/equals safely escaped for `cmd.exe`). | `OK` / `INFO` (CPU mode) |
| `[6/8]` | **Local Voice Engine** | Probes Windows `.NET System.Speech.Synthesis.SpeechSynthesizer` voices via `voice_engine.py`. | `OK` / `INFO` (fallback cadence) |
| `[7/8]` | **Optional Local VLMs** | Probes `Ollama (:11434)` and `llama.cpp (:8080)` without failing preflight if offline. | `INFO` |
| `[8/8]` | **Studio Port `8765`** | Checks `netstat -ano -p TCP` strictly for `LISTENING` (ignoring `TIME_WAIT`) and captures `PID` if occupied. | `OK` / `WARN` |

### Non-Interactive Preflight Mode

```powershell
cmd /c start_cvg.bat --preflight
# Exits 0 on pass/warnings, 1 if Python 3 is missing.
```

### Interactive Menu Reference

| Option | Action | Details |
| :---: | :--- | :--- |
| **`[1]`** | **Start CodeVideo Studio (Default)** | Launches `lab\studio_server.py --port 8765` and opens your browser. If an old `python.exe` server is holding `:8765`, prompts cleanly before stopping it. |
| **`[2]`** | **Start Studio (Custom Options)** | Lets you choose a custom port, add an extra `--allow-dir` folder for local path ingestion, and toggle `--no-open`. |
| **`[3]`** | **Compile Artifacts via CLI** | Prompts for input path (`PRD.md`) and output path (`lab\output\cli_film.mp4`) and runs `artifact_to_video.py --check-determinism`. |
| **`[4]`** | **Run Full Verification Suite** | Executes `cargo test`, `lab\test_studio_api.py`, and `lab\vlm_benchmark_and_critic.py --self-test-protocol`. |
| **`[5]`** | **Build / Rebuild Rust HD Engine** | Runs `cargo build --release --manifest-path lab\rust_engine\Cargo.toml`. |
| **`[6]`** | **Open Output Folder** | Opens `lab\output` in Windows Explorer. |
| **`[7]`** | **Re-run Preflight Checks** | Refreshes all 8 checks (useful right after starting Ollama or freeing port `8765`). |
| **`[8]`** | **View Recent Trace Log** | Tails the last 40 lines of `lab\output\_logs\cvg_trace.log`. |
| **`[0]`** | **Exit** | Exits cleanly with code `0`. |

---

## 3. Your First 3 Films in 5 Minutes

### Film 1 — Animated Slides (Profile 1, Pure Code)
1. Launch Studio (`start_cvg.bat` → `[1]`).
2. Keep the top profile tab on **`Animated Slides`**.
3. Click **`Load Sample Pack (4)`** (loads `PRD.md`, `scene.rs`, `video_benchmarks.csv`, and `pipeline_spec.json`).
4. Step 2: leave `MP4 — H.264` selected and click **`Next: Compile & Render →`**.
5. Click **`Compile & Render Video`**. The zero-crate Rust engine renders, verifies `0.0000 ms` A/V sync, extracts keyframes, and loads inline playback in Step 4.

### Film 2 — *Lantern Valley Crossing* (Profile 2, Local 2.5D Default)
1. Click the top profile tab **`2D Animation (Local 2.5D)`**.
2. Click **`Load Demo Story`** (pre-fills title, lead character *Aria*, bright adventurer voice, golden-hour bridge action, and 2 spoken lines).
3. *(Optional)* Upload any PNG/JPG protagonist portrait—transparent RGBA cutouts get directional rim lighting, and opaque portraits get soft feathered cinema mattes automatically.
4. Step 2: keep **Compute Backend** on **`Local PC — 2.5D Production & Local Voice (Default)`**, pick any of the **6 Image Styles** (default: *Classic Cel / Don Bluth*) and **4 Animation Styles** (default: *2.5D Camera & Depth Parallax*, or try *Classic On-Twos Cel 12 fps*).
5. Step 3: click **`Compile & Render Video`**. CVG synthesizes real spoken audio **first**, locks shot durations to speech length, streams 3-plane parallax frames directly to FFmpeg, masters sidechain-ducked background music, verifies via `ffprobe`, and opens inline MP4 playback with sound!

### Film 3 — Photorealistic Previz (Profile 3, True Video Production)
1. Click **`+ New`** in the Project Strip → pick template **`Cinema Short (True Video)`** → click **`Create`**.
2. Upload a real-world protagonist photo and type your scene description + dialogue.
3. With **Local PC** selected, CVG renders a widescreen letterboxed, voiced 2.5D previz cut immediately for `$0.00` so you can verify pacing and voice delivery before connecting **Google Colab Pro** or **Cloud APIs** (see [Chapter 06](06-Compute-Backends-and-Colab-Pro.md)).

---

## 4. Troubleshooting Guide

| Symptom | Root Cause | Fix |
| :--- | :--- | :--- |
| Double-clicking `start_cvg.bat` flashes & closes when pressing `1` | Bare Unix `LF` line endings break `cmd.exe` `goto` labels. | Fixed in `v0.8.5` (`343 CRLF / 0 LF`) and locked by `.gitattributes`. If re-saved by an editor as `LF`, convert back to `CRLF`. |
| `[WinError 17] The system cannot move the file to a different disk drive` | Temp dir on `C:` moved via `os.replace()` to `D:`. | Fixed in `v0.7.1`: temp dirs now live inside `output_path.parent` with an `EXDEV`/WinError 17 copy-and-replace fallback. |
| Port `8765` already in use | An older `studio_server.py` instance is still running. | Use `start_cvg.bat` option `[1]` and confirm stopping the listed `python.exe` PID, or pick option `[2]` with port `8766`. |
| `h264_nvenc` unavailable on GTX 1050 Ti | FFmpeg `9.1` requires NVENC API `13.1` (driver `610+`); Pascal driver `582.78` supports API `13.0`. | Normal and handled automatically—`--ffmpeg-codec auto` falls back cleanly to `libx264`. |
| `Unknown encoder 'libsvtav1'` | Gyan FFmpeg `essentials` build ships `libaom-av1` rather than `libsvtav1`. | Handled automatically in `ffmpeg.rs` and `ffmpeg_pipe.py` via `libsvtav1 → libaom-av1` fallback. |
| `Local SAPI` voice unavailable (Linux/macOS) | `System.Speech` is Windows-only. | Automatic fallback generates deterministic formant-modulated cadence WAVs locally; use Colab/Cloud TTS for full neural voices. |
| Local VLM critic fails to connect | Neither Ollama (`:11434`) nor `llama-server` (`:8080`) is running. | Start Ollama (`ollama serve`) with `qwen3-vl:2b`, then click **Refresh Servers** in Step 2. |

---

> **Navigation:** [← Home](Home.md) · [02 — Tri-Profile Studio Guide →](02-Tri-Profile-Studio-Guide.md)
