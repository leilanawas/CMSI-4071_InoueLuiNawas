from __future__ import annotations

from uuid import UUID, uuid4

from fastapi import HTTPException, UploadFile, status

from app.core.config import Settings
from app.models.schemas import (
    AnalyzeResponse,
    ConfirmDetection,
    ConfirmRemoval,
    ConfirmResponse,
    DetectionOut,
    InventoryItemCreate,
    InventoryItemOut,
    ItemCategory,
    RemovalCandidateOut,
    UnchangedItemOut,
    UserOut,
)
from app.providers.recognition import get_recognition_provider
from app.providers.reconciliation import get_reconciliation_service, normalize_label
from app.services import inventory as inventory_service
from app.services.mock_store import mock_store
from app.services.supabase_client import get_supabase_user_client

ALLOWED_TYPES = {
    "image/jpeg",
    "image/png",
    "image/webp",
    "image/jpg",
    "image/heic",
    "image/heif",
    "application/octet-stream",  # phones sometimes omit a real MIME type
}


def _sniff_content_type(data: bytes, declared: str) -> str:
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    # HEIC/HEIF (ftyp....heic/heif/mif1)
    if len(data) >= 12 and data[4:8] == b"ftyp":
        brand = data[8:12]
        if brand in (b"heic", b"heif", b"mif1", b"msf1"):
            return "image/heic"
    if declared in ALLOWED_TYPES and declared != "application/octet-stream":
        return declared
    return declared


async def analyze_image(
    settings: Settings,
    user: UserOut,
    token: str,
    upload: UploadFile,
) -> AnalyzeResponse:
    from app.providers.recognition import (
        DeterministicMockRecognitionProvider,
        VisionProviderError,
    )

    declared = (upload.content_type or "").lower() or "application/octet-stream"
    if declared == "image/jpg":
        declared = "image/jpeg"

    data = await upload.read()
    if not data:
        raise HTTPException(status_code=400, detail="Empty upload")
    if len(data) > settings.max_upload_bytes:
        mb = settings.max_upload_bytes / (1024 * 1024)
        raise HTTPException(status_code=400, detail=f"Image too large (max {mb:.0f} MB)")

    content_type = _sniff_content_type(data, declared)
    if content_type == "image/heic" or content_type == "image/heif":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "HEIC/HEIF photos from iPhone are not supported yet. "
                "In Photos, tap Share → Options → Most Compatible, or take the photo "
                "in the app (JPEG). Then try Analyze again."
            ),
        )
    if content_type not in {"image/jpeg", "image/png", "image/webp"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported image type '{content_type or declared}'. Use JPEG, PNG, or WebP.",
        )

    provider = get_recognition_provider(settings)
    try:
        result = await provider.recognize(data, content_type=content_type)
    except VisionProviderError as exc:
        # Keep Scan usable when OpenAI billing/quota is down — fall back to mock detections.
        if exc.retryable_with_mock:
            fallback = await DeterministicMockRecognitionProvider().recognize(data, content_type)
            fallback.message = (
                f"Live vision unavailable ({exc}). "
                "Showing mock detections so you can keep testing review/confirm. "
                "Fix the active vision provider (OpenAI or Jev/TypeSafe) for real recognition."
            )
            result = fallback
        else:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=str(exc),
            ) from exc
    except Exception as exc:  # noqa: BLE001 — surface provider failures cleanly
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Vision provider failed: {exc}",
        ) from exc

    before_items = inventory_service.list_items(settings, user, token)
    recon = get_reconciliation_service()
    plan = await recon.plan(before_items, result.items)
    add_indexes = {p.detection_index for p in plan.to_add}

    detections = [
        DetectionOut(
            id=str(uuid4()),
            name=item.name,
            category=item.category,
            quantity=item.quantity,
            unit=item.unit,
            confidence=item.confidence,
            accepted=(idx in add_indexes),
            role="add" if idx in add_indexes else "matched",
        )
        for idx, item in enumerate(result.items)
    ]

    to_remove = [
        RemovalCandidateOut(
            item_id=r.item_id,
            name=r.name,
            quantity=r.quantity,
            unit=r.unit,
            category=r.category,
            accepted=True,
        )
        for r in plan.to_remove
    ]
    unchanged = [
        UnchangedItemOut(
            item_id=u.item_id,
            name=u.name,
            matched_label=u.matched_label,
        )
        for u in plan.unchanged
    ]

    before_ids = [item.id for item in before_items]

    if settings.use_mock:
        session_id = mock_store.create_scan_session(
            user.id,
            source="phone",
            provider=result.provider,
            mock=result.mock,
            detections=detections,
            message=result.message,
            before_item_ids=before_ids,
        )
    else:
        session_id = _persist_scan_supabase(
            token,
            user,
            provider=result.provider,
            mock=result.mock,
            detections=detections,
            message=result.message,
            before_item_ids=before_ids,
        )

    return AnalyzeResponse(
        scan_session_id=session_id,
        detections=detections,
        provider=result.provider,
        mock=result.mock,
        message=result.message,
        to_remove=to_remove,
        unchanged=unchanged,
        reconciliation_message=plan.message,
    )


async def confirm_detections(
    settings: Settings,
    user: UserOut,
    token: str,
    session_id: UUID,
    detections: list[ConfirmDetection],
    removals: list[ConfirmRemoval] | None = None,
) -> ConfirmResponse:
    removals = removals or []

    if settings.use_mock:
        session = mock_store.get_scan_session(user.id, session_id)
        if not session:
            raise HTTPException(status_code=404, detail="Scan session not found")
        if session["status"] == "complete":
            raise HTTPException(status_code=400, detail="Scan session already confirmed")
        before_ids: list[UUID] = list(session.get("before_item_ids") or [])
    else:
        client = get_supabase_user_client(token)
        if not client:
            raise HTTPException(status_code=503, detail="Supabase not configured")
        existing = client.table("scan_sessions").select("*").eq("id", str(session_id)).limit(1).execute()
        if not existing.data:
            raise HTTPException(status_code=404, detail="Scan session not found")
        if existing.data[0].get("status") == "complete":
            raise HTTPException(status_code=400, detail="Scan session already confirmed")
        notes = existing.data[0].get("notes") or ""
        before_ids = _parse_before_ids_from_notes(notes)

    before_items = _resolve_before_items(settings, user, token, before_ids)
    before_keys = {normalize_label(item.name) for item in before_items}

    accepted = [d for d in detections if d.accepted]
    rejected_count = len(detections) - len(accepted)

    # Only add detections that do not match a before-snapshot item (avoids duplicates)
    to_add = [d for d in accepted if normalize_label(d.name) not in before_keys]

    added: list[InventoryItemOut] = []
    for det in to_add:
        payload = InventoryItemCreate(
            name=det.name,
            quantity=det.quantity,
            unit=det.unit,
            category=det.category if isinstance(det.category, ItemCategory) else ItemCategory(det.category),
            expires_on=None,
            location="fridge",
            notes="Added from scan reconcile",
        )
        added.append(
            inventory_service.create_item(settings, user, token, payload, notify_push=False)
        )

    removed: list[InventoryItemOut] = []
    removable_ids = {item.id for item in before_items}
    for rem in removals:
        if not rem.accepted:
            continue
        if rem.item_id not in removable_ids:
            continue
        # Capture item before delete for response
        current = next((i for i in before_items if i.id == rem.item_id), None)
        if current is None:
            continue
        inventory_service.delete_item(settings, user, token, rem.item_id, notify_push=False)
        removed.append(current)

    if settings.use_mock:
        mock_store.complete_scan_session(user.id, session_id)
    else:
        client = get_supabase_user_client(token)
        assert client is not None
        client.table("scan_sessions").update({"status": "complete"}).eq("id", str(session_id)).execute()

    from app.services.push import notify_expiry_after_inventory_change

    notify_expiry_after_inventory_change(settings, user, token)

    return ConfirmResponse(
        scan_session_id=session_id,
        added=added,
        removed=removed,
        rejected_count=rejected_count,
        message=f"Reconciled: added {len(added)}, removed {len(removed)}.",
    )


def _resolve_before_items(
    settings: Settings,
    user: UserOut,
    token: str,
    before_ids: list[UUID],
) -> list[InventoryItemOut]:
    if not before_ids:
        return inventory_service.list_items(settings, user, token)
    current = {item.id: item for item in inventory_service.list_items(settings, user, token)}
    return [current[i] for i in before_ids if i in current]


def _parse_before_ids_from_notes(notes: str) -> list[UUID]:
    # notes format: "...; before_ids=uuid,uuid,..."
    marker = "before_ids="
    if marker not in notes:
        return []
    raw = notes.split(marker, 1)[1].split(";")[0].strip()
    if not raw:
        return []
    out: list[UUID] = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            out.append(UUID(part))
        except ValueError:
            continue
    return out


def _persist_scan_supabase(
    token: str,
    user: UserOut,
    *,
    provider: str,
    mock: bool,
    detections: list[DetectionOut],
    message: str,
    before_item_ids: list[UUID],
) -> UUID:
    client = get_supabase_user_client(token)
    if not client:
        raise HTTPException(status_code=503, detail="Supabase not configured")

    fridge = (
        client.table("refrigerators")
        .select("id")
        .eq("owner_id", user.id)
        .limit(1)
        .execute()
    )
    if not fridge.data:
        created = (
            client.table("refrigerators")
            .insert({"owner_id": user.id, "name": "Kitchen Fridge"})
            .execute()
        )
        if not created.data:
            raise HTTPException(status_code=400, detail="Could not create refrigerator")
        fridge_id = created.data[0]["id"]
    else:
        fridge_id = fridge.data[0]["id"]

    before_csv = ",".join(str(i) for i in before_item_ids)
    session = (
        client.table("scan_sessions")
        .insert(
            {
                "refrigerator_id": fridge_id,
                "started_by": user.id,
                "source": "phone",
                "status": "pending_review",
                "notes": (
                    f"provider={provider}; mock={mock}; {message}; before_ids={before_csv}"
                ),
            }
        )
        .execute()
    )
    if not session.data:
        raise HTTPException(status_code=400, detail="Could not create scan session")
    session_id = UUID(session.data[0]["id"])

    rows = [
        {
            "scan_session_id": str(session_id),
            "label": d.name,
            "confidence": d.confidence,
            "quantity_hint": d.quantity,
            "raw_payload": {
                "id": d.id,
                "category": d.category.value if hasattr(d.category, "value") else d.category,
                "unit": d.unit,
                "accepted": d.accepted,
                "provider": provider,
                "mock": mock,
            },
        }
        for d in detections
    ]
    if rows:
        client.table("recognition_results").insert(rows).execute()
    return session_id
