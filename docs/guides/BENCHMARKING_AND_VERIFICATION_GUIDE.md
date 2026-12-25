# Benchmarking, Verification & Determinism Guide

> **Navigation:** [README](../../README.md) · [Architecture](../../ARCHITECTURE.md) · [API Reference](../API_REFERENCE.md) · [Contributing](../../CONTRIBUTING.md)

Programmatic video engines earn trust through **automated binary verification, deterministic replay tests, and reproducible throughput benchmarks**.

---

## 1. What `lab/verify_avi.py` Checks

`verify_avi.py` parses any `.avi` file straight from raw bytes without trusting header metadata alone:

1. **RIFF Envelope:** Confirms `b"RIFF"`, form type `b"AVI "`, and `riff_size + 8 == file_length`.
2. **Header Integrity (`hdrl`):** Validates `avih` (56B), stream count `= 2`, video `strh` (`vids`/`DIB `), `BITMAPINFOHEADER` (`40B`, `BI_RGB`, `24 bpp`), audio `strh` (`auds`), and `WAVEFORMATEX` (`18B`, PCM, 16-bit, mono or stereo).
3. **Interleaved Media (`movi`):** Verifies every `00db` chunk equals `row_stride_bgr24(width) * height`, every `01wb` chunk aligns cleanly to `block_align`, and zero unexpected chunks or unconsumed trailing bytes exist.
4. **Zero-Drift A/V Sync:** Confirms `abs(total_frames / fps - total_audio_samples / sample_rate) < 0.001 s` (our engines achieve **`0.0000 ms`**).
5. **Random-Access Index (`idx1`):** Verifies every single 16-byte entry (`FourCC`, `AVIIF_KEYFRAME = 0x10`, exact byte offset relative to `'movi'` FourCC, and byte length).
6. **Out-of-Order Bit-Exact Determinism:** Re-renders probe frames `[41, 7, 41]` out of order and asserts byte-for-byte identity against both repeated calls and stored AVI payloads. *(For Rust AVIs, run `pure_code_video_rs.exe --check-determinism` and pass `--no-python-recheck` to `verify_avi.py`.)*

---

## 2. Verified `v0.2.0` Reference Benchmarks

*Measured on Windows, 4 CPU cores, zero external dependencies:*

| Engine | Resolution & FPS | Duration (Frames) | Motion Blur | Audio | Render Time | Throughput | File Size | A/V Drift |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Python v0.1.0** *(monolithic)* | `256×144 @ 24 fps` | `3.00s` (72) | `1×` | Mono 48 kHz | `6.78s` | `10.6 fps` | `7.87 MB` | `0.0000 ms` |
| **Python v0.2.0** *(factored, 4 workers)* | `320×180 @ 24 fps` | `2.00s` (48) | `1×` | Stereo 48 kHz | `4.86s` | `9.9 fps` | `8.28 MB` | `0.0000 ms` |
| **Rust v0.2.0** *(factored, 4 threads, LTO)* | `640×360 @ 30 fps` | `4.00s` (120) | **`4×`** | Stereo 48 kHz | **`3.90s`** | **`30.8 fps`** | `79.84 MB` | `0.0000 ms` |

> **Sub-pixel throughput takeaway:** At `640×360` with `4×` motion blur, Rust computes `4 × 640 × 360 = 921,600` sub-pixel samples per frame × `30.8 fps` ≈ **28.4 million HDR sub-pixels/sec** across 4 CPU cores—roughly **~50× faster** than single-frame Python evaluation.

---

## 3. Edge-Case Verification Commands

### Odd-Width 4-Byte Stride Alignment Test
`width = 255` has unaligned raw rows (`255 × 3 = 765` bytes) that MUST pad to `768` bytes:

```powershell
python lab\pure_code_video.py --width 255 --height 144 --duration 0.25 --output lab\output\_tmp_odd.avi
python lab\verify_avi.py lab\output\_tmp_odd.avi
Remove-Item -ErrorAction SilentlyContinue lab\output\_tmp_odd.avi
```

Verify output prints `stride=768B` and `ALL CHECKS PASSED`.

### Motion-Blur Determinism Test (Python)

```powershell
python lab\pure_code_video.py --width 256 --height 144 --duration 1.0 --motion-blur-samples 2 `
  --output lab\output\_tmp_blur.avi
python lab\verify_avi.py lab\output\_tmp_blur.avi --samples 2
Remove-Item -ErrorAction SilentlyContinue lab\output\_tmp_blur.avi
```

### Rust Release Build & Clean Warning Audit

```powershell
cargo build --release --manifest-path lab\rust_engine\Cargo.toml
```

Zero compiler warnings are required before any merge or release tag.
