"""Fleet livery scoring against the user-provided CDA feeder reference photos."""

from __future__ import annotations

import unittest
from pathlib import Path

import cv2
import numpy as np

from pipeline.bus_route.fleet_appearance import (
    FLEET_MATCH_THRESHOLD,
    is_fleet_match,
    ocr_rank_key,
    score_fleet_bus,
)
from pipeline.bus_route.identifier import BusRouteIdentifier, _stamp_fleet_score
from pipeline.models import ObjectDistance

_REF_DIR = Path(__file__).resolve().parents[1] / "data" / "eval" / "fleet_refs"
_GREEN_REFS = (
    "green_bus_front.png",
    "green_bus_side.webp",
    "feeder_bus_side.webp",
    "cda_feeder_front.jpg",
)
_BLUE_REFS = ("blue_bus_front_side.jpg",)


def _load(name: str):
    path = _REF_DIR / name
    img = cv2.imread(str(path))
    if img is None:
        raise FileNotFoundError(path)
    return img


class FleetAppearanceTests(unittest.TestCase):
    def test_reference_green_and_blue_buses_score_as_fleet(self):
        for name in _GREEN_REFS + _BLUE_REFS:
            with self.subTest(name=name):
                score = score_fleet_bus(_load(name))
                self.assertGreaterEqual(
                    score,
                    FLEET_MATCH_THRESHOLD,
                    msg=f"{name} score={score:.3f}",
                )
                self.assertTrue(is_fleet_match(score))

    def test_neutral_crop_is_not_fleet(self):
        gray = np.full((180, 320, 3), 120, dtype=np.uint8)
        score = score_fleet_bus(gray)
        self.assertLess(score, FLEET_MATCH_THRESHOLD)

    def test_ocr_rank_prefers_fleet_over_larger_non_fleet(self):
        small_fleet = ocr_rank_key(area=20_000, fleet_score=0.8)
        large_other = ocr_rank_key(area=40_000, fleet_score=0.0)
        self.assertGreater(small_fleet, large_other)

    def test_identifier_ocrs_fleet_bus_before_larger_non_fleet(self):
        frame = np.zeros((240, 400, 3), dtype=np.uint8)
        # Non-fleet gray body on the left (larger box).
        frame[40:200, 20:220] = (120, 120, 120)
        # Mint-green CDA-like body on the right (smaller box).
        frame[60:180, 240:380] = (90, 180, 140)

        large = ObjectDistance(
            track_id=1,
            class_name="bus",
            confidence=0.9,
            bbox_xyxy=(20, 40, 220, 200),
            estimated_distance_m=12.0,
            raw_depth_value=12.0,
            is_metric=True,
            distance_label="12 m",
            depth_backend="test",
            tracking_backend="test",
        )
        fleet = ObjectDistance(
            track_id=2,
            class_name="bus",
            confidence=0.9,
            bbox_xyxy=(240, 60, 380, 180),
            estimated_distance_m=10.0,
            raw_depth_value=10.0,
            is_metric=True,
            distance_label="10 m",
            depth_backend="test",
            tracking_backend="test",
        )

        class FakeReader:
            def __init__(self):
                self.crops = []

            def text_candidates(self, crop, min_confidence=0.2):
                self.crops.append(crop.copy())
                return [], ""

        reader = FakeReader()
        BusRouteIdentifier(reader=reader, ocr_interval=1).apply(
            frame, [large, fleet], frame_index=1
        )
        self.assertGreaterEqual(len(reader.crops), 1)
        self.assertTrue(fleet.fleet_match)
        self.assertFalse(large.fleet_match)
        # Primary OCR crop is the greener fleet body, not the larger gray bus.
        self.assertGreater(
            float(reader.crops[0][:, :, 1].mean()),
            float(frame[40:200, 20:220, 1].mean()),
        )

    def test_stamp_sets_fields(self):
        frame = _load("cda_feeder_front.jpg")
        h, w = frame.shape[:2]
        obj = ObjectDistance(
            track_id=9,
            class_name="bus",
            confidence=0.9,
            bbox_xyxy=(0, 0, w, h),
            estimated_distance_m=8.0,
            raw_depth_value=8.0,
            is_metric=True,
            distance_label="8 m",
            depth_backend="test",
            tracking_backend="test",
        )
        score = _stamp_fleet_score(frame, obj)
        self.assertGreaterEqual(score, FLEET_MATCH_THRESHOLD)
        self.assertTrue(obj.fleet_match)
        self.assertAlmostEqual(obj.fleet_score, score)


if __name__ == "__main__":
    unittest.main()
