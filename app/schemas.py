"""Request schemas for the auth endpoints."""

from typing import Any

from pydantic import BaseModel, Field


class Credentials(BaseModel):
    email: str | None = Field(default=None, description="Account email")
    password: str | None = Field(default=None, description="Account password")


class UserProfile(BaseModel):
    id: str
    email: str | None = None
    created_at: str | None = None


class SignupResult(BaseModel):
    user: dict[str, Any]


class LoginResult(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
