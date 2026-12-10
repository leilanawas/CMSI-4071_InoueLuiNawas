"""CaptureProvider — Phase 2 phone/browser; Phase 5 Raspberry Pi swap.

Phase 2 capture happens in the browser (MediaDevices / file input with
capture=environment). Uploaded bytes are handed to RecognitionProvider via
POST /api/recognition/analyze. A future Pi client uploads frames to the same
endpoint without changing inventory or recipe code.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class CaptureResult:
    image_bytes: bytes | None
    source: str
    message: str


class CaptureProvider(ABC):
    @abstractmethod
    async def capture(self) -> CaptureResult:
        raise NotImplementedError


class BrowserUploadCaptureProvider(CaptureProvider):
    """Documents the Phase 2 path: client captures, API receives multipart upload."""

    async def capture(self) -> CaptureResult:
        return CaptureResult(
            image_bytes=None,
            source="browser_upload",
            message=(
                "Phase 2 capture is client-side (phone/browser). "
                "POST image bytes to /api/recognition/analyze."
            ),
        )


class StubCaptureProvider(CaptureProvider):
    async def capture(self) -> CaptureResult:
        return CaptureResult(
            image_bytes=None,
            source="stub",
            message="No local server-side camera. Use browser upload or a future Pi client.",
        )


def get_capture_provider() -> CaptureProvider:
    return BrowserUploadCaptureProvider()
