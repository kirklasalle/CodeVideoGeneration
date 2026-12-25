"""Canonical StoryIR schema (`cvg.story_ir/v1`), style catalogs, and screenplay parser.

Drives Profile 2 (`2D Animation` — defaulting to Local 2.5D multi-plane production)
and Profile 3 (`True Video Production` — local voiced 2.5D previz by default, with
pluggable Colab / Remote / Cloud GPU backends wired in Phase 3+).

Pure Python 3 stdlib only.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

SCHEMA_VERSION = "cvg.story_ir/v1"

STUDIO_PROFILES: List[Dict[str, Any]] = [
    {
        "id": "slides",
        "label": "Animated Slides",
        "badge": "v0.6 Pure Code",
        "description": "Deterministic telemetry, docs, code, CSV/JSON charts & WAV decks via native Rust.",
        "default": False,
    },
    {
        "id": "animation_2d",
        "label": "2D Animation",
        "badge": "Local 2.5D",
        "description": "Stylized 2D storytelling with curated image styles, animation modes, and local 2.5D parallax.",
        "default": False,
    },
    {
        "id": "video_production",
        "label": "True Video Production",
        "badge": "Cinema",
        "description": "Protagonist image + story + dialogue -> local voiced 2.5D previz (default) or GPU photorealistic I2V.",
        "default": False,
    },
]

COMPUTE_BACKENDS: List[Dict[str, Any]] = [
    {
        "id": "local",
        "label": "Local PC — 2.5D Production & Local Voice (Default)",
        "description": "Runs 100% locally today on your PC with PIL 3-plane parallax, On-Twos cel, local TTS & FFmpeg mastering.",
        "default": True,
        "ready": True,
        "phase": "v0.7.0",
    },
    {
        "id": "colab",
        "label": "Google Colab Pro GPU Worker (L4 / A100)",
        "description": "Open-weight Flux Kontext / LTX-Video / Chatterbox / LatentSync over secure bearer-token worker tunnel.",
        "default": False,
        "ready": True,
        "phase": "v0.8.5",
    },
    {
        "id": "remote",
        "label": "Remote Open-Weight GPU Worker",
        "description": "Self-hosted RunPod / Modal / workstation running the same CVG worker protocol.",
        "default": False,
        "ready": True,
        "phase": "v0.8.5",
    },
    {
        "id": "cloud_google",
        "label": "Google Gemini / Veo Cloud API",
        "description": "Frontier photorealistic video with native joint audio-video synthesis for humans & animals.",
        "default": False,
        "ready": True,
        "phase": "v0.8.5",
    },
    {
        "id": "cloud_fal",
        "label": "fal.ai Serverless GPU API",
        "description": "Pay-per-second serverless endpoints for Wan I2V, Flux Kontext, F5-TTS & LatentSync.",
        "default": False,
        "ready": True,
        "phase": "v0.8.5",
    },
]

IMAGE_STYLES_2D: List[Dict[str, Any]] = [
    {
        "id": "don_bluth_cel",
        "label": "Classic Cel / Don Bluth",
        "description": "Hand-inked warmth, rich emerald & amber gouache backgrounds, dramatic rim lighting.",
        "default": True,
        "palette": {
            "bg_top": "#122633",
            "bg_bot": "#0a1612",
            "accent": "#f59e0b",
            "rim": "#ffd27d",
            "ink": "#1a130b",
        },
        "cel_levels": 0,
        "saturation": 1.24,
        "contrast": 1.14,
        "grain": 0.08,
        "ink_edges": 0.30,
    },
    {
        "id": "ghibli_watercolor",
        "label": "Botanical Watercolor",
        "description": "Luminous sunlit foliage, airy sky washes, gentle painted brushwork and soft glow.",
        "default": False,
        "palette": {
            "bg_top": "#2d5f7e",
            "bg_bot": "#1f4734",
            "accent": "#7dd3fc",
            "rim": "#fef3c7",
            "ink": "#1b2a24",
        },
        "cel_levels": 0,
        "saturation": 1.16,
        "contrast": 0.98,
        "grain": 0.10,
        "ink_edges": 0.12,
    },
    {
        "id": "cinema_anime",
        "label": "Modern Cinema Anime",
        "description": "Crisp high-contrast linework, volumetric cyan-magenta atmosphere and sharp depth.",
        "default": False,
        "palette": {
            "bg_top": "#131b3d",
            "bg_bot": "#0d1022",
            "accent": "#38bdf8",
            "rim": "#f472b6",
            "ink": "#090b17",
        },
        "cel_levels": 0,
        "saturation": 1.28,
        "contrast": 1.20,
        "grain": 0.04,
        "ink_edges": 0.36,
    },
    {
        "id": "graphic_novel",
        "label": "Graphic Novel / Ink & Wash",
        "description": "Bold dark ink outlines, moody chiaroscuro shading, and warm parchment highlights.",
        "default": False,
        "palette": {
            "bg_top": "#242124",
            "bg_bot": "#111013",
            "accent": "#e11d48",
            "rim": "#fde68a",
            "ink": "#080708",
        },
        "cel_levels": 4,
        "saturation": 0.72,
        "contrast": 1.38,
        "grain": 0.16,
        "ink_edges": 0.65,
    },
    {
        "id": "storybook_gouache",
        "label": "Storybook Gouache",
        "description": "Cozy matte ochre & forest tones with tactile painterly softness.",
        "default": False,
        "palette": {
            "bg_top": "#3d2c20",
            "bg_bot": "#1d281f",
            "accent": "#fbbf24",
            "rim": "#ffedd5",
            "ink": "#21160f",
        },
        "cel_levels": 0,
        "saturation": 1.05,
        "contrast": 1.06,
        "grain": 0.18,
        "ink_edges": 0.18,
    },
    {
        "id": "editorial_vector",
        "label": "Clean Editorial Vector",
        "description": "Flat modern geometric color planes, crisp shapes and posterized precision.",
        "default": False,
        "palette": {
            "bg_top": "#0f172a",
            "bg_bot": "#1e293b",
            "accent": "#2dd4bf",
            "rim": "#38bdf8",
            "ink": "#020617",
        },
        "cel_levels": 3,
        "saturation": 1.18,
        "contrast": 1.22,
        "grain": 0.0,
        "ink_edges": 0.25,
    },
]

ANIMATION_STYLES_2D: List[Dict[str, Any]] = [
    {
        "id": "parallax_25d",
        "label": "2.5D Camera & Depth Parallax",
        "description": "Local 3-plane parallax (overscanned backdrop + hero plate + foreground particles) at smooth 24 fps.",
        "default": True,
        "local_ready": True,
        "step_on_twos": False,
    },
    {
        "id": "on_twos_cel",
        "label": "Classic On-Twos Cel (12 fps)",
        "description": "Authentic hand-drawn stepped 12 fps cadence inside a 24 fps master container (2x faster local render).",
        "default": False,
        "local_ready": True,
        "step_on_twos": True,
    },
    {
        "id": "dialogue_cutout",
        "label": "Audio-Driven Dialogue Acting",
        "description": "Emphasizes expressive speaking cadence, rim-light pulse & vocal-sync framing driven by the speech WAV.",
        "default": False,
        "local_ready": True,
        "step_on_twos": False,
    },
    {
        "id": "generative_2d_i2v",
        "label": "Full 2D Generative Motion (I2V)",
        "description": "Requires Colab/Remote/Cloud GPU backend (Phase 3+). Automatically renders Local 2.5D Parallax when Local is active.",
        "default": False,
        "local_ready": False,
        "step_on_twos": False,
    },
]

CINEMA_LOOKS_3D: List[Dict[str, Any]] = [
    {
        "id": "natural_35mm",
        "label": "Natural 35mm Cinema",
        "description": "Balanced filmic contrast, gentle organic grain and true-to-life skin/fur tones.",
        "default": True,
        "palette": {
            "bg_top": "#1c2a33",
            "bg_bot": "#0c1114",
            "accent": "#d9a066",
            "rim": "#f3e3c6",
            "ink": "#090b0d",
        },
        "cel_levels": 0,
        "saturation": 1.06,
        "contrast": 1.08,
        "grain": 0.08,
        "ink_edges": 0.0,
    },
    {
        "id": "golden_hour",
        "label": "Golden Hour",
        "description": "Warm backlit amber sunlight, soft atmospheric haze and lush greens.",
        "default": False,
        "palette": {
            "bg_top": "#4c2c1c",
            "bg_bot": "#1c1f14",
            "accent": "#f59e0b",
            "rim": "#fde68a",
            "ink": "#140e0a",
        },
        "cel_levels": 0,
        "saturation": 1.15,
        "contrast": 1.08,
        "grain": 0.06,
        "ink_edges": 0.0,
    },
    {
        "id": "moody_anamorphic",
        "label": "Moody Anamorphic",
        "description": "Deep teal shadows, warm practical highlights and theatrical widescreen contrast.",
        "default": False,
        "palette": {
            "bg_top": "#0b222c",
            "bg_bot": "#070b11",
            "accent": "#38bdf8",
            "rim": "#fbbf24",
            "ink": "#04060a",
        },
        "cel_levels": 0,
        "saturation": 1.04,
        "contrast": 1.18,
        "grain": 0.10,
        "ink_edges": 0.0,
    },
    {
        "id": "documentary_real",
        "label": "Documentary Naturalism",
        "description": "Clean neutral lighting, crisp micro-detail and grounded color fidelity.",
        "default": False,
        "palette": {
            "bg_top": "#232a30",
            "bg_bot": "#111518",
            "accent": "#94a3b8",
            "rim": "#e2e8f0",
            "ink": "#0a0d0f",
        },
        "cel_levels": 0,
        "saturation": 0.96,
        "contrast": 1.04,
        "grain": 0.04,
        "ink_edges": 0.0,
    },
]

LIPSYNC_MODES: List[Dict[str, Any]] = [
    {
        "id": "auto",
        "label": "Auto by Character Type",
        "description": "Routes human faces to precision facial drivers and animals/creatures to joint audio-video DiTs.",
        "default": True,
    },
    {
        "id": "human_driver",
        "label": "Human Facial Driver",
        "description": "Optimized for realistic human lip/jaw/head motion (LatentSync / Hallo3 / OmniHuman).",
        "default": False,
    },
    {
        "id": "joint_audio_video",
        "label": "Joint Audio-Video DiT",
        "description": "Best for anthropomorphic characters, animals & fantasy creatures (Veo 3.1 / Kling / Wan-S2V).",
        "default": False,
    },
]

VOICE_PRESETS: List[Dict[str, Any]] = [
    {
        "id": "hero_baritone",
        "label": "Heroic Baritone",
        "description": "Confident, grounded lead voice with slight theatrical warmth.",
        "default": True,
        "sapi_rate": -1,
        "pitch_factor": 0.93,
        "voice_hint": "david",
    },
    {
        "id": "classic_narrator",
        "label": "Classic Narrator",
        "description": "Measured cinematic storyteller cadence for openings and epics.",
        "default": False,
        "sapi_rate": -2,
        "pitch_factor": 0.90,
        "voice_hint": "mark",
    },
    {
        "id": "bright_adventurer",
        "label": "Bright Adventurer",
        "description": "Energetic, optimistic lead delivery with crisp articulation.",
        "default": False,
        "sapi_rate": 1,
        "pitch_factor": 1.05,
        "voice_hint": "zira",
    },
    {
        "id": "gravelly_mentor",
        "label": "Weathered Mentor",
        "description": "Deep, slower, wise elder voice with resonant low end.",
        "default": False,
        "sapi_rate": -2,
        "pitch_factor": 0.85,
        "voice_hint": "david",
    },
    {
        "id": "gentle_companion",
        "label": "Warm Companion",
        "description": "Soft, expressive conversational voice for tender scenes.",
        "default": False,
        "sapi_rate": 0,
        "pitch_factor": 1.01,
        "voice_hint": "zira",
    },
    {
        "id": "custom_clone",
        "label": "Custom .wav Voice Clone (GPU Backend)",
        "description": "Zero-shot voice cloning from an uploaded .wav sample (uses local preset during offline previz).",
        "default": False,
        "sapi_rate": 0,
        "pitch_factor": 0.96,
        "voice_hint": "david",
    },
]

CAMERA_MOVES: Tuple[str, ...] = (
    "push_in",
    "pan_right",
    "close_up_dialogue",
    "dramatic_reveal",
    "pan_left",
    "pull_out",
    "dutch_drift",
)

_ENV_KEYWORDS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("rain", ("rain", "storm", "thunder", "downpour", "wet", "drizzle")),
    ("night", ("night", "midnight", "moon", "moonlight", "dark", "star", "twilight", "dusk")),
    ("sunset", ("sunset", "sunrise", "golden", "amber", "dawn", "horizon")),
    ("castle", ("castle", "tower", "keep", "throne", "hall", "stone", "fortress", "citadel")),
    ("ocean", ("ocean", "sea", "wave", "ship", "beach", "coast", "river", "lake")),
    ("cavern", ("cave", "cavern", "dungeon", "tunnel", "underground", "crypt")),
    ("forest", ("forest", "wood", "tree", "meadow", "moss", "fern", "clearing", "leaf", "bridge")),
)

_SPEAKER_INLINE_RE = re.compile(r'^\s*([A-Za-z][A-Za-z0-9 _\'\-]{1,30}):\s*["\']?(.+?)["\']?\s*$')
_SCENE_HEADING_RE = re.compile(r"^\s*(?:INT\.|EXT\.|INT/EXT\.|ACT\s+\d+|SCENE\s+\d+|#{1,3}\s+)", re.IGNORECASE)
_ALL_CAPS_SPEAKER_RE = re.compile(r"^[A-Z][A-Z0-9 _\'\-]{1,28}(?:\s*\([^)]{1,20}\))?$")

_PROFILE_IDS = frozenset(x["id"] for x in STUDIO_PROFILES)
_BACKEND_IDS = frozenset(x["id"] for x in COMPUTE_BACKENDS)
_IMAGE_STYLE_MAP = {x["id"]: x for x in IMAGE_STYLES_2D}
_ANIM_STYLE_MAP = {x["id"]: x for x in ANIMATION_STYLES_2D}
_CINEMA_LOOK_MAP = {x["id"]: x for x in CINEMA_LOOKS_3D}
_LIPSYNC_IDS = frozenset(x["id"] for x in LIPSYNC_MODES)
_VOICE_MAP = {x["id"]: x for x in VOICE_PRESETS}
_SPECIES_IDS = frozenset({"human", "anthropomorphic", "animal"})


def get_story_catalog() -> Dict[str, Any]:
    """Return all UI-ready profile, style, backend, lip-sync, and voice catalogs."""
    return {
        "schema_version": SCHEMA_VERSION,
        "default_compute_backend": "local",
        "default_image_style": "don_bluth_cel",
        "default_animation_style": "parallax_25d",
        "default_cinema_look": "natural_35mm",
        "default_voice_preset": "hero_baritone",
        "profiles": STUDIO_PROFILES,
        "compute_backends": COMPUTE_BACKENDS,
        "image_styles_2d": IMAGE_STYLES_2D,
        "animation_styles_2d": ANIMATION_STYLES_2D,
        "cinema_looks": CINEMA_LOOKS_3D,
        "lipsync_modes": LIPSYNC_MODES,
        "voice_presets": VOICE_PRESETS,
        "camera_moves": list(CAMERA_MOVES),
    }


def get_style_config(profile: str, image_style: str, cinema_look: str) -> Dict[str, Any]:
    """Resolve visual grading config for either Profile 2 (`animation_2d`) or Profile 3."""
    if profile == "video_production":
        return _CINEMA_LOOK_MAP.get(cinema_look, CINEMA_LOOKS_3D[0])
    return _IMAGE_STYLE_MAP.get(image_style, IMAGE_STYLES_2D[0])


def get_voice_config(voice_preset: str) -> Dict[str, Any]:
    return _VOICE_MAP.get(voice_preset, VOICE_PRESETS[0])


def resolve_lipsync_route(species_type: str, lipsync_mode: str) -> str:
    """Route humans vs. anthropomorphic/animal characters cleanly."""
    if lipsync_mode in ("human_driver", "joint_audio_video"):
        return lipsync_mode
    if species_type == "human":
        return "human_driver"
    return "joint_audio_video"


def _detect_environment(text: str, default: str = "forest") -> str:
    low = (text or "").lower()
    for env_name, keywords in _ENV_KEYWORDS:
        if any(kw in low for kw in keywords):
            return env_name
    return default


def _clean_line(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def _extract_dialogue_entries(raw_dialogue: str, default_speaker: str) -> List[Tuple[str, str]]:
    entries: List[Tuple[str, str]] = []
    if not raw_dialogue:
        return entries
    lines = [ln.strip() for ln in raw_dialogue.splitlines() if ln.strip()]
    for ln in lines:
        m = _SPEAKER_INLINE_RE.match(ln)
        if m:
            speaker = _clean_line(m.group(1)).upper()
            spoken = _clean_line(m.group(2)).strip('"').strip("'")
            if spoken:
                entries.append((speaker, spoken))
        else:
            spoken = _clean_line(ln).strip('"').strip("'")
            if spoken:
                entries.append((default_speaker.upper(), spoken))
    return entries


def _split_screenplay_beats(story_text: str, default_speaker: str) -> Tuple[List[str], List[Tuple[str, str]]]:
    """Extract action beats and embedded dialogue lines from plain prose or screenplay text."""
    action_beats: List[str] = []
    embedded_dialogue: List[Tuple[str, str]] = []

    raw_lines = story_text.replace("\r\n", "\n").split("\n")
    i = 0
    action_buf: List[str] = []

    def _flush_action() -> None:
        if not action_buf:
            return
        joined = _clean_line(" ".join(action_buf))
        action_buf.clear()
        if not joined:
            return
        # Break long paragraphs into cinematic sentence beats (~1-2 sentences each)
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", joined) if s.strip()]
        chunk: List[str] = []
        for s in sentences:
            chunk.append(s)
            if len(" ".join(chunk)) >= 110:
                action_beats.append(" ".join(chunk))
                chunk = []
        if chunk:
            action_beats.append(" ".join(chunk))

    while i < len(raw_lines):
        line = raw_lines[i].strip()
        if not line:
            _flush_action()
            i += 1
            continue

        if _SCENE_HEADING_RE.match(line):
            _flush_action()
            cleaned = re.sub(r"^#{1,3}\s+", "", line).strip()
            if cleaned:
                action_beats.append(cleaned)
            i += 1
            continue

        # Standard screenplay block: ALL CAPS SPEAKER followed by dialogue line(s)
        if _ALL_CAPS_SPEAKER_RE.match(line) and i + 1 < len(raw_lines):
            next_ln = raw_lines[i + 1].strip()
            if next_ln and not _SCENE_HEADING_RE.match(next_ln) and not _ALL_CAPS_SPEAKER_RE.match(next_ln):
                _flush_action()
                speaker = re.sub(r"\s*\([^)]*\)", "", line).strip().upper()
                i += 1
                dlg_parts: List[str] = []
                while i < len(raw_lines) and raw_lines[i].strip():
                    part = raw_lines[i].strip()
                    if not (part.startswith("(") and part.endswith(")")):
                        dlg_parts.append(part)
                    i += 1
                spoken = _clean_line(" ".join(dlg_parts)).strip('"')
                if spoken:
                    embedded_dialogue.append((speaker, spoken))
                continue

        # Inline `SPEAKER: "Dialogue"` inside story box
        m_inline = _SPEAKER_INLINE_RE.match(line)
        if m_inline and len(m_inline.group(1)) <= 24:
            label = m_inline.group(1).strip()
            if label.isupper() or label.lower() == default_speaker.lower():
                _flush_action()
                embedded_dialogue.append((label.upper(), _clean_line(m_inline.group(2)).strip('"')))
                i += 1
                continue

        action_buf.append(line)
        i += 1

    _flush_action()
    return action_beats, embedded_dialogue


def parse_story_into_shots(
    story_text: str,
    dialogue_text: str,
    *,
    protagonist_name: str = "Protagonist",
    species_type: str = "human",
    lipsync_mode: str = "auto",
    max_shots: int = 12,
) -> List[Dict[str, Any]]:
    """Compile story/action description + dialogue into deterministic cinematic shots."""
    default_speaker = _clean_line(protagonist_name) or "Protagonist"
    action_beats, embedded_dialogue = _split_screenplay_beats(story_text or "", default_speaker)
    explicit_dialogue = _extract_dialogue_entries(dialogue_text or "", default_speaker)
    dialogue_entries = explicit_dialogue if explicit_dialogue else embedded_dialogue

    if not action_beats and not dialogue_entries:
        action_beats = [
            f"{default_speaker} stands beneath warm cinematic light, ready for the journey ahead."
        ]

    route = resolve_lipsync_route(species_type, lipsync_mode)
    shots: List[Dict[str, Any]] = []
    combined_env = _detect_environment(" ".join(action_beats), default="forest")

    # Build shot sequence: establishing action beat(s) interleaved naturally with dialogue beats
    if not dialogue_entries:
        for idx, beat in enumerate(action_beats[:max_shots]):
            framing = "wide" if idx == 0 else ("medium" if idx % 2 == 1 else "close_up")
            cam = CAMERA_MOVES[idx % len(CAMERA_MOVES)]
            if cam == "close_up_dialogue":
                cam = "push_in"
            shots.append(
                {
                    "shot_number": idx + 1,
                    "title": f"Shot {idx + 1}",
                    "action": beat[:320],
                    "speaker": "",
                    "dialogue": "",
                    "framing": framing,
                    "camera_move": cam,
                    "environment": _detect_environment(beat, default=combined_env),
                    "duration_s": 3.0 if idx == 0 else 2.6,
                    "dialogue_start_s": 0.0,
                    "lipsync_route": route,
                }
            )
        return shots

    # Guarantee an opening establishing shot when there is action text
    if action_beats:
        shots.append(
            {
                "shot_number": 1,
                "title": "Establishing Shot",
                "action": action_beats[0][:320],
                "speaker": "",
                "dialogue": "",
                "framing": "wide",
                "camera_move": "dramatic_reveal",
                "environment": _detect_environment(action_beats[0], default=combined_env),
                "duration_s": 2.6,
                "dialogue_start_s": 0.0,
                "lipsync_route": route,
            }
        )

    remaining_actions = action_beats[1:]
    act_cursor = 0

    for d_idx, (speaker, spoken) in enumerate(dialogue_entries):
        if len(shots) >= max_shots:
            break
        action_ctx = (
            remaining_actions[act_cursor]
            if act_cursor < len(remaining_actions)
            else (action_beats[-1] if action_beats else f"{speaker} speaks with conviction.")
        )
        if act_cursor < len(remaining_actions):
            act_cursor += 1
        word_count = max(1, len(spoken.split()))
        est_dur = round(max(2.6, 0.45 + word_count / 2.5 + 0.55), 2)
        cam = "close_up_dialogue" if d_idx % 2 == 0 else "push_in"
        framing = "close_up" if d_idx % 2 == 0 else "medium"
        shots.append(
            {
                "shot_number": len(shots) + 1,
                "title": f"{speaker.title()} — Line {d_idx + 1}",
                "action": action_ctx[:320],
                "speaker": speaker,
                "dialogue": spoken[:500],
                "framing": framing,
                "camera_move": cam,
                "environment": _detect_environment(f"{action_ctx} {spoken}", default=combined_env),
                "duration_s": est_dur,
                "dialogue_start_s": 0.45,
                "lipsync_route": route,
            }
        )

    # Append a closing beat if extra action description remains
    while act_cursor < len(remaining_actions) and len(shots) < max_shots:
        beat = remaining_actions[act_cursor]
        act_cursor += 1
        shots.append(
            {
                "shot_number": len(shots) + 1,
                "title": f"Closing Beat {len(shots) + 1}",
                "action": beat[:320],
                "speaker": "",
                "dialogue": "",
                "framing": "wide",
                "camera_move": "pull_out",
                "environment": _detect_environment(beat, default=combined_env),
                "duration_s": 2.4,
                "dialogue_start_s": 0.0,
                "lipsync_route": route,
            }
        )

    for idx, sh in enumerate(shots):
        sh["shot_number"] = idx + 1
    return shots


def _compute_seed_hash(parts: Sequence[str]) -> str:
    h = hashlib.sha256()
    for p in parts:
        raw = p.encode("utf-8", errors="replace")
        h.update(f"{len(raw)}:".encode("ascii"))
        h.update(raw)
        h.update(b"\n")
    return h.hexdigest()[:16]


def compile_story_to_ir(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Build a validated canonical `cvg.story_ir/v1` document from Studio inputs."""
    profile = str(payload.get("profile") or "animation_2d").strip().lower()
    if profile not in _PROFILE_IDS or profile == "slides":
        profile = "animation_2d"

    backend = str(payload.get("compute_backend") or "local").strip().lower()
    if backend not in _BACKEND_IDS:
        backend = "local"

    image_style = str(payload.get("image_style") or "don_bluth_cel").strip().lower()
    if image_style not in _IMAGE_STYLE_MAP:
        image_style = "don_bluth_cel"

    anim_style = str(payload.get("animation_style") or "parallax_25d").strip().lower()
    if anim_style not in _ANIM_STYLE_MAP:
        anim_style = "parallax_25d"

    cinema_look = str(payload.get("cinema_look") or "natural_35mm").strip().lower()
    if cinema_look not in _CINEMA_LOOK_MAP:
        cinema_look = "natural_35mm"

    lipsync_mode = str(payload.get("lipsync_mode") or "auto").strip().lower()
    if lipsync_mode not in _LIPSYNC_IDS:
        lipsync_mode = "auto"

    width = max(160, min(3840, int(payload.get("width") or 640)))
    height = max(120, min(2160, int(payload.get("height") or 360)))
    width += width & 1
    height += height & 1
    fps = max(12, min(60, int(payload.get("fps") or 24)))
    subtitles = bool(payload.get("subtitles", True))

    raw_prot = payload.get("protagonist") if isinstance(payload.get("protagonist"), dict) else {}
    prot_name = _clean_line(str(raw_prot.get("name") or payload.get("protagonist_name") or "Protagonist"))[:60]
    species_type = str(raw_prot.get("species_type") or payload.get("species_type") or "human").strip().lower()
    if species_type not in _SPECIES_IDS:
        species_type = "human"
    voice_preset = str(raw_prot.get("voice_preset") or payload.get("voice_preset") or "hero_baritone").strip().lower()
    if voice_preset not in _VOICE_MAP:
        voice_preset = "hero_baritone"
    image_path = str(raw_prot.get("image_path") or payload.get("protagonist_image_path") or "").strip()
    voice_sample_path = str(raw_prot.get("voice_sample_path") or payload.get("voice_sample_path") or "").strip()
    score_audio_path = str(payload.get("score_audio_path") or "").strip()

    title = _clean_line(str(payload.get("title") or "Untitled CVG Film"))[:120]
    story_text = str(payload.get("story_text") or "").strip()
    dialogue_text = str(payload.get("dialogue_text") or "").strip()
    custom_style_prompt = _clean_line(str(payload.get("custom_style_prompt") or ""))[:300]

    provided_shots = payload.get("shots")
    if isinstance(provided_shots, list) and provided_shots:
        route = resolve_lipsync_route(species_type, lipsync_mode)
        shots: List[Dict[str, Any]] = []
        for idx, sh in enumerate(provided_shots[:16]):
            if not isinstance(sh, dict):
                continue
            shots.append(
                {
                    "shot_number": idx + 1,
                    "title": _clean_line(str(sh.get("title") or f"Shot {idx + 1}"))[:80],
                    "action": _clean_line(str(sh.get("action") or ""))[:320],
                    "speaker": _clean_line(str(sh.get("speaker") or ""))[:40],
                    "dialogue": _clean_line(str(sh.get("dialogue") or ""))[:500],
                    "framing": str(sh.get("framing") or "medium")
                    if str(sh.get("framing") or "medium") in ("wide", "medium", "close_up")
                    else "medium",
                    "camera_move": str(sh.get("camera_move") or "push_in")
                    if str(sh.get("camera_move") or "push_in") in CAMERA_MOVES
                    else "push_in",
                    "environment": _detect_environment(
                        str(sh.get("environment") or sh.get("action") or ""), default="forest"
                    ),
                    "duration_s": round(max(1.4, min(20.0, float(sh.get("duration_s") or 2.8))), 3),
                    "dialogue_start_s": round(max(0.0, min(5.0, float(sh.get("dialogue_start_s") or 0.45))), 3),
                    "lipsync_route": str(sh.get("lipsync_route") or route)
                    if str(sh.get("lipsync_route") or route) in ("human_driver", "joint_audio_video")
                    else route,
                }
            )
    else:
        shots = parse_story_into_shots(
            story_text,
            dialogue_text,
            protagonist_name=prot_name,
            species_type=species_type,
            lipsync_mode=lipsync_mode,
        )

    effective_anim = anim_style
    backend_note = "Running 100% locally via 2.5D multi-plane animation + local voice."
    if backend != "local":
        backend_note = (
            f"Backend '{backend}' active (falls back gracefully to Local 2.5D if unconfigured or unavailable)."
        )
    if anim_style == "generative_2d_i2v" and backend == "local":
        effective_anim = "parallax_25d"

    seed_hash = _compute_seed_hash(
        [
            SCHEMA_VERSION,
            profile,
            title,
            prot_name,
            species_type,
            image_style,
            anim_style,
            cinema_look,
            str(width),
            str(height),
            str(fps),
            *[f"{s['title']}|{s['action']}|{s['dialogue']}" for s in shots],
        ]
    )

    return {
        "schema": SCHEMA_VERSION,
        "profile": profile,
        "title": title,
        "compute_backend": backend,
        "effective_backend": backend,
        "backend_note": backend_note,
        "width": width,
        "height": height,
        "fps": fps,
        "subtitles": subtitles,
        "image_style": image_style,
        "animation_style": anim_style,
        "effective_animation_style": effective_anim,
        "cinema_look": cinema_look,
        "custom_style_prompt": custom_style_prompt,
        "lipsync_mode": lipsync_mode,
        "protagonist": {
            "name": prot_name,
            "species_type": species_type,
            "image_path": image_path,
            "voice_preset": voice_preset,
            "voice_sample_path": voice_sample_path,
        },
        "score_audio_path": score_audio_path,
        "story_text": story_text,
        "dialogue_text": dialogue_text,
        "seed_hash": seed_hash,
        "shots": shots,
    }


def build_demo_story_payload() -> Dict[str, Any]:
    """Built-in 1-click Sir Mouse-A-Lot demo story for Profiles 2 & 3."""
    return {
        "title": "The Adventures of Sir Mouse-A-Lot",
        "protagonist_name": "Sir Mouse-A-Lot",
        "species_type": "anthropomorphic",
        "voice_preset": "hero_baritone",
        "image_style": "don_bluth_cel",
        "animation_style": "parallax_25d",
        "cinema_look": "golden_hour",
        "story_text": (
            "EXT. ANCIENT MOSSY BRIDGE - GOLDEN HOUR\n"
            "Golden sunlight filters through towering oak trees above a stone bridge swirling with mist. "
            "Sir Mouse-A-Lot adjusts his tiny silver armor and grips his needle-blade, watching the shadow ahead.\n"
            "Wind ripples across his crimson cape as fireflies rise from the forest floor."
        ),
        "dialogue_text": (
            'SIR MOUSE-A-LOT: "Even the smallest blade can defend the brightest dawn."\n'
            'SIR MOUSE-A-LOT: "Hold fast, friends — the bridge opens before nightfall!"'
        ),
    }
