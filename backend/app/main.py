import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api import auth, dashboard, inventory, notifications, recipes, recognition
from app.core.config import get_settings
from app.models.schemas import HealthOut
from app.services.push_scheduler import auto_push_loop

_boot = get_settings()


def _frontend_dist() -> Path | None:
    """Built Vite app (production / Docker). Local `npm run dev` does not need this."""
    env = os.environ.get("FRONTEND_DIST", "").strip()
    candidates = [Path(env)] if env else []
    # backend/app/main.py → repo root is parents[2]
    candidates.append(Path(__file__).resolve().parents[2] / "frontend" / "dist")
    for path in candidates:
        if path.is_dir() and (path / "index.html").is_file():
            return path
    return None


@asynccontextmanager
async def lifespan(_app: FastAPI):
    stop = asyncio.Event()
    task: asyncio.Task | None = None
    settings = get_settings()
    if settings.push_enabled and settings.push_auto_enabled:
        task = asyncio.create_task(auto_push_loop(stop), name="stockd-auto-push")
    yield
    stop.set()
    if task is not None:
        await task


app = FastAPI(title=_boot.app_name, version="0.3.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_boot.cors_origin_list or ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router, prefix="/api")
app.include_router(inventory.router, prefix="/api")
app.include_router(dashboard.router, prefix="/api")
app.include_router(recognition.router, prefix="/api")
app.include_router(recipes.router, prefix="/api")
app.include_router(notifications.router, prefix="/api")


@app.get("/api/health", response_model=HealthOut)
async def health() -> HealthOut:
    settings = get_settings()
    return HealthOut(
        status="ok",
        mock_mode=settings.use_mock,
        vision_mock=settings.use_mock_vision,
        vision_provider=settings.resolved_vision_provider,
        app=settings.app_name,
    )


_STATIC = _frontend_dist()
if _STATIC is not None:
    assets = _STATIC / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.get("/")
    async def spa_index() -> FileResponse:
        return FileResponse(_STATIC / "index.html")

    @app.get("/{full_path:path}")
    async def spa_fallback(full_path: str) -> FileResponse:
        # API routes are registered above; this only catches non-API GETs.
        candidate = _STATIC / full_path
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(_STATIC / "index.html")

