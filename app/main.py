"""Supabase-backed authentication demo API for FlyRank Week 4 (BE-03)."""

from typing import Any

import httpx
from fastapi import Body, Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from supabase_auth.errors import AuthApiError

from app.auth import require_user
from app.ai_triage import router as ai_triage_router
from app.config import get_settings
from app.schemas import Credentials
from app.supabase_client import get_supabase_client

app = FastAPI(
    title="Auth & AI Triage API",
    description=(
        "A small Supabase Auth API demonstrating signup, password login, "
        "JWT verification, protected routes, logout, and a schema-validated AI "
        "support-message triage endpoint."
    ),
    version="1.0.0",
    swagger_ui_parameters={"persistAuthorization": True},
)
app.include_router(ai_triage_router)


@app.exception_handler(HTTPException)
async def assignment_error_shape(request: Request, exc: HTTPException):
    """Keep assignment error bodies flat, e.g. {"error": "Access token required"}."""
    if isinstance(exc.detail, dict) and "error" in exc.detail:
        return JSONResponse(
            status_code=exc.status_code,
            content=exc.detail,
            headers=exc.headers,
        )
    return await http_exception_handler(request, exc)


@app.exception_handler(RequestValidationError)
async def input_validation_shape(request: Request, exc: RequestValidationError):
    """BE-07 input mistakes are 400s naming the field, before any provider call."""
    if request.url.path != "/ai/triage":
        return await request_validation_exception_handler(request, exc)
    errors = exc.errors()
    first = errors[0] if errors else {}
    field = str((first.get("loc") or ["request"])[-1])
    reason = first.get("msg", "invalid value")
    return JSONResponse(status_code=400, content={"error": f"Invalid field '{field}': {reason}", "field": field})


def _credentials(payload: dict[str, Any]) -> tuple[str, str]:
    email = payload.get("email")
    password = payload.get("password")
    if not isinstance(email, str) or not email.strip() or not isinstance(password, str) or not password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": "Email and password are required"},
        )
    return email.strip(), password


def _safe_user(user: Any) -> dict[str, Any]:
    """Return only the account fields this demo needs to show."""
    created_at = getattr(user, "created_at", None)
    confirmed_at = getattr(user, "email_confirmed_at", None)
    result = {
        "id": str(user.id),
        "email": user.email,
        "created_at": created_at,
        "email_confirmed_at": confirmed_at,
    }
    return jsonable_encoder(result)


@app.post("/auth/signup", status_code=status.HTTP_201_CREATED, tags=["Auth"], response_model=dict[str, Any])
def signup(payload: Credentials = Body(default=Credentials())):
    """Create a Supabase user account."""
    email, password = _credentials(payload.model_dump())
    client = get_supabase_client()
    try:
        result = client.auth.sign_up({"email": email, "password": password})
    except AuthApiError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": "Could not create account with those credentials"},
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Supabase authentication is temporarily unavailable.",
        ) from exc

    user = result.user
    if user is None:
        raise HTTPException(status_code=502, detail="Supabase did not return a user account.")
    return {"user": _safe_user(user)}


@app.post("/auth/login", tags=["Auth"], response_model=dict[str, str])
def login(payload: Credentials = Body(default=Credentials())):
    email, password = _credentials(payload.model_dump())
    client = get_supabase_client()
    try:
        result = client.auth.sign_in_with_password({"email": email, "password": password})
    except AuthApiError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": "Invalid login credentials"},
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Supabase authentication is temporarily unavailable.",
        ) from exc

    session = result.session
    if session is None:
        raise HTTPException(status_code=502, detail="Supabase did not return an authentication session.")
    return {
        "access_token": session.access_token,
        "refresh_token": session.refresh_token,
        "token_type": "bearer",
    }


@app.get("/public/info", tags=["Public"])
def public_info():
    return {"message": "Welcome stranger! This info is public."}


@app.get("/protected/profile", tags=["Protected"])
def protected_profile(user: dict[str, Any] = Depends(require_user)):
    return {"id": user["id"], "email": user["email"], "created_at": user["created_at"]}


@app.get("/protected/dashboard", tags=["Protected"])
def protected_dashboard(user: dict[str, Any] = Depends(require_user)):
    return {"message": "Welcome to your protected dashboard.", "user_id": user["id"]}


@app.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT, tags=["Auth"])
def logout(
    request: Request,
    user: dict[str, Any] = Depends(require_user),
):
    """Revoke the caller's current refresh-token session through Supabase Auth."""
    del user  # Dependency is intentionally retained for bearer verification first.
    settings = get_settings()
    credentials = request.headers.get("authorization", "").split(" ", 1)
    token = credentials[1].strip() if len(credentials) == 2 else ""
    if not token:
        raise HTTPException(status_code=401, detail={"error": "Access token required"})
    try:
        response = httpx.post(
            f"{settings.supabase_url}/auth/v1/logout?scope=local",
            headers={"apikey": settings.supabase_key, "Authorization": f"Bearer {token}"},
            timeout=10.0,
        )
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Could not sign out with Supabase.") from exc
    if response.status_code >= 400:
        raise HTTPException(status_code=502, detail="Supabase could not complete sign out.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)

