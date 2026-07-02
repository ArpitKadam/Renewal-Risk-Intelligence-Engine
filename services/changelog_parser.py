from __future__ import annotations
from models import SDKExposure

_LEGACY_V3_PREFIXES = ("v3.",)
_V4_0_AND_4_1 = ("v4.0.", "v4.1.")


def classify_sdk_exposure(account_id: str, sdk_version: str) -> SDKExposure:
    
    flags: list[str] = []
    score = 0.0

    if sdk_version.startswith(_LEGACY_V3_PREFIXES):
        flags.append(
            "On SDK v3.x: REST Content Delivery API v2 sunsets 2026-04-30 (final extension) "
            "and v3.x stops receiving security patches after the same date. Hard breakage risk."
        )
        score += 0.7
    elif sdk_version.startswith(_V4_0_AND_4_1):
        flags.append(
            "On SDK v4.0/v4.1: missed the v4.2.3 locale-fallback bugfix and is exposed to the "
            "circular-reference locale bug; also missed the Visual Builder v4.1.0 minimum baseline."
        )
        score += 0.3
    elif sdk_version == "v4.2.0":
        flags.append(
            "On SDK v4.2.0 exactly: shipped with the breaking response-envelope change "
            "(entry -> data) -- worth confirming their integration was updated, not just upgraded."
        )
        score += 0.15

    return SDKExposure(account_id=account_id, sdk_version=sdk_version, exposure_flags=flags, exposure_score=min(score, 1.0))
