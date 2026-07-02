from __future__ import annotations
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
from config.settings import OUTPUT_DIR, settings
from models import Account
from services.changelog_parser import classify_sdk_exposure
from services.data_loader import (
    load_accounts,
    load_csm_notes,
    load_nps_responses,
    load_support_tickets,
    load_usage_metrics,
)
from services.explainer import generate_explanation
from services.insights import detect_all_insights
from services.notes_extractor import extract_note_signals
from services.nps_analyzer import analyze_nps_signals
from services.reconciliation import reconcile_notes
from services.report import write_csv_report, write_markdown_report
from services.risk_scorer import score_account
from services.support_features import compute_support_signals
from services.usage_features import compute_usage_signals
from utils.logging_config import get_logger

logger = get_logger("main")


def _in_renewal_window(account: Account, analysis_date: date, window_days: int) -> bool:
    end = date.fromisoformat(account.contract_end_date)
    return 0 <= (end - analysis_date).days <= window_days


def run_pipeline(*, renewal_window_days: int | None = None) -> None:
    from config.settings import DATA_RAW_DIR

    window_days = renewal_window_days or settings.renewal_window_days
    analysis_date = settings.analysis_date

    logger.info("=== Renewal Risk Intelligence Engine ===")
    logger.info("Analysis date: %s | Renewal window: %d days | LLM enabled: %s",
                analysis_date, window_days, settings.use_llm and bool(settings.nvidia_api_key))

    # 1. Ingest -------------------------------------------------------
    accounts = load_accounts(DATA_RAW_DIR / "accounts.csv")
    usage_rows = load_usage_metrics(DATA_RAW_DIR / "usage_metrics.csv")
    ticket_rows = load_support_tickets(DATA_RAW_DIR / "support_tickets.csv")
    nps_signals = load_nps_responses(DATA_RAW_DIR / "nps_responses.csv")
    note_blocks = load_csm_notes(DATA_RAW_DIR / "csm_notes.txt")

    # 2. Reconcile unstructured notes to account_ids -------------------
    notes = reconcile_notes(note_blocks, accounts)
    notes = extract_note_signals(notes)  # LLM enrichment

    # 3. Feature engineering -------------------------------------------
    usage_signals = compute_usage_signals(usage_rows)
    support_signals = compute_support_signals(ticket_rows)
    nps_signals = analyze_nps_signals(nps_signals)  # LLM enrichment (translation/sentiment)

    nps_by_account: dict[str, list] = defaultdict(list)
    for nps in nps_signals:
        nps_by_account[nps.account_id].append(nps)

    notes_by_account: dict[str, list] = defaultdict(list)
    for note in notes:
        if note.account_id:
            notes_by_account[note.account_id].append(note)

    # 4. Score every account, filter to renewal window -----------------
    in_window = [a for a in accounts if _in_renewal_window(a, analysis_date, window_days)]
    logger.info("%d/%d accounts renew within the next %d days", len(in_window), len(accounts), window_days)

    # Deterministic scoring first (cheap, sequential is fine).
    profiles = []
    for account in in_window:
        usage = usage_signals.get(account.account_id)
        sdk = classify_sdk_exposure(account.account_id, usage.latest_sdk_version) if usage else None
        profile = score_account(
            account=account,
            usage=usage,
            support=support_signals.get(account.account_id),
            nps_list=nps_by_account.get(account.account_id, []),
            notes=notes_by_account.get(account.account_id, []),
            sdk=sdk,
        )
        profiles.append(profile)

    # LLM explanation synthesis is independent per-account -- parallelize it.
    with ThreadPoolExecutor(max_workers=settings.llm_max_concurrency) as pool:
        futures = [pool.submit(generate_explanation, profile) for profile in profiles]
        for future in as_completed(futures):
            future.result()

    # 5. Portfolio-level non-obvious insights ---------------------------
    insights = detect_all_insights(profiles)

    # 6. Output -----------------------------------------------------------
    write_csv_report(profiles, OUTPUT_DIR / "renewal_risk_report.csv")
    write_markdown_report(profiles, insights, OUTPUT_DIR / "renewal_risk_report.md", renewal_window_days=window_days)

    high = sum(1 for p in profiles if p.risk_tier.value == "High")
    medium = sum(1 for p in profiles if p.risk_tier.value == "Medium")
    low = sum(1 for p in profiles if p.risk_tier.value == "Low")
    logger.info("Done. High=%d Medium=%d Low=%d. Reports written to %s", high, medium, low, OUTPUT_DIR)


def main() -> None:
    parser = argparse.ArgumentParser(description="Renewal Risk Intelligence Engine")
    parser.add_argument(
        "--window-days", type=int, default=None,
        help="Override the renewal window (days from the analysis date). Default: 90.",
    )
    args = parser.parse_args()
    run_pipeline(renewal_window_days=args.window_days)


if __name__ == "__main__":
    main()
