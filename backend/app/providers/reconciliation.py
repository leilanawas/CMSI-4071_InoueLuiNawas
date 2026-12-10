"""InventoryReconciliationService — Phase 3 before/after in vs out.

Compares a snapshot of inventory (before) with recognized labels (after)
to produce adds, removes, and unchanged matches. Name matching is
normalized (case/punctuation/plural-tolerant) so phone/Pi scans line up
with manually entered inventory.
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from uuid import UUID

from app.models.schemas import InventoryItemOut, ItemCategory
from app.providers.recognition import RecognizedItem


def normalize_label(name: str) -> str:
    """Lowercase, strip punctuation, collapse spaces, light plural peel."""
    s = name.lower().strip()
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) > 3 and s.endswith("ies"):
        s = s[:-3] + "y"
    elif len(s) > 3 and s.endswith("s") and not s.endswith("ss"):
        # apples -> apple; leave spinach/glass alone when no trailing s
        s = s[:-1]
    return s


@dataclass
class PlannedAdd:
    detection_index: int
    item: RecognizedItem


@dataclass
class PlannedRemove:
    item_id: UUID
    name: str
    quantity: float
    unit: str
    category: ItemCategory


@dataclass
class PlannedUnchanged:
    item_id: UUID
    name: str
    matched_label: str


@dataclass
class ReconciliationPlan:
    to_add: list[PlannedAdd] = field(default_factory=list)
    to_remove: list[PlannedRemove] = field(default_factory=list)
    unchanged: list[PlannedUnchanged] = field(default_factory=list)
    message: str = ""


class InventoryReconciliationService(ABC):
    @abstractmethod
    async def plan(
        self,
        before_items: list[InventoryItemOut],
        after_labels: list[RecognizedItem],
    ) -> ReconciliationPlan:
        raise NotImplementedError


class DefaultInventoryReconciliationService(InventoryReconciliationService):
    """Greedy one-to-one match of after labels to before inventory by name."""

    async def plan(
        self,
        before_items: list[InventoryItemOut],
        after_labels: list[RecognizedItem],
    ) -> ReconciliationPlan:
        unmatched_before: list[InventoryItemOut] = list(before_items)
        to_add: list[PlannedAdd] = []
        unchanged: list[PlannedUnchanged] = []

        for idx, label in enumerate(after_labels):
            key = normalize_label(label.name)
            match_i = next(
                (
                    i
                    for i, item in enumerate(unmatched_before)
                    if normalize_label(item.name) == key
                ),
                None,
            )
            if match_i is None:
                to_add.append(PlannedAdd(detection_index=idx, item=label))
                continue
            matched = unmatched_before.pop(match_i)
            unchanged.append(
                PlannedUnchanged(
                    item_id=matched.id,
                    name=matched.name,
                    matched_label=label.name,
                )
            )

        to_remove = [
            PlannedRemove(
                item_id=item.id,
                name=item.name,
                quantity=item.quantity,
                unit=item.unit,
                category=item.category
                if isinstance(item.category, ItemCategory)
                else ItemCategory(item.category),
            )
            for item in unmatched_before
        ]

        parts = [
            f"{len(to_add)} to add",
            f"{len(to_remove)} to remove",
            f"{len(unchanged)} unchanged",
        ]
        return ReconciliationPlan(
            to_add=to_add,
            to_remove=to_remove,
            unchanged=unchanged,
            message="Before/after reconciliation: " + ", ".join(parts) + ".",
        )


def get_reconciliation_service() -> InventoryReconciliationService:
    return DefaultInventoryReconciliationService()
