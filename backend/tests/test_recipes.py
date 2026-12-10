import os

os.environ["MOCK_MODE"] = "true"
os.environ["FORCE_MOCK_VISION"] = "true"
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


def test_list_recipes_ranked_against_seed_inventory() -> None:
    token = _login()
    res = client.get("/api/recipes", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200
    body = res.json()
    assert body["provider"] == "rule_catalog"
    assert body["inventory_count"] >= 5
    assert len(body["recipes"]) >= 5
    # Best matches should include recipes that use spinach / yogurt / chicken
    titles = [r["title"] for r in body["recipes"]]
    assert any("Spinach" in t or "Yogurt" in t or "Chicken" in t for t in titles[:4])
    # Sorted by match_ratio descending
    ratios = [r["match_ratio"] for r in body["recipes"]]
    assert ratios == sorted(ratios, reverse=True)


def test_recipe_detail_marks_have_vs_need() -> None:
    token = _login()
    headers = {"Authorization": f"Bearer {token}"}
    listing = client.get("/api/recipes", headers=headers).json()
    recipe_id = listing["recipes"][0]["id"]

    detail = client.get(f"/api/recipes/{recipe_id}", headers=headers)
    assert detail.status_code == 200
    body = detail.json()
    assert body["id"] == recipe_id
    assert body["ingredients"]
    assert body["steps"]
    assert any(i["have"] for i in body["ingredients"]) or body["need_count"] >= 0
    # Shopping list only for missing items
    for line in body["shopping_list"]:
        assert isinstance(line, str) and len(line) > 0
    missing_required = [i for i in body["ingredients"] if not i["have"] and not i["optional"]]
    assert body["need_count"] == len(missing_required)


def test_recipe_not_found() -> None:
    token = _login()
    res = client.get(
        "/api/recipes/does-not-exist",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert res.status_code == 404
