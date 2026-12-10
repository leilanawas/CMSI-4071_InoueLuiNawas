from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status

from app.api.deps import get_current_user
from app.core.config import Settings, get_settings
from app.models.schemas import InventoryItemCreate, InventoryItemOut, InventoryItemUpdate, UserOut
from app.services import inventory as inventory_service

router = APIRouter(prefix="/inventory", tags=["inventory"])


@router.get("", response_model=list[InventoryItemOut])
async def list_inventory(
    current: Annotated[tuple[UserOut, str], Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> list[InventoryItemOut]:
    user, token = current
    return inventory_service.list_items(settings, user, token)


@router.post("", response_model=InventoryItemOut, status_code=status.HTTP_201_CREATED)
async def create_inventory_item(
    payload: InventoryItemCreate,
    current: Annotated[tuple[UserOut, str], Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> InventoryItemOut:
    user, token = current
    return inventory_service.create_item(settings, user, token, payload)


@router.patch("/{item_id}", response_model=InventoryItemOut)
async def update_inventory_item(
    item_id: UUID,
    payload: InventoryItemUpdate,
    current: Annotated[tuple[UserOut, str], Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> InventoryItemOut:
    user, token = current
    return inventory_service.update_item(settings, user, token, item_id, payload)


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_inventory_item(
    item_id: UUID,
    current: Annotated[tuple[UserOut, str], Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> Response:
    user, token = current
    inventory_service.delete_item(settings, user, token, item_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
