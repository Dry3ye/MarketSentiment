"""Surprise engine (brief §10).

surprise_z = (actual - forecast) / std(past surprises for this series)
With fewer than 12 past surprises the z is marked low confidence.
"""
from __future__ import annotations

import statistics
from typing import Iterable, Optional

from ..schemas import EconomicEvent

MIN_SURPRISE_SAMPLES = 12


def _stdev(xs: list[float]) -> Optional[float]:
    if len(xs) < 2:
        return None
    return statistics.pstdev(xs)


def compute_surprise(
    event: EconomicEvent, past_surprises: Iterable[float], default_sigma: float = 0.1
) -> EconomicEvent:
    """Fill surprise_z / low_confidence on a released event.

    With fewer than 12 past surprises the z is marked low confidence, but we still
    compute it using a series-typical sigma so the cards can react (brief §10).
    """
    history = [float(x) for x in past_surprises]
    if event.actual is None or event.forecast is None:
        event.surprise_z = None
        event.low_confidence = True
        return event

    std = _stdev(history)
    if std is None or std == 0:
        std = default_sigma
    z = (event.actual - event.forecast) / std
    event.surprise_z = round(z, 3)
    event.low_confidence = len(history) < MIN_SURPRISE_SAMPLES
    return event


def lean_from_surprise(event: EconomicEvent, instrument_lean: dict) -> Optional[float]:
    """Translate a surprise into a signed directional lean (-1..+1) for an
    instrument using the series' prior and the sign of the surprise."""
    if event.surprise_z is None:
        return None
    base = instrument_lean.get(event.series_id)
    # instrument_lean maps series_id -> base direction for that instrument
    if base is None:
        return None
    # surprise sign scales the base prior; clamp to [-1, 1]
    return max(-1.0, min(1.0, base * max(-1.0, min(1.0, event.surprise_z / 2.0))))
