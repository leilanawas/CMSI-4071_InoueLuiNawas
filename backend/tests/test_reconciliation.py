"""Unit tests for Phase 3 before/after reconciliation."""

import io
import os
from uuid import uuid4

os.environ["MOCK_MODE"] = "true"
os.environ["FORCE_MOCK_VISION"] = "true"
os.environ["OPENAI_API_KEY"] = ""

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.models.schemas import InventoryItemOut, ItemCategory
from app.providers.recognition import RecognizedItem
from app.providers.reconciliation import (
    DefaultInventoryReconciliationService,
    normalize_label,
)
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


def _item(name: str, category: ItemCategory = ItemCategory.other) -> InventoryItemOut:
    fridge = uuid4()
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    return InventoryItemOut(
        id=uuid4(),
        refrigerator_id=fridge,
        name=name,
        quantity=1,
        unit="each",
        category=category,
        expires_on=None,
        location="fridge",
        notes=None,
        created_at=now,
        updated_at=now,
    )


def _label(name: str, category: ItemCategory = ItemCategory.other) -> RecognizedItem:
    return RecognizedItem(name=name, category=category, quantity=1, unit="each", confidence=0.9)


@pytest.mark.asyncio
async def test_normalize_and_plan_add_remove_unchanged() -> None:
    assert normalize_label("Greek Yogurt!") == normalize_label("greek yogurt")
    assert normalize_label("Apples") == normalize_label("apple")

    before = [
        _item("Spinach", ItemCategory.produce),
        _item("Oat Milk", ItemCategory.beverages),
        _item("Chicken Breast", ItemCategory.meat),
    ]
    after = [
        _label("spinach", ItemCategory.produce),
        _label("Banana", ItemCategory.produce),
        _label("Eggs", ItemCategory.dairy),
    ]

    plan = await DefaultInventoryReconciliationService().plan(before, after)
    assert len(plan.unchanged) == 1
    assert plan.unchanged[0].name == "Spinach"
    assert {a.item.name for a in plan.to_add} == {"Banana", "Eggs"}
    assert {r.name for r in plan.to_remove} == {"Oat Milk", "Chicken Breast"}


def _login() -> str:
    res = client.post("/api/auth/login", json={"email": "demo@stockd.app", "password": "demo1234"})
    assert res.status_code == 200
    return res.json()["access_token"]


def _tiny_png() -> bytes:
    return (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\x0f\x00"
        b"\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
    )


def test_analyze_returns_reconciliation_plan() -> None:
    token = _login()
    headers = {"Authorization": f"Bearer {token}"}
    analyze = client.post(
        "/api/recognition/analyze",
        headers=headers,
        files={"file": ("fridge.png", io.BytesIO(_tiny_png()), "image/png")},
    )
    assert analyze.status_code == 200
    body = analyze.json()
    assert "to_remove" in body
    assert "unchanged" in body
    assert "reconciliation_message" in body
    assert body["reconciliation_message"].startswith("Before/after reconciliation")
    # Seed inventory has 5 items; mock detections overlap some names
    assert isinstance(body["to_remove"], list)
    assert isinstance(body["unchanged"], list)
    roles = {d["role"] for d in body["detections"]}
    assert roles <= {"add", "matched"}


def test_confirm_applies_adds_and_removes() -> None:
    token = _login()
    headers = {"Authorization": f"Bearer {token}"}

    before = client.get("/api/inventory", headers=headers).json()
    before_ids = {i["id"] for i in before}
    before_count = len(before)

    analyze = client.post(
        "/api/recognition/analyze",
        headers=headers,
        files={"file": ("fridge.png", io.BytesIO(_tiny_png()), "image/png")},
    )
    assert analyze.status_code == 200
    body = analyze.json()
    session_id = body["scan_session_id"]

    # Accept all proposed adds; accept first removal only (if any)
    detections = body["detections"]
    for d in detections:
        if d["role"] == "add":
            d["accepted"] = True
        else:
            d["accepted"] = False

    removals = body["to_remove"]
    for i, r in enumerate(removals):
        r["accepted"] = i == 0

    expected_adds = sum(1 for d in detections if d["accepted"] and d["role"] == "add")
    expected_removes = sum(1 for r in removals if r["accepted"])

    confirm = client.post(
        "/api/recognition/confirm",
        headers=headers,
        json={
            "scan_session_id": session_id,
            "detections": detections,
            "removals": [
                {"item_id": r["item_id"], "accepted": r["accepted"]} for r in removals
            ],
        },
    )
    assert confirm.status_code == 200
    confirmed = confirm.json()
    assert len(confirmed["added"]) == expected_adds
    assert len(confirmed["removed"]) == expected_removes

    after = client.get("/api/inventory", headers=headers).json()
    assert len(after) == before_count + expected_adds - expected_removes

    if expected_removes:
        removed_id = confirmed["removed"][0]["id"]
        assert removed_id in before_ids
        assert removed_id not in {i["id"] for i in after}
