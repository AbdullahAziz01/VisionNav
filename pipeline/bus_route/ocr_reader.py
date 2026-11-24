"""Read destination text from a bus crop. EasyOCR loads only on the first call.

OCR is biased toward Metrobus / feeder route boards: route codes (FR, FRG, EXP)
and destination tokens — not body branding such as operator names.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np

_MIN_CONFIDENCE = 0.35

# Characters that appear on Islamabad route/destination LED boards.
_ROUTE_ALLOWLIST = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz- "

# Operator / body paint that is not a route signal.
_BRANDING_NOISE = frozenset(
    {
        "MARGALLA",
        "MRGALLA",
        "MARGALA",
        "DAEWOO",
        "YUTONG",
        "HINO",
        "ISUZU",
        "METROBUS",  # generic livery word; codes/destinations still carry the route
    }
)

_ROUTE_CODE_HINT = re.compile(
    r"(?<![A-Z0-9])(?:FRG|EXP|FR)(?![A-Z])",
    re.IGNORECASE,
)
_SECTOR_HINT = re.compile(
    r"(?<![A-Z0-9])(?:[A-Z]\s*-?\s*\d{1,2}[A-Z]?|\d{1,2}\s*-?\s*[A-Z])(?![A-Z0-9])",
    re.IGNORECASE,
)
# Common destination / corridor words from the CDA / feeder catalog.
_DESTINATION_HINTS = frozenset(
    {
        "PIMS",
        "FAIZABAD",
        "BARAKAHU",
        "TRAMRI",
        "KHANNA",
        "GOLRA",
        "TAXILA",
        "NUST",
        "SECRETARIAT",
        "CENTAURUS",
        "IJP",
        "ZERO",
        "POINT",
        "POLICE",
        "FOUNDATION",
        "HOSPITAL",
        "MASJID",
        "FAISAL",
        "BARI",
        "IMAM",
        "AIWAN",
        "SADDAR",
        "PESHAWAR",
        "MOR",
        "MORH",
        "STATION",
        "METRO",
        "GREEN",
        "ORANGE",
        "BLUE",
        "RED",
        "LINE",
        "TOWARD",
        "TOWARDS",
        "VIA",
    }
)


@dataclass(frozen=True)
class OcrText:
    text: str
    confidence: float
    bbox: tuple[tuple[float, float], ...]


def bgr_to_rgb(image_bgr: np.ndarray) -> np.ndarray:
    """Swap OpenCV BGR channels to RGB. Does not touch EasyOCR."""
    if image_bgr.ndim != 3 or image_bgr.shape[2] != 3:
        raise ValueError("Expected a BGR image with shape (H, W, 3)")
    return np.ascontiguousarray(image_bgr[:, :, ::-1])


def _as_bbox(raw_bbox) -> tuple[tuple[float, float], ...]:
    return tuple((float(point[0]), float(point[1])) for point in raw_bbox)


def _reading_order_key(item: OcrText) -> tuple[float, float]:
    if not item.bbox:
        return (0.0, 0.0)
    return (min(point[1] for point in item.bbox), min(point[0] for point in item.bbox))


def _compact_alnum(text: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (text or "").upper())


def is_branding_noise(text: str) -> bool:
    """True for operator/body words that should not drive route matching."""
    compact = _compact_alnum(text)
    if not compact:
        return True
    if compact in _BRANDING_NOISE:
        return True
    # Near-miss OCR of MARGALLA (MRGALLA, MARGALLA, etc.)
    if "MARGALL" in compact or compact.startswith("MRGALL"):
        return True
    return False


def is_route_relevant_text(text: str) -> bool:
    """Keep FR/EXP codes, sector tokens, and known destination words."""
    raw = (text or "").strip()
    if not raw or is_branding_noise(raw):
        return False
    upper = raw.upper()
    if _ROUTE_CODE_HINT.search(upper):
        return True
    if _SECTOR_HINT.search(upper):
        return True
    tokens = re.findall(r"[A-Z0-9]+", upper)
    if any(tok in _DESTINATION_HINTS for tok in tokens):
        return True
    # Short alphanumeric like "FR10", "B17", "G11"
    compact = _compact_alnum(upper)
    if re.fullmatch(r"(?:FRG|EXP|FR)\d{1,2}[A-Z]?", compact):
        return True
    if re.fullmatch(r"[A-Z]\d{1,2}[A-Z]?", compact):
        return True
    return False


def route_relevance_score(text: str) -> int:
    """Higher = more likely a route board reading (used for sorting)."""
    if not is_route_relevant_text(text):
        return 0
    upper = (text or "").upper()
    score = 1
    if _ROUTE_CODE_HINT.search(upper):
        score += 5
    if re.search(r"(?:FRG|EXP|FR)\s*-?\s*\d+", upper):
        score += 3
    if _SECTOR_HINT.search(upper):
        score += 2
    tokens = re.findall(r"[A-Z0-9]+", upper)
    score += sum(1 for tok in tokens if tok in _DESTINATION_HINTS)
    return score


class BusOcrReader:
    """EasyOCR wrapper focused on route codes and destination names."""

    def __init__(
        self,
        languages: tuple[str, ...] = ("en",),
        gpu: bool = False,
        min_confidence: float = _MIN_CONFIDENCE,
        allowlist: str = _ROUTE_ALLOWLIST,
        route_focus: bool = True,
    ):
        self._languages = list(languages)
        self._gpu = gpu
        self._min_confidence = min_confidence
        self._allowlist = allowlist
        self._route_focus = route_focus
        self._reader = None

    def _ensure_reader(self):
        if self._reader is None:
            import os
            from pathlib import Path
            import easyocr

            kwargs = {"gpu": self._gpu}
            cache_dir = os.environ.get("EASYOCR_MODULE_PATH")
            if cache_dir:
                m_dir = Path(cache_dir) / "model"
                m_dir.mkdir(parents=True, exist_ok=True)
                kwargs["model_storage_directory"] = str(m_dir)
                kwargs["user_network_directory"] = str(m_dir)

            self._reader = easyocr.Reader(self._languages, **kwargs)
        return self._reader

    def read_text(
        self,
        image_bgr: np.ndarray,
        *,
        min_confidence: float | None = None,
    ) -> list[OcrText]:
        """Return recognized lines at or above the confidence floor."""
        floor = self._min_confidence if min_confidence is None else float(min_confidence)
        rgb = bgr_to_rgb(image_bgr)
        reader = self._ensure_reader()
        # Constrain glyph set so EasyOCR prefers board characters over logos.
        raw_items = reader.readtext(rgb, allowlist=self._allowlist)
        kept: list[OcrText] = []
        for raw in raw_items:
            bbox, text, confidence = raw[0], raw[1], float(raw[2])
            cleaned = str(text).strip()
            if not cleaned or confidence < floor:
                continue
            if self._route_focus and is_branding_noise(cleaned):
                continue
            kept.append(
                OcrText(
                    text=cleaned,
                    confidence=confidence,
                    bbox=_as_bbox(bbox),
                )
            )
        return kept

    def text_candidates(
        self,
        image_bgr: np.ndarray,
        *,
        min_confidence: float | None = None,
    ) -> tuple[list[OcrText], str]:
        """Return route-focused OCR items and one joined evidence string."""
        items = self.read_text(image_bgr, min_confidence=min_confidence)
        if self._route_focus:
            relevant = [item for item in items if is_route_relevant_text(item.text)]
            # If nothing looks like a route yet (LED garble), keep non-branding
            # lines so LED-repair matching can still run.
            if relevant:
                items = relevant
            else:
                items = [item for item in items if not is_branding_noise(item.text)]
            items = sorted(
                items,
                key=lambda item: (
                    -route_relevance_score(item.text),
                    _reading_order_key(item),
                ),
            )
        else:
            items = sorted(items, key=_reading_order_key)
        combined = " ".join(item.text for item in items)
        return items, combined
