from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any
from config.settings import settings
from models import NPSSignal
from services.llm_client import call_llm_json
from utils.logging_config import get_logger

_MAX_WORKERS = settings.llm_max_concurrency

logger = get_logger(__name__)

_SYSTEM_PROMPT = """
You are a senior Customer Experience (CX) analyst.

You will receive ONE Net Promoter Score (NPS) survey verbatim comment.
The comment may be written in any language.

Your task is to extract structured customer feedback.

Return ONLY valid JSON.

Schema:

{
  "detected_language": "ISO 639-1 language code (en, fr, es, de, zh, etc.)",
  "translated_comment": "English translation (or the original text if already English)",
  "sentiment": "positive | neutral | negative",
  "theme": "2-4 word summary describing the primary topic"
}

Rules:

- Never invent information.
- Translate faithfully.
- Keep the theme concise.
- Return valid JSON only.
- Do not include markdown or explanations.
""".strip()


def _clean_string(value: Any) -> str | None:

    if value is None:
        return None

    text = str(value).strip()

    return text or None


def _apply_result(signal: NPSSignal, result: dict[str, Any]) -> None:
    signal.detected_language = _clean_string(
        result.get("detected_language")
    )

    signal.translated_comment = _clean_string(
        result.get("translated_comment")
    )

    sentiment = _clean_string(
        result.get("sentiment")
    )

    signal.llm_sentiment = (
        sentiment.lower()
        if sentiment
        else None
    )

    signal.llm_theme = _clean_string(
        result.get("theme")
    )


def analyze_nps_signals(
    nps_signals: list[NPSSignal],
) -> list[NPSSignal]:

    enriched = 0
    candidates = [s for s in nps_signals if s.verbatim_comment.strip()]

    def _analyze_one(signal: NPSSignal) -> tuple[NPSSignal, dict[str, Any] | None]:
        logger.debug(
            "Analyzing NPS comment for account_id=%s",
            signal.account_id,
        )
        result = call_llm_json(
            system_prompt=_SYSTEM_PROMPT,
            user_prompt=signal.verbatim_comment,
            max_tokens=1024,
        )
        return signal, result

    with ThreadPoolExecutor(max_workers=_MAX_WORKERS) as pool:
        futures = [pool.submit(_analyze_one, signal) for signal in candidates]

        for future in as_completed(futures):
            signal, result = future.result()

            if not isinstance(result, dict):
                logger.debug(
                    "No structured response returned for account_id=%s",
                    signal.account_id,
                )
                continue

            _apply_result(signal, result)
            enriched += 1

    logger.info(
        "Analyzed %d/%d NPS verbatim comments.",
        enriched,
        len(nps_signals),
    )

    return nps_signals