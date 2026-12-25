"""Spec-compliant binary RIFF/AVI 1.0 muxer (BGR24 video + mono/stereo 16-bit PCM)."""

from __future__ import annotations

import struct
from pathlib import Path
from typing import List

from .framebuffer import row_stride_bgr24


def _chunk(fourcc: bytes, payload: bytes) -> bytes:
    """Wrap payload in a RIFF chunk, appending a 0x00 pad byte if odd length."""
    assert len(fourcc) == 4
    header = fourcc + struct.pack("<I", len(payload))
    if len(payload) & 1:
        return header + payload + b"\x00"
    return header + payload


def _list(list_type: bytes, body: bytes) -> bytes:
    assert len(list_type) == 4
    return _chunk(b"LIST", list_type + body)


def write_avi(
    output_path: Path,
    width: int,
    height: int,
    fps_num: int,
    fps_den: int,
    sample_rate: int,
    video_frames: List[bytes],
    audio_chunks: List[bytes],
    audio_channels: int = 2,
) -> None:
    """
    Write a standards-compliant AVI 1.0 file with interleaved video ('00db'),
    mono/stereo PCM audio ('01wb'), and a full 'idx1' random-access index table.
    """
    if len(video_frames) != len(audio_chunks):
        raise ValueError("video_frames and audio_chunks counts must match")
    if audio_channels not in (1, 2):
        raise ValueError(f"Unsupported audio_channels: {audio_channels}")

    num_frames = len(video_frames)
    stride = row_stride_bgr24(width)
    frame_size = stride * height
    fps = fps_num / fps_den
    us_per_frame = int(round(1_000_000 * fps_den / fps_num))

    bits_per_sample = 16
    block_align = audio_channels * (bits_per_sample // 8)
    audio_bytes_per_sec = sample_rate * block_align
    total_audio_bytes = sum(len(c) for c in audio_chunks)
    total_audio_samples = total_audio_bytes // block_align
    max_bytes_per_sec = int(round(frame_size * fps + audio_bytes_per_sec))

    # AVIMAINHEADER ('avih', 56 bytes)
    avih = struct.pack(
        "<14I",
        us_per_frame,         # dwMicroSecPerFrame
        max_bytes_per_sec,    # dwMaxBytesPerSec
        0,                    # dwPaddingGranularity
        0x00000110,           # dwFlags (AVIF_HASINDEX | AVIF_ISINTERLEAVED)
        num_frames,           # dwTotalFrames
        0,                    # dwInitialFrames
        2,                    # dwStreams (video + audio)
        frame_size,           # dwSuggestedBufferSize
        width,                # dwWidth
        height,               # dwHeight
        0, 0, 0, 0,           # dwReserved[4]
    )

    # Video Stream Header ('strh', 56 bytes) + BITMAPINFOHEADER ('strf', 40 bytes)
    v_strh = struct.pack(
        "<4s4sIHH8I4h",
        b"vids",
        b"DIB ",
        0,
        0,
        0,
        0,
        fps_den,
        fps_num,
        0,
        num_frames,
        frame_size,
        0,
        0,
        0, 0, width, height,
    )
    v_strf = struct.pack(
        "<IiiHHIIiiII",
        40,
        width,
        height,               # > 0 => bottom-up scanlines
        1,
        24,                   # BGR24
        0,                    # BI_RGB
        frame_size,
        0,
        0,
        0,
        0,
    )
    v_strl = _list(b"strl", _chunk(b"strh", v_strh) + _chunk(b"strf", v_strf))

    # Audio Stream Header ('strh', 56 bytes) + WAVEFORMATEX ('strf', 18 bytes)
    a_strh = struct.pack(
        "<4s4sIHH8I4h",
        b"auds",
        b"\x00\x00\x00\x00",
        0,
        0,
        0,
        0,
        1,
        sample_rate,
        0,
        total_audio_samples,  # total sample frames (matches sample_rate)
        max((len(c) for c in audio_chunks), default=0),
        0,
        block_align,
        0, 0, 0, 0,
    )
    a_strf = struct.pack(
        "<HHIIHHH",
        1,                    # WAVE_FORMAT_PCM
        audio_channels,
        sample_rate,
        audio_bytes_per_sec,
        block_align,
        bits_per_sample,
        0,
    )
    a_strl = _list(b"strl", _chunk(b"strh", a_strh) + _chunk(b"strf", a_strf))

    hdrl = _list(b"hdrl", _chunk(b"avih", avih) + v_strl + a_strl)

    # Precompute movi & idx1 sizes to stream directly to disk
    movi_body_len = 0
    for v_data, a_data in zip(video_frames, audio_chunks):
        movi_body_len += 8 + len(v_data) + (len(v_data) & 1)
        movi_body_len += 8 + len(a_data) + (len(a_data) & 1)
    idx1_payload_len = len(video_frames) * 2 * 16
    avi_payload_len = 4 + len(hdrl) + (12 + movi_body_len) + (8 + idx1_payload_len)
    if avi_payload_len > 0xFFFF_FFFF:
        raise ValueError(
            "AVI 1.0 4 GiB size limit exceeded; reduce resolution/duration or use compressed export."
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    idx1_entries: List[bytes] = []
    offset_from_movi = 4
    with output_path.open("wb") as f:
        f.write(b"RIFF" + struct.pack("<I", avi_payload_len) + b"AVI ")
        f.write(hdrl)
        f.write(b"LIST" + struct.pack("<I", movi_body_len + 4) + b"movi")

        for v_data, a_data in zip(video_frames, audio_chunks):
            f.write(b"00db" + struct.pack("<I", len(v_data)))
            f.write(v_data)
            if len(v_data) & 1:
                f.write(b"\x00")
            idx1_entries.append(struct.pack("<4sIII", b"00db", 0x10, offset_from_movi, len(v_data)))
            offset_from_movi += 8 + len(v_data) + (len(v_data) & 1)

            f.write(b"01wb" + struct.pack("<I", len(a_data)))
            f.write(a_data)
            if len(a_data) & 1:
                f.write(b"\x00")
            idx1_entries.append(struct.pack("<4sIII", b"01wb", 0x10, offset_from_movi, len(a_data)))
            offset_from_movi += 8 + len(a_data) + (len(a_data) & 1)

        f.write(b"idx1" + struct.pack("<I", idx1_payload_len))
        for entry in idx1_entries:
            f.write(entry)
