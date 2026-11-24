#!/usr/bin/env python3
"""Evaluate YOLO detections against labelled frames (P/R/F1, mAP@0.5, mAP@0.5:0.95).

Expects:
  data/eval/detection/images/*.jpg
  data/eval/detection/labels/*.txt   # YOLO: class cx cy w h (normalized)
  data/eval/detection/classes.txt
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]


def load_classes(path: Path) -> list[str]:
    return [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def yolo_to_xyxy(box: np.ndarray, width: int, height: int) -> np.ndarray:
    cx, cy, w, h = box
    x1 = (cx - w / 2.0) * width
    y1 = (cy - h / 2.0) * height
    x2 = (cx + w / 2.0) * width
    y2 = (cy + h / 2.0) * height
    return np.array([x1, y1, x2, y2], dtype=np.float32)


def iou_box(a: np.ndarray, b: np.ndarray) -> float:
    x1 = max(float(a[0]), float(b[0]))
    y1 = max(float(a[1]), float(b[1]))
    x2 = min(float(a[2]), float(b[2]))
    y2 = min(float(a[3]), float(b[3]))
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    if inter <= 0:
        return 0.0
    area_a = max(0.0, float(a[2] - a[0])) * max(0.0, float(a[3] - a[1]))
    area_b = max(0.0, float(b[2] - b[0])) * max(0.0, float(b[3] - b[1]))
    denom = area_a + area_b - inter
    return float(inter / denom) if denom > 0 else 0.0


def load_gt(label_path: Path, width: int, height: int) -> list[tuple[int, np.ndarray]]:
    boxes: list[tuple[int, np.ndarray]] = []
    if not label_path.is_file():
        return boxes
    for line in label_path.read_text(encoding="utf-8").splitlines():
        parts = line.strip().split()
        if len(parts) < 5:
            continue
        cls = int(float(parts[0]))
        box = yolo_to_xyxy(np.array(list(map(float, parts[1:5])), dtype=np.float32), width, height)
        boxes.append((cls, box))
    return boxes


def match_at_iou(
    gt: list[tuple[int, np.ndarray]],
    pred: list[tuple[int, float, np.ndarray]],
    iou_thr: float,
) -> tuple[int, int, int]:
    """Return tp, fp, fn at a single IoU threshold (greedy, class-aware)."""
    used = set()
    tp = 0
    # sort predictions by confidence descending
    ordered = sorted(pred, key=lambda x: x[1], reverse=True)
    for cls, _conf, box in ordered:
        best_iou = 0.0
        best_j = -1
        for j, (gcls, gbox) in enumerate(gt):
            if j in used or gcls != cls:
                continue
            score = iou_box(box, gbox)
            if score > best_iou:
                best_iou = score
                best_j = j
        if best_j >= 0 and best_iou >= iou_thr:
            used.add(best_j)
            tp += 1
    fp = len(ordered) - tp
    fn = len(gt) - tp
    return tp, fp, fn


def average_precision(
    gt_by_image: dict[str, list[tuple[int, np.ndarray]]],
    pred_by_image: dict[str, list[tuple[int, float, np.ndarray]]],
    cls: int,
    iou_thr: float,
) -> float:
    """11-point-ish AP via precision-recall envelope for one class."""
    scores = []
    npos = 0
    for image_id, gts in gt_by_image.items():
        npos += sum(1 for gcls, _ in gts if gcls == cls)
        preds = [p for p in pred_by_image.get(image_id, []) if p[0] == cls]
        preds = sorted(preds, key=lambda x: x[1], reverse=True)
        matched = set()
        class_gts = [(i, box) for i, (gcls, box) in enumerate(gts) if gcls == cls]
        for _c, conf, box in preds:
            best_iou = 0.0
            best_i = -1
            for i, gbox in class_gts:
                if i in matched:
                    continue
                score = iou_box(box, gbox)
                if score > best_iou:
                    best_iou = score
                    best_i = i
            hit = best_i >= 0 and best_iou >= iou_thr
            if hit:
                matched.add(best_i)
            scores.append((conf, hit))

    if npos == 0:
        return float("nan")
    if not scores:
        return 0.0

    scores.sort(key=lambda x: x[0], reverse=True)
    tp = fp = 0
    precisions = []
    recalls = []
    for _conf, hit in scores:
        if hit:
            tp += 1
        else:
            fp += 1
        precisions.append(tp / (tp + fp))
        recalls.append(tp / npos)

    # All-point AP (VOC-style envelope)
    mrec = [0.0] + recalls + [1.0]
    mpre = [0.0] + precisions + [0.0]
    for i in range(len(mpre) - 1, 0, -1):
        mpre[i - 1] = max(mpre[i - 1], mpre[i])
    ap = 0.0
    for i in range(len(mrec) - 1):
        ap += (mrec[i + 1] - mrec[i]) * mpre[i + 1]
    return float(ap)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=ROOT / "data" / "eval" / "detection")
    parser.add_argument("--weights", type=Path, default=ROOT / "yolov8n.pt")
    parser.add_argument("--conf", type=float, default=0.25)
    parser.add_argument("--iou", type=float, default=0.50, help="IoU for P/R/F1")
    parser.add_argument(
        "--out",
        type=Path,
        default=ROOT / "runs" / "eval" / "detection_metrics.json",
    )
    args = parser.parse_args()

    images_dir = args.data / "images"
    labels_dir = args.data / "labels"
    classes_path = args.data / "classes.txt"
    if not classes_path.is_file():
        print(f"Missing classes file: {classes_path}")
        return 1

    class_names = load_classes(classes_path)
    # Map COCO yolov8 names -> our eval class indices when possible
    name_to_eval = {name: i for i, name in enumerate(class_names)}

    image_paths = sorted(
        [p for p in images_dir.glob("*") if p.suffix.lower() in {".jpg", ".jpeg", ".png"}]
    )
    labelled = [p for p in image_paths if (labels_dir / f"{p.stem}.txt").is_file()]
    if not labelled:
        print("No labelled images found.")
        print(f"Add YOLO labels beside images under {labels_dir}")
        return 1

    try:
        from ultralytics import YOLO
    except ImportError:
        print("ultralytics is required (same as the backend).")
        return 1

    weights = args.weights
    if not weights.is_file():
        # Allow downloading by name
        weights = Path(str(args.weights))

    model = YOLO(str(weights))
    gt_by_image: dict[str, list[tuple[int, np.ndarray]]] = {}
    pred_by_image: dict[str, list[tuple[int, float, np.ndarray]]] = {}

    # Restrict predictions to classes we evaluate
    for image_path in labelled:
        import cv2

        img = cv2.imread(str(image_path))
        if img is None:
            continue
        h, w = img.shape[:2]
        gt = load_gt(labels_dir / f"{image_path.stem}.txt", w, h)
        gt_by_image[image_path.stem] = gt

        results = model.predict(source=str(image_path), conf=args.conf, verbose=False)
        preds: list[tuple[int, float, np.ndarray]] = []
        if results:
            r0 = results[0]
            names = r0.names or {}
            if r0.boxes is not None:
                for box in r0.boxes:
                    coco_id = int(box.cls.item())
                    coco_name = str(names.get(coco_id, "")).lower()
                    if coco_name not in name_to_eval:
                        continue
                    eval_id = name_to_eval[coco_name]
                    conf = float(box.conf.item())
                    xyxy = box.xyxy.cpu().numpy().reshape(-1)[:4].astype(np.float32)
                    preds.append((eval_id, conf, xyxy))
        pred_by_image[image_path.stem] = preds

    # Micro-averaged P/R/F1 at IoU 0.50
    tp = fp = fn = 0
    for image_id, gt in gt_by_image.items():
        t, f_p, f_n = match_at_iou(gt, pred_by_image.get(image_id, []), args.iou)
        tp += t
        fp += f_p
        fn += f_n
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0

    # mAP@0.50 and mAP@0.50:0.95 over classes that appear in GT
    present_classes = sorted({cls for gts in gt_by_image.values() for cls, _ in gts})
    ap50_vals = []
    ap_range_vals = []
    per_class = {}
    iou_grid = [round(x, 2) for x in np.arange(0.50, 1.00, 0.05)]
    for cls in present_classes:
        ap50 = average_precision(gt_by_image, pred_by_image, cls, 0.50)
        aps = [average_precision(gt_by_image, pred_by_image, cls, thr) for thr in iou_grid]
        aps_valid = [a for a in aps if a == a]
        ap5095 = float(np.mean(aps_valid)) if aps_valid else float("nan")
        if ap50 == ap50:
            ap50_vals.append(ap50)
        if ap5095 == ap5095:
            ap_range_vals.append(ap5095)
        per_class[class_names[cls]] = {
            "ap50": None if ap50 != ap50 else round(ap50, 4),
            "ap50_95": None if ap5095 != ap5095 else round(ap5095, 4),
        }

    payload = {
        "images_labelled": len(labelled),
        "iou_for_prf1": args.iou,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "map50": round(float(np.mean(ap50_vals)), 4) if ap50_vals else None,
        "map50_95": round(float(np.mean(ap_range_vals)), 4) if ap_range_vals else None,
        "per_class": per_class,
        "weights": str(args.weights).replace("\\", "/"),
        "conf": args.conf,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    print(f"Images:   {payload['images_labelled']}")
    print(f"Precision:{payload['precision']:.4f}")
    print(f"Recall:   {payload['recall']:.4f}")
    print(f"F1:       {payload['f1']:.4f}")
    print(f"mAP@0.50: {payload['map50']}")
    print(f"mAP@0.50:0.95: {payload['map50_95']}")
    print(f"Wrote:    {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
