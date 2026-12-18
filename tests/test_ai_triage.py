"""Eight deterministic cases for the BE-07 judgement endpoint."""

import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest
from httpx import ASGITransport, AsyncClient

from app.ai_schemas import TriageRequest
from app.ai_triage import AIProviderError, classify_message
from app.main import app


@pytest.fixture(autouse=True)
def disable_log_files_in_unit_tests(monkeypatch):
    # Mock-provider tests must not leave cost/quarantine records that look like live usage.
    monkeypatch.setattr("app.ai_triage._cost_log", lambda *args, **kwargs: None)
    monkeypatch.setattr("app.ai_triage._quarantine", lambda *args, **kwargs: None)


def settings(**overrides):
    values = {
        "groq_api_key": "test-key",
        "groq_base_url": "https://api.groq.com/openai/v1",
        "groq_model": "test-model",
        "ai_timeout_seconds": 2.0,
        "ai_max_attempts": 3,
        "llm_stub": False,
        "llm_enabled": True,
        "cost_input_usd_per_1m": 0.33,
        "cost_output_usd_per_1m": 0.71,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def completion(content):
    return httpx.Response(
        200,
    json={"choices": [{"message": {"content": content}}], "usage": {"prompt_tokens": 12, "completion_tokens": 8}},
    )


VALID = json.dumps({
    "category": "billing",
    "urgency": "normal",
    "summary": "Customer asks about a duplicate charge.",
    "rationale": "The message describes two charges for one order.",
    "confidence": 0.91,
})


async def no_wait(_seconds):
    return None


class TestTriage:
    @pytest.mark.asyncio
    async def test_01_valid_provider_answer_is_returned_with_review_flag(self):
        transport = httpx.MockTransport(lambda request: completion(VALID))
        result = await classify_message(
            TriageRequest(subject="Duplicate charge", message="I was billed twice."),
            transport=transport, sleeper=no_wait, settings=settings(),
        )
        assert result.category == "billing"
        assert result.confidence == 0.91
        assert result.review_required is True

    @pytest.mark.asyncio
    async def test_02_invalid_category_gets_one_repair(self):
        invalid = json.dumps({
            "category": "refund_now", "urgency": "normal", "summary": "Request",
            "rationale": "Not an allowed category.", "confidence": 0.8,
        })
        replies = iter([invalid, VALID])
        result = await classify_message(TriageRequest(subject="Help", message="Refund"),
            transport=httpx.MockTransport(lambda request: completion(next(replies))), sleeper=no_wait, settings=settings())
        assert result.category == "billing"

    @pytest.mark.asyncio
    async def test_03_malformed_json_is_rejected(self):
        replies = iter(["not-json", VALID])
        result = await classify_message(TriageRequest(subject="Help", message="Please help"),
            transport=httpx.MockTransport(lambda request: completion(next(replies))), sleeper=no_wait, settings=settings())
        assert result.category == "billing"

    @pytest.mark.asyncio
    async def test_04_rate_limit_retries_once_then_succeeds(self):
        calls = 0

        def handler(request):
            nonlocal calls
            calls += 1
            return httpx.Response(429) if calls == 1 else completion(VALID)

        result = await classify_message(TriageRequest(subject="Help", message="Charged twice"), transport=httpx.MockTransport(handler), sleeper=no_wait, settings=settings())
        assert result.category == "billing"
        assert calls == 2

    @pytest.mark.asyncio
    async def test_05_server_errors_stop_after_three_attempts(self):
        calls = 0

        def handler(request):
            nonlocal calls
            calls += 1
            return httpx.Response(503)

        with pytest.raises(AIProviderError) as error:
            await classify_message(TriageRequest(subject="Help", message="Issue"), transport=httpx.MockTransport(handler), sleeper=no_wait, settings=settings())
        assert calls == 3
        assert error.value.status_code == 502

    @pytest.mark.asyncio
    async def test_06_timeout_stops_after_three_attempts(self):
        calls = 0

        def handler(request):
            nonlocal calls
            calls += 1
            raise httpx.ReadTimeout("simulated timeout", request=request)

        with pytest.raises(AIProviderError) as error:
            await classify_message(TriageRequest(subject="Help", message="Issue"), transport=httpx.MockTransport(handler), sleeper=no_wait, settings=settings())
        assert calls == 3
        assert error.value.status_code == 504

    @pytest.mark.asyncio
    async def test_07_permanent_client_error_is_not_retried(self):
        calls = 0

        def handler(request):
            nonlocal calls
            calls += 1
            return httpx.Response(400)

        with pytest.raises(AIProviderError) as error:
            await classify_message(TriageRequest(subject="Help", message="Issue"), transport=httpx.MockTransport(handler), sleeper=no_wait, settings=settings())
        assert calls == 1
        assert error.value.status_code == 502

    @pytest.mark.asyncio
    async def test_08_http_endpoint_rejects_invalid_input_before_calling_provider(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post("/ai/triage", json={"subject": "", "message": "hello"})
        assert response.status_code == 400
        assert response.json()["field"] == "subject"
