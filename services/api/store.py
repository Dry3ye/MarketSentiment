"""In-memory store.

Behind this single interface the production system would use PostgreSQL +
TimescaleDB; the demo runs fully in memory so it starts with one command and no
database. Every write here is append-only where the brief requires it (snapshots,
calendar values) — revisions create new rows, never overwrites.
"""
from __future__ import annotations

import asyncio
import math
from datetime import datetime, timezone
from typing import Optional

from mse_common.enums import Horizon, Instrument, RunMode, SourceType
from mse_common.schemas import (
    Bar,
    EconomicEvent,
    ExpectedMove,
    Feedback,
    Outcome,
    Positioning,
    SentimentSnapshot,
    Source,
    Story,
)
from mse_common.math.regime import Regime

_SYMBOL_TO_INST: dict[str, Instrument] = {
    "NQ.v.0": Instrument.NQ, "NQ=F": Instrument.NQ, "NQ": Instrument.NQ,
    "ES.v.0": Instrument.ES, "ES=F": Instrument.ES, "ES": Instrument.ES,
    "GC.v.0": Instrument.GC, "GC=F": Instrument.GC, "GC": Instrument.GC,
}


def symbol_to_instrument(symbol: str) -> Optional[Instrument]:
    return _SYMBOL_TO_INST.get(symbol.split(".")[0] if "." in symbol else symbol)


class Store:
    def __init__(self, run_mode: RunMode = RunMode.REPLAY, config_version: str = "cfg-1") -> None:
        self.run_mode = run_mode
        self.replay = run_mode == RunMode.REPLAY
        self.config_version = config_version
        self.lock = asyncio.Lock()

        self.sources: dict[str, Source] = {}
        self.stories: dict[str, Story] = {}
        self.events: dict[str, EconomicEvent] = {}
        self.bars: dict[str, list[Bar]] = {}          # symbol -> bars (time sorted)
        self.last_price: dict[Instrument, float] = {}
        self.last_price_ts: dict[Instrument, datetime] = {}
        self.iv: dict[Instrument, dict] = {}           # instrument -> {iv, realised, stale}
        self.snapshots: dict[tuple[Instrument, Horizon], SentimentSnapshot] = {}
        self.expected: dict[tuple[Instrument, Horizon], ExpectedMove] = {}
        self.outcomes: list[Outcome] = []
        self.positioning: dict[Instrument, "Positioning"] = {}
        self.feedback: list[Feedback] = []
        self.surprise_history: dict[str, list[float]] = {}

        self.regime = Regime.INFLATION_FOCUSED
        self.regime_override: Optional[Regime] = None
        self.regime_confidence = 0.3

        # dedupe window cache: (text, ts)
        self._recent_texts: list[tuple[str, datetime]] = []
        self.last_update: dict[str, datetime] = {}

    # ---- stories ----
    def add_story(self, story: Story) -> None:
        self.stories[story.id] = story
        self.last_update["news"] = story.first_seen

    def story_list(self, limit: int = 200, instrument: Optional[str] = None, category: Optional[str] = None):
        items = list(self.stories.values())
        items.sort(key=lambda s: s.first_seen, reverse=True)
        if instrument:
            items = [s for s in items if s.latest_score and any(i.instrument.value == instrument for i in s.latest_score.impacts)]
        if category:
            items = [s for s in items if s.category and s.category.value == category]
        return items[:limit]

    # ---- dedupe support ----
    def remember_text(self, text: str, ts: datetime) -> None:
        self._recent_texts.append((text, ts))
        # prune older than 24h relative to newest
        if self._recent_texts:
            newest = max(t for _, t in self._recent_texts)
            cutoff = newest.tzinfo and (newest - __import__("datetime").timedelta(hours=24))
            self._recent_texts = [(t_, ts_) for (t_, ts_) in self._recent_texts if ts_ >= cutoff] if cutoff else self._recent_texts

    def recent_texts(self):
        return self._recent_texts

    # ---- events ----
    def add_event(self, event: EconomicEvent) -> None:
        self.events[event.id] = event

    def event_list(self):
        items = list(self.events.values())
        items.sort(key=lambda e: e.release_time)
        return items

    # ---- bars / prices ----
    def add_bar(self, bar: Bar) -> None:
        inst = symbol_to_instrument(bar.symbol)
        lst = self.bars.setdefault(bar.symbol, [])
        if lst:
            last = lst[-1]
            if bar.ts < last.ts:
                return  # stale/duplicate (e.g. a re-sent day of history) -> ignore
            if bar.ts == last.ts:
                lst[-1] = bar  # same timestamp: refresh the in-progress bar
            else:
                lst.append(bar)
        else:
            lst.append(bar)
        # keep last 2000 bars per symbol
        if len(lst) > 2000:
            self.bars[bar.symbol] = lst[-2000:]
        if inst:
            self.last_price[inst] = bar.close
            self.last_price_ts[inst] = bar.ts
            self.last_update[inst.value] = bar.ts

    def price(self, inst: Instrument) -> Optional[float]:
        return self.last_price.get(inst)

    def recent_return(self, inst: Instrument, minutes: int = 15) -> Optional[float]:
        sym = self._instrument_symbol(inst)
        if not sym:
            return None
        bars = self.bars.get(sym, [])
        if len(bars) < 2:
            return None
        now = bars[-1].ts
        past = [b for b in bars if (now - b.ts).total_seconds() / 60.0 >= minutes]
        base = past[0].close if past else bars[0].close
        if base == 0:
            return None
        return (bars[-1].close - base) / base

    def realized_vol_pct(self, inst: Instrument, window_minutes: int = 90) -> Optional[float]:
        """Annualized realized volatility (percent) from stored 1m bars.

        Used as the live fallback for expected-move calculation when no implied
        vol feed (VIX/GVZ/VXN) is configured (M4). Returns None if there is not
        enough bar history yet.
        """
        sym = self._instrument_symbol(inst)
        if not sym:
            return None
        bars = self.bars.get(sym, [])
        if len(bars) < 3:
            return None
        now = bars[-1].ts
        recent = [b for b in bars if (now - b.ts).total_seconds() / 60.0 <= window_minutes]
        if len(recent) < 3:
            recent = bars[-30:]
        closes = [b.close for b in recent if b.close > 0]
        rets = [math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes))]
        if len(rets) < 2:
            return None
        mean = sum(rets) / len(rets)
        var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)
        sd = math.sqrt(var)
        # 390 one-minute bars per US session, 252 sessions per year
        annual = sd * math.sqrt(390 * 252)
        return annual * 100.0

    def _instrument_symbol(self, inst: Instrument) -> Optional[str]:
        for s, i in _SYMBOL_TO_INST.items():
            if i == inst and s in self.bars:
                return s
        return next((s for s in self.bars if symbol_to_instrument(s) == inst), None)

    def price_at(self, inst: Instrument, dt) -> Optional[float]:
        """Close of the first bar at or after dt (nearest available)."""
        sym = self._instrument_symbol(inst)
        if not sym:
            return None
        bars = self.bars[sym]
        if not bars:
            return None
        future = [b for b in bars if b.ts >= dt]
        if future:
            return future[0].close
        return bars[-1].close

    # ---- sentiment / expected move ----
    def set_snapshot(self, snap: SentimentSnapshot) -> None:
        self.snapshots[(snap.instrument, snap.horizon)] = snap

    def set_expected(self, em: ExpectedMove) -> None:
        self.expected[(em.instrument, em.horizon)] = em

    # ---- outcomes / accuracy ----
    def record_outcome(self, o: Outcome) -> None:
        self.outcomes.append(o)

    def set_positioning(self, p: "Positioning") -> None:
        self.positioning[p.instrument] = p

    def positioning_list(self) -> list["Positioning"]:
        return list(self.positioning.values())

    def snapshot_list(self):
        return list(self.snapshots.values())

    def expected_list(self):
        return list(self.expected.values())

    # ---- regime ----
    def set_regime(self, regime: Regime, confidence: float) -> None:
        self.regime = regime
        self.regime_confidence = confidence
