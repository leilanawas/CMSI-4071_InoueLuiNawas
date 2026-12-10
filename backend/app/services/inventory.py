from datetime import date, timedelta
from uuid import UUID

from fastapi import HTTPException, status

from app.core.config import Settings
from app.models.schemas import (
    DashboardStats,
    InventoryItemCreate,
    InventoryItemOut,
    InventoryItemUpdate,
    UserOut,
)
from app.services.mock_store import mock_store
from app.services.supabase_client import get_supabase_user_client


def list_items(settings: Settings, user: UserOut, token: str) -> list[InventoryItemOut]:
    if settings.use_mock:
        return mock_store.list_items(user.id)
    client = get_supabase_user_client(token)
    if not client:
        raise HTTPException(status_code=503, detail="Supabase not configured")
    fridge_id = _ensure_fridge(client, user)
    result = (
        client.table("inventory_items")
        .select("*")
        .eq("refrigerator_id", str(fridge_id))
        .order("expires_on")
        .execute()
    )
    return [InventoryItemOut(**row) for row in result.data or []]


def create_item(
    settings: Settings,
    user: UserOut,
    token: str,
    payload: InventoryItemCreate,
    *,
    notify_push: bool = True,
) -> InventoryItemOut:
    if settings.use_mock:
        item = mock_store.create_item(user.id, payload)
        if notify_push:
            from app.services.push import notify_expiry_after_inventory_change

            notify_expiry_after_inventory_change(settings, user, token)
        return item
    client = get_supabase_user_client(token)
    if not client:
        raise HTTPException(status_code=503, detail="Supabase not configured")
    fridge_id = payload.refrigerator_id or _ensure_fridge(client, user)
    row = {
        "refrigerator_id": str(fridge_id),
        "name": payload.name,
        "quantity": payload.quantity,
        "unit": payload.unit,
        "category": payload.category.value,
        "expires_on": payload.expires_on.isoformat() if payload.expires_on else None,
        "location": payload.location,
        "notes": payload.notes,
        "created_by": user.id,
    }
    result = client.table("inventory_items").insert(row).execute()
    if not result.data:
        raise HTTPException(status_code=400, detail="Failed to create item")
    item = InventoryItemOut(**result.data[0])
    client.table("inventory_events").insert(
        {
            "refrigerator_id": str(fridge_id),
            "item_id": str(item.id),
            "actor_id": user.id,
            "event_type": "created",
            "summary": f"Added {item.name}",
        }
    ).execute()
    if notify_push:
        from app.services.push import notify_expiry_after_inventory_change

        notify_expiry_after_inventory_change(settings, user, token)
    return item


def update_item(
    settings: Settings,
    user: UserOut,
    token: str,
    item_id: UUID,
    payload: InventoryItemUpdate,
    *,
    notify_push: bool = True,
) -> InventoryItemOut:
    if settings.use_mock:
        try:
            item = mock_store.update_item(user.id, item_id, payload)
            if notify_push:
                from app.services.push import notify_expiry_after_inventory_change

                notify_expiry_after_inventory_change(settings, user, token)
            return item
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
    client = get_supabase_user_client(token)
    if not client:
        raise HTTPException(status_code=503, detail="Supabase not configured")
    updates = payload.model_dump(exclude_unset=True)
    if "category" in updates and updates["category"] is not None:
        updates["category"] = updates["category"].value if hasattr(updates["category"], "value") else updates["category"]
    if "expires_on" in updates and updates["expires_on"] is not None:
        updates["expires_on"] = updates["expires_on"].isoformat()
    result = client.table("inventory_items").update(updates).eq("id", str(item_id)).execute()
    if not result.data:
        raise HTTPException(status_code=404, detail="Item not found")
    item = InventoryItemOut(**result.data[0])
    client.table("inventory_events").insert(
        {
            "refrigerator_id": str(item.refrigerator_id),
            "item_id": str(item.id),
            "actor_id": user.id,
            "event_type": "updated",
            "summary": f"Updated {item.name}",
        }
    ).execute()
    if notify_push:
        from app.services.push import notify_expiry_after_inventory_change

        notify_expiry_after_inventory_change(settings, user, token)
    return item


def delete_item(
    settings: Settings,
    user: UserOut,
    token: str,
    item_id: UUID,
    *,
    notify_push: bool = True,
) -> None:
    if settings.use_mock:
        try:
            mock_store.delete_item(user.id, item_id)
            if notify_push:
                from app.services.push import notify_expiry_after_inventory_change

                notify_expiry_after_inventory_change(settings, user, token)
            return
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
    client = get_supabase_user_client(token)
    if not client:
        raise HTTPException(status_code=503, detail="Supabase not configured")
    existing = client.table("inventory_items").select("*").eq("id", str(item_id)).execute()
    if not existing.data:
        raise HTTPException(status_code=404, detail="Item not found")
    item = existing.data[0]
    client.table("inventory_items").delete().eq("id", str(item_id)).execute()
    client.table("inventory_events").insert(
        {
            "refrigerator_id": item["refrigerator_id"],
            "item_id": str(item_id),
            "actor_id": user.id,
            "event_type": "deleted",
            "summary": f"Removed {item['name']}",
        }
    ).execute()
    if notify_push:
        from app.services.push import notify_expiry_after_inventory_change

        notify_expiry_after_inventory_change(settings, user, token)


def dashboard_stats(settings: Settings, user: UserOut, token: str) -> DashboardStats:
    items = list_items(settings, user, token)
    today = date.today()
    prefs = mock_store.get_notification_prefs(user.id)
    soon = today + timedelta(days=max(0, int(prefs.get("notify_days_before", 3))))
    expired_items = [i for i in items if i.expires_on and i.expires_on < today]
    expiring_items = [i for i in items if i.expires_on and today <= i.expires_on <= soon]
    categories: dict[str, int] = {}
    for item in items:
        key = item.category.value if hasattr(item.category, "value") else str(item.category)
        categories[key] = categories.get(key, 0) + 1

    if settings.use_mock:
        events = mock_store.list_events(user.id, limit=8)
    else:
        client = get_supabase_user_client(token)
        if not client:
            raise HTTPException(status_code=503, detail="Supabase not configured")
        fridge_id = _ensure_fridge(client, user)
        result = (
            client.table("inventory_events")
            .select("*")
            .eq("refrigerator_id", str(fridge_id))
            .order("created_at", desc=True)
            .limit(8)
            .execute()
        )
        from app.models.schemas import InventoryEventOut

        events = [InventoryEventOut(**row) for row in result.data or []]

    return DashboardStats(
        total_items=len(items),
        expiring_soon=len(expiring_items),
        expired=len(expired_items),
        categories=categories,
        recent_activity=events,
        expiring_items=expiring_items,
        expired_items=expired_items,
    )


def _ensure_fridge(client, user: UserOut) -> UUID:
    existing = client.table("refrigerators").select("id").eq("owner_id", user.id).limit(1).execute()
    if existing.data:
        return UUID(existing.data[0]["id"])
    created = (
        client.table("refrigerators")
        .insert({"owner_id": user.id, "name": "Kitchen Fridge"})
        .execute()
    )
    if not created.data:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Could not create refrigerator")
    return UUID(created.data[0]["id"])
