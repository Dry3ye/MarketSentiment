"""Normalisation, dedup and clustering helpers (brief §7 steps 2-4).

Replay items may carry an explicit ``cluster_key`` to force grouping
(deterministic replay); live items fall back to a cheap token-overlap heuristic.
"""
from __future__ import annotations

import hashlib
import re
from datetime import datetime
from typing import Iterable, Optional

_STOP = set(
    "the a an and or of to in on at for with from by is are was were be been "
    "as it its this that these those has have had will would could may might "
    "said report reporting says according Reuters Bloomberg CNBC AP via com http "
    "https www news amid after before over under up down out new says".split()
)


def content_hash(text: str, url: Optional[str] = None) -> str:
    h = hashlib.sha256()
    h.update((url or "").encode("utf-8"))
    h.update(text.strip().lower().encode("utf-8"))
    return h.hexdigest()


def tokenize(text: str) -> set[str]:
    toks = re.findall(r"[a-z0-9\$]+", text.lower())
    return {t for t in toks if t not in _STOP and len(t) > 2}


def jaccard(a: set[str], b: set[str]) -> float:
    if not a and not b:
        return 0.0
    return len(a & b) / len(a | b)


def is_near_duplicate(new_text: str, existing: Iterable[tuple[str, datetime]], threshold: float = 0.85) -> Optional[str]:
    """Return the hash of an existing item this is a near-duplicate of, else None.

    Only compares against items seen within the 24h window (caller filters)."""
    nt = tokenize(new_text)
    if not nt:
        return None
    for text, _ts in existing:
        if jaccard(nt, tokenize(text)) >= threshold:
            return content_hash(text)
    return None
