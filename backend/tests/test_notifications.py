import os

os.environ["MOCK_MODE"] = "true"
os.environ["FORCE_MOCK_VISION"] = "true"
os.environ["OPENAI_API_KEY"] = ""
os.environ["PUSH_AUTO_ENABLED"] = "false"

from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.models.schemas import UserOut
from app.services import push as push_service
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
    mock_store.notification_reads = fresh.notification_reads
    mock_store.push_subscriptions = fresh.push_subscriptions
    mock_store.push_last_fingerprint = fresh.push_last_fingerprint
    mock_store.notification_prefs = fresh.notification_prefs


def _login() -> str:
    res = client.post("/api/auth/login", json={"email": "demo@stockd.app", "password": "demo1234"})
    assert res.status_code == 200
    return res.json()["access_token"]


def test_list_notifications_includes_expiry_alerts() -> None:
    token = _login()
    res = client.get("/api/notifications", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200
    body = res.json()
    assert body["unread_count"] >= 1
    kinds = {n["kind"] for n in body["notifications"]}
    # Seed inventory has expired oat milk + expiring chicken/spinach
    assert "expired" in kinds or "expiring" in kinds
    assert any(n["kind"] in {"expired", "expiring", "tip", "activity"} for n in body["notifications"])


def test_mark_read_and_read_all() -> None:
    token = _login()
    headers = {"Authorization": f"Bearer {token}"}
    listing = client.get("/api/notifications", headers=headers).json()
    assert listing["notifications"]
    first_id = listing["notifications"][0]["id"]
    unread_before = listing["unread_count"]

    one = client.post(f"/api/notifications/{first_id}/read", headers=headers)
    assert one.status_code == 200
    assert one.json()["read"] is True

    mid = client.get("/api/notifications", headers=headers).json()
    assert mid["unread_count"] == unread_before - 1

    all_res = client.post("/api/notifications/read-all", headers=headers)
    assert all_res.status_code == 200
    assert all_res.json()["unread_count"] == 0


def test_notification_prefs_change_window() -> None:
    token = _login()
    headers = {"Authorization": f"Bearer {token}"}

    default = client.get("/api/notifications/prefs", headers=headers)
    assert default.status_code == 200
    assert default.json()["notify_days_before"] == 3
    assert default.json()["notify_expired"] is True

    # Only day-of + skip expired → seed oat milk (expired) hidden; leftovers today still shows
    updated = client.put(
        "/api/notifications/prefs",
        headers=headers,
        json={"notify_days_before": 0, "notify_expired": False},
    )
    assert updated.status_code == 200
    assert updated.json()["notify_days_before"] == 0
    assert updated.json()["notify_expired"] is False

    listing = client.get("/api/notifications", headers=headers).json()
    kinds = {n["kind"] for n in listing["notifications"]}
    assert "expired" not in kinds
    assert any(n["kind"] == "expiring" for n in listing["notifications"])


def test_auto_push_dedupes_same_alert_set(monkeypatch) -> None:
    os.environ["PUSH_AUTO_ENABLED"] = "true"
    os.environ["VAPID_PUBLIC_KEY"] = "BAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    os.environ["VAPID_PRIVATE_KEY"] = "dummy"
    get_settings.cache_clear()
    settings = get_settings()

    user = UserOut(id="mock-user-001", email="demo@stockd.app", display_name="Demo")
    token = "mock-token-mock-user-001"
    mock_store.save_push_subscription(
        user.id,
        {
            "endpoint": "https://example.com/push/test",
            "keys": {"p256dh": "x", "auth": "y"},
        },
    )

    calls = {"n": 0}

    def fake_deliver(settings, user, title, body):
        calls["n"] += 1
        from app.models.schemas import PushSendOut

        return PushSendOut(sent=1, failed=0, message=title)

    monkeypatch.setattr(push_service, "_deliver_push", fake_deliver)
    monkeypatch.setattr(push_service, "_vapid_private", lambda raw, cls: object())

    first = push_service.maybe_auto_push_user(settings, user, token)
    second = push_service.maybe_auto_push_user(settings, user, token)
    assert first is not None and first.sent == 1
    assert second is None
    assert calls["n"] == 1

    os.environ["PUSH_AUTO_ENABLED"] = "false"
    get_settings.cache_clear()
