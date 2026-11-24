"""Attach a stable Metrobus route to a detected bus. OCR failures stay local."""

from __future__ import annotations

import math
import re

import numpy as np

from pipeline.bus_route.fleet_appearance import (
    FLEET_MATCH_THRESHOLD,
    is_fleet_match,
    ocr_rank_key,
    score_fleet_bus,
)
from pipeline.bus_route.ocr_reader import BusOcrReader, OcrText
from pipeline.bus_route.route_matcher import (
    RouteMatch,
    RouteStabilityTracker,
    interpret_ocr_evidence,
)

_OCR_INTERVAL_FRAMES = 6
_MIN_CROP_WIDTH = 120
_MIN_CROP_HEIGHT = 40


def clamp_bbox(
    bbox_xyxy: tuple[float, float, float, float],
    width: int,
    height: int,
) -> tuple[int, int, int, int] | None:
    """Clamp a box to the frame. Return None when the overlap is empty."""
    x1, y1, x2, y2 = bbox_xyxy
    left = max(0, min(width, math.floor(float(x1))))
    top = max(0, min(height, math.floor(float(y1))))
    right = max(0, min(width, math.ceil(float(x2))))
    bottom = max(0, min(height, math.ceil(float(y2))))
    if right <= left or bottom <= top:
        return None
    return left, top, right, bottom


def crop_bus(
    frame_bgr: np.ndarray,
    bbox_xyxy: tuple[float, float, float, float],
    min_width: int = _MIN_CROP_WIDTH,
    min_height: int = _MIN_CROP_HEIGHT,
    *,
    expand_top_frac: float = 0.0,
) -> np.ndarray | None:
    """Return a clamped bus crop, or None when it is empty or too small."""
    if frame_bgr is None or frame_bgr.ndim < 2 or frame_bgr.size == 0:
        return None
    height, width = int(frame_bgr.shape[0]), int(frame_bgr.shape[1])
    x1, y1, x2, y2 = bbox_xyxy
    box_h = max(1.0, float(y2) - float(y1))
    if expand_top_frac > 0:
        y1 = float(y1) - expand_top_frac * box_h
    clamped = clamp_bbox((x1, y1, x2, y2), width, height)
    if clamped is None:
        return None
    left, top, right, bottom = clamped
    if (right - left) < min_width or (bottom - top) < min_height:
        return None
    return np.ascontiguousarray(frame_bgr[top:bottom, left:right])


def crop_bus_sign_band(bus_crop: np.ndarray, band_frac: float = 0.42) -> np.ndarray | None:
    """Keep the upper band of a bus crop where rear LED boards usually sit."""
    if bus_crop is None or bus_crop.ndim < 2 or bus_crop.size == 0:
        return None
    height = int(bus_crop.shape[0])
    band = max(_MIN_CROP_HEIGHT, int(height * band_frac))
    return np.ascontiguousarray(bus_crop[:band, :])


def repair_led_ocr_text(text: str) -> list[str]:
    """Expand night-LED OCR garbles into plausible route/destination strings.

    EasyOCR often reads red LED boards as near-misses (FR-10 → TI6/FI6, B-17 → L17).
    Destination phrases like \"BARAKAHU STOP\" are left alone.
    """
    raw = (text or "").strip()
    if not raw:
        return []
    upper = raw.upper()
    compact = upper.replace(" ", "").replace("-", "")
    # Only rewrite short board-like tokens / known LED confusions — not full phrases.
    looks_like_board = bool(
        re.search(r"(?:FRG|EXP|FR|TI6|FI6|T16|F16|INO|LI7|L17|C17|BI7)", upper)
        or re.fullmatch(r"[A-Z]{0,3}\d{1,3}[A-Z]{0,2}", compact)
    )
    if not looks_like_board:
        return []

    variants = {upper}
    if " " in upper or "-" in upper:
        variants.add(upper.replace(" ", ""))
    replacements = (
        ("TI6", "FR10"),
        ("T16", "FR10"),
        ("FI6", "FR10"),
        ("F16", "FR10"),
        ("INO", "FR10"),
        ("FR07", "FR7"),
        ("FR-07", "FR-7"),
        ("FR 07", "FR 7"),
        ("LI7", "B17"),
        ("L17", "B17"),
        ("C17", "B17"),
        ("BI7", "B17"),
        ("8-17", "B-17"),
        ("8 17", "B 17"),
    )
    for src, dst in replacements:
        if src in upper:
            variants.add(upper.replace(src, dst))
        src_c = src.replace(" ", "").replace("-", "")
        dst_c = dst.replace(" ", "").replace("-", "")
        if src_c and src_c in compact:
            variants.add(compact.replace(src_c, dst_c))
    extra: set[str] = set()
    for item in list(variants):
        item_c = item.replace(" ", "").replace("-", "")
        if item_c.startswith("FR") and len(item_c) >= 3:
            digits = "".join(ch for ch in item_c[2:] if ch.isdigit())
            suffix = "".join(ch for ch in item_c[2:] if ch.isalpha())
            if digits:
                extra.add(f"FR-{digits}{suffix}")
                extra.add(f"FR {digits}{suffix}")
        if re.fullmatch(r"B\d{1,2}", item_c):
            digits = item_c[1:]
            extra.add(f"B-{digits}")
            extra.add(f"B {digits}")
    variants.update(extra)
    return [v for v in variants if v]


def _box_area(bbox_xyxy) -> float:
    try:
        x1, y1, x2, y2 = bbox_xyxy
        return max(0.0, float(x2) - float(x1)) * max(0.0, float(y2) - float(y1))
    except (TypeError, ValueError):
        return -1.0


def ocr_evidence_texts(items: list[OcrText], combined: str) -> list[str]:
    """Build matcher evidence from route-like OCR lines (codes + destinations).

    Body branding such as MARGALLA is dropped. LED near-miss strings are expanded
    via repair_led_ocr_text so FR/destination boards still match.
    """
    from pipeline.bus_route.ocr_reader import is_branding_noise, is_route_relevant_text

    texts: list[str] = []
    for item in items:
        raw = (item.text or "").strip()
        if not raw or is_branding_noise(raw):
            continue
        texts.append(raw)
    if combined and combined.strip() and not is_branding_noise(combined):
        if combined not in texts:
            texts.append(combined)

    # Prefer clearly route-relevant lines when any exist.
    relevant = [text for text in texts if is_route_relevant_text(text)]
    if relevant:
        texts = relevant

    repaired: list[str] = []
    for text in list(texts):
        repaired.extend(repair_led_ocr_text(text))
    for text in repaired:
        if text and text not in texts and not is_branding_noise(text):
            texts.append(text)
    return texts


def select_route_match(items: list[OcrText], combined: str) -> RouteMatch | None:
    """Apply the production route rules to one bus crop. Ambiguity returns None."""
    return interpret_ocr_evidence(ocr_evidence_texts(items, combined)).match


def _clear_route_fields(obj) -> None:
    obj.route_line = None
    obj.route_code = None
    obj.route_destination = None
    obj.route_direction = None
    obj.route_confidence = None
    obj.route_is_stable = False
    obj.route_tts_message = None


def _stamp_fleet_score(frame_bgr: np.ndarray, obj) -> float:
    """Score and attach fleet livery fields; return the 0..1 score."""
    crop = crop_bus(frame_bgr, obj.bbox_xyxy)
    score = score_fleet_bus(crop)
    obj.fleet_score = float(score)
    obj.fleet_match = is_fleet_match(score, FLEET_MATCH_THRESHOLD)
    return score


class BusRouteIdentifier:
    """OCR at most one bus crop every few frames, and publish only a stable route."""

    def __init__(
        self,
        reader: BusOcrReader | None = None,
        tracker: RouteStabilityTracker | None = None,
        ocr_interval: int = _OCR_INTERVAL_FRAMES,
    ):
        self.reader = reader if reader is not None else BusOcrReader()
        self.tracker = tracker if tracker is not None else RouteStabilityTracker()
        self.ocr_interval = ocr_interval
        self._last_ocr_frame: dict[int, int] = {}

    def reset(self) -> None:
        """Clear route tracker and OCR schedule state across sessions."""
        self.tracker.reset()
        self._last_ocr_frame.clear()

    def apply(self, frame_bgr: np.ndarray, objects: list, frame_index: int) -> None:
        """Update route fields on `objects`. An OCR failure does not stop the frame."""
        try:
            self._apply(frame_bgr, objects, frame_index)
        except Exception:
            return

    def _apply(self, frame_bgr: np.ndarray, objects: list, frame_index: int) -> None:
        buses = [obj for obj in objects if getattr(obj, "class_name", "") == "bus"]
        # Night rear boards are often labelled truck just above/below the bus score.
        # If no bus box exists, still OCR the largest truck crop so route reading can run.
        if not buses:
            buses = [obj for obj in objects if getattr(obj, "class_name", "") == "truck"]
        live_ids = {obj.track_id for obj in buses}
        self.tracker.clear_inactive(active_track_ids=live_ids)
        for track_id in list(self._last_ocr_frame):
            if track_id not in live_ids:
                del self._last_ocr_frame[track_id]

        # Prefer CDA green/mint and blue Higer liveries for OCR when several buses
        # are visible at the stop; area still matters so a huge non-fleet bus can win.
        for bus in buses:
            _stamp_fleet_score(frame_bgr, bus)
        target = max(
            buses,
            key=lambda obj: ocr_rank_key(
                _box_area(obj.bbox_xyxy),
                float(getattr(obj, "fleet_score", 0.0) or 0.0),
            ),
            default=None,
        )
        if target is not None and self._ocr_due(target.track_id, frame_index):
            self._read_bus(frame_bgr, target, frame_index)

        for obj in objects:
            _clear_route_fields(obj)
            if getattr(obj, "class_name", "") not in {"bus", "truck"}:
                obj.fleet_score = 0.0
                obj.fleet_match = False
        for bus in buses:
            stable = self.tracker.get_stable(bus.track_id)
            if stable is not None:
                self._assign(bus, stable)

    def _ocr_due(self, track_id: int, frame_index: int) -> bool:
        last = self._last_ocr_frame.get(track_id)
        if last is None:
            return True
        return frame_index - last >= self.ocr_interval

    def _read_bus(self, frame_bgr: np.ndarray, bus, frame_index: int) -> None:
        crop = crop_bus(frame_bgr, bus.bbox_xyxy, expand_top_frac=0.30)
        if crop is None:
            return
        self._last_ocr_frame[bus.track_id] = frame_index
        try:
            from pipeline.bus_route.ocr_reader import is_route_relevant_text

            items, combined = self.reader.text_candidates(crop)
            # Only scan the LED band when the full crop has no route-like text yet.
            has_route_signal = any(is_route_relevant_text(item.text) for item in items) or (
                bool(combined) and is_route_relevant_text(combined)
            )
            if not has_route_signal:
                sign = crop_bus_sign_band(crop)
                if sign is not None:
                    sign_items, sign_combined = self.reader.text_candidates(
                        sign, min_confidence=0.01
                    )
                    items = list(items) + list(sign_items)
                    if sign_combined:
                        combined = f"{combined} {sign_combined}".strip()
            match = select_route_match(items, combined)
            self.tracker.observe(bus.track_id, match)
        except Exception:
            return

    def _assign(self, bus, match: RouteMatch) -> None:
        bus.route_line = match.route_line
        bus.route_code = match.route_code
        bus.route_destination = match.route_destination
        bus.route_direction = match.direction_id
        bus.route_confidence = match.confidence
        bus.route_is_stable = True
        bus.route_tts_message = match.tts_message
