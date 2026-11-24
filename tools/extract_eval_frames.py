#!/usr/bin/env python3
"""Sample frames from bus evaluation videos into data/eval/detection/images/."""

from __future__ import annotations

import argparse
from pathlib import Path

try:
    import cv2
except ImportError as exc:  # pragma: no cover
    raise SystemExit("OpenCV is required. Install project requirements first.") from exc


VIDEO_EXTS = {".mp4", ".mov", ".avi", ".mkv", ".webm"}


def iter_videos(source: Path) -> list[Path]:
    if source.is_file():
        return [source]
    return sorted(
        p for p in source.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXTS
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "source",
        type=Path,
        help="Video file or directory (e.g. data/eval/bus_videos)",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("data/eval/detection/images"),
    )
    parser.add_argument(
        "--every",
        type=int,
        default=15,
        help="Save one frame every N source frames (default: 15)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=120,
        help="Maximum total frames to save across all videos (default: 120)",
    )
    parser.add_argument(
        "--max-per-video",
        type=int,
        default=80,
        help="Cap frames saved from a single video (default: 80)",
    )
    args = parser.parse_args()

    if args.every < 1 or args.limit < 1 or args.max_per_video < 1:
        parser.error("--every, --limit, and --max-per-video must be positive")

    videos = iter_videos(args.source)
    if not videos:
        print(f"No videos found under {args.source}")
        print("Copy MP4s into data/eval/bus_videos/ first.")
        return 1

    args.out.mkdir(parents=True, exist_ok=True)
    saved = 0
    for video in videos:
        if saved >= args.limit:
            break
        capture = cv2.VideoCapture(str(video))
        if not capture.isOpened():
            print(f"Skipping unreadable video: {video}")
            continue
        idx = 0
        per_video = 0
        while saved < args.limit and per_video < args.max_per_video:
            ok, frame = capture.read()
            if not ok:
                break
            if idx % args.every == 0:
                name = f"{video.stem}_{idx:06d}.jpg"
                out_path = args.out / name
                if cv2.imwrite(str(out_path), frame, [int(cv2.IMWRITE_JPEG_QUALITY), 92]):
                    saved += 1
                    per_video += 1
            idx += 1
        capture.release()
        print(f"{video.name}: saved {per_video} frames")

    print(f"Total frames: {saved} -> {args.out.resolve()}")
    print("Next: label YOLO boxes into data/eval/detection/labels/ (same stem .txt).")
    return 0 if saved else 1


if __name__ == "__main__":
    raise SystemExit(main())
