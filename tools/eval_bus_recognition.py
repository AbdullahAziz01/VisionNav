#!/usr/bin/env python3
"""Score bus video replay CSVs against a ground-truth manifest.

Route recognition rate: a clip succeeds if any sampled frame reports the true route.
Route+direction confirmation rate: succeeds if any frame matches both route and direction
(preferring rows that look stable / non-empty), else falls back to last non-empty match.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path


def norm(text: str) -> str:
    text = (text or "").strip().lower()
    text = text.replace("–", "-").replace("—", "-")
    text = re.sub(r"\s+", " ", text)
    return text


def route_match(predicted: str, truth: str) -> bool:
    p, t = norm(predicted), norm(truth)
    if not p or not t or t.startswith("replace_"):
        return False
    return t in p or p in t


def direction_match(predicted: str, truth: str) -> bool:
    p, t = norm(predicted), norm(truth)
    if not p or not t or t.startswith("replace_"):
        return False
    # Allow substring either way ("toward pims" vs "pims")
    if t in p or p in t:
        return True
    t_tokens = {tok for tok in re.split(r"[^a-z0-9]+", t) if len(tok) > 2}
    p_tokens = {tok for tok in re.split(r"[^a-z0-9]+", p) if len(tok) > 2}
    return bool(t_tokens) and t_tokens.issubset(p_tokens)


def load_manifest(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    return [r for r in rows if (r.get("video") or "").strip()]


def find_result_csvs(results_dir: Path, video_stem: str) -> list[Path]:
    matches = sorted(results_dir.glob(f"{video_stem}_*_results.csv"))
    if matches:
        return matches
    # Fallback: any CSV whose name starts with the stem
    return sorted(results_dir.glob(f"{video_stem}*.csv"))


def load_replay_rows(csv_path: Path) -> list[dict]:
    with csv_path.open(newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def score_clip(rows: list[dict], true_route: str, true_direction: str) -> dict:
    route_hits = []
    both_hits = []
    for row in rows:
        route = str(row.get("route") or "")
        direction = str(row.get("direction") or "")
        if route_match(route, true_route):
            route_hits.append(row)
            if direction_match(direction, true_direction):
                both_hits.append(row)

    return {
        "frames_scored": len(rows),
        "frames_with_route": sum(1 for r in rows if (r.get("route") or "").strip()),
        "route_recognized": bool(route_hits),
        "route_direction_confirmed": bool(both_hits),
        "first_route_hit_frame": route_hits[0].get("frame") if route_hits else None,
        "first_confirm_frame": both_hits[0].get("frame") if both_hits else None,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--manifest",
        type=Path,
        default=Path("data/eval/bus_videos/manifest.csv"),
    )
    parser.add_argument(
        "--results-dir",
        type=Path,
        default=Path("runs/bus_video_tests"),
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("runs/eval/bus_recognition_summary.json"),
    )
    args = parser.parse_args()

    if not args.manifest.is_file():
        print(f"Manifest not found: {args.manifest}")
        return 1
    if not args.results_dir.is_dir():
        print(f"Results dir not found: {args.results_dir}")
        print("Run tools/replay_bus_video.py first.")
        return 1

    clips = []
    skipped = []
    for entry in load_manifest(args.manifest):
        video = Path(entry["video"].strip())
        stem = video.stem
        true_route = (entry.get("true_route") or "").strip()
        true_direction = (entry.get("true_direction") or "").strip()
        if true_route.upper().startswith("REPLACE") or true_direction.upper().startswith("REPLACE"):
            skipped.append({"video": video.name, "reason": "manifest still has REPLACE placeholders"})
            continue
        csvs = find_result_csvs(args.results_dir, stem)
        if not csvs:
            skipped.append({"video": video.name, "reason": f"no replay CSV for stem '{stem}'"})
            continue
        # Use the newest replay for this video
        csv_path = csvs[-1]
        rows = load_replay_rows(csv_path)
        score = score_clip(rows, true_route, true_direction)
        clips.append(
            {
                "video": video.name,
                "true_route": true_route,
                "true_direction": true_direction,
                "replay_csv": str(csv_path).replace("\\", "/"),
                **score,
            }
        )

    n = len(clips)
    route_ok = sum(1 for c in clips if c["route_recognized"])
    both_ok = sum(1 for c in clips if c["route_direction_confirmed"])
    summary = {
        "clips_evaluated": n,
        "clips_skipped": skipped,
        "route_recognition_rate": round(route_ok / n, 4) if n else None,
        "route_direction_confirmation_rate": round(both_ok / n, 4) if n else None,
        "route_recognition_count": f"{route_ok}/{n}" if n else "0/0",
        "route_direction_confirmation_count": f"{both_ok}/{n}" if n else "0/0",
        "clips": clips,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print(f"Clips evaluated: {n}")
    if skipped:
        print(f"Skipped: {len(skipped)}")
        for item in skipped:
            print(f"  - {item['video']}: {item['reason']}")
    if n:
        print(f"Route recognition rate: {summary['route_recognition_count']} ({summary['route_recognition_rate']})")
        print(
            "Route+direction confirmation rate: "
            f"{summary['route_direction_confirmation_count']} ({summary['route_direction_confirmation_rate']})"
        )
    print(f"Wrote: {args.out}")
    return 0 if n else 1


if __name__ == "__main__":
    raise SystemExit(main())
