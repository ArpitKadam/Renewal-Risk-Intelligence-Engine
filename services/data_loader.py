import csv
import re
from pathlib import Path
from models import Account, NPSSignal
from utils.logging_config import get_logger

logger = get_logger(__name__)


def load_accounts(path: Path) -> list[Account]:

    accounts = []
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            accounts.append(
                Account(
                    account_id=row["account_id"].strip(),
                    account_name=row["account_name"].strip(),
                    arr=float(row["arr"]),
                    contract_end_date=row["contract_end_date"].strip(),
                    plan_tier=row["plan_tier"].strip(),
                    industry=row["industry"].strip(),
                    csm_name=row["csm_name"].strip(),
                    region=row["region"].strip(),
                )
            )
    logger.info("Loaded %d accounts from %s", len(accounts), path.name)
    return accounts


def load_usage_metrics(path: Path) -> list[dict]:

    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    logger.info("Loaded %d usage_metrics rows from %s", len(rows), path.name)
    return rows


def load_support_tickets(path: Path) -> list[dict]:

    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    logger.info("Loaded %d support_tickets rows from %s", len(rows), path.name)
    return rows


def load_nps_responses(path: Path) -> list[NPSSignal]:

    signals = []
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            score_raw = row.get("score", "").strip()
            signals.append(
                NPSSignal(
                    account_id=row["account_id"].strip(),
                    score=int(score_raw) if score_raw else None,
                    verbatim_comment=row.get("verbatim_comment", "").strip(),
                )
            )
    logger.info("Loaded %d nps_responses from %s", len(signals), path.name)
    return signals

def load_csm_notes(path: Path) -> list[str]:

    raw = Path(path).read_text(encoding="utf-8")
    blocks = re.split(r"\n-{3,}\n", raw)
    blocks = [b.strip() for b in blocks if b.strip() and "CSM Call Notes" not in b]
    logger.info("Parsed %d CSM note blocks from %s", len(blocks), path.name)
    return blocks

def load_changelog(path: Path) -> str:
    
    return Path(path).read_text(encoding="utf-8")
