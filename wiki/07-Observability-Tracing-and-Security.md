# 07 — Observability, Tracing & Security

> **Navigation:** [← 06 Compute Backends & Colab Pro](06-Compute-Backends-and-Colab-Pro.md) · **07 Observability & Security** · [08 API, CLI & Benchmarks →](08-API-CLI-and-Benchmarks-Reference.md)

CodeVideoGeneration enforces **production-grade observability and defense-in-depth security** despite remaining a zero-dependency local desktop tool.

---

## 1. Structured Trace Logging (`lab/engine/tracing.py`)

Added in **`v0.7.1`** after diagnosing the cross-drive `[WinError 17]` issue, `TraceLogger` gives instant visibility into every stage, subprocess exit code, span duration, and exception traceback—without ever crashing a render if disk logging fails.

### Three Synchronized Log Sinks (under `lab/output/_logs/`, gitignored)

| File | Format | Rotation / Scope | Primary Use |
| :--- | :--- | :--- | :--- |
| **`cvg_trace.jsonl`** | Structured NDJSON | `5 MiB × 3` rotating backups | Machine parsing, Studio UI **Show Trace Events** |
| **`cvg_trace.log`** | Timestamped plain text | `5 MiB × 3` rotating backups | Human inspection, `start_cvg.bat` menu **`[8]`** |
| **`jobs/<job_id>.jsonl`** | Structured NDJSON | One file per render job | Downloadable exact trace for bug reports |

### Recorded Span Hierarchy

```text
job.story_render (trace=tr_8f1c9a, job=4b9e2d10a3f1)
 ├── story.voice
 │    ├── subprocess.sapi_tts      (dur=1420.3ms, rc=0)
 │    └── voice.polish             (dur=118.4ms, polished=true)
 ├── story.audio_master            (dialogue_stems=2, has_score=true)
 ├── story.assets_prep             (dur=84.2ms)
 ├── story.encode_frames           (frames=271, on_twos=true)
 │    └── subprocess.ffmpeg_encode_25d (dur=9842.1ms, rc=0)
 ├── story.ffprobe_verify          (dur=142.7ms)
 └── story.atomic_move             (mode="replace", size_bytes=1249032)
```

For remote/cloud renders (`v0.8.5`), additional spans record `provider.shot_keyframe`, `provider.shot_video`, and `provider.tts.fallback`.

### Automatic Secret Redaction
Every metadata dict written by `TraceLogger.emit()` passes through `redact_value()`, which recursively replaces any value whose key contains `token`, `secret`, `password`, `passwd`, `authorization`, `api_key`, `apikey`, `csrf`, `cookie`, or `credential` with **`"[REDACTED]"`**.

### Using Traces in Studio & Launcher
- **Studio Step 3 Log Toolbar:** Shows active `Trace: tr_... · Job: ...`, **`Show Trace Events`** toggle (switches between concise log and full timestamped span durations + tracebacks), **`Copy Log`**, and **`Download Trace`**.
- **Launcher (`start_cvg.bat`):** Press **`[8]`** to tail the last 40 lines of `lab\output\_logs\cvg_trace.log`.

---

## 2. Complete Security Threat Model & Controls Matrix

| Threat Class | Attack Vector Example | Implemented Mitigation | Verified In |
| :--- | :--- | :--- | :--- |
| **CSRF** | Malicious webpage POSTs to `127.0.0.1:8765/api/render` | Per-session `secrets.token_urlsafe(32)` injected into `<meta name="cvg-csrf">`, checked via `hmac/secrets.compare_digest` on all `POST` routes + `Origin` match + `Content-Type: application/json` (`415`). | `test_studio_api.py` (`403`/`415`) |
| **DNS Rebinding** | Attacker DNS resolves `evil.com → 127.0.0.1` | `_check_host()` rejects any `Host` header outside loopback allowlist (`127.0.0.1`, `localhost`, `::1`). | `test_studio_api.py` (`403`) |
| **XSS / Prompt Injection** | Malicious filename or VLM critique injects `<script>` | Strict CSP (`default-src 'self'; script-src 'self'; object-src 'none'; frame-ancestors 'none'`) + **0 `.innerHTML`** calls in `app.js` (100% `document.createElement` + `textContent`). | Static audit (`COUNT=0`) |
| **RCE via `os.startfile`** | Upload `.bat`/`.exe`, then call `/api/system/open` | `UPLOAD_DIR` isolated in system temp (outside `OUTPUT_DIR`); `/api/system/open` (`target="file"`) strictly allows only `.avi`/`.mp4`/`.mkv` residing directly inside `OUTPUT_DIR`. | `test_studio_api.py` (`403`) |
| **Shell / Command Injection** | Dialogue text containing `$(whoami)` or quotes passed to PowerShell TTS | `voice_engine.py` executes a **static, non-interpolated** PowerShell command string, passing text/rate/paths strictly via environment variables (`CVG_TTS_TEXT`, `CVG_TTS_OUT`, etc.). | Code & E2E verified |
| **LFI / Path Traversal** | `../../outside_secret.txt` in artifacts, Scene IR, StoryIR, Project ID, asset, or trace `job_id` | `allowed_input_roots` enforcement (`UPLOAD_DIR`, `PROJECTS_DIR`, `REPO_ROOT`, optional `--allow-dir`), strict regex IDs (`^[A-Za-z0-9_-]+$`), `_is_within()` resolution checks, and asset extension allowlists. | `test_studio_api.py` (`400`/`403`/`404`) |
| **SSRF** | Attacker points VLM or Provider URL at `169.254.169.254`, `file://`, or `http://evil.com` | `validate_vlm_url` (loopback-only by default) and `validate_provider_url` (blocks metadata IPs, link-local, `file://`, embedded credentials, and non-HTTPS remote URLs) + `_NoRedirectHandler` + bounded response caps. | `test_studio_api.py` + `vlm_benchmark_and_critic.py` |
| **Credential Leakage** | Raw API keys or Colab Bearer tokens echoed to browser or logs | Stored locally in gitignored `_secrets/providers.json`; masked `****xxxx` hints returned by `/api/providers/status`; redacted automatically by `TraceLogger`. | `test_studio_api.py` |
| **DoS / Unbounded Memory** | Huge JSON/upload body or infinite render queue | `MAX_JSON_BYTES = 2 MiB`, `MAX_UPLOAD_BYTES = 100 MiB`, `MAX_QUEUED_RENDERS = 4` (`429`), bounded `JobStore` (`50` jobs), and streaming `AviStreamWriter`. | `test_studio_api.py` (`413`) |

---

> **Navigation:** [← 06 Compute Backends & Colab Pro](06-Compute-Backends-and-Colab-Pro.md) · [08 — API, CLI & Benchmarks Reference →](08-API-CLI-and-Benchmarks-Reference.md)
