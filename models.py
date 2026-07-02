from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class RiskTier(str, Enum):
    HIGH = "High"
    MEDIUM = "Medium"
    LOW = "Low"


@dataclass
class Account:
    account_id: str
    account_name: str
    arr: float
    contract_end_date: str
    plan_tier: str
    industry: str
    csm_name: str
    region: str


@dataclass
class UsageSignal:
    """Derived (not raw) usage-trend features for one account."""
    account_id: str
    months_observed: int
    api_calls_trend_pct: float        # % change, oldest -> newest month (linear-fit based)
    active_users_trend_pct: float
    workflows_trend_pct: float
    latest_active_users: int
    latest_sdk_version: str
    is_on_legacy_sdk: bool            # v3.x family
    is_declining: bool                # composite flag


@dataclass
class SupportSignal:
    account_id: str
    total_tickets: int
    open_tickets: int
    p1_tickets: int
    p1_open_tickets: int
    avg_resolution_hours: Optional[float]
    escalation_language_count: int    # tickets whose text signals frustration/escalation


@dataclass
class NPSSignal:
    account_id: str
    score: Optional[int]
    verbatim_comment: str
    detected_language: Optional[str] = None
    translated_comment: Optional[str] = None
    llm_sentiment: Optional[str] = None       # positive / neutral / negative
    llm_theme: Optional[str] = None           # short theme tag


@dataclass
class NoteSignal:
    """Structured signal extracted (via LLM) from one CSM note block."""
    account_id: Optional[str]
    matched_account_name: Optional[str]
    match_confidence: float
    raw_text: str
    sentiment: Optional[str] = None
    risk_keywords: list[str] = field(default_factory=list)
    competitor_mentions: list[str] = field(default_factory=list)
    stakeholder_escalation: bool = False      # exec/VP/CTO/CISO involved
    churn_risk_explicit: bool = False
    expansion_signal: bool = False
    compliance_blocker: bool = False
    summary: Optional[str] = None


@dataclass
class SDKExposure:
    account_id: str
    sdk_version: str
    exposure_flags: list[str] = field(default_factory=list)
    exposure_score: float = 0.0   # 0-1


@dataclass
class AccountRiskProfile:
    account: Account
    risk_score: float
    risk_tier: RiskTier
    days_to_renewal: int
    usage_signal: Optional[UsageSignal]
    support_signal: Optional[SupportSignal]
    nps_signals: list[NPSSignal]
    note_signals: list[NoteSignal]
    sdk_exposure: Optional[SDKExposure]
    component_scores: dict[str, float]
    flags: list[str]
    explanation: Optional[str] = None
    recommended_action: Optional[str] = None
