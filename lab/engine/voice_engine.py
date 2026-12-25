"""Audio-first local voice synthesis & per-frame speech envelope analysis.

Zero external pip dependencies:
- Uses built-in Windows `.NET System.Speech.Synthesis.SpeechSynthesizer` when available
  via a static, non-interpolated PowerShell script (data passed strictly via env vars —
  zero command injection risk), polished through FFmpeg into 48 kHz stereo PCM WAV.
- Falls back cleanly to a deterministic pure-Python speech-cadence WAV generator on
  non-Windows hosts or if SAPI is unavailable.
- Extracts exact duration and per-frame RMS amplitude envelopes to synchronize local
  2.5D speaking cadence & visual activity directly to the spoken audio.
"""

from __future__ import annotations

import math
import os
import re
import struct
import subprocess
import sys
import tempfile
import threading
import time
import wave
from pathlib import Path
from typing import Any, Dict, List, Optional

from .ffmpeg_pipe import find_media_tool
from .story_ir import get_voice_config
from .tracing import TraceLogger

_VOICE_CACHE: Optional[Dict[str, Any]] = None
_VOICE_LOCK = threading.Lock()

_STATIC_SAPI_PROBE_PS = (
    "Add-Type -AssemblyName System.Speech; "
    "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
    "$names = $s.GetInstalledVoices() | Where-Object { $_.Enabled } | "
    "ForEach-Object { $_.VoiceInfo.Name }; "
    "$s.Dispose(); "
    "$names -join '|'"
)

_STATIC_SAPI_SPEAK_PS = (
    "Add-Type -AssemblyName System.Speech; "
    "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
    "$hint = ($env:CVG_TTS_HINT + '').ToLowerInvariant(); "
    "if ($hint -ne '') { "
    "  $match = $s.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Name.ToLowerInvariant().Contains($hint) } | Select-Object -First 1; "
    "  if ($null -ne $match) { $s.SelectVoice($match.VoiceInfo.Name) } "
    "} "
    "$s.Rate = [int]$env:CVG_TTS_RATE; "
    "$s.Volume = 100; "
    "$s.SetOutputToWaveFile($env:CVG_TTS_OUT); "
    "$s.Speak($env:CVG_TTS_TEXT); "
    "$s.Dispose();"
)

_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _sanitize_speech_text(text: str, max_chars: int = 1200) -> str:
    cleaned = _CTRL_RE.sub(" ", text or "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:max_chars]


def probe_local_voice_capabilities(*, force_refresh: bool = False) -> Dict[str, Any]:
    """Cached probe of local TTS availability."""
    global _VOICE_CACHE
    with _VOICE_LOCK:
        if _VOICE_CACHE is not None and not force_refresh:
            return dict(_VOICE_CACHE)

        if sys.platform != "win32":
            info: Dict[str, Any] = {
                "available": False,
                "engine": "local_synth_fallback",
                "voices": [],
                "voice_clone_ready": False,
            }
            _VOICE_CACHE = info
            return dict(info)

        try:
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", _STATIC_SAPI_PROBE_PS],
                capture_output=True,
                text=True,
                timeout=12,
                check=False,
            )
            voices = [v.strip() for v in (proc.stdout or "").strip().split("|") if v.strip()]
            info = {
                "available": proc.returncode == 0 and bool(voices),
                "engine": "local_sapi" if (proc.returncode == 0 and voices) else "local_synth_fallback",
                "voices": voices,
                "voice_clone_ready": False,
            }
        except Exception:
            info = {
                "available": False,
                "engine": "local_synth_fallback",
                "voices": [],
                "voice_clone_ready": False,
            }
        _VOICE_CACHE = info
        return dict(info)


def _write_fallback_cadence_wav(text: str, out_wav: Path, sample_rate: int = 48000, pitch_factor: float = 1.0) -> float:
    """Deterministic formant-modulated cadence WAV used when OS TTS is unavailable."""
    words = [w for w in text.split() if w]
    duration_s = max(1.2, min(16.0, max(1, len(words)) / 2.6))
    n_samples = int(round(duration_s * sample_rate))
    base_f0 = 145.0 * max(0.75, min(1.35, pitch_factor))
    syllable_hz = 3.6
    out = bytearray(n_samples * 4)
    two_pi = 2.0 * math.pi
    for i in range(n_samples):
        t = i / sample_rate
        env_word = 0.55 + 0.45 * math.sin(two_pi * syllable_hz * t)
        env_word = max(0.0, env_word) ** 1.4
        fade = 1.0
        if t < 0.04:
            fade = t / 0.04
        elif t > duration_s - 0.06:
            fade = max(0.0, (duration_s - t) / 0.06)
        f0 = base_f0 * (1.0 + 0.08 * math.sin(two_pi * 1.1 * t))
        sig = (
            math.sin(two_pi * f0 * t) * 0.45
            + math.sin(two_pi * f0 * 2.0 * t) * 0.22
            + math.sin(two_pi * 520.0 * t) * 0.08
        ) * env_word * fade * 0.35
        sample = max(-32767, min(32767, int(round(sig * 32767.0))))
        struct.pack_into("<hh", out, i * 4, sample, sample)

    out_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(out)
    return duration_s


def _polish_wav_with_ffmpeg(
    raw_wav: Path,
    out_wav: Path,
    *,
    sample_rate: int,
    pitch_factor: float,
) -> bool:
    ffmpeg_bin = find_media_tool("ffmpeg")
    if ffmpeg_bin is None:
        return False

    try:
        with wave.open(str(raw_wav), "rb") as wf:
            in_sr = wf.getframerate() or 22050
    except Exception:
        in_sr = 22050

    pf = max(0.80, min(1.20, float(pitch_factor)))
    tempo_comp = 1.0 / pf
    # Apply subtle character pitch shift with tempo compensation + warm cinema vocal chain
    af_chain = (
        f"asetrate={int(round(in_sr * pf))},"
        f"aresample={sample_rate},"
        f"atempo={tempo_comp:.4f},"
        "highpass=f=80,"
        "acompressor=threshold=-16dB:ratio=3:attack=8:release=120,"
        "loudnorm=I=-16:TP=-1.5:LRA=11"
    )
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [
            str(ffmpeg_bin),
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(raw_wav),
            "-af",
            af_chain,
            "-ar",
            str(sample_rate),
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            str(out_wav),
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    return proc.returncode == 0 and out_wav.exists() and out_wav.stat().st_size > 100


def get_wav_duration(wav_path: Path) -> float:
    with wave.open(str(wav_path), "rb") as wf:
        sr = wf.getframerate() or 48000
        return wf.getnframes() / float(sr)


def synthesize_dialogue_wav(
    text: str,
    out_wav: Path,
    *,
    voice_preset: str = "hero_baritone",
    voice_sample_path: Optional[str] = None,  # reserved for Phase 2/3 GPU cloning
    compute_backend: str = "local",
    sample_rate: int = 48000,
    tracer: Optional[TraceLogger] = None,
    trace_id: str = "",
    job_id: str = "",
) -> Dict[str, Any]:
    """Synthesize a single dialogue line into a 48 kHz stereo PCM16 WAV file."""
    _ = voice_sample_path, compute_backend
    clean_text = _sanitize_speech_text(text)
    if not clean_text:
        clean_text = " "

    vcfg = get_voice_config(voice_preset)
    rate = max(-10, min(10, int(vcfg.get("sapi_rate", 0))))
    pitch_factor = float(vcfg.get("pitch_factor", 1.0))
    hint = str(vcfg.get("voice_hint") or "")
    caps = probe_local_voice_capabilities()

    out_wav = Path(out_wav)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    engine_used = "local_synth_fallback"

    if caps.get("available"):
        with tempfile.TemporaryDirectory(prefix=".cvg_tts_", dir=str(out_wav.parent)) as tmp_dir:
            raw_wav = Path(tmp_dir) / "raw_sapi.wav"
            env = dict(os.environ)
            env["CVG_TTS_TEXT"] = clean_text
            env["CVG_TTS_OUT"] = str(raw_wav)
            env["CVG_TTS_RATE"] = str(rate)
            env["CVG_TTS_HINT"] = hint
            try:
                t_sapi = time.perf_counter()
                proc = subprocess.run(
                    ["powershell", "-NoProfile", "-NonInteractive", "-Command", _STATIC_SAPI_SPEAK_PS],
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=35,
                    check=False,
                )
                sapi_ms = (time.perf_counter() - t_sapi) * 1000.0
                if tracer is not None:
                    tracer.log_subprocess(
                        "sapi_tts",
                        ["powershell", "<STATIC_SAPI_SPEAK_PS>"],
                        proc.returncode,
                        sapi_ms,
                        stderr_tail=proc.stderr or "",
                        trace_id=trace_id,
                        job_id=job_id,
                        stage="voice",
                        meta={"voice_preset": vcfg["id"], "chars": len(clean_text)},
                    )
                if proc.returncode == 0 and raw_wav.exists() and raw_wav.stat().st_size > 100:
                    t_pol = time.perf_counter()
                    polished = _polish_wav_with_ffmpeg(raw_wav, out_wav, sample_rate=sample_rate, pitch_factor=pitch_factor)
                    if tracer is not None:
                        tracer.emit(
                            "DEBUG",
                            "voice.polish",
                            "FFmpeg vocal chain finished" if polished else "FFmpeg polish failed; using raw SAPI WAV",
                            trace_id=trace_id,
                            job_id=job_id,
                            stage="voice",
                            duration_ms=(time.perf_counter() - t_pol) * 1000.0,
                            meta={"polished": polished, "pitch_factor": pitch_factor},
                        )
                    if polished:
                        engine_used = "local_sapi"
                    else:
                        # Pure-Python fallback: copy raw WAV as-is
                        out_wav.write_bytes(raw_wav.read_bytes())
                        engine_used = "local_sapi_raw"
            except Exception as exc:
                if tracer is not None:
                    tracer.emit(
                        "WARN",
                        "voice.sapi.fallback",
                        f"Falling back to synth cadence: {exc}",
                        trace_id=trace_id,
                        job_id=job_id,
                        stage="voice",
                        exc=exc,
                    )
                engine_used = "local_synth_fallback"

    if engine_used == "local_synth_fallback":
        _write_fallback_cadence_wav(clean_text, out_wav, sample_rate=sample_rate, pitch_factor=pitch_factor)

    duration_s = round(get_wav_duration(out_wav), 4)
    return {
        "wav_path": str(out_wav.resolve()),
        "duration_s": duration_s,
        "engine": engine_used,
        "sample_rate": sample_rate,
        "voice_preset": vcfg["id"],
    }


def analyze_wav_envelope(wav_path: Path, fps: int) -> List[float]:
    """Return normalized per-frame RMS amplitude in [0.0, 1.0] for local speech sync."""
    fps = max(1, int(fps))
    try:
        with wave.open(str(wav_path), "rb") as wf:
            n_ch = wf.getnchannels()
            sw = wf.getsampwidth()
            sr = wf.getframerate()
            n_frames = wf.getnframes()
            raw = wf.readframes(n_frames)
    except Exception:
        return []

    if sw != 2 or n_ch not in (1, 2) or sr <= 0 or n_frames <= 0:
        return []

    samples_per_vframe = max(1, int(round(sr / float(fps))))
    total_vframes = max(1, int(math.ceil(n_frames / float(samples_per_vframe))))
    byte_stride = n_ch * 2
    values: List[float] = []
    peak = 1e-6

    for vf in range(total_vframes):
        s_start = vf * samples_per_vframe
        s_end = min(n_frames, s_start + samples_per_vframe)
        # Subsample up to ~128 points per video frame for speed
        step = max(1, (s_end - s_start) // 128)
        acc = 0.0
        cnt = 0
        for si in range(s_start, s_end, step):
            offset = si * byte_stride
            if offset + 2 <= len(raw):
                val = struct.unpack_from("<h", raw, offset)[0] / 32768.0
                acc += val * val
                cnt += 1
        rms = math.sqrt(acc / cnt) if cnt else 0.0
        if rms > peak:
            peak = rms
        values.append(rms)

    norm_inv = 1.0 / max(peak, 0.05)
    return [min(1.0, round(v * norm_inv, 4)) for v in values]
