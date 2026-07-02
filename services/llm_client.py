from __future__ import annotations
import hashlib
import json
import re
import time
from pathlib import Path
from config.settings import CACHE_DIR
from threading import BoundedSemaphore, Lock
from typing import Any
from config.settings import settings
from openai import OpenAI
from utils.logging_config import get_logger

logger = get_logger(__name__)

_client = None
_client_lock = Lock()
_cache_lock = Lock()

_inflight_semaphore = BoundedSemaphore(settings.llm_max_concurrency)

_RETRY_AFTER_RE = re.compile(r"try again in ([\d.]+)s", re.IGNORECASE)

def _get_client() -> OpenAI:
    global _client

    if _client is None:
        with _client_lock:
            if _client is None:
                _client = OpenAI(
                    api_key=settings.nvidia_api_key,
                    base_url=settings.llm_base_url,
                )

    return _client

def _rate_limit_wait_seconds(exc: Exception) -> float | None:
    response = getattr(exc, "response", None)
    if response is not None:
        header_val = response.headers.get("retry-after")
        if header_val:
            try:
                return float(header_val)
            except ValueError:
                pass

    match = _RETRY_AFTER_RE.search(str(exc))
    if match:
        try:
            return float(match.group(1))
        except ValueError:
            pass

    return None


def _cache_path(cache_key: str) -> Path:
    return CACHE_DIR / f"{cache_key}.json"


def _hash_payload(system: str, user: str, model: str) -> str:
    payload = json.dumps({"system": system, "user": user, "model": model}, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def call_llm(
    system_prompt: str,
    user_prompt: str,
    *,
    max_tokens: int | None = None,
    json_mode: bool = False,
) -> str:
    
    if not settings.use_llm or not settings.nvidia_api_key:
        logger.warning("LLM disabled or NVIDIA_API_KEY missing -- returning empty fallback.")
        return ""

    cache_key = _hash_payload(system_prompt, user_prompt, settings.llm_model)
    cache_file = _cache_path(cache_key)

    if settings.llm_cache_enabled and cache_file.exists():
        logger.debug("LLM cache hit (%s)", cache_key[:8])
        return json.loads(cache_file.read_text(encoding="utf-8"))["response"]

    client = _get_client()
    last_err: Exception | None = None
    effective_max_tokens = max_tokens or settings.llm_max_tokens

    for attempt in range(1, settings.llm_max_retries + 1):
        try:
            with _inflight_semaphore:
                response = client.chat.completions.create(
                    model=settings.llm_model,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    temperature=settings.llm_temperature,
                    max_tokens=effective_max_tokens,
                )
                choice = response.choices[0]
                text = choice.message.content
                finish_reason = getattr(choice, "finish_reason", None)

                if finish_reason == "length":
                    logger.warning(
                        "LLM response truncated (finish_reason=length, max_tokens=%d). "
                        "Retrying once with max_tokens=%d.",
                        effective_max_tokens, effective_max_tokens * 2,
                    )
                    effective_max_tokens *= 2
                    retry_response = client.chat.completions.create(
                        model=settings.llm_model,
                        messages=[
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                        temperature=settings.llm_temperature,
                        max_tokens=effective_max_tokens,
                    )
                    retry_choice = retry_response.choices[0]
                    if getattr(retry_choice, "finish_reason", None) == "length":
                        logger.error(
                            "LLM response still truncated after doubling max_tokens to %d.",
                            effective_max_tokens,
                        )
                    text = retry_choice.message.content

            if settings.llm_cache_enabled:
                with _cache_lock:
                    cache_file.write_text(
                        json.dumps({"response": text, "cache_key": cache_key}, indent=2),
                        encoding="utf-8",
                    )
            return text

        except Exception as exc:
            last_err = exc

            is_rate_limit = type(exc).__name__ == "RateLimitError" or "429" in str(exc)
            suggested_wait = _rate_limit_wait_seconds(exc) if is_rate_limit else None

            if suggested_wait is not None:
                wait = suggested_wait + 0.5
                logger.warning(
                    "LLM call rate-limited (attempt %d/%d): %s -- waiting %.1fs as instructed by the API",
                    attempt, settings.llm_max_retries, exc, wait,
                )
            elif is_rate_limit:
                wait = min(2 ** attempt, 30)
                logger.warning(
                    "LLM call rate-limited (attempt %d/%d): %s -- retrying in %ds",
                    attempt, settings.llm_max_retries, exc, wait,
                )
            else:
                wait = 2 ** attempt
                logger.warning(
                    "LLM call failed (attempt %d/%d): %s -- retrying in %ds",
                    attempt, settings.llm_max_retries, exc, wait,
                )

            time.sleep(wait)

    logger.error("LLM call permanently failed after %d attempts: %s", settings.llm_max_retries, last_err)
    return ""


def _extract_json_block(text: str) -> str:

    cleaned = text.strip()

    fence_match = re.search(r"```(?:json)?\s*(.*?)\s*```", cleaned, re.DOTALL | re.IGNORECASE)
    if fence_match:
        cleaned = fence_match.group(1).strip()

    cleaned = cleaned.strip()

    start_idx = None
    open_char = None
    for i, ch in enumerate(cleaned):
        if ch in "{[":
            start_idx = i
            open_char = ch
            break

    if start_idx is None:
        return cleaned

    close_char = "}" if open_char == "{" else "]"
    depth = 0
    in_string = False
    escape = False
    end_idx = None

    for i in range(start_idx, len(cleaned)):
        ch = cleaned[i]

        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            continue

        if ch == '"':
            in_string = True
        elif ch == open_char:
            depth += 1
        elif ch == close_char:
            depth -= 1
            if depth == 0:
                end_idx = i
                break

    if end_idx is not None:
        return cleaned[start_idx:end_idx + 1]

    return cleaned[start_idx:]


def call_llm_json(system_prompt: str, user_prompt: str, *, max_tokens: int | None = None) -> dict[str, Any] | None:

    raw = call_llm(system_prompt, user_prompt, max_tokens=max_tokens, json_mode=True)
    if not raw:
        return None

    extracted = _extract_json_block(raw)

    try:
        return json.loads(extracted)
    except json.JSONDecodeError:
        logger.error("Failed to parse LLM JSON response: %.200s", extracted)
        return None
