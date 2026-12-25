"""Durable Project Management engine for CodeVideo Studio (`v0.8.0`).

Stores each project as a self-contained folder under `<projects_dir>/<project_id>/`:
  - `project.json` (`cvg.project/v1`, atomic write via temp + `os.replace`)
  - `assets/` (durable promoted copies of uploaded images, WAVs, scripts, and artifacts)

Zero external dependencies (Python 3 stdlib only). Strict path confinement prevents
traversal outside `projects_dir` or unauthorized asset extensions.
"""

from __future__ import annotations

import io
import json
import os
import re
import secrets
import shutil
import threading
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .story_ir import build_demo_story_payload
from .tracing import TraceLogger

PROJECT_SCHEMA = "cvg.project/v1"
_SAFE_PID_RE = re.compile(r"^[A-Za-z0-9_-]{3,64}$")
_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
_VALID_PROFILES = frozenset({"slides", "animation_2d", "video_production"})
_VALID_STATUSES = frozenset({"draft", "in_progress", "rendered", "archived"})
_ALLOWED_ASSET_EXTS = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".webp",
        ".gif",
        ".wav",
        ".mp3",
        ".txt",
        ".md",
        ".json",
        ".csv",
        ".tsv",
        ".py",
        ".rs",
        ".bin",
    }
)
_IMAGE_EXTS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif"})
MAX_RENDER_HISTORY = 25

PROJECT_TEMPLATES: List[Dict[str, Any]] = [
    {
        "id": "blank",
        "label": "Blank Project",
        "profile": "animation_2d",
        "description": "Start fresh with your chosen profile and settings.",
    },
    {
        "id": "sir_mouse_2d",
        "label": "Sir Mouse-A-Lot (2D Animation)",
        "profile": "animation_2d",
        "description": "Pre-loaded Local 2.5D classic cel adventure with heroic dialogue.",
    },
    {
        "id": "cinema_hero",
        "label": "Cinema Short (True Video)",
        "profile": "video_production",
        "description": "Golden Hour widescreen story starter using Local 2.5D Previz default.",
    },
    {
        "id": "slides_showcase",
        "label": "Artifact Deck (Animated Slides)",
        "profile": "slides",
        "description": "Pure-code deterministic HD slide deck ready for artifacts.",
    },
]


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def is_safe_project_id(project_id: str) -> bool:
    return bool(project_id and _SAFE_PID_RE.match(project_id))


def _safe_asset_name(name: str, fallback: str = "asset.bin") -> str:
    base = Path(name).name.strip()
    cleaned = _SAFE_NAME_RE.sub("_", base).strip("._")
    return cleaned or fallback


def _is_within(path: Path, root: Path) -> bool:
    try:
        return path.resolve().is_relative_to(root.resolve())
    except Exception:
        return False


def _atomic_write_json(dest: Path, obj: Dict[str, Any]) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(f".{dest.name}.{uuid.uuid4().hex[:8]}.tmp")
    tmp.write_text(json.dumps(obj, indent=2), encoding="utf-8")
    os.replace(tmp, dest)


def _normalize_tags(raw: Any) -> List[str]:
    if isinstance(raw, str):
        items = [t.strip() for t in raw.split(",")]
    elif isinstance(raw, list):
        items = [str(t).strip() for t in raw]
    else:
        return []
    seen = set()
    out: List[str] = []
    for t in items:
        clean = re.sub(r"\s+", " ", t)[:28]
        if clean and clean.lower() not in seen:
            seen.add(clean.lower())
            out.append(clean)
        if len(out) >= 12:
            break
    return out


def _default_slides_state() -> Dict[str, Any]:
    return {
        "title": "Universal Artifact Film",
        "width": 640,
        "height": 360,
        "fps": 30,
        "samples": 2,
        "act_duration_s": 2.4,
        "output_format": "mp4_h264",
        "audio_mode": "mix",
        "output_name": "studio_film.mp4",
        "vlm_backend": "none",
        "vlm_model": "qwen3-vl:2b",
        "artifacts": [],
    }


def _default_story_state(template_id: str = "blank") -> Dict[str, Any]:
    if template_id == "sir_mouse_2d":
        demo = build_demo_story_payload()
        return {
            "title": demo["title"],
            "compute_backend": "local",
            "width": 640,
            "height": 360,
            "fps": 24,
            "subtitles": True,
            "output_format": "mp4_h264",
            "output_name": "sir_mouse_a_lot.mp4",
            "image_style": "don_bluth_cel",
            "animation_style": "parallax_25d",
            "cinema_look": "golden_hour",
            "lipsync_mode": "auto",
            "protagonist": {
                "name": demo["protagonist_name"],
                "species_type": demo["species_type"],
                "voice_preset": demo["voice_preset"],
                "image_path": "",
                "voice_sample_path": "",
            },
            "score_audio_path": "",
            "story_text": demo["story_text"],
            "dialogue_text": demo["dialogue_text"],
        }
    if template_id == "cinema_hero":
        return {
            "title": "Untitled Cinema Short",
            "compute_backend": "local",
            "width": 640,
            "height": 360,
            "fps": 24,
            "subtitles": True,
            "output_format": "mp4_h264",
            "output_name": "cinema_short.mp4",
            "image_style": "don_bluth_cel",
            "animation_style": "parallax_25d",
            "cinema_look": "golden_hour",
            "lipsync_mode": "auto",
            "protagonist": {
                "name": "Lead Protagonist",
                "species_type": "human",
                "voice_preset": "hero_baritone",
                "image_path": "",
                "voice_sample_path": "",
            },
            "score_audio_path": "",
            "story_text": (
                "EXT. COASTAL CLIFF - GOLDEN HOUR\n"
                "Wind sweeps across wild grass overlooking the sunlit ocean. "
                "Our protagonist pauses at the edge, looking out toward the horizon."
            ),
            "dialogue_text": 'LEAD PROTAGONIST: "Everything changes once we take the first step."',
        }
    return {
        "title": "Untitled Project",
        "compute_backend": "local",
        "width": 640,
        "height": 360,
        "fps": 24,
        "subtitles": True,
        "output_format": "mp4_h264",
        "output_name": "cinema_film.mp4",
        "image_style": "don_bluth_cel",
        "animation_style": "parallax_25d",
        "cinema_look": "natural_35mm",
        "lipsync_mode": "auto",
        "protagonist": {
            "name": "Protagonist",
            "species_type": "human",
            "voice_preset": "hero_baritone",
            "image_path": "",
            "voice_sample_path": "",
        },
        "score_audio_path": "",
        "story_text": "",
        "dialogue_text": "",
    }


def _extract_thumbnail_url(project_id: str, data: Dict[str, Any], assets_dir: Path) -> Optional[str]:
    prot_img = str(((data.get("story_state") or {}).get("protagonist") or {}).get("image_path") or "")
    if prot_img:
        p = Path(prot_img)
        if p.exists() and _is_within(p, assets_dir) and p.suffix.lower() in _IMAGE_EXTS:
            return f"/api/projects/{project_id}/asset/{p.name}"
    if assets_dir.exists():
        for child in sorted(assets_dir.iterdir()):
            if child.is_file() and child.suffix.lower() in _IMAGE_EXTS:
                return f"/api/projects/{project_id}/asset/{child.name}"
    return None


def _build_asset_urls(project_id: str, data: Dict[str, Any], assets_dir: Path) -> Dict[str, str]:
    urls: Dict[str, str] = {}
    story = data.get("story_state") or {}
    prot = story.get("protagonist") or {}
    for key, raw_path in [
        ("protagonist_image", prot.get("image_path")),
        ("voice_sample", prot.get("voice_sample_path")),
        ("score_audio", story.get("score_audio_path")),
    ]:
        if raw_path:
            p = Path(str(raw_path))
            if p.exists() and _is_within(p, assets_dir):
                urls[key] = f"/api/projects/{project_id}/asset/{p.name}"
    return urls


class ProjectManager:
    """Thread-safe durable project store backed by JSON manifests and promoted assets."""

    def __init__(
        self,
        projects_dir: Path,
        *,
        upload_dir: Optional[Path] = None,
        tracer: Optional[TraceLogger] = None,
    ) -> None:
        self.projects_dir = Path(projects_dir).resolve()
        self.upload_dir = Path(upload_dir).resolve() if upload_dir is not None else None
        self.tracer = tracer
        self._lock = threading.RLock()
        self.projects_dir.mkdir(parents=True, exist_ok=True)

    def _project_dir(self, project_id: str) -> Path:
        if not is_safe_project_id(project_id):
            raise ValueError(f"Invalid project_id: {project_id!r}")
        p = (self.projects_dir / project_id).resolve()
        if not _is_within(p, self.projects_dir) or p == self.projects_dir:
            raise ValueError("Project path escapes projects_dir.")
        return p

    def _promote_file(self, raw_path: str, assets_dir: Path, *, prefix: str = "") -> str:
        """Promote a file from upload_dir (temp) into durable project assets/ folder."""
        s = str(raw_path or "").strip()
        if not s:
            return ""
        src = Path(s).resolve()
        if not src.exists() or not src.is_file():
            return s
        # Already inside this project's durable assets folder
        if _is_within(src, assets_dir):
            return str(src)
        # Promote temp uploads automatically so projects survive reboots/temp cleanup
        should_promote = self.upload_dir is not None and _is_within(src, self.upload_dir)
        if not should_promote:
            return str(src)
        if src.suffix.lower() not in _ALLOWED_ASSET_EXTS:
            return str(src)
        assets_dir.mkdir(parents=True, exist_ok=True)
        safe = _safe_asset_name(src.name, "asset.bin")
        dest_name = f"{prefix}_{safe}" if (prefix and not safe.startswith(f"{prefix}_")) else safe
        dest = assets_dir / dest_name
        if not dest.exists():
            shutil.copy2(src, dest)
        return str(dest.resolve())

    def _promote_state_assets(self, data: Dict[str, Any], assets_dir: Path) -> None:
        story = data.get("story_state")
        if isinstance(story, dict):
            prot = story.get("protagonist")
            if isinstance(prot, dict):
                if prot.get("image_path"):
                    prot["image_path"] = self._promote_file(str(prot["image_path"]), assets_dir, prefix="prot")
                if prot.get("voice_sample_path"):
                    prot["voice_sample_path"] = self._promote_file(
                        str(prot["voice_sample_path"]), assets_dir, prefix="voice"
                    )
            if story.get("score_audio_path"):
                story["score_audio_path"] = self._promote_file(
                    str(story["score_audio_path"]), assets_dir, prefix="score"
                )
        slides = data.get("slides_state")
        if isinstance(slides, dict):
            arts = slides.get("artifacts")
            if isinstance(arts, list):
                for art in arts:
                    if isinstance(art, dict) and art.get("path"):
                        art["path"] = self._promote_file(str(art["path"]), assets_dir, prefix="art")

    def _enrich(self, data: Dict[str, Any]) -> Dict[str, Any]:
        pid = str(data.get("id") or "")
        assets_dir = self._project_dir(pid) / "assets"
        out = dict(data)
        out["thumbnail_url"] = _extract_thumbnail_url(pid, data, assets_dir)
        out["asset_urls"] = _build_asset_urls(pid, data, assets_dir)
        return out

    def _summarize(self, data: Dict[str, Any]) -> Dict[str, Any]:
        pid = str(data.get("id") or "")
        assets_dir = self._project_dir(pid) / "assets"
        profile = str(data.get("profile") or "animation_2d")
        hist = list(data.get("render_history") or [])
        story = data.get("story_state") or {}
        slides = data.get("slides_state") or {}
        if profile == "slides":
            count = len(slides.get("artifacts") or [])
            prot_name = ""
        else:
            dlg_lines = [ln for ln in str(story.get("dialogue_text") or "").splitlines() if ln.strip()]
            count = (1 if str(story.get("story_text") or "").strip() else 0) + len(dlg_lines)
            prot_name = str((story.get("protagonist") or {}).get("name") or "")
        return {
            "id": pid,
            "name": str(data.get("name") or "Untitled Project"),
            "description": str(data.get("description") or ""),
            "profile": profile,
            "status": str(data.get("status") or "draft"),
            "tags": list(data.get("tags") or []),
            "pinned": bool(data.get("pinned", False)),
            "revision": int(data.get("revision") or 1),
            "created_at": str(data.get("created_at") or ""),
            "updated_at": str(data.get("updated_at") or ""),
            "thumbnail_url": _extract_thumbnail_url(pid, data, assets_dir),
            "render_count": len(hist),
            "last_render": hist[0] if hist else None,
            "item_count": count,
            "protagonist_name": prot_name,
        }

    def _load_raw(self, project_id: str) -> Dict[str, Any]:
        pdir = self._project_dir(project_id)
        manifest = pdir / "project.json"
        if not manifest.exists() or not manifest.is_file():
            raise FileNotFoundError(f"Project not found: {project_id}")
        return json.loads(manifest.read_text(encoding="utf-8"))

    def count(self) -> int:
        with self._lock:
            if not self.projects_dir.exists():
                return 0
            return sum(
                1 for d in self.projects_dir.iterdir() if d.is_dir() and (d / "project.json").is_file()
            )

    def list_projects(
        self,
        *,
        query: str = "",
        profile: str = "",
        status: str = "",
        include_archived: bool = False,
    ) -> List[Dict[str, Any]]:
        q = (query or "").strip().lower()
        pf = (profile or "").strip().lower()
        st = (status or "").strip().lower()
        summaries: List[Dict[str, Any]] = []
        with self._lock:
            if not self.projects_dir.exists():
                return []
            for child in self.projects_dir.iterdir():
                if not child.is_dir() or not is_safe_project_id(child.name):
                    continue
                manifest = child / "project.json"
                if not manifest.is_file():
                    continue
                try:
                    data = json.loads(manifest.read_text(encoding="utf-8"))
                except Exception:
                    continue
                s = self._summarize(data)
                if not include_archived and st != "archived" and s["status"] == "archived":
                    continue
                if pf and pf in _VALID_PROFILES and s["profile"] != pf:
                    continue
                if st and st in _VALID_STATUSES and s["status"] != st:
                    continue
                if q:
                    hay = " ".join(
                        [s["name"], s["description"], s["protagonist_name"], " ".join(s["tags"])]
                    ).lower()
                    if q not in hay:
                        continue
                summaries.append(s)
        summaries.sort(key=lambda x: (1 if x["pinned"] else 0, x["updated_at"]), reverse=True)
        return summaries

    def create_project(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        template_id = str(payload.get("template") or "blank").strip().lower()
        tmpl_profile = next((t["profile"] for t in PROJECT_TEMPLATES if t["id"] == template_id), "animation_2d")
        profile = str(payload.get("profile") or tmpl_profile).strip().lower()
        if profile not in _VALID_PROFILES:
            profile = tmpl_profile

        default_name = {
            "sir_mouse_2d": "The Adventures of Sir Mouse-A-Lot",
            "cinema_hero": "Untitled Cinema Short",
            "slides_showcase": "Artifact Showcase Deck",
        }.get(template_id, "Untitled Project")
        name = re.sub(r"\s+", " ", str(payload.get("name") or default_name).strip())[:100] or default_name
        description = str(payload.get("description") or "").strip()[:400]
        tags = _normalize_tags(payload.get("tags"))
        pinned = bool(payload.get("pinned", False))
        notes = str(payload.get("notes") or "")[:8000]

        pid = f"prj_{secrets.token_hex(5)}"
        now = _utc_iso()
        slides_state = dict(_default_slides_state())
        if isinstance(payload.get("slides_state"), dict):
            slides_state.update(payload["slides_state"])
        story_state = dict(_default_story_state(template_id))
        if isinstance(payload.get("story_state"), dict):
            incoming = dict(payload["story_state"])
            if isinstance(incoming.get("protagonist"), dict):
                merged_prot = dict(story_state["protagonist"])
                merged_prot.update(incoming["protagonist"])
                incoming["protagonist"] = merged_prot
            story_state.update(incoming)
        if not payload.get("story_state") and template_id == "blank":
            story_state["title"] = name
        if not payload.get("slides_state") and template_id == "blank":
            slides_state["title"] = name

        doc: Dict[str, Any] = {
            "schema": PROJECT_SCHEMA,
            "id": pid,
            "name": name,
            "description": description,
            "profile": profile,
            "status": "draft",
            "tags": tags,
            "pinned": pinned,
            "notes": notes,
            "revision": 1,
            "created_at": now,
            "updated_at": now,
            "slides_state": slides_state,
            "story_state": story_state,
            "render_history": [],
        }
        with self._lock:
            pdir = self._project_dir(pid)
            assets_dir = pdir / "assets"
            assets_dir.mkdir(parents=True, exist_ok=True)
            self._promote_state_assets(doc, assets_dir)
            _atomic_write_json(pdir / "project.json", doc)
            enriched = self._enrich(doc)
        if self.tracer is not None:
            self.tracer.emit(
                "INFO",
                "project.created",
                f"Created project {pid} ({name})",
                meta={"project_id": pid, "profile": profile, "template": template_id},
            )
        return enriched

    def get_project(self, project_id: str) -> Dict[str, Any]:
        with self._lock:
            doc = self._load_raw(project_id)
            return self._enrich(doc)

    def save_project(self, project_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        with self._lock:
            doc = self._load_raw(project_id)
            pdir = self._project_dir(project_id)
            assets_dir = pdir / "assets"

            if "name" in payload and str(payload["name"]).strip():
                doc["name"] = re.sub(r"\s+", " ", str(payload["name"]).strip())[:100]
            if "description" in payload:
                doc["description"] = str(payload.get("description") or "").strip()[:400]
            if "profile" in payload:
                pf = str(payload["profile"]).strip().lower()
                if pf in _VALID_PROFILES:
                    doc["profile"] = pf
            if "status" in payload:
                st = str(payload["status"]).strip().lower()
                if st in _VALID_STATUSES:
                    doc["status"] = st
            if "tags" in payload:
                doc["tags"] = _normalize_tags(payload.get("tags"))
            if "pinned" in payload:
                doc["pinned"] = bool(payload.get("pinned"))
            if "notes" in payload:
                doc["notes"] = str(payload.get("notes") or "")[:8000]
            if isinstance(payload.get("slides_state"), dict):
                merged = dict(doc.get("slides_state") or _default_slides_state())
                merged.update(payload["slides_state"])
                doc["slides_state"] = merged
            if isinstance(payload.get("story_state"), dict):
                merged_s = dict(doc.get("story_state") or _default_story_state())
                inc = dict(payload["story_state"])
                if isinstance(inc.get("protagonist"), dict):
                    mp = dict(merged_s.get("protagonist") or {})
                    mp.update(inc["protagonist"])
                    inc["protagonist"] = mp
                merged_s.update(inc)
                doc["story_state"] = merged_s

            self._promote_state_assets(doc, assets_dir)
            doc["revision"] = int(doc.get("revision") or 1) + 1
            doc["updated_at"] = _utc_iso()
            _atomic_write_json(pdir / "project.json", doc)
            enriched = self._enrich(doc)
        if self.tracer is not None:
            self.tracer.emit(
                "DEBUG",
                "project.saved",
                f"Saved project {project_id} rev={doc['revision']}",
                meta={"project_id": project_id, "revision": doc["revision"]},
            )
        return enriched

    def record_render(self, project_id: str, render_meta: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if not project_id or not is_safe_project_id(project_id):
            return None
        with self._lock:
            try:
                doc = self._load_raw(project_id)
            except FileNotFoundError:
                return None
            pdir = self._project_dir(project_id)
            hist = list(doc.get("render_history") or [])
            entry = {
                "timestamp": _utc_iso(),
                "job_id": str(render_meta.get("job_id") or ""),
                "trace_id": str(render_meta.get("trace_id") or ""),
                "profile": str(render_meta.get("profile") or doc.get("profile") or ""),
                "output_name": str(render_meta.get("output_name") or ""),
                "media_url": render_meta.get("media_url"),
                "file_size_mb": render_meta.get("file_size_mb"),
                "duration_s": render_meta.get("duration_s"),
                "av_sync_ms": render_meta.get("av_sync_ms"),
                "codec_used": render_meta.get("codec_used"),
                "keyframes": list(render_meta.get("keyframes") or [])[:16],
            }
            hist.insert(0, entry)
            doc["render_history"] = hist[:MAX_RENDER_HISTORY]
            if doc.get("status") != "archived":
                doc["status"] = "rendered"
            doc["updated_at"] = _utc_iso()
            _atomic_write_json(pdir / "project.json", doc)
            return self._enrich(doc)

    def duplicate_project(self, project_id: str, new_name: Optional[str] = None) -> Dict[str, Any]:
        with self._lock:
            src_doc = self._load_raw(project_id)
            src_dir = self._project_dir(project_id)
            src_assets = src_dir / "assets"

            new_id = f"prj_{secrets.token_hex(5)}"
            dst_dir = self._project_dir(new_id)
            dst_assets = dst_dir / "assets"
            dst_assets.mkdir(parents=True, exist_ok=True)

            if src_assets.exists():
                for item in src_assets.iterdir():
                    if item.is_file():
                        shutil.copy2(item, dst_assets / item.name)

            now = _utc_iso()
            doc = json.loads(json.dumps(src_doc))
            doc["id"] = new_id
            doc["name"] = (
                re.sub(r"\s+", " ", new_name.strip())[:100]
                if new_name and new_name.strip()
                else f"{src_doc.get('name', 'Project')} (Copy)"[:100]
            )
            doc["pinned"] = False
            doc["revision"] = 1
            doc["created_at"] = now
            doc["updated_at"] = now
            if doc.get("status") == "archived":
                doc["status"] = "draft"

            # Rewrite asset paths inside cloned manifest to point to new_id/assets/
            def _remap(val: str) -> str:
                if not val:
                    return val
                p = Path(val)
                if _is_within(p, src_assets):
                    cand = dst_assets / p.name
                    if cand.exists():
                        return str(cand.resolve())
                return val

            story = doc.get("story_state") or {}
            if isinstance(story.get("protagonist"), dict):
                story["protagonist"]["image_path"] = _remap(str(story["protagonist"].get("image_path") or ""))
                story["protagonist"]["voice_sample_path"] = _remap(
                    str(story["protagonist"].get("voice_sample_path") or "")
                )
            story["score_audio_path"] = _remap(str(story.get("score_audio_path") or ""))
            slides = doc.get("slides_state") or {}
            for art in slides.get("artifacts") or []:
                if isinstance(art, dict) and art.get("path"):
                    art["path"] = _remap(str(art["path"]))

            _atomic_write_json(dst_dir / "project.json", doc)
            return self._enrich(doc)

    def delete_project(self, project_id: str) -> bool:
        with self._lock:
            pdir = self._project_dir(project_id)
            if not pdir.exists():
                raise FileNotFoundError(f"Project not found: {project_id}")
            shutil.rmtree(pdir)
        if self.tracer is not None:
            self.tracer.emit(
                "INFO",
                "project.deleted",
                f"Deleted project {project_id}",
                meta={"project_id": project_id},
            )
        return True

    def resolve_asset_path(self, project_id: str, filename: str) -> Path:
        pdir = self._project_dir(project_id)
        assets_dir = (pdir / "assets").resolve()
        safe = Path(filename).name
        if safe != filename or not safe:
            raise ValueError("Invalid asset filename.")
        target = (assets_dir / safe).resolve()
        if not _is_within(target, assets_dir) or target.parent != assets_dir:
            raise ValueError("Asset path escapes project assets directory.")
        if target.suffix.lower() not in _ALLOWED_ASSET_EXTS:
            raise ValueError("Asset file type not allowed.")
        if not target.is_file():
            raise FileNotFoundError(f"Asset not found: {filename}")
        return target

    def export_project_zip_bytes(self, project_id: str) -> Tuple[str, bytes]:
        with self._lock:
            doc = self._load_raw(project_id)
            pdir = self._project_dir(project_id)
            assets_dir = pdir / "assets"
            portable = json.loads(json.dumps(doc))

            def _rel(val: str) -> str:
                if not val:
                    return val
                p = Path(val)
                if _is_within(p, assets_dir):
                    return f"assets/{p.name}"
                return p.name

            story = portable.get("story_state") or {}
            if isinstance(story.get("protagonist"), dict):
                story["protagonist"]["image_path"] = _rel(str(story["protagonist"].get("image_path") or ""))
                story["protagonist"]["voice_sample_path"] = _rel(
                    str(story["protagonist"].get("voice_sample_path") or "")
                )
            story["score_audio_path"] = _rel(str(story.get("score_audio_path") or ""))
            slides = portable.get("slides_state") or {}
            for art in slides.get("artifacts") or []:
                if isinstance(art, dict) and art.get("path"):
                    art["path"] = _rel(str(art["path"]))

            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("project.json", json.dumps(portable, indent=2))
                if assets_dir.exists():
                    for item in sorted(assets_dir.iterdir()):
                        if item.is_file() and item.suffix.lower() in _ALLOWED_ASSET_EXTS:
                            zf.write(item, arcname=f"assets/{item.name}")

            safe_slug = _safe_asset_name(str(doc.get("name") or project_id), project_id)
            return (f"{safe_slug}.cvg.zip", buf.getvalue())
