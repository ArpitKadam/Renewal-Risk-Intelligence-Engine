from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any
from config.settings import settings
from models import NoteSignal
from services.llm_client import call_llm_json
from utils.logging_config import get_logger

_MAX_WORKERS = settings.llm_max_concurrency

logger = get_logger(__name__)

_SYSTEM_PROMPT = """
You are a senior Customer Success Operations analyst.

You will receive ONE raw Customer Success Manager (CSM) note.

Your job is to extract structured renewal-risk signals.

Return ONLY valid JSON.

Schema:

{
  "sentiment": "positive | neutral | negative | mixed",
  "risk_keywords": ["short phrases"],
  "competitor_mentions": ["vendor names"],
  "stakeholder_escalation": true,
  "churn_risk_explicit": false,
  "expansion_signal": false,
  "compliance_blocker": false,
  "summary": "One concise sentence."
}

Rules:

- Never invent facts.
- Only mark boolean fields true when explicitly supported.
- If uncertain, prefer false.
- Keep summaries factual and concise.
- Do not return markdown.
- Return valid JSON only.
""".strip()


def _string_list(value: Any) -> list[str]:

    if not isinstance(value, list):
        return []

    return [
        str(item).strip()
        for item in value
        if str(item).strip()
    ]


def _apply_result(note: NoteSignal, result: dict[str, Any]) -> None:
    note.sentiment = (
        str(result.get("sentiment", "")).strip().lower()
        or None
    )

    note.risk_keywords = _string_list(
        result.get("risk_keywords")
    )

    note.competitor_mentions = _string_list(
        result.get("competitor_mentions")
    )

    note.stakeholder_escalation = bool(
        result.get("stakeholder_escalation", False)
    )

    note.churn_risk_explicit = bool(
        result.get("churn_risk_explicit", False)
    )

    note.expansion_signal = bool(
        result.get("expansion_signal", False)
    )

    note.compliance_blocker = bool(
        result.get("compliance_blocker", False)
    )

    summary = result.get("summary")

    note.summary = (
        str(summary).strip()
        if summary
        else None
    )


def extract_note_signals(note_signals: list[NoteSignal]) -> list[NoteSignal]:

    enriched = 0

    def _extract_one(note: NoteSignal) -> tuple[NoteSignal, dict[str, Any] | None]:

        logger.debug("Extracting signals for account_id=%s", note.account_id)
        result = call_llm_json(
            system_prompt=_SYSTEM_PROMPT,
            user_prompt=note.raw_text,
            max_tokens=1024,
        )
        return note, result

    with ThreadPoolExecutor(max_workers=_MAX_WORKERS) as pool:
        futures = [pool.submit(_extract_one, note) for note in note_signals]

        for future in as_completed(futures):
            note, result = future.result()

            if not isinstance(result, dict):
                logger.debug(
                    "No structured extraction returned for account_id=%s",
                    note.account_id,
                )
                continue

            _apply_result(note, result)
            enriched += 1

    logger.info(
        "Successfully extracted structured signals from %d/%d CSM notes.",
        enriched,
        len(note_signals),
    )

    return note_signals