# Visual & Audio Cleaning Pass Playbook

> **Navigation:** [README](../../README.md) · [Architecture](../../ARCHITECTURE.md) · [Scene Authoring](SCENE_AUTHORING_GUIDE.md) · [Benchmarking & QA](BENCHMARKING_AND_VERIFICATION_GUIDE.md)

A raw mathematical video script almost always looks "programmer-generated" on the first pass. This playbook documents the exact **6-point cleaning pass** applied in `v0.2.0` to elevate raw SDF geometry into a clean, cinema-grade image and soundtrack.

---

## 1. The Six Root-Cause Artifacts & Exact Fixes

| # | Artifact (v0.1.0 Symptom) | Root Cause | Cleaning Pass Fix (v0.2.0) |
| :-: | :--- | :--- | :--- |
| **1** | **Crawling / shimmering grid lines** | Hard binary threshold (`if gy > threshold`) snapped lines between integer pixels during slow drift. | Continuous `smoothstep(0.0, 0.75, dist - 0.25)` analytical AA filter + radial spotlight falloff so lines glide smoothly and fade gently near borders. |
| **2** | **Square halo box seams** | Exponential glow `exp(-d / sigma)` truncated sharply at bounding box `glow_margin`. | Compact $C^1$ smooth-zero kernel: `exp(-d / sigma) * (1 - (d/R)^2)^2`, clamped to exact `0.0` at `d >= R` (zero value *and* zero slope). |
| **3** | **Clipped additive whiteouts & harsh color shifts** | Linear sums `> 1.0` clamped hard at `255` per channel. | **Narkowicz ACES Filmic** tone mapping (`x*(2.51*x+0.03)/(x*(2.43*x+0.59)+0.14)`) inside `postprocess` for smooth filmic highlight roll-off. |
| **4** | **Visible 8-bit dark gradient rings (banding)** | Smooth dark blues quantized into adjacent integer RGB steps (`10 -> 11 -> 12`). | Deterministic **Interleaved Gradient Noise (IGN)** (`±0.5/255`) added per pixel `(x, y)` before `u8` rounding—invisible noise, zero banding, zero temporal shimmer. |
| **5** | **Strobing fast motion & flat disc feel** | Single point sample per frame; flat uniform solid circle fill; collapsed frame-0 radius. | **$180^\circ$ shutter-angle supersampling** (`4×` default in Rust) in linear HDR light; Lambertian + Blinn-Phong specular + Fresnel rim sphere shading; elliptical orbit guides & tapering trails; non-singular spring intro (`0.18 + 0.82 * spring`). |
| **6** | **Thin, harsh mono audio** | Single dry mono oscillator + hard clip clamping. | Stereo-widened Cmaj9 pad (+ soft 2nd harmonic), orbital shimmer pan, tight sub-bass kick, 0.15s cosine fade-in/out, and smooth `tanh` mastering limiter. |

---

## 2. How to Extract Keyframes for Visual QA

When `Pillow` (`PIL`) is available, extract keyframes from any uncompressed `.avi` produced by either engine into a temporary folder and inspect them directly (remembering AVI `BI_RGB` scanlines are **bottom-up** in **BGR** byte order):

```powershell
python -c "
import pathlib, struct
from PIL import Image

avi = pathlib.Path(r'lab\output\pure_code_demo.avi')
out = pathlib.Path(r'lab\output\qa_frames')
out.mkdir(parents=True, exist_ok=True)
data = avi.read_bytes()

# Locate LIST 'movi'
pos = 12
while pos + 8 <= len(data):
    fcc = data[pos:pos+4]; sz = struct.unpack_from('<I', data, pos+4)[0]
    if fcc == b'LIST' and data[pos+8:pos+12] == b'movi':
        m_start, m_end = pos + 12, pos + 8 + sz; break
    pos += 8 + sz + (sz & 1)

frames, p = [], m_start
while p + 8 <= m_end:
    fcc = data[p:p+4]; sz = struct.unpack_from('<I', data, p+4)[0]
    if fcc == b'00db': frames.append(p + 8)
    p += 8 + sz + (sz & 1)

w, h = 640, 360
stride = (w * 3 + 3) & ~3
for idx in (9, 45, 90):
    raw = data[frames[idx]:frames[idx] + stride * h]
    rgb = bytearray(w * h * 3)
    for y in range(h):
        sr, dr = (h - 1 - y) * stride, y * w * 3
        for x in range(w):
            sp, dp = sr + x * 3, dr + x * 3
            rgb[dp], rgb[dp+1], rgb[dp+2] = raw[sp+2], raw[sp+1], raw[sp]
    Image.frombytes('RGB', (w, h), bytes(rgb)).save(out / f'keyframe_{idx:03d}.png')
    print(f'Saved keyframe_{idx:03d}.png')
"
```

*(Delete `lab\output\qa_frames\` when finished; `.gitignore` ignores `lab/output/*.png`.)*

---

## 3. Visual QA Inspection Checklist

Inspect `start` (~0.3s), `mid` (~1.5s), and `end` (~3.0s) frames for:
- [ ] **No rectangular seams** around any glowing object or playhead dot.
- [ ] **No staircase aliasing** on curves, diagonal tethers, or drifting grid lines.
- [ ] **No contour banding** in the darkest outer corners of the radial vignette.
- [ ] **No clipped flat white patches** where two bright glows overlap.
- [ ] **Clean vertical clearance** between central hero motion and bottom HUD pill.
- [ ] **Balanced frame 0 & final frame** (smooth fade-in/out, zero blank/pop artifacts).
- [ ] **Audio polish:** No startup/shutdown click, zero clipping distortion, crisp beat lock to ring pulse.
