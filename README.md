# BE-07 — Support message triage

This FastAPI endpoint takes one support subject and message and suggests a category, urgency, short reason, and confidence in checked JSON. Every result is marked for human review. It never sends a reply, changes an account, or resolves a ticket; a person makes the decision.

## Run it

Python 3.10+ is required. Install the dependencies, copy `.env.example` to `.env`, and set a private Groq key. `.env` is git-ignored.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
# Put your GROQ_API_KEY in .env, then:
.\.venv\Scripts\python.exe -m app.hello
.\.venv\Scripts\python.exe -m app
```

The API is at `http://127.0.0.1:8000`; interactive docs are at `/docs`.

## Copy-paste request and observed response

```bash
curl -X POST http://127.0.0.1:8000/ai/triage \
  -H 'Content-Type: application/json' \
  -d '{"subject":"Charged twice for one order","message":"My card shows two charges for the same order. Could you check?"}'
```

Deliberately broken input (missing `subject`; it must be rejected before the model call):

```bash
curl -i -X POST http://127.0.0.1:8000/ai/triage \
  -H 'Content-Type: application/json' \
  -d '{"message":"I was charged twice."}'
```

Observed live response from the packaged endpoint (Groq, `openai/gpt-oss-120b`):

```json
{
  "category": "billing",
  "urgency": "high",
  "summary": "Customer reports a duplicate charge for one order.",
  "rationale": "Two charges appear for the same order, indicating a billing error that needs prompt attention.",
  "confidence": 0.96,
  "review_required": true
}
```

Model wording can vary. This is an observed example, not a deterministic promise.

## Job card

See [`JOB-CARD.md`](JOB-CARD.md). The output schema is defined in `app/ai_schemas.py`; categories and urgency are closed lists. It must never invent a category, claim to act on a ticket, expose secrets, or decide for the human. When uncertain, it uses `other` with lower confidence. Every response sets `review_required` to `true`.

## Provider and configuration

The observed live run used Groq's OpenAI-compatible API and `openai/gpt-oss-120b`. To switch to another compatible endpoint, change only these three environment variables: `GROQ_API_KEY` (credential for that provider), `GROQ_BASE_URL` (provider endpoint), and `GROQ_MODEL` (model ID). Do not put credentials in source files. The HTTPX client is used directly, so there are no hidden SDK retries; retries are implemented here.

## Validation and failure behavior

- Invalid request fields are rejected as HTTP 400 before any model call.
- `LLM_STUB=1` returns a schema-valid deterministic development response without calling a provider.
- `LLM_ENABLED=false` disables provider calls and returns a deterministic, review-required fallback.
- Model text is parsed and checked against Pydantic; malformed or out-of-list output gets exactly one repair call, then HTTP 422 and a record in `logs/quarantine.jsonl`.
- The provider timeout is capped at 60 seconds. Timeouts, 408/425/429, and 5xx responses may retry up to three attempts with exponential backoff and jitter. `Retry-After` is honored for 429. 400/401/403 are never retried.
- `logs/cost.jsonl` records prompt version, model, input/output tokens, elapsed milliseconds, and whether a repair was needed. Logs contain synthetic request text only in quarantine; don't send real customer data to this demo.

## Evaluation

`evals/cases.json` contains eight hand-labelled synthetic cases: billing, account, bug, feature request, ambiguous input, and a prompt-injection attempt. Run the suite against the local live endpoint with:

```powershell
.\.venv\Scripts\python.exe .\evals\run_eval.py
```

**Live eval score:** 8/8 expected categories matched on 2026-12-18 with prompt version `triage-v1` and model `openai/gpt-oss-120b`. The eight synthetic cases, outcomes, token totals, and cost estimate are recorded in [`evals/results-2026-12-18.json`](evals/results-2026-12-18.json). This is a small task-specific sample, not a claim of general accuracy.

**Surprise:** The vague help request and the prompt-injection message both landed in `other`; the injection case still received confidence `1.0`. The system kept the closed category, but the confidence score should not be read as calibrated certainty.

## One-call cost and 10,000/day estimate

The packaged application writes one line per successful model call to `logs/cost.jsonl`: prompt version, model, input/output tokens, duration, repair flag, and estimated USD cost. Example line from the live eval:

```json
{"event":"llm_call","prompt_version":"triage-v1","model":"openai/gpt-oss-120b","input_tokens":546,"output_tokens":137,"duration_ms":785,"repair_count":0,"estimated_cost_usd":0.00027745}
```

The eight eval calls used 4,386 input and 1,165 output tokens, estimated at **$0.00227453 total** or **$0.0002843162 per request**. At 10,000 requests/day, a simple same-mix projection is **about $2.84/day**. It assumes no retries or repair calls and excludes rate-limit/plan effects. Rates are configurable; the defaults are $0.33 / 1M input tokens and $0.71 / 1M output tokens for Groq's `openai/gpt-oss-120b`. Confirm current prices before using another model. [Groq model pricing](https://console.groq.com/docs/model/openai/gpt-oss-120b).

## Tests

The deterministic unit suite uses a mock provider transport and makes no paid/live requests:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

## What I'd fix with another day

I would add a small human-reviewed set of real, anonymized support examples and measure category agreement and confidence calibration before using this outside a demonstration. The current evaluation labels are synthetic and not production evidence.
