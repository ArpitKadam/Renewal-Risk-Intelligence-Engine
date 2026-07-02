from __future__ import annotations
from collections import defaultdict
from typing import Any
from models import SupportSignal
from utils.logging_config import get_logger
logger = get_logger(__name__)


_ESCALATION_KEYWORDS = frozenset(
    {
        "escalat",
        "immediate",
        "urgent",
        "unacceptable",
        "frustrat",
        "production environment",
        "critical",
    }
)

_CLOSED_STATUSES = frozenset(
    {
        "closed",
        "resolved",
    }
)


def _is_open(status: str) -> bool:

    return status.strip().lower() not in _CLOSED_STATUSES


def _safe_float(value: Any) -> float | None:

    if value is None:
        return None

    text = str(value).strip()

    if not text:
        return None

    try:
        return float(text)
    except ValueError:
        logger.warning(
            "Invalid resolution_time_hours value: %r",
            value,
        )
        return None


def _contains_escalation_language(row: dict[str, Any]) -> bool:

    text = (
        f"{row.get('subject', '')} "
        f"{row.get('description', '')}"
    ).lower()

    return any(
        keyword in text
        for keyword in _ESCALATION_KEYWORDS
    )


def compute_support_signals(
    ticket_rows: list[dict[str, Any]],
) -> dict[str, SupportSignal]:

    tickets_by_account: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for row in ticket_rows:
        tickets_by_account[row["account_id"]].append(row)

    signals: dict[str, SupportSignal] = {}

    for account_id, rows in tickets_by_account.items():

        total_tickets = len(rows)

        open_tickets = sum(
            _is_open(row["status"])
            for row in rows
        )

        p1_tickets = sum(
            row["priority"].strip().upper() == "P1"
            for row in rows
        )

        p1_open_tickets = sum(
            (
                row["priority"].strip().upper() == "P1"
                and _is_open(row["status"])
            )
            for row in rows
        )

        resolution_times = [
            value
            for row in rows
            if (
                value := _safe_float(
                    row.get("resolution_time_hours")
                )
            )
            is not None
        ]

        avg_resolution_hours = (
            round(
                sum(resolution_times) / len(resolution_times),
                1,
            )
            if resolution_times
            else None
        )

        escalation_language_count = sum(
            _contains_escalation_language(row)
            for row in rows
        )

        signals[account_id] = SupportSignal(
            account_id=account_id,
            total_tickets=total_tickets,
            open_tickets=open_tickets,
            p1_tickets=p1_tickets,
            p1_open_tickets=p1_open_tickets,
            avg_resolution_hours=avg_resolution_hours,
            escalation_language_count=escalation_language_count,
        )

    logger.info(
        "Computed support signals for %d account(s).",
        len(signals),
    )

    return signals