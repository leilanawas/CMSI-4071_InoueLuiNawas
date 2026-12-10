from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import get_current_user
from app.core.config import Settings, get_settings
from app.models.schemas import (
    NotificationListOut,
    NotificationOut,
    NotificationPrefsOut,
    NotificationPrefsUpdate,
    PushSendOut,
    PushStatusOut,
    PushSubscriptionIn,
    UserOut,
)
from app.services import notifications as notifications_service
from app.services import push as push_service

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("", response_model=NotificationListOut)
async def list_notifications(
    current: Annotated[tuple[UserOut, str], Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> NotificationListOut:
    user, token = current
    return notifications_service.list_notifications(settings, user, token)


@router.get("/prefs", response_model=NotificationPrefsOut)
async def get_prefs(
    current: Annotated[tuple[UserOut, str], Depends(get_current_user)],
) -> NotificationPrefsOut:
    user, _ = current
    return notifications_service.get_prefs(user)


@router.put("/prefs", response_model=NotificationPrefsOut)
async def put_prefs(
    body: NotificationPrefsUpdate,
    current: Annotated[tuple[UserOut, str], Depends(get_current_user)],
) -> NotificationPrefsOut:
    user, _ = current
    return notifications_service.update_prefs(user, body)


@router.post("/read-all", response_model=NotificationListOut)
async def read_all(
    current: Annotated[tuple[UserOut, str], Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> NotificationListOut:
    user, token = current
    return notifications_service.mark_all_read(settings, user, token)


@router.get("/push/status", response_model=PushStatusOut)
async def push_status(
    current: Annotated[tuple[UserOut, str], Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> PushStatusOut:
    user, _ = current
    return push_service.push_status(settings, user)


@router.post("/push/subscribe", response_model=PushStatusOut)
async def push_subscribe(
    body: PushSubscriptionIn,
    current: Annotated[tuple[UserOut, str], Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> PushStatusOut:
    user, _ = current
    return push_service.subscribe(settings, user, body)


@router.post("/push/unsubscribe", response_model=PushStatusOut)
async def push_unsubscribe(
    current: Annotated[tuple[UserOut, str], Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> PushStatusOut:
    user, _ = current
    return push_service.unsubscribe(settings, user)


@router.post("/push/send-expiring", response_model=PushSendOut)
async def push_send_expiring(
    current: Annotated[tuple[UserOut, str], Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> PushSendOut:
    """Send a lock-screen push summarizing expired / expiring-soon items."""
    user, token = current
    return push_service.send_expiring_push(settings, user, token)


@router.post("/{notification_id}/read", response_model=NotificationOut)
async def read_one(
    notification_id: str,
    current: Annotated[tuple[UserOut, str], Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> NotificationOut:
    user, token = current
    return notifications_service.mark_read(settings, user, token, notification_id)
