from __future__ import annotations
import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from dotenv import load_dotenv
load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_RAW_DIR = BASE_DIR / "data" / "raw"
OUTPUT_DIR = BASE_DIR / "output"
CACHE_DIR = BASE_DIR / "data" / ".llm_cache"

for directory in (OUTPUT_DIR, CACHE_DIR):
    directory.mkdir(parents=True, exist_ok=True)


def env_str(name: str, default: str) -> str:
    return os.getenv(name, default)

def env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        raise ValueError(f"{name} must be an integer.")

def env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except ValueError:
        raise ValueError(f"{name} must be a float.")

def env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name, str(default)).strip().lower()

    if value in {"1", "true", "yes", "y", "on"}:
        return True

    if value in {"0", "false", "no", "n", "off"}:
        return False

    raise ValueError(
        f"{name} must be one of "
        "{true,false,1,0,yes,no,on,off}."
    )


@dataclass(frozen=True)
class Settings:

    nvidia_api_key: str = env_str("NVIDIA_API_KEY", "")
    llm_model: str = env_str("LLM_MODEL", "openai/gpt-oss-20b")
    llm_max_tokens: int = env_int("LLM_MAX_TOKENS", 1024)
    llm_temperature: float = env_float("LLM_TEMPERATURE", 0.0)
    use_llm: bool = env_bool("USE_LLM", True)
    llm_cache_enabled: bool = env_bool("LLM_CACHE_ENABLED", True)
    llm_max_retries: int = env_int("LLM_MAX_RETRIES", 4)
    llm_max_concurrency: int = env_int("LLM_MAX_CONCURRENCY", 3)
    llm_base_url: str = env_str("LLM_BASE_URL", "https://integrate.api.nvidia.com/v1")

    analysis_date: date = date.fromisoformat(env_str("ANALYSIS_DATE", "2026-04-15"))
    renewal_window_days: int = env_int("RENEWAL_WINDOW_DAYS", 90)

    weight_usage_trend: float = env_float("WEIGHT_USAGE_TREND", 0.25,)
    weight_support: float = env_float("WEIGHT_SUPPORT", 0.20)
    weight_nps: float = env_float("WEIGHT_NPS", 0.15)
    weight_notes_llm: float = env_float("WEIGHT_NOTES_LLM", 0.25)
    weight_sdk_exposure: float = env_float("WEIGHT_SDK_EXPOSURE", 0.15,)

    high_risk_threshold: int = env_int("HIGH_RISK_THRESHOLD", 65)
    medium_risk_threshold: int = env_int("MEDIUM_RISK_THRESHOLD", 40)
    fuzzy_match_min_score: int = env_int("FUZZY_MATCH_MIN_SCORE", 80)

    log_level: str = env_str("LOG_LEVEL", "INFO").upper()


    def __post_init__(self):

        if self.use_llm and not self.nvidia_api_key:
            raise ValueError(
                "USE_LLM=True but NVIDIA_API_KEY is missing."
            )

        if self.llm_temperature < 0:
            raise ValueError(
                "LLM_TEMPERATURE cannot be negative."
            )

        if self.llm_max_tokens <= 0:
            raise ValueError(
                "LLM_MAX_TOKENS must be greater than zero."
            )

        if self.llm_max_retries < 0:
            raise ValueError(
                "LLM_MAX_RETRIES cannot be negative."
            )

        if self.llm_max_concurrency <= 0:
            raise ValueError(
                "LLM_MAX_CONCURRENCY must be greater than zero."
            )

        if self.renewal_window_days <= 0:
            raise ValueError(
                "RENEWAL_WINDOW_DAYS must be positive."
            )

        weights = (
            self.weight_usage_trend,
            self.weight_support,
            self.weight_nps,
            self.weight_notes_llm,
            self.weight_sdk_exposure,
        )

        for weight in weights:
            if not (0 <= weight <= 1):
                raise ValueError(
                    "Each risk weight must be between 0 and 1."
                )

        total_weight = sum(weights)

        if abs(total_weight - 1.0) > 1e-6:
            raise ValueError(
                f"Risk weights must sum to 1.0 "
                f"(current={total_weight:.3f})"
            )

        if self.medium_risk_threshold >= self.high_risk_threshold:
            raise ValueError(
                "MEDIUM_RISK_THRESHOLD must be smaller than HIGH_RISK_THRESHOLD."
            )

        if not (0 <= self.fuzzy_match_min_score <= 100):
            raise ValueError(
                "FUZZY_MATCH_MIN_SCORE must be between 0 and 100."
            )

        valid_levels = {
            "DEBUG",
            "INFO",
            "WARNING",
            "ERROR",
            "CRITICAL",
        }

        if self.log_level not in valid_levels:
            raise ValueError(
                f"Invalid LOG_LEVEL '{self.log_level}'. "
                f"Choose one of {sorted(valid_levels)}."
            )


settings = Settings()