"""Background loop that auto-sends lock-screen expiry alerts."""

from __future__ import annotations

import asyncio
import logging

from app.core.config import get_settings
from app.services import push as push_service

logger = logging.getLogger(__name__)


async def auto_push_loop(stop: asyncio.Event) -> None:
    """Periodically sweep subscribed users for expired / expiring items."""
    # Short delay so startup isn't blocked by first push attempts.
    try:
        await asyncio.wait_for(stop.wait(), timeout=20)
        return
    except asyncio.TimeoutError:
        pass

    while not stop.is_set():
        settings = get_settings()
        interval = max(60, int(settings.push_auto_interval_seconds or 300))
        if settings.push_enabled and settings.push_auto_enabled:
            try:
                sent = await asyncio.to_thread(push_service.run_auto_expiry_sweep, settings)
                if sent:
                    logger.info("auto expiry sweep sent %s notification(s)", sent)
            except Exception:  # noqa: BLE001
                logger.exception("auto expiry sweep failed")
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval)
            return
        except asyncio.TimeoutError:
            continue
