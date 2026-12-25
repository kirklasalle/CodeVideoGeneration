"""Stereo 48 kHz procedural DSP synthesizer locked to the visual beat clock."""

from __future__ import annotations

import math
import struct

BEAT_HZ = 2.0
CHORD_FREQS = (130.8128, 195.9977, 246.9417, 293.6648)  # Warm Cmaj9


def render_audio_chunk(
    num_samples: int,
    sample_rate: int,
    start_sample_idx: int,
    total_samples: int,
    channels: int = 2,
) -> bytes:
    """
    Pure function synthesizing 16-bit signed little-endian PCM audio (mono or stereo).
    Features a stereo-widened Cmaj9 pad (fundamental + gentle 2nd harmonic),
    tight beat-locked kick pulse, orbital stereo shimmer, and soft tanh limiter.
    """
    if channels not in (1, 2):
        raise ValueError(f"Unsupported channel count: {channels}")

    two_pi = 2.0 * math.pi
    inv_sr = 1.0 / sample_rate
    fade_len = int(sample_rate * 0.15)
    out = bytearray(num_samples * channels * 2)

    for i in range(num_samples):
        k = start_sample_idx + i
        t = k * inv_sr

        # Warm stereo-widened pad (left/right subtle detune + pan spread)
        pad_l = 0.0
        pad_r = 0.0
        for j, freq in enumerate(CHORD_FREQS):
            pan = (j / (len(CHORD_FREQS) - 1)) * 2.0 - 1.0  # -1..+1
            g_l = 0.5 * (1.0 - pan * 0.55)
            g_r = 0.5 * (1.0 + pan * 0.55)
            ph = two_pi * freq * t + j * 0.7
            voice = math.sin(ph) * 0.13 + math.sin(2.0 * ph) * 0.022
            pad_l += voice * g_l
            pad_r += voice * g_r

        # Gentle orbital shimmer tone panning slowly with the main satellite
        shimmer_freq = 587.3295  # D5
        shimmer_pan = math.sin(t * 1.45) * 0.65
        shimmer_env = 0.022 * (0.45 + 0.55 * math.sin(t * BEAT_HZ * math.pi * 0.5) ** 2)
        shimmer = math.sin(two_pi * shimmer_freq * t) * shimmer_env
        sh_l = shimmer * (0.5 - 0.5 * shimmer_pan)
        sh_r = shimmer * (0.5 + 0.5 * shimmer_pan)

        # Beat-locked tight sub-bass kick (analytical integral of pitch envelope)
        beat_phase = (t * BEAT_HZ) % 1.0
        beat_t = beat_phase / BEAT_HZ
        kick_phase = two_pi * (52.0 * beat_t + (118.0 / 32.0) * (1.0 - math.exp(-beat_t * 32.0)))
        kick = math.sin(kick_phase) * math.exp(-beat_t * 15.0) * 0.34

        # Smooth cosine fade-in / fade-out envelope
        env = 1.0
        if k < fade_len:
            env = 0.5 - 0.5 * math.cos(math.pi * (k / max(fade_len, 1)))
        elif k > total_samples - fade_len:
            rem = max(total_samples - k, 0) / max(fade_len, 1)
            env = 0.5 - 0.5 * math.cos(math.pi * rem)

        left = math.tanh((pad_l + sh_l + kick) * env * 1.15) * 29000.0
        right = math.tanh((pad_r + sh_r + kick) * env * 1.15) * 29000.0

        if channels == 2:
            struct.pack_into("<hh", out, i * 4, int(round(left)), int(round(right)))
        else:
            mono = 0.5 * (left + right)
            struct.pack_into("<h", out, i * 2, int(round(mono)))

    return bytes(out)
