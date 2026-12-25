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
        proj_dir = root / "projects"
        up_dir = root / "uploads"
        kf_dir = out_dir / "_studio_keyframes"
        outside_file = root / "outside_secret.txt"
        outside_file.write_text("TOP SECRET", encoding="utf-8")

        server = create_server(
            "127.0.0.1",
            0,
            output_dir=out_dir,
            projects_dir=proj_dir,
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
            assert code == 200 and health["studio_version"] == "0.9.0" and health["rust_ready"]
            assert "projects_count" in health and health["projects_count"] == 0
            assert health["default_compute_backend"] == "local"
            assert health["pil_available"] is True
            assert len(health["profiles"]) == 3
            assert "local_voice" in health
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

            # 10. v0.7.0 Story Catalog & Default Local 2.5D Option
            code, raw, _ = _req("GET", f"{base}/api/story/catalog")
            cat = json.loads(raw)
            assert code == 200
            assert cat["default_compute_backend"] == "local"
            assert cat["default_animation_style"] == "parallax_25d"
            assert cat["default_image_style"] == "don_bluth_cel"
            assert len(cat["profiles"]) == 3
            assert len(cat["image_styles_2d"]) == 6
            assert len(cat["animation_styles_2d"]) == 4
            assert cat["demo_story"]["protagonist_name"] == "Aria"
            print("[PASS] Story catalog (3 profiles, 6 image styles, 4 anim styles, Local 2.5D default)")

            # 11. Profile 2 (2D Animation) End-to-End Local 2.5D Render w/ Protagonist PNG + Score WAV + Voice
            from PIL import Image, ImageDraw
            prot_buf = io.BytesIO()
            prot_img = Image.new("RGBA", (240, 280), (0, 0, 0, 0))
            pd = ImageDraw.Draw(prot_img)
            pd.ellipse([30, 20, 210, 200], fill=(180, 145, 110, 255), outline=(245, 210, 140, 255), width=6)
            pd.rectangle([60, 170, 180, 265], fill=(155, 35, 35, 255))
            prot_img.save(prot_buf, format="PNG")
            _, raw_prot, _ = _req(
                "POST",
                f"{base}/api/artifacts/upload",
                prot_buf.getvalue(),
                {
                    "X-Filename": "aria_hero.png",
                    "Content-Type": "application/octet-stream",
                    "X-CSRF-Token": csrf_token,
                },
            )
            prot_up = json.loads(raw_prot)

            score_bytes = _make_sine_wav_bytes(freq_hz=261.63, duration_s=1.5, sample_rate=48000)
            _, raw_score, _ = _req(
                "POST",
                f"{base}/api/artifacts/upload",
                score_bytes,
                {
                    "X-Filename": "score_theme.wav",
                    "Content-Type": "application/octet-stream",
                    "X-CSRF-Token": csrf_token,
                },
            )
            score_up = json.loads(raw_score)

            story_payload = {
                "profile": "animation_2d",
                "title": "Lantern Valley 2.5D Test",
                "width": 320,
                "height": 180,
                "fps": 24,
                "subtitles": True,
                "output_format": "mp4_h264",
                "output_name": "lantern_valley_test.mp4",
                "image_style": "don_bluth_cel",
                "animation_style": "parallax_25d",
                "protagonist": {
                    "name": "Aria",
                    "species_type": "anthropomorphic",
                    "voice_preset": "bright_adventurer",
                    "image_path": prot_up["path"],
                },
                "score_audio_path": score_up["path"],
                "story_text": "EXT. LANTERN VALLEY BRIDGE - GOLDEN HOUR\nSunlight pierces the cedar canopy above a misty stone bridge.",
                "dialogue_text": 'ARIA: "Keep the lantern steady — dusk opens the path!"',
            }
            code, raw, _ = _req(
                "POST",
                f"{base}/api/story/compile",
                json.dumps(story_payload).encode("utf-8"),
                json_hdrs,
            )
            s_comp = json.loads(raw)
            assert code == 200
            sir = s_comp["story_ir"]
            assert sir["compute_backend"] == "local"
            assert sir["effective_animation_style"] == "parallax_25d"
            assert len(sir["shots"]) >= 2
            assert sir["shots"][-1]["lipsync_route"] == "joint_audio_video"

            # Profile 3 human routing check
            human_payload = dict(story_payload, profile="video_production", protagonist={"name": "Alex", "species_type": "human", "voice_preset": "bright_adventurer"})
            _, raw_h, _ = _req("POST", f"{base}/api/story/compile", json.dumps(human_payload).encode("utf-8"), json_hdrs)
            h_ir = json.loads(raw_h)["story_ir"]
            assert h_ir["shots"][-1]["lipsync_route"] == "human_driver"
            assert h_ir["effective_backend"] == "local"

            # Render Profile 2 voiced Local 2.5D MP4 end-to-end
            code, raw, _ = _req(
                "POST",
                f"{base}/api/story/render",
                json.dumps(story_payload).encode("utf-8"),
                json_hdrs,
            )
            assert code == 202
            s_job_id = json.loads(raw)["job_id"]
            s_final = None
            for _ in range(180):
                _, raw_st, _ = _req("GET", f"{base}/api/render/status?job_id={s_job_id}")
                st = json.loads(raw_st)
                if st["status"] in ("completed", "error"):
                    s_final = st
                    break
                time.sleep(0.25)
            assert s_final is not None and s_final["status"] == "completed", f"Story render failed: {s_final}"
            assert s_final["media_url"] == "/media/lantern_valley_test.mp4"
            assert s_final["av_sync_ms"] < 150.0
            assert len(s_final["keyframes"]) >= 2
            mcode, mbytes, _ = _req("GET", f"{base}{s_final['media_url']}")
            assert mcode == 200 and len(mbytes) > 10000
            kcode, kbytes, _ = _req("GET", f"{base}{s_final['keyframes'][0]['url']}")
            assert kcode == 200 and kbytes[:8] == b"\x89PNG\r\n\x1a\n"
            dcode, dbytes, _ = _req("GET", f"{base}/api/story/ir/download")
            assert dcode == 200 and json.loads(dbytes)["schema"] == "cvg.story_ir/v1"
            print(
                f"[PASS] Profile 2 Local 2.5D voiced MP4 ({s_final['file_size_mb']} MB, "
                f"sync={s_final['av_sync_ms']} ms, voices={s_final.get('voice_engines')}, "
                f"kfs={len(s_final['keyframes'])})"
            )

            # 12. Security regression tests for Story endpoints (CSRF + LFI)
            for ep in ("/api/story/compile", "/api/story/render", "/api/story/read-script"):
                _expect_http((403,), "POST", f"{base}{ep}", json.dumps({"title": "No CSRF"}).encode("utf-8"), {"Content-Type": "application/json"})
            _expect_http(
                (403,),
                "POST",
                f"{base}/api/story/compile",
                json.dumps({"protagonist": {"image_path": str(outside_file)}}).encode("utf-8"),
                json_hdrs,
            )
            _expect_http(
                (403,),
                "POST",
                f"{base}/api/story/render",
                json.dumps({"score_audio_path": str(outside_file)}).encode("utf-8"),
                json_hdrs,
            )
            _expect_http(
                (403,),
                "POST",
                f"{base}/api/story/read-script",
                json.dumps({"path": str(outside_file)}).encode("utf-8"),
                json_hdrs,
            )
            print("[PASS] Story endpoints security regression (CSRF, LFI)")

            # 13. v0.7.1 Cross-drive EXDEV/WinError 17 atomic move & TraceLogger verification
            import errno as _errno
            from unittest.mock import patch as _patch
            from engine.cinema_assembler import _atomic_move_file
            from engine.tracing import redact_value

            red = redact_value({"api_key": "sk-123", "csrf_token": "abc", "nested": {"authorization": "Bearer xyz"}, "safe": 42})
            assert red["api_key"] == "[REDACTED]" and red["csrf_token"] == "[REDACTED]"
            assert red["nested"]["authorization"] == "[REDACTED]" and red["safe"] == 42

            fake_src = root / "src_cross.bin"
            fake_dst = root / "dst_cross.bin"
            fake_src.write_bytes(b"cross-drive-payload-ok")
            orig_replace = __import__("os").replace
            calls = {"count": 0}

            def _sim_exdev(s, d):
                calls["count"] += 1
                if calls["count"] == 1:
                    raise OSError(_errno.EXDEV, "Invalid cross-device link")
                return orig_replace(s, d)

            with _patch("engine.cinema_assembler.os.replace", side_effect=_sim_exdev):
                mode = _atomic_move_file(fake_src, fake_dst)
            assert mode == "copy_replace" and fake_dst.read_bytes() == b"cross-drive-payload-ok" and not fake_src.exists()

            # Trace API checks on the real completed Story job
            code, raw, _ = _req("GET", f"{base}/api/logs/recent?limit=150&job_id={s_job_id}")
            tr_data = json.loads(raw)
            ev_names = {e["event"] for e in tr_data["events"]}
            assert code == 200 and len(tr_data["events"]) >= 5
            assert "story.encode_frames.end" in ev_names and "story.atomic_move.end" in ev_names
            assert any(e.get("duration_ms") is not None for e in tr_data["events"])

            code, dl_bytes, _ = _req("GET", f"{base}/api/logs/download?job_id={s_job_id}")
            assert code == 200 and b"story.atomic_move.end" in dl_bytes

            # Path traversal rejected on logs endpoints
            _expect_http((400, 403, 404), "GET", f"{base}/api/logs/download?job_id=../../outside_secret")
            _expect_http((400, 403, 404), "GET", f"{base}/api/logs/recent?job_id=../../outside_secret")
            # 14. v0.8.0 Project Management lifecycle, asset promotion, render history & security
            import zipfile as _zipfile

            code, raw, _ = _req(
                "POST",
                f"{base}/api/projects",
                json.dumps({"name": "Lantern Valley Ep 1", "template": "animated_adventure_2d", "tags": ["hero", "2d"]}).encode("utf-8"),
                json_hdrs,
            )
            assert code == 201
            prj = json.loads(raw)["project"]
            pid = prj["id"]
            assert prj["profile"] == "animation_2d" and prj["status"] == "draft" and prj["revision"] == 1

            # List & search & filter
            code, raw, _ = _req("GET", f"{base}/api/projects?q=lantern&profile=animation_2d")
            listed = json.loads(raw)
            assert code == 200 and len(listed["projects"]) == 1 and listed["projects"][0]["id"] == pid

            # Save project with uploaded temp portrait + score -> verify durable promotion into projects_dir/<id>/assets/
            save_body = {
                "story_state": {
                    **story_payload,
                    "protagonist": {
                        "name": "Aria",
                        "species_type": "human",
                        "voice_preset": "bright_adventurer",
                        "image_path": prot_up["path"],
                    },
                    "score_audio_path": score_up["path"],
                },
                "pinned": True,
                "notes": "Keep the valley bridge golden and atmospheric.",
            }
            code, raw, _ = _req("POST", f"{base}/api/projects/{pid}/save", json.dumps(save_body).encode("utf-8"), json_hdrs)
            saved_p = json.loads(raw)["project"]
            assert code == 200 and saved_p["revision"] == 2 and saved_p["pinned"] is True
            promoted_img = Path(saved_p["story_state"]["protagonist"]["image_path"])
            assert promoted_img.resolve().is_relative_to((proj_dir / pid / "assets").resolve())
            assert promoted_img.exists()
            img_asset_url = saved_p["asset_urls"]["protagonist_image"]
            acode, abytes, _ = _req("GET", f"{base}{img_asset_url}")
            assert acode == 200 and abytes[:8] == b"\x89PNG\r\n\x1a\n"

            # Render linked to project_id -> auto-records render history & marks rendered
            linked_story = dict(story_payload, project_id=pid, output_name="proj_linked.mp4")
            code, raw, _ = _req("POST", f"{base}/api/story/render", json.dumps(linked_story).encode("utf-8"), json_hdrs)
            assert code == 202
            p_job_id = json.loads(raw)["job_id"]
            p_final = None
            for _ in range(180):
                _, raw_st, _ = _req("GET", f"{base}/api/render/status?job_id={p_job_id}")
                st = json.loads(raw_st)
                if st["status"] in ("completed", "error"):
                    p_final = st
                    break
                time.sleep(0.25)
            assert p_final is not None and p_final["status"] == "completed"
            _, raw_gp, _ = _req("GET", f"{base}/api/projects/{pid}")
            loaded_p = json.loads(raw_gp)["project"]
            assert loaded_p["status"] == "rendered"
            assert len(loaded_p["render_history"]) == 1
            assert loaded_p["render_history"][0]["job_id"] == p_job_id

            # Duplicate & Export ZIP
            code, raw, _ = _req("POST", f"{base}/api/projects/{pid}/duplicate", json.dumps({"name": "Lantern Valley Ep 1 Copy"}).encode("utf-8"), json_hdrs)
            assert code == 201
            dup_p = json.loads(raw)["project"]
            dup_id = dup_p["id"]
            assert dup_id != pid and Path(dup_p["story_state"]["protagonist"]["image_path"]).resolve().is_relative_to((proj_dir / dup_id / "assets").resolve())

            code, zbytes, zhdrs = _req("GET", f"{base}/api/projects/{pid}/export")
            assert code == 200 and "application/zip" in (zhdrs.get("Content-Type") or "")
            with _zipfile.ZipFile(io.BytesIO(zbytes), "r") as zf:
                names = zf.namelist()
                assert "project.json" in names and any(n.startswith("assets/") for n in names)

            # Delete duplicate -> 404 on subsequent GET
            code, _, _ = _req("POST", f"{base}/api/projects/{dup_id}/delete", b"{}", json_hdrs)
            assert code == 200
            _expect_http((404,), "GET", f"{base}/api/projects/{dup_id}")

            # Security checks: CSRF, outside-root path, ID/asset traversal
            for ep in ("/api/projects", f"/api/projects/{pid}/save", f"/api/projects/{pid}/duplicate", f"/api/projects/{pid}/delete"):
                _expect_http((403,), "POST", f"{base}{ep}", b"{}", {"Content-Type": "application/json"})
            _expect_http(
                (403,),
                "POST",
                f"{base}/api/projects/{pid}/save",
                json.dumps({"story_state": {"protagonist": {"image_path": str(outside_file)}}}).encode("utf-8"),
                json_hdrs,
            )
            _expect_http((400, 403, 404), "GET", f"{base}/api/projects/{pid}/asset/..%2F..%2Foutside_secret.txt")
            _expect_http((400, 403, 404), "GET", f"{base}/api/projects/..%2Fbad")
            print("[PASS] Project Management lifecycle (create, save/promote, render history, duplicate, ZIP export, delete & security)")

            # 15. v0.8.5 Colab Pro Notebook + Unified Provider Plugins + Mock GPU Worker E2E
            import base64 as _b64
            import subprocess as _sub
            from http.server import BaseHTTPRequestHandler as _BH, ThreadingHTTPServer as _THS
            from engine.ffmpeg_pipe import find_media_tool as _fmt

            nb_path = SCRIPT_DIR / "colab" / "cvg_gpu_worker.ipynb"
            nb = json.loads(nb_path.read_text(encoding="utf-8"))
            assert nb.get("nbformat") == 4 and len(nb.get("cells") or []) >= 4

            # Generate a tiny valid 0.5s MP4 & PNG in memory for mock GPU worker
            ff_bin = _fmt("ffmpeg")
            assert ff_bin is not None
            mock_mp4_path = root / "mock_shot.mp4"
            _sub.run(
                [
                    str(ff_bin), "-y", "-loglevel", "error",
                    "-f", "lavfi", "-i", "color=c=#1e3a5f:s=320x180:d=0.6:r=24",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(mock_mp4_path),
                ],
                check=True,
            )
            mock_mp4_b64 = _b64.b64encode(mock_mp4_path.read_bytes()).decode("ascii")
            mock_png_b64 = _b64.b64encode(prot_buf.getvalue()).decode("ascii")
            mock_wav_b64 = _b64.b64encode(_make_sine_wav_bytes(freq_hz=330.0, duration_s=0.6, sample_rate=48000)).decode("ascii")
            MOCK_TOKEN = "cvg_test_secret_token_9876"

            class _MockWorkerHandler(_BH):
                def log_message(self, fmt, *args):
                    return
                def _auth_ok(self):
                    return (self.headers.get("Authorization") or "") == f"Bearer {MOCK_TOKEN}"
                def _send(self, code, obj):
                    raw_b = json.dumps(obj).encode("utf-8")
                    self.send_response(code)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(raw_b)))
                    self.end_headers()
                    self.wfile.write(raw_b)
                def do_GET(self):
                    if not self._auth_ok():
                        self._send(401, {"detail": "unauthorized"})
                        return
                    if self.path == "/v1/health":
                        self._send(200, {"ok": True, "gpu_name": "NVIDIA L4 Mock", "vram_total_gb": 24.0, "vram_free_gb": 22.5, "capabilities": ["tts", "image", "video", "lipsync"]})
                        return
                    self._send(404, {})
                def do_POST(self):
                    if not self._auth_ok():
                        self._send(401, {"detail": "unauthorized"})
                        return
                    ln = int(self.headers.get("Content-Length") or "0")
                    if ln:
                        self.rfile.read(ln)
                    if self.path == "/v1/tts":
                        self._send(200, {"wav_b64": mock_wav_b64, "duration_s": 0.6, "engine": "mock_chatterbox"})
                        return
                    if self.path == "/v1/image":
                        self._send(200, {"image_b64": mock_png_b64, "engine": "mock_flux"})
                        return
                    if self.path == "/v1/video":
                        self._send(200, {"video_b64": mock_mp4_b64, "engine": "mock_ltx", "has_audio": False})
                        return
                    if self.path == "/v1/lipsync":
                        self._send(200, {"video_b64": mock_mp4_b64, "engine": "mock_latentsync"})
                        return
                    self._send(404, {})

            mock_srv = _THS(("127.0.0.1", 0), _MockWorkerHandler)
            mock_port = mock_srv.server_address[1]
            threading.Thread(target=mock_srv.serve_forever, daemon=True).start()
            try:
                # Save remote provider config & verify secret masking
                code, raw, _ = _req(
                    "POST",
                    f"{base}/api/providers/config",
                    json.dumps({"backend": "remote", "worker_url": f"http://127.0.0.1:{mock_port}", "token": MOCK_TOKEN}).encode("utf-8"),
                    json_hdrs,
                )
                assert code == 200
                code, raw_ps, _ = _req("GET", f"{base}/api/providers/status")
                assert code == 200 and MOCK_TOKEN not in raw_ps.decode("utf-8")
                ps_obj = json.loads(raw_ps)
                assert ps_obj["providers"]["remote"]["configured"] is True
                assert ps_obj["providers"]["remote"]["token_hint"] == "****9876"

                # Test live health check
                code, raw_pt, _ = _req("POST", f"{base}/api/providers/test", json.dumps({"backend": "remote"}).encode("utf-8"), json_hdrs)
                pt = json.loads(raw_pt)
                assert code == 200 and pt["online"] is True and pt["gpu_name"] == "NVIDIA L4 Mock"

                # E2E remote render via mock GPU worker
                rem_story = dict(story_payload, compute_backend="remote", output_name="remote_mock.mp4")
                code, raw_rr, _ = _req("POST", f"{base}/api/story/render", json.dumps(rem_story).encode("utf-8"), json_hdrs)
                assert code == 202
                r_job_id = json.loads(raw_rr)["job_id"]
                r_final = None
                for _ in range(180):
                    _, raw_st, _ = _req("GET", f"{base}/api/render/status?job_id={r_job_id}")
                    st = json.loads(raw_st)
                    if st["status"] in ("completed", "error"):
                        r_final = st
                        break
                    time.sleep(0.25)
                assert r_final is not None and r_final["status"] == "completed", f"Remote render failed: {r_final}"
                assert "mock_ltx" in str(r_final.get("codec_used") or "")
                assert "mock_chatterbox" in (r_final.get("voice_engines") or [])

                # Trace events include provider spans
                _, raw_tr, _ = _req("GET", f"{base}/api/logs/recent?limit=150&job_id={r_job_id}")
                ev_names = {e["event"] for e in json.loads(raw_tr)["events"]}
                assert "provider.shot_keyframe.end" in ev_names and "provider.shot_video.end" in ev_names

                # Security: CSRF + SSRF rejection on provider endpoints
                for ep in ("/api/providers/config", "/api/providers/test"):
                    _expect_http((403,), "POST", f"{base}{ep}", b'{"backend":"remote"}', {"Content-Type": "application/json"})
                for bad_u in ("http://169.254.169.254/latest/", "file:///etc/passwd", "http://example.com/worker"):
                    _expect_http(
                        (400,),
                        "POST",
                        f"{base}/api/providers/config",
                        json.dumps({"backend": "colab", "worker_url": bad_u, "token": "tok"}).encode("utf-8"),
                        json_hdrs,
                    )
                print("[PASS] Phase 3 providers (Colab notebook, masked secrets, Mock L4 worker E2E, trace spans, CSRF & SSRF)")
            finally:
                mock_srv.shutdown()
                mock_srv.server_close()

            # 16. v0.9.0 Smart Folder Classifier, Batch Ingest & Manual Role Reassignment
            sample_folder = root / "smart_demo_folder"
            (sample_folder / "scripts").mkdir(parents=True)
            (sample_folder / "art").mkdir(parents=True)
            (sample_folder / "audio").mkdir(parents=True)
            scr_f = sample_folder / "scripts" / "valley_script.md"
            scr_f.write_text("# Autumn Crossing\n\nEXT. VALLEY BRIDGE - SUNSET\nARIA: \"Light the beacons before dusk!\"\n", encoding="utf-8")
            hero_f = sample_folder / "art" / "protagonist_aria.png"
            hero_f.write_bytes(prot_buf.getvalue())
            bg_f = sample_folder / "art" / "scene_bridge_bg.png"
            bg_f.write_bytes(prot_buf.getvalue())
            score_f = sample_folder / "audio" / "theme_score.wav"
            score_f.write_bytes(score_bytes)

            # Allowlist sample_folder by testing ingest-batch via uploads + direct classifier
            from engine.folder_classifier import classify_files, infer_project_config
            cl = classify_files([(scr_f, "scripts/valley_script.md"), (hero_f, "art/protagonist_aria.png"), (bg_f, "art/scene_bridge_bg.png"), (score_f, "audio/theme_score.wav")])
            inf = infer_project_config("smart_demo_folder", cl)
            assert inf["profile"] == "animation_2d"
            assert inf["name"] == "Autumn Crossing"
            assert inf["bucket_counts"]["scripts"] == 1
            assert inf["bucket_counts"]["characters"] == 1
            assert inf["bucket_counts"]["scenes"] == 1
            assert inf["bucket_counts"]["audio"] == 1
            assert "ARIA" in inf["dialogue_text"]

            # Test HTTP ingest-batch using uploaded temp copies
            up_scr_raw = _req("POST", f"{base}/api/artifacts/upload", scr_f.read_bytes(), {"X-Filename": "valley_script.md", "Content-Type": "application/octet-stream", "X-CSRF-Token": csrf_token})[1]
            up_scr = json.loads(up_scr_raw)
            code, raw_ib, _ = _req(
                "POST",
                f"{base}/api/projects/{pid}/ingest-batch",
                json.dumps({
                    "folder_name": "Autumn Crossing",
                    "files": [
                        {"path": up_scr["path"], "rel_path": "scripts/valley_script.md"},
                        {"path": prot_up["path"], "rel_path": "art/protagonist_aria.png"},
                        {"path": score_up["path"], "rel_path": "audio/theme_score.wav"},
                    ],
                }).encode("utf-8"),
                json_hdrs,
            )
            ib = json.loads(raw_ib)
            assert code == 200 and ib["summary"]["total_files"] == 3
            assert len(ib["project"]["assets_manifest"]) == 3

            # Manual role assignment
            stored_score = next(x["stored_name"] for x in ib["project"]["assets_manifest"] if x["ext"] == ".wav")
            code, raw_ar, _ = _req(
                "POST",
                f"{base}/api/projects/{pid}/assign-asset",
                json.dumps({"asset_name": stored_score, "role": "voice_sample"}).encode("utf-8"),
                json_hdrs,
            )
            assert code == 200 and stored_score in json.loads(raw_ar)["project"]["story_state"]["protagonist"]["voice_sample_path"]

            # Security: CSRF + outside-root folder rejection
            _expect_http((403,), "POST", f"{base}/api/projects/import-local-folder", b'{"folder_path":"."}', {"Content-Type": "application/json"})
            _expect_http((403,), "POST", f"{base}/api/projects/import-local-folder", json.dumps({"folder_path": str(root)}).encode("utf-8"), json_hdrs)
            print("[PASS] Smart folder classifier, ingest-batch, role assignment & folder security")

            print("ALL STUDIO API TESTS PASSED")
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    main()
