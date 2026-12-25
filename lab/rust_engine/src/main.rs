//! Zero-dependency native Rust HD pure-code video & stereo audio generator.
//! Supports:
//!   1. Standalone orbital physics demo (default mode)
//!   2. Universal Artifact-to-Video Compiler backend (--scene-ir <scene_ir.json>)
//!   3. Direct streaming FFmpeg compression pipe (--pipe-ffmpeg or .mp4/.mkv output)
//!   4. Native WAV audio passthrough & sidechain-ducked mixing (--audio-mode)

mod audio;
mod avi;
mod color;
mod ffmpeg;
mod font;
mod framebuffer;
mod ir_scene;
mod json_ir;
mod math;
mod postprocess;
mod scene;
mod sdf;
mod wav;

use std::collections::HashMap;
use std::env;
use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::thread;
use std::time::Instant;

use audio::{render_audio_chunk, render_ir_audio_chunk, AudioMode};
use avi::{expected_frame_size_u64, AviSpec, AviStreamWriter};
use ffmpeg::{resolve_ffmpeg_bin, FfmpegPipeProcess, VideoCodec};
use ir_scene::render_ir_frame;
use json_ir::SceneIr;
use scene::render_frame;
use wav::WavClip;

struct Config {
    width: usize,
    height: usize,
    fps: u32,
    duration: f64,
    sample_rate: u32,
    channels: u16,
    samples: usize,
    output: PathBuf,
    scene_ir: Option<PathBuf>,
    check_determinism: bool,
    pipe_ffmpeg: bool,
    ffmpeg_codec: VideoCodec,
    ffmpeg_bin: Option<PathBuf>,
    crf: Option<u32>,
    audio_mode_override: Option<AudioMode>,
}

fn next_arg<'a>(args: &'a [String], i: &mut usize, flag: &str) -> Result<&'a str, String> {
    *i += 1;
    args.get(*i)
        .map(|s| s.as_str())
        .ok_or_else(|| format!("missing value for {flag}"))
}

fn parse_args() -> Result<Config, String> {
    let mut cfg = Config {
        width: 640,
        height: 360,
        fps: 30,
        duration: 4.0,
        sample_rate: 48_000,
        channels: 2,
        samples: 4,
        output: PathBuf::from("lab/output/pure_code_demo.avi"),
        scene_ir: None,
        check_determinism: false,
        pipe_ffmpeg: false,
        ffmpeg_codec: VideoCodec::Auto,
        ffmpeg_bin: None,
        crf: None,
        audio_mode_override: None,
    };

    let args: Vec<String> = env::args().collect();
    let mut i = 1;
    while i < args.len() {
        let flag = args[i].as_str();
        match flag {
            "--width" => {
                let v = next_arg(&args, &mut i, flag)?;
                cfg.width = v.parse().map_err(|_| format!("invalid --width: {v}"))?;
            }
            "--height" => {
                let v = next_arg(&args, &mut i, flag)?;
                cfg.height = v.parse().map_err(|_| format!("invalid --height: {v}"))?;
            }
            "--fps" => {
                let v = next_arg(&args, &mut i, flag)?;
                cfg.fps = v.parse().map_err(|_| format!("invalid --fps: {v}"))?;
            }
            "--duration" => {
                let v = next_arg(&args, &mut i, flag)?;
                cfg.duration = v.parse().map_err(|_| format!("invalid --duration: {v}"))?;
            }
            "--sample-rate" => {
                let v = next_arg(&args, &mut i, flag)?;
                cfg.sample_rate = v
                    .parse()
                    .map_err(|_| format!("invalid --sample-rate: {v}"))?;
            }
            "--channels" => {
                let v = next_arg(&args, &mut i, flag)?;
                cfg.channels = v.parse().map_err(|_| format!("invalid --channels: {v}"))?;
            }
            "--samples" => {
                let v = next_arg(&args, &mut i, flag)?;
                cfg.samples = v.parse().map_err(|_| format!("invalid --samples: {v}"))?;
            }
            "--output" => {
                let v = next_arg(&args, &mut i, flag)?;
                cfg.output = PathBuf::from(v);
            }
            "--scene-ir" => {
                let v = next_arg(&args, &mut i, flag)?;
                cfg.scene_ir = Some(PathBuf::from(v));
            }
            "--check-determinism" => {
                cfg.check_determinism = true;
            }
            "--pipe-ffmpeg" => {
                cfg.pipe_ffmpeg = true;
            }
            "--ffmpeg-codec" => {
                let v = next_arg(&args, &mut i, flag)?;
                cfg.ffmpeg_codec = VideoCodec::from_str(v)?;
            }
            "--ffmpeg-bin" => {
                let v = next_arg(&args, &mut i, flag)?;
                cfg.ffmpeg_bin = Some(PathBuf::from(v));
            }
            "--crf" => {
                let v = next_arg(&args, &mut i, flag)?;
                let parsed: u32 = v.parse().map_err(|_| format!("invalid --crf: {v}"))?;
                if parsed > 63 {
                    return Err("--crf must be in 0..=63".to_string());
                }
                cfg.crf = Some(parsed);
            }
            "--audio-mode" => {
                let v = next_arg(&args, &mut i, flag)?;
                cfg.audio_mode_override = Some(AudioMode::from_str(v)?);
            }
            other => return Err(format!("Unknown argument: {other}")),
        }
        i += 1;
    }

    if cfg.width == 0 || cfg.width > i16::MAX as usize {
        return Err(format!("--width must be in 1..={}", i16::MAX));
    }
    if cfg.height == 0 || cfg.height > i16::MAX as usize {
        return Err(format!("--height must be in 1..={}", i16::MAX));
    }
    if cfg.fps == 0 || cfg.fps > 240 {
        return Err("--fps must be in 1..=240".to_string());
    }
    if cfg.sample_rate == 0 || cfg.sample_rate > 192_000 {
        return Err("--sample-rate must be in 1..=192000".to_string());
    }
    if cfg.channels != 1 && cfg.channels != 2 {
        return Err("--channels must be 1 or 2".to_string());
    }
    if cfg.samples == 0 || cfg.samples > 64 {
        return Err("--samples must be in 1..=64".to_string());
    }
    if !cfg.duration.is_finite() || cfg.duration <= 0.0 {
        return Err("--duration must be a finite positive number".to_string());
    }

    if let Some(ext) = cfg.output.extension().and_then(|e| e.to_str()) {
        let lower = ext.to_ascii_lowercase();
        if lower == "mp4" || lower == "mkv" || lower == "mov" || lower == "webm" {
            cfg.pipe_ffmpeg = true;
        }
    }

    Ok(cfg)
}

#[allow(clippy::too_many_arguments)]
fn render_and_stream<W: Write>(
    avi_writer: &mut AviStreamWriter<W>,
    cfg: &Config,
    ir_ref: Option<&SceneIr>,
    act_wavs: &[Option<WavClip>],
    audio_mode: AudioMode,
    total_frames: usize,
    total_samples: usize,
    num_threads: usize,
    audio_sample_counts: &[usize],
    probe_indices: &[usize],
    probe_frames: &mut HashMap<usize, Vec<u8>>,
) -> Result<(), String> {
    let batch_size = (num_threads * 2).min(total_frames).max(1);
    let mut audio_cursor: usize = 0;
    let mut batch_start = 0usize;

    while batch_start < total_frames {
        let batch_len = batch_size.min(total_frames - batch_start);
        let mut batch_frames: Vec<Vec<u8>> = vec![Vec::new(); batch_len];
        let chunk_size = batch_len.div_ceil(num_threads).max(1);

        thread::scope(|scope| {
            for (worker_idx, slice) in batch_frames.chunks_mut(chunk_size).enumerate() {
                let start_idx = batch_start + worker_idx * chunk_size;
                let (w, h, fps_f, blur_s) = (cfg.width, cfg.height, cfg.fps as f32, cfg.samples);
                scope.spawn(move || {
                    for (offset, dst) in slice.iter_mut().enumerate() {
                        let fidx = start_idx + offset;
                        *dst = match ir_ref {
                            Some(ir) => {
                                render_ir_frame(ir, fidx, total_frames, w, h, fps_f, blur_s)
                            }
                            None => render_frame(fidx, total_frames, w, h, fps_f, blur_s),
                        };
                    }
                });
            }
        });

        for (offset, v_frame) in batch_frames.into_iter().enumerate() {
            let fidx = batch_start + offset;
            let chunk_samples = audio_sample_counts[fidx];
            let a_chunk = match ir_ref {
                Some(ir) => render_ir_audio_chunk(
                    chunk_samples,
                    cfg.sample_rate,
                    audio_cursor,
                    total_samples,
                    cfg.channels,
                    ir.act_duration_s,
                    ir.acts.len(),
                    act_wavs,
                    audio_mode,
                ),
                None => render_audio_chunk(
                    chunk_samples,
                    cfg.sample_rate,
                    audio_cursor,
                    total_samples,
                    cfg.channels,
                ),
            };
            audio_cursor += chunk_samples;

            avi_writer
                .write_frame(&v_frame, &a_chunk)
                .map_err(|e| format!("Failed writing frame {fidx}: {e}"))?;

            if cfg.check_determinism
                && probe_indices.contains(&fidx)
                && !probe_frames.contains_key(&fidx)
            {
                probe_frames.insert(fidx, v_frame);
            }
        }

        batch_start += batch_len;
    }

    Ok(())
}

fn main() {
    let cfg = match parse_args() {
        Ok(c) => c,
        Err(e) => {
            eprintln!("Argument error: {e}");
            std::process::exit(2);
        }
    };

    let ir_opt: Option<SceneIr> = match cfg.scene_ir.as_ref() {
        Some(p) => {
            let text = fs::read_to_string(p).unwrap_or_else(|e| {
                eprintln!("Failed to read Scene IR {}: {e}", p.display());
                std::process::exit(1);
            });
            let ir = SceneIr::from_json_str(&text).unwrap_or_else(|e| {
                eprintln!("Invalid Scene IR {}: {e}", p.display());
                std::process::exit(1);
            });
            Some(ir)
        }
        None => None,
    };

    let audio_mode = match (cfg.audio_mode_override, &ir_opt) {
        (Some(m), _) => m,
        (None, Some(ir)) => AudioMode::from_str(&ir.audio_mode).unwrap_or(AudioMode::Mix),
        (None, None) => AudioMode::Synth,
    };

    let mut act_wavs: Vec<Option<WavClip>> = Vec::new();
    let mut loaded_wav_count = 0usize;
    if let Some(ir) = &ir_opt {
        act_wavs.reserve(ir.acts.len());
        for (idx, act) in ir.acts.iter().enumerate() {
            if audio_mode != AudioMode::Synth && act.kind == "audio" {
                if let Some(src) = &act.source_path {
                    match WavClip::load_from_path(Path::new(src), ir.act_duration_s + 0.5) {
                        Ok(clip) => {
                            loaded_wav_count += 1;
                            act_wavs.push(Some(clip));
                        }
                        Err(e) => {
                            eprintln!(
                                "Warning: Act {} WAV audio skipped ({e}); falling back to synth.",
                                idx + 1
                            );
                            act_wavs.push(None);
                        }
                    }
                    continue;
                }
            }
            act_wavs.push(None);
        }
    }

    let effective_duration = match &ir_opt {
        Some(ir) => ir.acts.len() as f64 * ir.act_duration_s,
        None => cfg.duration,
    };
    if !effective_duration.is_finite() || effective_duration <= 0.0 {
        eprintln!("Invalid effective duration: {effective_duration}");
        std::process::exit(2);
    }

    let fps_num = cfg.fps;
    let fps_den = 1u32;
    let total_frames_f = (effective_duration * fps_num as f64 / fps_den as f64).round();
    if !total_frames_f.is_finite() || total_frames_f < 1.0 || total_frames_f > 10_000_000.0 {
        eprintln!("Invalid total frame count computed from duration/fps: {total_frames_f}");
        std::process::exit(2);
    }
    let total_frames = total_frames_f as usize;
    let total_samples =
        (total_frames as f64 * cfg.sample_rate as f64 * fps_den as f64 / fps_num as f64).round()
            as usize;
    let num_threads = thread::available_parallelism()
        .map(|n| n.get())
        .unwrap_or(1)
        .min(total_frames.max(1));

    let frame_size_u64 =
        expected_frame_size_u64(cfg.width as u32, cfg.height as u32).unwrap_or_else(|e| {
            eprintln!("Dimension error: {e}");
            std::process::exit(2);
        });
    let frame_chunk_total = 8u64 + frame_size_u64 + (frame_size_u64 & 1);
    let block_align = (cfg.channels as u64) * 2;
    let mut audio_sample_counts = Vec::with_capacity(total_frames);
    let mut emitted_samples: usize = 0;
    let mut total_audio_bytes = 0u64;
    let mut max_audio_chunk = 0u64;
    let mut movi_body_len = 0u64;
    for i in 0..total_frames {
        let target_samples =
            ((i + 1) as f64 * cfg.sample_rate as f64 * fps_den as f64 / fps_num as f64).round()
                as usize;
        let chunk_samples = target_samples - emitted_samples;
        emitted_samples += chunk_samples;
        let a_bytes = chunk_samples as u64 * block_align;
        audio_sample_counts.push(chunk_samples);
        total_audio_bytes += a_bytes;
        max_audio_chunk = max_audio_chunk.max(a_bytes);
        movi_body_len = match movi_body_len
            .checked_add(frame_chunk_total)
            .and_then(|v| v.checked_add(8 + a_bytes + (a_bytes & 1)))
        {
            Some(v) => v,
            None => {
                eprintln!("AVI movi size overflow");
                std::process::exit(1);
            }
        };
    }

    let spec = AviSpec {
        width: cfg.width as u32,
        height: cfg.height as u32,
        fps_num,
        fps_den,
        sample_rate: cfg.sample_rate,
        audio_channels: cfg.channels,
    };

    let probe_indices: Vec<usize> = if cfg.check_determinism {
        let p: Vec<usize> = [73usize, 11, 73]
            .into_iter()
            .filter(|&idx| idx < total_frames)
            .collect();
        if p.is_empty() { vec![0, 0] } else { p }
    } else {
        Vec::new()
    };
    let mut probe_frames: HashMap<usize, Vec<u8>> = HashMap::new();

    let base_mode_label = match &ir_opt {
        Some(ir) => format!("Rust IR ({} acts, {} wav)", ir.acts.len(), loaded_wav_count),
        None => "Rust".to_string(),
    };

    let t0 = Instant::now();
    let mode_label = if cfg.pipe_ffmpeg {
        let ffmpeg_bin = resolve_ffmpeg_bin(cfg.ffmpeg_bin.as_deref()).unwrap_or_else(|e| {
            eprintln!("{e}");
            std::process::exit(1);
        });
        let mut ff_proc = FfmpegPipeProcess::spawn(
            &ffmpeg_bin,
            &cfg.output,
            cfg.width,
            cfg.height,
            cfg.ffmpeg_codec,
            cfg.crf,
        )
        .unwrap_or_else(|e| {
            eprintln!("Failed to start FFmpeg pipe: {e}");
            std::process::exit(1);
        });
        let label = format!("{base_mode_label} -> FFmpeg {}", ff_proc.codec_used);
        println!(
            "Rendering [{}] {}x{} @ {} fps, {:.2}s ({} frames, {}x blur, {}ch {} Hz, {} threads, audio={:?})...",
            label, cfg.width, cfg.height, cfg.fps, effective_duration, total_frames, cfg.samples, cfg.channels, cfg.sample_rate, num_threads, audio_mode
        );
        let stdin = ff_proc.take_stdin().expect("missing ffmpeg stdin");
        let mut avi_writer = AviStreamWriter::from_writer(
            stdin,
            &spec,
            total_frames,
            total_audio_bytes,
            max_audio_chunk,
            movi_body_len,
            true,
        )
        .unwrap_or_else(|e| {
            eprintln!("Failed to initialize AVI pipe header: {e}");
            std::process::exit(1);
        });

        let render_res = render_and_stream(
            &mut avi_writer,
            &cfg,
            ir_opt.as_ref(),
            &act_wavs,
            audio_mode,
            total_frames,
            total_samples,
            num_threads,
            &audio_sample_counts,
            &probe_indices,
            &mut probe_frames,
        );
        let finish_res = avi_writer
            .finish()
            .map(|_| ())
            .map_err(|e| format!("AVI pipe flush failed: {e}"));
        let ff_res = ff_proc.finish();
        if let Err(ff_err) = ff_res {
            if let Err(r_err) = render_res.and(finish_res) {
                eprintln!("{r_err}\n{ff_err}");
            } else {
                eprintln!("{ff_err}");
            }
            std::process::exit(1);
        }
        if let Err(e) = render_res.and(finish_res) {
            eprintln!("{e}");
            std::process::exit(1);
        }
        label
    } else {
        let mut avi_writer = AviStreamWriter::create(
            &cfg.output,
            &spec,
            total_frames,
            total_audio_bytes,
            max_audio_chunk,
            movi_body_len,
        )
        .unwrap_or_else(|e| {
            eprintln!("Failed to initialize AVI writer: {e}");
            std::process::exit(1);
        });
        println!(
            "Rendering [{}] {}x{} @ {} fps, {:.2}s ({} frames, {}x blur, {}ch {} Hz, {} threads, streaming, audio={:?})...",
            base_mode_label, cfg.width, cfg.height, cfg.fps, effective_duration, total_frames, cfg.samples, cfg.channels, cfg.sample_rate, num_threads, audio_mode
        );
        if let Err(e) = render_and_stream(
            &mut avi_writer,
            &cfg,
            ir_opt.as_ref(),
            &act_wavs,
            audio_mode,
            total_frames,
            total_samples,
            num_threads,
            &audio_sample_counts,
            &probe_indices,
            &mut probe_frames,
        ) {
            eprintln!("{e}");
            std::process::exit(1);
        }
        let _ = avi_writer.finish().unwrap_or_else(|e| {
            eprintln!("Failed finalizing AVI: {e}");
            std::process::exit(1);
        });
        base_mode_label
    };

    let elapsed = t0.elapsed().as_secs_f64();
    let file_mb = fs::metadata(&cfg.output)
        .map(|m| m.len() as f64 / (1024.0 * 1024.0))
        .unwrap_or(0.0);
    println!(
        "Done in {:.2}s ({:.1} fps) -> {} ({:.2} MB)",
        elapsed,
        total_frames as f64 / elapsed.max(1e-6),
        cfg.output.display(),
        file_mb
    );

    if cfg.check_determinism {
        for &idx in &probe_indices {
            let re = match &ir_opt {
                Some(ir) => render_ir_frame(
                    ir,
                    idx,
                    total_frames,
                    cfg.width,
                    cfg.height,
                    cfg.fps as f32,
                    cfg.samples,
                ),
                None => render_frame(
                    idx,
                    total_frames,
                    cfg.width,
                    cfg.height,
                    cfg.fps as f32,
                    cfg.samples,
                ),
            };
            let stored = probe_frames
                .get(&idx)
                .expect("probe frame missing from determinism cache");
            assert_eq!(re, *stored, "Determinism check FAILED on frame {idx}!");
        }
        println!(
            "Determinism [{}]: frames {:?} re-rendered out of order -> BIT-EXACT MATCH",
            mode_label, probe_indices
        );
    }
}
