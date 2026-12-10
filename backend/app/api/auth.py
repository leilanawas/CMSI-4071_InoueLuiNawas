from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_current_user
from app.core.config import Settings, get_settings
from app.models.schemas import AuthRequest, AuthResponse, UserOut
from app.services.mock_store import mock_store
from app.services.supabase_client import get_supabase_admin

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/signup", response_model=AuthResponse)
async def signup(body: AuthRequest, settings: Annotated[Settings, Depends(get_settings)]) -> AuthResponse:
    if settings.use_mock:
        try:
            token, user = mock_store.signup(body.email, body.password, body.display_name)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return AuthResponse(access_token=token, user=user, mock=True)

    client = get_supabase_admin()
    if not client:
        raise HTTPException(status_code=503, detail="Supabase not configured")
    try:
        result = client.auth.sign_up(
            {
                "email": body.email,
                "password": body.password,
                "options": {"data": {"display_name": body.display_name or body.email.split("@")[0]}},
            }
        )
    except Exception as exc:  # noqa: BLE001 — surface provider errors cleanly
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if not result.session or not result.user:
        raise HTTPException(
            status_code=400,
            detail="Signup created user but no session (check email confirmation settings).",
        )
    user = UserOut(
        id=result.user.id,
        email=result.user.email or body.email,
        display_name=(result.user.user_metadata or {}).get("display_name"),
    )
    return AuthResponse(access_token=result.session.access_token, user=user, mock=False)


@router.post("/login", response_model=AuthResponse)
async def login(body: AuthRequest, settings: Annotated[Settings, Depends(get_settings)]) -> AuthResponse:
    if settings.use_mock:
        try:
            token, user = mock_store.login(body.email, body.password)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
        return AuthResponse(access_token=token, user=user, mock=True)

    client = get_supabase_admin()
    if not client:
        raise HTTPException(status_code=503, detail="Supabase not configured")
    try:
        result = client.auth.sign_in_with_password({"email": body.email, "password": body.password})
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=401, detail="Invalid email or password") from exc

    if not result.session or not result.user:
        raise HTTPException(status_code=401, detail="Invalid email or password")
    user = UserOut(
        id=result.user.id,
        email=result.user.email or body.email,
        display_name=(result.user.user_metadata or {}).get("display_name"),
    )
    return AuthResponse(access_token=result.session.access_token, user=user, mock=False)


@router.get("/me", response_model=UserOut)
async def me(current: Annotated[tuple[UserOut, str], Depends(get_current_user)]) -> UserOut:
    user, _ = current
    return user
