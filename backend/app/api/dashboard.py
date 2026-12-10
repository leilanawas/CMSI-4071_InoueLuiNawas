from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import get_current_user
from app.core.config import Settings, get_settings
from app.models.schemas import DashboardStats, UserOut
from app.services import inventory as inventory_service

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("", response_model=DashboardStats)
async def get_dashboard(
    current: Annotated[tuple[UserOut, str], Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> DashboardStats:
    user, token = current
    return inventory_service.dashboard_stats(settings, user, token)
