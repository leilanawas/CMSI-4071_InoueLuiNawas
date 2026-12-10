from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import get_current_user
from app.core.config import Settings, get_settings
from app.models.schemas import RecipeDetailOut, RecipeListOut, UserOut
from app.services import recipes as recipes_service

router = APIRouter(prefix="/recipes", tags=["recipes"])


@router.get("", response_model=RecipeListOut)
async def list_recipes(
    current: Annotated[tuple[UserOut, str], Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> RecipeListOut:
    """Suggest recipes from OpenAI (when configured) or the rule catalog."""
    user, token = current
    return recipes_service.list_recipe_suggestions(settings, user, token)


@router.get("/{recipe_id}", response_model=RecipeDetailOut)
async def get_recipe(
    recipe_id: str,
    current: Annotated[tuple[UserOut, str], Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> RecipeDetailOut:
    user, token = current
    return recipes_service.get_recipe_detail(settings, user, token, recipe_id)
