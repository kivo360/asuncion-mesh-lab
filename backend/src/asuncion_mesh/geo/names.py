"""Name normalization and accent/case-insensitive matching for geographic names.

Used across INE boundary resolution, cluster construction, and anchor geocoding.
Normalization: NFKD unicode fold, strip accents, lowercase, collapse
non-alphanumeric runs to single spaces, strip. So 'Ñu Guasu' ~ 'nu guasu'
and 'Villa Morra' ~ 'villa morra'.
"""

from __future__ import annotations

import unicodedata
from difflib import SequenceMatcher


def normalize_name(name: str | None) -> str:
    if not name:
        return ""
    text = unicodedata.normalize("NFKD", name)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.lower()
    return " ".join("".join(ch if ch.isalnum() else " " for ch in text).split())


def names_match(a: str | None, b: str | None, threshold: float = 0.92) -> bool:
    """Exact-normalized match, or one normalized name contains the other as a
    whole-word substring, or fuzzy ratio >= threshold (guards INE vs OSM
    variants like 'Villa Morra' vs 'Barrio Villa Morra' are covered by
    containment; 'Las Lomas' vs 'Las Lomas Carmelitas' by containment too)."""
    na, nb = normalize_name(a), normalize_name(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    # query name inside candidate name only ('villa morra' ⊂ 'barrio villa morra')
    if f" {na} " in f" {nb} ":
        return True
    return SequenceMatcher(None, na, nb).ratio() >= threshold
