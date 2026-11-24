"""Evaluation helpers for metric depth against ground-truth distances.

CSV columns: frame_id, track_id, class_name, gt_distance_m, pred_distance_m
Optional: notes

Run: python -m pipeline.evaluation data/eval/depth/pairs.csv
Or:  python tools/eval_depth_metrics.py data/eval/depth/pairs.csv
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

import numpy as np


@dataclass
class DistanceMetrics:
    mae: float
    rmse: float
    absrel: float
    count: int


def load_pairs(csv_path: Path) -> tuple[np.ndarray, np.ndarray]:
    gt, pred = [], []
    with csv_path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames is None:
            raise ValueError(f"CSV has no header: {csv_path}")
        required = {"gt_distance_m", "pred_distance_m"}
        missing = required - {name.strip() for name in reader.fieldnames}
        if missing:
            raise ValueError(f"CSV missing columns {sorted(missing)}: {csv_path}")
        for row in reader:
            if not row.get("gt_distance_m") or not row.get("pred_distance_m"):
                continue
            gt.append(float(row["gt_distance_m"]))
            pred.append(float(row["pred_distance_m"]))
    if not gt:
        raise ValueError(f"No valid gt/pred rows in {csv_path}")
    return np.array(gt, dtype=np.float32), np.array(pred, dtype=np.float32)


def compute_mae_rmse(gt: np.ndarray, pred: np.ndarray) -> DistanceMetrics:
    """Backward-compatible name; also returns AbsRel."""
    return compute_distance_metrics(gt, pred)


def compute_distance_metrics(gt: np.ndarray, pred: np.ndarray) -> DistanceMetrics:
    err = pred - gt
    mae = float(np.mean(np.abs(err)))
    rmse = float(np.sqrt(np.mean(err**2)))
    # Avoid divide-by-zero on degenerate GT; tape distances should be > 0.
    safe_gt = np.maximum(gt, 1e-6)
    absrel = float(np.mean(np.abs(err) / safe_gt))
    return DistanceMetrics(mae=mae, rmse=rmse, absrel=absrel, count=len(gt))


def evaluate_csv(csv_path: Path) -> DistanceMetrics:
    gt, pred = load_pairs(csv_path)
    return compute_distance_metrics(gt, pred)


def metrics_to_dict(metrics: DistanceMetrics) -> dict:
    return {
        "count": metrics.count,
        "mae_m": round(metrics.mae, 4),
        "rmse_m": round(metrics.rmse, 4),
        "absrel": round(metrics.absrel, 4),
    }


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Usage: python -m pipeline.evaluation <csv_path>")
        sys.exit(1)

    path = Path(sys.argv[1])
    if not path.exists():
        print(f"Error: File not found: {path}")
        sys.exit(1)

    try:
        metrics = evaluate_csv(path)
        print(f"Evaluation Results for '{path.name}':")
        print(f"  Total Sample Pairs: {metrics.count}")
        print(f"  Mean Absolute Error (MAE): {metrics.mae:.3f} m")
        print(f"  Root Mean Squared Error (RMSE): {metrics.rmse:.3f} m")
        print(f"  Absolute Relative Error (AbsRel): {metrics.absrel:.3f}")
    except Exception as e:
        print(f"Error during evaluation: {e}")
        sys.exit(1)
