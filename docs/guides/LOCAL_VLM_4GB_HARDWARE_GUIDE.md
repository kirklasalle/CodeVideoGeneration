# Local Vision LLM Guide: GTX 1050 Ti (4 GB VRAM) — `Ollama` vs. `llama.cpp`

> **Navigation:** [README](../../README.md) · [Part VI: Universal Compiler](../06-universal-artifact-to-video-compiler.md) · [API Reference](../API_REFERENCE.md) · [Quick Start](QUICKSTART.md)

This guide gives **hardware-measured answers** for running small local Vision Language Models (VLMs) as **visual critics** and **image-artifact extractors** inside **CodeVideoGeneration (`v0.4.0`)** on Kirk LaSalle's exact machine—supporting **both `Ollama` and `llama.cpp` (`llama-server`)**.

---

## 1. Verified Local Hardware Profile

| Component | Detected Spec | Key Implication for Local VLMs |
| :--- | :--- | :--- |
| **GPU** | **NVIDIA GeForce GTX 1050 Ti** (`4096 MiB` VRAM, Pascal `sm_61`, Compute Cap `6.1`, Driver `582.78`) | ~112 GB/s GDDR5 bandwidth, **no Tensor Cores**, strict **~3.4–3.5 GB usable VRAM** after ~540 MiB Windows desktop overhead. |
| **CPU** | **Intel Core i5-4460** @ 3.20 GHz (4C / 4T Haswell, **DDR3**) | DDR3 bandwidth (~20–25 GB/s) is **~5× slower than GDDR5**—any layer spill to CPU causes a massive 3×–4× slowdown cliff! |
| **RAM** | **31.9 GB** | Plenty of headroom for hybrid fallback if ever needed, though staying **100% GPU** is mandatory for speed. |
| **Installed Stack** | `ollama v0.40.25` (CUDA backend, running `llamacpp` runner internally); `vulkaninfo.exe` present; `FFmpeg 9.1` at `G:\Program Files\FFmpeg\bin` (User `PATH`); `llama-cuda12` / `llama-vulkan` binaries present locally (not yet on `PATH`) | `Ollama` works out of the box today; `llama.cpp` (`llama-server`) is fully supported via OpenAI-compatible `/v1/chat/completions`. **Measured NVENC note (`2026-12-25`):** Pascal `sm_61` lacks `av1_nvenc`, and final driver `582.78` supports NVENC API `13.0`, whereas FFmpeg `9.1` requires NVENC API `13.1` (`driver 610.00+`). `--ffmpeg-codec auto` detects this cleanly and falls back to `libx264` (`libsvtav1` also supported). Use FFmpeg `7.1`/`8.x` (nv-codec-headers ≤ `13.0`) if hardware `h264_nvenc`/`hevc_nvenc` is required on Pascal. |

---

## 2. Real Measured GTX 1050 Ti 4 GB Benchmarks

*Measured live on 2026-12-24 inspecting `artifact_act4_252.png` (`640×360`), `num_ctx=2048`, `max_dim=640`, `max_tokens=120`, baseline VRAM `540 MiB`:*

| Model (Pulled in Ollama) | `ollama ps` Mem | GPU / CPU Split | Peak VRAM (`nvidia-smi`) | Prompt Eval | Decode Speed | Cold Wall Time | Visual Critic / OCR Accuracy |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **`qwen3-vl:2b`** 🏆 | `1.8 GB` | **100% GPU** | `3357 MiB` | **`99.9 tok/s`** | **`49.5 tok/s`** | **`36.82s`** | **Best overall:** accurately read `DATA`, `VIDEO_BENCHMARKS.CSV`, `RECORDS 6`, `MEAN 15.7`, `MAX 42`. |
| **`moondream:latest`** | `1.2 GB` | **100% GPU** | `2734 MiB` | `83.9 tok/s` | `11.7 tok/s` | `56.85s` | Weak on chart/UI text (emitted raw box coords `[0.12, 0.13, 0.87, 0.87]`). Best only for simple scene captioning. |
| **`qwen3-vl:4b`** | `3.7 GB` | **44% CPU / 56% GPU** | `2579 MiB` | `31.0 tok/s` *(3.2× slower)* | `12.4 tok/s` *(4.0× slower)* | `59.14s` | Caught `REMOTION LA...` truncation, misread `VEO` as `UEO`; **severe DDR3 spill penalty**. |

*Post-unload VRAM returned cleanly to **`530 MiB`** via `keep_alive: 0`.*

---

## 3. Verdict: Which Model & Server Run Best on GTX 1050 Ti?

### Best Model
- **Primary Winner (Visual Critic, OCR, Chart & UI QA):** **`qwen3-vl:2b`** (`Q4_K_M`, ~1.8 GB in VRAM). Fits **100% inside the 4 GB GTX 1050 Ti** with ~740 MiB safety margin and hits **`49.5 tok/s` decode**—**4× faster** than `qwen3-vl:4b`!
  - *Note on Ollama tags:* On your machine, `qwen3-vl:2b` and `qwen3-vl:2b-thinking` share the same digest (`0635d9d857d4`). Our client automatically strips `<think>...</think>` wrappers (`_strip_think_tags`) and passes `"think": false` where supported so captions stay clean.
- **Avoid for interactive loops:** **`qwen3-vl:4b`** overflows 4 GB VRAM into Haswell DDR3 (`44% CPU`), dropping speed by **3.2×–4.0×**. Use it only for occasional offline deep checks.
- **Document-specific bonus model already pulled:** **`ibm/granite-docling:latest`** (`521 MB`) fits effortlessly for ultra-fast document layout extraction.

### `Ollama` vs. `llama.cpp` (`llama-server`) on Pascal (`sm_61`)
1. **Raw Speed:** Equal when identically configured—in fact, `ollama ps` confirms **Ollama `v0.40.25` executes the `llamacpp` runner internally**.
2. **CUDA vs. Vulkan on GTX 1050 Ti:** Always prefer **CUDA** over Vulkan on Pascal (`sm_61`) when available. Native CUDA kernels give faster prompt ingestion, lower memory overhead, and better stability with quantized KV caches. Keep Vulkan only as a fallback if CUDA driver/runtime mismatches occur.
3. **When to pick `Ollama`:** Best turnkey DX on your machine today—already installed, manages model downloads, auto-unloads VRAM (`keep_alive: 0`), and handles `qwen3-vl:2b` at **100% GPU (`49.5 tok/s`)** as long as you cap `num_ctx=2048`.
4. **When to pick `llama.cpp` (`llama-server`):** Best for **maximum precision tuning** on tight 4 GB VRAM—you explicitly lock `-ngl 99`, `-c 2048`, and `-ctk q8_0 -ctv q8_0` (quantized KV cache) with zero hidden daemon context expansion. *(Note: Pascal `sm_61` has no Tensor Cores, so benchmark `-fa on` vs. `-fa off` empirically on your build to verify which is faster.)*

---

## 4. Exact VRAM Budget Formula (Why `num_ctx=2048` & `max_dim=640` Matter)

```text
Total GPU VRAM (4096 MiB)
 - Windows Desktop / DWM Overhead  (~540 MiB)
 = Usable Budget                   (~3550 MiB)

Model Budget (`qwen3-vl:2b` Q4 + vision projector):  ~1800–2100 MiB
KV Cache (`num_ctx = 2048`, FP16 or Q8_0):           ~250–500 MiB
Image Visual Token Activation Buffer (`max_dim=640`): ~350–550 MiB
--------------------------------------------------------------------
Peak Measured Total (`nvidia-smi`):                   3357 MiB  ✓ SAFE (100% GPU)
```

> **The Image-Resolution Trap:** Sending a raw `1920×1080` or `4K` image multiplies visual tokens and explodes the KV cache—forcing instant DDR3 CPU offloading or OOM crashes. `lab/engine/vision_llm.py` **automatically downscales images to `max_dim=640`** (preserving aspect ratio) before base64 encoding.

---

## 5. Copy-Paste Commands (Both Backends Supported)

### Option A: `Ollama` (Ready Out of the Box)

*(Optional env vars for even tighter VRAM headroom before starting Ollama:)*
```powershell
$env:OLLAMA_FLASH_ATTENTION = "1"
$env:OLLAMA_KV_CACHE_TYPE   = "q8_0"
```

```powershell
# 1. Verify BOTH Ollama & llama.cpp wire protocols via built-in mock self-test
python lab\vlm_benchmark_and_critic.py --self-test-protocol

# 2. Benchmark local models on any keyframe (auto-unloads VRAM afterward)
python lab\vlm_benchmark_and_critic.py `
  --image path\to\keyframe.png `
  --backend ollama `
  --models "moondream:latest,qwen3-vl:2b,qwen3-vl:4b" `
  --num-ctx 2048 --max-dim 640 --unload-after

# 3. Compile an image artifact into HD video using qwen3-vl:2b
python lab\artifact_to_video.py path\to\image.png `
  --vlm-backend ollama --vlm-model qwen3-vl:2b `
  --vlm-num-ctx 2048 --vlm-max-dim 640 `
  --output lab\output\image_film.avi --check-determinism
```

### Option B: `llama.cpp` (`llama-server`, Port `8080`)

Once you place the CUDA build of `llama-server.exe` on `PATH` with a quantized GGUF + multimodal projector (`mmproj`):

```powershell
# 1. Start llama-server tuned strictly for GTX 1050 Ti 4 GB VRAM
llama-server `
  -m models\Qwen3-VL-2B-Instruct-Q4_K_M.gguf `
  --mmproj models\mmproj-Qwen3-VL-2B-F16.gguf `
  -ngl 99 -c 2048 -ctk q8_0 -ctv q8_0 -fa on `
  --host 127.0.0.1 --port 8080

# 2. Benchmark llama-server (or pass --backend both to compare side-by-side vs Ollama!)
python lab\vlm_benchmark_and_critic.py `
  --image path\to\keyframe.png `
  --backend llamacpp --llamacpp-url http://127.0.0.1:8080 `
  --num-ctx 2048 --max-dim 640

# 3. Compile an image artifact into HD video using llama-server (or --vlm-backend auto)
python lab\artifact_to_video.py path\to\image.png `
  --vlm-backend llamacpp --vlm-url http://127.0.0.1:8080 `
  --output lab\output\image_film.avi --check-determinism
```

*Tip: Use `--vlm-backend auto` to automatically prefer a running `llama-server` on port `8080`, falling back seamlessly to `Ollama` on port `11434`.*
