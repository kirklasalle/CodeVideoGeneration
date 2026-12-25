//! Spec-compliant streaming binary RIFF/AVI 1.0 muxer (BGR24 video + mono/stereo 16-bit PCM).
//! Supports writing to disk files (strict 4 GiB RIFF limit) or arbitrary `Write` streams
//! (such as `ffmpeg -f avi -i pipe:0` stdin with streaming overflow headers).

use std::fs::{self, File};
use std::io::{self, BufWriter, Write};
use std::path::Path;

use crate::framebuffer::row_stride_bgr24;

#[inline]
fn invalid_input(msg: impl Into<String>) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidInput, msg.into())
}

#[inline]
fn to_u32_checked(val: u64, label: &str) -> io::Result<u32> {
    u32::try_from(val).map_err(|_| {
        invalid_input(format!(
            "AVI 1.0 4 GiB size limit exceeded ({label}={val}); reduce resolution/duration or use --pipe-ffmpeg"
        ))
    })
}

#[inline]
fn push_chunk(dst: &mut Vec<u8>, fourcc: &[u8; 4], payload: &[u8]) -> io::Result<()> {
    let len_u32 = to_u32_checked(payload.len() as u64, "chunk length")?;
    dst.extend_from_slice(fourcc);
    dst.extend_from_slice(&len_u32.to_le_bytes());
    dst.extend_from_slice(payload);
    if payload.len() & 1 == 1 {
        dst.push(0);
    }
    Ok(())
}

#[inline]
fn push_list(dst: &mut Vec<u8>, list_type: &[u8; 4], body: &[u8]) -> io::Result<()> {
    let len_u64 = (body.len() as u64)
        .checked_add(4)
        .ok_or_else(|| invalid_input("LIST size overflow"))?;
    let len_u32 = to_u32_checked(len_u64, "LIST length")?;
    dst.extend_from_slice(b"LIST");
    dst.extend_from_slice(&len_u32.to_le_bytes());
    dst.extend_from_slice(list_type);
    dst.extend_from_slice(body);
    if len_u64 & 1 == 1 {
        dst.push(0);
    }
    Ok(())
}

pub struct AviSpec {
    pub width: u32,
    pub height: u32,
    pub fps_num: u32,
    pub fps_den: u32,
    pub sample_rate: u32,
    pub audio_channels: u16,
}

pub fn expected_frame_size_u64(width: u32, height: u32) -> io::Result<u64> {
    if width == 0 || height == 0 || width > i16::MAX as u32 || height > i16::MAX as u32 {
        return Err(invalid_input(format!(
            "Invalid AVI dimensions: {width}x{height} (must be 1..={})",
            i16::MAX
        )));
    }
    let row_bytes = (width as u64)
        .checked_mul(3)
        .and_then(|v| v.checked_add(3))
        .ok_or_else(|| invalid_input("AVI row stride overflow"))?
        & !3;
    let frame_size = row_bytes
        .checked_mul(height as u64)
        .ok_or_else(|| invalid_input("AVI frame size overflow"))?;
    Ok(frame_size)
}

pub struct AviStreamWriter<W: Write> {
    writer: W,
    expected_frames: usize,
    written_frames: usize,
    expected_frame_size: usize,
    expected_movi_body_len: u64,
    written_movi_body_len: u64,
    emit_idx1: bool,
    idx1: Vec<u8>,
    offset_from_movi: u64,
}

impl AviStreamWriter<BufWriter<File>> {
    pub fn create(
        output_path: &Path,
        spec: &AviSpec,
        total_frames: usize,
        total_audio_bytes: u64,
        max_audio_chunk: u64,
        movi_body_len: u64,
    ) -> io::Result<Self> {
        if let Some(parent) = output_path.parent() {
            if !parent.as_os_str().is_empty() {
                fs::create_dir_all(parent)?;
            }
        }
        let writer = BufWriter::new(File::create(output_path)?);
        Self::from_writer(
            writer,
            spec,
            total_frames,
            total_audio_bytes,
            max_audio_chunk,
            movi_body_len,
            false,
        )
    }
}

impl<W: Write> AviStreamWriter<W> {
    pub fn from_writer(
        mut writer: W,
        spec: &AviSpec,
        total_frames: usize,
        total_audio_bytes: u64,
        max_audio_chunk: u64,
        movi_body_len: u64,
        allow_stream_overflow: bool,
    ) -> io::Result<Self> {
        if total_frames == 0 {
            return Err(invalid_input("AVI must contain at least 1 frame"));
        }
        if spec.fps_num == 0 || spec.fps_den == 0 {
            return Err(invalid_input("AVI fps_num and fps_den must be > 0"));
        }
        if spec.sample_rate == 0 {
            return Err(invalid_input("AVI sample_rate must be > 0"));
        }
        if spec.audio_channels != 1 && spec.audio_channels != 2 {
            return Err(invalid_input(format!(
                "Unsupported channel count: {}",
                spec.audio_channels
            )));
        }

        let frame_size_u64 = expected_frame_size_u64(spec.width, spec.height)?;
        let frame_size = to_u32_checked(frame_size_u64, "frame_size")?;
        let stride_check = row_stride_bgr24(spec.width as usize) as u64 * spec.height as u64;
        debug_assert_eq!(frame_size_u64, stride_check);

        let num_frames = to_u32_checked(total_frames as u64, "total_frames")?;
        let fps = spec.fps_num as f64 / spec.fps_den as f64;
        let us_per_frame =
            (1_000_000.0 * spec.fps_den as f64 / spec.fps_num as f64).round() as u32;

        let bits_per_sample: u16 = 16;
        let block_align = spec.audio_channels * (bits_per_sample / 8);
        let audio_bytes_per_sec = spec
            .sample_rate
            .checked_mul(block_align as u32)
            .ok_or_else(|| invalid_input("audio bytes/sec overflow"))?;
        if total_audio_bytes % block_align as u64 != 0 {
            return Err(invalid_input("audio byte count not aligned to block_align"));
        }
        let total_audio_samples =
            to_u32_checked(total_audio_bytes / block_align as u64, "total_audio_samples")?;
        let max_audio_chunk_u32 = to_u32_checked(max_audio_chunk, "max_audio_chunk")?;
        let max_bytes_per_sec = (frame_size_u64 as f64 * fps + audio_bytes_per_sec as f64)
            .round()
            .min(u32::MAX as f64) as u32;

        // AVIMAINHEADER ('avih', 56 bytes)
        let mut avih = Vec::with_capacity(56);
        for val in [
            us_per_frame,
            max_bytes_per_sec,
            0,
            0x0000_0110, // AVIF_HASINDEX | AVIF_ISINTERLEAVED
            num_frames,
            0,
            2, // streams
            frame_size,
            spec.width,
            spec.height,
            0,
            0,
            0,
            0,
        ] {
            avih.extend_from_slice(&val.to_le_bytes());
        }

        // Video stream header + BITMAPINFOHEADER
        let mut v_strh = Vec::with_capacity(56);
        v_strh.extend_from_slice(b"vids");
        v_strh.extend_from_slice(b"DIB ");
        v_strh.extend_from_slice(&0u32.to_le_bytes());
        v_strh.extend_from_slice(&0u16.to_le_bytes());
        v_strh.extend_from_slice(&0u16.to_le_bytes());
        for val in [
            0u32,
            spec.fps_den,
            spec.fps_num,
            0,
            num_frames,
            frame_size,
            0,
            0,
        ] {
            v_strh.extend_from_slice(&val.to_le_bytes());
        }
        for rc in [0i16, 0, spec.width as i16, spec.height as i16] {
            v_strh.extend_from_slice(&rc.to_le_bytes());
        }

        let mut v_strf = Vec::with_capacity(40);
        v_strf.extend_from_slice(&40u32.to_le_bytes());
        v_strf.extend_from_slice(&(spec.width as i32).to_le_bytes());
        v_strf.extend_from_slice(&(spec.height as i32).to_le_bytes()); // bottom-up
        v_strf.extend_from_slice(&1u16.to_le_bytes());
        v_strf.extend_from_slice(&24u16.to_le_bytes());
        v_strf.extend_from_slice(&0u32.to_le_bytes()); // BI_RGB
        v_strf.extend_from_slice(&frame_size.to_le_bytes());
        v_strf.extend_from_slice(&0i32.to_le_bytes());
        v_strf.extend_from_slice(&0i32.to_le_bytes());
        v_strf.extend_from_slice(&0u32.to_le_bytes());
        v_strf.extend_from_slice(&0u32.to_le_bytes());

        let mut v_strl_body = Vec::with_capacity(128);
        push_chunk(&mut v_strl_body, b"strh", &v_strh)?;
        push_chunk(&mut v_strl_body, b"strf", &v_strf)?;

        // Audio stream header + WAVEFORMATEX
        let mut a_strh = Vec::with_capacity(56);
        a_strh.extend_from_slice(b"auds");
        a_strh.extend_from_slice(&[0u8; 4]);
        a_strh.extend_from_slice(&0u32.to_le_bytes());
        a_strh.extend_from_slice(&0u16.to_le_bytes());
        a_strh.extend_from_slice(&0u16.to_le_bytes());
        for val in [
            0u32,
            1,
            spec.sample_rate,
            0,
            total_audio_samples,
            max_audio_chunk_u32,
            0,
            block_align as u32,
        ] {
            a_strh.extend_from_slice(&val.to_le_bytes());
        }
        for rc in [0i16; 4] {
            a_strh.extend_from_slice(&rc.to_le_bytes());
        }

        let mut a_strf = Vec::with_capacity(18);
        a_strf.extend_from_slice(&1u16.to_le_bytes()); // WAVE_FORMAT_PCM
        a_strf.extend_from_slice(&spec.audio_channels.to_le_bytes());
        a_strf.extend_from_slice(&spec.sample_rate.to_le_bytes());
        a_strf.extend_from_slice(&audio_bytes_per_sec.to_le_bytes());
        a_strf.extend_from_slice(&block_align.to_le_bytes());
        a_strf.extend_from_slice(&bits_per_sample.to_le_bytes());
        a_strf.extend_from_slice(&0u16.to_le_bytes()); // cbSize

        let mut a_strl_body = Vec::with_capacity(128);
        push_chunk(&mut a_strl_body, b"strh", &a_strh)?;
        push_chunk(&mut a_strl_body, b"strf", &a_strf)?;

        let mut hdrl_body = Vec::with_capacity(320);
        push_chunk(&mut hdrl_body, b"avih", &avih)?;
        push_list(&mut hdrl_body, b"strl", &v_strl_body)?;
        push_list(&mut hdrl_body, b"strl", &a_strl_body)?;

        let mut hdrl = Vec::with_capacity(hdrl_body.len() + 16);
        push_list(&mut hdrl, b"hdrl", &hdrl_body)?;

        let idx1_payload_len = (total_frames as u64)
            .checked_mul(32)
            .ok_or_else(|| invalid_input("idx1 size overflow"))?;
        let movi_list_size = movi_body_len
            .checked_add(4)
            .ok_or_else(|| invalid_input("movi LIST size overflow"))?;
        let avi_payload_len = 4u64
            .checked_add(hdrl.len() as u64)
            .and_then(|v| v.checked_add(12))
            .and_then(|v| v.checked_add(movi_body_len))
            .and_then(|v| v.checked_add(8))
            .and_then(|v| v.checked_add(idx1_payload_len))
            .ok_or_else(|| invalid_input("RIFF payload size overflow"))?;

        let (avi_payload_u32, movi_list_u32, emit_idx1) = if allow_stream_overflow {
            let overflows = avi_payload_len > u32::MAX as u64 || movi_list_size > u32::MAX as u64;
            let avi_u32 = u32::try_from(avi_payload_len).unwrap_or(u32::MAX);
            let movi_u32 = u32::try_from(movi_list_size).unwrap_or(u32::MAX);
            (avi_u32, movi_u32, !overflows && idx1_payload_len <= u32::MAX as u64)
        } else {
            let avi_u32 = to_u32_checked(avi_payload_len, "avi_payload_len")?;
            let movi_u32 = to_u32_checked(movi_list_size, "movi_list_size")?;
            let _ = to_u32_checked(idx1_payload_len, "idx1_payload_len")?;
            if avi_payload_len > 0x7FFF_FFFF {
                eprintln!(
                    "Warning: AVI 1.0 payload ({:.2} GiB) exceeds 2 GiB legacy player limit; consider --pipe-ffmpeg.",
                    avi_payload_len as f64 / (1024.0 * 1024.0 * 1024.0)
                );
            }
            (avi_u32, movi_u32, true)
        };

        writer.write_all(b"RIFF")?;
        writer.write_all(&avi_payload_u32.to_le_bytes())?;
        writer.write_all(b"AVI ")?;
        writer.write_all(&hdrl)?;
        writer.write_all(b"LIST")?;
        writer.write_all(&movi_list_u32.to_le_bytes())?;
        writer.write_all(b"movi")?;

        let idx1_cap = if emit_idx1 { idx1_payload_len as usize } else { 0 };
        Ok(Self {
            writer,
            expected_frames: total_frames,
            written_frames: 0,
            expected_frame_size: frame_size as usize,
            expected_movi_body_len: movi_body_len,
            written_movi_body_len: 0,
            emit_idx1,
            idx1: Vec::with_capacity(idx1_cap),
            offset_from_movi: 4,
        })
    }

    pub fn write_frame(&mut self, video_frame: &[u8], audio_chunk: &[u8]) -> io::Result<()> {
        if self.written_frames >= self.expected_frames {
            return Err(invalid_input("attempted to write more AVI frames than declared"));
        }
        if video_frame.len() != self.expected_frame_size {
            return Err(invalid_input(format!(
                "video frame size mismatch: got {}, expected {}",
                video_frame.len(),
                self.expected_frame_size
            )));
        }

        let v_len = to_u32_checked(video_frame.len() as u64, "video chunk")?;
        self.writer.write_all(b"00db")?;
        self.writer.write_all(&v_len.to_le_bytes())?;
        self.writer.write_all(video_frame)?;
        let v_pad = video_frame.len() & 1;
        if v_pad == 1 {
            self.writer.write_all(&[0])?;
        }
        if self.emit_idx1 {
            let v_off = to_u32_checked(self.offset_from_movi, "video idx1 offset")?;
            self.idx1.extend_from_slice(b"00db");
            self.idx1.extend_from_slice(&0x10u32.to_le_bytes());
            self.idx1.extend_from_slice(&v_off.to_le_bytes());
            self.idx1.extend_from_slice(&v_len.to_le_bytes());
        }
        let v_total = 8u64 + video_frame.len() as u64 + v_pad as u64;
        self.offset_from_movi = self
            .offset_from_movi
            .checked_add(v_total)
            .ok_or_else(|| invalid_input("AVI movi offset overflow"))?;
        self.written_movi_body_len += v_total;

        let a_len = to_u32_checked(audio_chunk.len() as u64, "audio chunk")?;
        self.writer.write_all(b"01wb")?;
        self.writer.write_all(&a_len.to_le_bytes())?;
        self.writer.write_all(audio_chunk)?;
        let a_pad = audio_chunk.len() & 1;
        if a_pad == 1 {
            self.writer.write_all(&[0])?;
        }
        if self.emit_idx1 {
            let a_off = to_u32_checked(self.offset_from_movi, "audio idx1 offset")?;
            self.idx1.extend_from_slice(b"01wb");
            self.idx1.extend_from_slice(&0x10u32.to_le_bytes());
            self.idx1.extend_from_slice(&a_off.to_le_bytes());
            self.idx1.extend_from_slice(&a_len.to_le_bytes());
        }
        let a_total = 8u64 + audio_chunk.len() as u64 + a_pad as u64;
        self.offset_from_movi = self
            .offset_from_movi
            .checked_add(a_total)
            .ok_or_else(|| invalid_input("AVI movi offset overflow"))?;
        self.written_movi_body_len += a_total;

        self.written_frames += 1;
        Ok(())
    }

    pub fn finish(mut self) -> io::Result<W> {
        if self.written_frames != self.expected_frames {
            return Err(invalid_input(format!(
                "incomplete AVI write: wrote {} of {} frames",
                self.written_frames, self.expected_frames
            )));
        }
        if self.written_movi_body_len != self.expected_movi_body_len {
            return Err(invalid_input(format!(
                "AVI movi size mismatch: wrote {} of {} bytes",
                self.written_movi_body_len, self.expected_movi_body_len
            )));
        }
        if self.emit_idx1 && self.written_movi_body_len <= u32::MAX as u64 {
            let idx1_len = to_u32_checked(self.idx1.len() as u64, "idx1")?;
            self.writer.write_all(b"idx1")?;
            self.writer.write_all(&idx1_len.to_le_bytes())?;
            self.writer.write_all(&self.idx1)?;
        }
        self.writer.flush()?;
        Ok(self.writer)
    }
}

#[allow(dead_code)]
pub fn write_avi(
    output_path: &Path,
    spec: &AviSpec,
    video_frames: &[Vec<u8>],
    audio_chunks: &[Vec<u8>],
) -> io::Result<()> {
    if video_frames.len() != audio_chunks.len() {
        return Err(invalid_input("video/audio chunk count mismatch"));
    }
    let mut movi_body_len = 0u64;
    let mut total_audio_bytes = 0u64;
    let mut max_audio_chunk = 0u64;
    for (v, a) in video_frames.iter().zip(audio_chunks.iter()) {
        let al = a.len() as u64;
        total_audio_bytes += al;
        max_audio_chunk = max_audio_chunk.max(al);
        movi_body_len = movi_body_len
            .checked_add(8 + v.len() as u64 + (v.len() & 1) as u64)
            .and_then(|x| x.checked_add(8 + al + (a.len() & 1) as u64))
            .ok_or_else(|| invalid_input("AVI movi size overflow"))?;
    }
    let mut stream = AviStreamWriter::create(
        output_path,
        spec,
        video_frames.len(),
        total_audio_bytes,
        max_audio_chunk,
        movi_body_len,
    )?;
    for (v, a) in video_frames.iter().zip(audio_chunks.iter()) {
        stream.write_frame(v, a)?;
    }
    let _ = stream.finish()?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::env;

    #[test]
    fn rejects_over_4gib_avi() {
        let tmp = env::temp_dir().join("cvg_test_overflow.avi");
        let spec = AviSpec {
            width: 1920,
            height: 1080,
            fps_num: 30,
            fps_den: 1,
            sample_rate: 48_000,
            audio_channels: 2,
        };
        let frame_size = expected_frame_size_u64(1920, 1080).unwrap();
        let total_frames = 800usize; // > 4.9 GiB uncompressed
        let audio_per_frame = 1600u64 * 4;
        let movi_len = total_frames as u64 * (8 + frame_size + 8 + audio_per_frame);
        let res = AviStreamWriter::create(
            &tmp,
            &spec,
            total_frames,
            total_frames as u64 * audio_per_frame,
            audio_per_frame,
            movi_len,
        );
        assert!(res.is_err());
        let _ = fs::remove_file(&tmp);
    }

    #[test]
    fn allows_stream_overflow_header_for_pipe() {
        let mut sink = Vec::new();
        let spec = AviSpec {
            width: 1920,
            height: 1080,
            fps_num: 30,
            fps_den: 1,
            sample_rate: 48_000,
            audio_channels: 2,
        };
        let frame_size = expected_frame_size_u64(1920, 1080).unwrap();
        let total_frames = 800usize;
        let audio_per_frame = 1600u64 * 4;
        let movi_len = total_frames as u64 * (8 + frame_size + 8 + audio_per_frame);
        let stream = AviStreamWriter::from_writer(
            &mut sink,
            &spec,
            total_frames,
            total_frames as u64 * audio_per_frame,
            audio_per_frame,
            movi_len,
            true,
        )
        .expect("pipe stream should saturate header instead of failing");
        assert!(!stream.emit_idx1);
        assert_eq!(&sink[4..8], &u32::MAX.to_le_bytes());
    }

    #[test]
    fn writes_valid_tiny_avi() {
        let tmp = env::temp_dir().join("cvg_test_tiny.avi");
        let spec = AviSpec {
            width: 5, // odd width -> stride 16
            height: 2,
            fps_num: 24,
            fps_den: 1,
            sample_rate: 48_000,
            audio_channels: 2,
        };
        let v = vec![0u8; 32];
        let a = vec![0u8; 8000]; // 2000 stereo 16-bit samples
        write_avi(&tmp, &spec, &[v], &[a]).expect("tiny AVI should succeed");
        let bytes = fs::read(&tmp).expect("read tiny AVI");
        assert_eq!(&bytes[0..4], b"RIFF");
        assert_eq!(&bytes[8..12], b"AVI ");
        let riff_size = u32::from_le_bytes([bytes[4], bytes[5], bytes[6], bytes[7]]) as usize;
        assert_eq!(riff_size + 8, bytes.len());
        let _ = fs::remove_file(&tmp);
    }
}
