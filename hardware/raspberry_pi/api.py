"""HTTP helpers for the same Stockd recognition APIs the phone UI uses."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx


class StockdApiError(RuntimeError):
    pass


class StockdClient:
    def __init__(self, base_url: str, timeout: float = 60.0) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = httpx.Client(base_url=self.base_url, timeout=timeout)
        self.token: str | None = None

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> StockdClient:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def _headers(self) -> dict[str, str]:
        if not self.token:
            raise StockdApiError("Not logged in — call login() first")
        return {"Authorization": f"Bearer {self.token}"}

    def login(self, email: str, password: str) -> dict[str, Any]:
        res = self._client.post(
            "/api/auth/login",
            json={"email": email, "password": password},
        )
        if res.status_code >= 400:
            raise StockdApiError(f"Login failed ({res.status_code}): {res.text}")
        body = res.json()
        self.token = body["access_token"]
        return body

    def health(self) -> dict[str, Any]:
        res = self._client.get("/api/health")
        res.raise_for_status()
        return res.json()

    def analyze_image_bytes(
        self,
        data: bytes,
        filename: str = "capture.jpg",
        content_type: str = "image/jpeg",
    ) -> dict[str, Any]:
        res = self._client.post(
            "/api/recognition/analyze",
            headers=self._headers(),
            files={"file": (filename, data, content_type)},
        )
        if res.status_code >= 400:
            raise StockdApiError(f"Analyze failed ({res.status_code}): {res.text}")
        return res.json()

    def analyze_image_path(self, path: Path) -> dict[str, Any]:
        data = path.read_bytes()
        suffix = path.suffix.lower()
        content_type = {
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".png": "image/png",
            ".webp": "image/webp",
        }.get(suffix, "image/jpeg")
        return self.analyze_image_bytes(data, filename=path.name, content_type=content_type)

    def confirm(
        self,
        scan_session_id: str,
        detections: list[dict[str, Any]],
        removals: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        res = self._client.post(
            "/api/recognition/confirm",
            headers=self._headers(),
            json={
                "scan_session_id": scan_session_id,
                "detections": detections,
                "removals": removals or [],
            },
        )
        if res.status_code >= 400:
            raise StockdApiError(f"Confirm failed ({res.status_code}): {res.text}")
        return res.json()

    def list_inventory(self) -> list[dict[str, Any]]:
        res = self._client.get("/api/inventory", headers=self._headers())
        if res.status_code >= 400:
            raise StockdApiError(f"List inventory failed ({res.status_code}): {res.text}")
        return res.json()

    def create_item(self, payload: dict[str, Any]) -> dict[str, Any]:
        res = self._client.post("/api/inventory", headers=self._headers(), json=payload)
        if res.status_code >= 400:
            raise StockdApiError(f"Create item failed ({res.status_code}): {res.text}")
        return res.json()

    def update_item(self, item_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        res = self._client.patch(
            f"/api/inventory/{item_id}",
            headers=self._headers(),
            json=payload,
        )
        if res.status_code >= 400:
            raise StockdApiError(f"Update item failed ({res.status_code}): {res.text}")
        return res.json()

    def delete_item(self, item_id: str) -> None:
        res = self._client.delete(f"/api/inventory/{item_id}", headers=self._headers())
        if res.status_code >= 400:
            raise StockdApiError(f"Delete item failed ({res.status_code}): {res.text}")
