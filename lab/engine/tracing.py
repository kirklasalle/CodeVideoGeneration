"""Zero-dependency structured trace logger for CodeVideoGeneration (`v0.7.1`).

Writes thread-safe, secret-redacted diagnostic traces inside `<output_dir>/_logs/`:
- `cvg_trace.jsonl` : rotating NDJSON event stream (max 5 MiB x 3 backups)
- `cvg_trace.log`   : human-readable timestamped trace mirror
- `jobs/<id>.jsonl` : per-job dedicated trace stream for instant download & inspection

Logging failures are intentionally swallowed so diagnostics can never crash a render.
"""

from __future__ import annotations

import json
import re
import secrets
import threading
import time
import traceback
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Sequence

MAX_LOG_BYTES = 5 * 1024 * 1024
MAX_BACKUP_FILES = 3
_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_SECRET_KEY_SUBSTRINGS = (
    "token",
    "secret",
    "password",
    "passwd",
    "authorization",
    "api_key",
    "apikey",
    "csrf",
    "cookie",
    "credential",
)


def new_trace_id() -> str:
    return f"tr_{secrets.token_hex(6)}"


def new_span_id() -> str:
    return f"sp_{secrets.token_hex(4)}"


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def is_safe_job_id(job_id: str) -> bool:
    return bool(job_id and _SAFE_ID_RE.match(job_id))


def redact_value(value: Any, *, key_name: str = "") -> Any:
    """Recursively redact values whose dict keys look like credentials or tokens."""
    if key_name:
        low = key_name.lower()
        if any(s in low for s in _SECRET_KEY_SUBSTRINGS):
            return "[REDACTED]"
    if isinstance(value, dict):
        return {str(k): redact_value(v, key_name=str(k)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_value(v) for v in value]
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _format_human_line(evt: Dict[str, Any]) -> str:
    ts = evt.get("ts", "")
    lvl = str(evt.get("level", "INFO")).upper().ljust(5)
    event = str(evt.get("event", ""))
    parts: List[str] = [f"{ts} {lvl} {event}"]
    if evt.get("trace_id"):
        parts.append(f"trace={evt['trace_id']}")
    if evt.get("job_id"):
        parts.append(f"job={evt['job_id']}")
    if evt.get("stage"):
        parts.append(f"stage={evt['stage']}")
    if evt.get("duration_ms") is not None:
        parts.append(f"dur={evt['duration_ms']:.2f}ms")
    msg = str(evt.get("message") or "").strip()
    if msg:
        parts.append(f"| {msg}")
    meta = evt.get("meta")
    if isinstance(meta, dict) and meta:
        try:
            meta_s = json.dumps(meta, ensure_ascii=True, separators=(",", ":"))
            if len(meta_s) > 400:
                meta_s = meta_s[:397] + "..."
            parts.append(f"| {meta_s}")
        except Exception:
            pass
    line = " ".join(parts)
    tb = evt.get("traceback")
    if tb:
        line = line + "\n" + str(tb).rstrip()
    return line


def _rotate_if_needed(path: Path, max_bytes: int = MAX_LOG_BYTES, backups: int = MAX_BACKUP_FILES) -> None:
    try:
        if not path.exists() or path.stat().st_size < max_bytes:
            return
        for idx in range(backups, 0, -1):
            src = path.with_name(f"{path.name}.{idx}") if idx > 0 else path
            dst = path.with_name(f"{path.name}.{idx + 1}")
            if idx == backups:
                src.unlink(missing_ok=True)
            elif src.exists():
                src.replace(dst)
        path.replace(path.with_name(f"{path.name}.1"))
    except Exception:
        pass


class TraceLogger:
    """Thread-safe structured trace logger writing rotating JSONL + readable log files."""

    def __init__(self, logs_dir: Path) -> None:
        self.logs_dir = Path(logs_dir).resolve()
        self.jobs_dir = self.logs_dir / "jobs"
        self.jsonl_path = self.logs_dir / "cvg_trace.jsonl"
        self.log_path = self.logs_dir / "cvg_trace.log"
        self._lock = threading.RLock()
        try:
            self.jobs_dir.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass

    def _safe_job_path(self, job_id: str) -> Optional[Path]:
        if not is_safe_job_id(job_id):
            return None
        candidate = (self.jobs_dir / f"{job_id}.jsonl").resolve()
        try:
            if not candidate.is_relative_to(self.jobs_dir.resolve()):
                return None
        except Exception:
            return None
        return candidate

    def get_job_trace_path(self, job_id: str) -> Optional[Path]:
        return self._safe_job_path(job_id)

    def get_main_log_path(self) -> Path:
        return self.log_path

    def emit(
        self,
        level: str,
        event: str,
        message: str = "",
        *,
        trace_id: str = "",
        job_id: str = "",
        span_id: str = "",
        parent_span_id: str = "",
        stage: str = "",
        duration_ms: Optional[float] = None,
        meta: Optional[Dict[str, Any]] = None,
        exc: Optional[BaseException] = None,
    ) -> Dict[str, Any]:
        evt: Dict[str, Any] = {
            "ts": _utc_iso(),
            "level": str(level or "INFO").upper(),
            "event": str(event or "log"),
            "trace_id": trace_id or "",
            "job_id": job_id or "",
            "span_id": span_id or "",
            "parent_span_id": parent_span_id or "",
            "stage": stage or "",
            "thread": threading.current_thread().name,
            "message": str(message or ""),
        }
        if duration_ms is not None:
            evt["duration_ms"] = round(float(duration_ms), 2)
        if meta:
            evt["meta"] = redact_value(meta)
        if exc is not None:
            evt["error_type"] = type(exc).__name__
            evt["error_message"] = str(exc)
            if isinstance(exc, OSError):
                if getattr(exc, "errno", None) is not None:
                    evt["errno"] = exc.errno
                if getattr(exc, "winerror", None) is not None:
                    evt["winerror"] = exc.winerror
            evt["traceback"] = "".join(
                traceback.format_exception(type(exc), exc, exc.__traceback__)
            )

        try:
            ndjson_line = json.dumps(evt, ensure_ascii=True) + "\n"
            human_line = _format_human_line(evt) + "\n"
            with self._lock:
                self.jobs_dir.mkdir(parents=True, exist_ok=True)
                _rotate_if_needed(self.jsonl_path)
                _rotate_if_needed(self.log_path)
                with self.jsonl_path.open("a", encoding="utf-8") as fh:
                    fh.write(ndjson_line)
                with self.log_path.open("a", encoding="utf-8") as fh:
                    fh.write(human_line)
                if job_id:
                    jp = self._safe_job_path(job_id)
                    if jp is not None:
                        with jp.open("a", encoding="utf-8") as jfh:
                            jfh.write(ndjson_line)
        except Exception:
            pass
        return evt

    @contextmanager
    def span(
        self,
        name: str,
        *,
        trace_id: str = "",
        job_id: str = "",
        parent_span_id: str = "",
        stage: str = "",
        meta: Optional[Dict[str, Any]] = None,
    ) -> Iterator[str]:
        sp_id = new_span_id()
        t0 = time.perf_counter()
        self.emit(
            "DEBUG",
            f"{name}.start",
            f"Starting {name}",
            trace_id=trace_id,
            job_id=job_id,
            span_id=sp_id,
            parent_span_id=parent_span_id,
            stage=stage,
            meta=meta,
        )
        try:
            yield sp_id
        except BaseException as exc:
            dur_ms = (time.perf_counter() - t0) * 1000.0
            self.emit(
                "ERROR",
                f"{name}.error",
                f"{name} failed: {type(exc).__name__}: {exc}",
                trace_id=trace_id,
                job_id=job_id,
                span_id=sp_id,
                parent_span_id=parent_span_id,
                stage=stage,
                duration_ms=dur_ms,
                meta=meta,
                exc=exc,
            )
            raise
        else:
            dur_ms = (time.perf_counter() - t0) * 1000.0
            self.emit(
                "INFO",
                f"{name}.end",
                f"Completed {name}",
                trace_id=trace_id,
                job_id=job_id,
                span_id=sp_id,
                parent_span_id=parent_span_id,
                stage=stage,
                duration_ms=dur_ms,
                meta=meta,
            )

    def log_subprocess(
        self,
        label: str,
        cmd: Sequence[Any],
        returncode: int,
        duration_ms: float,
        *,
        stderr_tail: str = "",
        trace_id: str = "",
        job_id: str = "",
        stage: str = "",
        meta: Optional[Dict[str, Any]] = None,
    ) -> None:
        safe_cmd = [str(c) for c in cmd]
        if len(safe_cmd) > 32:
            safe_cmd = safe_cmd[:32] + [f"...(+{len(cmd) - 32} args)"]
        payload: Dict[str, Any] = {
            "exe": Path(safe_cmd[0]).name if safe_cmd else "",
            "returncode": returncode,
            "argv_preview": " ".join(safe_cmd)[:600],
        }
        if stderr_tail:
            payload["stderr_tail"] = stderr_tail[-800:]
        if meta:
            payload.update(meta)
        lvl = "INFO" if returncode == 0 else "ERROR"
        self.emit(
            lvl,
            f"subprocess.{label}",
            f"{label} exited {returncode}",
            trace_id=trace_id,
            job_id=job_id,
            stage=stage,
            duration_ms=duration_ms,
            meta=payload,
        )

    def read_recent(
        self,
        limit: int = 200,
        *,
        job_id: Optional[str] = None,
        level: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        limit = max(1, min(1000, int(limit or 200)))
        if job_id is not None and job_id != "":
            src = self._safe_job_path(job_id)
            if src is None:
                raise ValueError(f"Invalid job_id format: {job_id!r}")
        else:
            src = self.jsonl_path

        if not src.exists() or not src.is_file():
            return []

        want_lvl = (level or "").strip().upper()
        events: List[Dict[str, Any]] = []
        try:
            with self._lock:
                lines = src.read_text(encoding="utf-8", errors="replace").splitlines()
            for ln in reversed(lines):
                if not ln.strip():
                    continue
                try:
                    obj = json.loads(ln)
                except json.JSONDecodeError:
                    continue
                if want_lvl and str(obj.get("level", "")).upper() != want_lvl:
                    continue
                events.append(obj)
                if len(events) >= limit:
                    break
            events.reverse()
        except Exception:
            return []
        return events
