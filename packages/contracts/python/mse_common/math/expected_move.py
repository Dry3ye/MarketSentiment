"""Expected-move math (brief §11).

Two pieces, kept strictly apart:
  A. Baseline range from volatility (forward-looking, distribution-free).
  B. Event move from history (median absolute move, percentiles, hit rate).
News-conditional lean (C) is derived from outcomes in analysis, not here.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

from ..enums import Horizon, Instrument
from ..schemas import ExpectedMove

REGULAR_SESSION_MINUTES = 390  # ~6.5h US equity/CME session


def daily_sigma_points(price: float, implied_vol_pct: float) -> float:
    """one_day_sigma_points = price * (iv/100) / sqrt(252)."""
    return price * (implied_vol_pct / 100.0) / math.sqrt(252.0)


def intraday_fraction(minutes_elapsed_in_session: float) -> float:
    frac = max(0.0, min(1.0, minutes_elapsed_in_session / REGULAR_SESSION_MINUTES))
    return math.sqrt(frac)


@dataclass
class VolInputs:
    price: float
    implied_vol_pct: Optional[float] = None  # e.g. VXN/VIX/GVZ
    realised_vol_pct: Optional[float] = None  # fallback if IV stale/missing
    prior_close: Optional[float] = None
    minutes_elapsed: float = 0.0
    iv_stale: bool = False


def compute_expected_move(
    instrument: Instrument,
    vol: VolInputs,
    horizon: Horizon,
    source_label: str = "implied_vol",
) -> ExpectedMove:
    """Returns the 1-sigma band and how much of it is already used."""
    iv = vol.implied_vol_pct
    stale = vol.iv_stale or iv is None
    vol_pct = iv if iv is not None else vol.realised_vol_pct

    if vol_pct is None:
        # Nothing to estimate from.
        return ExpectedMove(
            instrument=instrument,
            horizon=horizon,
            method="none",
            stale=True,
        )

    sigma = daily_sigma_points(vol.price, vol_pct)
    if horizon == Horizon.INTRADAY:
        sigma = sigma * intraday_fraction(vol.minutes_elapsed)
        method = "implied_vol_intraday" if not stale else "realised_vol_intraday"
    else:
        method = source_label if not stale else "realised_vol"

    low = vol.price - sigma
    high = vol.price + sigma
    amount_used = None
    if vol.prior_close is not None and sigma > 0:
        amount_used = max(0.0, min(1.0, abs(vol.price - vol.prior_close) / (2 * sigma)))

    return ExpectedMove(
        instrument=instrument,
        horizon=horizon,
        sigma_points=round(sigma, 2),
        range_low=round(low, 2),
        range_high=round(high, 2),
        method=method,
        inputs={
            "price": vol.price,
            "vol_pct": vol_pct,
            "source": "implied" if not stale else "realised",
        },
        sample_size=0,
        stale=stale,
        amount_used_pct=round(amount_used, 3) if amount_used is not None else None,
    )


@dataclass
class HistMove:
    median_abs: float
    p25: float
    p75: float
    sample_size: int
    hit_rate_by_direction: dict[str, float] = None  # "up"/"down" -> hit rate


def summarise_event_moves(absolute_moves: list[float]) -> Optional[HistMove]:
    """Median absolute move + 25/75 percentile band + sample size."""
    if not absolute_moves:
        return None
    s = sorted(absolute_moves)
    n = len(s)
    med = s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2.0

    def pct(p: float) -> float:
        idx = max(0, min(n - 1, int(round(p * (n - 1)))))
        return s[idx]

    return HistMove(
        median_abs=round(med, 2),
        p25=round(pct(0.25), 2),
        p75=round(pct(0.75), 2),
        sample_size=n,
    )
