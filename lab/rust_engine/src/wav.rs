//! Zero-crate RIFF/WAVE decoder & linear-interpolating stereo resampler.
//! Supports PCM 8/16/24/32-bit LE, IEEE float 32/64-bit LE, and WAVE_FORMAT_EXTENSIBLE.

use std::f64::consts::PI;
use std::fs::File;
use std::io::{self, Read, Seek, SeekFrom};
use std::path::Path;

#[derive(Debug, Clone)]
pub struct WavClip {
    pub sample_rate: u32,
    pub frames: Vec<(f32, f32)>,
}

fn read_u16_le(buf: &[u8], off: usize) -> Option<u16> {
    let b = buf.get(off..off + 2)?;
    Some(u16::from_le_bytes([b[0], b[1]]))
}

fn read_u32_le(buf: &[u8], off: usize) -> Option<u32> {
    let b = buf.get(off..off + 4)?;
    Some(u32::from_le_bytes([b[0], b[1], b[2], b[3]]))
}

fn decode_sample(bytes: &[u8], format_tag: u16, bits_per_sample: u16) -> Result<f32, String> {
    match (format_tag, bits_per_sample) {
        (1, 8) => Ok((bytes[0] as f32 - 128.0) / 128.0),
        (1, 16) => Ok(i16::from_le_bytes([bytes[0], bytes[1]]) as f32 / 32_768.0),
        (1, 24) => {
            let sign = if (bytes[2] & 0x80) != 0 { 0xFF } else { 0x00 };
            let v = i32::from_le_bytes([bytes[0], bytes[1], bytes[2], sign]);
            Ok(v as f32 / 8_388_608.0)
        }
        (1, 32) => {
            let v = i32::from_le_bytes([bytes[0], bytes[1], bytes[2], bytes[3]]);
            Ok(v as f32 / 2_147_483_648.0)
        }
        (3, 32) => {
            let v = f32::from_le_bytes([bytes[0], bytes[1], bytes[2], bytes[3]]);
            Ok(if v.is_finite() { v.clamp(-1.0, 1.0) } else { 0.0 })
        }
        (3, 64) => {
            let v = f64::from_le_bytes([
                bytes[0], bytes[1], bytes[2], bytes[3], bytes[4], bytes[5], bytes[6], bytes[7],
            ]);
            Ok(if v.is_finite() {
                v.clamp(-1.0, 1.0) as f32
            } else {
                0.0
            })
        }
        _ => Err(format!(
            "Unsupported WAV format (tag={format_tag}, bits={bits_per_sample})"
        )),
    }
}

struct WavFormat {
    format_tag: u16,
    channels: u16,
    sample_rate: u32,
    block_align: u16,
    bits_per_sample: u16,
}

impl WavClip {
    pub fn duration_s(&self) -> f64 {
        if self.sample_rate == 0 {
            0.0
        } else {
            self.frames.len() as f64 / self.sample_rate as f64
        }
    }

    pub fn load_from_path(path: &Path, max_seconds: f64) -> Result<Self, String> {
        let mut f = File::open(path)
            .map_err(|e| format!("Failed to open WAV {}: {e}", path.display()))?;
        Self::load_from_reader(&mut f, max_seconds)
            .map_err(|e| format!("Invalid WAV {}: {e}", path.display()))
    }

    pub fn load_from_reader<R: Read + Seek>(
        reader: &mut R,
        max_seconds: f64,
    ) -> Result<Self, String> {
        let mut header = [0u8; 12];
        reader
            .read_exact(&mut header)
            .map_err(|e| format!("short RIFF header: {e}"))?;
        if &header[0..4] != b"RIFF" || &header[8..12] != b"WAVE" {
            return Err("not a RIFF/WAVE file".to_string());
        }
        let file_len = reader
            .seek(SeekFrom::End(0))
            .map_err(|e| format!("seek end failed: {e}"))?;
        reader
            .seek(SeekFrom::Start(12))
            .map_err(|e| format!("seek start failed: {e}"))?;

        let mut fmt: Option<WavFormat> = None;
        let mut data_span: Option<(u64, u64)> = None;
        let mut pos: u64 = 12;

        while pos + 8 <= file_len {
            let mut ch_hdr = [0u8; 8];
            if reader.read_exact(&mut ch_hdr).is_err() {
                break;
            }
            let fourcc = &ch_hdr[0..4];
            let chunk_size = u32::from_le_bytes([ch_hdr[4], ch_hdr[5], ch_hdr[6], ch_hdr[7]]) as u64;
            let payload_start = pos + 8;
            let payload_end = payload_start.saturating_add(chunk_size).min(file_len);
            let actual_size = payload_end.saturating_sub(payload_start);

            if fourcc == b"fmt " {
                if actual_size < 16 {
                    return Err("truncated fmt chunk".to_string());
                }
                let to_read = actual_size.min(64) as usize;
                let mut buf = vec![0u8; to_read];
                reader
                    .read_exact(&mut buf)
                    .map_err(|e| format!("failed reading fmt chunk: {e}"))?;
                let raw_tag = read_u16_le(&buf, 0).ok_or("missing wFormatTag")?;
                let channels = read_u16_le(&buf, 2).ok_or("missing nChannels")?;
                let sample_rate = read_u32_le(&buf, 4).ok_or("missing nSamplesPerSec")?;
                let block_align = read_u16_le(&buf, 12).ok_or("missing nBlockAlign")?;
                let bits_per_sample = read_u16_le(&buf, 14).ok_or("missing wBitsPerSample")?;
                let format_tag = if raw_tag == 0xFFFE {
                    // WAVE_FORMAT_EXTENSIBLE: SubFormat GUID starts at offset 24
                    read_u16_le(&buf, 24).ok_or("truncated WAVE_FORMAT_EXTENSIBLE")?
                } else {
                    raw_tag
                };
                if channels == 0 || sample_rate == 0 {
                    return Err("WAV channels and sample_rate must be > 0".to_string());
                }
                let bytes_per_sample = (bits_per_sample as usize) / 8;
                if bytes_per_sample == 0 {
                    return Err("WAV bits_per_sample must be >= 8".to_string());
                }
                if (block_align as usize) < bytes_per_sample * channels as usize {
                    return Err("WAV block_align smaller than channel sample frame".to_string());
                }
                fmt = Some(WavFormat {
                    format_tag,
                    channels,
                    sample_rate,
                    block_align,
                    bits_per_sample,
                });
            } else if fourcc == b"data" {
                data_span = Some((payload_start, actual_size));
            }

            let next_pos = payload_start
                .saturating_add(chunk_size)
                .saturating_add(chunk_size & 1);
            if next_pos <= pos || next_pos > file_len {
                break;
            }
            reader
                .seek(SeekFrom::Start(next_pos))
                .map_err(|e| format!("seek next chunk failed: {e}"))?;
            pos = next_pos;

            if fmt.is_some() && data_span.is_some() {
                break;
            }
        }

        let fmt = fmt.ok_or("missing fmt chunk")?;
        let (data_start, data_len) = data_span.ok_or("missing data chunk")?;

        let bytes_per_sample = (fmt.bits_per_sample / 8) as usize;
        // Validate encoding upfront
        let dummy = [0u8; 8];
        let _ = decode_sample(&dummy[..bytes_per_sample.min(8)], fmt.format_tag, fmt.bits_per_sample)?;

        let frame_stride = fmt.block_align as usize;
        let total_frames = (data_len / frame_stride as u64) as usize;
        let max_frames = if max_seconds.is_finite() && max_seconds > 0.0 {
            ((max_seconds * fmt.sample_rate as f64).ceil() as usize).min(total_frames)
        } else {
            total_frames
        };

        reader
            .seek(SeekFrom::Start(data_start))
            .map_err(|e| format!("seek data failed: {e}"))?;

        let mut frames = Vec::with_capacity(max_frames);
        let mut frame_buf = vec![0u8; frame_stride];
        for _ in 0..max_frames {
            match reader.read_exact(&mut frame_buf) {
                Ok(()) => {}
                Err(e) if e.kind() == io::ErrorKind::UnexpectedEof => break,
                Err(e) => return Err(format!("read PCM data failed: {e}")),
            }
            let l = decode_sample(&frame_buf[0..bytes_per_sample], fmt.format_tag, fmt.bits_per_sample)?;
            let r = if fmt.channels >= 2 {
                decode_sample(
                    &frame_buf[bytes_per_sample..bytes_per_sample * 2],
                    fmt.format_tag,
                    fmt.bits_per_sample,
                )?
            } else {
                l
            };
            frames.push((l, r));
        }

        Ok(Self {
            sample_rate: fmt.sample_rate,
            frames,
        })
    }

    /// Linearly interpolated sample at `t_sec`, bounded by `act_duration_s`
    /// with smooth 40 ms cosine fade-in / fade-out to avoid clicks.
    pub fn sample_at(&self, t_sec: f64, act_duration_s: f64) -> Option<(f64, f64)> {
        if t_sec < 0.0 || self.frames.is_empty() || self.sample_rate == 0 {
            return None;
        }
        let clip_dur = self.duration_s();
        let effective_end = clip_dur.min(act_duration_s);
        if t_sec >= effective_end {
            return None;
        }

        let pos = t_sec * self.sample_rate as f64;
        let idx0 = pos.floor() as usize;
        if idx0 >= self.frames.len() {
            return None;
        }
        let frac = pos - idx0 as f64;
        let (l0, r0) = self.frames[idx0];
        let (l1, r1) = if idx0 + 1 < self.frames.len() {
            self.frames[idx0 + 1]
        } else {
            (l0, r0)
        };
        let mut l = l0 as f64 + (l1 as f64 - l0 as f64) * frac;
        let mut r = r0 as f64 + (r1 as f64 - r0 as f64) * frac;

        let fade_s = 0.04_f64.min(effective_end * 0.25);
        if fade_s > 1e-6 {
            let env = if t_sec < fade_s {
                0.5 - 0.5 * (PI * (t_sec / fade_s)).cos()
            } else if t_sec > effective_end - fade_s {
                let rem = (effective_end - t_sec).max(0.0) / fade_s;
                0.5 - 0.5 * (PI * rem).cos()
            } else {
                1.0
            };
            l *= env;
            r *= env;
        }

        Some((l, r))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Cursor;

    fn build_wav(tag: u16, channels: u16, sr: u32, bits: u16, data: &[u8]) -> Vec<u8> {
        let block_align = channels * (bits / 8);
        let byte_rate = sr * block_align as u32;
        let mut out = Vec::new();
        let riff_len = 4 + (8 + 16) + (8 + data.len() + (data.len() & 1));
        out.extend_from_slice(b"RIFF");
        out.extend_from_slice(&(riff_len as u32).to_le_bytes());
        out.extend_from_slice(b"WAVE");
        out.extend_from_slice(b"fmt ");
        out.extend_from_slice(&16u32.to_le_bytes());
        out.extend_from_slice(&tag.to_le_bytes());
        out.extend_from_slice(&channels.to_le_bytes());
        out.extend_from_slice(&sr.to_le_bytes());
        out.extend_from_slice(&byte_rate.to_le_bytes());
        out.extend_from_slice(&block_align.to_le_bytes());
        out.extend_from_slice(&bits.to_le_bytes());
        out.extend_from_slice(b"data");
        out.extend_from_slice(&(data.len() as u32).to_le_bytes());
        out.extend_from_slice(data);
        if data.len() & 1 == 1 {
            out.push(0);
        }
        out
    }

    #[test]
    fn decodes_pcm8_16_24_and_f32() {
        let w8 = build_wav(1, 1, 8000, 8, &[128, 255, 0]);
        let c8 = WavClip::load_from_reader(&mut Cursor::new(w8), 5.0).unwrap();
        assert_eq!(c8.frames.len(), 3);
        assert!(c8.frames[0].0.abs() < 1e-4);
        assert!(c8.frames[1].0 > 0.98);
        assert!(c8.frames[2].0 < -0.99);

        let mut d16 = Vec::new();
        for s in [0i16, 16384, -16384] {
            d16.extend_from_slice(&s.to_le_bytes());
        }
        let w16 = build_wav(1, 1, 16000, 16, &d16);
        let c16 = WavClip::load_from_reader(&mut Cursor::new(w16), 5.0).unwrap();
        assert!((c16.frames[1].0 - 0.5).abs() < 1e-3);
        assert!((c16.frames[2].0 + 0.5).abs() < 1e-3);

        let d24 = [0x00u8, 0x00, 0x40, 0x00, 0x00, 0xC0]; // +0.5, -0.5
        let w24 = build_wav(1, 1, 16000, 24, &d24);
        let c24 = WavClip::load_from_reader(&mut Cursor::new(w24), 5.0).unwrap();
        assert!((c24.frames[0].0 - 0.5).abs() < 1e-3);
        assert!((c24.frames[1].0 + 0.5).abs() < 1e-3);

        let mut df32 = Vec::new();
        for (l, r) in [(0.25f32, -0.75f32), (0.75f32, -0.25f32)] {
            df32.extend_from_slice(&l.to_le_bytes());
            df32.extend_from_slice(&r.to_le_bytes());
        }
        let wf32 = build_wav(3, 2, 48000, 32, &df32);
        let cf32 = WavClip::load_from_reader(&mut Cursor::new(wf32), 5.0).unwrap();
        assert!((cf32.frames[0].0 - 0.25).abs() < 1e-5);
        assert!((cf32.frames[0].1 + 0.75).abs() < 1e-5);
    }

    #[test]
    fn sample_at_interpolates_and_fades_boundaries() {
        let frames = vec![(0.0, 0.0); 1000]
            .into_iter()
            .enumerate()
            .map(|(i, _)| {
                let v = if i % 2 == 0 { 0.8 } else { 0.8 };
                (v, -v)
            })
            .collect();
        let clip = WavClip {
            sample_rate: 1000,
            frames,
        };
        assert_eq!(clip.sample_at(0.0, 1.0), Some((0.0, 0.0)));
        let mid = clip.sample_at(0.5, 1.0).unwrap();
        assert!((mid.0 - 0.8).abs() < 1e-4);
        assert!((mid.1 + 0.8).abs() < 1e-4);
        let tail = clip.sample_at(0.9999, 1.0).unwrap();
        assert!(tail.0.abs() < 0.01);
        assert_eq!(clip.sample_at(1.0, 1.0), None);
    }
}
