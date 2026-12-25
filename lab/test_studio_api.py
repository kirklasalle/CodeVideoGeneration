#!/usr/bin/env python3
"""End-to-end automated functional & security regression suite for CodeVideo Studio v0.6.0."""

from __future__ import annotations

import io
import json
import math
import re
import struct
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from studio_server import create_server  # noqa: E402


def _req(method: str, url: str, data: bytes | None = None, headers: dict | None = None):
    r = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    with urllib.request.urlopen(r, timeout=20) as resp:
        return resp.status, resp.read(), resp.headers


def _expect_http(expected_codes: tuple[int, ...], method: str, url: str, data: bytes | None = None, headers: dict | None = None) -> int:
    try:
        code, _, _ = _req(method, url, data=data, headers=headers)
        raise AssertionError(f"Expected HTTP {expected_codes} for {method} {url}, got {code}")
    except urllib.error.HTTPError as exc:
        assert exc.code in expected_codes, f"Expected HTTP {expected_codes} for {method} {url}, got {exc.code}"
        return exc.code


def _make_sine_wav_bytes(freq_hz: float = 440.0, duration_s: float = 1.2, sample_rate: int = 44100) -> bytes:
    n_frames = int(round(duration_s * sample_rate))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(n_frames):
            s = int(round(math.sin(2.0 * math.pi * freq_hz * (i / sample_rate)) * 12000.0))
            frames.extend(struct.pack("<hh", s, s))
        wf.writeframes(frames)
    return buf.getvalue()


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="cvg_studio_test_") as tmp_root:
        root = Path(tmp_root)
        out_dir = root / "output"
        up_dir = root / "uploads"
        kf_dir = out_dir / "_studio_keyframes"
        outside_file = root / "outside_secret.txt"
        outside_file.write_text("TOP SECRET", encoding="utf-8")

        server = create_server(
            "127.0.0.1",
            0,
            output_dir=out_dir,
            upload_dir=up_dir,
            keyframes_dir=kf_dir,
        )
        port = server.server_address[1]
        base = f"http://127.0.0.1:{port}"
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()

        try:
            # 1. Static UI files, security headers & CSRF token injection
            csrf_token = ""
            for rel, expected_ct in [("/", "text/html"), ("/styles.css", "text/css"), ("/app.js", "javascript")]:
                code, body, hdrs = _req("GET", f"{base}{rel}")
                assert code == 200 and len(body) > 200, f"Static {rel} failed"
                assert expected_ct in (hdrs.get("Content-Type") or "").lower()
                assert hdrs.get("X-Content-Type-Options") == "nosniff"
                assert hdrs.get("X-Frame-Options") == "DENY"
                assert "default-src 'self'" in (hdrs.get("Content-Security-Policy") or "")
                if rel == "/":
                    m = re.search(r'<meta name="cvg-csrf" content="([^"]+)">', body.decode("utf-8"))
                    assert m, "Missing injected CSRF meta tag in index.html"
                    csrf_token = m.group(1)
            json_hdrs = {"Content-Type": "application/json", "X-CSRF-Token": csrf_token}
            print("[PASS] Static UI assets, CSP/security headers & CSRF token injection")

            # 2. Health & VLM probe
            code, raw, _ = _req("GET", f"{base}/api/health")
            health = json.loads(raw)
            assert code == 200 and health["studio_version"] == "0.6.0" and health["rust_ready"]
            assert "ffmpeg" in health and health["ffmpeg"]["available"] is True
            code, raw, _ = _req("GET", f"{base}/api/vlm/probe")
            probe = json.loads(raw)
            assert code == 200 and "ollama" in probe and "llamacpp" in probe
            print(
                f"[PASS] Health & VLM probe (GPU={health['gpu']['name']}, "
                f"FFmpeg={health['ffmpeg']['available']}, NVENC={health['ffmpeg']['h264_nvenc']}, "
                f"Ollama={probe['ollama']['online']})"
            )

            # 3. Sample pack loader
            code, raw, _ = _req("POST", f"{base}/api/artifacts/samples", b"{}", json_hdrs)
            samples = json.loads(raw)["artifacts"]
            assert code == 200 and len(samples) == 4
            print("[PASS] Sample pack loader (4 artifacts)")

            # 4. Raw binary upload (CSV)
            csv_bytes = b"metric,value\nNEG,-12.5\nFPS,70.0\nSYNC_MS,0.0\nACTS,2\n"
            code, raw, _ = _req(
                "POST",
                f"{base}/api/artifacts/upload",
                csv_bytes,
                {
                    "X-Filename": "studio_test_metrics.csv",
                    "Content-Type": "application/octet-stream",
                    "X-CSRF-Token": csrf_token,
                },
            )
            uploaded = json.loads(raw)
            assert code == 200 and uploaded["kind"] == "data" and uploaded["name"] == "studio_test_metrics.csv"
            uploaded_path = Path(uploaded["path"])
            assert uploaded_path.exists()
            assert uploaded_path.resolve().is_relative_to(up_dir.resolve())
            assert not uploaded_path.resolve().is_relative_to(out_dir.resolve())
            print("[PASS] Raw binary upload isolated outside output_dir")

            # 5. Compile Scene IR (negative CSV + 16-bin binary spectrum)
            bin_bytes = bytes(range(256)) * 4
            _, raw_bin, _ = _req(
                "POST",
                f"{base}/api/artifacts/upload",
                bin_bytes,
                {
                    "X-Filename": "uniform.bin",
                    "Content-Type": "application/octet-stream",
                    "X-CSRF-Token": csrf_token,
                },
            )
            bin_uploaded = json.loads(raw_bin)
            compile_payload = json.dumps(
                {
                    "title": "Studio API Test",
                    "width": 320,
                    "height": 180,
                    "fps": 24,
                    "act_duration_s": 1.2,
                    "paths": [uploaded["path"], bin_uploaded["path"]],
                }
            ).encode("utf-8")
            code, raw, _ = _req("POST", f"{base}/api/compile-ir", compile_payload, json_hdrs)
            ir_resp = json.loads(raw)
            assert code == 200 and len(ir_resp["scene_ir"]["acts"]) == 3
            bin_act = ir_resp["scene_ir"]["acts"][2]
            assert bin_act["kind"] == "binary" and len(bin_act["bars"]) == 16
            assert len({b["value"] for b in bin_act["bars"]}) == 1, "Expected uniform 16-bin histogram!"
            print("[PASS] Scene IR compilation (negative CSV + uniform 16-bin binary histogram)")

            # 6. Full async render -> verify AVI -> extract keyframes
            render_payload = json.dumps(
                {
                    "title": "Studio API Test",
                    "width": 320,
                    "height": 180,
                    "fps": 24,
                    "samples": 1,
                    "act_duration_s": 1.2,
                    "output_name": "_studio_api_test.avi",
                    "paths": [uploaded["path"]],
                }
            ).encode("utf-8")
            code, raw, _ = _req("POST", f"{base}/api/render", render_payload, json_hdrs)
            assert code == 202
            job_id = json.loads(raw)["job_id"]

            final_job = None
            for _ in range(80):
                _, raw_s, _ = _req("GET", f"{base}/api/render/status?job_id={job_id}")
                st = json.loads(raw_s)
                if st["status"] in ("completed", "error"):
                    final_job = st
                    break
                time.sleep(0.2)

            assert final_job is not None and final_job["status"] == "completed", f"Render failed: {final_job}"
            assert final_job["verify_passed"] is True
            assert final_job["determinism_ok"] is True
            assert final_job["av_sync_ms"] == 0.0
            assert len(final_job["keyframes"]) == 2
            print(
                f"[PASS] Async render + verify ({final_job['render_fps']} fps, "
                f"A/V sync={final_job['av_sync_ms']:.4f} ms, idx1={final_job['idx1_entries']})"
            )

            # 7. Keyframe PNG serving check
            kf_url = final_job["keyframes"][0]["url"]
            code, png_bytes, hdrs = _req("GET", f"{base}{kf_url}")
            assert code == 200 and "image/png" in (hdrs.get("Content-Type") or "") and png_bytes.startswith(b"\x89PNG")
            print(f"[PASS] Keyframe PNG served via mmap+Pillow raw BGR ({kf_url}, {len(png_bytes)} bytes)")

            # 8. Scene IR download check
            code, ir_dl, _ = _req("GET", f"{base}/api/ir/download")
            assert code == 200 and json.loads(ir_dl)["title"] == "Studio API Test"
            print("[PASS] Scene IR download endpoint")

            # 8b. v0.6.0 WAV upload + passthrough IR + direct --pipe-ffmpeg MP4 render
            wav_bytes = _make_sine_wav_bytes(440.0, 1.2, 44100)
            code, raw_wav, _ = _req(
                "POST",
                f"{base}/api/artifacts/upload",
                wav_bytes,
                {
                    "X-Filename": "tone_440.wav",
                    "Content-Type": "application/octet-stream",
                    "X-CSRF-Token": csrf_token,
                },
            )
            wav_uploaded = json.loads(raw_wav)
            assert code == 200 and wav_uploaded["kind"] == "audio"

            mp4_payload = json.dumps(
                {
                    "title": "Compressed WAV Test",
                    "width": 320,
                    "height": 180,
                    "fps": 24,
                    "samples": 1,
                    "act_duration_s": 1.2,
                    "output_format": "mp4_h264",
                    "audio_mode": "passthrough",
                    "output_name": "studio_compressed.mp4",
                    "paths": [wav_uploaded["path"]],
                }
            ).encode("utf-8")
            code, raw_mp4, _ = _req("POST", f"{base}/api/render", mp4_payload, json_hdrs)
            assert code == 202
            mp4_job_id = json.loads(raw_mp4)["job_id"]
            mp4_job = None
            for _ in range(100):
                _, raw_ms, _ = _req("GET", f"{base}/api/render/status?job_id={mp4_job_id}")
                st = json.loads(raw_ms)
                if st["status"] in ("completed", "error"):
                    mp4_job = st
                    break
                time.sleep(0.2)
            assert mp4_job is not None and mp4_job["status"] == "completed", f"MP4 render failed: {mp4_job}"
            assert mp4_job["verify_passed"] is True and mp4_job["determinism_ok"] is True
            assert mp4_job["file_size_mb"] < 2.0, f"Expected tiny MP4, got {mp4_job['file_size_mb']} MB"
            assert mp4_job["media_url"] == "/media/studio_compressed.mp4"
            assert len(mp4_job["keyframes"]) == 2
            code, mp4_data, mhdrs = _req("GET", f"{base}{mp4_job['media_url']}")
            assert code == 200 and len(mp4_data) > 1000 and "mp4" in (mhdrs.get("Content-Type") or "").lower()
            print(
                f"[PASS] Compressed MP4 pipe + WAV passthrough "
                f"(codec={mp4_job['codec_used']}, {mp4_job['file_size_mb']:.2f} MB, "
                f"A/V sync={mp4_job['av_sync_ms']:.2f} ms)"
            )

            # 9. Security regression suite (SEC-01..SEC-05)
            # 9a. Path traversal on static GET
            _expect_http((403, 404), "GET", f"{base}/../../PRD.md")
            # 9b. Missing / invalid CSRF token
            _expect_http((403,), "POST", f"{base}/api/artifacts/samples", b"{}", {"Content-Type": "application/json"})
            _expect_http((403,), "POST", f"{base}/api/artifacts/samples", b"{}", {"Content-Type": "application/json", "X-CSRF-Token": "wrong"})
            # 9c. Cross-origin POST rejected
            _expect_http((403,), "POST", f"{base}/api/artifacts/samples", b"{}", {**json_hdrs, "Origin": "https://evil.example"})
            # 9d. Spoofed Host header (DNS rebinding) rejected
            _expect_http((403,), "GET", f"{base}/api/health", headers={"Host": "evil.example:8765"})
            # 9e. Wrong Content-Type (zero-preflight text/plain CSRF) rejected
            _expect_http((415,), "POST", f"{base}/api/artifacts/samples", b"{}", {"Content-Type": "text/plain", "X-CSRF-Token": csrf_token})
            # 9f. Oversized JSON Content-Length rejected
            _expect_http(
                (413,),
                "POST",
                f"{base}/api/artifacts/samples",
                b"x",
                {**json_hdrs, "Content-Length": str(3 * 1024 * 1024)},
            )
            # 9g. Upload .bat -> rejected by /api/system/open (SEC-01 RCE chain closed)
            _, raw_bat, _ = _req(
                "POST",
                f"{base}/api/artifacts/upload",
                b"@echo off\necho pwned\n",
                {"X-Filename": "pwn.bat", "Content-Type": "application/octet-stream", "X-CSRF-Token": csrf_token},
            )
            bat_path = json.loads(raw_bat)["path"]
            _expect_http(
                (403,),
                "POST",
                f"{base}/api/system/open",
                json.dumps({"target": "file", "path": bat_path}).encode("utf-8"),
                json_hdrs,
            )
            # Even a .bat placed inside output_dir must be rejected
            sneaky_bat = out_dir / "sneaky.bat"
            sneaky_bat.write_text("echo no", encoding="utf-8")
            _expect_http(
                (403,),
                "POST",
                f"{base}/api/system/open",
                json.dumps({"target": "file", "path": str(sneaky_bat)}).encode("utf-8"),
                json_hdrs,
            )
            # 9h. Arbitrary host file read rejected on all path endpoints (SEC-02)
            for ep in ("/api/artifacts/from-paths", "/api/compile-ir", "/api/render"):
                _expect_http(
                    (403,),
                    "POST",
                    f"{base}{ep}",
                    json.dumps({"paths": [str(outside_file)]}).encode("utf-8"),
                    json_hdrs,
                )
            # 9h-2. Hand-edited Scene IR with outside source_path rejected (SEC-02)
            _expect_http(
                (403,),
                "POST",
                f"{base}/api/render",
                json.dumps(
                    {
                        "scene_ir": {
                            "acts": [{"kind": "audio", "title": "Sneaky", "source_path": str(outside_file)}]
                        }
                    }
                ).encode("utf-8"),
                json_hdrs,
            )
            # 9i. SSRF / file:// rejected on probe & critic (SEC-03)
            for bad_url in ("http://169.254.169.254/latest/meta-data/", "file:///etc/passwd"):
                q = urllib.parse.quote(bad_url, safe="")
                _expect_http((400,), "GET", f"{base}/api/vlm/probe?ollama_url={q}")
                _expect_http(
                    (400,),
                    "POST",
                    f"{base}/api/critic",
                    json.dumps({"keyframe_path": final_job["keyframes"][0]["path"], "backend": "ollama", "url": bad_url}).encode("utf-8"),
                    json_hdrs,
                )
            print("[PASS] Security regression suite (CSRF, Origin, Host, 415, 413, RCE, LFI, SSRF)")

            print("ALL STUDIO API TESTS PASSED")
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    main()
