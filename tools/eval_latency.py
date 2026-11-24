#!/usr/bin/env python3
"""Compute median and 95th-percentile /pipeline/frame RTT from replay CSVs."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path


def load_rtt_ms(csv_path: Path) -> list[float]:
    values: list[float] = []
    with csv_path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            raw = (row.get("rtt_ms") or "").strip()
            if not raw:
                continue
            try:
                status = int(float(row.get("http_status") or 0))
            except ValueError:
                status = 0
            if status and status >= 400:
                continue
            values.append(float(raw))
    return values


def percentile(sorted_vals: list[float], q: float) -> float:
    if not sorted_vals:
        raise ValueError("empty")
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    idx = min(len(sorted_vals) - 1, int(round(q * (len(sorted_vals) - 1))))
    return sorted_vals[idx]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--results-dir",
        type=Path,
        default=Path("runs/bus_video_tests"),
        help="Directory containing *_results.csv from replay_bus_video.py",
    )
    parser.add_argument(
        "--csv",
        type=Path,
        action="append",
        default=None,
        help="Specific CSV path(s); can be repeated. Overrides --results-dir when set.",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("runs/eval/latency_summary.json"),
    )
    args = parser.parse_args()

    csv_paths: list[Path]
    if args.csv:
        csv_paths = args.csv
    else:
        if not args.results_dir.is_dir():
            print(f"Results dir not found: {args.results_dir}")
            return 1
        csv_paths = sorted(args.results_dir.glob("*_results.csv"))

    if not csv_paths:
        print("No replay result CSVs found. Run tools/replay_bus_video.py first.")
        return 1

    per_file = []
    all_rtt: list[float] = []
    for path in csv_paths:
        samples = load_rtt_ms(path)
        all_rtt.extend(samples)
        per_file.append({"csv": str(path).replace("\\", "/"), "n": len(samples)})

    if len(all_rtt) < 1:
        print("No rtt_ms samples found (re-run replay with the updated logger).")
        return 1

    ordered = sorted(all_rtt)
    median = percentile(ordered, 0.50)
    p95 = percentile(ordered, 0.95)
    payload = {
        "n": len(ordered),
        "median_ms": round(median, 1),
        "p95_ms": round(p95, 1),
        "min_ms": round(ordered[0], 1),
        "max_ms": round(ordered[-1], 1),
        "mean_ms": round(sum(ordered) / len(ordered), 1),
        "sources": per_file,
        "note": "End-to-end HTTP RTT for /pipeline/frame (encode+upload+inference+download).",
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    print(f"Samples: {payload['n']}")
    print(f"Median:  {payload['median_ms']} ms")
    print(f"p95:     {payload['p95_ms']} ms")
    print(f"Wrote:   {args.out}")
    if payload["n"] < 50:
        print("Warning: fewer than 50 samples; collect more for a stable p95.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
