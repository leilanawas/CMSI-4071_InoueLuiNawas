"""Web Push helpers for lock-screen / system notifications."""

from __future__ import annotations

import json
import logging
from datetime import date

from fastapi import HTTPException

from app.core.config import Settings
from app.models.schemas import PushSendOut, PushStatusOut, PushSubscriptionIn, UserOut
from app.services import notifications as notifications_service
from app.services.mock_store import mock_store

logger = logging.getLogger(__name__)


def _vapid_private(raw: str, vapid_cls: type) -> object:
    """Return a py_vapid key object from PEM or urlsafe-base64 private key."""
    key = (raw or "").strip()
    if "BEGIN" in key:
        return vapid_cls.from_pem(key.encode("utf-8"))
    return vapid_cls.from_string(private_key=key)


def push_status(settings: Settings, user: UserOut) -> PushStatusOut:
    subs = mock_store.list_push_subscriptions(user.id)
    if not settings.push_enabled:
        return PushStatusOut(
            push_enabled=False,
            public_key=None,
            subscribed=False,
            message="Push is not configured (missing VAPID keys in backend/.env).",
        )
    auto = " Auto-alerts are on for expired / expiring items." if settings.push_auto_enabled else ""
    return PushStatusOut(
        push_enabled=True,
        public_key=settings.vapid_public_key,
        subscribed=len(subs) > 0,
        message=(
            "Lock-screen push is ready. Enable it in Settings (use installed PWA + HTTPS on phone)."
            if not subs
            else f"Push enabled ({len(subs)} device subscription(s)).{auto}"
        ),
    )


def subscribe(settings: Settings, user: UserOut, body: PushSubscriptionIn) -> PushStatusOut:
    if not settings.push_enabled:
        raise HTTPException(status_code=503, detail="Push not configured on server")
    keys = body.keys or {}
    if not keys.get("p256dh") or not keys.get("auth"):
        raise HTTPException(status_code=400, detail="Subscription keys.p256dh and keys.auth required")
    mock_store.save_push_subscription(
        user.id,
        {"endpoint": body.endpoint, "keys": {"p256dh": keys["p256dh"], "auth": keys["auth"]}},
    )
    # Clear dedupe so the next auto check can notify this newly subscribed device.
    mock_store.set_push_fingerprint(user.id, "")
    return push_status(settings, user)


def unsubscribe(settings: Settings, user: UserOut, endpoint: str | None = None) -> PushStatusOut:
    mock_store.remove_push_subscription(user.id, endpoint)
    return push_status(settings, user)


def _expiry_payload(
    settings: Settings,
    user: UserOut,
    token: str,
) -> tuple[str, str, str] | None:
    """Return (title, body, fingerprint) for expired/expiring alerts, or None."""
    listing = notifications_service.list_notifications(settings, user, token)
    urgent = [n for n in listing.notifications if n.kind in {"expired", "expiring"}]
    if not urgent:
        return None

    expired = [n for n in urgent if n.kind == "expired"]
    expiring = [n for n in urgent if n.kind == "expiring"]
    if expired:
        title = expired[0].title
        body = expired[0].body
        if expiring:
            body = f"{body} Also: {expiring[0].title}."
    else:
        title = expiring[0].title
        body = expiring[0].body
        if len(expiring) > 1:
            body = f"{body} (+{len(expiring) - 1} more)"

    fingerprint = f"{date.today().isoformat()}|" + ",".join(sorted(n.id for n in urgent))
    return title, body, fingerprint


def _deliver_push(settings: Settings, user: UserOut, title: str, body: str) -> PushSendOut:
    subs = mock_store.list_push_subscriptions(user.id)
    if not subs:
        return PushSendOut(sent=0, failed=0, message="No push subscription on this account.")

    try:
        from py_vapid import Vapid
        from pywebpush import WebPushException, webpush
    except ImportError as exc:
        raise HTTPException(status_code=503, detail="pywebpush not installed") from exc

    try:
        vapid_key = _vapid_private(settings.vapid_private_key or "", Vapid)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Invalid VAPID private key")
        raise HTTPException(status_code=500, detail="Invalid VAPID private key on server") from exc

    payload = json.dumps({"title": title, "body": body, "url": "/notifications"})
    sent = 0
    failed = 0
    dead: list[str] = []
    last_error = ""

    for sub in subs:
        try:
            webpush(
                subscription_info=sub,
                data=payload,
                vapid_private_key=vapid_key,
                vapid_claims={"sub": settings.vapid_subject},
            )
            sent += 1
        except WebPushException as exc:
            failed += 1
            last_error = str(exc)
            logger.warning("webpush failed: %s", exc)
            code = getattr(getattr(exc, "response", None), "status_code", None)
            if code in {404, 410} and sub.get("endpoint"):
                dead.append(sub["endpoint"])
        except Exception as exc:  # noqa: BLE001
            failed += 1
            last_error = str(exc)
            logger.warning("webpush error: %s", exc)

    for endpoint in dead:
        mock_store.remove_push_subscription(user.id, endpoint)

    if sent == 0 and failed > 0:
        msg = f"Push failed for {failed} device(s). {last_error[:160]}".strip()
    elif failed:
        msg = f"Sent to {sent} device(s), {failed} failed: {title}"
    else:
        msg = f"Sent lock-screen alert to {sent} device(s): {title}"

    return PushSendOut(sent=sent, failed=failed, message=msg)


def send_expiring_push(settings: Settings, user: UserOut, token: str) -> PushSendOut:
    """Manual test send — always delivers when there are expiry alerts."""
    if not settings.push_enabled:
        raise HTTPException(status_code=503, detail="Push not configured on server")

    payload = _expiry_payload(settings, user, token)
    if not payload:
        return PushSendOut(sent=0, failed=0, message="Nothing expiring soon — no push sent.")

    title, body, fingerprint = payload
    subs = mock_store.list_push_subscriptions(user.id)
    if not subs:
        raise HTTPException(
            status_code=400,
            detail="No push subscription yet. Enable lock-screen alerts in Settings first.",
        )

    result = _deliver_push(settings, user, title, body)
    if result.sent > 0:
        mock_store.set_push_fingerprint(user.id, fingerprint)
    return result


def maybe_auto_push_user(
    settings: Settings,
    user: UserOut,
    token: str,
    *,
    force: bool = False,
) -> PushSendOut | None:
    """Send expiry push if subscribed and alerts changed (or force). Safe to call often."""
    if not settings.push_enabled or not settings.push_auto_enabled:
        return None
    if not mock_store.list_push_subscriptions(user.id):
        return None

    payload = _expiry_payload(settings, user, token)
    if not payload:
        return None

    title, body, fingerprint = payload
    if not force and mock_store.get_push_fingerprint(user.id) == fingerprint:
        return None

    try:
        result = _deliver_push(settings, user, title, body)
    except HTTPException:
        logger.exception("auto push aborted for user %s", user.id)
        return None

    if result.sent > 0:
        mock_store.set_push_fingerprint(user.id, fingerprint)
        logger.info("auto push sent to %s: %s", user.id, title)
    return result


def notify_expiry_after_inventory_change(settings: Settings, user: UserOut, token: str) -> None:
    """Hook after inventory create/update/delete/confirm — non-blocking for callers."""
    try:
        maybe_auto_push_user(settings, user, token)
    except Exception:  # noqa: BLE001
        logger.exception("notify_expiry_after_inventory_change failed")


def run_auto_expiry_sweep(settings: Settings) -> int:
    """Check all subscribed users (mock mode) and push if needed. Returns sends."""
    if not settings.push_enabled or not settings.push_auto_enabled:
        return 0
    if not settings.use_mock:
        return 0

    sent_total = 0
    for user in mock_store.users_with_push_subscriptions():
        token = f"mock-token-{user.id}"
        result = maybe_auto_push_user(settings, user, token)
        if result and result.sent:
            sent_total += result.sent
    return sent_total
