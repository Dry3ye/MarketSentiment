"""Accuracy metrics (brief §12). Honest, reproducible from stored outcomes, no
look-ahead. Until outcomes exist, the endpoint says so rather than inventing a number.
"""
from __future__ import annotations

from statistics import mean
from typing import Optional

from mse_common.schemas import Outcome


def compute_accuracy(outcomes: list[Outcome]) -> dict:
    if not outcomes:
        return {
            "sample_size": 0,
            "hit_rate": None,
            "avg_abs_return": None,
            "by_score_bucket": {},
            "note": "No outcomes recorded yet. Outcomes accumulate forward as the engine runs; "
                    "in replay they are computed post-hoc from the recorded file.",
        }
    scored = [o for o in outcomes if o.score is not None]
    hits = [o for o in outcomes if o.hit is not None]
    hit_rate = round(mean(o.hit for o in hits), 3) if hits else None
    rets = [o.ret_15m for o in outcomes if o.ret_15m is not None]
    avg_abs = round(mean(abs(r) for r in rets), 5) if rets else None

    # average realised 15m return by score bucket
    buckets = {
        "bearish_strong": (-1.0, -0.3),
        "neutral": (-0.3, 0.3),
        "bullish_strong": (0.3, 1.0),
    }
    by_bucket = {}
    for name, (lo, hi) in buckets.items():
        rs = [o.ret_15m for o in scored if o.ret_15m is not None and lo <= o.score < hi]
        by_bucket[name] = round(mean(rs), 5) if rs else None

    return {
        "sample_size": len(outcomes),
        "hit_rate": hit_rate,
        "avg_abs_return_15m": avg_abs,
        "by_score_bucket_15m": by_bucket,
        "note": "Directional hit rate only. Calibrated probabilities and Brier scores arrive once "
                "enough outcomes are recorded; compare against the always-neutral baseline (0.5).",
    }
