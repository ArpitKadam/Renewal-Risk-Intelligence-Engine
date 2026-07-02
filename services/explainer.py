from __future__ import annotations
import json
from typing import Any
from models import AccountRiskProfile
from services.llm_client import call_llm_json
from utils.logging_config import get_logger

logger = get_logger(__name__)

_SYSTEM_PROMPT = """
You are a senior Customer Success Manager preparing an executive renewal brief.

You will receive a JSON object describing an account's health signals.
The numeric risk score has already been computed by a deterministic scoring
engine. NEVER modify or question that score.

Your task is only to explain the existing score.

Return ONLY valid JSON.

Schema:

{
  "explanation": "2-4 concise sentences explaining the biggest risk drivers.",
  "recommended_action": "1-2 concise sentences describing the single highest-impact next action."
}

Rules:

- Mention only facts present in the input.
- Prioritize declining usage, support issues, NPS, executive escalations,
  competitor mentions, compliance blockers and renewal timing.
- Do not invent customers, products, statistics or events.
- Do not include markdown.
- Return valid JSON only.
""".strip()


def _profile_to_payload(profile: AccountRiskProfile) -> dict[str, Any]:

    usage = profile.usage_signal
    support = profile.support_signal
    sdk = profile.sdk_exposure

    return {
        "account_name": profile.account.account_name,
        "arr": profile.account.arr,
        "plan_tier": profile.account.plan_tier,
        "industry": profile.account.industry,
        "days_to_renewal": profile.days_to_renewal,
        "risk_score": profile.risk_score,
        "risk_tier": profile.risk_tier.value,
        "flags": profile.flags,
        "component_scores": profile.component_scores,
        "usage": {
            "api_calls_trend_pct": usage.api_calls_trend_pct if usage else None,
            "active_users_trend_pct": usage.active_users_trend_pct if usage else None,
            "workflow_trend_pct": usage.workflows_trend_pct if usage else None,
            "legacy_sdk": usage.is_on_legacy_sdk if usage else None,
        },
        "support": {
            "open_tickets": support.open_tickets if support else None,
            "p1_open_tickets": support.p1_open_tickets if support else None,
            "avg_resolution_hours": (
                support.avg_resolution_hours if support else None
            ),
        },
        "nps_scores": [
            score
            for score in (n.score for n in profile.nps_signals)
            if score is not None
        ],
        "nps_themes": [
            n.llm_theme
            for n in profile.nps_signals
            if n.llm_theme
        ],
        "note_summaries": [
            n.summary
            for n in profile.note_signals
            if n.summary
        ],
        "competitor_mentions": sorted(
            {
                competitor
                for note in profile.note_signals
                for competitor in note.competitor_mentions
            }
        ),
        "sdk_exposure": sdk.exposure_flags if sdk else [],
    }


def generate_explanation(profile: AccountRiskProfile) -> AccountRiskProfile:

    payload = _profile_to_payload(profile)

    logger.debug(
        "Generating explanation for account '%s'.",
        profile.account.account_name,
    )

    result = call_llm_json(
        system_prompt=_SYSTEM_PROMPT,
        user_prompt=json.dumps(payload, ensure_ascii=False, indent=2),
        max_tokens=1024,
    )

    if (
        result
        and isinstance(result, dict)
        and "explanation" in result
        and "recommended_action" in result
    ):
        profile.explanation = str(result["explanation"]).strip()
        profile.recommended_action = str(
            result["recommended_action"]
        ).strip()

        logger.debug(
            "Successfully generated explanation for '%s'.",
            profile.account.account_name,
        )

        return profile

    logger.warning(
        "Using deterministic fallback explanation for '%s'.",
        profile.account.account_name,
    )

    flags = ", ".join(profile.flags) if profile.flags else "no significant risk indicators"

    profile.explanation = (
        f"{profile.account.account_name} is classified as "
        f"{profile.risk_tier.value} risk with a score of "
        f"{profile.risk_score:.1f}/100. "
        f"The strongest contributing signals are: {flags}."
    )

    profile.recommended_action = (
        "Review the flagged risk signals, validate account health with the "
        "assigned CSM, and prioritize outreach before the upcoming renewal."
    )

    return profile