from functools import lru_cache

from supabase import Client, create_client

from app.core.config import get_settings


@lru_cache
def get_supabase_admin() -> Client | None:
    settings = get_settings()
    if settings.use_mock:
        return None
    key = settings.supabase_service_role_key or settings.supabase_anon_key
    if not settings.supabase_url or not key:
        return None
    return create_client(settings.supabase_url, key)


def get_supabase_user_client(access_token: str) -> Client | None:
    settings = get_settings()
    if settings.use_mock or not settings.supabase_url or not settings.supabase_anon_key:
        return None
    client = create_client(settings.supabase_url, settings.supabase_anon_key)
    client.postgrest.auth(access_token)
    return client
