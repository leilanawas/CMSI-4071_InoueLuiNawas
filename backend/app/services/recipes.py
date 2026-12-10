"""Phase 4 recipe suggestions from current inventory.

Default: OpenAI chat completions when OPENAI_API_KEY is set (RECIPE_PROVIDER=auto).
Fallback: rule-based catalog with normalized name matching (works offline / mock).
"""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass
from threading import Lock

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.models.schemas import (
    InventoryItemOut,
    RecipeDetailOut,
    RecipeIngredientOut,
    RecipeListOut,
    RecipeSummaryOut,
    UserOut,
)
from app.providers.reconciliation import normalize_label
from app.services import inventory as inventory_service

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CatalogIngredient:
    name: str
    quantity: float = 1
    unit: str = "each"
    optional: bool = False


@dataclass(frozen=True)
class CatalogRecipe:
    id: str
    title: str
    description: str
    minutes: int
    tags: tuple[str, ...]
    ingredients: tuple[CatalogIngredient, ...]
    steps: tuple[str, ...]


# OpenAI-generated recipes cached so detail views work after listing.
_ai_recipe_lock = Lock()
_ai_recipes_by_id: dict[str, CatalogRecipe] = {}
# List-response cache: avoid calling OpenAI on every Recipes tab click.
_list_cache_lock = Lock()
_list_cache: dict[str, tuple[float, str, RecipeListOut]] = {}  # user_id → (expires, inv_key, out)
_LIST_CACHE_TTL_S = 300.0


def _inventory_fingerprint(items: list[InventoryItemOut]) -> str:
    parts = sorted(
        f"{it.name.strip().lower()}|{it.quantity:g}|{it.unit}" for it in items
    )
    return "|".join(parts)


# Practical household recipes that overlap the mock seed inventory + common scan items.
RECIPE_CATALOG: tuple[CatalogRecipe, ...] = (
    CatalogRecipe(
        id="spinach-yogurt-bowl",
        title="Spinach Yogurt Power Bowl",
        description="Creamy Greek yogurt base with wilted spinach — quick lunch from fridge staples.",
        minutes=15,
        tags=("lunch", "vegetarian", "quick"),
        ingredients=(
            CatalogIngredient("Greek Yogurt", 1, "cup"),
            CatalogIngredient("Spinach", 1, "bag"),
            CatalogIngredient("Banana", 1, "each", optional=True),
            CatalogIngredient("Honey", 1, "tbsp", optional=True),
        ),
        steps=(
            "Warm spinach in a pan until just wilted.",
            "Spoon Greek yogurt into a bowl and top with spinach.",
            "Add banana slices or a drizzle of honey if you have them.",
        ),
    ),
    CatalogRecipe(
        id="garlic-chicken-skillet",
        title="Garlic Chicken Skillet",
        description="Simple pan-seared chicken breast with whatever greens you have.",
        minutes=25,
        tags=("dinner", "protein"),
        ingredients=(
            CatalogIngredient("Chicken Breast", 1, "lb"),
            CatalogIngredient("Spinach", 0.5, "bag", optional=True),
            CatalogIngredient("Garlic", 2, "cloves", optional=True),
            CatalogIngredient("Olive Oil", 1, "tbsp", optional=True),
        ),
        steps=(
            "Season chicken and sear in a skillet until cooked through.",
            "Toss in spinach for the last minute until wilted.",
            "Finish with garlic if available; rest 3 minutes before slicing.",
        ),
    ),
    CatalogRecipe(
        id="leftover-pasta-bake",
        title="Leftover Pasta Refresh",
        description="Turn leftover pasta into a second dinner with dairy and greens.",
        minutes=20,
        tags=("dinner", "leftovers"),
        ingredients=(
            CatalogIngredient("Leftover Pasta", 1, "container"),
            CatalogIngredient("Greek Yogurt", 0.5, "cup", optional=True),
            CatalogIngredient("Spinach", 1, "handful", optional=True),
            CatalogIngredient("Cheddar Cheese", 0.5, "cup", optional=True),
        ),
        steps=(
            "Loosen leftover pasta in a pan with a splash of water.",
            "Stir in yogurt or cheese if you have it.",
            "Fold in spinach and warm until creamy.",
        ),
    ),
    CatalogRecipe(
        id="oat-milk-smoothie",
        title="Banana Oat Milk Smoothie",
        description="Breakfast blender drink using oat milk and fruit.",
        minutes=5,
        tags=("breakfast", "drink", "quick"),
        ingredients=(
            CatalogIngredient("Oat Milk", 1, "cup"),
            CatalogIngredient("Banana", 1, "each"),
            CatalogIngredient("Greek Yogurt", 0.5, "cup", optional=True),
            CatalogIngredient("Spinach", 1, "handful", optional=True),
        ),
        steps=(
            "Add oat milk and banana to a blender.",
            "Optional: yogurt for protein, spinach for greens.",
            "Blend until smooth and serve cold.",
        ),
    ),
    CatalogRecipe(
        id="veggie-egg-scramble",
        title="Veggie Egg Scramble",
        description="Eggs with spinach — pantry-friendly breakfast.",
        minutes=12,
        tags=("breakfast", "vegetarian"),
        ingredients=(
            CatalogIngredient("Eggs", 3, "each"),
            CatalogIngredient("Spinach", 1, "handful"),
            CatalogIngredient("Cheddar Cheese", 0.25, "cup", optional=True),
            CatalogIngredient("Tomato", 1, "each", optional=True),
        ),
        steps=(
            "Beat eggs and scramble in a nonstick pan.",
            "Add spinach near the end so it wilts.",
            "Top with cheese or tomato if on hand.",
        ),
    ),
    CatalogRecipe(
        id="chicken-yogurt-marinade",
        title="Yogurt-Marinated Chicken",
        description="Tangy marinade from Greek yogurt; roast or pan-cook.",
        minutes=35,
        tags=("dinner", "protein"),
        ingredients=(
            CatalogIngredient("Chicken Breast", 1, "lb"),
            CatalogIngredient("Greek Yogurt", 0.75, "cup"),
            CatalogIngredient("Garlic", 2, "cloves", optional=True),
            CatalogIngredient("Lemon", 1, "each", optional=True),
        ),
        steps=(
            "Mix yogurt with salt, garlic, and lemon if available.",
            "Coat chicken and rest 15+ minutes (or overnight).",
            "Cook until juices run clear; slice and serve.",
        ),
    ),
    CatalogRecipe(
        id="spinach-salad",
        title="Simple Spinach Salad",
        description="Fresh spinach bowl — stretch with fruit or protein from the fridge.",
        minutes=10,
        tags=("lunch", "salad", "quick"),
        ingredients=(
            CatalogIngredient("Spinach", 1, "bag"),
            CatalogIngredient("Tomato", 1, "each", optional=True),
            CatalogIngredient("Chicken Breast", 0.5, "lb", optional=True),
            CatalogIngredient("Greek Yogurt", 2, "tbsp", optional=True),
        ),
        steps=(
            "Wash and dry spinach.",
            "Add tomato or leftover chicken if you have them.",
            "Dress with yogurt thinned with water, or oil/vinegar.",
        ),
    ),
    CatalogRecipe(
        id="banana-yogurt-parfait",
        title="Banana Yogurt Parfait",
        description="Layered snack or breakfast with zero cooking.",
        minutes=5,
        tags=("breakfast", "snack", "quick"),
        ingredients=(
            CatalogIngredient("Greek Yogurt", 1, "cup"),
            CatalogIngredient("Banana", 1, "each"),
            CatalogIngredient("Honey", 1, "tbsp", optional=True),
        ),
        steps=(
            "Spoon yogurt into a glass.",
            "Layer banana slices.",
            "Drizzle honey if available.",
        ),
    ),
)


@dataclass
class _MatchedIngredient:
    ingredient: CatalogIngredient
    have: bool
    matched_name: str | None = None


def _inventory_keys(items: list[InventoryItemOut]) -> dict[str, InventoryItemOut]:
    """Map normalized label → first inventory item (extras ignored for matching)."""
    out: dict[str, InventoryItemOut] = {}
    for item in items:
        key = normalize_label(item.name)
        out.setdefault(key, item)
    return out


def _match_ingredients(
    recipe: CatalogRecipe,
    inv_by_key: dict[str, InventoryItemOut],
) -> list[_MatchedIngredient]:
    matched: list[_MatchedIngredient] = []
    for ing in recipe.ingredients:
        key = normalize_label(ing.name)
        hit = inv_by_key.get(key)
        # Light alias: milk ↔ oat milk containment either direction
        if hit is None:
            for inv_key, item in inv_by_key.items():
                if key in inv_key or inv_key in key:
                    if len(key) >= 4 and len(inv_key) >= 4:
                        hit = item
                        break
        matched.append(
            _MatchedIngredient(
                ingredient=ing,
                have=hit is not None,
                matched_name=hit.name if hit else None,
            )
        )
    return matched


def _score(matched: list[_MatchedIngredient]) -> tuple[int, int, int, float]:
    required = [m for m in matched if not m.ingredient.optional]
    optional = [m for m in matched if m.ingredient.optional]
    have_req = sum(1 for m in required if m.have)
    need_req = len(required) - have_req
    opt_missing = sum(1 for m in optional if not m.have)
    have_all = sum(1 for m in matched if m.have)
    ratio = have_req / len(required) if required else 1.0
    # Prefer recipes you can almost cook; slight boost for optional hits
    ratio = min(1.0, ratio + 0.05 * sum(1 for m in optional if m.have))
    return have_all, need_req, opt_missing, ratio


def _to_summary(
    recipe: CatalogRecipe,
    matched: list[_MatchedIngredient],
    *,
    provider: str,
) -> RecipeSummaryOut:
    have_all, need_req, opt_missing, ratio = _score(matched)
    return RecipeSummaryOut(
        id=recipe.id,
        title=recipe.title,
        description=recipe.description,
        minutes=recipe.minutes,
        tags=list(recipe.tags),
        have_count=have_all,
        need_count=need_req,
        optional_missing=opt_missing,
        match_ratio=round(ratio, 3),
        provider=provider,
    )


def _to_detail(
    recipe: CatalogRecipe,
    matched: list[_MatchedIngredient],
    *,
    provider: str,
) -> RecipeDetailOut:
    summary = _to_summary(recipe, matched, provider=provider)
    ingredients = [
        RecipeIngredientOut(
            name=m.ingredient.name,
            quantity=m.ingredient.quantity,
            unit=m.ingredient.unit,
            optional=m.ingredient.optional,
            have=m.have,
            matched_inventory_name=m.matched_name,
        )
        for m in matched
    ]
    shopping = [
        f"{m.ingredient.quantity:g} {m.ingredient.unit} {m.ingredient.name}"
        for m in matched
        if not m.have and not m.ingredient.optional
    ]
    shopping += [
        f"{m.ingredient.quantity:g} {m.ingredient.unit} {m.ingredient.name} (optional)"
        for m in matched
        if not m.have and m.ingredient.optional
    ]
    return RecipeDetailOut(
        **summary.model_dump(),
        ingredients=ingredients,
        steps=list(recipe.steps),
        shopping_list=shopping,
    )


def _catalog_by_id() -> dict[str, CatalogRecipe]:
    return {r.id: r for r in RECIPE_CATALOG}


def _slug_id(title: str, index: int) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40] or "recipe"
    return f"ai-{slug}-{index}"


def _parse_openai_recipes(text: str) -> list[CatalogRecipe]:
    raw = text.strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
    data = json.loads(raw)
    items = data.get("recipes") if isinstance(data, dict) else data
    if not isinstance(items, list):
        raise ValueError("OpenAI recipe payload missing recipes list")

    out: list[CatalogRecipe] = []
    for i, row in enumerate(items):
        if not isinstance(row, dict):
            continue
        title = str(row.get("title") or "").strip()
        if not title:
            continue
        ingredients_raw = row.get("ingredients") or []
        ingredients: list[CatalogIngredient] = []
        if isinstance(ingredients_raw, list):
            for ing in ingredients_raw:
                if not isinstance(ing, dict):
                    continue
                name = str(ing.get("name") or "").strip()
                if not name:
                    continue
                try:
                    qty = float(ing.get("quantity") or 1)
                except (TypeError, ValueError):
                    qty = 1.0
                ingredients.append(
                    CatalogIngredient(
                        name=name,
                        quantity=qty if qty > 0 else 1.0,
                        unit=str(ing.get("unit") or "each")[:40],
                        optional=bool(ing.get("optional")),
                    )
                )
        if not ingredients:
            continue
        steps_raw = row.get("steps") or []
        steps = tuple(str(s).strip() for s in steps_raw if str(s).strip()) if isinstance(steps_raw, list) else ()
        if not steps:
            steps = ("Prepare ingredients and cook until done.",)
        tags_raw = row.get("tags") or []
        tags = tuple(str(t).strip() for t in tags_raw if str(t).strip()) if isinstance(tags_raw, list) else ()
        try:
            minutes = int(row.get("minutes") or 20)
        except (TypeError, ValueError):
            minutes = 20
        rid = str(row.get("id") or "").strip() or _slug_id(title, i)
        if not rid.startswith("ai-"):
            rid = f"ai-{rid}"
        out.append(
            CatalogRecipe(
                id=rid,
                title=title[:120],
                description=str(row.get("description") or "Suggested from your inventory.")[:400],
                minutes=max(1, min(minutes, 240)),
                tags=tags[:8],
                ingredients=tuple(ingredients),
                steps=steps[:12],
            )
        )
    return out


def _fetch_openai_recipes(settings: Settings, items: list[InventoryItemOut]) -> list[CatalogRecipe]:
    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY not set")
    if not items:
        raise RuntimeError("Inventory is empty")

    inventory_lines = [
        f"- {it.name} ({it.quantity:g} {it.unit}"
        + (f", expires {it.expires_on}" if it.expires_on else "")
        + ")"
        for it in items[:40]
    ]
    prompt = (
        "You are a home-cooking assistant for Stockd, a fridge inventory app.\n"
        "Suggest exactly 5 practical recipes that use the user's CURRENT fridge items.\n"
        "Prefer recipes that maximize use of listed ingredients. Mark true pantry staples "
        "(salt, oil, water, pepper) as optional if needed.\n"
        "Do not invent specialty ingredients the user clearly does not have unless optional=true.\n"
        "Return ONLY valid JSON with this shape:\n"
        '{"recipes":[{"id":"ai-short-slug","title":"...","description":"...","minutes":20,'
        '"tags":["dinner"],"ingredients":[{"name":"...","quantity":1,"unit":"each","optional":false}],'
        '"steps":["..."]}]}'
        "\n\nFridge inventory:\n" + "\n".join(inventory_lines)
    )
    payload = {
        "model": settings.openai_recipe_model,
        "messages": [
            {"role": "system", "content": "Return only JSON. No markdown."},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.4,
        "max_tokens": 1800,
        "response_format": {"type": "json_object"},
    }
    headers = {
        "Authorization": f"Bearer {settings.openai_api_key}",
        "Content-Type": "application/json",
    }
    url = f"{settings.openai_base_url.rstrip('/')}/chat/completions"
    with httpx.Client(timeout=60.0) as client:
        res = client.post(url, headers=headers, json=payload)
        if res.status_code >= 400:
            raise RuntimeError(f"OpenAI recipes error {res.status_code}: {res.text[:300]}")
        body = res.json()
    text = body["choices"][0]["message"]["content"]
    recipes = _parse_openai_recipes(text)
    if not recipes:
        raise RuntimeError("OpenAI returned no parseable recipes")
    return recipes


def _rank_recipes(
    recipes: list[CatalogRecipe],
    items: list[InventoryItemOut],
    *,
    provider: str,
) -> list[RecipeSummaryOut]:
    inv_by_key = _inventory_keys(items)
    scored: list[tuple[RecipeSummaryOut, float, int]] = []
    for recipe in recipes:
        matched = _match_ingredients(recipe, inv_by_key)
        summary = _to_summary(recipe, matched, provider=provider)
        scored.append((summary, summary.match_ratio, -summary.need_count))
    scored.sort(key=lambda t: (t[1], t[2], -t[0].minutes), reverse=True)
    return [s for s, _, _ in scored]


def _list_catalog(items: list[InventoryItemOut]) -> RecipeListOut:
    recipes = _rank_recipes(list(RECIPE_CATALOG), items, provider="rule_catalog")
    cookable = sum(1 for r in recipes if r.need_count == 0)
    message = (
        f"Matched {len(recipes)} catalog recipes against {len(items)} inventory item(s). "
        f"{cookable} fully cookable from what you have (required ingredients)."
    )
    return RecipeListOut(
        recipes=recipes,
        inventory_count=len(items),
        provider="rule_catalog",
        message=message,
    )


def list_recipe_suggestions(
    settings: Settings,
    user: UserOut,
    token: str,
) -> RecipeListOut:
    items = inventory_service.list_items(settings, user, token)
    inv_key = _inventory_fingerprint(items)
    now = time.monotonic()

    with _list_cache_lock:
        cached = _list_cache.get(user.id)
        if cached and cached[0] > now and cached[1] == inv_key:
            return cached[2]

    mode = settings.resolved_recipe_provider
    result: RecipeListOut

    if mode == "openai":
        try:
            ai_recipes = _fetch_openai_recipes(settings, items)
            with _ai_recipe_lock:
                for recipe in ai_recipes:
                    _ai_recipes_by_id[recipe.id] = recipe
            ranked = _rank_recipes(ai_recipes, items, provider="openai")
            cookable = sum(1 for r in ranked if r.need_count == 0)
            result = RecipeListOut(
                recipes=ranked,
                inventory_count=len(items),
                provider="openai",
                message=(
                    f"Generated {len(ranked)} OpenAI recipes from {len(items)} inventory item(s) "
                    f"({settings.openai_recipe_model}). {cookable} look fully cookable."
                ),
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("OpenAI recipes failed, falling back to catalog: %s", exc)
            fallback = _list_catalog(items)
            fallback.message = (
                f"OpenAI recipes unavailable ({exc}). Showing rule-catalog fallback. "
                + fallback.message
            )
            result = fallback
    else:
        result = _list_catalog(items)

    with _list_cache_lock:
        _list_cache[user.id] = (now + _LIST_CACHE_TTL_S, inv_key, result)
    return result


def get_recipe_detail(
    settings: Settings,
    user: UserOut,
    token: str,
    recipe_id: str,
) -> RecipeDetailOut:
    with _ai_recipe_lock:
        recipe = _ai_recipes_by_id.get(recipe_id)
    provider = "openai"
    if recipe is None:
        recipe = _catalog_by_id().get(recipe_id)
        provider = "rule_catalog"
    if not recipe:
        raise HTTPException(
            status_code=404,
            detail="Recipe not found. Refresh the recipes list and try again.",
        )
    items = inventory_service.list_items(settings, user, token)
    matched = _match_ingredients(recipe, _inventory_keys(items))
    return _to_detail(recipe, matched, provider=provider)
