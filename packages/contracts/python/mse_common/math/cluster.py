"""Greedy story clustering (brief §7 step 4): forty articles about one tariff
announcement are one story, not forty signals. One story cluster counts once."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from .dedupe import jaccard, tokenize

# tokens that signal the same concrete event across outlets
_STRONG = re_strong = None  # placeholder; real filtering below


@dataclass
class Clusterable:
    id: str
    text: str
    cluster_key: Optional[str] = None
    tokens: set = field(default_factory=set)

    def __post_init__(self):
        if not self.tokens:
            self.tokens = tokenize(self.text)


def cluster_items(items: list[Clusterable], threshold: float = 0.5) -> list[list[Clusterable]]:
    """Group items into clusters. Explicit cluster_key wins; otherwise use
    token Jaccard overlap. Returns a list of clusters (each a list of items)."""
    clusters: list[list[Clusterable]] = []
    # 1) explicit keys first
    by_key: dict[str, list[Clusterable]] = {}
    heuristic: list[Clusterable] = []
    for it in items:
        if it.cluster_key:
            by_key.setdefault(it.cluster_key, []).append(it)
        else:
            heuristic.append(it)

    for key, group in by_key.items():
        clusters.append(group)

    # 2) greedy heuristic clustering on the rest
    for it in heuristic:
        placed = False
        for c in clusters:
            # compare against the cluster's "spokesperson" (first item)
            if jaccard(it.tokens, c[0].tokens) >= threshold:
                c.append(it)
                placed = True
                break
        if not placed:
            clusters.append([it])
    return clusters
