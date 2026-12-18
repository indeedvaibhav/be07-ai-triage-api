"""Reusable bearer-token authentication dependency."""

from typing import Any

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from supabase_auth.errors import AuthApiError

from app.supabase_client import get_supabase_client

bearer_scheme = HTTPBearer(
    auto_error=False,
    scheme_name="SupabaseBearerAuth",
    bearerFormat="JWT",
    description="Supabase access token",
)


def require_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict[str, Any]:
    """Validate the presented JWT against Supabase and return safe user fields."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": "Access token required"},
            headers={"WWW-Authenticate": "Bearer"},
        )

    client = get_supabase_client()
    try:
        response = client.auth.get_user(credentials.credentials)
        user = response.user
    except AuthApiError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": "Invalid or expired token"},
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except Exception as exc:
        # Provider/network failures must not accidentally grant protected access.
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not verify the access token with Supabase.",
        ) from exc

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": "Invalid or expired token"},
            headers={"WWW-Authenticate": "Bearer"},
        )

    created_at = user.created_at
    if created_at is not None and hasattr(created_at, "isoformat"):
        created_at = created_at.isoformat()

    return {
        "id": str(user.id),
        "email": user.email,
        "created_at": str(created_at) if created_at is not None else None,
    }
