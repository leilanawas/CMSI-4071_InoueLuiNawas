import io
import os

os.environ["MOCK_MODE"] = "true"
os.environ["FORCE_MOCK_VISION"] = "true"
# Prevent gitignored backend/.env from enabling live vision during unit tests
os.environ["OPENAI_API_KEY"] = ""

from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.services.mock_store import MockStore, mock_store

get_settings.cache_clear()
client = TestClient(app)


def setup_function() -> None:
    get_settings.cache_clear()
    fresh = MockStore()
    mock_store.users = fresh.users
    mock_store.tokens = fresh.tokens
    mock_store.refrigerators = fresh.refrigerators
    mock_store.items = fresh.items
    mock_store.events = fresh.events
    mock_store.scan_sessions = fresh.scan_sessions
    mock_store.recognition_results = fresh.recognition_results


def _login() -> str:
    res = client.post("/api/auth/login", json={"email": "demo@stockd.app", "password": "demo1234"})
    assert res.status_code == 200
    return res.json()["access_token"]


def _tiny_png() -> bytes:
    # 1x1 PNG
    return (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\x0f\x00"
        b"\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
    )


def test_health_reports_vision_mock() -> None:
    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["vision_mock"] is True


def test_analyze_rejects_bad_type() -> None:
    token = _login()
    res = client.post(
        "/api/recognition/analyze",
        headers={"Authorization": f"Bearer {token}"},
        files={"file": ("notes.txt", io.BytesIO(b"not an image"), "text/plain")},
    )
    assert res.status_code == 400


def test_analyze_and_confirm_mock_vision() -> None:
    token = _login()
    headers = {"Authorization": f"Bearer {token}"}

    before = client.get("/api/inventory", headers=headers).json()
    before_count = len(before)

    analyze = client.post(
        "/api/recognition/analyze",
        headers=headers,
        files={"file": ("fridge.png", io.BytesIO(_tiny_png()), "image/png")},
    )
    assert analyze.status_code == 200
    body = analyze.json()
    assert body["mock"] is True
    assert body["provider"] == "deterministic_mock"
    assert "Mock recognition" in body["message"]
    assert len(body["detections"]) >= 2
    session_id = body["scan_session_id"]

    # Confirm only net-new adds; skip removals for this Phase-2-compat smoke test
    detections = body["detections"]
    for d in detections:
        d["accepted"] = d.get("role", "add") == "add"
        if d["accepted"]:
            d["name"] = d["name"] + " (reviewed)"

    expected_adds = sum(1 for d in detections if d["accepted"])

    confirm = client.post(
        "/api/recognition/confirm",
        headers=headers,
        json={
            "scan_session_id": session_id,
            "detections": detections,
            "removals": [
                {"item_id": r["item_id"], "accepted": False} for r in body.get("to_remove", [])
            ],
        },
    )
    assert confirm.status_code == 200
    confirmed = confirm.json()
    assert len(confirmed["added"]) == expected_adds
    assert confirmed.get("removed", []) == []

    after = client.get("/api/inventory", headers=headers).json()
    assert len(after) == before_count + len(confirmed["added"])

    # Inventory must not grow until confirm — already confirmed once; re-confirm fails
    again = client.post(
        "/api/recognition/confirm",
        headers=headers,
        json={"scan_session_id": session_id, "detections": detections, "removals": []},
    )
    assert again.status_code == 400
