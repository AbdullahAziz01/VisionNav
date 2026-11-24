#!/usr/bin/env python3
"""Probe end-to-end /pipeline/frame latency with synthetic JPEG frames.

Use when bus videos are not yet available, or to gather N≥50 RTT samples on Wi‑Fi.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from replay_bus_video import request_frame  # noqa: E402

try:
    import cv2
except ImportError as exc:  # pragma: no cover
    raise SystemExit("OpenCV is required.") from exc


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", default=os.getenv("VISIONNAV_API_URL", "http://192.168.100.26:8000"))
    parser.add_argument("--api-key", default=os.getenv("VISIONNAV_API_KEY"))
    parser.add_argument("--n", type=int, default=50, help="Number of frames to send (default: 50)")
    parser.add_argument("--timeout", type=float, default=120.0)
    parser.add_argument("--width", type=int, default=640)
    parser.add_argument("--height", type=int, default=480)
    parser.add_argument(
        "--out-csv",
        type=Path,
        default=ROOT / "data" / "eval" / "latency" / "probe_results.csv",
    )
    parser.add_argument(
        "--out-json",
        type=Path,
        default=ROOT / "runs" / "eval" / "latency_summary.json",
    )
    args = parser.parse_args()
    if args.n < 1:
        parser.error("--n must be positive")

    endpoint = args.api.rstrip("/") + "/pipeline/frame"
    session_id = f"latency-probe-{uuid.uuid4().hex}"
    # Acquire (or force-take) the single backend session before sending frames.
    try:
        from urllib.request import Request, urlopen

        body = json.dumps(
            {
                "session_id": session_id,
                "force": True,
                "device_info": "latency-probe",
            }
        ).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "X-Session-ID": session_id,
            "Accept": "application/json",
        }
        if args.api_key:
            headers["X-API-Key"] = args.api_key
        req = Request(
            args.api.rstrip("/") + "/session/acquire",
            data=body,
            headers=headers,
            method="POST",
        )
        with urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        print(f"Session acquired: {session_id}")
        print(raw)
    except Exception as exc:
        print(f"Session acquire failed: {exc}")
        return 1

    rng = np.random.default_rng(0)
    samples: list[float] = []
    args.out_csv.parent.mkdir(parents=True, exist_ok=True)
    with args.out_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["i", "http_status", "rtt_ms", "error"])
        writer.writeheader()
        for i in range(args.n):
            frame = rng.integers(0, 255, size=(args.height, args.width, 3), dtype=np.uint8)
            # Add a soft rectangle so YOLO has something structured (still synthetic)
            cv2.rectangle(frame, (200, 120), (420, 400), (40, 180, 40), -1)
            ok, encoded = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
            row = {"i": i, "http_status": "", "rtt_ms": "", "error": ""}
            if not ok:
                row["error"] = "encode failed"
                writer.writerow(row)
                continue
            try:
                t0 = time.perf_counter()
                status, _result = request_frame(
                    endpoint,
                    session_id,
                    f"probe_{i:04d}.jpg",
                    encoded.tobytes(),
                    args.api_key,
                    args.timeout,
                )
                rtt = (time.perf_counter() - t0) * 1000.0
                row["http_status"] = status
                row["rtt_ms"] = round(rtt, 1)
                if status < 400:
                    samples.append(rtt)
                else:
                    row["error"] = f"HTTP {status}"
            except Exception as exc:
                row["error"] = str(exc)
            writer.writerow(row)
            print(f"[{i+1}/{args.n}] status={row['http_status'] or '—'} rtt={row['rtt_ms'] or '—'} ms")

    if not samples:
        print("No successful RTT samples.")
        return 1

    ordered = sorted(samples)
    p95_idx = min(len(ordered) - 1, int(round(0.95 * (len(ordered) - 1))))
    payload = {
        "n": len(ordered),
        "median_ms": round(ordered[len(ordered) // 2], 1),
        "p95_ms": round(ordered[p95_idx], 1),
        "min_ms": round(ordered[0], 1),
        "max_ms": round(ordered[-1], 1),
        "mean_ms": round(sum(ordered) / len(ordered), 1),
        "source": "tools/probe_latency.py synthetic frames",
        "api": args.api,
        "collected_at": datetime.now(timezone.utc).isoformat(),
        "csv": str(args.out_csv).replace("\\", "/"),
        "note": "End-to-end HTTP RTT for /pipeline/frame on synthetic images (not bus video content).",
    }
    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Median={payload['median_ms']} ms  p95={payload['p95_ms']} ms  n={payload['n']}")
    print(f"Wrote {args.out_json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
