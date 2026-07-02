from __future__ import annotations
from datetime import date
from config.settings import settings
from models import (
    Account,
    AccountRiskProfile,
    NoteSignal,
    NPSSignal,
    RiskTier,
    SDKExposure,
    SupportSignal,
    UsageSignal,
)
from utils.logging_config import get_logger

logger = get_logger(__name__)


def _usage_component(usage: UsageSignal | None) -> float:

    if usage is None:
        return 0.3  # missing usage data is itself mildly concerning / unscoreable
    score = 0.0

    for trend in (usage.api_calls_trend_pct, usage.active_users_trend_pct, usage.workflows_trend_pct):
        if trend <= -30:
            score += 0.35
        elif trend <= -15:
            score += 0.2
        elif trend <= -5:
            score += 0.08
    if usage.latest_active_users <= 2:
        score += 0.15
    return min(score, 1.0)


def _support_component(support: SupportSignal | None) -> float:

    if support is None:
        return 0.0
    score = 0.0
    score += min(support.p1_open_tickets * 0.3, 0.6)
    score += min(support.open_tickets * 0.08, 0.3)
    if support.avg_resolution_hours and support.avg_resolution_hours > 72:
        score += 0.15
    score += min(support.escalation_language_count * 0.07, 0.25)
    return min(score, 1.0)


def _nps_component(nps_list: list[NPSSignal]) -> float:

    if not nps_list:
        return 0.2  # no NPS response is a mild yellow flag
    score = 0.0
    for nps in nps_list:
        if nps.score is not None:
            if nps.score <= 6:
                score += 0.5
            elif nps.score <= 8:
                score += 0.15
        if nps.llm_sentiment == "negative":
            score += 0.25
    return min(score / max(len(nps_list), 1) * 1.3, 1.0)


def _notes_component(notes: list[NoteSignal]) -> float:

    if not notes:
        return 0.0
    score = 0.0
    for note in notes:
        if note.churn_risk_explicit:
            score += 0.5
        if note.compliance_blocker:
            score += 0.35
        if note.competitor_mentions:
            score += 0.25
        if note.stakeholder_escalation:
            score += 0.15
        if note.sentiment == "negative":
            score += 0.15
        elif note.sentiment == "mixed":
            score += 0.08
    return min(score, 1.0)


def _sdk_component(sdk: SDKExposure | None) -> float:
    return sdk.exposure_score if sdk else 0.0


def _days_to_renewal(contract_end_date: str, analysis_date: date) -> int:

    end = date.fromisoformat(contract_end_date)
    return (end - analysis_date).days


def _tier_for_score(score: float) -> RiskTier:

    if score >= settings.high_risk_threshold:
        return RiskTier.HIGH
    if score >= settings.medium_risk_threshold:
        return RiskTier.MEDIUM
    return RiskTier.LOW


def _flags_for(
    usage: UsageSignal | None,
    support: SupportSignal | None,
    notes: list[NoteSignal],
    sdk: SDKExposure | None,
    nps_list: list[NPSSignal],
) -> list[str]:
    
    flags: list[str] = []
    if usage and usage.is_declining:
        flags.append("Declining usage trend")
    if usage and usage.is_on_legacy_sdk:
        flags.append("Legacy SDK (v3.x) — deprecation exposure")
    if support and support.p1_open_tickets > 0:
        flags.append(f"{support.p1_open_tickets} open P1 ticket(s)")
    if any(n.churn_risk_explicit for n in notes):
        flags.append("Explicit churn signal in CSM notes")
    if any(n.competitor_mentions for n in notes):
        comps = sorted({c for n in notes for c in n.competitor_mentions})
        flags.append(f"Competitor mentioned: {', '.join(comps)}")
    if any(n.compliance_blocker for n in notes):
        flags.append("Compliance/security blocker on renewal")
    if any(n.stakeholder_escalation for n in notes):
        flags.append("Senior stakeholder escalation")
    if sdk and sdk.exposure_score >= 0.5:
        flags.append("High SDK deprecation exposure")
    if nps_list and any((n.score is not None and n.score <= 6) for n in nps_list):
        flags.append("Detractor NPS score")
    return flags


def score_account(
    account: Account,
    usage: UsageSignal | None,
    support: SupportSignal | None,
    nps_list: list[NPSSignal],
    notes: list[NoteSignal],
    sdk: SDKExposure | None,
) -> AccountRiskProfile:
    
    analysis_date = settings.analysis_date

    components = {
        "usage_trend": _usage_component(usage),
        "support": _support_component(support),
        "nps": _nps_component(nps_list),
        "notes_llm": _notes_component(notes),
        "sdk_exposure": _sdk_component(sdk),
    }

    weighted = (
        components["usage_trend"] * settings.weight_usage_trend
        + components["support"] * settings.weight_support
        + components["nps"] * settings.weight_nps
        + components["notes_llm"] * settings.weight_notes_llm
        + components["sdk_exposure"] * settings.weight_sdk_exposure
    )
    risk_score = round(weighted * 100, 1)

    return AccountRiskProfile(
        account=account,
        risk_score=risk_score,
        risk_tier=_tier_for_score(risk_score),
        days_to_renewal=_days_to_renewal(account.contract_end_date, analysis_date),
        usage_signal=usage,
        support_signal=support,
        nps_signals=nps_list,
        note_signals=notes,
        sdk_exposure=sdk,
        component_scores={k: round(v, 2) for k, v in components.items()},
        flags=_flags_for(usage, support, notes, sdk, nps_list),
    )
