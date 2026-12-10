"""In-memory store used when Supabase is not configured."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from threading import Lock
from uuid import UUID, uuid4

from app.models.schemas import (
    DetectionOut,
    InventoryEventOut,
    InventoryItemCreate,
    InventoryItemOut,
    InventoryItemUpdate,
    ItemCategory,
    UserOut,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class MockStore:
    def __init__(self) -> None:
        self._lock = Lock()
        self.users: dict[str, dict] = {}
        self.tokens: dict[str, str] = {}
        self.refrigerators: dict[UUID, dict] = {}
        self.items: dict[UUID, InventoryItemOut] = {}
        self.events: list[InventoryEventOut] = []
        self.scan_sessions: dict[UUID, dict] = {}
        self.recognition_results: dict[UUID, list[DetectionOut]] = {}
        self.notification_reads: dict[str, set[str]] = {}
        self.push_subscriptions: dict[str, list[dict]] = {}
        # user_id -> last auto-push fingerprint (date|alert-ids)
        self.push_last_fingerprint: dict[str, str] = {}
        # user_id -> {notify_days_before: int, notify_expired: bool}
        self.notification_prefs: dict[str, dict] = {}
        self._seed()

    def _seed(self) -> None:
        user_id = "mock-user-001"
        fridge_id = uuid4()
        self.users[user_id] = {
            "id": user_id,
            "email": "demo@stockd.app",
            "password": "demo1234",
            "display_name": "Household",
        }
        self.refrigerators[fridge_id] = {
            "id": fridge_id,
            "owner_id": user_id,
            "name": "Kitchen Fridge",
        }
        today = date.today()
        seed_items = [
            ("Spinach", 1, "bag", ItemCategory.produce, today + timedelta(days=2), "crisper"),
            ("Greek Yogurt", 2, "cups", ItemCategory.dairy, today + timedelta(days=5), "shelf"),
            ("Chicken Breast", 1.5, "lb", ItemCategory.meat, today + timedelta(days=1), "drawer"),
            ("Oat Milk", 1, "carton", ItemCategory.beverages, today - timedelta(days=1), "door"),
            ("Leftover Pasta", 1, "container", ItemCategory.leftovers, today + timedelta(days=0), "shelf"),
        ]
        for name, qty, unit, category, expires, location in seed_items:
            item_id = uuid4()
            now = _utcnow()
            item = InventoryItemOut(
                id=item_id,
                refrigerator_id=fridge_id,
                name=name,
                quantity=qty,
                unit=unit,
                category=category,
                expires_on=expires,
                location=location,
                notes=None,
                created_at=now,
                updated_at=now,
            )
            self.items[item_id] = item
            self.events.append(
                InventoryEventOut(
                    id=uuid4(),
                    refrigerator_id=fridge_id,
                    item_id=item_id,
                    event_type="seeded",
                    summary=f"Seeded {name}",
                    created_at=now,
                )
            )

    def fridge_for_user(self, user_id: str) -> UUID:
        with self._lock:
            for fridge in self.refrigerators.values():
                if fridge["owner_id"] == user_id:
                    return fridge["id"]
            fridge_id = uuid4()
            self.refrigerators[fridge_id] = {
                "id": fridge_id,
                "owner_id": user_id,
                "name": "Kitchen Fridge",
            }
            return fridge_id

    def signup(self, email: str, password: str, display_name: str | None) -> tuple[str, UserOut]:
        with self._lock:
            for user in self.users.values():
                if user["email"].lower() == email.lower():
                    raise ValueError("Email already registered")
            user_id = str(uuid4())
            self.users[user_id] = {
                "id": user_id,
                "email": email,
                "password": password,
                "display_name": display_name or email.split("@")[0],
            }
            fridge_id = uuid4()
            self.refrigerators[fridge_id] = {
                "id": fridge_id,
                "owner_id": user_id,
                "name": "Kitchen Fridge",
            }
            token = f"mock-token-{user_id}"
            self.tokens[token] = user_id
            return token, UserOut(
                id=user_id,
                email=email,
                display_name=self.users[user_id]["display_name"],
            )

    def login(self, email: str, password: str) -> tuple[str, UserOut]:
        with self._lock:
            for user in self.users.values():
                if user["email"].lower() == email.lower() and user["password"] == password:
                    token = f"mock-token-{user['id']}"
                    self.tokens[token] = user["id"]
                    return token, UserOut(
                        id=user["id"],
                        email=user["email"],
                        display_name=user["display_name"],
                    )
            raise ValueError("Invalid email or password")

    def user_from_token(self, token: str) -> UserOut | None:
        with self._lock:
            user_id = self.tokens.get(token)
            if not user_id:
                # Accept bare mock-token-<id> pattern used after refresh
                if token.startswith("mock-token-"):
                    user_id = token.removeprefix("mock-token-")
                    self.tokens[token] = user_id
                else:
                    return None
            user = self.users.get(user_id)
            if not user:
                return None
            return UserOut(id=user["id"], email=user["email"], display_name=user["display_name"])

    def list_items(self, user_id: str) -> list[InventoryItemOut]:
        fridge_id = self.fridge_for_user(user_id)
        with self._lock:
            return sorted(
                [i for i in self.items.values() if i.refrigerator_id == fridge_id],
                key=lambda i: (i.expires_on or date.max, i.name),
            )

    def create_item(self, user_id: str, payload: InventoryItemCreate) -> InventoryItemOut:
        fridge_id = payload.refrigerator_id or self.fridge_for_user(user_id)
        now = _utcnow()
        item = InventoryItemOut(
            id=uuid4(),
            refrigerator_id=fridge_id,
            name=payload.name,
            quantity=payload.quantity,
            unit=payload.unit,
            category=payload.category,
            expires_on=payload.expires_on,
            location=payload.location,
            notes=payload.notes,
            created_at=now,
            updated_at=now,
        )
        with self._lock:
            self.items[item.id] = item
            self.events.insert(
                0,
                InventoryEventOut(
                    id=uuid4(),
                    refrigerator_id=fridge_id,
                    item_id=item.id,
                    event_type="created",
                    summary=f"Added {item.name}",
                    created_at=now,
                ),
            )
        return item

    def update_item(self, user_id: str, item_id: UUID, payload: InventoryItemUpdate) -> InventoryItemOut:
        fridge_id = self.fridge_for_user(user_id)
        with self._lock:
            item = self.items.get(item_id)
            if not item or item.refrigerator_id != fridge_id:
                raise KeyError("Item not found")
            data = item.model_dump()
            updates = payload.model_dump(exclude_unset=True)
            data.update(updates)
            data["updated_at"] = _utcnow()
            updated = InventoryItemOut(**data)
            self.items[item_id] = updated
            self.events.insert(
                0,
                InventoryEventOut(
                    id=uuid4(),
                    refrigerator_id=fridge_id,
                    item_id=item_id,
                    event_type="updated",
                    summary=f"Updated {updated.name}",
                    created_at=data["updated_at"],
                ),
            )
            return updated

    def delete_item(self, user_id: str, item_id: UUID) -> None:
        fridge_id = self.fridge_for_user(user_id)
        with self._lock:
            item = self.items.get(item_id)
            if not item or item.refrigerator_id != fridge_id:
                raise KeyError("Item not found")
            del self.items[item_id]
            self.events.insert(
                0,
                InventoryEventOut(
                    id=uuid4(),
                    refrigerator_id=fridge_id,
                    item_id=item_id,
                    event_type="deleted",
                    summary=f"Removed {item.name}",
                    created_at=_utcnow(),
                ),
            )

    def list_events(self, user_id: str, limit: int = 10) -> list[InventoryEventOut]:
        fridge_id = self.fridge_for_user(user_id)
        with self._lock:
            return [e for e in self.events if e.refrigerator_id == fridge_id][:limit]

    def create_scan_session(
        self,
        user_id: str,
        *,
        source: str,
        provider: str,
        mock: bool,
        detections: list[DetectionOut],
        message: str,
        before_item_ids: list[UUID] | None = None,
    ) -> UUID:
        fridge_id = self.fridge_for_user(user_id)
        session_id = uuid4()
        now = _utcnow()
        with self._lock:
            self.scan_sessions[session_id] = {
                "id": session_id,
                "refrigerator_id": fridge_id,
                "started_by": user_id,
                "source": source,
                "status": "pending_review",
                "provider": provider,
                "mock": mock,
                "message": message,
                "before_item_ids": list(before_item_ids or []),
                "created_at": now,
                "completed_at": None,
            }
            self.recognition_results[session_id] = list(detections)
        return session_id

    def get_scan_session(self, user_id: str, session_id: UUID) -> dict | None:
        fridge_id = self.fridge_for_user(user_id)
        with self._lock:
            session = self.scan_sessions.get(session_id)
            if not session or session["refrigerator_id"] != fridge_id:
                return None
            return dict(session)

    def complete_scan_session(self, user_id: str, session_id: UUID) -> None:
        fridge_id = self.fridge_for_user(user_id)
        with self._lock:
            session = self.scan_sessions.get(session_id)
            if not session or session["refrigerator_id"] != fridge_id:
                raise KeyError("Scan session not found")
            session["status"] = "complete"
            session["completed_at"] = _utcnow()

    def list_notification_reads(self, user_id: str) -> set[str]:
        with self._lock:
            return set(self.notification_reads.get(user_id, set()))

    def mark_notification_read(self, user_id: str, notification_id: str) -> None:
        with self._lock:
            bucket = self.notification_reads.setdefault(user_id, set())
            bucket.add(notification_id)

    def save_push_subscription(self, user_id: str, subscription: dict) -> None:
        with self._lock:
            subs = self.push_subscriptions.setdefault(user_id, [])
            endpoint = subscription.get("endpoint")
            subs[:] = [s for s in subs if s.get("endpoint") != endpoint]
            subs.append(subscription)

    def remove_push_subscription(self, user_id: str, endpoint: str | None = None) -> None:
        with self._lock:
            if endpoint is None:
                self.push_subscriptions.pop(user_id, None)
                return
            subs = self.push_subscriptions.get(user_id, [])
            self.push_subscriptions[user_id] = [s for s in subs if s.get("endpoint") != endpoint]

    def list_push_subscriptions(self, user_id: str) -> list[dict]:
        with self._lock:
            return list(self.push_subscriptions.get(user_id, []))

    def users_with_push_subscriptions(self) -> list[UserOut]:
        with self._lock:
            out: list[UserOut] = []
            for user_id, subs in self.push_subscriptions.items():
                if not subs:
                    continue
                user = self.users.get(user_id)
                if not user:
                    continue
                out.append(
                    UserOut(id=user["id"], email=user["email"], display_name=user["display_name"])
                )
            return out

    def get_push_fingerprint(self, user_id: str) -> str | None:
        with self._lock:
            return self.push_last_fingerprint.get(user_id)

    def set_push_fingerprint(self, user_id: str, fingerprint: str) -> None:
        with self._lock:
            self.push_last_fingerprint[user_id] = fingerprint

    def get_notification_prefs(self, user_id: str) -> dict:
        with self._lock:
            prefs = self.notification_prefs.get(user_id) or {}
            return {
                "notify_days_before": int(prefs.get("notify_days_before", 3)),
                "notify_expired": bool(prefs.get("notify_expired", True)),
            }

    def set_notification_prefs(self, user_id: str, prefs: dict) -> dict:
        with self._lock:
            current = {
                "notify_days_before": int(
                    self.notification_prefs.get(user_id, {}).get("notify_days_before", 3)
                ),
                "notify_expired": bool(
                    self.notification_prefs.get(user_id, {}).get("notify_expired", True)
                ),
            }
            if "notify_days_before" in prefs and prefs["notify_days_before"] is not None:
                days = int(prefs["notify_days_before"])
                current["notify_days_before"] = max(0, min(14, days))
            if "notify_expired" in prefs and prefs["notify_expired"] is not None:
                current["notify_expired"] = bool(prefs["notify_expired"])
            self.notification_prefs[user_id] = current
            return dict(current)


mock_store = MockStore()
