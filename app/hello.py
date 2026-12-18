"""Stage 0 smoke check: call the configured chat endpoint and print its reply."""

import httpx

from app.config import get_settings


def main() -> int:
    settings = get_settings()
    if not settings.groq_api_key:
        raise SystemExit("Set GROQ_API_KEY in .env before running this smoke check.")
    response = httpx.post(
        f"{settings.groq_base_url}/chat/completions",
        headers={"Authorization": f"Bearer {settings.groq_api_key}"},
        json={"model": settings.groq_model,
              "messages": [{"role": "user", "content": "Reply with exactly the word: ready"}],
              "temperature": 0, "max_completion_tokens": 10},
        timeout=min(max(settings.ai_timeout_seconds, 1.0), 60.0),
    )
    response.raise_for_status()
    text = response.json()["choices"][0]["message"]["content"]
    print(text)
    return 0 if "ready" in text.lower() else 1


if __name__ == "__main__":
    raise SystemExit(main())
