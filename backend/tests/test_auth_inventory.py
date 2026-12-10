import os

# Force mock mode for unit tests
os.environ["MOCK_MODE"] = "true"

from fastapi.testclient import TestClient

from app.main import app
from app.services.mock_store import MockStore, mock_store


client = TestClient(app)


def setup_function() -> None:
    # Reset shared mock store between tests
    fresh = MockStore()
    mock_store.users = fresh.users
    mock_store.tokens = fresh.tokens
    mock_store.refrigerators = fresh.refrigerators
    mock_store.items = fresh.items
    mock_store.events = fresh.events
    mock_store.scan_sessions = fresh.scan_sessions
    mock_store.recognition_results = fresh.recognition_results


def test_health_reports_mock_mode() -> None:
    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["mock_mode"] is True
    assert "vision_mock" in body


def test_login_demo_user() -> None:
    res = client.post("/api/auth/login", json={"email": "demo@stockd.app", "password": "demo1234"})
    assert res.status_code == 200
    data = res.json()
    assert data["mock"] is True
    assert data["access_token"].startswith("mock-token-")
    assert data["user"]["email"] == "demo@stockd.app"


def test_inventory_crud_flow() -> None:
    login = client.post("/api/auth/login", json={"email": "demo@stockd.app", "password": "demo1234"})
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    listed = client.get("/api/inventory", headers=headers)
    assert listed.status_code == 200
    assert len(listed.json()) >= 1

    created = client.post(
        "/api/inventory",
        headers=headers,
        json={
            "name": "Blueberries",
            "quantity": 1,
            "unit": "pint",
            "category": "produce",
            "expires_on": "2099-01-01",
            "location": "crisper",
        },
    )
    assert created.status_code == 201
    item_id = created.json()["id"]

    updated = client.patch(
        f"/api/inventory/{item_id}",
        headers=headers,
        json={"quantity": 2},
    )
    assert updated.status_code == 200
    assert updated.json()["quantity"] == 2

    deleted = client.delete(f"/api/inventory/{item_id}", headers=headers)
    assert deleted.status_code == 204

    dash = client.get("/api/dashboard", headers=headers)
    assert dash.status_code == 200
    stats = dash.json()
    assert "total_items" in stats
    assert "expiring_soon" in stats
