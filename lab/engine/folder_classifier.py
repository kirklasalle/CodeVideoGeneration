"""Intelligent Project Folder Classifier & Auto-Configurator (`v0.9.0`).

Inspects files dropped from any project folder (recursively), sorts each file into a
semantic filmmaking / presentation bucket with confidence score + metadata, and infers
the best CodeVideo Studio profile, protagonist image, screenplay text, dialogue lines,
voice cloning sample, musical score, and slides artifact queue automatically.

Pure Python 3 stdlib + optional `PIL` (image dimensions/alpha).
"""

from __future__ import annotations

import json
import re
import wave
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

IMAGE_EXTS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"})
AUDIO_EXTS = frozenset({".wav", ".mp3", ".flac", ".ogg", ".m4a"})
DOC_EXTS = frozenset({".md", ".txt", ".rst", ".fountain", ".fdx"})
DATA_EXTS = frozenset({".csv", ".tsv", ".json", ".yaml", ".yml", ".xml"})
CODE_EXTS = frozenset(
    {".py", ".rs", ".js", ".ts", ".jsx", ".tsx", ".c", ".cpp", ".h", ".go", ".java", ".cs", ".sql", ".sh", ".ps1"}
)

_SKIP_DIRS = frozenset({".git", "__pycache__", "node_modules", "target", ".venv", "venv", ".idea", ".vscode"})

_PROT_HINTS = (
    "protagonist",
    "hero",
    "character",
    "char_",
    "portrait",
    "avatar",
    "lead",
    "main_char",
    "cast",
    "headshot",
    "face",
    "model_sheet",
)
_SCENE_HINTS = (
    "scene",
    "background",
    "backdrop",
    "bg_",
    "env",
    "environment",
    "location",
    "opening",
    "storyboard",
    "shot",
    "frame",
    "keyframe",
    "landscape",
    "forest",
    "city",
    "valley",
    "bridge",
    "room",
    "establishing",
)
_SCRIPT_HINTS = (
    "script",
    "screenplay",
    "story",
    "scene",
    "dialogue",
    "episode",
    "act_",
    "chapter",
    "narrative",
    "outline",
    "plot",
    "treatment",
)
_CHAR_DOC_HINTS = (
    "character",
    "bible",
    "cast",
    "bio",
    "profile",
    "image_desc",
    "prompt",
    "lore",
    "sheet",
)
_VOICE_HINTS = (
    "voice",
    "vocal",
    "dialogue",
    "dlg",
    "speech",
    "narration",
    "narrator",
    "clone",
    "sample",
    "lines",
    "tts",
    "vo_",
)
_SCORE_HINTS = (
    "score",
    "music",
    "soundtrack",
    "theme",
    "ost",
    "bgm",
    "ambient",
    "track",
    "song",
    "symphony",
    "piano",
    "orchestra",
    "loop",
)
_SFX_HINTS = ("sfx", "foley", "effect", "hit", "boom", "step", "rain", "wind", "whoosh", "chime")

_2D_STYLE_HINTS = {
    "don_bluth_cel": ("cel", "classic", "fantasy", "animated", "cartoon", "knight", "epic"),
    "ghibli_watercolor": ("watercolor", "botanical", "pastel", "nature", "meadow", "fable", "soft"),
    "cinema_anime": ("anime", "manga", "cyber", "neon", "shonen", "mecha"),
    "graphic_novel": ("noir", "ink", "comic", "graphic novel", "hatching", "dark"),
    "storybook_gouache": ("storybook", "gouache", "children", "cozy", "picture book"),
    "editorial_vector": ("vector", "minimal", "flat", "infographic", "corporate", "editorial"),
}

_SPEAKER_INLINE_RE = re.compile(r'^\s*([A-Za-z][A-Za-z0-9 _\'\-]{1,28}):\s*["\']?(.+?)["\']?\s*$')
_TITLE_CLEAN_RE = re.compile(r"[_\-]+")


def should_skip_relpath(rel_path: str) -> bool:
    parts = Path(rel_path.replace("\\", "/")).parts
    for part in parts:
        if part.lower() in _SKIP_DIRS:
            return True
    name = parts[-1] if parts else ""
    if name.startswith(".") and name not in (".", ".."):
        return True
    return False


def _probe_image_meta(path: Path) -> Dict[str, Any]:
    try:
        from PIL import Image

        with Image.open(path) as im:
            has_alpha = im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info)
            if has_alpha:
                try:
                    ext = im.convert("RGBA").getchannel("A").getextrema()
                    has_alpha = ext[0] < 245
                except Exception:
                    pass
            return {"width": int(im.size[0]), "height": int(im.size[1]), "has_alpha": bool(has_alpha)}
    except Exception:
        return {}


def _probe_wav_meta(path: Path) -> Dict[str, Any]:
    if path.suffix.lower() != ".wav":
        return {}
    try:
        with wave.open(str(path), "rb") as wf:
            sr = wf.getframerate() or 48000
            return {
                "duration_s": round(wf.getnframes() / float(sr), 2),
                "sample_rate": int(sr),
                "channels": int(wf.getnchannels()),
            }
    except Exception:
        return {}


def _read_text_preview(path: Path, max_bytes: int = 65536) -> str:
    try:
        return path.read_bytes()[:max_bytes].decode("utf-8", errors="replace")
    except Exception:
        return ""


def _hit_score(hay: str, terms: Sequence[str]) -> Tuple[int, List[str]]:
    matched = [t for t in terms if t in hay]
    return len(matched), matched


def classify_single_file(path: Path, rel_path: str = "") -> Dict[str, Any]:
    """Classify one project file into a semantic filmmaking / presentation role."""
    rel = (rel_path or path.name).replace("\\", "/")
    ext = path.suffix.lower()
    hay = rel.lower()
    size_bytes = path.stat().st_size if path.exists() else 0

    meta: Dict[str, Any] = {"size_bytes": size_bytes}
    role = "other_asset"
    bucket = "other"
    confidence = 0.45
    reason = "General project asset"

    if ext in IMAGE_EXTS:
        meta.update(_probe_image_meta(path))
        ps, pm = _hit_score(hay, _PROT_HINTS)
        ss, sm = _hit_score(hay, _SCENE_HINTS)
        w = int(meta.get("width") or 0)
        h = int(meta.get("height") or 0)
        has_alpha = bool(meta.get("has_alpha"))
        aspect = (w / h) if (w > 0 and h > 0) else 1.0

        if ps > ss and ps > 0:
            role, bucket, confidence = "protagonist_image", "characters", min(0.96, 0.72 + 0.08 * ps)
            reason = f"Filename matched character keyword(s): {', '.join(pm[:3])}"
        elif ss > ps and ss > 0:
            role, bucket, confidence = "scene_image", "scenes", min(0.94, 0.70 + 0.08 * ss)
            reason = f"Filename matched scene/environment keyword(s): {', '.join(sm[:3])}"
        elif has_alpha:
            role, bucket, confidence = "protagonist_image", "characters", 0.80
            reason = "Transparent RGBA cutout image (ideal hero plate)"
        elif 0 < aspect <= 0.92:
            role, bucket, confidence = "protagonist_image", "characters", 0.68
            reason = f"Portrait aspect ratio ({w}x{h}) favors character anchor"
        else:
            role, bucket, confidence = "scene_image", "scenes", 0.62
            reason = f"Landscape/square visual ({w}x{h}) sorted as scene art" if w else "Visual artwork sorted as scene art"

    elif ext in AUDIO_EXTS:
        meta.update(_probe_wav_meta(path))
        dur = float(meta.get("duration_s") or 0.0)
        vs, vm = _hit_score(hay, _VOICE_HINTS)
        ms, mm = _hit_score(hay, _SCORE_HINTS)
        fs, fm = _hit_score(hay, _SFX_HINTS)

        if vs > max(ms, fs) and vs > 0:
            role, bucket, confidence = "voice_sample", "audio", min(0.95, 0.74 + 0.07 * vs)
            reason = f"Filename matched voice keyword(s): {', '.join(vm[:3])}"
        elif ms > fs and ms > 0:
            role, bucket, confidence = "music_score", "audio", min(0.95, 0.74 + 0.07 * ms)
            reason = f"Filename matched music/score keyword(s): {', '.join(mm[:3])}"
        elif fs > 0:
            role, bucket, confidence = "sfx_audio", "audio", 0.80
            reason = f"Filename matched SFX keyword(s): {', '.join(fm[:3])}"
        elif dur >= 22.0:
            role, bucket, confidence = "music_score", "audio", 0.70
            reason = f"Long audio track ({dur:.1f}s) sorted as musical score"
        elif 1.5 <= dur < 22.0:
            role, bucket, confidence = "voice_sample", "audio", 0.64
            reason = f"Short clip ({dur:.1f}s) sorted as candidate voice sample"
        else:
            role, bucket, confidence = "music_score", "audio", 0.55
            reason = "Audio track sorted into Music & Voice bucket"

    elif ext in DOC_EXTS:
        txt = _read_text_preview(path, 32768)
        meta["word_count"] = len(txt.split())
        low_txt = txt.lower()
        sc_hits, sc_m = _hit_score(hay, _SCRIPT_HINTS)
        ch_hits, ch_m = _hit_score(hay, _CHAR_DOC_HINTS)
        has_screenplay_fmt = bool(
            re.search(r"^\s*(?:INT\.|EXT\.|ACT\s+\d+|SCENE\s+\d+)", txt, re.IGNORECASE | re.MULTILINE)
        )
        has_char_hdrs = "character" in low_txt or "protagonist" in low_txt or "image description" in low_txt
        if has_screenplay_fmt or (sc_hits >= ch_hits and sc_hits > 0):
            role, bucket = "screenplay", "scripts"
            confidence = 0.94 if has_screenplay_fmt else min(0.88, 0.68 + 0.08 * sc_hits)
            reason = (
                "Detected screenplay headings (INT./EXT./SCENE)"
                if has_screenplay_fmt
                else f"Filename matched script keyword(s): {', '.join(sc_m[:3])}"
            )
        elif ch_hits > 0 or has_char_hdrs:
            role, bucket, confidence = "character_notes", "characters", 0.78
            reason = (
                f"Filename matched character/bible keyword(s): {', '.join(ch_m[:3])}"
                if ch_m
                else "Detected character/protagonist descriptions in text"
            )
        else:
            role, bucket, confidence = "screenplay", "scripts", 0.60
            reason = "Text document sorted into Scripts & Notes"

    elif ext in DATA_EXTS:
        role, bucket, confidence = "data_artifact", "data_code", 0.88
        reason = f"Structured {ext.lstrip('.').upper()} data file"
        if ext == ".json":
            try:
                parsed = json.loads(_read_text_preview(path, 32768))
                if isinstance(parsed, dict) and ("shots" in parsed or "acts" in parsed or "story_text" in parsed):
                    role, bucket, confidence = "screenplay", "scripts", 0.85
                    reason = "JSON contains structured CVG story/scene IR fields"
            except Exception:
                pass

    elif ext in CODE_EXTS:
        role, bucket, confidence = "code_artifact", "data_code", 0.90
        reason = f"Source code ({ext.lstrip('.').upper()})"

    return {
        "name": path.name,
        "rel_path": rel,
        "path": str(path.resolve()),
        "ext": ext,
        "role": role,
        "bucket": bucket,
        "confidence": round(confidence, 2),
        "reason": reason,
        "meta": meta,
    }


def classify_files(entries: Sequence[Tuple[Path, str]]) -> Dict[str, Any]:
    """Classify a collection of `(abs_path, rel_path)` files and group counts by bucket."""
    items: List[Dict[str, Any]] = []
    counts: Dict[str, int] = {
        "scripts": 0,
        "characters": 0,
        "scenes": 0,
        "audio": 0,
        "data_code": 0,
        "other": 0,
    }
    for abs_p, rel_p in entries:
        if not abs_p.exists() or not abs_p.is_file():
            continue
        item = classify_single_file(abs_p, rel_p)
        items.append(item)
        counts[item["bucket"]] = counts.get(item["bucket"], 0) + 1

    # Stable deterministic order: bucket priority then confidence descending then name
    bucket_order = {"scripts": 0, "characters": 1, "scenes": 2, "audio": 3, "data_code": 4, "other": 5}
    items.sort(key=lambda x: (bucket_order.get(x["bucket"], 9), -float(x["confidence"]), x["name"].lower()))
    return {"items": items, "bucket_counts": counts, "total_files": len(items)}


def _extract_dialogue_and_title(script_text: str) -> Tuple[str, str]:
    title = ""
    dialogue_lines: List[str] = []
    for raw_ln in script_text.splitlines():
        ln = raw_ln.strip()
        if not ln:
            continue
        if not title:
            m_title = re.match(r"^(?:#{1,2}\s+|title:\s*)(.+)$", ln, re.IGNORECASE)
            if m_title:
                title = m_title.group(1).strip()[:90]
        m_dlg = _SPEAKER_INLINE_RE.match(ln)
        if m_dlg:
            spk = m_dlg.group(1).strip().upper()
            if spk not in ("TITLE", "GENRE", "TONE", "STYLE", "NOTE", "SCENE", "SETTING", "INT", "EXT"):
                dialogue_lines.append(f'{spk}: "{m_dlg.group(2).strip().strip(chr(34))}"')
        if len(dialogue_lines) >= 8:
            break
    return title, "\n".join(dialogue_lines)


def _infer_style_from_text(text: str) -> str:
    low = (text or "").lower()
    best_style = "don_bluth_cel"
    best_score = 0
    for style_id, terms in _2D_STYLE_HINTS.items():
        sc = sum(1 for t in terms if t in low)
        if sc > best_score:
            best_score = sc
            best_style = style_id
    return best_style


def infer_project_config(folder_name: str, classified: Dict[str, Any]) -> Dict[str, Any]:
    """Derive recommended Studio profile, cast, script, audio, tags & slide queue from sorted files."""
    items: List[Dict[str, Any]] = list(classified.get("items") or [])
    counts: Dict[str, int] = dict(classified.get("bucket_counts") or {})

    scripts = [x for x in items if x["role"] == "screenplay"]
    char_docs = [x for x in items if x["role"] == "character_notes"]
    prot_imgs = [x for x in items if x["role"] == "protagonist_image"]
    scene_imgs = [x for x in items if x["role"] == "scene_image"]
    scores = [x for x in items if x["role"] == "music_score"]
    voices = [x for x in items if x["role"] == "voice_sample"]
    data_code = [x for x in items if x["bucket"] == "data_code"]

    combined_text_parts: List[str] = []
    primary_script_text = ""
    if scripts:
        primary_script_text = _read_text_preview(Path(scripts[0]["path"]), 48000).strip()
        combined_text_parts.append(primary_script_text)
    for cd in char_docs[:2]:
        combined_text_parts.append(_read_text_preview(Path(cd["path"]), 16000))
    combined_text = "\n\n".join(combined_text_parts)

    extracted_title, extracted_dialogue = _extract_dialogue_and_title(primary_script_text)
    clean_folder = _TITLE_CLEAN_RE.sub(" ", (folder_name or "Imported Project").strip()).strip()
    project_name = extracted_title or clean_folder.title() or "Imported Project"

    # Decide best Studio profile intelligently
    low_all = (folder_name + " " + combined_text).lower()
    wants_live_action = any(k in low_all for k in ("photoreal", "live action", "35mm", "documentary", "cinema"))
    has_story_assets = bool(scripts or prot_imgs or scene_imgs or scores or voices)
    if data_code and not (scripts or prot_imgs):
        profile = "slides"
        profile_reason = f"Detected {len(data_code)} code/data artifact(s) with no screenplay or character sheets."
    elif wants_live_action and has_story_assets:
        profile = "video_production"
        profile_reason = "Detected live-action / photorealistic cinema cues with story & media assets."
    elif has_story_assets:
        profile = "animation_2d"
        profile_reason = (
            f"Detected story assets ({len(scripts)} script, {len(prot_imgs)} character, "
            f"{len(scene_imgs)} scene, {len(scores) + len(voices)} audio)."
        )
    else:
        profile = "slides"
        profile_reason = "Defaulted to Animated Slides for general file bundle."

    best_prot_img = prot_imgs[0]["path"] if prot_imgs else (scene_imgs[0]["path"] if scene_imgs else "")
    best_score = scores[0]["path"] if scores else ""
    best_voice = voices[0]["path"] if voices else ""

    # Infer protagonist name from portrait filename or first spoken line
    prot_name = "Protagonist"
    if extracted_dialogue:
        first_spk = extracted_dialogue.splitlines()[0].split(":", 1)[0].strip()
        if first_spk:
            prot_name = first_spk.title()[:48]
    elif prot_imgs:
        stem = Path(prot_imgs[0]["name"]).stem
        stem = re.sub(r"^(?:prot|char|hero|protagonist)[_\-\s]*", "", stem, flags=re.IGNORECASE)
        if stem:
            prot_name = _TITLE_CLEAN_RE.sub(" ", stem).strip().title()[:48]

    species_type = "anthropomorphic" if any(k in low_all for k in ("anthropomorphic", "creature", "animal", "dragon", "fox", "owl")) else "human"
    image_style = _infer_style_from_text(combined_text)

    # Smart tags
    tags: List[str] = ["folder-import", profile.replace("_", "-")]
    for bucket_name, cnt in counts.items():
        if cnt > 0 and bucket_name != "other":
            tags.append(bucket_name.replace("_", "-"))

    return {
        "name": project_name[:100],
        "profile": profile,
        "profile_reason": profile_reason,
        "bucket_counts": counts,
        "total_files": int(classified.get("total_files") or len(items)),
        "story_text": primary_script_text[:20000],
        "dialogue_text": extracted_dialogue,
        "protagonist_name": prot_name,
        "species_type": species_type,
        "image_style": image_style,
        "protagonist_image_path": best_prot_img,
        "scene_image_paths": [x["path"] for x in scene_imgs],
        "voice_sample_path": best_voice,
        "score_audio_path": best_score,
        "slides_artifacts": [
            {
                "name": x["name"],
                "path": x["path"],
                "kind": "code" if x["role"] == "code_artifact" else ("data" if x["role"] == "data_artifact" else ("audio" if x["bucket"] == "audio" else ("image" if x["bucket"] in ("characters", "scenes") else "document"))),
                "size_bytes": int((x.get("meta") or {}).get("size_bytes") or 0),
            }
            for x in items[:12]
        ],
        "tags": tags[:10],
    }
