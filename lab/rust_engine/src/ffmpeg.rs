//! Direct streaming FFmpeg subprocess pipe (NVENC H.264/HEVC, libx264, SVT-AV1).
//! Zero intermediate `.avi` files touch disk when `--pipe-ffmpeg` is enabled.

use std::io::{BufWriter, Read};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, Command, Stdio};
use std::thread::{self, JoinHandle};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum VideoCodec {
    Auto,
    H264Nvenc,
    HevcNvenc,
    Libx264,
    Libsvtav1,
}

impl VideoCodec {
    pub fn from_str(raw: &str) -> Result<Self, String> {
        match raw.trim().to_ascii_lowercase().as_str() {
            "auto" => Ok(Self::Auto),
            "h264_nvenc" => Ok(Self::H264Nvenc),
            "hevc_nvenc" => Ok(Self::HevcNvenc),
            "libx264" | "x264" | "h264" => Ok(Self::Libx264),
            "libsvtav1" | "av1" => Ok(Self::Libsvtav1),
            other => Err(format!(
                "invalid --ffmpeg-codec '{other}' (expected auto, h264_nvenc, hevc_nvenc, libx264, or libsvtav1)"
            )),
        }
    }

    pub fn default_crf(encoder: &str) -> u32 {
        match encoder {
            "h264_nvenc" | "hevc_nvenc" => 20,
            "libsvtav1" => 26,
            _ => 18,
        }
    }
}

pub fn resolve_ffmpeg_bin(custom: Option<&Path>) -> Result<PathBuf, String> {
    if let Some(p) = custom {
        if p.exists() {
            return Ok(p.to_path_buf());
        }
        return Err(format!("custom --ffmpeg-bin not found: {}", p.display()));
    }

    let ok_on_path = Command::new("ffmpeg")
        .arg("-version")
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status()
        .map(|s| s.success())
        .unwrap_or(false);
    if ok_on_path {
        return Ok(PathBuf::from("ffmpeg"));
    }

    #[cfg(windows)]
    {
        let fallback = PathBuf::from(r"G:\Program Files\FFmpeg\bin\ffmpeg.exe");
        if fallback.exists() {
            return Ok(fallback);
        }
    }

    Err(
        "FFmpeg not found on PATH (or G:\\Program Files\\FFmpeg\\bin\\ffmpeg.exe). Install FFmpeg or omit --pipe-ffmpeg."
            .to_string(),
    )
}

pub fn has_encoder(ffmpeg_bin: &Path, encoder: &str) -> bool {
    Command::new(ffmpeg_bin)
        .args(["-hide_banner", "-encoders"])
        .output()
        .ok()
        .filter(|o| o.status.success())
        .map(|o| String::from_utf8_lossy(&o.stdout).contains(encoder))
        .unwrap_or(false)
}

pub fn probe_nvenc(ffmpeg_bin: &Path, encoder: &str, width: usize, height: usize) -> bool {
    let ew = width + (width & 1);
    let eh = height + (height & 1);
    if ew < 160 || eh < 160 {
        return false;
    }
    let size_arg = format!("color=black:s={ew}x{eh}:d=0.04");
    Command::new(ffmpeg_bin)
        .args([
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            &size_arg,
            "-frames:v",
            "1",
            "-c:v",
            encoder,
            "-f",
            "null",
            "-",
        ])
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status()
        .map(|s| s.success())
        .unwrap_or(false)
}

pub struct FfmpegPipeProcess {
    child: Child,
    stdin: Option<BufWriter<ChildStdin>>,
    stderr_handle: Option<JoinHandle<String>>,
    pub codec_used: String,
}

impl FfmpegPipeProcess {
    pub fn spawn(
        ffmpeg_bin: &Path,
        output_path: &Path,
        width: usize,
        height: usize,
        requested_codec: VideoCodec,
        crf_override: Option<u32>,
    ) -> Result<Self, String> {
        if let Some(parent) = output_path.parent() {
            if !parent.as_os_str().is_empty() {
                std::fs::create_dir_all(parent)
                    .map_err(|e| format!("failed creating output dir: {e}"))?;
            }
        }

        let encoder = match requested_codec {
            VideoCodec::Auto => {
                if probe_nvenc(ffmpeg_bin, "h264_nvenc", width, height) {
                    "h264_nvenc"
                } else {
                    "libx264"
                }
            }
            VideoCodec::H264Nvenc => {
                if !probe_nvenc(ffmpeg_bin, "h264_nvenc", width, height) {
                    return Err("h264_nvenc probe failed on this GPU/resolution".to_string());
                }
                "h264_nvenc"
            }
            VideoCodec::HevcNvenc => {
                if !probe_nvenc(ffmpeg_bin, "hevc_nvenc", width, height) {
                    return Err("hevc_nvenc probe failed on this GPU/resolution".to_string());
                }
                "hevc_nvenc"
            }
            VideoCodec::Libx264 => "libx264",
            VideoCodec::Libsvtav1 => {
                if has_encoder(ffmpeg_bin, "libsvtav1") {
                    "libsvtav1"
                } else if has_encoder(ffmpeg_bin, "libaom-av1") {
                    "libaom-av1"
                } else {
                    return Err("Neither libsvtav1 nor libaom-av1 is available in this FFmpeg build".to_string());
                }
            }
        };

        let crf = crf_override.unwrap_or_else(|| VideoCodec::default_crf(encoder));
        let crf_s = crf.to_string();
        let ext = output_path
            .extension()
            .and_then(|e| e.to_str())
            .unwrap_or("")
            .to_ascii_lowercase();
        let is_mp4 = ext == "mp4" || ext == "mov" || ext == "m4v";

        let mut args: Vec<String> = vec![
            "-y".into(),
            "-hide_banner".into(),
            "-nostats".into(),
            "-loglevel".into(),
            "error".into(),
            "-f".into(),
            "avi".into(),
            "-i".into(),
            "pipe:0".into(),
            "-vf".into(),
            "pad=ceil(iw/2)*2:ceil(ih/2)*2".into(),
        ];

        match encoder {
            "h264_nvenc" => {
                args.extend([
                    "-c:v".into(), "h264_nvenc".into(),
                    "-preset".into(), "p4".into(),
                    "-rc".into(), "vbr".into(),
                    "-cq".into(), crf_s,
                    "-b:v".into(), "0".into(),
                    "-pix_fmt".into(), "yuv420p".into(),
                ]);
            }
            "hevc_nvenc" => {
                args.extend([
                    "-c:v".into(), "hevc_nvenc".into(),
                    "-preset".into(), "p4".into(),
                    "-rc".into(), "vbr".into(),
                    "-cq".into(), crf_s,
                    "-b:v".into(), "0".into(),
                    "-pix_fmt".into(), "yuv420p".into(),
                    "-tag:v".into(), "hvc1".into(),
                ]);
            }
            "libsvtav1" => {
                args.extend([
                    "-c:v".into(), "libsvtav1".into(),
                    "-preset".into(), "8".into(),
                    "-crf".into(), crf_s,
                    "-pix_fmt".into(), "yuv420p10le".into(),
                ]);
            }
            "libaom-av1" => {
                args.extend([
                    "-c:v".into(), "libaom-av1".into(),
                    "-cpu-used".into(), "6".into(),
                    "-row-mt".into(), "1".into(),
                    "-crf".into(), crf_s,
                    "-b:v".into(), "0".into(),
                    "-pix_fmt".into(), "yuv420p10le".into(),
                ]);
            }
            _ => {
                args.extend([
                    "-c:v".into(), "libx264".into(),
                    "-preset".into(), "medium".into(),
                    "-crf".into(), crf_s,
                    "-pix_fmt".into(), "yuv420p".into(),
                ]);
            }
        }

        if (encoder == "libsvtav1" || encoder == "libaom-av1") && !is_mp4 {
            args.extend(["-c:a".into(), "libopus".into(), "-b:a".into(), "160k".into()]);
        } else {
            args.extend(["-c:a".into(), "aac".into(), "-b:a".into(), "192k".into()]);
        }

        if is_mp4 {
            args.extend(["-movflags".into(), "+faststart".into()]);
        }
        args.push(output_path.to_string_lossy().into_owned());

        let mut child = Command::new(ffmpeg_bin)
            .args(&args)
            .stdin(Stdio::piped())
            .stdout(Stdio::null())
            .stderr(Stdio::piped())
            .spawn()
            .map_err(|e| format!("failed to spawn ffmpeg ({}): {e}", ffmpeg_bin.display()))?;

        let stdin = child
            .stdin
            .take()
            .map(BufWriter::new)
            .ok_or_else(|| "failed to open ffmpeg stdin".to_string())?;
        let stderr = child.stderr.take();
        let stderr_handle = stderr.map(|mut s| {
            thread::spawn(move || {
                let mut buf = String::new();
                let _ = s.read_to_string(&mut buf);
                buf
            })
        });

        Ok(Self {
            child,
            stdin: Some(stdin),
            stderr_handle,
            codec_used: encoder.to_string(),
        })
    }

    pub fn take_stdin(&mut self) -> Option<BufWriter<ChildStdin>> {
        self.stdin.take()
    }

    pub fn finish(mut self) -> Result<(), String> {
        drop(self.stdin.take());
        let status = self
            .child
            .wait()
            .map_err(|e| format!("failed waiting on ffmpeg: {e}"))?;
        let stderr_text = self
            .stderr_handle
            .take()
            .and_then(|h| h.join().ok())
            .unwrap_or_default();
        if !status.success() {
            return Err(format!(
                "ffmpeg exited with {status}: {}",
                stderr_text.trim()
            ));
        }
        Ok(())
    }
}
