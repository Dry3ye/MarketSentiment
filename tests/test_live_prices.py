"""Tests for M3 — live tick price feed (Yahoo Finance, free / no key).

All tests run offline. Parsing is exercised against a recorded Yahoo v8 chart
payload; the live HTTP path is verified by (a) the fail-soft branch with a
patched client and (b) an engine-level ingestion test using a fixture adapter.
The store's timestamp dedup (so a re-sent day of history doesn't duplicate
bars across polls) is also asserted.
"""
from __future__ import annotations

import asyncio
import json
import os

import httpx
from mse_common.enums import Instrument, RunMode, SourceType
from mse_common.schemas import RawItem
from services.api.config import Config
from services.api.engine import Engine
from services.api.store import Store
from services.api.ws import WSHub
from services.analysis.score import Scorer
from services.ingest import live as live_mod
from services.ingest.base import AdapterKind, SourceMeta
from services.ingest.live import YahooPricesAdapter
from services.ingest.replay import BarRecord

_FIXTURE_DIR = os.path.join(os.path.dirname(__file__), "fixtures")


def _load(name: str) -> dict:
    with open(os.path.join(_FIXTURE_DIR, name)) as fh:
        return json.load(fh)


def _prices_adapter() -> YahooPricesAdapter:
    return YahooPricesAdapter(
        SourceMeta(id="yahoo", type=SourceType.PRICES, weight=1.0, enabled=True,
                   requires_key=False, approved=True),
        {"symbols": {"NQ": "NQ=F", "ES": "ES=F", "GC": "GC=F"}},
    )


def _bar(symbol: str, ts, close: float) -> BarRecord:
    return BarRecord(ts=ts, symbol=symbol, timeframe="1m",
                     open=close, high=close, low=close, close=close, volume=1.0)


def _build_engine() -> Engine:
    config = Config.load()
    store = Store(run_mode=RunMode.LIVE)
    scorer = Scorer(llm=None, use_llm=False)
    return Engine(config, store, scorer, WSHub(), run_mode=RunMode.LIVE)


# --------------------------------------------------------------------------- #
# Adapter parsing
# --------------------------------------------------------------------------- #
def test_parse_chart_returns_normalised_bars():
    ad = _prices_adapter()
    bars = ad._parse_chart("NQ=F", _load("yahoo_chart.json"))
    assert len(bars) == 20
    b0 = bars[0]
    assert b0.symbol == "NQ=F"
    assert b0.timeframe == "1m"
    assert isinstance(b0.open, float) and isinstance(b0.close, float)
    # bars are ascending in time
    assert bars[-1].ts > bars[0].ts


def test_parse_chart_skips_null_bars():
    ad = _prices_adapter()
    bars = ad._parse_chart("NQ=F", _load("yahoo_chart_gap.json"))
    # one close was null -> that bar is skipped
    assert len(bars) == 19


def test_parse_chart_handles_empty_result():
    ad = _prices_adapter()
    assert ad._parse_chart("NQ=F", {"chart": {"result": None, "error": "nope"}}) == []


# --------------------------------------------------------------------------- #
# Adapter HTTP fail-soft (no network)
# --------------------------------------------------------------------------- #
class _BoomClient:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def get(self, *a, **k):
        raise httpx.ConnectError("network unreachable")


def test_poll_bars_fail_soft(monkeypatch):
    monkeypatch.setattr(httpx, "AsyncClient", _BoomClient)
    ad = _prices_adapter()
    bars = asyncio.run(ad.poll_bars())
    assert bars == []
    assert ad.health.ok is False


# --------------------------------------------------------------------------- #
# Engine-level: live bars feed price + recent_return + session open
# --------------------------------------------------------------------------- #
class _FixturePrices(YahooPricesAdapter):
    def __init__(self, bars):
        super().__init__(
            SourceMeta(id="yahoo", type=SourceType.PRICES, weight=1.0, enabled=True,
                       requires_key=False, approved=True),
            {"symbols": {"NQ": "NQ=F", "ES": "ES=F", "GC": "GC=F"}},
        )
        self._bars = bars

    async def poll_bars(self):
        return self._bars


def test_live_tick_ingests_prices_and_updates_state():
    eng = _build_engine()
    nq_bars = _prices_adapter()._parse_chart("NQ=F", _load("yahoo_chart.json"))
    es_bars = [_bar("ES=F", b.ts, 5200.0 + i) for i, b in enumerate(nq_bars)]
    gc_bars = [_bar("GC=F", b.ts, 2300.0 + i) for i, b in enumerate(nq_bars)]
    all_bars = nq_bars + es_bars + gc_bars

    asyncio.run(eng._live_tick([_FixturePrices(all_bars)]))

    # bars stored per symbol
    assert len(eng.store.bars["NQ=F"]) == 20
    assert len(eng.store.bars["ES=F"]) == 20
    assert len(eng.store.bars["GC=F"]) == 20

    # last price + session open seeded
    assert eng.store.price(Instrument.NQ) is not None
    assert eng._open.get(Instrument.NQ) is not None

    # 15m return is computable now that we have history
    rr = eng.store.recent_return(Instrument.NQ)
    assert rr is not None

    # recompute produced snapshots carrying a price check
    from mse_common.enums import Horizon
    snap = eng.store.snapshots.get((Instrument.NQ, Horizon.SESSION))
    assert snap is not None
    assert snap.price_check is not None


def test_price_bars_do_not_duplicate_across_polls():
    eng = _build_engine()
    nq_bars = _prices_adapter()._parse_chart("NQ=F", _load("yahoo_chart.json"))
    # two identical polls of the same day of history must NOT duplicate bars
    asyncio.run(eng._live_tick([_FixturePrices(list(nq_bars))]))
    first_len = len(eng.store.bars["NQ=F"])
    asyncio.run(eng._live_tick([_FixturePrices(list(nq_bars))]))
    assert len(eng.store.bars["NQ=F"]) == first_len == 20


# --------------------------------------------------------------------------- #
# Source disclosure
# --------------------------------------------------------------------------- #
def test_prices_source_disclosed_as_live():
    eng = _build_engine()
    eng._register_sources()
    src = eng.store.sources["yahoo"]
    assert src.type == SourceType.PRICES
    assert src.fresh is True
    assert src.mocked is False
    assert "yahoo" in {a.id for a in eng._build_live_adapters()}
