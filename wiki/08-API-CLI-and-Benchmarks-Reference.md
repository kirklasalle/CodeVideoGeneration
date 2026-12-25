# 08 — API, CLI & Benchmarks Reference

> **Navigation:** [← 07 Observability & Security](07-Observability-Tracing-and-Security.md) · **08 API, CLI & Benchmarks** · [Home →](Home.md)

Complete technical reference covering verified performance benchmarks, every HTTP REST endpoint on `studio_server.py`, all CLI tools, and the full release progression from `v0.1.0` to `v1.0.0`.

---

## Verified Performance & Compression Benchmarks

![Verified Engine Throughput & Direct-Pipe Compression Benchmarks](assets/chart_benchmarks.png)

| Engine / Mode | Resolution & Settings | Measured Speed | Output Size & Sync |
| :--- | :--- | :---: | :--- |
| Python Reference (`lab/engine/`) | `320×180`, `1×` sharp | `~10.0 fps` | Uncompressed AVI · `0.0000 ms` drift |
| Rust HD Engine (`pure_code_video_rs.exe`) | `640×360`, `4×` 180° blur | **`30.8 fps`** (3.90s for 120f / 480 sub-f) | Bit-exact out-of-order · `0.0000 ms` drift |
| Rust Scene IR + FFmpeg Pipe | `320×180`, `1×` pipe | **`276–295 fps`** | **`0.18 MB`** MP4 (`libx264`) · `0.00 ms` drift |
| Local 2.5D Voiced MP4 (`cinema_assembler.py`) | `320×180`–`640×360`, `24 fps` | **`~28 fps`** (2× faster On-Twos) | **`0.22 MB`** MP4 w/ SAPI voice + ducked score |
| Direct Pipe Compression (`9.6s @ 720p`) | `1280×720`, `30 fps` | — | **`~14 MB`** MP4 vs `~760 MB` raw AVI (**~98% smaller**) |

*(Tests verified on 4-core CPU + NVIDIA GeForce GTX 1050 Ti `4096 MiB` + Python `3.15.3` + Pillow `13.0.0` + FFmpeg `9.1-essentials`.)*

---

## Complete Studio REST API Reference (`127.0.0.1:8765`)

All `POST` routes require `X-CSRF-Token`, loopback `Host`, matching `Origin`, and `Content-Type: application/json` (except raw binary upload `/api/artifacts/upload`).

### Core, Artifacts & Slides (Profile 1)
| Method | Endpoint | Purpose | Success |
| :---: | :--- | :--- | :---: |
| `GET` | `/api/health` | Studio version (`0.8.5`), GPU, FFmpeg, PIL, local voice, project count | `200` |
| `GET` | `/api/vlm/probe` | Probe `Ollama (:11434)` and `llama.cpp (:8080)` | `200` |
| `POST` | `/api/artifacts/upload` | Raw binary upload (isolated in `%TEMP%\codevideo_studio_uploads`) | `200` |
| `POST` | `/api/artifacts/samples` | Load built-in 4-artifact sample pack | `200` |
| `POST` | `/api/artifacts/from-paths` | Ingest allowlisted local files/folders | `200` |
| `POST` | `/api/compile-ir` | Compile `cvg.scene_ir` JSON | `200` |
| `POST` | `/api/render` | Start async Rust HD Slides render (`project_id` optional) | `202` |
| `GET` | `/api/render/status?job_id=<id>` | Poll progress, logs, traceback, metrics & keyframes | `200` |
| `GET` | `/api/ir/download` | Download latest `scene_ir.json` | `200` |
| `POST` | `/api/critic` | Run local 4 GB VLM visual critic on a rendered keyframe | `200` |
| `POST` | `/api/system/open` | Open media file (`.avi`/`.mp4`/`.mkv` in `output_dir`) or output folder | `200` |
| `GET` | `/media/<file>` / `/keyframes/<job>/<file>` | Stream rendered video or PNG keyframe | `200` |

### Story, 2D Animation & Cinema (Profiles 2 & 3)
| Method | Endpoint | Purpose | Success |
| :---: | :--- | :--- | :---: |
| `GET` | `/api/story/catalog` | Returns profiles, backends, 6 image styles, 4 anim styles, cinema looks, voices & demo story | `200` |
| `POST` | `/api/story/compile` | Compile validated `cvg.story_ir/v1` | `200` |
| `POST` | `/api/story/read-script` | Import allowlisted `.txt`/`.md` script (`≤ 256 KB`) | `200` |
| `POST` | `/api/story/render` | Start async Local 2.5D or Remote/Cloud render (`project_id` optional) | `202` |
| `GET` | `/api/story/ir/download` | Download latest `story_ir.json` | `200` |

### Project Management (`v0.8.0`)
| Method | Endpoint | Purpose | Success |
| :---: | :--- | :--- | :---: |
| `GET` | `/api/projects?q=&profile=&status=&archived=0` | Search/filter projects + list starter templates | `200` |
| `POST` | `/api/projects` | Create project from template or workspace snapshot | `201` |
| `GET` | `/api/projects/<id>` | Load full manifest + asset URLs + render history | `200` |
| `POST` | `/api/projects/<id>/save` | Merge updates, promote temp uploads to `assets/`, bump revision | `200` |
| `POST` | `/api/projects/<id>/duplicate` | Clone manifest + assets with path remapping | `201` |
| `POST` | `/api/projects/<id>/delete` | Delete project folder safely | `200` |
| `GET` | `/api/projects/<id>/asset/<file>` | Serve durable project asset securely | `200` |
| `GET` | `/api/projects/<id>/export` | Download portable `.cvg.zip` archive | `200` |

### Compute Providers (`v0.8.5`) & Trace Logs (`v0.7.1`)
| Method | Endpoint | Purpose | Success |
| :---: | :--- | :--- | :---: |
| `GET` | `/api/providers/status` | Sanitized backend status (masked `****xxxx` hints only) | `200` |
| `POST` | `/api/providers/config` | Save worker URL / token / API key / model overrides (`SSRF` checked) | `200` |
| `POST` | `/api/providers/test` | Live health check against `local`, `colab`, `remote`, `cloud_google`, or `cloud_fal` | `200` |
| `GET` | `/api/logs/recent?limit=150&job_id=&level=` | Fetch structured trace events with `duration_ms` & tracebacks | `200` |
| `GET` | `/api/logs/download?job_id=` | Download `cvg_trace.log` or per-job `cvg_trace_<id>.jsonl` | `200` |

---

## CLI Tools Quick Reference

```powershell
# 1. Compile any files/folders to compressed MP4 with determinism verification
python lab\artifact_to_video.py PRD.md lab\rust_engine\src\scene.rs --output lab\output\film.mp4 --check-determinism

# 2. Pure-code Rust HD engine (direct FFmpeg pipe auto-enabled for .mp4/.mkv)
lab\rust_engine\target\release\pure_code_video_rs.exe --width 1280 --height 720 --fps 30 --duration 4 --samples 4 --output lab\output\hd.mp4 --check-determinism

# 3. Pure-Python reference engine (stdlib only)
python lab\pure_code_video.py --width 320 --height 180 --fps 24 --duration 3 --output lab\output\py_ref.avi

# 4. Standalone binary RIFF/AVI & determinism verifier
python lab\verify_avi.py lab\output\py_ref.avi

# 5. Automated VLM protocol & SSRF self-test
python lab\vlm_benchmark_and_critic.py --self-test-protocol

# 6. Full automated Studio + E2E Local 2.5D + Project + Provider + Security regression suite
python lab\test_studio_api.py

# 7. Native Rust unit test suite (16 tests)
cargo test --manifest-path lab\rust_engine\Cargo.toml
```

---

## Release History & Roadmap

| Version | Date | Milestone |
| :---: | :---: | :--- |
| **`v0.1.0`** | 2026-12-24 | 5-part research monograph + stdlib Python RIFF/AVI generator + binary verifier |
| **`v0.2.0`** | 2026-12-24 | 8-module Python/Rust parity + 6-point linear HDR/ACES/IGN cleaning pass + stereo DSP |
| **`v0.3.0`** | 2026-12-24 | Canonical Scene IR + zero-crate JSON parser + embedded 5×7 font + universal artifact compiler |
| **`v0.4.0–v0.5.1`** | 2026-12-24 | Dual-backend 4 GB VLM client + local Web Studio + full CSRF/CSP/LFI/RCE/SSRF hardening |
| **`v0.6.0`** | 2026-12-25 | Proprietary `LICENSE`, direct FFmpeg pipe (`~98%` smaller), `wav.rs` multi-format mixing, pushed to GitHub `main` |
| **`v0.7.0`** | 2026-12-25 | Tri-Profile Studio, `cvg.story_ir/v1`, audio-first `local_sapi` voice engine, **Local 2.5D default**, `start_cvg.bat` |
| **`v0.7.1`** | 2026-12-25 | Same-drive temp + `EXDEV`/`WinError 17` fix + structured rotating `TraceLogger` & Trace Toolbar |
| **`v0.8.0`** | 2026-12-25 | Durable Project Management (`lab/projects/`), temp-to-asset promotion, Project Hub Drawer, Render History, `.cvg.zip` |
| **`v0.8.5`** | 2026-12-25 | Unified `SynthesisProvider` plugins, turnkey **Google Colab Pro L4/A100 worker & notebook**, `CRLF` launcher fix + `.gitattributes`, **Official Illustrated Wiki** |
| **`v0.9.0`–`v1.0.0`** | *Planned* | Full automated VLM protagonist continuity critic retry loop, multi-character dialogue scenes, `wgpu` GPU compositor, fractional NTSC rates (`30000/1001`) |

---

> **Navigation:** [← 07 Observability & Security](07-Observability-Tracing-and-Security.md) · [Back to Wiki Home →](Home.md)
