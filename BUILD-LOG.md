# BE-07 build log — AI support triage

## Starting point

Extended the existing BE-03 FastAPI authentication demo in a separate copy so that its prior submission remains unchanged. The new route is independent of Supabase authentication and only needs the Groq API key; inherited auth routes still require their existing Supabase environment settings.

## Implementation decisions

- Chose support-message triage as a bounded judgement task: one input message, one category, urgency, concise explanation, and a confidence estimate.
- Used the Groq OpenAI-compatible chat completions endpoint and JSON mode. Kept the model name and base URL configurable.
- Added Pydantic request and response schemas, capped input lengths, and a required human-review flag.
- Added a 15-second default timeout and retries only for transient transport/timeouts, 408/425/429, and 5xx responses. The retry limit is capped at three attempts. Permanent 4xx and invalid model output fail closed.
- Added eight tests with a mock HTTP transport; these do not make real API calls.

## Live run verified by owner

After setting a private local `GROQ_API_KEY`, the owner ran `POST /ai/triage` in Swagger with a duplicate-charge example. The supplied Swagger screenshot shows HTTP 200 and a schema-shaped result (`category: billing`, `urgency: high`, `review_required: true`). This verifies one live provider call; it does not establish that the model's confidence is calibrated. The API key is not included in this package.

## Change log

- Reused the existing FastAPI app and HTTPX dependency.
- Added `app/ai_schemas.py`, `app/ai_triage.py`, and `tests/test_ai_triage.py`.
- Extended environment settings and added `.env.example`, `requirements-dev.txt`, setup instructions, and this log.
- First test collection found that the copied BE-03 app imported the old `gotrue.errors` path. Updated the copied auth modules to the installed `supabase_auth.errors` path.
- Ran `.venv\\Scripts\\python.exe -m pytest -q`: **8 passed**. The tests mock the provider and make no live model requests.

## Final packaged version — 2026-12-18

- Moved the system prompt into `prompts/triage-v1.md`; JSON-encoded the user subject and message as a separate user message.
- Added schema validation, one repair request, and JSONL quarantine records after a failed repair. A failed or malformed model answer is never returned as raw text.
- Added `LLM_STUB` and `LLM_ENABLED` controls, a 30-second default timeout (capped at 60), bounded transient retries, `Retry-After`, jitter, and structured token/cost logging.
- Extended the tests to isolate mock-call logs. The final unit run covers validation, retries, schema errors, and the live endpoint contract without provider calls.
- Ran the packaged `triage-v1` endpoint against eight hand-labelled synthetic cases on 2026-12-18: **8/8 category matches**. Input/output usage was 4,386/1,165 tokens; estimated cost was $0.00227453 at the configured model rates. The one-day projection is $2.84 for 10,000 requests, assuming the same input mix and no retries or repairs.
- This implementation was prepared with AI assistance at the project owner's request. The owner's API key stayed in the local `.env`; it was not copied into the repository or package.
