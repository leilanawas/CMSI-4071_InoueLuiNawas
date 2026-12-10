"""RecognitionProvider — Phase 2.

Phone/browser images hit the same interface a future Pi OpenCV client will use.
When OPENAI_API_KEY is missing, a deterministic mock is used and clearly labeled.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

import httpx

from app.core.config import Settings, get_settings
from app.models.schemas import ItemCategory


@dataclass
class RecognizedItem:
    name: str
    category: ItemCategory
    quantity: float
    unit: str
    confidence: float
    # Backward-compatible alias used by older stubs
    label: str | None = None
    quantity_hint: float | None = None

    def __post_init__(self) -> None:
        if self.label is None:
            self.label = self.name
        if self.quantity_hint is None:
            self.quantity_hint = self.quantity


@dataclass
class RecognitionResult:
    items: list[RecognizedItem] = field(default_factory=list)
    provider: str = "stub"
    mock: bool = True
    message: str = ""


class RecognitionProvider(ABC):
    @abstractmethod
    async def recognize(self, image_bytes: bytes, content_type: str = "image/jpeg") -> RecognitionResult:
        raise NotImplementedError


_MOCK_CATALOG: list[tuple[str, ItemCategory, float, str, float]] = [
    ("Apple", ItemCategory.produce, 2, "each", 0.91),
    ("Banana", ItemCategory.produce, 3, "each", 0.88),
    ("Spinach", ItemCategory.produce, 1, "bag", 0.86),
    ("Greek Yogurt", ItemCategory.dairy, 1, "cup", 0.84),
    ("Milk", ItemCategory.dairy, 1, "carton", 0.89),
    ("Cheddar Cheese", ItemCategory.dairy, 1, "block", 0.82),
    ("Chicken Breast", ItemCategory.meat, 1, "lb", 0.87),
    ("Eggs", ItemCategory.dairy, 6, "each", 0.9),
    ("Orange Juice", ItemCategory.beverages, 1, "bottle", 0.85),
    ("Tomato", ItemCategory.produce, 2, "each", 0.83),
    ("Leftover Rice", ItemCategory.leftovers, 1, "container", 0.78),
    ("Ketchup", ItemCategory.condiments, 1, "bottle", 0.8),
]


class DeterministicMockRecognitionProvider(RecognitionProvider):
    """Stable detections from image bytes — labeled mock, not production vision."""

    async def recognize(self, image_bytes: bytes, content_type: str = "image/jpeg") -> RecognitionResult:
        digest = hashlib.sha256(image_bytes).hexdigest()
        # Pick 2–4 items deterministically from catalog
        start = int(digest[:8], 16) % len(_MOCK_CATALOG)
        count = 2 + (int(digest[8:10], 16) % 3)
        items: list[RecognizedItem] = []
        for i in range(count):
            name, category, qty, unit, conf = _MOCK_CATALOG[(start + i) % len(_MOCK_CATALOG)]
            # Slight deterministic qty jitter from hash nibble
            nibble = int(digest[(10 + i) % len(digest)], 16)
            quantity = qty if nibble % 2 == 0 else max(1.0, qty - 1)
            items.append(
                RecognizedItem(
                    name=name,
                    category=category,
                    quantity=float(quantity),
                    unit=unit,
                    confidence=round(conf - (nibble % 5) * 0.01, 2),
                )
            )
        return RecognitionResult(
            items=items,
            provider="deterministic_mock",
            mock=True,
            message=(
                "Mock recognition (no OPENAI_API_KEY). "
                "Detections are deterministic placeholders — not real vision results."
            ),
        )


class VisionProviderError(Exception):
    """Raised when a live vision provider fails in a recoverable or user-visible way."""

    def __init__(self, message: str, *, retryable_with_mock: bool = False) -> None:
        super().__init__(message)
        self.retryable_with_mock = retryable_with_mock


_VISION_PROMPT = """You identify food for a smart-fridge app. Photos may be a doorway/webcam crop of an item being put INTO or taken OUT of a fridge, or a shelf inventory shot.

Rules:
- List foods clearly visible: packaged goods AND unlabeled foods (produce, meat, leftovers, bread, eggs, etc.).
- Prioritize the food product itself. IGNORE hands, arms, fingers, faces, and people — do not name them.
- Packaged items: READ the brand and product text on the label when visible (e.g. "Chobani Greek Yogurt", "Oatly Oat Milk", "Coca-Cola", "Red Bull"). Prefer the printed label over a generic guess like "Yogurt" or "Drink".
- If only part of the brand is readable, use the best readable brand + product type (e.g. "Chobani Yogurt").
- Unlabeled foods: name from appearance (e.g. "Apple", "Banana", "Spinach", "Eggs").
- Only list items you can actually see. Do NOT invent items. If no food is visible, return [].
- Treat each distinct package/container as one item.
- Use short grocery-style names (Title Case).
- quantity: count of that package/produce unit; unit like each|can|jar|bottle|carton|cup.
- category must be one of: produce|dairy|meat|seafood|beverages|leftovers|condiments|other.
- confidence: 0-1 how sure you are about the name.

Return ONLY a JSON array of objects with keys:
name, category, quantity, unit, confidence
No markdown, no commentary."""


def _prepare_image(
    image_bytes: bytes,
    content_type: str,
    *,
    max_side: int = 1280,
    min_side: int = 0,
) -> tuple[bytes, str]:
    """Downscale large phone photos — faster upload/API, usually clearer for labels."""
    try:
        from io import BytesIO

        from PIL import Image, ImageOps

        img = Image.open(BytesIO(image_bytes))
        img = ImageOps.exif_transpose(img)
        img = img.convert("RGB")
        w, h = img.size
        longest = max(w, h)
        scale = min(1.0, max_side / longest) if longest else 1.0
        if min_side and min(w, h) * scale < min_side:
            scale = max(scale, min_side / max(1, min(w, h)))
        if abs(scale - 1.0) > 1e-6:
            img = img.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.Resampling.LANCZOS)
        buf = BytesIO()
        img.save(buf, format="JPEG", quality=92, optimize=True)
        return buf.getvalue(), "image/jpeg"
    except Exception:  # noqa: BLE001 — fall back to original bytes
        return image_bytes, content_type


class OpenAIVisionRecognitionProvider(RecognitionProvider):
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def recognize(self, image_bytes: bytes, content_type: str = "image/jpeg") -> RecognitionResult:
        # Keep more resolution so brand text (Chobani, etc.) stays readable
        prepared, content_type = _prepare_image(
            image_bytes, content_type, max_side=1600, min_side=512
        )
        b64 = base64.b64encode(prepared).decode("ascii")
        data_url = f"data:{content_type};base64,{b64}"
        payload = {
            "model": self.settings.openai_vision_model,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": _VISION_PROMPT},
                        {
                            "type": "image_url",
                            # high detail is required to read small package labels
                            "image_url": {"url": data_url, "detail": "high"},
                        },
                    ],
                }
            ],
            "temperature": 0,
            "max_tokens": 1200,
        }
        headers = {
            "Authorization": f"Bearer {self.settings.openai_api_key}",
            "Content-Type": "application/json",
        }
        url = f"{self.settings.openai_base_url.rstrip('/')}/chat/completions"
        async with httpx.AsyncClient(timeout=90.0) as client:
            res = await client.post(url, headers=headers, json=payload)
            if res.status_code >= 400:
                raise VisionProviderError(
                    _openai_error_message(res),
                    retryable_with_mock=True,
                )
            body = res.json()
        text = body["choices"][0]["message"]["content"]
        items = _parse_vision_json(text)
        return RecognitionResult(
            items=items,
            provider="openai_vision",
            mock=False,
            message=(
                f"Recognized with OpenAI vision ({self.settings.openai_vision_model}). "
                "Review before confirming to inventory."
            ),
        )


def _openai_error_message(res: httpx.Response) -> str:
    try:
        payload = res.json().get("error") or {}
        code = str(payload.get("code") or "")
        msg = str(payload.get("message") or res.text)
    except Exception:  # noqa: BLE001
        code, msg = "", res.text
    if code == "billing_not_active" or "billing" in msg.lower():
        return (
            "OpenAI billing is not active on this API key’s account. "
            "Add a payment method / activate billing at platform.openai.com, "
            "or Scan will use mock detections until then."
        )
    if res.status_code == 429:
        return f"OpenAI rate limit / quota error: {msg}"
    return f"OpenAI vision error ({res.status_code}): {msg}"


def _parse_vision_json(text: str) -> list[RecognizedItem]:
    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned)
    if fence:
        cleaned = fence.group(1).strip()
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\[[\s\S]*\]", cleaned)
        if not match:
            return []
        data = json.loads(match.group(0))
    if not isinstance(data, list):
        return []
    items: list[RecognizedItem] = []
    for row in data:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or row.get("label") or "").strip()
        if not name:
            continue
        cat_raw = str(row.get("category") or "other").lower()
        try:
            category = ItemCategory(cat_raw)
        except ValueError:
            category = ItemCategory.other
        try:
            quantity = float(row.get("quantity") or 1)
        except (TypeError, ValueError):
            quantity = 1.0
        if quantity <= 0:
            quantity = 1.0
        unit = str(row.get("unit") or "each")[:40]
        try:
            confidence = float(row.get("confidence") or 0.5)
        except (TypeError, ValueError):
            confidence = 0.5
        confidence = max(0.0, min(1.0, confidence))
        items.append(
            RecognizedItem(
                name=name[:120],
                category=category,
                quantity=quantity,
                unit=unit,
                confidence=confidence,
            )
        )
    return items


class JevVisionRecognitionProvider(RecognitionProvider):
    """TypeSafe Jev image prototype — catalog Noul fan-out (danger-zone images).

    Not a free-form vision LLM: asks yes/no per known food label, then returns
    hits above a confidence threshold. Good for Live Track demos; OpenAI is
    still better for open-ended naming.
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def recognize(self, image_bytes: bytes, content_type: str = "image/jpeg") -> RecognitionResult:
        # Jev image limits: 280–1568 px per side (docs.typesafe.ai/go/images)
        prepared, _ = _prepare_image(image_bytes, content_type, max_side=1280, min_side=280)
        try:
            items, detail = await asyncio.to_thread(self._recognize_sync, prepared)
        except Exception as exc:  # noqa: BLE001
            raise VisionProviderError(f"Jev vision error: {exc}", retryable_with_mock=True) from exc
        return RecognitionResult(
            items=items,
            provider="jev_prototype",
            mock=False,
            message=(
                f"Jev prototype ({self.settings.typesafe_model}) — catalog match, "
                f"threshold {self.settings.jev_noul_threshold:.2f}. {detail} "
                "Experimental images (TypeSafe-Danger-Zone-Images). Review before confirm."
            ),
        )

    def _recognize_sync(self, jpeg_bytes: bytes) -> tuple[list[RecognizedItem], str]:
        try:
            from typesafe_sdk import Choice, Image, Noul, TypeSafeClient
        except ImportError as exc:
            raise VisionProviderError(
                "typesafe-sdk not installed (pip install typesafe-sdk)",
                retryable_with_mock=True,
            ) from exc

        photo = Image(jpeg_bytes)
        questions: dict = {
            "has_food": Noul(
                instructions="Is there clearly visible food or a food package in `photo`?",
            ),
            "scene": Choice(
                instructions="How stocked is the fridge/shelf in `photo`?",
                criteria={
                    "empty": "Mostly empty — little or no food visible.",
                    "few": "A few distinct food items are visible.",
                    "stocked": "Many food items are visible.",
                    "unclear": "Too dark, blurry, or not a fridge/food scene.",
                },
            ),
        }
        for name, category, qty, unit, _conf in _MOCK_CATALOG:
            key = "item_" + re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
            questions[key] = Noul(
                instructions=(
                    f"Is {name} clearly visible as its own item or labeled package in `photo`? "
                    "Answer yes only if you can see it, not if you are guessing."
                ),
            )

        with TypeSafeClient(
            api_key=self.settings.typesafe_api_key,
            model=self.settings.typesafe_model,
        ) as client:
            response = client.system_one(
                state={"photo": photo},
                questions=questions,
                model=self.settings.typesafe_model,
                extra_headers={"TypeSafe-Danger-Zone-Images": "true"},
            )

        nouls = response.nouls if hasattr(response, "nouls") else {}
        choices = response.choices if hasattr(response, "choices") else {}
        answers = getattr(response, "answers", {}) or {}

        def _noul(key: str) -> float:
            raw = nouls.get(key) if hasattr(nouls, "get") else None
            if raw is None and hasattr(answers, "get"):
                raw = answers.get(key)
            if raw is None:
                return 0.0
            if hasattr(raw, "noul"):
                return float(raw.noul)
            if isinstance(raw, dict) and "noul" in raw:
                return float(raw["noul"])
            return 0.0

        def _choice(key: str) -> str:
            raw = choices.get(key) if hasattr(choices, "get") else None
            if raw is None and hasattr(answers, "get"):
                raw = answers.get(key)
            if raw is None:
                return "unclear"
            if hasattr(raw, "choice"):
                return str(raw.choice)
            if isinstance(raw, dict) and "choice" in raw:
                return str(raw["choice"])
            return "unclear"

        has_food = _noul("has_food")
        scene = _choice("scene")
        threshold = float(self.settings.jev_noul_threshold)
        if has_food < threshold or scene in {"empty", "unclear"}:
            return [], f"scene={scene}, has_food={has_food:.2f} (no catalog hits)."

        items: list[RecognizedItem] = []
        for name, category, qty, unit, _conf in _MOCK_CATALOG:
            key = "item_" + re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
            p = _noul(key)
            if p >= threshold:
                items.append(
                    RecognizedItem(
                        name=name,
                        category=category,
                        quantity=float(qty),
                        unit=unit,
                        confidence=round(min(1.0, p), 2),
                    )
                )
        items.sort(key=lambda i: i.confidence, reverse=True)
        items = items[:8]
        detail = f"scene={scene}, has_food={has_food:.2f}, matched={len(items)}."
        return items, detail


# Keep old names as aliases for imports/tests
MockRecognitionProvider = DeterministicMockRecognitionProvider


class StubRecognitionProvider(RecognitionProvider):
    async def recognize(self, image_bytes: bytes, content_type: str = "image/jpeg") -> RecognitionResult:
        return RecognitionResult(
            items=[],
            provider="stub",
            mock=True,
            message="Stub recognition — no provider configured.",
        )


def get_recognition_provider(settings: Settings | None = None) -> RecognitionProvider:
    settings = settings or get_settings()
    provider = settings.resolved_vision_provider
    if provider == "jev":
        return JevVisionRecognitionProvider(settings)
    if provider == "openai":
        return OpenAIVisionRecognitionProvider(settings)
    return DeterministicMockRecognitionProvider()
