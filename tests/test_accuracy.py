"""Offline tests for M5/M6 — outcome recording, resolution, and honest accuracy.

Covers:
  * compute_accuracy returns the honesty default (no fabricated win-rate) when
    there are zero outcomes, and real stats once outcomes resolve.
  * Engine._resolve_outcomes fills realised returns/hit from price bars (live),
    resolving closed windows and leaving open ones pending (never faked).
  * Engine live-mode decision capture records a forward-looking decision.
Brief §13 (accuracy & outcome tracking) — never invent a hit-rate.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from mse_common.enums import Horizon, Instrument, SentimentLabel
from mse_common.schemas import Bar, Outcome, SentimentSnapshot
from mse_common.clock import Clock
from services.api.accuracy import compute_accuracy
from services.api.config import Config
from services.api.engine import Engine
from services.api.store import Store
from services.api.ws import WSHub
from services.analysis.score import Scorer


def _bar(ts: datetime, close: float, inst=Instrument.NQ) -> Bar:
    return Bar(
        ts=ts, symbol=inst.value, open=close, high=close, low=close, close=close, volume=1
    )


class _FixedClock(Clock):
    def __init__(self, t: datetime) -> None:
        self._t = t

    def now(self) -> datetime:
        return self._t


def _engine_with_bars(base: datetime, p0: float | None, p15: float | None):
    store = Store(run_mode="live", config_version="cfg-1")
    if p0 is not None:
        store.add_bar(_bar(base, p0))
    if p15 is not None:
        store.add_bar(_bar(base + timedelta(minutes=15), p15))
    engine = Engine(Config.load(), store, Scorer(llm=None, use_llm=False), WSHub(), run_mode="live")
    return engine, store


def test_compute_accuracy_empty_is_honest():
    out = compute_accuracy([])
    assert out["sample_size"] == 0
    assert out["hit_rate"] is None
    assert "no outcome" in (out["note"] or "").lower()


def test_accuracy_from_resolved_outcomes():
    store = Store(run_mode="replay", config_version="cfg-1")
    store.record_outcome(
        Outcome(
            ref_type="snapshot", ref_id="nq-r", instrument=Instrument.NQ,
            horizon=Horizon.INTRADAY, score=50, ret_15m=0.01, hit=True,
        )
    )
    store.record_outcome(
        Outcome(
            ref_type="snapshot", ref_id="es-r", instrument=Instrument.ES,
            horizon=Horizon.INTRADAY, score=-50, ret_15m=-0.01, hit=True,
        )
    )
    acc = compute_accuracy(store.outcomes)
    assert acc["sample_size"] == 2
    assert abs(acc["hit_rate"] - 1.0) < 1e-9
    assert acc["avg_abs_return_15m"] is not None and abs(acc["avg_abs_return_15m"] - 0.01) < 1e-9


def test_resolve_outcomes_resolves_closed_window():
    base = datetime(2026, 1, 2, 14, 0, 0, tzinfo=timezone.utc)
    engine, store = _engine_with_bars(base, 100.0, 101.0)  # +1% in 15m
    store.record_outcome(
        Outcome(
            ref_type="snapshot", ref_id="nq-r", instrument=Instrument.NQ,
            horizon=Horizon.INTRADAY, score=50, recorded_at=base,
        )
    )
    engine._resolve_outcomes(base + timedelta(minutes=16))
    o = store.outcomes[0]
    assert o.ret_15m is not None
    assert o.hit is True


def test_resolve_outcomes_leaves_open_window_pending():
    # No price data at all -> p0 is None -> outcome stays pending (never faked).
    base = datetime(2026, 3, 4, 10, 0, 0, tzinfo=timezone.utc)
    engine, store = _engine_with_bars(base, None, None)
    store.record_outcome(
        Outcome(
            ref_type="snapshot", ref_id="nq-w", instrument=Instrument.NQ,
            horizon=Horizon.INTRADAY, score=40, recorded_at=base,
        )
    )
    engine._resolve_outcomes(base + timedelta(minutes=16))
    assert store.outcomes[0].hit is None
    assert store.outcomes[0].ret_15m is None


def test_live_capture_records_forward_decision():
    base = datetime(2026, 2, 2, 15, 0, 0, tzinfo=timezone.utc)
    engine, store = _engine_with_bars(base, 100.0, 101.0)
    engine.clock = _FixedClock(base)
    snap = SentimentSnapshot(
        instrument=Instrument.NQ, horizon=Horizon.INTRADAY, score=60,
        conviction=0.6, label=SentimentLabel.BULLISH, agreement=0.8, ts=base,
    )
    # live mode records a forward-looking decision from the current snapshot
    engine._capture_decisions(base, {(Instrument.NQ, Horizon.INTRADAY): snap})
    captured = [o for o in store.outcomes if o.instrument == Instrument.NQ and o.score == 60]
    assert captured, "live mode should record a forward-looking decision"
    # at the same instant the window is not yet closed, so it stays pending
    assert captured[0].hit is None
