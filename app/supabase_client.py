"""Lazy Supabase client factory; missing credentials never crash OpenAPI startup."""

from functools import lru_cache

from fastapi import HTTPException, status
from supabase import Client, create_client

from app.config import get_settings


@lru_cache(maxsize=1)
def get_supabase_client() -> Client:
    settings = get_settings()
    if not settings.supabase_url or not settings.supabase_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase is not configured. Set SUPABASE_URL and SUPABASE_KEY.",
        )
    try:
        return create_client(settings.supabase_url, settings.supabase_key)
    except Exception as exc:
        # Do not include keys or provider response details in client-facing errors.
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not initialize the Supabase client.",
        ) from exc
