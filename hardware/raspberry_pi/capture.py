"""Frame capture backends for Stockd Phase 5.

- WebcamCapture: OpenCV USB / laptop camera (works on Pi with a USB cam)
- FileCapture: still image (CI / no-camera dry runs)
- Picamera2Capture: Raspberry Pi Camera Module (CSI) via picamera2
"""

from __future__ import annotations

import glob
import sys
from abc import ABC, abstractmethod
from pathlib import Path

import cv2
import numpy as np


class CaptureError(RuntimeError):
    pass


class CaptureProvider(ABC):
    @abstractmethod
    def grab_jpeg(self, quality: int = 90) -> bytes:
        raise NotImplementedError

    def grab_bgr(self) -> np.ndarray:
        """Optional BGR frame for motion detection. Default: decode JPEG."""
        data = self.grab_jpeg()
        arr = np.frombuffer(data, dtype=np.uint8)
        frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if frame is None:
            raise CaptureError("Failed to decode JPEG for BGR frame")
        return frame

    def close(self) -> None:
        return None

    def __enter__(self) -> CaptureProvider:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()


def encode_jpeg(frame: np.ndarray, quality: int = 90) -> bytes:
    ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if not ok:
        raise CaptureError("Failed to encode JPEG")
    return bytes(buf)


def list_video_devices() -> list[str]:
    """Best-effort list of /dev/video* paths (Linux / Raspberry Pi OS)."""
    return sorted(glob.glob("/dev/video*"))


def picamera2_available() -> bool:
    try:
        import picamera2  # noqa: F401

        return True
    except Exception:
        return False


class WebcamCapture(CaptureProvider):
    """OpenCV VideoCapture — laptop webcam or USB cam on a Pi."""

    def __init__(self, device_index: int = 0, warmup_frames: int = 8) -> None:
        # Prefer V4L2 on Linux/Pi — more reliable than the default backend.
        if sys.platform.startswith("linux"):
            self.cap = cv2.VideoCapture(device_index, cv2.CAP_V4L2)
        else:
            self.cap = cv2.VideoCapture(device_index)

        if not self.cap.isOpened():
            # Retry without forcing backend
            self.cap = cv2.VideoCapture(device_index)

        if not self.cap.isOpened():
            devices = list_video_devices()
            hint = (
                f" Found devices: {', '.join(devices)}."
                if devices
                else " No /dev/video* devices found."
            )
            raise CaptureError(
                f"Cannot open camera index {device_index}.{hint} "
                "Try --camera 0/1, --picamera for a CSI Camera Module, "
                "or --image path/to.jpg for a dry run."
            )

        # Reasonable still size for fridge photos (recognition API)
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)

        for _ in range(max(0, warmup_frames)):
            self.cap.read()

    def grab_jpeg(self, quality: int = 90) -> bytes:
        return encode_jpeg(self.grab_bgr(), quality=quality)

    def grab_bgr(self) -> np.ndarray:
        ok, frame = self.cap.read()
        if not ok or frame is None:
            raise CaptureError("Failed to read frame from camera")
        return frame

    def close(self) -> None:
        if self.cap is not None:
            self.cap.release()
            self.cap = None


class FileCapture(CaptureProvider):
    """Still-image capture for tests and headless demos."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        if not self.path.is_file():
            raise CaptureError(f"Image not found: {self.path}")

    def grab_jpeg(self, quality: int = 90) -> bytes:
        data = self.path.read_bytes()
        arr = np.frombuffer(data, dtype=np.uint8)
        frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if frame is None:
            return data
        return encode_jpeg(frame, quality=quality)


class Picamera2Capture(CaptureProvider):
    """Raspberry Pi Camera Module via Picamera2 (CSI ribbon camera)."""

    def __init__(self, warmup_frames: int = 4) -> None:
        try:
            from picamera2 import Picamera2
        except ImportError as exc:
            raise CaptureError(
                "picamera2 is not installed. On Raspberry Pi OS run:\n"
                "  sudo apt update && sudo apt install -y python3-picamera2\n"
                "  # or inside the venv (Bookworm):\n"
                "  pip install picamera2\n"
                "Then: python client.py --picamera --dry-run"
            ) from exc

        self._picam = Picamera2()
        config = self._picam.create_still_configuration(
            main={"size": (1280, 720), "format": "RGB888"}
        )
        self._picam.configure(config)
        self._picam.start()
        # Discard a few frames while AE/AWB settle
        for _ in range(max(0, warmup_frames)):
            self._picam.capture_array()

    def grab_bgr(self) -> np.ndarray:
        rgb = self._picam.capture_array()
        if rgb is None:
            raise CaptureError("Picamera2 returned an empty frame")
        # Picamera2 gives RGB; OpenCV encode expects BGR
        if rgb.ndim == 3 and rgb.shape[2] == 3:
            return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        return rgb

    def grab_jpeg(self, quality: int = 90) -> bytes:
        return encode_jpeg(self.grab_bgr(), quality=quality)

    def close(self) -> None:
        try:
            self._picam.stop()
        except Exception:
            pass
        try:
            self._picam.close()
        except Exception:
            pass
