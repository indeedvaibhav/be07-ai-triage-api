"""AI-assisted support-message triage with schema validation and bounded failures."""

import asyncio
import email.utils
import json
import logging
import random
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import ValidationError

from app.ai_schemas import TriageDecision, TriageRequest, TriageResponse
from app.config import get_settings

router = APIRouter(tags=["AI judgement"])
ROOT = Path(__file__).resolve().parent.parent
PROMPT_VERSION = "triage-v1"
logger = logging.getLogger("be07.cost")


class AIProviderError(Exception):
    def __init__(self, status_code: int, message: str):
        self.status_code = status_code
        self.message = message
        super().__init__(message)


def _prompt() -> str:
    return (ROOT / "prompts" / "triage-v1.md").read_text(encoding="utf-8")


def _messages(payload: TriageRequest) -> list[dict[str, str]]:
    # Keep untrusted content separate from the system prompt and JSON-encode it.
    return [
        {"role": "system", "content": _prompt()},
        {"role": "user", "content": json.dumps(payload.model_dump(), ensure_ascii=False)},
    ]


def _parse_decision(raw: str) -> TriageDecision:
    text = raw.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("No JSON object found")
    return TriageDecision.model_validate_json(text[start : end + 1])


def _append_jsonl(path: Path, item: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(item, ensure_ascii=False) + "\n")


def _retry_after(response: httpx.Response) -> float | None:
    value = response.headers.get("Retry-After")
    if not value:
        return None
    try:
        return max(0.0, min(float(value), 60.0))
    except ValueError:
        try:
            when = email.utils.parsedate_to_datetime(value)
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            return max(0.0, min((when - datetime.now(timezone.utc)).total_seconds(), 60.0))
        except (TypeError, ValueError, OverflowError):
            return None


async def _call_provider(client: httpx.AsyncClient, body: dict[str, Any], headers: dict[str, str], url: str,
                         *, attempts: int, sleeper, settings, is_repair: bool = False,
                         rng=random.random) -> tuple[str, dict[str, int], float]:
    for attempt in range(attempts):
        started = time.perf_counter()
        try:
            response = await client.post(url, headers=headers, json=body)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            _cost_log(settings, {"input_tokens": 0, "output_tokens": 0}, elapsed_ms,
                      int(is_repair), outcome="timeout_or_transport_error")
            if attempt + 1 < attempts:
                await sleeper(min(4.0, 1.0 * (2**attempt)) + rng() * 0.25)
                continue
            raise AIProviderError(504, "AI provider timed out or could not be reached after retries.") from exc
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        if response.status_code in {408, 425, 429} or response.status_code >= 500:
            _cost_log(settings, {"input_tokens": 0, "output_tokens": 0}, elapsed_ms,
                      int(is_repair), status_code=response.status_code, outcome="retryable_http_error")
            if attempt + 1 < attempts:
                delay = _retry_after(response) if response.status_code == 429 else None
                await sleeper(delay if delay is not None else min(4.0, 1.0 * (2**attempt)) + rng() * 0.25)
                continue
            raise AIProviderError(502, "AI provider remained unavailable after the retry limit.")
        if response.is_error:
            # In particular, 400/401/403 never retry: repeated credentials errors do not heal.
            _cost_log(settings, {"input_tokens": 0, "output_tokens": 0}, elapsed_ms,
                      int(is_repair), status_code=response.status_code, outcome="non_retryable_http_error")
            raise AIProviderError(502, "AI provider rejected the request; check provider settings.")
        try:
            data = response.json()
            raw = data["choices"][0]["message"]["content"]
            if not isinstance(raw, str):
                raise ValueError("Model response content was not text")
            usage = data.get("usage") or {}
            tokens = {
                "input_tokens": int(usage.get("prompt_tokens", 0) or 0),
                "output_tokens": int(usage.get("completion_tokens", 0) or 0),
            }
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            _cost_log(settings, {"input_tokens": 0, "output_tokens": 0}, elapsed_ms,
                      int(is_repair), status_code=response.status_code, outcome="invalid_provider_envelope")
            raise AIProviderError(502, "AI provider returned an unreadable response.") from exc
        return raw, tokens, elapsed_ms
    raise AIProviderError(502, "AI provider request stopped after the retry limit.")


def _cost_log(settings, tokens: dict[str, int], duration_ms: int, repair_count: int,
              *, status_code: int | None = None, outcome: str = "success") -> None:
    record = {
        "event": "llm_call", "prompt_version": PROMPT_VERSION, "model": settings.groq_model,
        "input_tokens": tokens["input_tokens"], "output_tokens": tokens["output_tokens"],
        "duration_ms": duration_ms, "repair_count": repair_count, "outcome": outcome,
    }
    if status_code is not None:
        record["http_status"] = status_code
    record["estimated_cost_usd"] = round(
        tokens["input_tokens"] * settings.cost_input_usd_per_1m / 1_000_000
        + tokens["output_tokens"] * settings.cost_output_usd_per_1m / 1_000_000,
        10,
    )
    _append_jsonl(ROOT / "logs" / "cost.jsonl", record)
    logger.info(json.dumps(record))


def _quarantine(payload: TriageRequest, raw: str, error: str) -> None:
    _append_jsonl(ROOT / "logs" / "quarantine.jsonl", {
        "input": payload.model_dump(), "raw_output": raw, "validation_error": error,
        "prompt_version": PROMPT_VERSION, "created_at": datetime.now(timezone.utc).isoformat(),
    })


async def classify_message(payload: TriageRequest, *, transport: httpx.AsyncBaseTransport | None = None,
                           sleeper=asyncio.sleep, settings=None, rng=random.random) -> TriageResponse:
    settings = settings or get_settings()
    stub = TriageDecision(category="billing", urgency="normal", summary="Stub triage result.",
                          rationale="Deterministic development response; no model call was made.", confidence=0.5)
    if settings.llm_stub:
        return TriageResponse(**stub.model_dump())
    if not settings.llm_enabled:
        fallback = TriageDecision(category="other", urgency="normal", summary="AI triage is disabled.",
                                  rationale="The deterministic fallback is active; human review is required.", confidence=0.0)
        return TriageResponse(**fallback.model_dump())
    if not settings.groq_api_key:
        raise AIProviderError(503, "AI provider is not configured. Set GROQ_API_KEY.")

    attempts = max(1, min(settings.ai_max_attempts, 3))
    timeout = httpx.Timeout(max(1.0, min(settings.ai_timeout_seconds, 60.0)))
    url = f"{settings.groq_base_url}/chat/completions"
    headers = {"Authorization": f"Bearer {settings.groq_api_key}", "Content-Type": "application/json"}
    body = {"model": settings.groq_model, "messages": _messages(payload), "temperature": 0,
            "max_completion_tokens": 400, "response_format": {"type": "json_object"}}

    async with httpx.AsyncClient(timeout=timeout, transport=transport) as client:
        raw, usage, duration = await _call_provider(client, body, headers, url, attempts=attempts,
                                                    sleeper=sleeper, settings=settings, rng=rng)
        repair_count = 0
        try:
            decision = _parse_decision(raw)
        except (ValueError, ValidationError) as first_error:
            repair_count = 1
            _cost_log(settings, usage, duration, repair_count)
            repair_body = dict(body)
            repair_body["messages"] = _messages(payload) + [
                {"role": "assistant", "content": raw},
                {"role": "user", "content": (
                    "Your previous answer was rejected for this reason: " + str(first_error) +
                    ". Return only corrected JSON matching the required schema."
                )},
            ]
            repair_raw, repair_usage, repair_duration = await _call_provider(
                client, repair_body, headers, url, attempts=attempts, sleeper=sleeper,
                settings=settings, is_repair=True, rng=rng)
            usage = {key: usage[key] + repair_usage[key] for key in usage}
            duration += repair_duration
            try:
                decision = _parse_decision(repair_raw)
            except (ValueError, ValidationError) as final_error:
                _cost_log(settings, repair_usage, repair_duration, repair_count)
                _quarantine(payload, repair_raw, str(final_error))
                raise AIProviderError(422, "AI output failed validation after one repair; the result was quarantined.") from final_error
            _cost_log(settings, repair_usage, repair_duration, repair_count)
        else:
            _cost_log(settings, usage, duration, repair_count)
        return TriageResponse(**decision.model_dump())


@router.post("/ai/triage", response_model=TriageResponse, summary="Classify a support message for human review")
async def triage_message(payload: TriageRequest) -> TriageResponse:
    """Return a schema-checked suggestion. A human must make the final decision."""
    try:
        return await classify_message(payload)
    except AIProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"error": exc.message}) from exc
