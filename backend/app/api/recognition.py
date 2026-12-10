from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, UploadFile

from app.api.deps import get_current_user
from app.core.config import Settings, get_settings
from app.models.schemas import AnalyzeResponse, ConfirmRequest, ConfirmResponse, UserOut
from app.services import recognition as recognition_service

router = APIRouter(prefix="/recognition", tags=["recognition"])


@router.post("/analyze", response_model=AnalyzeResponse)
async def analyze(
    current: Annotated[tuple[UserOut, str], Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
    file: UploadFile = File(..., description="Fridge/food image (JPEG/PNG/WebP)"),
) -> AnalyzeResponse:
    user, token = current
    return await recognition_service.analyze_image(settings, user, token, file)


@router.post("/confirm", response_model=ConfirmResponse)
async def confirm(
    body: ConfirmRequest,
    current: Annotated[tuple[UserOut, str], Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ConfirmResponse:
    user, token = current
    return await recognition_service.confirm_detections(
        settings,
        user,
        token,
        body.scan_session_id,
        body.detections,
        body.removals,
    )


@router.get("/session/{session_id}")
async def get_session(
    session_id: UUID,
    current: Annotated[tuple[UserOut, str], Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict:
    """Debug/helper endpoint for mock sessions."""
    user, _ = current
    if not settings.use_mock:
        return {"detail": "Session lookup via API is mock-only in Phase 2; use Supabase for live data."}
    from app.services.mock_store import mock_store

    session = mock_store.get_scan_session(user.id, session_id)
    if not session:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Scan session not found")
    detections = mock_store.recognition_results.get(session_id, [])
    return {
        "session": {
            "id": str(session["id"]),
            "status": session["status"],
            "provider": session["provider"],
            "mock": session["mock"],
            "message": session["message"],
        },
        "detections": [d.model_dump() for d in detections],
    }
