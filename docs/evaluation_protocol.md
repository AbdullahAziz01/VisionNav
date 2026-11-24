# VisionNav evaluation protocol

Use this checklist to collect defensible FYP metrics. Do not fill the results table with invented numbers.

## Folder layout

| Path | Purpose |
| --- | --- |
| `data/eval/bus_videos/` | Recorded bus MP4s + `manifest.csv` ground truth |
| `data/eval/depth/` | Held-out tape pairs (`pairs.csv`) |
| `data/eval/detection/` | Sampled frames + YOLO labels |
| `data/eval/latency/` | Optional exported RTT CSVs |
| `data/eval/journey/` | Supervised trial sheet |
| `runs/eval/` | Machine-written metric summaries (JSON) |
| `docs/evaluation_results.md` | Thesis-ready results table |

Videos (`*.mp4`) are gitignored. Keep `manifest.csv` and label CSVs in git.

## 1. Depth MAE / RMSE / AbsRel

1. On the Redmi, point the camera at a person (full or clearly visible torso) at tape-measured **1, 2, 3, 5 m**.
2. Use Settings / calibrate depth endpoints to **fit** scale+shift on one set of points.
3. Collect a **held-out** second set at the same distances (new samples after the fit).
4. Write rows to `data/eval/depth/pairs.csv`:
   `frame_id,track_id,class_name,gt_distance_m,pred_distance_m,notes`
5. Score:

```bash
python tools/eval_depth_metrics.py data/eval/depth/pairs.csv
```

**AbsRel** = mean(|pred − gt| / gt). Publish only held-out metrics.

## 2. Bus-route recognition and confirmation

1. Copy clips to `data/eval/bus_videos/bus_01.mp4`, `bus_02.mp4`.
2. Edit `data/eval/bus_videos/manifest.csv` with true route and direction.
3. Replay each video through the live backend:

```bash
python tools/replay_bus_video.py data/eval/bus_videos/bus_01.mp4 --api http://192.168.100.26:8000 --output runs/bus_video_tests
python tools/replay_bus_video.py data/eval/bus_videos/bus_02.mp4 --api http://192.168.100.26:8000 --output runs/bus_video_tests
python tools/eval_bus_recognition.py --manifest data/eval/bus_videos/manifest.csv --results-dir runs/bus_video_tests
```

For night LED boards (EasyOCR often garbles red signs), also run the offline frame scorer after extracting frames:

```bash
python tools/extract_eval_frames.py data/eval/bus_videos --out data/eval/detection/images --every 8 --limit 40
python tools/eval_bus_ocr_offline.py
```

- **Route recognition rate**: clip counts as success if any sampled frame reports the correct route.
- **Route+direction confirmation rate**: success if a reading matches both route and direction (offline) or a stable live reading matches both.

## 3. Median and p95 response time

Replay logs per-frame RTT. Summarise:

```bash
python tools/eval_latency.py --results-dir runs/bus_video_tests
```

Or probe the live backend with synthetic frames (useful before bus videos are copied in):

```bash
python tools/probe_latency.py --api http://192.168.100.26:8000 --n 50
```

Prefer **N ≥ 50** successful `/pipeline/frame` samples on the same Wi‑Fi as the demo.

## 4. Detection precision / recall / F1 and mAP

1. Extract frames:

```bash
python tools/extract_eval_frames.py data/eval/bus_videos --out data/eval/detection/images --every 15 --limit 120
```

2. Label boxes in YOLO format under `data/eval/detection/labels/` (same stem as image). Classes: see `data/eval/detection/classes.txt` (`person`, `bicycle`, `car`, `motorcycle`, `bus`, `truck`).
3. Score against `yolov8n.pt`:

```bash
python tools/eval_detection.py --data data/eval/detection --weights yolov8n.pt
```

## 5. Journey completion and usability

1. Run 5–10 supervised mini-journeys (plan → walk → identify bus).
2. Fill `data/eval/journey/trial_sheet.csv`.
3. Report completion rate, wrong-boarding count, and mean SUS (0–100) if collected.

## Results table

Update [`evaluation_results.md`](evaluation_results.md) after each script writes JSON under `runs/eval/`.
