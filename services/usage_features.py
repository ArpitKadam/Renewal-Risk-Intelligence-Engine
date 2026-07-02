from __future__ import annotations
from collections import defaultdict
from models import UsageSignal
from utils.logging_config import get_logger

logger = get_logger(__name__)

_LEGACY_SDK_PREFIX = "v3."


def _linear_trend_pct(values: list[float]) -> float:

    n = len(values)
    if n < 2:
        return 0.0
    mean_x = (n - 1) / 2
    mean_y = sum(values) / n
    num = sum((i - mean_x) * (v - mean_y) for i, v in enumerate(values))
    den = sum((i - mean_x) ** 2 for i in range(n))
    if den == 0 or mean_y == 0:
        return 0.0
    slope = num / den
    # Express total drift across the observed window as % of the mean.
    return round((slope * (n - 1)) / mean_y * 100, 1)


def compute_usage_signals(usage_rows: list[dict]) -> dict[str, UsageSignal]:
    
    by_account: dict[str, list[dict]] = defaultdict(list)
    for row in usage_rows:
        by_account[row["account_id"]].append(row)

    signals: dict[str, UsageSignal] = {}
    for account_id, rows in by_account.items():
        rows_sorted = sorted(rows, key=lambda r: r["month"])
        api_calls = [float(r["api_calls"]) for r in rows_sorted]
        active_users = [float(r["active_users"]) for r in rows_sorted]
        workflows = [float(r["workflows_triggered"]) for r in rows_sorted]
        latest = rows_sorted[-1]

        api_trend = _linear_trend_pct(api_calls)
        users_trend = _linear_trend_pct(active_users)
        workflow_trend = _linear_trend_pct(workflows)

        # Composite "declining" flag: at least two of the three core
        # engagement metrics are meaningfully down over the window.
        down_votes = sum(t <= -15 for t in (api_trend, users_trend, workflow_trend))

        signals[account_id] = UsageSignal(
            account_id=account_id,
            months_observed=len(rows_sorted),
            api_calls_trend_pct=api_trend,
            active_users_trend_pct=users_trend,
            workflows_trend_pct=workflow_trend,
            latest_active_users=int(latest["active_users"]),
            latest_sdk_version=latest["sdk_version"],
            is_on_legacy_sdk=latest["sdk_version"].startswith(_LEGACY_SDK_PREFIX),
            is_declining=down_votes >= 2,
        )

    logger.info("Computed usage trend signals for %d accounts", len(signals))
    return signals
