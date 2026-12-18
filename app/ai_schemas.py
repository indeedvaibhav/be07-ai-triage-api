"""Strict request/response contracts for the AI judgement endpoint."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class TriageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject: str = Field(min_length=1, max_length=180)
    message: str = Field(min_length=1, max_length=4000)


class TriageDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    category: Literal["account", "billing", "bug", "feature_request", "other"]
    urgency: Literal["low", "normal", "high"]
    summary: str = Field(min_length=1, max_length=240)
    rationale: str = Field(min_length=1, max_length=300)
    confidence: float = Field(ge=0.0, le=1.0)


class TriageResponse(TriageDecision):
    review_required: Literal[True] = True
