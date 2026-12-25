//! Stereo 48 kHz procedural DSP synthesizer & WAV audio mixer/passthrough engine.

use std::f64::consts::PI;

use crate::wav::WavClip;

const BEAT_HZ: f64 = 2.0;
const CHORD_FREQS: [f64; 4] = [130.8128, 195.9977, 246.9417, 293.6648]; // Cmaj9

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum AudioMode {
    Mix,
    Passthrough,
    Synth,
}

impl AudioMode {
    pub fn from_str(raw: &str) -> Result<Self, String> {
        match raw.trim().to_ascii_lowercase().as_str() {
            "mix" => Ok(Self::Mix),
            "passthrough" => Ok(Self::Passthrough),
            "synth" => Ok(Self::Synth),
            other => Err(format!(
                "invalid audio mode '{other}' (expected mix, passthrough, or synth)"
            )),
        }
    }
}

#[inline]
fn synth_sample(k: usize, total_samples: usize, inv_sr: f64, fade_len: usize) -> (f64, f64) {
    let two_pi = 2.0 * PI;
    let t = k as f64 * inv_sr;

    let mut pad_l = 0.0_f64;
    let mut pad_r = 0.0_f64;
    for (j, &freq) in CHORD_FREQS.iter().enumerate() {
        let pan = (j as f64 / (CHORD_FREQS.len() - 1) as f64) * 2.0 - 1.0;
        let g_l = 0.5 * (1.0 - pan * 0.55);
        let g_r = 0.5 * (1.0 + pan * 0.55);
        let ph = two_pi * freq * t + j as f64 * 0.7;
        let voice = ph.sin() * 0.13 + (2.0 * ph).sin() * 0.022;
        pad_l += voice * g_l;
        pad_r += voice * g_r;
    }

    let shimmer_freq = 587.3295_f64; // D5
    let shimmer_pan = (t * 1.45).sin() * 0.65;
    let s_lfo = (t * BEAT_HZ * PI * 0.5).sin();
    let shimmer_env = 0.022 * (0.45 + 0.55 * s_lfo * s_lfo);
    let shimmer = (two_pi * shimmer_freq * t).sin() * shimmer_env;
    let sh_l = shimmer * (0.5 - 0.5 * shimmer_pan);
    let sh_r = shimmer * (0.5 + 0.5 * shimmer_pan);

    let beat_phase = (t * BEAT_HZ).rem_euclid(1.0);
    let beat_t = beat_phase / BEAT_HZ;
    let kick_phase = two_pi * (52.0 * beat_t + (118.0 / 32.0) * (1.0 - (-beat_t * 32.0).exp()));
    let kick = kick_phase.sin() * (-beat_t * 15.0).exp() * 0.34;

    let env = if k < fade_len {
        0.5 - 0.5 * (PI * (k as f64 / fade_len.max(1) as f64)).cos()
    } else if k > total_samples.saturating_sub(fade_len) {
        let rem = total_samples.saturating_sub(k) as f64 / fade_len.max(1) as f64;
        0.5 - 0.5 * (PI * rem).cos()
    } else {
        1.0
    };

    ((pad_l + sh_l + kick) * env, (pad_r + sh_r + kick) * env)
}

#[inline]
fn push_pcm_frame(out: &mut Vec<u8>, left: f64, right: f64, channels: u16) {
    if channels == 2 {
        out.extend_from_slice(&(left.round() as i16).to_le_bytes());
        out.extend_from_slice(&(right.round() as i16).to_le_bytes());
    } else {
        let mono = 0.5 * (left + right);
        out.extend_from_slice(&(mono.round() as i16).to_le_bytes());
    }
}

pub fn render_audio_chunk(
    num_samples: usize,
    sample_rate: u32,
    start_sample_idx: usize,
    total_samples: usize,
    channels: u16,
) -> Vec<u8> {
    assert!(channels == 1 || channels == 2, "Unsupported channel count");
    let inv_sr = 1.0 / sample_rate as f64;
    let fade_len = (sample_rate as f64 * 0.15) as usize;
    let mut out = Vec::with_capacity(num_samples * (channels as usize) * 2);

    for i in 0..num_samples {
        let (sl, sr) = synth_sample(start_sample_idx + i, total_samples, inv_sr, fade_len);
        let left = (sl * 1.15).tanh() * 29_000.0;
        let right = (sr * 1.15).tanh() * 29_000.0;
        push_pcm_frame(&mut out, left, right, channels);
    }

    out
}

#[allow(clippy::too_many_arguments)]
pub fn render_ir_audio_chunk(
    num_samples: usize,
    sample_rate: u32,
    start_sample_idx: usize,
    total_samples: usize,
    channels: u16,
    act_duration_s: f64,
    num_acts: usize,
    act_wavs: &[Option<WavClip>],
    mode: AudioMode,
) -> Vec<u8> {
    assert!(channels == 1 || channels == 2, "Unsupported channel count");
    let has_any_wav = act_wavs.iter().any(|w| w.is_some());
    if mode == AudioMode::Synth || !has_any_wav || num_acts == 0 || act_duration_s <= 0.0 {
        return render_audio_chunk(num_samples, sample_rate, start_sample_idx, total_samples, channels);
    }

    let inv_sr = 1.0 / sample_rate as f64;
    let fade_len = (sample_rate as f64 * 0.15) as usize;
    let duck_ramp_s = 0.08_f64;
    let adj_fade_s = 0.06_f64;
    let mut out = Vec::with_capacity(num_samples * (channels as usize) * 2);

    for i in 0..num_samples {
        let k = start_sample_idx + i;
        let t = k as f64 * inv_sr;
        let act_idx = ((t / act_duration_s).floor() as usize).min(num_acts - 1);
        let local_t = t - act_idx as f64 * act_duration_s;

        let clip_opt = act_wavs.get(act_idx).and_then(|c| c.as_ref());
        let wav_sample = clip_opt.and_then(|clip| clip.sample_at(local_t, act_duration_s));

        let (left, right) = match mode {
            AudioMode::Synth => {
                let (sl, sr) = synth_sample(k, total_samples, inv_sr, fade_len);
                ((sl * 1.15).tanh() * 29_000.0, (sr * 1.15).tanh() * 29_000.0)
            }
            AudioMode::Passthrough => {
                if clip_opt.is_some() {
                    match wav_sample {
                        Some((wl, wr)) => (
                            wl.clamp(-1.0, 1.0) * 30_000.0,
                            wr.clamp(-1.0, 1.0) * 30_000.0,
                        ),
                        None => (0.0, 0.0),
                    }
                } else {
                    let (mut sl, mut sr) = synth_sample(k, total_samples, inv_sr, fade_len);
                    let prev_is_wav = act_idx > 0
                        && act_wavs.get(act_idx - 1).and_then(|c| c.as_ref()).is_some();
                    let next_is_wav = act_idx + 1 < num_acts
                        && act_wavs.get(act_idx + 1).and_then(|c| c.as_ref()).is_some();
                    let mut edge = 1.0_f64;
                    if prev_is_wav && local_t < adj_fade_s {
                        edge = edge.min(0.5 - 0.5 * (PI * (local_t / adj_fade_s)).cos());
                    }
                    if next_is_wav && local_t > act_duration_s - adj_fade_s {
                        let rem = (act_duration_s - local_t).max(0.0) / adj_fade_s;
                        edge = edge.min(0.5 - 0.5 * (PI * rem).cos());
                    }
                    sl *= edge;
                    sr *= edge;
                    ((sl * 1.15).tanh() * 29_000.0, (sr * 1.15).tanh() * 29_000.0)
                }
            }
            AudioMode::Mix => {
                let (sl, sr) = synth_sample(k, total_samples, inv_sr, fade_len);
                match (clip_opt, wav_sample) {
                    (Some(clip), Some((wl, wr))) => {
                        let active_end = clip.duration_s().min(act_duration_s);
                        let ramp = duck_ramp_s.min(active_end * 0.25);
                        let duck_depth = if ramp <= 1e-6 {
                            1.0
                        } else if local_t < ramp {
                            0.5 - 0.5 * (PI * (local_t / ramp)).cos()
                        } else if local_t > active_end - ramp {
                            let rem = (active_end - local_t).max(0.0) / ramp;
                            0.5 - 0.5 * (PI * rem).cos()
                        } else {
                            1.0
                        };
                        let bed_gain = 1.0 - duck_depth * 0.82; // ducks smoothly down to 0.18
                        let mix_l = sl * bed_gain + wl * 0.92;
                        let mix_r = sr * bed_gain + wr * 0.92;
                        (
                            (mix_l * 1.15).tanh() * 29_000.0,
                            (mix_r * 1.15).tanh() * 29_000.0,
                        )
                    }
                    _ => ((sl * 1.15).tanh() * 29_000.0, (sr * 1.15).tanh() * 29_000.0),
                }
            }
        };

        push_pcm_frame(&mut out, left, right, channels);
    }

    out
}

#[cfg(test)]
mod tests {
    use super::*;

    fn constant_clip(sr: u32, len: usize, l: f32, r: f32) -> WavClip {
        WavClip {
            sample_rate: sr,
            frames: vec![(l, r); len],
        }
    }

    #[test]
    fn passthrough_plays_wav_without_synth_bleed() {
        let sr = 8000u32;
        let wav = constant_clip(sr, sr as usize, 0.5, -0.5);
        let acts = vec![Some(wav)];
        let bytes = render_ir_audio_chunk(sr as usize, sr, 0, sr as usize, 2, 1.0, 1, &acts, AudioMode::Passthrough);
        // Check mid sample (index 4000) equals +/- 15000 (0.5 * 30000)
        let off = 4000 * 4;
        let l = i16::from_le_bytes([bytes[off], bytes[off + 1]]);
        let r = i16::from_le_bytes([bytes[off + 2], bytes[off + 3]]);
        assert_eq!(l, 15_000);
        assert_eq!(r, -15_000);
    }

    #[test]
    fn mix_ducks_synth_and_blends_wav() {
        let sr = 8000u32;
        let wav = constant_clip(sr, sr as usize, 0.5, 0.5);
        let acts = vec![Some(wav)];
        let synth_only = render_ir_audio_chunk(sr as usize, sr, 0, sr as usize, 2, 1.0, 1, &acts, AudioMode::Synth);
        let mixed = render_ir_audio_chunk(sr as usize, sr, 0, sr as usize, 2, 1.0, 1, &acts, AudioMode::Mix);
        let off = 4000 * 4;
        let ls = i16::from_le_bytes([synth_only[off], synth_only[off + 1]]) as i32;
        let lm = i16::from_le_bytes([mixed[off], mixed[off + 1]]) as i32;
        assert!((lm - ls).abs() > 4000, "mix should strongly blend WAV over ducked synth");
    }
}
