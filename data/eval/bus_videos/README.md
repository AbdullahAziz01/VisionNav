# Bus evaluation videos

Place your recorded MP4 files here (gitignored):

- `bus_01.mp4`
- `bus_02.mp4`

Then edit [`manifest.csv`](manifest.csv) with the ground-truth route and direction for each clip.

Example:

```csv
video,true_route,true_direction,notes
bus_01.mp4,FR-07,toward PIMS,daylight; board readable
bus_02.mp4,Green Line,toward Peshawar Mor,sign partially occluded
```

Replay:

```bash
python tools/replay_bus_video.py data/eval/bus_videos/bus_01.mp4 --api http://192.168.100.26:8000 --output runs/bus_video_tests
python tools/eval_bus_recognition.py --manifest data/eval/bus_videos/manifest.csv --results-dir runs/bus_video_tests
```
