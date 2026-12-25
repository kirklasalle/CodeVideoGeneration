#!/usr/bin/env python3
"""
Dual-Backend Local Vision LLM Benchmark & Visual Critic CLI
===========================================================
Tests and benchmarks small Vision Language Models across BOTH:
  - Ollama (`POST /api/chat`)
  - llama.cpp `llama-server` (`POST /v1/chat/completions`)

Records wall latency, prompt eval tok/s, decode tok/s, exact VRAM used via
`nvidia-smi`, and GPU/CPU offload percentage via `ollama ps`.

Includes `--self-test-protocol` which spins up in-process mock HTTP servers
for BOTH Ollama and llama-server to verify wire-protocol compatibility even
when only one server binary is installed locally.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, Dict, List

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from engine.vision_llm import (  # noqa: E402
    DEFAULT_LLAMACPP_URL,
    DEFAULT_OLLAMA_URL,
    VlmConfig,
    analyze_image,
    probe_backends,
    unload_ollama_model,
    validate_vlm_url,
)

DEFAULT_CRITIC_PROMPT = (
    "Inspect this rendered video keyframe briefly in 2 short sentences: "
    "(1) state the main visual elements and readable text/numbers, "
    "(2) note any overlap, clipping, or legibility defects."
)


def _gpu_vram_used_mib() -> int:
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            text=True,
            timeout=4,
        ).strip()
        return int(out.splitlines()[0].strip())
    except Exception:
        return -1


def _ollama_ps_summary() -> str:
    try:
        out = subprocess.check_output(["ollama", "ps"], text=True, timeout=4).strip()
        lines = out.splitlines()
        if len(lines) >= 2:
            return " | ".join(ln.strip() for ln in lines[1:])
        return "(none loaded)"
    except Exception:
        return "(unavailable)"


def run_protocol_self_test() -> None:
    """In-process mock test verifying BOTH llama-server and Ollama wire protocols."""
    import tempfile
    from PIL import Image

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_img = Path(tmpdir) / "_protocol_probe.png"
        Image.new("RGB", (64, 36), (32, 128, 220)).save(tmp_img)

        seen_requests: Dict[str, Dict[str, Any]] = {}

        class MockHandler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                return

            def do_GET(self) -> None:
                if self.path == "/health":
                    self._send_json({"status": "ok"})
                elif self.path == "/v1/models":
                    self._send_json({"data": [{"id": "mock-vl-2b.gguf"}]})
                elif self.path == "/api/tags":
                    self._send_json({"models": [{"name": "mock-ollama-vl:2b"}]})
                else:
                    self.send_response(404)
                    self.end_headers()

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                seen_requests[self.path] = body
                if self.path == "/api/chat":
                    self._send_json(
                        {
                            "message": {
                                "content": "<think>internal reasoning</think>OLLAMA_MOCK_OK: clean blue frame."
                            },
                            "prompt_eval_count": 120,
                            "prompt_eval_duration": 600_000_000,
                            "eval_count": 12,
                            "eval_duration": 800_000_000,
                        }
                    )
                elif self.path == "/v1/chat/completions":
                    self._send_json(
                        {
                            "model": "mock-vl-2b.gguf",
                            "choices": [
                                {
                                    "message": {
                                        "content": "<think>hidden thought</think>LLAMACPP_MOCK_OK: clean blue frame."
                                    }
                                }
                            ],
                            "usage": {"prompt_tokens": 118, "completion_tokens": 10},
                            "timings": {"prompt_per_second": 210.0, "predicted_per_second": 18.5},
                        }
                    )
                else:
                    self.send_response(404)
                    self.end_headers()

            def _send_json(self, obj: Dict[str, Any]) -> None:
                raw = json.dumps(obj).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        # Verify SSRF / URI scheme rejection
        for bad_url in ("file:///etc/passwd", "http://169.254.169.254/latest", "http://user:pass@127.0.0.1:8080"):
            try:
                validate_vlm_url(bad_url)
                raise AssertionError(f"Expected ValueError for SSRF URL: {bad_url}")
            except ValueError:
                pass

        server = HTTPServer(("127.0.0.1", 0), MockHandler)
        port = server.server_address[1]
        base = f"http://127.0.0.1:{port}"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            probed = probe_backends(ollama_url=base, llamacpp_url=base)
            assert probed["ollama"]["online"] and probed["llamacpp"]["online"], "Mock probe failed"

            r_ol = analyze_image(
                tmp_img,
                "test",
                VlmConfig(backend="ollama", base_url=base, model="mock-ollama-vl:2b", num_ctx=2048),
            )
            assert r_ol.text == "OLLAMA_MOCK_OK: clean blue frame."
            assert "<think>" not in r_ol.text
            assert r_ol.prompt_tps > 190 and r_ol.eval_tps > 14
            assert seen_requests["/api/chat"]["options"]["num_ctx"] == 2048
            assert seen_requests["/api/chat"]["options"]["temperature"] == 0.0
            assert seen_requests["/api/chat"]["messages"][0]["images"][0]

            r_lc = analyze_image(
                tmp_img,
                "test",
                VlmConfig(backend="llamacpp", base_url=base, model="mock-vl-2b.gguf", num_ctx=2048),
            )
            assert r_lc.text == "LLAMACPP_MOCK_OK: clean blue frame."
            assert "<think>" not in r_lc.text
            assert abs(r_lc.eval_tps - 18.5) < 1e-6
            assert seen_requests["/v1/chat/completions"]["messages"][0]["content"][1]["image_url"]["url"].startswith(
                "data:image/png;base64,"
            )

            print("PROTOCOL SELF-TEST PASSED:")
            print(f"  ssrf     : rejected file://, external host, and embedded credentials")
            print(f"  ollama   : {r_ol.text} (prompt={r_ol.prompt_tps:.1f} tok/s, gen={r_ol.eval_tps:.1f} tok/s)")
            print(f"  llamacpp : {r_lc.text} (prompt={r_lc.prompt_tps:.1f} tok/s, gen={r_lc.eval_tps:.1f} tok/s)")
        finally:
            server.shutdown()
            server.server_close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark & test local Vision LLMs via Ollama and llama.cpp.")
    parser.add_argument("--image", type=Path, default=None, help="Path to PNG/JPG image to inspect.")
    parser.add_argument("--backend", choices=("auto", "ollama", "llamacpp", "both"), default="ollama")
    parser.add_argument("--models", default="moondream:latest,qwen3-vl:2b,qwen3-vl:4b", help="Comma-separated Ollama models.")
    parser.add_argument("--llamacpp-model", default="local-vlm.gguf", help="Model name passed to llama-server.")
    parser.add_argument("--ollama-url", default=DEFAULT_OLLAMA_URL)
    parser.add_argument("--llamacpp-url", default=DEFAULT_LLAMACPP_URL)
    parser.add_argument("--num-ctx", type=int, default=2048)
    parser.add_argument("--max-dim", type=int, default=640)
    parser.add_argument("--max-tokens", type=int, default=140)
    parser.add_argument("--timeout", type=float, default=110.0)
    parser.add_argument("--prompt", default=DEFAULT_CRITIC_PROMPT)
    parser.add_argument("--unload-after", action="store_true", help="Evict each Ollama model after benchmark.")
    parser.add_argument("--self-test-protocol", action="store_true", help="Run mock HTTP tests for BOTH backends.")
    args = parser.parse_args()

    if args.self_test_protocol:
        run_protocol_self_test()
        return

    if args.image is None or not args.image.exists():
        raise FileNotFoundError(f"Please provide a valid --image path (got: {args.image})")

    probed = probe_backends(args.ollama_url, args.llamacpp_url)
    print(f"Probe -> Ollama: {probed['ollama']['online']} ({args.ollama_url}) | llama.cpp: {probed['llamacpp']['online']} ({args.llamacpp_url})")
    print(f"Baseline GPU VRAM used: {_gpu_vram_used_mib()} MiB")
    print(f"Image: {args.image} (max_dim={args.max_dim}, num_ctx={args.num_ctx})")
    print("-" * 78)

    jobs: List[VlmConfig] = []
    if args.backend in ("ollama", "both") or (args.backend == "auto" and not probed["llamacpp"]["online"]):
        if probed["ollama"]["online"]:
            for m in [x.strip() for x in args.models.split(",") if x.strip()]:
                jobs.append(
                    VlmConfig(
                        backend="ollama",
                        base_url=args.ollama_url,
                        model=m,
                        num_ctx=args.num_ctx,
                        max_tokens=args.max_tokens,
                        max_image_dim=args.max_dim,
                        timeout_s=args.timeout,
                        keep_alive="1m",
                    )
                )
    if args.backend in ("llamacpp", "both") or (args.backend == "auto" and probed["llamacpp"]["online"]):
        if probed["llamacpp"]["online"]:
            jobs.append(
                VlmConfig(
                    backend="llamacpp",
                    base_url=args.llamacpp_url,
                    model=args.llamacpp_model,
                    num_ctx=args.num_ctx,
                    max_tokens=args.max_tokens,
                    max_image_dim=args.max_dim,
                    timeout_s=args.timeout,
                )
            )

    if not jobs:
        print("No matching online backend found.")
        sys.exit(1)

    for cfg in jobs:
        print(f"[{cfg.backend}] {cfg.model} ...")
        try:
            res = analyze_image(args.image, args.prompt, cfg)
            vram = _gpu_vram_used_mib()
            ps = _ollama_ps_summary() if cfg.backend == "ollama" else "n/a"
            print(f"  Wall: {res.wall_s:.2f}s | Prompt: {res.prompt_tokens} tok ({res.prompt_tps:.1f} tok/s) | Gen: {res.eval_tokens} tok ({res.eval_tps:.1f} tok/s)")
            print(f"  Image: {res.orig_size[0]}x{res.orig_size[1]} -> {res.sent_size[0]}x{res.sent_size[1]} | VRAM used: {vram} MiB")
            if cfg.backend == "ollama":
                print(f"  ollama ps: {ps}")
            print(f"  Critique: {res.text[:320]}")
        except Exception as exc:
            print(f"  ERROR: {exc}")
        finally:
            if cfg.backend == "ollama" and args.unload_after:
                unload_ollama_model(cfg.model, args.ollama_url)
        print("-" * 78)

    if args.unload_after:
        print(f"Post-unload GPU VRAM used: {_gpu_vram_used_mib()} MiB")


if __name__ == "__main__":
    main()
