# BE-07 submission notes

## What this adds

`POST /ai/triage` accepts a support message and asks the configured Groq chat-completions API for a narrow classification. Pydantic validates the provider's JSON before the API returns it. The response always requires human review.

## Reliability controls

- Request schema rejects empty values, extra keys, and oversized subject/message fields.
- Output schema restricts category/urgency choices and bounds summary, rationale, and confidence.
- Provider timeout is configured by `AI_TIMEOUT_SECONDS` (default 15s).
- Transient failures retry at most three times with short backoff; permanent 4xx and invalid model outputs stop immediately.
- No key or provider response body is exposed in API errors.

## Live demo evidence

The owner completed a real Swagger call to `/ai/triage`; the supplied screenshot shows an HTTP 200 response with `review_required: true`. Include that screenshot as separate evidence if the portal permits it. The API key remains private in the owner's local `.env` and is intentionally absent from this package.

## Test coverage

`tests/test_ai_triage.py` contains eight deterministic test cases. They mock the provider HTTP response and do not need a live key.
