"""Environment-backed settings for the authentication API."""

import os
from dataclasses import dataclass
from functools import lru_cache

from dotenv import load_dotenv

load_dotenv(os.getenv("BE07_ENV_FILE") or None)


@dataclass(frozen=True)
class Settings:
    supabase_url: str
    supabase_key: str
    port: int
    groq_api_key: str
    groq_base_url: str
    groq_model: str
    ai_timeout_seconds: float
    ai_max_attempts: int
    llm_stub: bool
    llm_enabled: bool
    cost_input_usd_per_1m: float
    cost_output_usd_per_1m: float


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings(
        supabase_url=os.getenv("SUPABASE_URL", "").rstrip("/"),
        supabase_key=os.getenv("SUPABASE_KEY", ""),
        port=int(os.getenv("PORT", "8000")),
        groq_api_key=os.getenv("GROQ_API_KEY", ""),
        groq_base_url=os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/"),
        groq_model=os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"),
        ai_timeout_seconds=float(os.getenv("AI_TIMEOUT_SECONDS", "15")),
        ai_max_attempts=int(os.getenv("AI_MAX_ATTEMPTS", "3")),
        llm_stub=os.getenv("LLM_STUB", "0").lower() in {"1", "true", "yes"},
        llm_enabled=os.getenv("LLM_ENABLED", "true").lower() not in {"0", "false", "no"},
        cost_input_usd_per_1m=float(os.getenv("COST_INPUT_USD_PER_1M", "0.33")),
        cost_output_usd_per_1m=float(os.getenv("COST_OUTPUT_USD_PER_1M", "0.71")),
    )
