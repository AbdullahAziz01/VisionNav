#!/usr/bin/env python3
"""Offline bus-board OCR eval on extracted frames (no stability / session).

Useful when night LED boards need LED-repair matching and short clips never
reach the live stable-hit threshold.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

import cv2
from ultralytics import YOLO

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pipeline.bus_route.identifier import (  # noqa: E402
    crop_bus,
    crop_bus_sign_band,
    select_route_match,
)
from pipeline.bus_route.ocr_reader import BusOcrReader  # noqa: E402
from tools.eval_bus_recognition import direction_match, load_manifest, route_match  # noqa: E402


def score_image(model: YOLO, reader: BusOcrReader, image_path: Path) -> dict:
    frame = cv2.imread(str(image_path))
    if frame is None:
        return {"error": "unreadable"}
    result = model.predict(str(image_path), conf=0.15, verbose=False)[0]
    boxes = []
    for box in result.boxes or []:
        name = str(result.names[int(box.cls)]).lower()
        if name not in {"bus", "truck"}:
            continue
        xyxy = box.xyxy.cpu().numpy().reshape(-1)[:4]
        area = float((xyxy[2] - xyxy[0]) * (xyxy[3] - xyxy[1]))
        boxes.append((name, float(box.conf), xyxy, area))
    if not boxes:
        return {"bus_detected": False, "route": "", "direction": ""}
    _name, _conf, xyxy, _area = max(boxes, key=lambda item: item[3])
    crop = crop_bus(frame, xyxy, expand_top_frac=0.30)
    if crop is None:
        return {"bus_detected": True, "route": "", "direction": ""}
    items, combined = reader.text_candidates(crop, min_confidence=0.01)
    sign = crop_bus_sign_band(crop)
    if sign is not None:
        sign_items, sign_combined = reader.text_candidates(sign, min_confidence=0.01)
        items = list(items) + list(sign_items)
        if sign_combined:
            combined = f"{combined} {sign_combined}".strip()
    match = select_route_match(items, combined)
    if match is None:
        return {
            "bus_detected": True,
            "route": "",
            "direction": "",
            "ocr": combined,
        }
    return {
        "bus_detected": True,
        "route": match.route_line or match.route_code or "",
        "direction": match.route_destination or "",
        "ocr": combined,
        "tts": match.tts_message,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=ROOT / "data/eval/bus_videos/manifest.csv")
    parser.add_argument("--images", type=Path, default=ROOT / "data/eval/detection/images")
    parser.add_argument("--weights", type=Path, default=ROOT / "yolov8n.pt")
    parser.add_argument("--out", type=Path, default=ROOT / "runs/eval/bus_recognition_summary.json")
    args = parser.parse_args()

    manifest = load_manifest(args.manifest)
    model = YOLO(str(args.weights))
    reader = BusOcrReader(min_confidence=0.01)
    clips = []
    for entry in manifest:
        video = Path(entry["video"]).stem
        true_route = (entry.get("true_route") or "").strip()
        true_direction = (entry.get("true_direction") or "").strip()
        if true_route.upper().startswith("REPLACE"):
            continue
        frames = sorted(args.images.glob(f"{video}_*.jpg"))
        route_ok = False
        both_ok = False
        first_route = None
        first_both = None
        details = []
        for frame_path in frames:
            scored = score_image(model, reader, frame_path)
            details.append({"frame": frame_path.name, **scored})
            pred_route = str(scored.get("route") or "")
            pred_dir = str(scored.get("direction") or "")
            if route_match(pred_route, true_route):
                route_ok = True
                first_route = first_route or frame_path.name
                if direction_match(pred_dir, true_direction):
                    both_ok = True
                    first_both = first_both or frame_path.name
        clips.append(
            {
                "video": entry["video"],
                "true_route": true_route,
                "true_direction": true_direction,
                "frames_scored": len(frames),
                "frames_with_route": sum(1 for d in details if d.get("route")),
                "route_recognized": route_ok,
                "route_direction_confirmed": both_ok,
                "first_route_hit_frame": first_route,
                "first_confirm_frame": first_both,
                "mode": "offline_frame_ocr",
            }
        )

    n = len(clips)
    route_n = sum(1 for c in clips if c["route_recognized"])
    both_n = sum(1 for c in clips if c["route_direction_confirmed"])
    summary = {
        "clips_evaluated": n,
        "route_recognition_rate": round(route_n / n, 4) if n else None,
        "route_direction_confirmation_rate": round(both_n / n, 4) if n else None,
        "route_recognition_count": f"{route_n}/{n}" if n else "0/0",
        "route_direction_confirmation_count": f"{both_n}/{n}" if n else "0/0",
        "clips": clips,
        "note": "Offline OCR on sampled frames with LED repair matching (no live stability gate).",
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"Route recognition: {summary['route_recognition_count']} ({summary['route_recognition_rate']})")
    print(
        "Route+direction: "
        f"{summary['route_direction_confirmation_count']} ({summary['route_direction_confirmation_rate']})"
    )
    print(f"Wrote {args.out}")
    return 0 if n else 1


if __name__ == "__main__":
    raise SystemExit(main())
