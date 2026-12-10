"""Unit tests for Phase 5 client helpers — no camera / no network."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import cv2  # noqa: E402

from capture import FileCapture, encode_jpeg  # noqa: E402
from client import auto_confirm_payload  # noqa: E402
from motion import frame_changed, is_too_dark  # noqa: E402


def test_dark_frame_rejected() -> None:
    black = np.zeros((40, 40, 3), dtype=np.uint8)
    lit = np.full((40, 40, 3), 120, dtype=np.uint8)
    assert is_too_dark(black) is True
    assert is_too_dark(lit) is False


def test_frame_changed_detects_difference() -> None:
    a = np.zeros((40, 40, 3), dtype=np.uint8)
    b = a.copy()
    b[10:30, 10:30] = 255
    changed, score = frame_changed(a, b, threshold=5.0, min_area_ratio=0.01)
    assert changed is True
    assert score > 0

    same, score2 = frame_changed(a, a.copy(), threshold=5.0)
    assert same is False
    assert score2 == 0.0


def test_file_capture_encodes_jpeg(tmp_path: Path) -> None:
    path = tmp_path / "tiny.png"
    frame = np.zeros((8, 8, 3), dtype=np.uint8)
    frame[:] = (10, 20, 30)
    assert cv2.imwrite(str(path), frame)
    jpeg = FileCapture(path).grab_jpeg()
    assert jpeg[:2] == b"\xff\xd8"


def test_encode_jpeg_roundtrip() -> None:
    frame = np.zeros((16, 16, 3), dtype=np.uint8)
    frame[:] = (20, 80, 160)
    data = encode_jpeg(frame, quality=85)
    assert data[:2] == b"\xff\xd8"
    assert len(data) > 20


def test_auto_confirm_payload_roles() -> None:
    analysis = {
        "detections": [
            {
                "id": "1",
                "name": "Apple",
                "category": "produce",
                "quantity": 1,
                "unit": "each",
                "role": "add",
            },
            {
                "id": "2",
                "name": "Spinach",
                "category": "produce",
                "quantity": 1,
                "unit": "bag",
                "role": "matched",
            },
        ],
        "to_remove": [
            {
                "item_id": "11111111-1111-1111-1111-111111111111",
                "name": "Oat Milk",
                "quantity": 1,
                "unit": "carton",
            }
        ],
    }
    detections, removals = auto_confirm_payload(analysis)
    assert detections[0]["accepted"] is True
    assert detections[1]["accepted"] is False
    assert len(removals) == 1
    assert removals[0]["accepted"] is True


def test_auto_confirm_skips_empty_scene_mass_remove() -> None:
    analysis = {
        "detections": [],
        "to_remove": [
            {"item_id": f"id-{i}", "name": f"Item{i}", "quantity": 1, "unit": "each"}
            for i in range(5)
        ],
    }
    detections, removals = auto_confirm_payload(analysis)
    assert detections == []
    assert removals == []


def test_picamera_requires_library_or_opens() -> None:
    from capture import CaptureError, Picamera2Capture, picamera2_available

    if picamera2_available():
        # On a real Pi with a camera this may open; we only assert constructible.
        cam = Picamera2Capture()
        cam.close()
    else:
        with pytest.raises(CaptureError, match="picamera2"):
            Picamera2Capture()
