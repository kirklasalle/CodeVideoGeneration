"""Factory registry returning configured SynthesisProvider instances."""

from __future__ import annotations

from typing import Optional

from ..tracing import TraceLogger
from .base import ProviderSettingsStore, SynthesisProvider
from .fal_provider import FalProvider
from .google_veo import GoogleVeoProvider
from .worker_client import HttpWorkerProvider


def build_provider(
    backend_id: str,
    store: ProviderSettingsStore,
    *,
    tracer: Optional[TraceLogger] = None,
) -> Optional[SynthesisProvider]:
    """Return a configured SynthesisProvider for non-local backends, or None for `local`."""
    bid = (backend_id or "local").strip().lower()
    if bid == "local":
        return None
    cfg = store.get_secret_config(bid)
    if bid in ("colab", "remote"):
        url = str(cfg.get("worker_url") or "").strip()
        tok = str(cfg.get("token") or "").strip()
        if not url or not tok:
            return None
        return HttpWorkerProvider(bid, url, tok, tracer=tracer)
    if bid == "cloud_google":
        key = str(cfg.get("api_key") or "").strip()
        if not key:
            return None
        return GoogleVeoProvider(key, models=cfg.get("models"), tracer=tracer)
    if bid == "cloud_fal":
        key = str(cfg.get("api_key") or "").strip()
        if not key:
            return None
        return FalProvider(key, models=cfg.get("models"), tracer=tracer)
    return None
