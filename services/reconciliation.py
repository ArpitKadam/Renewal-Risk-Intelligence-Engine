from __future__ import annotations
import re
from config.settings import settings
from models import Account, NoteSignal
from utils.logging_config import get_logger
from utils.text_normalize import (
    best_fuzzy_match,
    best_substring_match,
    extract_explicit_account_id,
    normalize_company_name,
)

logger = get_logger(__name__)

_LEADING_NAME_HINT = re.compile(
    r"^(?:[\d/.\-]+\s*[-|]?\s*)?(?:talked to|call(?:ed)?|note for|acct\s*\d+\s*-\s*)?\s*([A-Z][A-Za-z&.' ]{2,40})",
)


def _guess_name_fragment(text: str) -> str | None:

    lines = text.strip().splitlines()

    if not lines:
        return None

    first_line = lines[0].strip()
    match = _LEADING_NAME_HINT.search(first_line)

    if match:
        return match.group(1).strip(" -|.")

    return first_line


def reconcile_notes(note_blocks: list[str], accounts: list[Account]) -> list[NoteSignal]:
    
    candidates = {a.account_id: normalize_company_name(a.account_name) for a in accounts}
    valid_ids = set(candidates.keys())

    resolved: list[NoteSignal] = []
    unresolved_count = 0

    for block in note_blocks:
        explicit_id = extract_explicit_account_id(block)
        substring_id, substring_score = best_substring_match(block, candidates)
        name_guess = _guess_name_fragment(block)
        fuzzy_id, fuzzy_score = (None, 0.0)
        if name_guess:
            fuzzy_id, fuzzy_score = best_fuzzy_match(name_guess, candidates)

        if explicit_id and explicit_id in valid_ids:
            account_id = explicit_id
            confidence = 100.0
        elif substring_id:
            account_id = substring_id
            confidence = substring_score
        elif fuzzy_id and fuzzy_score >= settings.fuzzy_match_min_score:
            account_id = fuzzy_id
            confidence = fuzzy_score
        else:
            account_id = None
            confidence = fuzzy_score
            unresolved_count += 1
            logger.warning(
                "Unresolved CSM note block (best guess=%r, score=%.1f): %.60s...",
                name_guess, fuzzy_score, block.replace("\n", " "),
            )

        resolved.append(
            NoteSignal(
                account_id=account_id,
                matched_account_name=name_guess,
                match_confidence=confidence,
                raw_text=block,
            )
        )

    logger.info(
        "Reconciled %d/%d CSM note blocks to an account_id (%d unresolved)",
        len(resolved) - unresolved_count, len(resolved), unresolved_count,
    )
    return resolved
