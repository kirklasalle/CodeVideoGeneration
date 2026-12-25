"""Unified SynthesisProvider interface, SSRF-safe HTTP helpers & masked secret store (`v0.8.5`).

Pure Python 3 stdlib only. Connects Local Studio to:
- `colab` / `remote` : Self-hosted FastAPI GPU worker (`HttpWorkerProvider`)
- `cloud_google`     : Google Gemini / Veo Cloud API (`GoogleVeoProvider`)
- `cloud_fal`        : fal.ai Serverless Queue API (`FalProvider`)

While keeping `local` (Local 2.5D + Local SAPI) as the explicit default backend.
"""

from __future__ import annotations

import ipaddress
import json
import os
import threading
import urllib.error
import urllib.parse
import urllib.request
import uuid
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Dict, Optional

MAX_HTTP_RESPONSE_BYTES = 128 * 1024 * 1024  # 128 MiB cap for base64 video payloads
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_BLOCKED_METADATA_HOSTS = frozenset(
    {
        "169.254.169.254",
        "metadata.google.internal",
        "metadata",
        "100.100.100.200",
        "fd00:ec2::254",
    }
)


def validate_provider_url(raw_url: str, *, allow_http_loopback: bool = True) -> str:
    """Validate a provider endpoint URL strictly against SSRF and insecure transport."""
    url = (raw_url or "").strip().rstrip("/")
    if not url:
        raise ValueError("Provider URL cannot be empty.")
    parsed = urllib.parse.urlparse(url)
    scheme = (parsed.scheme or "").lower()
    if scheme not in ("https", "http"):
        raise ValueError(f"Unsupported URL scheme {scheme!r} (only https:// or loopback http:// allowed).")
    if parsed.username or parsed.password:
        raise ValueError("Embedded credentials in provider URL are not allowed.")
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise ValueError("Provider URL is missing a valid hostname.")
    if host in _BLOCKED_METADATA_HOSTS:
        raise ValueError(f"Blocked metadata host: {host}")

    is_loopback = host in _LOOPBACK_HOSTS
    try:
        ip_obj = ipaddress.ip_address(host)
    except ValueError:
        ip_obj = None

    if ip_obj is not None:
        if ip_obj.is_loopback:
            is_loopback = True
        elif ip_obj.is_link_local or ip_obj.is_multicast or ip_obj.is_unspecified:
            raise ValueError(f"Blocked link-local/non-routable address: {host}")

    if scheme == "http" and not (allow_http_loopback and is_loopback):
        raise ValueError("Remote provider URLs must use https:// (http:// is allowed on loopback only).")

    return url


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        raise urllib.error.HTTPError(req.full_url, code, f"Redirect blocked ({code})", headers, fp)


def http_json_request(
    method: str,
    url: str,
    *,
    headers: Optional[Dict[str, str]] = None,
    payload: Optional[Dict[str, Any]] = None,
    timeout: float = 60.0,
    max_bytes: int = MAX_HTTP_RESPONSE_BYTES,
    allow_http_loopback: bool = True,
) -> Dict[str, Any]:
    """Perform a redirect-blocked, bounded JSON HTTP request using Python stdlib only."""
    safe_url = validate_provider_url(url, allow_http_loopback=allow_http_loopback)
    hdrs = {"Accept": "application/json"}
    if headers:
        hdrs.update(headers)
    body_bytes: Optional[bytes] = None
    if payload is not None:
        body_bytes = json.dumps(payload).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")

    req = urllib.request.Request(safe_url, data=body_bytes, headers=hdrs, method=method.upper())
    opener = urllib.request.build_opener(_NoRedirectHandler())
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read(max_bytes + 1)
            if len(raw) > max_bytes:
                raise RuntimeError(f"Provider response exceeded {max_bytes} byte safety limit.")
            if not raw:
                return {}
            return json.loads(raw.decode("utf-8"))
    except urllib.error.HTTPError as exc:
        err_body = ""
        try:
            err_body = exc.read(4096).decode("utf-8", errors="replace").strip()
        except Exception:
            pass
        raise RuntimeError(f"Provider HTTP {exc.code}: {err_body or exc.reason}") from exc


def http_download_bytes(
    url: str,
    *,
    headers: Optional[Dict[str, str]] = None,
    timeout: float = 120.0,
    max_bytes: int = MAX_HTTP_RESPONSE_BYTES,
) -> bytes:
    """Download binary bytes safely without following arbitrary redirects."""
    safe_url = validate_provider_url(url, allow_http_loopback=True)
    req = urllib.request.Request(safe_url, headers=headers or {}, method="GET")
    opener = urllib.request.build_opener(_NoRedirectHandler())
    with opener.open(req, timeout=timeout) as resp:
        data = resp.read(max_bytes + 1)
        if len(data) > max_bytes:
            raise RuntimeError(f"Downloaded media exceeded {max_bytes} byte limit.")
        return data


def _mask_secret(secret: str) -> str:
    s = (secret or "").strip()
    if not s:
        return ""
    if len(s) <= 4:
        return "****"
    return f"****{s[-4:]}"


class ProviderSettingsStore:
    """Thread-safe local credential & URL store with env-var fallback and masked status."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path).resolve()
        self._lock = threading.RLock()

    def _load_raw(self) -> Dict[str, Any]:
        if not self.path.is_file():
            return {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _save_raw(self, data: Dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(f".{self.path.name}.{uuid.uuid4().hex[:8]}.tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    def update(self, backend_id: str, cfg: Dict[str, Any]) -> Dict[str, Any]:
        bid = (backend_id or "").strip().lower()
        if bid not in ("colab", "remote", "cloud_google", "cloud_fal"):
            raise ValueError(f"Unsupported configurable backend: {backend_id!r}")
        with self._lock:
            all_cfg = self._load_raw()
            entry = dict(all_cfg.get(bid) or {})
            if "worker_url" in cfg:
                raw_u = str(cfg.get("worker_url") or "").strip()
                entry["worker_url"] = validate_provider_url(raw_u) if raw_u else ""
            if "token" in cfg and str(cfg.get("token") or "").strip():
                entry["token"] = str(cfg["token"]).strip()
            if cfg.get("clear_token"):
                entry.pop("token", None)
            if "api_key" in cfg and str(cfg.get("api_key") or "").strip():
                entry["api_key"] = str(cfg["api_key"]).strip()
            if cfg.get("clear_api_key"):
                entry.pop("api_key", None)
            if isinstance(cfg.get("models"), dict):
                merged = dict(entry.get("models") or {})
                for k, v in cfg["models"].items():
                    if str(v or "").strip():
                        merged[str(k)] = str(v).strip()[:120]
                entry["models"] = merged
            all_cfg[bid] = entry
            self._save_raw(all_cfg)
        return self.get_public_status()[bid]

    def get_secret_config(self, backend_id: str) -> Dict[str, Any]:
        """Internal use only: returns resolved URL/token/key with env-var fallback."""
        bid = (backend_id or "").strip().lower()
        with self._lock:
            entry = dict(self._load_raw().get(bid) or {})
        if bid == "colab":
            url = str(entry.get("worker_url") or os.environ.get("CVG_COLAB_URL") or "").strip()
            tok = str(entry.get("token") or os.environ.get("CVG_COLAB_TOKEN") or "").strip()
            return {"worker_url": url, "token": tok, "models": dict(entry.get("models") or {})}
        if bid == "remote":
            url = str(entry.get("worker_url") or os.environ.get("CVG_REMOTE_URL") or "").strip()
            tok = str(entry.get("token") or os.environ.get("CVG_REMOTE_TOKEN") or "").strip()
            return {"worker_url": url, "token": tok, "models": dict(entry.get("models") or {})}
        if bid == "cloud_google":
            key = str(entry.get("api_key") or os.environ.get("GEMINI_API_KEY") or "").strip()
            return {"api_key": key, "models": dict(entry.get("models") or {})}
        if bid == "cloud_fal":
            key = str(entry.get("api_key") or os.environ.get("FAL_KEY") or "").strip()
            return {"api_key": key, "models": dict(entry.get("models") or {})}
        return {}

    def get_public_status(self) -> Dict[str, Dict[str, Any]]:
        """Browser-safe status summary — NEVER exposes raw tokens or API keys."""
        with self._lock:
            raw = self._load_raw()

        def _worker_pub(bid: str, env_url: str, env_tok: str) -> Dict[str, Any]:
            e = dict(raw.get(bid) or {})
            saved_url = str(e.get("worker_url") or "").strip()
            saved_tok = str(e.get("token") or "").strip()
            e_url = os.environ.get(env_url, "").strip()
            e_tok = os.environ.get(env_tok, "").strip()
            eff_url = saved_url or e_url
            eff_tok = saved_tok or e_tok
            return {
                "configured": bool(eff_url and eff_tok),
                "worker_url": eff_url,
                "has_token": bool(eff_tok),
                "token_hint": _mask_secret(eff_tok),
                "source": "saved" if (saved_url or saved_tok) else ("env" if (e_url or e_tok) else "none"),
                "models": dict(e.get("models") or {}),
            }

        def _cloud_pub(bid: str, env_key: str, default_models: Dict[str, str]) -> Dict[str, Any]:
            e = dict(raw.get(bid) or {})
            saved_k = str(e.get("api_key") or "").strip()
            env_k = os.environ.get(env_key, "").strip()
            eff_k = saved_k or env_k
            models = dict(default_models)
            if isinstance(e.get("models"), dict):
                models.update(e["models"])
            return {
                "configured": bool(eff_k),
                "has_token": bool(eff_k),
                "token_hint": _mask_secret(eff_k),
                "source": "saved" if saved_k else ("env" if env_k else "none"),
                "models": models,
            }

        return {
            "local": {"configured": True, "source": "builtin", "has_token": False, "token_hint": ""},
            "colab": _worker_pub("colab", "CVG_COLAB_URL", "CVG_COLAB_TOKEN"),
            "remote": _worker_pub("remote", "CVG_REMOTE_URL", "CVG_REMOTE_TOKEN"),
            "cloud_google": _cloud_pub(
                "cloud_google",
                "GEMINI_API_KEY",
                {
                    "image": "gemini-2.5-flash-image-preview",
                    "video": "veo-3.0-generate-preview",
                    "tts": "gemini-2.5-flash-preview-tts",
                },
            ),
            "cloud_fal": _cloud_pub(
                "cloud_fal",
                "FAL_KEY",
                {
                    "image": "fal-ai/flux-pro/kontext",
                    "video": "fal-ai/wan-i2v",
                    "tts": "fal-ai/f5-tts",
                    "lipsync": "fal-ai/latentsync",
                },
            ),
        }


class SynthesisProvider(ABC):
    """Unified interface for Colab, Remote Open-Weight, and Cloud API video backends."""

    provider_id: str = "base"

    @abstractmethod
    def health_check(self) -> Dict[str, Any]:
        raise NotImplementedError

    def synthesize_voice(
        self,
        text: str,
        out_wav: Path,
        *,
        voice_preset: str = "hero_baritone",
        voice_sample_path: Optional[str] = None,
    ) -> Dict[str, Any]:
        raise NotImplementedError(f"{self.provider_id} does not implement voice synthesis.")

    def generate_shot_keyframe(
        self,
        prompt: str,
        out_png: Path,
        *,
        reference_image_path: Optional[str] = None,
        style_prompt: str = "",
        width: int = 1280,
        height: int = 720,
        seed: int = 42,
    ) -> Dict[str, Any]:
        raise NotImplementedError(f"{self.provider_id} does not implement keyframe generation.")

    def generate_shot_video(
        self,
        keyframe_path: Path,
        prompt: str,
        out_mp4: Path,
        *,
        duration_s: float = 4.0,
        fps: int = 24,
        audio_path: Optional[Path] = None,
        lipsync_route: str = "joint_audio_video",
        seed: int = 42,
    ) -> Dict[str, Any]:
        raise NotImplementedError(f"{self.provider_id} does not implement video generation.")

    def apply_lipsync(
        self,
        video_path: Path,
        audio_path: Path,
        out_mp4: Path,
        *,
        lipsync_route: str = "human_driver",
    ) -> Dict[str, Any]:
        raise NotImplementedError(f"{self.provider_id} does not implement lip-sync.")
