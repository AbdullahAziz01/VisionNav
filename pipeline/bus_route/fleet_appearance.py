"""Score bus crops against Islamabad CDA feeder liveries.

Reference fleet (user photos):
  * mint / lime-green CDA feeder electrics (Yutong-style)
  * solid blue Universal Higer feeders

Used to prefer OCR and announcements toward these buses at the stop without
training a new detector. Non-matching buses are never dropped — only ranked lower.
"""

from __future__ import annotations

import cv2
import numpy as np

# OpenCV HSV ranges calibrated on data/eval/fleet_refs/*.
# Green/mint CDA feeders peak ~H 55–95; blue Higers peak ~H 95–115.
_GREEN_LOWER = np.array([40, 45, 40], dtype=np.uint8)
_GREEN_UPPER = np.array([95, 255, 235], dtype=np.uint8)
_BLUE_LOWER = np.array([95, 50, 40], dtype=np.uint8)
_BLUE_UPPER = np.array([125, 255, 235], dtype=np.uint8)

# Fraction of body pixels needed to treat a crop as a fleet match.
FLEET_MATCH_THRESHOLD = 0.12

# How strongly fleet appearance boosts OCR target ranking vs bbox area.
FLEET_OCR_AREA_BOOST = 4.0


def _body_band(bgr: np.ndarray) -> np.ndarray:
    """Middle band of the crop — avoids sky, LED board, and road asphalt."""
    height, width = int(bgr.shape[0]), int(bgr.shape[1])
    y0 = int(height * 0.22)
    y1 = max(y0 + 1, int(height * 0.78))
    x0 = int(width * 0.12)
    x1 = max(x0 + 1, int(width * 0.88))
    return bgr[y0:y1, x0:x1]


def _mask_fraction(hsv: np.ndarray, lower: np.ndarray, upper: np.ndarray) -> float:
    if hsv.size == 0:
        return 0.0
    mask = cv2.inRange(hsv, lower, upper)
    return float(np.count_nonzero(mask)) / float(mask.size)


def score_fleet_bus(bgr: np.ndarray | None) -> float:
    """Return 0..1 fleet-livery score for a BGR bus crop."""
    if bgr is None or not isinstance(bgr, np.ndarray) or bgr.ndim < 2 or bgr.size == 0:
        return 0.0
    if bgr.shape[0] < 20 or bgr.shape[1] < 40:
        return 0.0
    body = _body_band(bgr)
    if body.size == 0:
        return 0.0
    hsv = cv2.cvtColor(body, cv2.COLOR_BGR2HSV)
    green = _mask_fraction(hsv, _GREEN_LOWER, _GREEN_UPPER)
    blue = _mask_fraction(hsv, _BLUE_LOWER, _BLUE_UPPER)
    # Soft-cap so a clean livery lands near 1.0 without needing 100% coverage.
    raw = max(green, blue)
    return float(min(1.0, raw / 0.35))


def is_fleet_match(score: float, threshold: float = FLEET_MATCH_THRESHOLD) -> bool:
    return score >= threshold


def ocr_rank_key(area: float, fleet_score: float) -> float:
    """Higher is better OCR target: area boosted by fleet appearance."""
    return float(area) * (1.0 + FLEET_OCR_AREA_BOOST * float(fleet_score))
