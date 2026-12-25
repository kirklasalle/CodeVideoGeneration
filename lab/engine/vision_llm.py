"""
Dual-Backend Local Vision LLM Client (Ollama + llama.cpp / llama-server)
========================================================================
Zero external Python dependencies (uses stdlib urllib + base64 + json; optional
Pillow downscaling to keep visual token KV caches safely inside 4 GB VRAM).

Supported backends:
  - "ollama"   : POST <base_url>/api/chat (native Ollama API with explicit num_ctx)
  - "llamacpp" : POST <base_url>/v1/chat/completions (OpenAI-compatible llama-server API)
  - "auto"     : probes llama-server first, then Ollama
"""

from __future__ import annotations

import base64
import io
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"
DEFAULT_LLAMACPP_URL = "http://127.0.0.1:8080"
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def validate_vlm_url(url: str, *, allow_remote: bool = False) -> str:
    """Validate VLM endpoint URL to block SSRF, file:// URIs, and embedded credentials."""
    cleaned = (url or "").strip()
    if not cleaned:
        raise ValueError("VLM URL must not be empty.")
    parsed = urllib.parse.urlparse(cleaned)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"Unsupported VLM URL scheme: {parsed.scheme!r} (only http/https allowed).")
    if parsed.username or parsed.password:
        raise ValueError("VLM URL must not contain embedded credentials.")
    host = (parsed.hostname or "").lower()
    if not host:
        raise ValueError("VLM URL must include a hostname.")
    if not allow_remote and host not in _LOOPBACK_HOSTS:
        raise ValueError(
            f"Remote VLM URL host {host!r} rejected (loopback only unless allow_remote=True)."
        )
    return cleaned.rstrip("/")


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        raise urllib.error.HTTPError(
            req.full_url,
            code,
            "Redirects disabled for VLM requests",
            headers,
            fp,
        )


_NO_REDIRECT_OPENER = urllib.request.build_opener(_NoRedirectHandler)


def _sniff_image_mime(raw: bytes) -> str:
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    if raw.startswith(b"BM"):
        return "image/bmp"
    return "image/png"


@dataclass(frozen=True)
class VlmConfig:
    backend: str = "auto"  # "ollama" | "llamacpp" | "auto"
    base_url: Optional[str] = None
    model: str = "qwen3-vl:2b"
    num_ctx: int = 2048
    max_tokens: int = 220
    temperature: float = 0.0
    seed: Optional[int] = 42
    max_image_dim: int = 640
    timeout_s: float = 90.0
    keep_alive: str = "2m"
    disable_thinking: bool = True
    allow_remote_url: bool = False


@dataclass(frozen=True)
class VlmResponse:
    backend: str
    model: str
    text: str
    wall_s: float
    prompt_tokens: int
    eval_tokens: int
    prompt_tps: float
    eval_tps: float
    orig_size: Tuple[int, int]
    sent_size: Tuple[int, int]


def downscale_image_to_png_bytes(
    image_path: Path,
    max_dim: int = 640,
) -> Tuple[bytes, Tuple[int, int], Tuple[int, int]]:
    """
    Load an image and shrink its longest edge to `max_dim` pixels before sending
    to a local VLM. Prevents visual-token KV-cache spikes on 4 GB VRAM GPUs.
    Falls back to raw file bytes if Pillow is not installed.
    """
    raw = image_path.read_bytes()
    try:
        from PIL import Image  # optional enhancement
    except ImportError:
        return raw, (0, 0), (0, 0)

    with Image.open(io.BytesIO(raw)) as img:
        orig_size = (img.width, img.height)
        rgb = img.convert("RGB")
        if max(rgb.width, rgb.height) > max_dim and max_dim > 0:
            scale = max_dim / float(max(rgb.width, rgb.height))
            new_w = max(1, int(round(rgb.width * scale)))
            new_h = max(1, int(round(rgb.height * scale)))
            rgb = rgb.resize((new_w, new_h), Image.Resampling.LANCZOS)
        sent_size = (rgb.width, rgb.height)
        buf = io.BytesIO()
        rgb.save(buf, format="PNG", optimize=False)
        return buf.getvalue(), orig_size, sent_size


def _http_json(
    method: str,
    url: str,
    payload: Optional[Dict[str, Any]] = None,
    timeout_s: float = 90.0,
    *,
    allow_remote: bool = False,
    max_response_bytes: int = 8 * 1024 * 1024,
) -> Dict[str, Any]:
    safe_url = validate_vlm_url(url, allow_remote=allow_remote)
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(safe_url, data=data, headers=headers, method=method)
    with _NO_REDIRECT_OPENER.open(req, timeout=timeout_s) as resp:
        raw_body = resp.read(max_response_bytes + 1)
        if len(raw_body) > max_response_bytes:
            raise ValueError("VLM response exceeded size limit.")
        body = raw_body.decode("utf-8")
        return json.loads(body) if body.strip() else {}


def probe_backends(
    ollama_url: str = DEFAULT_OLLAMA_URL,
    llamacpp_url: str = DEFAULT_LLAMACPP_URL,
    timeout_s: float = 2.0,
    *,
    allow_remote: bool = False,
) -> Dict[str, Dict[str, Any]]:
    """Non-blocking availability check for both Ollama and llama.cpp servers."""
    safe_ollama = validate_vlm_url(ollama_url, allow_remote=allow_remote)
    safe_llamacpp = validate_vlm_url(llamacpp_url, allow_remote=allow_remote)
    status: Dict[str, Dict[str, Any]] = {
        "ollama": {"online": False, "url": safe_ollama, "models": []},
        "llamacpp": {"online": False, "url": safe_llamacpp, "models": []},
    }

    try:
        res = _http_json(
            "GET",
            f"{status['ollama']['url']}/api/tags",
            timeout_s=timeout_s,
            allow_remote=allow_remote,
        )
        models = [m.get("name", "") for m in res.get("models", []) if isinstance(m, dict)]
        status["ollama"]["online"] = True
        status["ollama"]["models"] = models
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
        pass

    base_lc = status["llamacpp"]["url"]
    try:
        res = _http_json("GET", f"{base_lc}/health", timeout_s=timeout_s, allow_remote=allow_remote)
        if res.get("status") in ("ok", "loading model", None):
            status["llamacpp"]["online"] = True
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
        pass

    if status["llamacpp"]["online"]:
        try:
            mres = _http_json(
                "GET",
                f"{base_lc}/v1/models",
                timeout_s=timeout_s,
                allow_remote=allow_remote,
            )
            status["llamacpp"]["models"] = [
                m.get("id", "") for m in mres.get("data", []) if isinstance(m, dict)
            ]
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
            pass

    return status


def resolve_backend(cfg: VlmConfig) -> Tuple[str, str]:
    """Return concrete (backend_name, base_url)."""
    if cfg.backend == "ollama":
        url = validate_vlm_url(cfg.base_url or DEFAULT_OLLAMA_URL, allow_remote=cfg.allow_remote_url)
        return "ollama", url
    if cfg.backend == "llamacpp":
        url = validate_vlm_url(
            cfg.base_url or DEFAULT_LLAMACPP_URL, allow_remote=cfg.allow_remote_url
        )
        return "llamacpp", url
    if cfg.backend == "auto":
        if cfg.base_url:
            safe_url = validate_vlm_url(cfg.base_url, allow_remote=cfg.allow_remote_url)
            # Explicit URL without backend: probe OpenAI /health first, else Ollama
            try:
                _http_json(
                    "GET", f"{safe_url}/health", timeout_s=1.5, allow_remote=cfg.allow_remote_url
                )
                return "llamacpp", safe_url
            except Exception:
                return "ollama", safe_url
        probed = probe_backends(allow_remote=cfg.allow_remote_url)
        if probed["llamacpp"]["online"]:
            return "llamacpp", probed["llamacpp"]["url"]
        if probed["ollama"]["online"]:
            return "ollama", probed["ollama"]["url"]
        raise RuntimeError(
            "No local VLM server detected. Start llama-server (port 8080) or Ollama (port 11434)."
        )
    raise ValueError(f"Unsupported VLM backend: {cfg.backend!r}")


def _strip_think_tags(text: str) -> str:
    """Remove <think>...</think> wrappers so rendered video captions stay clean."""
    t = text.strip()
    if "<think>" in t and "</think>" in t:
        _, _, after = t.partition("</think>")
        after = after.strip()
        if after:
            return after
    if t.startswith("<think>"):
        t = t[len("<think>") :].strip()
    return t


def _call_ollama(
    base_url: str,
    b64_img: str,
    prompt: str,
    cfg: VlmConfig,
    orig_size: Tuple[int, int],
    sent_size: Tuple[int, int],
) -> VlmResponse:
    url = f"{base_url}/api/chat"
    options: Dict[str, Any] = {
        "num_ctx": cfg.num_ctx,
        "num_predict": cfg.max_tokens,
        "temperature": cfg.temperature,
    }
    if cfg.seed is not None:
        options["seed"] = cfg.seed
    payload: Dict[str, Any] = {
        "model": cfg.model,
        "messages": [
            {
                "role": "user",
                "content": prompt,
                "images": [b64_img],
            }
        ],
        "stream": False,
        "keep_alive": cfg.keep_alive,
        "options": options,
    }
    if cfg.disable_thinking and ("qwen3" in cfg.model.lower() or "thinking" in cfg.model.lower()):
        payload["think"] = False

    t0 = time.perf_counter()
    try:
        res = _http_json(
            "POST",
            url,
            payload=payload,
            timeout_s=cfg.timeout_s,
            allow_remote=cfg.allow_remote_url,
        )
    except urllib.error.HTTPError as exc:
        # Older Ollama builds or non-thinking models may reject "think": false
        if "think" in payload and exc.code in (400, 422):
            payload.pop("think", None)
            res = _http_json(
                "POST",
                url,
                payload=payload,
                timeout_s=cfg.timeout_s,
                allow_remote=cfg.allow_remote_url,
            )
        else:
            raise
    wall_s = time.perf_counter() - t0

    msg = res.get("message", {}) if isinstance(res.get("message"), dict) else {}
    raw_content = (msg.get("content") or "").strip()
    text = _strip_think_tags(raw_content)

    p_tok = int(res.get("prompt_eval_count") or 0)
    e_tok = int(res.get("eval_count") or 0)
    p_ns = float(res.get("prompt_eval_duration") or 0.0)
    e_ns = float(res.get("eval_duration") or 0.0)
    p_tps = (p_tok / (p_ns / 1e9)) if p_ns > 0 else 0.0
    e_tps = (e_tok / (e_ns / 1e9)) if e_ns > 0 else 0.0

    return VlmResponse(
        backend="ollama",
        model=cfg.model,
        text=text,
        wall_s=wall_s,
        prompt_tokens=p_tok,
        eval_tokens=e_tok,
        prompt_tps=p_tps,
        eval_tps=e_tps,
        orig_size=orig_size,
        sent_size=sent_size,
    )


def _call_llamacpp(
    base_url: str,
    b64_img: str,
    prompt: str,
    cfg: VlmConfig,
    orig_size: Tuple[int, int],
    sent_size: Tuple[int, int],
    img_mime: str = "image/png",
) -> VlmResponse:
    url = f"{base_url}/v1/chat/completions"
    payload: Dict[str, Any] = {
        "model": cfg.model,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{img_mime};base64,{b64_img}"},
                    },
                ],
            }
        ],
        "max_tokens": cfg.max_tokens,
        "temperature": cfg.temperature,
        "stream": False,
    }
    if cfg.seed is not None:
        payload["seed"] = cfg.seed

    t0 = time.perf_counter()
    res = _http_json(
        "POST",
        url,
        payload=payload,
        timeout_s=cfg.timeout_s,
        allow_remote=cfg.allow_remote_url,
    )
    wall_s = time.perf_counter() - t0

    choices = res.get("choices") or []
    text = ""
    if choices and isinstance(choices[0], dict):
        msg = choices[0].get("message") or {}
        raw_content = (msg.get("content") or "").strip()
        text = _strip_think_tags(raw_content)

    usage = res.get("usage") or {}
    timings = res.get("timings") or {}
    p_tok = int(usage.get("prompt_tokens") or timings.get("prompt_n") or 0)
    e_tok = int(usage.get("completion_tokens") or timings.get("predicted_n") or 0)
    p_tps = float(timings.get("prompt_per_second") or 0.0)
    e_tps = float(timings.get("predicted_per_second") or 0.0)

    if e_tps <= 0.0 and e_tok > 0 and wall_s > 0:
        e_tps = e_tok / wall_s

    return VlmResponse(
        backend="llamacpp",
        model=str(res.get("model") or cfg.model),
        text=text,
        wall_s=wall_s,
        prompt_tokens=p_tok,
        eval_tokens=e_tok,
        prompt_tps=p_tps,
        eval_tps=e_tps,
        orig_size=orig_size,
        sent_size=sent_size,
    )


def analyze_image(image_path: Path, prompt: str, cfg: VlmConfig) -> VlmResponse:
    """Send a downscaled image + prompt to Ollama or llama-server."""
    backend, base_url = resolve_backend(cfg)
    img_bytes, orig_size, sent_size = downscale_image_to_png_bytes(image_path, cfg.max_image_dim)
    img_mime = _sniff_image_mime(img_bytes)
    b64_img = base64.b64encode(img_bytes).decode("ascii")
    if backend == "ollama":
        return _call_ollama(base_url, b64_img, prompt, cfg, orig_size, sent_size)
    return _call_llamacpp(base_url, b64_img, prompt, cfg, orig_size, sent_size, img_mime=img_mime)


def unload_ollama_model(
    model: str,
    base_url: str = DEFAULT_OLLAMA_URL,
    *,
    allow_remote: bool = False,
) -> None:
    """Immediately evict an Ollama model from VRAM (keep_alive: 0)."""
    try:
        _http_json(
            "POST",
            f"{validate_vlm_url(base_url, allow_remote=allow_remote)}/api/generate",
            payload={"model": model, "keep_alive": 0},
            timeout_s=15.0,
            allow_remote=allow_remote,
        )
    except Exception:
        pass
