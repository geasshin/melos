"""Shared text normalization helpers (pure, zero dependencies)."""
from __future__ import annotations

import re
import unicodedata

UNKNOWN_ARTIST = "Artiste inconnu"


def name_key(text: str | None) -> str:
    """Stable identity key for artists and albums: casefold, no accents, single spaces."""
    if not text:
        return ""
    s = unicodedata.normalize("NFKD", text)
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.casefold().replace("&", " and ")
    s = re.sub(r"[^\w]+", " ", s, flags=re.UNICODE)
    return re.sub(r"\s+", " ", s).strip()
