"""Deterministic aggregation from stories to instrument sentiment (brief §9).

Every number on screen must trace to its stories, so this is pure, tested code
with no I/O and no model calls.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime
from typing import Iterable, Optional

from ..enums import Horizon, Instrument, Magnitude, SentimentLabel
from ..schemas import Contributor, SentimentSnapshot, Story, StoryStatus

DEFAULT_MAGNITUDE = {
    Magnitude.LOW.value: 0.25,
    Magnitude.MEDIUM.value: 0.5,
    Magnitude.HIGH.value: 0.75,
    Magnitude.EXTREME.value: 1.0,
}


@dataclass
class Weights:
    magnitude: dict = field(
        default_factory=lambda: dict(DEFAULT_MAGNITUDE)
    )
    k: float = 1.0  # tanh denominator: scaling of summed contributions
    M: float = 2.0  # conviction saturation: sum|contrib| at which conviction ~1
    source_weights: dict = field(default_factory=dict)
    default_half_life_minutes: int = 180
    novelty_new: float = 1.0
    novelty_not_new: float = 0.4
    mixed_agreement_threshold: float = 0.35
    evidence_min: float = 0.05  # min sum|contrib| to claim anything but "no news"


def _label_for(score: float, agreement: float, sum_abs: float, w: Weights) -> SentimentLabel:
    if sum_abs < w.evidence_min:
        return SentimentLabel.NO_NEWS
    if agreement < w.mixed_agreement_threshold and sum_abs >= w.evidence_min:
        return SentimentLabel.MIXED
    if score >= 60:
        return SentimentLabel.STRONG_BULLISH
    if score >= 20:
        return SentimentLabel.BULLISH
    if score > -20:
        return SentimentLabel.NEUTRAL
    if score > -60:
        return SentimentLabel.BEARISH
    return SentimentLabel.STRONG_BEARISH


def _conviction_label(c: float) -> str:
    if c < 0.33:
        return "low"
    if c < 0.66:
        return "medium"
    return "high"


def _price_check(score: float, recent_return: Optional[float]) -> str:
    if recent_return is None or abs(score) < 20 or abs(recent_return) < 1e-9:
        return "not_yet"
    return "confirming" if (score > 0) == (recent_return > 0) else "diverging"


def aggregate(
    stories: Iterable[Story],
    now: datetime,
    weights: Weights,
    recent_returns: Optional[dict[Instrument, float]] = None,
    calibrated: Optional[set[Instrument]] = None,
) -> dict[Instrument, dict[Horizon, SentimentSnapshot]]:
    """Aggregate stories into a sentiment snapshot per instrument per horizon."""
    recent_returns = recent_returns or {}
    calibrated = calibrated or set()

    # accumulators: (instrument, horizon) -> list of (story, contribution)
    acc: dict[tuple[Instrument, Horizon], list[tuple[Story, float, float]]] = {}

    for story in stories:
        sc = story.latest_score
        if not story.relevant or story.unscored or sc is None:
            continue
        if story.status == StoryStatus.DENIED:
            # A denial removes the story's contribution entirely.
            continue
        # effective source weight: mean of the story's sources (default 1.0)
        if story.source_ids:
            sw = sum(weights.source_weights.get(s, 1.0) for s in story.source_ids) / len(
                story.source_ids
            )
        else:
            sw = 1.0
        novelty = weights.novelty_new if story.is_new_information else weights.novelty_not_new
        age_min = max(0.0, (now - story.first_seen).total_seconds() / 60.0)

        for imp in sc.impacts:
            mag = weights.magnitude.get(imp.magnitude.value, 0.5)
            half = imp.half_life_minutes or weights.default_half_life_minutes
            decay = 0.5 ** (age_min / half)
            contrib = imp.direction * mag * imp.confidence * sw * novelty * decay
            key = (imp.instrument, imp.horizon)
            acc.setdefault(key, []).append((story, contrib, mag))

    result: dict[tuple[Instrument, Horizon], SentimentSnapshot] = {}
    for (instrument, horizon), rows in acc.items():
        sum_contrib = sum(c for _, c, _ in rows)
        sum_abs = sum(abs(c) for _, c, _ in rows)
        if sum_abs == 0:
            continue
        score = 100.0 * math.tanh(sum_contrib / weights.k)
        agreement = abs(sum_contrib) / sum_abs
        conviction = agreement * min(1.0, sum_abs / weights.M)
        label = _label_for(score, agreement, sum_abs, weights)

        # top contributors by absolute contribution
        ranked = sorted(rows, key=lambda r: abs(r[1]), reverse=True)
        top: list[Contributor] = []
        for story, contrib, _ in ranked[:5]:
            sc = story.latest_score
            imp = next(
                (i for i in (sc.impacts if sc else []) if i.instrument == instrument), None
            )
            top.append(
                Contributor(
                    story_id=story.id,
                    headline=story.headline,
                    direction=imp.direction if imp else 0.0,
                    magnitude=(imp.magnitude if imp else Magnitude.LOW),
                    confidence=imp.confidence if imp else 0.0,
                    signed_share=contrib / sum_abs,
                    reasoning=imp.reasoning if imp else "",
                    invalidated_if=story.invalidated_if,
                )
            )

        snap = SentimentSnapshot(
            instrument=instrument,
            horizon=horizon,
            score=round(score, 1),
            conviction=round(conviction, 3),
            label=label,
            agreement=round(agreement, 3),
            top_contributors=top,
            price_check=_price_check(score, recent_returns.get(instrument)),
            uncalibrated=instrument not in calibrated,
        )
        result[(instrument, horizon)] = snap
    return result
