from __future__ import annotations
from dataclasses import dataclass
from typing import Callable
from models import AccountRiskProfile
from utils.logging_config import get_logger

logger = get_logger(__name__)

_MIGRATION_KEYWORDS = frozenset(
    {
        "homegrown",
        "middleware",
        "migrat",
        "data export",
        "moving content",
        "custom solution",
        "replace",
        "evaluat",
    }
)


@dataclass(slots=True)
class PortfolioInsight:

    insight_type: str
    account_ids: list[str]
    headline: str
    detail: str


def _account_names(profiles: list[AccountRiskProfile]) -> str:

    return ", ".join(profile.account.account_name for profile in profiles)


def _average_nps(profile: AccountRiskProfile) -> float | None:

    scores = [
        signal.score
        for signal in profile.nps_signals
        if signal.score is not None
    ]

    if not scores:
        return None

    return sum(scores) / len(scores)


def _notes_text(profile: AccountRiskProfile) -> str:

    return " ".join(
        note.raw_text.lower()
        for note in profile.note_signals
    )


def detect_silent_churn(
    profiles: list[AccountRiskProfile],
) -> PortfolioInsight | None:

    flagged: list[AccountRiskProfile] = []

    for profile in profiles:

        avg_nps = _average_nps(profile)

        usage_declining = bool(
            profile.usage_signal
            and profile.usage_signal.is_declining
        )

        migration_detected = any(
            keyword in _notes_text(profile)
            for keyword in _MIGRATION_KEYWORDS
        )

        if (
            avg_nps is not None
            and avg_nps >= 7
            and (usage_declining or migration_detected)
        ):
            flagged.append(profile)

    if not flagged:
        return None

    return PortfolioInsight(
        insight_type="silent_churn",
        account_ids=[
            profile.account.account_id
            for profile in flagged
        ],
        headline=(
            f"{len(flagged)} account(s) exhibit silent churn: "
            "healthy NPS despite declining adoption or migration signals."
        ),
        detail=(
            f"Accounts: {_account_names(flagged)}. "
            "These customers continue reporting acceptable satisfaction "
            "scores while product engagement steadily weakens or internal "
            "migration activity is underway. Relationship health and "
            "renewal likelihood have diverged."
        ),
    )


def detect_compliance_blockers(
    profiles: list[AccountRiskProfile],
) -> PortfolioInsight | None:

    flagged = [
        profile
        for profile in profiles
        if any(
            note.compliance_blocker
            for note in profile.note_signals
        )
    ]

    if not flagged:
        return None

    return PortfolioInsight(
        insight_type="compliance_blocker",
        account_ids=[
            profile.account.account_id
            for profile in flagged
        ],
        headline=(
            f"{len(flagged)} renewal(s) are blocked by "
            "internal compliance or security processes."
        ),
        detail=(
            f"Accounts: {_account_names(flagged)}. "
            "These accounts appear willing to renew but are waiting on "
            "internal deliverables such as vendor questionnaires, "
            "security documentation, legal approvals or compliance "
            "artifacts. Escalation should target internal owners rather "
            "than customer success."
        ),
    )


def detect_sdk_deprecation_cliff(
    profiles: list[AccountRiskProfile],
) -> PortfolioInsight | None:

    flagged = [
        profile
        for profile in profiles
        if (
            profile.usage_signal
            and profile.usage_signal.is_on_legacy_sdk
            and profile.support_signal
            and profile.support_signal.p1_tickets >= 2
        )
    ]

    if not flagged:
        return None

    return PortfolioInsight(
        insight_type="sdk_deprecation_cliff",
        account_ids=[
            profile.account.account_id
            for profile in flagged
        ],
        headline=(
            f"{len(flagged)} account(s) are approaching the "
            "SDK deprecation cliff."
        ),
        detail=(
            f"Accounts: {_account_names(flagged)}. "
            "Legacy SDK adoption combined with repeated P1 incidents "
            "suggests elevated operational risk. Without proactive SDK "
            "migration before the announced deprecation deadline, these "
            "accounts are likely to experience additional outages during "
            "the renewal period."
        ),
    )


def detect_all_insights(
    profiles: list[AccountRiskProfile],
) -> list[PortfolioInsight]:

    detectors: tuple[
        Callable[
            [list[AccountRiskProfile]],
            PortfolioInsight | None,
        ],
        ...,
    ] = (
        detect_silent_churn,
        detect_compliance_blockers,
        detect_sdk_deprecation_cliff,
    )

    insights = [
        insight
        for detector in detectors
        if (insight := detector(profiles)) is not None
    ]

    logger.info(
        "Detected %d portfolio-level insight(s).",
        len(insights),
    )

    return insights