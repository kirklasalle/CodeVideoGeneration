"""Local 2.5D Multi-Plane Animation Production & FFmpeg Mastering Engine (`v0.7.0`).

Renders both:
- Profile 2 (`2D Animation`): curated image styles (Classic Cel, Botanical Watercolor,
  Cinema Anime, Graphic Novel, Storybook Gouache, Editorial Vector) with selectable
  local animation styles (`parallax_25d` default, `on_twos_cel` 12 fps stepped,
  `dialogue_cutout` audio-driven speaking cadence).
- Profile 3 (`True Video Production` — Local Previz default): clean 35mm/Golden Hour/
  Anamorphic/Documentary voiced 2.5D previz animatics ready for Phase 3+ Colab/Cloud I2V.

Pipeline:
1. Audio-first dialogue synthesis (48 kHz WAV stems via `voice_engine.py`)
2. Exact per-shot timing lock to real spoken audio duration + breathing pads
3. Stylized 3-plane PIL compositor:
   - Plane 0: Overscanned atmospheric environment backdrop (1.28x canvas)
   - Plane 1: Protagonist hero plate with feathered cinema matte / RGBA cutout & rim light
   - Plane 2: Seeded foreground parallax particles, letterbox, title card & timed subtitles
4. Direct RGB24 pipe into FFmpeg (zero intermediate image frames on disk)
5. Multi-track FFmpeg audio mastering (dialogue bus + sidechain-ducked score/synth bed)
6. ffprobe verification & per-shot PNG keyframe extraction for Step 4 Review & VLM Critic.
"""

from __future__ import annotations

import errno
import hashlib
import math
import os
import random
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
import wave
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from .audio import render_audio_chunk
from .ffmpeg_pipe import find_media_tool, verify_compressed_media
from .story_ir import get_style_config
from .tracing import TraceLogger
from .voice_engine import analyze_wav_envelope, synthesize_dialogue_wav

ProgressCallback = Callable[[str, int, str], None]


def _atomic_move_file(src: Path, dst: Path) -> str:
    """Atomically move `src` to `dst`, falling back to staged copy on cross-drive EXDEV/WinError 17."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.replace(src, dst)
        return "replace"
    except OSError as exc:
        is_cross_device = (
            exc.errno == errno.EXDEV
            or getattr(exc, "winerror", None) == 17
        )
        if not is_cross_device:
            raise
        staged = dst.with_name(f".{dst.name}.{uuid.uuid4().hex[:8]}.tmp")
        try:
            shutil.copy2(src, staged)
            os.replace(staged, dst)
        finally:
            staged.unlink(missing_ok=True)
        src.unlink(missing_ok=True)
        return "copy_replace"


def _free_disk_mb(path: Path) -> Optional[float]:
    try:
        target = path if path.exists() else path.parent
        usage = shutil.disk_usage(target)
        return round(usage.free / (1024.0 * 1024.0), 1)
    except Exception:
        return None


def _hex_to_rgb(hx: str, fallback: Tuple[int, int, int] = (20, 30, 40)) -> Tuple[int, int, int]:
    s = (hx or "").strip().lstrip("#")
    if len(s) != 6:
        return fallback
    try:
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
    except ValueError:
        return fallback


def _lerp_rgb(
    c1: Tuple[int, int, int], c2: Tuple[int, int, int], t: float
) -> Tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        int(round(c1[0] + (c2[0] - c1[0]) * t)),
        int(round(c1[1] + (c2[1] - c1[1]) * t)),
        int(round(c1[2] + (c2[2] - c1[2]) * t)),
    )


def _ease_in_out(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def _load_font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    candidates = (
        ["C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/arialbd.ttf"]
        if bold
        else ["C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/arial.ttf"]
    )
    candidates.extend(
        [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
            if bold
            else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
        ]
    )
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont, max_w: int) -> List[str]:
    words = text.split()
    if not words:
        return []
    lines: List[str] = []
    cur = words[0]
    for w in words[1:]:
        trial = f"{cur} {w}"
        box = draw.textbbox((0, 0), trial, font=font)
        if (box[2] - box[0]) <= max_w:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    return lines[:3]


def _apply_image_style(img: Image.Image, style_cfg: Dict[str, Any]) -> Image.Image:
    """Apply curated 2D / Cinema look grading to an RGB image."""
    rgb = img.convert("RGB")
    cel_levels = int(style_cfg.get("cel_levels") or 0)
    sat = float(style_cfg.get("saturation") or 1.0)
    contrast = float(style_cfg.get("contrast") or 1.0)
    ink_edges = float(style_cfg.get("ink_edges") or 0.0)

    if cel_levels > 0:
        bits = max(2, min(6, cel_levels))
        rgb = ImageOps.posterize(rgb, bits)

    if abs(sat - 1.0) > 0.02:
        rgb = ImageEnhance.Color(rgb).enhance(sat)
    if abs(contrast - 1.0) > 0.02:
        rgb = ImageEnhance.Contrast(rgb).enhance(contrast)

    if ink_edges > 0.05:
        edges = rgb.convert("L").filter(ImageFilter.FIND_EDGES)
        edges = ImageOps.autocontrast(edges, cutoff=2)
        edges = edges.point(lambda p: 255 if p < 48 else max(0, 255 - int((p - 48) * 1.4)))
        ink_rgb = _hex_to_rgb(str((style_cfg.get("palette") or {}).get("ink") or "#14100d"))
        ink_layer = Image.new("RGB", rgb.size, ink_rgb)
        edge_mask = ImageOps.invert(edges).point(lambda p: int(p * min(1.0, ink_edges)))
        rgb = Image.composite(ink_layer, rgb, edge_mask)

    return rgb


def _build_environment_backdrop(
    env_name: str,
    style_cfg: Dict[str, Any],
    bw: int,
    bh: int,
    ambient_src: Optional[Image.Image],
    seed_int: int,
) -> Image.Image:
    """Create Plane 0 overscanned atmospheric environment plate."""
    pal = style_cfg.get("palette") or {}
    c_top = _hex_to_rgb(str(pal.get("bg_top") or "#162634"))
    c_bot = _hex_to_rgb(str(pal.get("bg_bot") or "#0a1412"))
    c_acc = _hex_to_rgb(str(pal.get("accent") or "#f59e0b"))
    c_rim = _hex_to_rgb(str(pal.get("rim") or "#fde68a"))

    # Subtle environment-specific tint shifts
    env_tints = {
        "night": ((10, 16, 38), (5, 8, 18), (125, 211, 252)),
        "sunset": ((110, 56, 34), (24, 18, 22), (251, 191, 36)),
        "rain": ((24, 38, 48), (10, 16, 20), (148, 163, 184)),
        "castle": ((42, 38, 52), (16, 15, 22), (245, 158, 11)),
        "ocean": ((18, 62, 92), (8, 24, 42), (125, 211, 252)),
        "cavern": ((28, 20, 22), (8, 6, 8), (249, 115, 22)),
    }
    if env_name in env_tints:
        t_top, t_bot, t_acc = env_tints[env_name]
        c_top = _lerp_rgb(c_top, t_top, 0.55)
        c_bot = _lerp_rgb(c_bot, t_bot, 0.55)
        c_acc = _lerp_rgb(c_acc, t_acc, 0.45)

    # Smooth vertical sky gradient
    grad = Image.new("RGB", (bw, bh))
    gdraw = ImageDraw.Draw(grad)
    mid_c = _lerp_rgb(c_top, c_bot, 0.45)
    for y in range(bh):
        u = y / max(bh - 1, 1)
        col = _lerp_rgb(c_top, mid_c, u * 2.0) if u < 0.5 else _lerp_rgb(mid_c, c_bot, (u - 0.5) * 2.0)
        gdraw.line([(0, y), (bw, y)], fill=col)

    # Blend subtle defocused ambient echo of uploaded protagonist artwork if available
    if ambient_src is not None:
        amb = ImageOps.fit(ambient_src.convert("RGB"), (bw, bh), method=Image.Resampling.BILINEAR)
        amb = amb.filter(ImageFilter.GaussianBlur(radius=max(12, bw // 36)))
        grad = Image.blend(grad, amb, alpha=0.22)

    # Volumetric horizon sun/moon glow
    glow = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    gl_d = ImageDraw.Draw(glow)
    rng = random.Random(seed_int ^ 0x51A7)
    gx = int(bw * rng.uniform(0.28, 0.72))
    gy = int(bh * (0.28 if env_name == "night" else 0.44))
    gr = int(min(bw, bh) * 0.42)
    for ring in range(6, 0, -1):
        rr = int(gr * (ring / 6.0))
        alpha = int(16 + (7 - ring) * 6)
        gl_d.ellipse([gx - rr, gy - rr, gx + rr, gy + rr], fill=(*c_rim, alpha))

    # Diagonal light shafts
    if env_name in ("forest", "sunset", "castle", "ocean"):
        for s_i in range(4):
            sx = int(bw * (0.12 + s_i * 0.22 + rng.uniform(-0.04, 0.04)))
            sw = int(bw * rng.uniform(0.05, 0.11))
            poly = [(sx, 0), (sx + sw, 0), (sx + sw + bw // 6, bh), (sx + bw // 7, bh)]
            gl_d.polygon(poly, fill=(*c_rim, 18))

    glow = glow.filter(ImageFilter.GaussianBlur(radius=max(6, bw // 80)))
    base = Image.alpha_composite(grad.convert("RGBA"), glow)

    # Layered atmospheric depth silhouettes (distant ridge, midground trees/towers/waves)
    sil_draw = ImageDraw.Draw(base)
    for layer_idx, (base_y_frac, amp_frac, dark_mix) in enumerate([(0.64, 0.11, 0.62), (0.78, 0.08, 0.80)]):
        col = _lerp_rgb(c_top, c_bot, dark_mix)
        pts = [(0, bh)]
        steps = 20
        for si in range(steps + 1):
            px = int(bw * (si / steps))
            wave_h = (
                math.sin(si * 0.7 + seed_int * 0.13 + layer_idx * 1.9) * 0.6
                + math.cos(si * 1.4 + layer_idx * 2.7) * 0.4
            )
            py = int(bh * (base_y_frac + wave_h * amp_frac))
            pts.append((px, py))
        pts.append((bw, bh))
        sil_draw.polygon(pts, fill=(*col, 235 if layer_idx == 1 else 165))

        # Add subtle trunks/towers/columns in midground
        if env_name == "forest" and layer_idx == 0:
            for ti in range(7):
                tx = int(bw * (0.06 + ti * 0.15 + rng.uniform(-0.03, 0.03)))
                tw = int(bw * rng.uniform(0.018, 0.04))
                sil_draw.rectangle([tx, int(bh * 0.18), tx + tw, bh], fill=(*_lerp_rgb(c_bot, (5, 10, 8), 0.5), 115))
        elif env_name == "castle" and layer_idx == 0:
            for ti in range(3):
                tx = int(bw * (0.16 + ti * 0.30))
                tw = int(bw * 0.09)
                top_y = int(bh * rng.uniform(0.28, 0.44))
                sil_draw.rectangle([tx, top_y, tx + tw, bh], fill=(*col, 195))
                sil_draw.rectangle([tx - 6, top_y - 12, tx + tw + 6, top_y + 4], fill=(*col, 210))

    # Subtle accent rim glow along horizon line
    horizon = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    hd = ImageDraw.Draw(horizon)
    hd.ellipse([int(bw * 0.1), int(bh * 0.56), int(bw * 0.9), int(bh * 0.92)], fill=(*c_acc, 28))
    horizon = horizon.filter(ImageFilter.GaussianBlur(radius=max(10, bw // 30)))
    base = Image.alpha_composite(base, horizon)

    return _apply_image_style(base.convert("RGB"), style_cfg)


def _prepare_protagonist_plate(
    image_path: str,
    protagonist_name: str,
    style_cfg: Dict[str, Any],
    target_h: int,
) -> Image.Image:
    """Load & style the protagonist hero plate as RGBA with feathered cinema edge matte."""
    pal = style_cfg.get("palette") or {}
    c_acc = _hex_to_rgb(str(pal.get("accent") or "#f59e0b"))
    c_rim = _hex_to_rgb(str(pal.get("rim") or "#fde68a"))
    c_bg = _hex_to_rgb(str(pal.get("bg_top") or "#1b2838"))

    src: Optional[Image.Image] = None
    if image_path:
        p = Path(image_path)
        if p.exists() and p.is_file():
            try:
                src = Image.open(p)
                src.load()
            except Exception:
                src = None

    if src is None:
        # Clean stylized hero medallion fallback when user has not uploaded a portrait yet
        size = max(120, int(target_h * 0.86))
        plate = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        d = ImageDraw.Draw(plate)
        pad = max(6, size // 20)
        d.ellipse([pad, pad, size - pad, size - pad], fill=(*c_bg, 235), outline=(*c_rim, 235), width=max(3, size // 42))
        d.ellipse(
            [pad * 2, pad * 2, size - pad * 2, size - pad * 2],
            fill=(*_lerp_rgb(c_bg, c_acc, 0.25), 210),
            outline=(*c_acc, 180),
            width=max(2, size // 70),
        )
        # Draw stylized knight/character silhouette initials
        initials = "".join(part[0] for part in protagonist_name.split()[:2]).upper() or "P"
        font = _load_font(max(24, size // 3), bold=True)
        bb = d.textbbox((0, 0), initials, font=font)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        d.text(((size - tw) // 2, (size - th) // 2 - size // 16), initials, fill=(*c_rim, 255), font=font)
        return plate

    has_alpha = src.mode in ("RGBA", "LA") or (src.mode == "P" and "transparency" in src.info)
    if has_alpha:
        rgba = src.convert("RGBA")
        # Check whether image actually has transparent pixels
        alpha_extrema = rgba.getchannel("A").getextrema()
        has_real_cutout = alpha_extrema[0] < 245
    else:
        rgba = src.convert("RGBA")
        has_real_cutout = False

    # Fit height preserving aspect ratio (bounded width)
    src_w, src_h = rgba.size
    scale = target_h / max(1, src_h)
    nw = max(48, min(int(target_h * 1.45), int(round(src_w * scale))))
    nh = max(48, int(round(src_h * scale)))
    rgba = rgba.resize((nw, nh), Image.Resampling.LANCZOS)

    styled_rgb = _apply_image_style(rgba.convert("RGB"), style_cfg)

    if has_real_cutout:
        alpha = rgba.getchannel("A")
        out = styled_rgb.convert("RGBA")
        out.putalpha(alpha)
        # Soft directional rim glow behind cutout
        glow_mask = alpha.filter(ImageFilter.GaussianBlur(radius=max(4, target_h // 28)))
        glow_layer = Image.new("RGBA", out.size, (*c_rim, 0))
        glow_layer.putalpha(glow_mask.point(lambda p: int(p * 0.42)))
        return Image.alpha_composite(glow_layer, out)

    # Opaque portrait/scene painting: create a soft feathered rounded-cinema matte + subtle rim border
    matte = Image.new("L", (nw, nh), 0)
    md = ImageDraw.Draw(matte)
    inset = max(4, min(nw, nh) // 24)
    radius = max(14, min(nw, nh) // 8)
    md.rounded_rectangle([inset, inset, nw - inset, nh - inset], radius=radius, fill=255)
    matte = matte.filter(ImageFilter.GaussianBlur(radius=max(3, min(nw, nh) // 42)))

    out = styled_rgb.convert("RGBA")
    out.putalpha(matte)

    # Subtle glowing rim frame around portrait plate
    rim = Image.new("RGBA", (nw, nh), (0, 0, 0, 0))
    rd = ImageDraw.Draw(rim)
    rd.rounded_rectangle(
        [inset + 2, inset + 2, nw - inset - 2, nh - inset - 2],
        radius=radius,
        outline=(*c_rim, 165),
        width=max(2, min(nw, nh) // 90),
    )
    return Image.alpha_composite(out, rim)


def _generate_particles(seed_int: int, count: int, env_name: str) -> List[Dict[str, float]]:
    rng = random.Random(seed_int ^ 0xF00D)
    parts: List[Dict[str, float]] = []
    for _ in range(count):
        parts.append(
            {
                "x": rng.uniform(0.0, 1.0),
                "y": rng.uniform(0.0, 1.0),
                "vx": rng.uniform(-0.025, 0.035) if env_name != "rain" else -0.06,
                "vy": rng.uniform(-0.035, -0.008) if env_name != "rain" else rng.uniform(0.32, 0.55),
                "r": rng.uniform(0.004, 0.013),
                "phase": rng.uniform(0.0, 6.28318),
                "alpha": rng.uniform(0.35, 0.90),
            }
        )
    return parts


def _build_vignette_mask(w: int, h: int) -> Image.Image:
    small_w, small_h = max(32, w // 8), max(24, h // 8)
    mask = Image.new("L", (small_w, small_h), 0)
    px = mask.load()
    cx, cy = (small_w - 1) * 0.5, (small_h - 1) * 0.5
    inv_rx, inv_ry = 1.0 / max(cx, 1.0), 1.0 / max(cy, 1.0)
    for y in range(small_h):
        dy = (y - cy) * inv_ry
        for x in range(small_w):
            dx = (x - cx) * inv_rx
            d = math.sqrt(dx * dx + dy * dy)
            v = max(0.0, min(1.0, (d - 0.55) / 0.85))
            px[x, y] = int(round(v * v * 115.0))
    return mask.resize((w, h), Image.Resampling.BILINEAR)


def _camera_offsets(camera_move: str, u: float, framing: str) -> Tuple[float, float, float]:
    """Return normalized (zoom, pan_x_frac, pan_y_frac) for smooth camera choreography."""
    e = _ease_in_out(u)
    base_zoom = {"wide": 0.92, "medium": 1.04, "close_up": 1.18}.get(framing, 1.04)
    if camera_move == "push_in":
        return (base_zoom + 0.12 * e, 0.0, -0.01 * e)
    if camera_move == "pull_out":
        return (base_zoom + 0.14 * (1.0 - e), 0.0, 0.0)
    if camera_move == "pan_right":
        return (base_zoom + 0.05, -0.055 + 0.11 * e, 0.0)
    if camera_move == "pan_left":
        return (base_zoom + 0.05, 0.055 - 0.11 * e, 0.0)
    if camera_move == "dramatic_reveal":
        return (base_zoom + 0.10 * e, -0.03 * (1.0 - e), 0.035 * (1.0 - e))
    if camera_move == "close_up_dialogue":
        return (base_zoom + 0.07 * e, math.sin(u * math.pi) * 0.01, -0.015 * e)
    if camera_move == "dutch_drift":
        return (base_zoom + 0.06 * e, -0.03 + 0.06 * e, math.sin(u * math.pi) * 0.012)
    return (base_zoom + 0.08 * e, 0.0, 0.0)


def _write_synth_bed_wav(out_wav: Path, duration_s: float, sample_rate: int = 48000) -> None:
    """Write a soft stereo procedural ambient bed WAV using existing zero-dep DSP engine."""
    total_samples = max(1, int(round(duration_s * sample_rate)))
    chunk = 48000
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        emitted = 0
        while emitted < total_samples:
            n = min(chunk, total_samples - emitted)
            wf.writeframes(render_audio_chunk(n, sample_rate, emitted, total_samples, channels=2))
            emitted += n


def _master_audio_mix(
    ffmpeg_bin: Path,
    dialogue_events: List[Dict[str, Any]],
    score_wav: Optional[Path],
    bed_wav: Path,
    out_audio_wav: Path,
    total_duration_s: float,
    sample_rate: int = 48000,
) -> None:
    """Mix dialogue stems + sidechain-ducked background score/synth into mastered stereo WAV."""
    cmd: List[str] = [str(ffmpeg_bin), "-y", "-hide_banner", "-loglevel", "error"]
    inputs_filters: List[str] = []

    # Input 0: Music bed (user score looped, or procedural ambient synth bed)
    if score_wav is not None and score_wav.exists():
        cmd.extend(["-stream_loop", "-1", "-i", str(score_wav)])
    else:
        cmd.extend(["-i", str(bed_wav)])

    fade_out_start = max(0.0, total_duration_s - 0.55)
    inputs_filters.append(
        f"[0:a]aresample={sample_rate},aformat=channel_layouts=stereo,"
        f"atrim=0:{total_duration_s:.4f},asetpts=PTS-STARTPTS,"
        f"volume=0.22,afade=t=in:st=0:d=0.35,afade=t=out:st={fade_out_start:.4f}:d=0.55[bed]"
    )

    if dialogue_events:
        d_labels: List[str] = []
        for idx, ev in enumerate(dialogue_events):
            in_idx = idx + 1
            cmd.extend(["-i", str(ev["wav_path"])])
            delay_ms = max(0, int(round(ev["abs_start_s"] * 1000.0)))
            lbl = f"d{idx}"
            inputs_filters.append(
                f"[{in_idx}:a]aresample={sample_rate},aformat=channel_layouts=stereo,"
                f"adelay={delay_ms}|{delay_ms},volume=1.15[{lbl}]"
            )
            d_labels.append(f"[{lbl}]")

        if len(d_labels) == 1:
            inputs_filters.append(f"{d_labels[0]}apad=whole_dur={total_duration_s:.4f},atrim=0:{total_duration_s:.4f}[dlg_raw]")
        else:
            inputs_filters.append(
                f"{''.join(d_labels)}amix=inputs={len(d_labels)}:duration=longest:normalize=0,"
                f"apad=whole_dur={total_duration_s:.4f},atrim=0:{total_duration_s:.4f}[dlg_raw]"
            )

        inputs_filters.append("[dlg_raw]asplit=2[dlg_sc][dlg_mix]")
        inputs_filters.append(
            "[bed][dlg_sc]sidechaincompress=threshold=0.04:ratio=6:attack=25:release=260[bed_duck]"
        )
        inputs_filters.append(
            "[bed_duck][dlg_mix]amix=inputs=2:duration=first:normalize=0,"
            "alimiter=limit=0.95[out]"
        )
    else:
        inputs_filters.append("[bed]alimiter=limit=0.95[out]")

    cmd.extend(
        [
            "-filter_complex",
            ";".join(inputs_filters),
            "-map",
            "[out]",
            "-t",
            f"{total_duration_s:.4f}",
            "-ar",
            str(sample_rate),
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            str(out_audio_wav),
        ]
    )

    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"Audio mastering failed: {(proc.stderr or proc.stdout).strip()}")


def _select_video_encoder_args(output_format: str, codec_pref: str) -> Tuple[List[str], str]:
    fmt = (output_format or "mp4_h264").lower()
    if fmt == "mkv_av1":
        return (["-c:v", "libaom-av1", "-crf", "32", "-cpu-used", "6", "-pix_fmt", "yuv420p"], "libaom-av1")
    if fmt == "mp4_hevc":
        return (["-c:v", "libx265", "-preset", "veryfast", "-crf", "24", "-pix_fmt", "yuv420p"], "libx265")
    # Default fast, universal H.264 MP4
    _ = codec_pref
    return (["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"], "libx264")


def _normalize_shot_clip(
    ffmpeg_bin: Path,
    src_mp4: Path,
    dst_mp4: Path,
    *,
    width: int,
    height: int,
    fps: int,
    duration_s: float,
) -> None:
    """Normalize any remote/cloud MP4 shot clip to exact timeline (W, H, FPS, yuv420p, duration)."""
    vf = (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},fps={fps},format=yuv420p"
    )
    proc = subprocess.run(
        [
            str(ffmpeg_bin),
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-stream_loop",
            "-1",
            "-i",
            str(src_mp4),
            "-t",
            f"{duration_s:.4f}",
            "-vf",
            vf,
            "-an",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "20",
            str(dst_mp4),
        ],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    if proc.returncode != 0 or not dst_mp4.is_file():
        raise RuntimeError(f"Clip normalize failed: {(proc.stderr or proc.stdout).strip()}")


def _render_story_with_provider(
    story_ir: Dict[str, Any],
    output_path: Path,
    provider: Any,
    *,
    keyframes_dir: Path,
    job_id: str,
    output_format: str = "mp4_h264",
    progress_cb: Optional[ProgressCallback] = None,
    tracer: Optional[TraceLogger] = None,
    trace_id: str = "",
) -> Dict[str, Any]:
    """Generate shots via remote/cloud SynthesisProvider, falling back cleanly to Local 2.5D."""
    ffmpeg_bin = find_media_tool("ffmpeg")
    if ffmpeg_bin is None:
        raise RuntimeError("FFmpeg is required for remote clip assembly & mastering.")

    def _emit(stage: str, pct: int, msg: str) -> None:
        if progress_cb is not None:
            progress_cb(stage, pct, msg)

    t0 = time.perf_counter()
    width = max(160, min(3840, int(story_ir.get("width") or 640)))
    height = max(120, min(2160, int(story_ir.get("height") or 360)))
    width += width & 1
    height += height & 1
    fps = max(12, min(60, int(story_ir.get("fps") or 24)))
    shots_in = list(story_ir.get("shots") or [])
    if not shots_in:
        raise ValueError("StoryIR contains zero shots.")

    prot = story_ir.get("protagonist") or {}
    prot_name = str(prot.get("name") or "Protagonist")
    prot_img_path = str(prot.get("image_path") or "") or None
    voice_preset = str(prot.get("voice_preset") or "hero_baritone")
    voice_sample = str(prot.get("voice_sample_path") or "") or None
    style_cfg = get_style_config(
        str(story_ir.get("profile") or "video_production"),
        str(story_ir.get("image_style") or "don_bluth_cel"),
        str(story_ir.get("cinema_look") or "natural_35mm"),
    )
    style_prompt = str(story_ir.get("custom_style_prompt") or style_cfg.get("label") or "")
    score_raw = str(story_ir.get("score_audio_path") or "").strip()
    score_path = Path(score_raw) if (score_raw and Path(score_raw).is_file()) else None
    pid = str(getattr(provider, "provider_id", "remote"))

    output_path = Path(output_path).resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    kf_out_dir = Path(keyframes_dir) / job_id
    kf_out_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix=".cvg_remote_", dir=str(output_path.parent)) as tmp_dir_s:
        tmp_dir = Path(tmp_dir_s)
        _emit("voice", 10, f"Synthesizing dialogue via {pid} (with local fallback)...")
        timeline_shots: List[Dict[str, Any]] = []
        dialogue_events: List[Dict[str, Any]] = []
        voice_engines: List[str] = []
        cursor_frame = 0

        for idx, sh in enumerate(shots_in):
            dlg = str(sh.get("dialogue") or "").strip()
            dlg_start = float(sh.get("dialogue_start_s") or 0.45)
            stem_wav = tmp_dir / f"dlg_{idx + 1:02d}.wav"
            speech_dur = 0.0
            if dlg:
                used_engine = ""
                try:
                    tts_res = provider.synthesize_voice(
                        dlg,
                        stem_wav,
                        voice_preset=voice_preset,
                        voice_sample_path=voice_sample,
                    )
                    used_engine = str(tts_res.get("engine") or f"{pid}_tts")
                    speech_dur = float(tts_res.get("duration_s") or 0.0)
                    if speech_dur <= 0.0 and stem_wav.is_file():
                        with wave.open(str(stem_wav), "rb") as wf:
                            speech_dur = wf.getnframes() / float(wf.getframerate() or 48000)
                except Exception as exc:
                    if tracer is not None:
                        tracer.emit(
                            "WARN",
                            "provider.tts.fallback",
                            f"{pid} TTS failed on shot {idx + 1}; using local SAPI: {exc}",
                            trace_id=trace_id,
                            job_id=job_id,
                            stage="voice",
                        )
                    local_tts = synthesize_dialogue_wav(
                        dlg,
                        stem_wav,
                        voice_preset=voice_preset,
                        sample_rate=48000,
                        tracer=tracer,
                        trace_id=trace_id,
                        job_id=job_id,
                    )
                    used_engine = str(local_tts["engine"])
                    speech_dur = float(local_tts["duration_s"])
                voice_engines.append(used_engine)
                dur_s = max(2.2, dlg_start + speech_dur + 0.55)
                dialogue_events.append(
                    {
                        "wav_path": stem_wav,
                        "abs_start_s": (cursor_frame / float(fps)) + dlg_start,
                        "duration_s": speech_dur,
                    }
                )
            else:
                dur_s = max(1.6, float(sh.get("duration_s") or 2.6))

            n_frames = max(12, int(round(dur_s * fps)))
            timeline_shots.append(
                {
                    **sh,
                    "start_frame": cursor_frame,
                    "num_frames": n_frames,
                    "duration_s": round(n_frames / float(fps), 4),
                    "dialogue_wav": stem_wav if dlg else None,
                    "speech_duration_s": speech_dur,
                }
            )
            cursor_frame += n_frames

        total_frames = cursor_frame
        total_duration_s = total_frames / float(fps)

        # Generate shot keyframes + video clips via provider
        _emit("render", 35, f"Generating {len(timeline_shots)} shot(s) via {pid}...")
        norm_clips: List[Path] = []
        keyframes: List[Dict[str, Any]] = []
        video_engines: List[str] = []
        for idx, sh in enumerate(timeline_shots):
            shot_prompt = (
                f"{prot_name}. {sh.get('action') or ''} "
                f"Environment: {sh.get('environment') or 'forest'}. "
                f"Framing: {sh.get('framing') or 'medium'}. Camera: {sh.get('camera_move') or 'push_in'}."
            ).strip()
            kf_png = kf_out_dir / f"shot_{idx + 1:02d}_{int(sh['start_frame']):04d}.png"
            raw_mp4 = tmp_dir / f"raw_shot_{idx + 1:02d}.mp4"
            norm_mp4 = tmp_dir / f"norm_shot_{idx + 1:02d}.mp4"
            seed = 42 + idx * 13

            if tracer is not None:
                with tracer.span(
                    "provider.shot_keyframe",
                    trace_id=trace_id,
                    job_id=job_id,
                    stage="render",
                    meta={"provider": pid, "shot": idx + 1},
                ):
                    provider.generate_shot_keyframe(
                        shot_prompt,
                        kf_png,
                        reference_image_path=prot_img_path,
                        style_prompt=style_prompt,
                        width=width,
                        height=height,
                        seed=seed,
                    )
            else:
                provider.generate_shot_keyframe(
                    shot_prompt,
                    kf_png,
                    reference_image_path=prot_img_path,
                    style_prompt=style_prompt,
                    width=width,
                    height=height,
                    seed=seed,
                )

            keyframes.append(
                {
                    "act": idx + 1,
                    "kind": "dialogue" if sh.get("dialogue") else "action",
                    "title": str(sh.get("title") or f"Shot {idx + 1}"),
                    "frame_idx": int(sh["start_frame"]),
                    "timestamp_s": round(int(sh["start_frame"]) / float(fps), 2),
                    "url": f"/keyframes/{job_id}/{kf_png.name}",
                    "path": str(kf_png.resolve()),
                }
            )

            vid_res = None
            if tracer is not None:
                with tracer.span(
                    "provider.shot_video",
                    trace_id=trace_id,
                    job_id=job_id,
                    stage="render",
                    meta={"provider": pid, "shot": idx + 1, "duration_s": sh["duration_s"]},
                ):
                    vid_res = provider.generate_shot_video(
                        kf_png,
                        shot_prompt,
                        raw_mp4,
                        duration_s=float(sh["duration_s"]),
                        fps=fps,
                        audio_path=sh.get("dialogue_wav"),
                        lipsync_route=str(sh.get("lipsync_route") or "joint_audio_video"),
                        seed=seed,
                    )
            else:
                vid_res = provider.generate_shot_video(
                    kf_png,
                    shot_prompt,
                    raw_mp4,
                    duration_s=float(sh["duration_s"]),
                    fps=fps,
                    audio_path=sh.get("dialogue_wav"),
                    lipsync_route=str(sh.get("lipsync_route") or "joint_audio_video"),
                    seed=seed,
                )
            video_engines.append(str((vid_res or {}).get("engine") or f"{pid}_video"))

            # Optional lip-sync post-pass for dialogue shots if clip lacks embedded audio
            clip_for_norm = raw_mp4
            if sh.get("dialogue_wav") and not (vid_res or {}).get("has_audio", False):
                ls_mp4 = tmp_dir / f"ls_shot_{idx + 1:02d}.mp4"
                try:
                    provider.apply_lipsync(
                        raw_mp4,
                        Path(sh["dialogue_wav"]),
                        ls_mp4,
                        lipsync_route=str(sh.get("lipsync_route") or "human_driver"),
                    )
                    if ls_mp4.is_file() and ls_mp4.stat().st_size > 100:
                        clip_for_norm = ls_mp4
                except Exception:
                    pass

            _normalize_shot_clip(
                ffmpeg_bin,
                clip_for_norm,
                norm_mp4,
                width=width,
                height=height,
                fps=fps,
                duration_s=float(sh["duration_s"]),
            )
            norm_clips.append(norm_mp4)
            _emit("render", 35 + int(45 * ((idx + 1) / len(timeline_shots))), f"Rendered shot {idx + 1}/{len(timeline_shots)} via {pid}")

        # Master audio + concat video clips atomically into output_path
        _emit("audio", 82, f"Mastering 48 kHz audio ({len(dialogue_events)} stem(s)) & assembling MP4...")
        bed_wav = tmp_dir / "synth_bed.wav"
        if score_path is None:
            _write_synth_bed_wav(bed_wav, total_duration_s, sample_rate=48000)
        master_wav = tmp_dir / "master_audio.wav"
        _master_audio_mix(
            ffmpeg_bin,
            dialogue_events,
            score_path,
            bed_wav,
            master_wav,
            total_duration_s,
            sample_rate=48000,
        )

        concat_list = tmp_dir / "concat.txt"
        concat_list.write_text(
            "\n".join(f"file '{str(c).replace(chr(39), '')}'" for c in norm_clips),
            encoding="utf-8",
        )
        temp_out = tmp_dir / f"final_out{output_path.suffix}"
        v_args, codec_used = _select_video_encoder_args(output_format, "auto")
        a_args = ["-c:a", "libopus", "-b:a", "128k"] if output_path.suffix.lower() == ".mkv" else ["-c:a", "aac", "-b:a", "192k"]
        fs_args = ["-movflags", "+faststart"] if output_path.suffix.lower() == ".mp4" else []
        proc = subprocess.run(
            [
                str(ffmpeg_bin),
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_list),
                "-i",
                str(master_wav),
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
                *v_args,
                *a_args,
                *fs_args,
                "-shortest",
                str(temp_out),
            ],
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
        if proc.returncode != 0 or not temp_out.is_file():
            raise RuntimeError(f"Final remote concat/mux failed: {(proc.stderr or proc.stdout).strip()}")

        _emit("verify", 92, "Verifying assembled film via ffprobe...")
        info = verify_compressed_media(temp_out, width, height, total_frames, float(fps))
        _atomic_move_file(temp_out, output_path)

    elapsed = time.perf_counter() - t0
    file_mb = round(output_path.stat().st_size / (1024 * 1024), 2)
    render_fps = round(total_frames / max(elapsed, 1e-4), 1)
    _emit("done", 100, f"Remote ({pid}) film ready: {output_path.name} ({file_mb} MB, {elapsed:.2f}s)")
    return {
        "output_path": str(output_path),
        "total_frames": total_frames,
        "duration_s": round(total_duration_s, 3),
        "elapsed_s": round(elapsed, 2),
        "render_fps": render_fps,
        "file_size_mb": file_mb,
        "av_sync_ms": info["av_sync_ms"],
        "codec_used": f"{codec_used} + {info['audio_codec']} ({', '.join(sorted(set(video_engines)))})",
        "video_codec": info["video_codec"],
        "audio_codec": info["audio_codec"],
        "keyframes": keyframes,
        "voice_engines": sorted(set(voice_engines)),
        "effective_animation_style": str(story_ir.get("animation_style") or "generative_2d_i2v"),
        "shots_rendered": len(timeline_shots),
        "effective_backend": pid,
    }


def render_story_local_25d(
    story_ir: Dict[str, Any],
    output_path: Path,
    *,
    keyframes_dir: Path,
    job_id: str,
    output_format: str = "mp4_h264",
    progress_cb: Optional[ProgressCallback] = None,
    tracer: Optional[TraceLogger] = None,
    trace_id: str = "",
    provider: Optional[Any] = None,
) -> Dict[str, Any]:
    """Render a complete voiced film via `provider` (if given) or Local 2.5D default."""
    if provider is not None:
        return _render_story_with_provider(
            story_ir,
            output_path,
            provider,
            keyframes_dir=keyframes_dir,
            job_id=job_id,
            output_format=output_format,
            progress_cb=progress_cb,
            tracer=tracer,
            trace_id=trace_id,
        )
    ffmpeg_bin = find_media_tool("ffmpeg")
    if ffmpeg_bin is None:
        raise RuntimeError(
            r"FFmpeg is required for local 2.5D video encoding. Install FFmpeg on PATH or G:\Program Files\FFmpeg\bin."
        )

    def _emit(stage: str, pct: int, msg: str) -> None:
        if progress_cb is not None:
            progress_cb(stage, pct, msg)

    t0 = time.perf_counter()
    width = max(160, min(3840, int(story_ir.get("width") or 640)))
    height = max(120, min(2160, int(story_ir.get("height") or 360)))
    width += width & 1
    height += height & 1
    fps = max(12, min(60, int(story_ir.get("fps") or 24)))
    profile = str(story_ir.get("profile") or "animation_2d")
    title = str(story_ir.get("title") or "Untitled CVG Film")
    subtitles_on = bool(story_ir.get("subtitles", True))
    eff_anim = str(story_ir.get("effective_animation_style") or story_ir.get("animation_style") or "parallax_25d")
    on_twos = eff_anim == "on_twos_cel"
    dialogue_boost = eff_anim == "dialogue_cutout"

    style_cfg = get_style_config(
        profile,
        str(story_ir.get("image_style") or "don_bluth_cel"),
        str(story_ir.get("cinema_look") or "natural_35mm"),
    )
    pal = style_cfg.get("palette") or {}
    c_acc = _hex_to_rgb(str(pal.get("accent") or "#f59e0b"))
    c_rim = _hex_to_rgb(str(pal.get("rim") or "#fde68a"))
    seed_int = int(hashlib.sha256(str(story_ir.get("seed_hash") or title).encode("utf-8")).hexdigest()[:8], 16)

    prot = story_ir.get("protagonist") or {}
    prot_name = str(prot.get("name") or "Protagonist")
    prot_img_path = str(prot.get("image_path") or "")
    voice_preset = str(prot.get("voice_preset") or "hero_baritone")
    voice_sample = str(prot.get("voice_sample_path") or "") or None
    score_raw = str(story_ir.get("score_audio_path") or "").strip()
    score_path = Path(score_raw) if (score_raw and Path(score_raw).is_file()) else None

    shots_in = list(story_ir.get("shots") or [])
    if not shots_in:
        raise ValueError("StoryIR contains zero shots.")

    output_path = Path(output_path).resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    kf_out_dir = Path(keyframes_dir) / job_id
    kf_out_dir.mkdir(parents=True, exist_ok=True)

    if tracer is not None:
        tracer.emit(
            "INFO",
            "story.pipeline.start",
            f"Starting local 2.5D pipeline ({len(shots_in)} shots, {width}x{height}@{fps}fps)",
            trace_id=trace_id,
            job_id=job_id,
            stage="ingest",
            meta={
                "profile": profile,
                "style": story_ir.get("image_style"),
                "animation": eff_anim,
                "output_path": str(output_path),
                "temp_dir_root": str(output_path.parent),
                "target_free_mb": _free_disk_mb(output_path.parent),
                "output_format": output_format,
            },
        )

    # Create temp working directory on the SAME drive/folder as output_path so
    # large stems never hit C: and final os.replace() stays atomic (no WinError 17).
    with tempfile.TemporaryDirectory(prefix=".cvg_cinema_", dir=str(output_path.parent)) as tmp_dir_s:
        tmp_dir = Path(tmp_dir_s)

        # ------------------------------------------------------------------
        # Stage 1: Audio-First Voice Synthesis & Exact Timing Lock
        # ------------------------------------------------------------------
        _emit("voice", 10, f"Synthesizing dialogue voice track ({voice_preset})...")
        timeline_shots: List[Dict[str, Any]] = []
        dialogue_events: List[Dict[str, Any]] = []
        voice_engines: List[str] = []
        cursor_frame = 0

        voice_span_cm = (
            tracer.span("story.voice", trace_id=trace_id, job_id=job_id, stage="voice")
            if tracer is not None
            else None
        )
        if voice_span_cm is not None:
            voice_span_cm.__enter__()
        try:
            for idx, sh in enumerate(shots_in):
                dlg = str(sh.get("dialogue") or "").strip()
                dlg_start = float(sh.get("dialogue_start_s") or 0.45)
                shot_env_rms: List[float] = []
                speech_dur = 0.0

                if dlg:
                    stem_wav = tmp_dir / f"dlg_{idx + 1:02d}.wav"
                    tts = synthesize_dialogue_wav(
                        dlg,
                        stem_wav,
                        voice_preset=voice_preset,
                        voice_sample_path=voice_sample,
                        compute_backend=str(story_ir.get("compute_backend") or "local"),
                        sample_rate=48000,
                        tracer=tracer,
                        trace_id=trace_id,
                        job_id=job_id,
                    )
                    voice_engines.append(str(tts["engine"]))
                    speech_dur = float(tts["duration_s"])
                    shot_env_rms = analyze_wav_envelope(stem_wav, fps)
                    dur_s = max(2.2, dlg_start + speech_dur + 0.55)
                    dialogue_events.append(
                        {
                            "wav_path": stem_wav,
                            "abs_start_s": (cursor_frame / float(fps)) + dlg_start,
                            "duration_s": speech_dur,
                        }
                    )
                    _emit(
                        "voice",
                        10 + int(18 * ((idx + 1) / len(shots_in))),
                        f"Shot {idx + 1}: voiced ({speech_dur:.2f}s via {tts['engine']})",
                    )
                else:
                    dur_s = max(1.6, float(sh.get("duration_s") or 2.6))

                n_frames = max(12, int(round(dur_s * fps)))
                timeline_shots.append(
                    {
                        **sh,
                        "start_frame": cursor_frame,
                        "num_frames": n_frames,
                        "duration_s": round(n_frames / float(fps), 4),
                        "dialogue_start_s": dlg_start,
                        "speech_duration_s": speech_dur,
                        "speech_envelope": shot_env_rms,
                    }
                )
                cursor_frame += n_frames
        except BaseException as exc:
            if voice_span_cm is not None:
                voice_span_cm.__exit__(type(exc), exc, exc.__traceback__)
            raise
        else:
            if voice_span_cm is not None:
                voice_span_cm.__exit__(None, None, None)

        total_frames = cursor_frame
        total_duration_s = total_frames / float(fps)

        # ------------------------------------------------------------------
        # Stage 2: Audio Mastering (Dialogue + Sidechain-Ducked Score/Synth)
        # ------------------------------------------------------------------
        _emit("audio", 32, f"Mastering 48 kHz audio ({len(dialogue_events)} dialogue stem(s))...")
        bed_wav = tmp_dir / "synth_bed.wav"
        master_wav = tmp_dir / "master_audio.wav"
        audio_span_cm = (
            tracer.span(
                "story.audio_master",
                trace_id=trace_id,
                job_id=job_id,
                stage="audio",
                meta={"dialogue_stems": len(dialogue_events), "has_score": score_path is not None},
            )
            if tracer is not None
            else None
        )
        if audio_span_cm is not None:
            audio_span_cm.__enter__()
        try:
            if score_path is None:
                _write_synth_bed_wav(bed_wav, total_duration_s, sample_rate=48000)
            _master_audio_mix(
                ffmpeg_bin,
                dialogue_events,
                score_path,
                bed_wav,
                master_wav,
                total_duration_s,
                sample_rate=48000,
            )
        except BaseException as exc:
            if audio_span_cm is not None:
                audio_span_cm.__exit__(type(exc), exc, exc.__traceback__)
            raise
        else:
            if audio_span_cm is not None:
                audio_span_cm.__exit__(None, None, None)

        # ------------------------------------------------------------------
        # Stage 3: Precompute 3-Plane Assets & Stream RGB24 Frames to FFmpeg
        # ------------------------------------------------------------------
        _emit("render", 40, f"Rendering {total_frames} frames ({width}x{height} @ {fps} fps, {eff_anim})...")
        assets_span_cm = (
            tracer.span("story.assets_prep", trace_id=trace_id, job_id=job_id, stage="render")
            if tracer is not None
            else None
        )
        if assets_span_cm is not None:
            assets_span_cm.__enter__()
        try:
            bw = int(round(width * 1.28))
            bh = int(round(height * 1.28))
            ambient_src: Optional[Image.Image] = None
            if prot_img_path and Path(prot_img_path).is_file():
                try:
                    ambient_src = Image.open(prot_img_path)
                    ambient_src.load()
                except Exception:
                    ambient_src = None

            backdrop_cache: Dict[str, Image.Image] = {}
            hero_base = _prepare_protagonist_plate(prot_img_path, prot_name, style_cfg, int(height * 0.78))
            vig_mask = _build_vignette_mask(width, height)
            vig_layer = Image.new("RGB", (width, height), (0, 0, 0))

            bar_h = max(0, int(round(height * 0.06))) if profile == "video_production" else 0
            title_font = _load_font(max(18, height // 14), bold=True)
            sub_kicker_font = _load_font(max(11, height // 30), bold=True)
            dlg_font = _load_font(max(13, height // 24), bold=False)
            dlg_speaker_font = _load_font(max(11, height // 29), bold=True)
        except BaseException as exc:
            if assets_span_cm is not None:
                assets_span_cm.__exit__(type(exc), exc, exc.__traceback__)
            raise
        else:
            if assets_span_cm is not None:
                assets_span_cm.__exit__(None, None, None)

        temp_out = tmp_dir / f"final_out{output_path.suffix}"
        v_args, codec_used = _select_video_encoder_args(output_format, "auto")
        audio_args = (
            ["-c:a", "libopus", "-b:a", "128k"]
            if output_path.suffix.lower() == ".mkv"
            else ["-c:a", "aac", "-b:a", "192k"]
        )
        faststart_args = ["-movflags", "+faststart"] if output_path.suffix.lower() == ".mp4" else []

        ff_cmd = [
            str(ffmpeg_bin),
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            f"{width}x{height}",
            "-r",
            str(fps),
            "-i",
            "pipe:0",
            "-i",
            str(master_wav),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            *v_args,
            *audio_args,
            *faststart_args,
            "-shortest",
            str(temp_out),
        ]

        enc_t0 = time.perf_counter()
        proc = subprocess.Popen(
            ff_cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        stderr_chunks: List[bytes] = []

        def _drain_stderr() -> None:
            assert proc.stderr is not None
            while True:
                chunk = proc.stderr.read(4096)
                if not chunk:
                    break
                stderr_chunks.append(chunk)

        drainer = threading.Thread(target=_drain_stderr, daemon=True)
        drainer.start()

        keyframes: List[Dict[str, Any]] = []
        assert proc.stdin is not None
        enc_span_cm = (
            tracer.span(
                "story.encode_frames",
                trace_id=trace_id,
                job_id=job_id,
                stage="render",
                meta={"frames": total_frames, "codec": codec_used, "on_twos": on_twos},
            )
            if tracer is not None
            else None
        )
        if enc_span_cm is not None:
            enc_span_cm.__enter__()
        try:
            for s_idx, sh in enumerate(timeline_shots):
                env_name = str(sh.get("environment") or "forest")
                if env_name not in backdrop_cache:
                    backdrop_cache[env_name] = _build_environment_backdrop(
                        env_name, style_cfg, bw, bh, ambient_src, seed_int + s_idx * 31
                    )
                bg_img = backdrop_cache[env_name]
                particles = _generate_particles(seed_int + s_idx * 97, 26, env_name)

                n_f = int(sh["num_frames"])
                start_f = int(sh["start_frame"])
                dlg = str(sh.get("dialogue") or "")
                speaker = str(sh.get("speaker") or prot_name).upper()
                dlg_start = float(sh.get("dialogue_start_s") or 0.45)
                speech_dur = float(sh.get("speech_duration_s") or 0.0)
                env_rms: List[float] = list(sh.get("speech_envelope") or [])
                framing = str(sh.get("framing") or "medium")
                cam_move = str(sh.get("camera_move") or "push_in")

                # Choose representative keyframe at mid-dialogue (or shot midpoint)
                if dlg and speech_dur > 0.1:
                    kf_local = min(n_f - 1, max(0, int(round((dlg_start + speech_dur * 0.45) * fps))))
                else:
                    kf_local = n_f // 2

                cached_bytes: Optional[bytes] = None
                for lf in range(n_f):
                    if on_twos and (lf % 2 == 1) and cached_bytes is not None:
                        proc.stdin.write(cached_bytes)
                        continue

                    u = lf / max(1, n_f - 1)
                    t_local = lf / float(fps)
                    t_global = (start_f + lf) / float(fps)

                    # Speaking RMS energy locked to exact synthesized audio frame
                    rms = 0.0
                    if dlg and t_local >= dlg_start:
                        env_idx = int(round((t_local - dlg_start) * fps))
                        if 0 <= env_idx < len(env_rms):
                            rms = env_rms[env_idx]

                    zoom, pan_x, pan_y = _camera_offsets(cam_move, u, framing)

                    # Plane 0: Overscanned Backdrop crop (1.0x parallax speed)
                    crop_w = int(round(bw / (1.08 + (zoom - 0.92) * 0.42)))
                    crop_h = int(round(bh / (1.08 + (zoom - 0.92) * 0.42)))
                    crop_w = max(width // 2, min(bw, crop_w))
                    crop_h = max(height // 2, min(bh, crop_h))
                    cx_off = int(round((bw - crop_w) * 0.5 + pan_x * (bw - crop_w) * 1.1))
                    cy_off = int(round((bh - crop_h) * 0.5 + pan_y * (bh - crop_h) * 1.1))
                    cx_off = max(0, min(bw - crop_w, cx_off))
                    cy_off = max(0, min(bh - crop_h, cy_off))
                    frame = bg_img.crop((cx_off, cy_off, cx_off + crop_w, cy_off + crop_h)).resize(
                        (width, height), Image.Resampling.BILINEAR
                    )

                    # Plane 1: Protagonist Hero Plate (1.35x parallax + breathing + speech energy)
                    breath = math.sin(t_global * 2.8) * 0.008
                    speak_lift = rms * (0.045 if dialogue_boost else 0.022)
                    hero_scale = max(0.55, min(1.38, zoom * 0.88 + breath + speak_lift * 0.35))
                    hw = max(32, int(round(hero_base.width * hero_scale)))
                    hh = max(32, int(round(hero_base.height * hero_scale)))
                    hero = hero_base.resize((hw, hh), Image.Resampling.BILINEAR)

                    if rms > 0.08:
                        # Subtle speaking illumination pulse locked directly to voice loudness
                        bright_boost = 1.0 + rms * (0.14 if dialogue_boost else 0.07)
                        r, g, b, a = hero.split()
                        rgb_part = ImageEnhance.Brightness(Image.merge("RGB", (r, g, b))).enhance(bright_boost)
                        hero = Image.merge("RGBA", (*rgb_part.split(), a))

                    hx = int(round((width - hw) * 0.5 - pan_x * width * 0.55))
                    hy = int(
                        round(
                            (height - hh) * (0.56 if framing == "wide" else 0.48)
                            - pan_y * height * 0.45
                            - math.sin(t_global * 2.8) * (height * 0.008)
                            - rms * (height * (0.024 if dialogue_boost else 0.012))
                        )
                    )
                    frame_rgba = frame.convert("RGBA")
                    frame_rgba.alpha_composite(hero, dest=(hx, hy))

                    # Plane 2: Foreground Parallax Atmospheric Particles (1.75x parallax)
                    ov = Image.new("RGBA", (width, height), (0, 0, 0, 0))
                    od = ImageDraw.Draw(ov)
                    for pt in particles:
                        px = ((pt["x"] + t_global * pt["vx"] - pan_x * 1.35) % 1.0) * width
                        py = ((pt["y"] + t_global * pt["vy"] - pan_y * 1.15) % 1.0) * height
                        twinkle = 0.55 + 0.45 * math.sin(t_global * 3.1 + pt["phase"])
                        al = int(round(255 * pt["alpha"] * twinkle * 0.58))
                        if env_name == "rain":
                            ln = max(6, int(pt["r"] * height * 2.6))
                            od.line([(px, py), (px - ln * 0.25, py + ln)], fill=(200, 225, 245, al), width=1)
                        else:
                            rr = max(1.5, pt["r"] * min(width, height))
                            od.ellipse([px - rr, py - rr, px + rr, py + rr], fill=(*c_rim, al))

                    # Subtle audio-driven vocal indicator dot when speaking in dialogue_cutout mode
                    if dlg and rms > 0.08:
                        bar_w = int(round(min(width * 0.22, 14 + rms * width * 0.16)))
                        by = height - bar_h - (int(height * 0.16) if subtitles_on else int(height * 0.06))
                        bx0 = (width - bar_w) // 2
                        od.rounded_rectangle(
                            [bx0, by, bx0 + bar_w, by + max(3, height // 90)],
                            radius=3,
                            fill=(*c_acc, int(110 + rms * 130)),
                        )

                    # Opening Title Card fade on Shot 1
                    if s_idx == 0 and t_local < 1.8:
                        alpha_f = 1.0 if t_local < 1.1 else max(0.0, 1.0 - (t_local - 1.1) / 0.7)
                        a_int = int(round(alpha_f * 240))
                        kicker = "2D ANIMATION · LOCAL 2.5D" if profile == "animation_2d" else "TRUE VIDEO · LOCAL PREVIZ"
                        od.text((int(width * 0.05), int(height * 0.08)), kicker, fill=(*c_acc, a_int), font=sub_kicker_font)
                        od.text((int(width * 0.05), int(height * 0.13)), title[:46], fill=(245, 248, 252, a_int), font=title_font)

                    # Timed Dialogue Subtitle Bar
                    if subtitles_on and dlg and (dlg_start - 0.08) <= t_local <= (dlg_start + speech_dur + 0.25):
                        lines = _wrap_text(od, dlg, dlg_font, int(width * 0.80))
                        if lines:
                            line_h = max(16, int(height * 0.055))
                            pad_y = max(6, height // 45)
                            box_h = pad_y * 2 + line_h * len(lines) + max(13, height // 28)
                            box_y1 = height - bar_h - max(8, height // 36)
                            box_y0 = box_y1 - box_h
                            box_x0 = int(width * 0.08)
                            box_x1 = int(width * 0.92)
                            od.rounded_rectangle(
                                [box_x0, box_y0, box_x1, box_y1],
                                radius=max(6, height // 42),
                                fill=(8, 12, 20, 188),
                                outline=(*c_rim, 95),
                                width=1,
                            )
                            od.text((box_x0 + 14, box_y0 + pad_y - 2), speaker, fill=(*c_acc, 245), font=dlg_speaker_font)
                            ty = box_y0 + pad_y + max(13, height // 28)
                            for ln in lines:
                                od.text((box_x0 + 14, ty), ln, fill=(248, 250, 252, 250), font=dlg_font)
                                ty += line_h

                    # Subtle 2.39-style cinema letterbox for Profile 3
                    if bar_h > 0:
                        od.rectangle([0, 0, width, bar_h], fill=(0, 0, 0, 255))
                        od.rectangle([0, height - bar_h, width, height], fill=(0, 0, 0, 255))

                    # Compose particles/UI, apply soft radial vignette & crossfade at shot boundaries
                    comp = Image.alpha_composite(frame_rgba, ov).convert("RGB")
                    comp = Image.composite(vig_layer, comp, vig_mask)
                    if lf < 5 and s_idx > 0:
                        comp = ImageEnhance.Brightness(comp).enhance(0.55 + 0.45 * (lf / 5.0))
                    elif lf >= n_f - 4 and s_idx < len(timeline_shots) - 1:
                        comp = ImageEnhance.Brightness(comp).enhance(0.55 + 0.45 * ((n_f - 1 - lf) / 4.0))

                    # Save representative keyframe PNG directly from rendered compositor
                    if lf == kf_local:
                        g_idx = start_f + lf
                        kf_name = f"shot_{s_idx + 1:02d}_{g_idx:04d}.png"
                        kf_path = kf_out_dir / kf_name
                        comp.save(kf_path, format="PNG")
                        keyframes.append(
                            {
                                "act": s_idx + 1,
                                "kind": "dialogue" if dlg else "action",
                                "title": str(sh.get("title") or f"Shot {s_idx + 1}"),
                                "frame_idx": g_idx,
                                "timestamp_s": round(g_idx / float(fps), 2),
                                "url": f"/keyframes/{job_id}/{kf_name}",
                                "path": str(kf_path.resolve()),
                            }
                        )

                    raw_bytes = comp.tobytes()
                    if on_twos:
                        cached_bytes = raw_bytes
                    proc.stdin.write(raw_bytes)

                    done = start_f + lf + 1
                    if done == total_frames or (done % max(1, total_frames // 16) == 0):
                        pct = 40 + int(45 * (done / max(1, total_frames)))
                        _emit("render", pct, f"Encoded frame {done}/{total_frames} (shot {s_idx + 1}/{len(timeline_shots)})")

            proc.stdin.close()
        except BaseException as exc:
            if proc.stdin and not proc.stdin.closed:
                proc.stdin.close()
            proc.kill()
            proc.wait(timeout=5)
            drainer.join(timeout=2)
            if enc_span_cm is not None:
                enc_span_cm.__exit__(type(exc), exc, exc.__traceback__)
            raise

        ret = proc.wait(timeout=180)
        drainer.join(timeout=5)
        enc_ms = (time.perf_counter() - enc_t0) * 1000.0
        err_txt = b"".join(stderr_chunks).decode("utf-8", errors="replace").strip()
        if tracer is not None:
            tracer.log_subprocess(
                "ffmpeg_encode_25d",
                ff_cmd,
                ret,
                enc_ms,
                stderr_tail=err_txt,
                trace_id=trace_id,
                job_id=job_id,
                stage="render",
                meta={"temp_size_bytes": temp_out.stat().st_size if temp_out.exists() else 0},
            )
        if ret != 0:
            err = RuntimeError(f"FFmpeg encode failed (code {ret}): {err_txt}")
            if enc_span_cm is not None:
                enc_span_cm.__exit__(type(err), err, None)
            raise err
        if enc_span_cm is not None:
            enc_span_cm.__exit__(None, None, None)

        # ------------------------------------------------------------------
        # Stage 4: Verify Compressed Output & Atomically Move Into Place
        # ------------------------------------------------------------------
        _emit("verify", 90, "Verifying output container & A/V sync via ffprobe...")
        if tracer is not None:
            with tracer.span("story.ffprobe_verify", trace_id=trace_id, job_id=job_id, stage="verify"):
                info = verify_compressed_media(temp_out, width, height, total_frames, float(fps))
        else:
            info = verify_compressed_media(temp_out, width, height, total_frames, float(fps))

        move_mode = "replace"
        if tracer is not None:
            with tracer.span(
                "story.atomic_move",
                trace_id=trace_id,
                job_id=job_id,
                stage="verify",
                meta={"src": str(temp_out), "dst": str(output_path)},
            ):
                move_mode = _atomic_move_file(temp_out, output_path)
            tracer.emit(
                "INFO",
                "story.atomic_move.mode",
                f"Moved output via {move_mode}",
                trace_id=trace_id,
                job_id=job_id,
                stage="verify",
                meta={"mode": move_mode, "size_bytes": output_path.stat().st_size},
            )
        else:
            _atomic_move_file(temp_out, output_path)

    elapsed = time.perf_counter() - t0
    file_mb = round(output_path.stat().st_size / (1024 * 1024), 2)
    render_fps = round(total_frames / max(elapsed, 1e-4), 1)
    _emit("done", 100, f"Local 2.5D film ready: {output_path.name} ({file_mb} MB, {elapsed:.2f}s)")

    return {
        "output_path": str(output_path),
        "total_frames": total_frames,
        "duration_s": round(total_duration_s, 3),
        "elapsed_s": round(elapsed, 2),
        "render_fps": render_fps,
        "file_size_mb": file_mb,
        "av_sync_ms": info["av_sync_ms"],
        "codec_used": f"{codec_used} + {info['audio_codec']}",
        "video_codec": info["video_codec"],
        "audio_codec": info["audio_codec"],
        "keyframes": keyframes,
        "voice_engines": sorted(set(voice_engines)),
        "effective_animation_style": eff_anim,
        "shots_rendered": len(timeline_shots),
    }
