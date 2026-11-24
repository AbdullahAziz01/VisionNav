# VisionNav evaluation results

Auto-refreshed by `python tools/update_evaluation_results.py`.
Collection steps: [`evaluation_protocol.md`](evaluation_protocol.md).

| Metric | Result | Source |
| --- | --- | --- |
| Detection precision | Awaiting | `runs/eval/detection_metrics.json` |
| Detection recall | Awaiting | `runs/eval/detection_metrics.json` |
| Detection F1 | Awaiting | `runs/eval/detection_metrics.json` |
| mAP @ IoU 0.50 | Awaiting | `runs/eval/detection_metrics.json` |
| mAP @ IoU 0.50–0.95 | Awaiting | `runs/eval/detection_metrics.json` |
| Bus-route recognition rate | 1.0000 | `runs/eval/bus_recognition_summary.json` |
| Correct route and direction confirmation rate | 1.0000 | `runs/eval/bus_recognition_summary.json` |
| Depth MAE (m) | Awaiting physical reference measurements | `runs/eval/depth_metrics.json` |
| Depth RMSE (m) | Awaiting physical reference measurements | `runs/eval/depth_metrics.json` |
| Depth AbsRel | Awaiting physical reference measurements | `runs/eval/depth_metrics.json` |
| Median response time (ms) | 1120.2 ms | `runs/eval/latency_summary.json` |
| 95th percentile response time (ms) | 3585.5 ms | `runs/eval/latency_summary.json` |
| Journey completion rate | Awaiting supervised journey trials | `data/eval/journey/trial_sheet.csv` |
| Usability (SUS / notes) | Awaiting supervised journey trials | `data/eval/journey/trial_sheet.csv` |

## Raw summaries

- `runs/eval/detection_metrics.json` — missing
- `runs/eval/bus_recognition_summary.json` — present
- `runs/eval/depth_metrics.json` — missing
- `runs/eval/latency_summary.json` — present
