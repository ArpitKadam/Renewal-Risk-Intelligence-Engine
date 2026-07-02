"""Renders the scored, explained AccountRiskProfile list to disk."""

from __future__ import annotations

import csv
from pathlib import Path

from models import AccountRiskProfile, RiskTier
from services.insights import PortfolioInsight
from utils.logging_config import get_logger

logger = get_logger(__name__)

_TIER_ORDER = {RiskTier.HIGH: 0, RiskTier.MEDIUM: 1, RiskTier.LOW: 2}


def write_csv_report(profiles: list[AccountRiskProfile], out_path: Path) -> None:
    
    rows = sorted(profiles, key=lambda p: (_TIER_ORDER[p.risk_tier], -p.risk_score))
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            "account_id", "account_name", "arr", "plan_tier", "industry", "csm_name",
            "days_to_renewal", "risk_score", "risk_tier", "flags", "explanation", "recommended_action",
        ])
        for p in rows:
            writer.writerow([
                p.account.account_id, p.account.account_name, p.account.arr, p.account.plan_tier,
                p.account.industry, p.account.csm_name, p.days_to_renewal, p.risk_score,
                p.risk_tier.value, "; ".join(p.flags), p.explanation or "", p.recommended_action or "",
            ])
    logger.info("Wrote CSV report (%d rows) -> %s", len(rows), out_path)


def write_markdown_report(
    profiles: list[AccountRiskProfile],
    insights: list[PortfolioInsight],
    out_path: Path,
    *,
    renewal_window_days: int,
) -> None:
    
    rows = sorted(profiles, key=lambda p: (_TIER_ORDER[p.risk_tier], -p.risk_score))
    total_arr_at_risk = sum(p.account.arr for p in rows if p.risk_tier in (RiskTier.HIGH, RiskTier.MEDIUM))

    lines = [
        "# Renewal Risk Intelligence Report",
        "",
        f"**Renewal window:** next {renewal_window_days} days  ",
        f"**Accounts in window:** {len(rows)}  ",
        f"**ARR at risk (High + Medium tier):** ${total_arr_at_risk:,.0f}",
        "",
        "## Non-Obvious Insights",
        "",
    ]

    if insights:
        for ins in insights:
            lines.append(f"### {ins.headline}")
            lines.append(ins.detail)
            lines.append("")
    else:
        lines.append("_No portfolio-level pattern insights triggered for this run._")
        lines.append("")

    lines += ["## At-Risk Accounts (sorted High \u2192 Low)", ""]
    lines += [
        "| Account | Tier | Score | ARR | Days to Renewal | CSM | Top Flags |",
        "|---|---|---|---|---|---|---|",
    ]
    for p in rows:
        top_flags = "; ".join(p.flags[:3]) if p.flags else "—"
        lines.append(
            f"| {p.account.account_name} | {p.risk_tier.value} | {p.risk_score} | "
            f"${p.account.arr:,.0f} | {p.days_to_renewal} | {p.account.csm_name} | {top_flags} |"
        )

    lines.append("")
    lines.append("## Account-Level Detail")
    lines.append("")
    for p in rows:
        lines.append(f"### {p.account.account_name} ({p.account.account_id}) — {p.risk_tier.value} ({p.risk_score}/100)")
        lines.append(f"- **ARR:** ${p.account.arr:,.0f}  |  **Plan:** {p.account.plan_tier}  |  **CSM:** {p.account.csm_name}  |  **Renews in:** {p.days_to_renewal} days")
        if p.explanation:
            lines.append(f"- **Why:** {p.explanation}")
        if p.recommended_action:
            lines.append(f"- **Recommended action:** {p.recommended_action}")
        if p.flags:
            lines.append(f"- **Flags:** {', '.join(p.flags)}")
        lines.append("")

    out_path.write_text("\n".join(lines), encoding="utf-8")
    logger.info("Wrote Markdown report -> %s", out_path)
