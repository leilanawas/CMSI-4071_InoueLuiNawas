from functools import lru_cache
from typing import Any

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Stockd API"
    cors_origins: str = "http://localhost:5174,http://127.0.0.1:5174"

    supabase_url: str | None = None
    supabase_anon_key: str | None = None
    supabase_service_role_key: str | None = None
    supabase_jwt_secret: str | None = None

    # Force mock even if Supabase vars exist
    mock_mode: bool | None = None

    # Vision (Phase 2) — OpenAI-compatible chat completions with image input
    openai_api_key: str | None = None
    openai_base_url: str = "https://api.openai.com/v1"
    openai_vision_model: str = "gpt-4o-mini"
    force_mock_vision: bool | None = None
    max_upload_bytes: int = 5 * 1024 * 1024  # 5 MB

    # Recipes — auto uses OpenAI when a key is set, else the rule catalog
    # auto | openai | catalog
    recipe_provider: str = "auto"
    openai_recipe_model: str = "gpt-4o-mini"

    # Jev (TypeSafe) — experimental image decisions for Live Track / Scan prototype
    typesafe_api_key: str | None = None
    typesafe_model: str = "jev-preview"  # jev-1.14.0 images/box; or jev-latest
    # auto | openai | jev | mock
    vision_provider: str = "auto"
    jev_noul_threshold: float = 0.55

    # Web Push (lock-screen alerts) — VAPID
    vapid_public_key: str | None = None
    vapid_private_key: str | None = None
    vapid_subject: str = "mailto:demo@stockd.app"
    # Auto-push expired / expiring items (needs VAPID + device subscribe)
    push_auto_enabled: bool = True
    push_auto_interval_seconds: int = 300  # 5 min; also fires after inventory changes

    @field_validator(
        "mock_mode",
        "force_mock_vision",
        "openai_api_key",
        "typesafe_api_key",
        "supabase_url",
        "supabase_anon_key",
        "supabase_service_role_key",
        "supabase_jwt_secret",
        "vapid_public_key",
        "vapid_private_key",
        mode="before",
    )
    @classmethod
    def empty_str_to_none(cls, v: Any) -> Any:
        if isinstance(v, str) and v.strip() == "":
            return None
        return v

    @field_validator("vapid_private_key", mode="before")
    @classmethod
    def unescape_pem_newlines(cls, v: Any) -> Any:
        if isinstance(v, str):
            return v.replace("\\n", "\n")
        return v

    @property
    def push_enabled(self) -> bool:
        return bool(self.vapid_public_key and self.vapid_private_key)

    @property
    def use_mock(self) -> bool:
        if self.mock_mode is True:
            return True
        if self.mock_mode is False:
            return False
        return not (
            self.supabase_url
            and self.supabase_anon_key
            and self.supabase_jwt_secret
        )

    @property
    def resolved_vision_provider(self) -> str:
        """Which recognition backend to use: mock | openai | jev."""
        if self.force_mock_vision is True:
            return "mock"
        mode = (self.vision_provider or "auto").strip().lower()
        if mode == "mock":
            return "mock"
        if mode == "jev":
            return "jev" if self.typesafe_api_key else "mock"
        if mode == "openai":
            return "openai" if self.openai_api_key else "mock"
        # auto: prefer OpenAI when set, else Jev prototype, else mock
        if self.openai_api_key:
            return "openai"
        if self.typesafe_api_key:
            return "jev"
        return "mock"

    @property
    def use_mock_vision(self) -> bool:
        return self.resolved_vision_provider == "mock"

    @property
    def use_jev_vision(self) -> bool:
        return self.resolved_vision_provider == "jev"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def resolved_recipe_provider(self) -> str:
        """Which recipe backend to use: openai | catalog."""
        mode = (self.recipe_provider or "auto").strip().lower()
        if mode == "catalog":
            return "catalog"
        if mode == "openai":
            return "openai" if self.openai_api_key else "catalog"
        # auto
        return "openai" if self.openai_api_key else "catalog"


@lru_cache
def get_settings() -> Settings:
    return Settings()
