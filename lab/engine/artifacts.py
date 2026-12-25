"""
Universal Artifact-to-Scene-IR Compiler Frontend (Zero External Dependencies)
=============================================================================
Ingests ANY file (or directory of files) and deterministically compiles each
artifact into a typed, canonical Scene IR JSON structure consumed by the native
Rust HD renderer (`pure_code_video_rs --scene-ir ...`) or future backends.

Guaranteed total input coverage via 5 canonical adapters:
  - document (.md, .txt, .rst)
  - code     (.py, .rs, .js, .ts, .c, .cpp, .h, .go, .toml, .yaml, .sh, .ps1)
  - data     (.csv, .tsv, .json)
  - audio    (.wav via stdlib wave)
  - binary   (universal fallback: magic bytes, Shannon entropy, byte spectrum)
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re
import struct
import wave
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

SCHEMA_VERSION = "0.6.0"
VALID_AUDIO_MODES = ("mix", "passthrough", "synth")

DOC_EXTS = {".md", ".markdown", ".txt", ".rst"}
CODE_EXTS = {
    ".py": "PYTHON",
    ".rs": "RUST",
    ".js": "JS",
    ".ts": "TS",
    ".tsx": "TSX",
    ".jsx": "JSX",
    ".c": "C",
    ".cpp": "C++",
    ".h": "HEADER",
    ".go": "GO",
    ".toml": "TOML",
    ".yaml": "YAML",
    ".yml": "YAML",
    ".sh": "SHELL",
    ".ps1": "PWSH",
    ".css": "CSS",
    ".html": "HTML",
    ".sql": "SQL",
}
DATA_EXTS = {".csv", ".tsv", ".json"}
AUDIO_EXTS = {".wav"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}

# Consistent sRGB accent colors per artifact kind
ACCENTS: Dict[str, List[float]] = {
    "overview": [0.24, 0.76, 0.99],  # Cyan
    "document": [0.36, 0.68, 0.99],  # Sky blue
    "code": [0.66, 0.50, 0.99],      # Violet
    "data": [0.28, 0.90, 0.68],      # Mint
    "audio": [0.98, 0.72, 0.28],     # Amber
    "image": [0.98, 0.54, 0.72],     # Rose
    "binary": [0.98, 0.46, 0.30],    # Coral
}

_ASCII_MAP = {
    "\u2014": "-",
    "\u2013": "-",
    "\u2018": "'",
    "\u2019": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u2022": "*",
    "\u2026": "...",
    "\u2192": "->",
    "\u2194": "<->",
    "\u00d7": "x",
    "\u00b7": "-",
    "\u2264": "<=",
    "\u2265": ">=",
    "\u2260": "!=",
    "\u00b0": "deg",
    "\u00b1": "+/-",
    "\u2248": "~",
}


def ascii_clean(text: str, max_len: int = 80) -> str:
    """Normalize arbitrary Unicode text into crisp, readable ASCII for bitmap glyphs."""
    out_chars: List[str] = []
    for ch in text:
        if ch in _ASCII_MAP:
            out_chars.append(_ASCII_MAP[ch])
        elif ch == "\t":
            out_chars.append("  ")
        elif 32 <= ord(ch) <= 126:
            out_chars.append(ch)
        elif ch in ("\r", "\n"):
            out_chars.append(" ")
        else:
            out_chars.append(" ")
    cleaned = " ".join("".join(out_chars).split())
    if len(cleaned) > max_len:
        cleaned = cleaned[: max(max_len - 3, 1)].rstrip() + "..."
    return cleaned


def ascii_clean_preserve_indent(text: str, max_len: int = 64) -> str:
    """Normalize code lines while preserving leading indentation spaces."""
    expanded = text.replace("\t", "  ").rstrip("\r\n")
    out_chars: List[str] = []
    for ch in expanded:
        if ch in _ASCII_MAP:
            out_chars.append(_ASCII_MAP[ch])
        elif 32 <= ord(ch) <= 126:
            out_chars.append(ch)
        else:
            out_chars.append(" ")
    s = "".join(out_chars)
    if len(s) > max_len:
        s = s[: max(max_len - 3, 1)] + "..."
    return s


def fmt_bytes(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024.0:.1f} KB"
    return f"{num_bytes / (1024.0 * 1024.0):.2f} MB"


def fmt_num(val: float) -> str:
    av = abs(val)
    if av >= 1_000_000:
        return f"{val / 1_000_000:.1f}M"
    if av >= 10_000:
        return f"{val / 1_000:.1f}K"
    if float(val).is_integer():
        return f"{int(val)}"
    if av >= 100:
        return f"{val:.0f}"
    if av >= 10:
        return f"{val:.1f}"
    return f"{val:.2f}"


def _classify(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in DOC_EXTS:
        return "document"
    if ext in CODE_EXTS:
        return "code"
    if ext in DATA_EXTS:
        return "data"
    if ext in AUDIO_EXTS:
        return "audio"
    if ext in IMAGE_EXTS:
        return "image"
    return "binary"


def _parse_document(path: Path, raw: bytes) -> Dict[str, Any]:
    text = raw.decode("utf-8", errors="replace")
    lines = text.splitlines()
    words = len(text.split())
    headings: List[str] = []
    section_lengths: List[Tuple[str, int]] = []
    cur_head = path.stem.upper()
    cur_len = 0

    for line in lines:
        s = line.strip()
        if s.startswith("#"):
            if cur_len > 0 or section_lengths:
                section_lengths.append((cur_head, max(cur_len, 1)))
            stripped = ascii_clean(s.lstrip("#").strip(), 38)
            if stripped:
                headings.append(stripped)
                cur_head = stripped
            cur_len = 0
        else:
            cur_len += len(s.split())
    if cur_len > 0 or not section_lengths:
        section_lengths.append((cur_head, max(cur_len, 1)))

    # Fallback outline lines for plain .txt without headings
    if not headings:
        for line in lines:
            st = ascii_clean(line.strip(), 52)
            if len(st) > 8:
                headings.append(st)
            if len(headings) >= 6:
                break

    bars = [
        {"label": ascii_clean(h, 12), "value": float(v)}
        for h, v in section_lengths[:10]
    ]
    return {
        "kind": "document",
        "title": ascii_clean(path.name.upper(), 36),
        "subtitle": ascii_clean(headings[0] if headings else "TEXT DOCUMENT", 48),
        "accent_rgb": ACCENTS["document"],
        "metrics": [
            {"label": "LINES", "value": str(len(lines))},
            {"label": "WORDS", "value": str(words)},
            {"label": "SECTIONS", "value": str(max(len(headings), 1))},
        ],
        "lines": [ascii_clean(h, 46) for h in headings[:6]],
        "bars": bars,
    }


def _parse_code(path: Path, raw: bytes) -> Dict[str, Any]:
    lang = CODE_EXTS.get(path.suffix.lower(), "CODE")
    text = raw.decode("utf-8", errors="replace")
    lines = text.splitlines()
    non_empty = [ln for ln in lines if ln.strip()]
    fn_pat = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?(?:def|fn|function|class|struct|enum)\s+\w+")
    fn_count = sum(1 for ln in lines if fn_pat.match(ln))
    comment_count = sum(1 for ln in lines if ln.strip().startswith(("#", "//", "/*", "*")))

    # Pick informative excerpt lines (skip huge banner comments or blanks)
    excerpt: List[str] = []
    for ln in lines:
        st = ln.strip()
        if not st or st.startswith(("///", "//!", '"""', "'''")):
            continue
        if st.startswith(("#!", "/*")):
            continue
        excerpt.append(ascii_clean_preserve_indent(ln, 50))
        if len(excerpt) >= 7:
            break
    if not excerpt:
        excerpt = [ascii_clean_preserve_indent(ln, 50) for ln in non_empty[:7]]

    # 16-bucket line-length profile across the file (captures structural rhythm)
    buckets = 16
    bars: List[Dict[str, Any]] = []
    chunk = max(len(lines) // buckets, 1)
    for b in range(buckets):
        start = b * chunk
        end = len(lines) if b == buckets - 1 else min(start + chunk, len(lines))
        seg = lines[start:end]
        avg_len = (sum(len(s) for s in seg) / len(seg)) if seg else 0.0
        bars.append({"label": f"{b + 1}", "value": round(avg_len, 2)})

    return {
        "kind": "code",
        "title": ascii_clean(path.name.upper(), 36),
        "subtitle": f"{lang} SOURCE - {fmt_bytes(len(raw))}",
        "accent_rgb": ACCENTS["code"],
        "metrics": [
            {"label": "LANG", "value": lang},
            {"label": "LOC", "value": str(len(non_empty))},
            {"label": "SYMBOLS", "value": str(fn_count if fn_count > 0 else comment_count)},
        ],
        "lines": excerpt,
        "bars": bars,
    }


def _try_float(val: Any) -> float | None:
    if isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        f = float(val)
        return f if math.isfinite(f) else None
    if isinstance(val, str):
        s = val.strip().replace(",", "").replace("$", "").replace("%", "")
        if not s:
            return None
        try:
            f = float(s)
            return f if math.isfinite(f) else None
        except ValueError:
            return None
    return None


def _parse_data(path: Path, raw: bytes) -> Dict[str, Any]:
    ext = path.suffix.lower()
    text = raw.decode("utf-8", errors="replace")
    bars: List[Dict[str, Any]] = []
    subtitle = "STRUCTURED DATA"
    row_count = 0

    if ext in (".csv", ".tsv"):
        delim = "\t" if ext == ".tsv" else ","
        reader = csv.DictReader(io.StringIO(text), delimiter=delim)
        rows = list(reader)
        row_count = len(rows)
        if reader.fieldnames and rows:
            label_col = reader.fieldnames[0]
            # Pick first column with numeric values
            num_col = None
            for col in reader.fieldnames[1:]:
                if any(_try_float(r.get(col)) is not None for r in rows):
                    num_col = col
                    break
            if num_col is None:
                num_col = reader.fieldnames[0]
            subtitle = f"{ext.lstrip('.').upper()} - {ascii_clean(num_col.upper(), 28)}"
            for r in rows[:8]:
                val = _try_float(r.get(num_col))
                if val is not None:
                    bars.append({"label": ascii_clean(str(r.get(label_col, "")), 14), "value": val})
    elif ext == ".json":
        obj = json.loads(text)
        subtitle = "JSON STRUCTURED TELEMETRY"
        if isinstance(obj, dict):
            row_count = len(obj)
            # Extract direct numeric fields first, then nested list-of-objects
            direct_bars: List[Dict[str, Any]] = []
            for k, v in obj.items():
                nv = _try_float(v)
                if nv is not None:
                    direct_bars.append({"label": ascii_clean(str(k).upper(), 14), "value": nv})

            nested_bars: List[Dict[str, Any]] = []
            nested_count = 0
            for v in obj.values():
                if isinstance(v, list) and v and isinstance(v[0], dict):
                    candidate: List[Dict[str, Any]] = []
                    for item in v[:8]:
                        lbl = str(item.get("name") or item.get("label") or item.get("stage") or "ITEM")
                        val = None
                        for iv in item.values():
                            val = _try_float(iv)
                            if val is not None:
                                break
                        if val is not None:
                            candidate.append({"label": ascii_clean(lbl.upper(), 14), "value": val})
                    if candidate:
                        nested_bars = candidate
                        nested_count = len(v)
                        break

            if len(direct_bars) < 2 and nested_bars:
                bars = nested_bars
                row_count = nested_count
            else:
                bars = direct_bars
        elif isinstance(obj, list):
            row_count = len(obj)
            for idx, item in enumerate(obj[:8]):
                if isinstance(item, dict):
                    lbl = str(item.get("name") or item.get("label") or f"ROW {idx + 1}")
                    for iv in item.values():
                        nv = _try_float(iv)
                        if nv is not None:
                            bars.append({"label": ascii_clean(lbl.upper(), 14), "value": nv})
                            break
                else:
                    nv = _try_float(item)
                    if nv is not None:
                        bars.append({"label": f"#{idx + 1}", "value": nv})

    bars = bars[:8]
    if not bars:
        # Clean fallback if JSON/CSV contains only categorical strings
        return _parse_binary(path, raw)

    vals = [b["value"] for b in bars]
    vmax = max(vals)
    vmean = sum(vals) / len(vals)
    lines = [f"{b['label']}: {fmt_num(b['value'])}" for b in bars[:6]]

    return {
        "kind": "data",
        "title": ascii_clean(path.name.upper(), 36),
        "subtitle": ascii_clean(subtitle, 48),
        "accent_rgb": ACCENTS["data"],
        "metrics": [
            {"label": "RECORDS", "value": str(row_count or len(bars))},
            {"label": "MEAN", "value": fmt_num(vmean)},
            {"label": "MAX", "value": fmt_num(vmax)},
        ],
        "lines": lines,
        "bars": bars,
    }


def _decode_pcm_sample(frame_bytes: bytes, sw: int) -> float:
    """Decode one little-endian PCM sample of width 1/2/3/4 bytes into [-1.0, 1.0]."""
    if sw == 1:
        return (frame_bytes[0] - 128) / 128.0
    if sw == 2:
        return struct.unpack_from("<h", frame_bytes, 0)[0] / 32768.0
    if sw == 3:
        raw3 = frame_bytes[:3]
        sign = b"\xff" if (raw3[2] & 0x80) else b"\x00"
        return struct.unpack("<i", raw3 + sign)[0] / 8388608.0
    if sw == 4:
        return struct.unpack_from("<i", frame_bytes, 0)[0] / 2147483648.0
    return 0.0


def _parse_audio(path: Path, raw: bytes) -> Dict[str, Any]:
    with wave.open(io.BytesIO(raw), "rb") as wf:
        ch = max(wf.getnchannels(), 1)
        sr = max(wf.getframerate(), 1)
        sw = wf.getsampwidth()
        nframes = wf.getnframes()
        dur = nframes / sr
        frame_bytes = ch * sw
        max_read_frames = min(nframes, sr * 60)
        bars: List[Dict[str, Any]] = []
        buckets = 24

        if sw in (1, 2, 3, 4) and nframes > 0:
            if nframes <= max_read_frames:
                pcm = wf.readframes(nframes)
                frames_per_bucket = max(nframes // buckets, 1)
                for b in range(buckets):
                    f0 = b * frames_per_bucket
                    f1 = nframes if b == buckets - 1 else min(f0 + frames_per_bucket, nframes)
                    if f0 >= f1:
                        bars.append({"label": str(b + 1), "value": 0.0})
                        continue
                    stride = max((f1 - f0) // 2048, 1)
                    sq_sum = 0.0
                    cnt = 0
                    for fi in range(f0, f1, stride):
                        base = fi * frame_bytes
                        mono = 0.0
                        for ci in range(ch):
                            off = base + ci * sw
                            if off + sw <= len(pcm):
                                mono += _decode_pcm_sample(pcm[off : off + sw], sw)
                        mono /= ch
                        sq_sum += mono * mono
                        cnt += 1
                    rms = math.sqrt(sq_sum / cnt) if cnt > 0 else 0.0
                    bars.append({"label": str(b + 1), "value": round(rms * 100.0, 2)})
            else:
                # Stride-sample across full duration for very long WAV files
                window_frames = min(1024, max(nframes // (buckets * 4), 1))
                for b in range(buckets):
                    f_start = min(int((b / buckets) * nframes), max(nframes - window_frames, 0))
                    wf.setpos(f_start)
                    pcm = wf.readframes(window_frames)
                    avail = len(pcm) // frame_bytes
                    sq_sum = 0.0
                    for fi in range(avail):
                        base = fi * frame_bytes
                        mono = 0.0
                        for ci in range(ch):
                            off = base + ci * sw
                            mono += _decode_pcm_sample(pcm[off : off + sw], sw)
                        mono /= ch
                        sq_sum += mono * mono
                    rms = math.sqrt(sq_sum / avail) if avail > 0 else 0.0
                    bars.append({"label": str(b + 1), "value": round(rms * 100.0, 2)})
        else:
            for b in range(buckets):
                bars.append({"label": str(b + 1), "value": 0.0})

    return {
        "kind": "audio",
        "title": ascii_clean(path.name.upper(), 36),
        "subtitle": f"WAV PCM {sr} HZ - {ch}CH",
        "accent_rgb": ACCENTS["audio"],
        "source_path": str(path.resolve()),
        "metrics": [
            {"label": "DURATION", "value": f"{dur:.2f}S"},
            {"label": "RATE", "value": f"{sr} HZ"},
            {"label": "CHANNELS", "value": str(ch)},
        ],
        "lines": [
            f"SAMPLE WIDTH: {sw * 8}-BIT",
            f"TOTAL FRAMES: {nframes}",
            f"FILE SIZE: {fmt_bytes(len(raw))}",
        ],
        "bars": bars,
    }


def _parse_image(
    path: Path,
    raw: bytes,
    vlm_cfg: Any = None,
    used_ollama_models: Optional[Set[Tuple[str, str, bool]]] = None,
) -> Dict[str, Any]:
    """Extract deterministic image telemetry + optional local VLM caption."""
    width = 0
    height = 0
    bars: List[Dict[str, Any]] = []
    mean_luma = 0.0

    try:
        from PIL import Image  # optional

        with Image.open(io.BytesIO(raw)) as img:
            width, height = img.size
            gray = img.convert("L").resize((128, 72))
            hist = gray.histogram()
            total = max(sum(hist), 1)
            mean_luma = sum(i * c for i, c in enumerate(hist)) / total
            buckets = 16
            for b in range(buckets):
                lo = (b * 256) // buckets
                hi = ((b + 1) * 256) // buckets
                bars.append({"label": f"{lo:02X}", "value": float(sum(hist[lo:hi]))})
    except Exception:
        # Fallback if Pillow unavailable: byte histogram
        return _parse_binary(path, raw)

    aspect = width / max(height, 1)
    subtitle = f"IMAGE {width}X{height} - LUMA {mean_luma:.0f}/255"
    caption = f"LUMA MEAN {mean_luma:.1f}/255 - {fmt_bytes(len(raw))}"

    if vlm_cfg is not None:
        from .vision_llm import DEFAULT_OLLAMA_URL, analyze_image

        try:
            prompt = (
                "Describe this image concisely in ONE short sentence (max 16 words) "
                "focusing on main visual content, charts, or text. Plain ASCII only."
            )
            res = analyze_image(path, prompt, vlm_cfg)
            if res.backend == "ollama" and used_ollama_models is not None:
                used_ollama_models.add(
                    (
                        res.model,
                        getattr(vlm_cfg, "base_url", None) or DEFAULT_OLLAMA_URL,
                        bool(getattr(vlm_cfg, "allow_remote_url", False)),
                    )
                )
            cleaned = ascii_clean(res.text.replace("\n", " "), 74)
            if cleaned:
                caption = cleaned
                subtitle = f"VLM ({res.backend.upper()} - {ascii_clean(res.model.upper(), 22)})"
        except Exception:
            pass

    return {
        "kind": "image",
        "title": ascii_clean(path.name.upper(), 36),
        "subtitle": ascii_clean(subtitle, 48),
        "accent_rgb": ACCENTS["image"],
        "metrics": [
            {"label": "RESOLUTION", "value": f"{width}X{height}"},
            {"label": "ASPECT", "value": f"{aspect:.2f}:1"},
            {"label": "SIZE", "value": fmt_bytes(len(raw))},
        ],
        "lines": [ascii_clean(caption, 74)],
        "bars": bars,
    }


def _parse_binary(path: Path, raw: bytes) -> Dict[str, Any]:
    size = len(raw)
    magic = raw[:8].hex(" ").upper() if raw else "EMPTY"
    counts = [raw.count(b) for b in range(256)]
    entropy = 0.0
    if size > 0:
        for c in counts:
            if c > 0:
                p = c / size
                entropy -= p * math.log2(p)

    # 16-bucket uniform byte-value distribution spectrum (16 values per bin, zero sawtooth bias)
    buckets = 16
    bars: List[Dict[str, Any]] = []
    for b in range(buckets):
        lo = (b * 256) // buckets
        hi = ((b + 1) * 256) // buckets
        total = sum(counts[lo:hi])
        bars.append({"label": f"{lo:02X}", "value": float(total)})

    return {
        "kind": "binary",
        "title": ascii_clean(path.name.upper(), 36),
        "subtitle": f"BINARY FALLBACK - MAGIC {magic[:20]}",
        "accent_rgb": ACCENTS["binary"],
        "metrics": [
            {"label": "SIZE", "value": fmt_bytes(size)},
            {"label": "ENTROPY", "value": f"{entropy:.2f} B/B"},
            {"label": "UNIQUE", "value": f"{sum(1 for c in counts if c > 0)}/256"},
        ],
        "lines": [
            f"MAGIC: {magic}",
            f"SHA256: {hashlib.sha256(raw).hexdigest()[:24].upper()}",
            "UNIVERSAL BYTE-SPECTRUM FALLBACK",
        ],
        "bars": bars,
    }


def collect_artifact_paths(inputs: Sequence[Path], max_artifacts: int = 12) -> List[Path]:
    paths: List[Path] = []
    for inp in inputs:
        if inp.is_file():
            paths.append(inp)
        elif inp.is_dir():
            for child in sorted(inp.iterdir()):
                if child.is_file() and not child.name.startswith("."):
                    paths.append(child)
        else:
            raise FileNotFoundError(f"Artifact path not found: {inp}")
    return paths[:max_artifacts]


def compile_artifacts_to_ir(
    inputs: Sequence[Path],
    title: str = "Artifact-to-Video Film",
    width: int = 640,
    height: int = 360,
    fps: int = 30,
    act_duration_s: float = 2.4,
    max_artifacts: int = 12,
    vlm_cfg: Any = None,
    unload_ollama: bool = False,
    max_file_bytes: int = 128 * 1024 * 1024,
    audio_mode: str = "mix",
) -> Dict[str, Any]:
    """
    Deterministically compile any sequence of files/directories into the
    Canonical Universal Scene IR dictionary (ready for JSON serialization).
    """
    mode = (audio_mode or "mix").strip().lower()
    if mode not in VALID_AUDIO_MODES:
        raise ValueError(f"Invalid audio_mode {audio_mode!r} (expected one of {VALID_AUDIO_MODES})")
    files = collect_artifact_paths(inputs, max_artifacts=max_artifacts)
    if not files:
        raise ValueError("No artifact files found to compile.")

    hasher = hashlib.sha256()
    total_bytes = 0
    kind_counts: Dict[str, int] = {}
    artifact_acts: List[Dict[str, Any]] = []
    used_ollama_models: Set[Tuple[str, str, bool]] = set()

    for fpath in files:
        fsize = fpath.stat().st_size
        if fsize > max_file_bytes:
            raise ValueError(
                f"Artifact {fpath.name!r} ({fsize} bytes) exceeds limit ({max_file_bytes} bytes)."
            )
        raw = fpath.read_bytes()
        total_bytes += len(raw)
        name_b = fpath.name.encode("utf-8")
        hasher.update(struct.pack("<QQ", len(name_b), len(raw)))
        hasher.update(name_b)
        hasher.update(raw)

        kind = _classify(fpath)
        try:
            if kind == "document":
                act = _parse_document(fpath, raw)
            elif kind == "code":
                act = _parse_code(fpath, raw)
            elif kind == "data":
                act = _parse_data(fpath, raw)
            elif kind == "audio":
                act = _parse_audio(fpath, raw)
            elif kind == "image":
                act = _parse_image(
                    fpath,
                    raw,
                    vlm_cfg=vlm_cfg,
                    used_ollama_models=used_ollama_models,
                )
            else:
                act = _parse_binary(fpath, raw)
        except Exception:
            # Total-domain guarantee: any malformed file falls back cleanly to binary spectrum
            act = _parse_binary(fpath, raw)

        actual_kind = act["kind"]
        kind_counts[actual_kind] = kind_counts.get(actual_kind, 0) + 1
        artifact_acts.append(act)

    if unload_ollama and used_ollama_models:
        from .vision_llm import unload_ollama_model

        for model_name, base_url, allow_remote in used_ollama_models:
            unload_ollama_model(model_name, base_url, allow_remote=allow_remote)

    seed_hash = hasher.hexdigest()[:16]
    summary_lines = [
        f"{act['kind'].upper()}: {ascii_clean(act['title'], 36)}" for act in artifact_acts[:6]
    ]
    kind_summary = ", ".join(f"{cnt} {k.upper()}" for k, cnt in sorted(kind_counts.items()))

    overview_act: Dict[str, Any] = {
        "kind": "overview",
        "title": ascii_clean(title.upper(), 36),
        "subtitle": ascii_clean(f"{len(artifact_acts)} ARTIFACTS -> DETERMINISTIC FILM", 48),
        "accent_rgb": ACCENTS["overview"],
        "metrics": [
            {"label": "ARTIFACTS", "value": str(len(artifact_acts))},
            {"label": "PAYLOAD", "value": fmt_bytes(total_bytes)},
            {"label": "SEED", "value": seed_hash[:8].upper()},
        ],
        "lines": [ascii_clean(kind_summary, 48)] + summary_lines[:5],
        "bars": [],
    }

    return {
        "schema_version": SCHEMA_VERSION,
        "title": ascii_clean(title, 48),
        "seed_hash": seed_hash,
        "width": width,
        "height": height,
        "fps": fps,
        "act_duration_s": act_duration_s,
        "audio_mode": mode,
        "artifact_count": len(artifact_acts),
        "total_bytes": total_bytes,
        "acts": [overview_act] + artifact_acts,
    }
