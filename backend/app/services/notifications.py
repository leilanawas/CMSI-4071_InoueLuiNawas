"""Generate household alerts from inventory + recent activity.

Ephemeral notifications (computed on read) with per-user read state in mock store.
Matches the proposal: expiry tracking, eat-first tips, scan activity.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException

from app.core.config import Settings
from app.models.schemas import (
    InventoryItemOut,
    ItemCategory,
    NotificationListOut,
    NotificationOut,
    NotificationPrefsOut,
    NotificationPrefsUpdate,
    UserOut,
)
from app.services import inventory as inventory_service
from app.services.mock_store import mock_store


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def get_prefs(user: UserOut) -> NotificationPrefsOut:
    prefs = mock_store.get_notification_prefs(user.id)
    days = prefs["notify_days_before"]
    expired_on = prefs["notify_expired"]
    window = "the day they expire" if days == 0 else f"{days} day{'s' if days != 1 else ''} before"
    expired_bit = " Includes already-expired items." if expired_on else " Skips already-expired items."
    return NotificationPrefsOut(
        notify_days_before=days,
        notify_expired=expired_on,
        message=f"Alerts start {window}.{expired_bit}",
    )


def update_prefs(user: UserOut, body: NotificationPrefsUpdate) -> NotificationPrefsOut:
    mock_store.set_notification_prefs(
        user.id,
        {
            "notify_days_before": body.notify_days_before,
            "notify_expired": body.notify_expired,
        },
    )
    # New window should be eligible for a fresh lock-screen push.
    mock_store.set_push_fingerprint(user.id, "")
    return get_prefs(user)


def _item_notifications(
    items: list[InventoryItemOut],
    today: date,
    *,
    notify_days_before: int = 3,
    notify_expired: bool = True,
) -> list[NotificationOut]:
    soon = today + timedelta(days=max(0, notify_days_before))
    out: list[NotificationOut] = []

    expired = [i for i in items if i.expires_on and i.expires_on < today] if notify_expired else []
    expiring = [i for i in items if i.expires_on and today <= i.expires_on <= soon]

    if expired:
        names = ", ".join(i.name for i in expired[:3])
        more = f" (+{len(expired) - 3} more)" if len(expired) > 3 else ""
        out.append(
            NotificationOut(
                id="expired-summary",
                title=f"{len(expired)} item{'s' if len(expired) != 1 else ''} past date",
                body=f"Use or toss soon: {names}{more}.",
                kind="expired",
                created_at=_utcnow(),
                href="/inventory",
            )
        )

    for item in expiring:
        assert item.expires_on is not None
        days = (item.expires_on - today).days
        when = "today" if days == 0 else ("tomorrow" if days == 1 else f"in {days} days")
        out.append(
            NotificationOut(
                id=f"expiring-{item.id}",
                title=f"Eat first: {item.name}",
                body=f"Use by {item.expires_on} ({when}).",
                kind="expiring",
                created_at=_utcnow(),
                href="/inventory",
            )
        )

    # Proposal: leftovers / produce without a date → nudge to set one
    for item in items:
        if item.expires_on:
            continue
        if item.category in {ItemCategory.leftovers, ItemCategory.produce}:
            out.append(
                NotificationOut(
                    id=f"tip-expiry-{item.id}",
                    title=f"Set a use-by for {item.name}",
                    body=(
                        "Leftovers keep better when you add an estimated date in Inventory."
                        if item.category == ItemCategory.leftovers
                        else "Add an estimated consume-by date so Stockd can remind you."
                    ),
                    kind="tip",
                    created_at=_utcnow(),
                    href="/inventory",
                )
            )

    return out


def _activity_notifications(
    settings: Settings,
    user: UserOut,
    token: str,
) -> list[NotificationOut]:
    if settings.use_mock:
        events = mock_store.list_events(user.id, limit=12)
    else:
        stats = inventory_service.dashboard_stats(settings, user, token)
        events = stats.recent_activity

    out: list[NotificationOut] = []
    for ev in events:
        if ev.event_type == "seeded":
            continue
        title = {
            "created": "Item added",
            "deleted": "Item removed",
            "updated": "Item updated",
        }.get(ev.event_type, "Fridge activity")
        created = ev.created_at
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        out.append(
            NotificationOut(
                id=f"event-{ev.id}",
                title=title,
                body=ev.summary,
                kind="activity",
                created_at=created,
                href="/inventory",
            )
        )
    return out


def list_notifications(settings: Settings, user: UserOut, token: str) -> NotificationListOut:
    items = inventory_service.list_items(settings, user, token)
    today = date.today()
    prefs = mock_store.get_notification_prefs(user.id)
    generated = _item_notifications(
        items,
        today,
        notify_days_before=prefs["notify_days_before"],
        notify_expired=prefs["notify_expired"],
    ) + _activity_notifications(settings, user, token)

    kind_rank = {"expired": 0, "expiring": 1, "tip": 2, "activity": 3}
    generated.sort(key=lambda n: (kind_rank.get(n.kind, 9), -n.created_at.timestamp()))

    tips = [n for n in generated if n.kind == "tip"][:4]
    rest = [n for n in generated if n.kind != "tip"]
    generated = rest + tips

    read_ids = mock_store.list_notification_reads(user.id)

    notifications = [n.model_copy(update={"read": n.id in read_ids}) for n in generated]
    unread = sum(1 for n in notifications if not n.read)
    days = prefs["notify_days_before"]
    window = "day-of" if days == 0 else f"{days}-day"
    message = (
        f"{unread} unread alert{'s' if unread != 1 else ''} · "
        f"{window} expiry window, eat-first tips, and fridge activity."
    )
    return NotificationListOut(
        notifications=notifications,
        unread_count=unread,
        message=message,
    )


def mark_read(
    settings: Settings,
    user: UserOut,
    token: str,
    notification_id: str,
) -> NotificationOut:
    listing = list_notifications(settings, user, token)
    match = next((n for n in listing.notifications if n.id == notification_id), None)
    if not match:
        raise HTTPException(status_code=404, detail="Notification not found")
    mock_store.mark_notification_read(user.id, notification_id)
    return match.model_copy(update={"read": True})


def mark_all_read(settings: Settings, user: UserOut, token: str) -> NotificationListOut:
    listing = list_notifications(settings, user, token)
    for n in listing.notifications:
        mock_store.mark_notification_read(user.id, n.id)
    return list_notifications(settings, user, token)
