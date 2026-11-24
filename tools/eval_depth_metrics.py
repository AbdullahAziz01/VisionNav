#!/usr/bin/env python3
"""Score held-out tape-measure depth pairs (MAE, RMSE, AbsRel)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pipeline.evaluation import evaluate_csv, metrics_to_dict


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "csv_path",
        type=Path,
        nargs="?",
        default=ROOT / "data" / "eval" / "depth" / "pairs.csv",
        help="CSV with gt_distance_m and pred_distance_m columns",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=ROOT / "runs" / "eval" / "depth_metrics.json",
        help="JSON summary output path",
    )
    args = parser.parse_args()

    if not args.csv_path.is_file():
        print(f"Error: CSV not found: {args.csv_path}")
        return 1

    try:
        metrics = evaluate_csv(args.csv_path)
    except ValueError as exc:
        print(f"Error: {exc}")
        print("Collect held-out tape pairs first (see docs/evaluation_protocol.md).")
        return 1

    payload = {
        "source_csv": str(args.csv_path).replace("\\", "/"),
        **metrics_to_dict(metrics),
        "note": "Publish only held-out pairs after depth scale fit; do not reuse fit points.",
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    print(f"Pairs:  {metrics.count}")
    print(f"MAE:    {metrics.mae:.3f} m")
    print(f"RMSE:   {metrics.rmse:.3f} m")
    print(f"AbsRel: {metrics.absrel:.3f}")
    print(f"Wrote:  {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
