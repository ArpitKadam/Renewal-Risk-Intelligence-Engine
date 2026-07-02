from __future__ import annotations
import difflib
import re

_LEGAL_SUFFIXES = re.compile(
    r"\b(inc|inc\.|llc|llc\.|ltd|ltd\.|corp|corp\.|corporation|co|co\.|"
    r"group|holdings|solutions|industries|systems|technologies|tech)\b",
    re.IGNORECASE,
)
_NON_ALNUM = re.compile(r"[^a-z0-9 ]")
_WHITESPACE = re.compile(r"\s+")

KNOWN_ALIASES = {
    "britepath": "brightpath",
    "pinacle": "pinnacle",
    "thunderbolt moters": "thunderbolt motors",
}


def normalize_company_name(raw: str) -> str:

    text = raw.lower().strip()
    text = _NON_ALNUM.sub(" ", text)
    text = _LEGAL_SUFFIXES.sub(" ", text)
    text = _WHITESPACE.sub(" ", text).strip()
    for typo, fix in KNOWN_ALIASES.items():
        text = text.replace(typo, fix)
    return text


def extract_explicit_account_id(text: str) -> str | None:
    """
    Look for an explicit account ID reference in free text, e.g.:
    "acct 1001", "(acct 1004)", "account 1016", "(1009)", "#1024", "1099",
    or a bare "evergreen media 1015" with no keyword at all.

    Returns the first plausible 4-digit ID found (accounts.csv IDs are
    all in the 1000-1119 range), or None if no confident match exists.
    Keyword-anchored patterns are tried first (higher confidence intent);
    a bare in-range 4-digit number is used only as a fallback, since dates
    elsewhere in notes (e.g. "2026") never fall in the 1000-1119 range so
    this stays safe from false positives.
    """
    keyword_patterns = [
        r"(?:acct|account|#)\.?\s*(\d{4})",
        r"\((?:acct\s*)?(\d{4})\)",
    ]
    for pat in keyword_patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            return m.group(1)

    # Fallback: any bare 4-digit token in the known account-ID range.
    for m in re.finditer(r"\b(1[01]\d{2})\b", text):
        return m.group(1)
    return None


def best_fuzzy_match(name: str, candidates: dict[str, str]) -> tuple[str | None, float]:
    """
    Find the best matching account_id for a normalized company name.

    `candidates` maps account_id -> normalized_account_name.
    Returns (account_id_or_None, similarity_score_0_to_100).
    """
    normalized = normalize_company_name(name)
    best_id, best_score = None, 0.0
    for acct_id, cand_name in candidates.items():
        score = difflib.SequenceMatcher(None, normalized, cand_name).ratio() * 100
        if score > best_score:
            best_id, best_score = acct_id, score
    return best_id, round(best_score, 1)


def best_substring_match(block_text: str, candidates: dict[str, str]) -> tuple[str | None, float]:
    """
    Check whether any candidate's normalized account name appears as a
    contiguous substring anywhere in the (normalized) note block.

    This is far more robust than line-by-line fuzzy ratio matching for
    notes where the company name is buried mid-sentence, lowercase, or
    has a date/number prefix on the same line (e.g. "4/8 evergreen media
    1015", "march 22 TerraFirma Manufacturing"). Returns a high
    confidence score (95) on a hit so it ranks just below an explicit ID
    but above a generic fuzzy-ratio guess.
    """
    normalized_block = normalize_company_name(block_text[:300])
    for acct_id, cand_name in candidates.items():
        if cand_name and cand_name in normalized_block:
            return acct_id, 95.0
    return None, 0.0
