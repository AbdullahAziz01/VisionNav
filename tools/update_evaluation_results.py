#!/usr/bin/env python3
"""Refresh docs/evaluation_results.md from runs/eval/*.json and journey CSV."""

from __future__ import annotations

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "evaluation_results.md"
EVAL = ROOT / "runs" / "eval"
JOURNEY = ROOT / "data" / "eval" / "journey" / "trial_sheet.csv"


def load_json(name: str) -> dict | None:
    path = EVAL / name
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def fmt(value, digits=4, suffix="") -> str:
    if value is None:
        return "Awaiting"
    if isinstance(value, float):
        return f"{value:.{digits}f}{suffix}"
    return f"{value}{suffix}"


def journey_stats() -> tuple[str, str]:
    if not JOURNEY.is_file():
        return "Awaiting supervised journey trials", "Awaiting supervised journey trials"
    with JOURNEY.open(newline="", encoding="utf-8-sig") as f:
        rows = [r for r in csv.DictReader(f) if (r.get("trial_id") or "").strip()]
    done = [r for r in rows if (r.get("completed") or "").strip() != ""]
    if not done:
        return "Awaiting supervised journey trials", "Awaiting supervised journey trials"
    completed = sum(1 for r in done if str(r.get("completed")).strip().lower() in {"1", "true", "yes", "y"})
    rate = completed / len(done)
    sus_vals = []
    for r in done:
        raw = (r.get("sus_score") or "").strip()
        if raw:
            try:
                sus_vals.append(float(raw))
            except ValueError:
                pass
    sus = f"{sum(sus_vals) / len(sus_vals):.1f}" if sus_vals else "notes only — see trial_sheet.csv"
    return f"{rate:.2%} ({completed}/{len(done)})", sus


def main() -> int:
    det = load_json("detection_metrics.json")
    bus = load_json("bus_recognition_summary.json")
    depth = load_json("depth_metrics.json")
    latency = load_json("latency_summary.json")
    journey_completion, usability = journey_stats()

    rows = [
        ("Detection precision", fmt(det.get("precision") if det else None), "runs/eval/detection_metrics.json"),
        ("Detection recall", fmt(det.get("recall") if det else None), "runs/eval/detection_metrics.json"),
        ("Detection F1", fmt(det.get("f1") if det else None), "runs/eval/detection_metrics.json"),
        ("mAP @ IoU 0.50", fmt(det.get("map50") if det else None), "runs/eval/detection_metrics.json"),
        ("mAP @ IoU 0.50–0.95", fmt(det.get("map50_95") if det else None), "runs/eval/detection_metrics.json"),
        (
            "Bus-route recognition rate",
            fmt(bus.get("route_recognition_rate") if bus else None)
            if bus and bus.get("clips_evaluated")
            else "Awaiting representative bus encounters",
            "runs/eval/bus_recognition_summary.json",
        ),
        (
            "Correct route and direction confirmation rate",
            fmt(bus.get("route_direction_confirmation_rate") if bus else None)
            if bus and bus.get("clips_evaluated")
            else "Awaiting field evaluation",
            "runs/eval/bus_recognition_summary.json",
        ),
        (
            "Depth MAE (m)",
            fmt(depth.get("mae_m") if depth else None, 3, " m")
            if depth and depth.get("count")
            else "Awaiting physical reference measurements",
            "runs/eval/depth_metrics.json",
        ),
        (
            "Depth RMSE (m)",
            fmt(depth.get("rmse_m") if depth else None, 3, " m")
            if depth and depth.get("count")
            else "Awaiting physical reference measurements",
            "runs/eval/depth_metrics.json",
        ),
        (
            "Depth AbsRel",
            fmt(depth.get("absrel") if depth else None, 3)
            if depth and depth.get("count")
            else "Awaiting physical reference measurements",
            "runs/eval/depth_metrics.json",
        ),
        (
            "Median response time (ms)",
            fmt(latency.get("median_ms") if latency else None, 1, " ms")
            if latency and latency.get("n")
            else "Awaiting instrumented end-to-end measurement",
            "runs/eval/latency_summary.json",
        ),
        (
            "95th percentile response time (ms)",
            fmt(latency.get("p95_ms") if latency else None, 1, " ms")
            if latency and latency.get("n")
            else "Awaiting instrumented end-to-end measurement",
            "runs/eval/latency_summary.json",
        ),
        ("Journey completion rate", journey_completion, "data/eval/journey/trial_sheet.csv"),
        ("Usability (SUS / notes)", usability, "data/eval/journey/trial_sheet.csv"),
    ]

    lines = [
        "# VisionNav evaluation results",
        "",
        "Auto-refreshed by `python tools/update_evaluation_results.py`.",
        "Collection steps: [`evaluation_protocol.md`](evaluation_protocol.md).",
        "",
        "| Metric | Result | Source |",
        "| --- | --- | --- |",
    ]
    for metric, result, source in rows:
        lines.append(f"| {metric} | {result} | `{source}` |")
    lines.append("")
    lines.append("## Raw summaries")
    lines.append("")
    for name in (
        "detection_metrics.json",
        "bus_recognition_summary.json",
        "depth_metrics.json",
        "latency_summary.json",
    ):
        status = "present" if (EVAL / name).is_file() else "missing"
        lines.append(f"- `runs/eval/{name}` — {status}")
    lines.append("")

    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"Updated {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
