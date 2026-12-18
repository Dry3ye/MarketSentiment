"""Integration tests for the live ingestion loop (M1).

These run the engine's live tick against fixture adapters (no network) to prove
the full path: adapter -> normalise -> dedupe/score -> aggregate -> snapshots, and
that sources are disclosed as missing/stale/blocked. Fail-soft behaviour is also
verified: a crashing adapter must not take down the loop.
"""
from __future__ import annotations

import asyncio

from mse_common import utcnow
from mse_common.enums import EventTier, Horizon, Instrument, RunMode, SourceType
from mse_common.schemas import EconomicEvent, RawItem, SourceHealth
from services.ingest.base import SourceMeta
from services.ingest import live as live_mod
from services.api.config import Config
from services.api.store import Store
from services.api.engine import Engine
from services.api.ws import WSHub
from services.analysis.score import Scorer


def _build_engine() -> Engine:
    config = Config.load()
    store = Store(run_mode=RunMode.LIVE)
    scorer = Scorer(llm=None, use_llm=False)  # rules fallback, no key needed
    return Engine(config, store, scorer, WSHub(), run_mode=RunMode.LIVE)


class _FixtureNews(live_mod.GdeltAdapter):
    def __init__(self, items):
        super().__init__(SourceMeta(id="fixture-news", type=SourceType.NEWS, weight=1.0, enabled=True, requires_key=False, approved=True), {})
        self._items = items

    async def poll(self):
        return self._items


class _FixtureCalendar(live_mod.FredAdapter):
    def __init__(self, events):
        super().__init__(SourceMeta(id="fixture-cal", type=SourceType.CALENDAR, weight=1.0, enabled=True, requires_key=False, approved=True), {})
        self._events = events

    async def fetch_events(self):
        return self._events


def _news_item(title: str) -> RawItem:
    t = utcnow()
    return RawItem(id=f"t-{title[:8]}", source="fixture-news", external_id=title, url=None,
                   title=title, text=title, published_at=t, received_at=t, processed_at=t)


def test_live_tick_ingests_scores_and_aggregates():
    eng = _build_engine()
    news = [
        _news_item("Fed signals rate cuts as inflation cools"),
        _news_item("Nasdaq futures rally on strong earnings"),
    ]
    cpi_event = EconomicEvent(
        id="fred-cpi", series_id="cpi", name="CPI (MoM, SA)",
        release_time=utcnow(), tier=EventTier.T1,
        forecast=0.3, previous=0.3, actual=0.5, source="fred",
    )
    adapters = [_FixtureNews(news), _FixtureCalendar([cpi_event])]

    asyncio.run(eng._live_tick(adapters))

    # news was scored by the rules fallback
    scored = [s for s in eng.store.story_list() if s.latest_score]
    assert scored, "news should be scored"

    # the macro actual produced a surprise z-score and a synthetic story
    assert eng.store.events["fred-cpi"].surprise_z is not None
    assert abs(eng.store.events["fred-cpi"].surprise_z - 2.0) < 1e-6
    cal_story = [s for s in eng.store.story_list() if s.source_ids == ["calendar"]]
    assert cal_story, "a calendar-sourced story should exist"

    # recompute produced per-instrument snapshots
    for inst in (Instrument.NQ, Instrument.ES, Instrument.GC):
        assert (inst, Horizon.SESSION) in eng.store.snapshots


def test_fail_soft_does_not_crash_loop():
    eng = _build_engine()

    class _Boom(live_mod.GdeltAdapter):
        def __init__(self):
            super().__init__(SourceMeta(id="boom", type=SourceType.NEWS, weight=1.0, enabled=True, requires_key=False, approved=True), {})

        async def poll(self):
            raise RuntimeError("network unreachable")

    boom = _Boom()
    # should not raise; adapter health must be marked unhealthy
    asyncio.run(eng._live_tick([boom]))
    assert boom.health.ok is False
    assert boom.health.consecutive_failures >= 1


def test_source_disclosure_flags():
    eng = _build_engine()
    eng._register_sources()
    sources = eng.store.sources

    # ForexFactory: display-only / ToS-blocked -> mocked + not fresh
    assert sources["forexfactory"].mocked is True
    assert sources["forexfactory"].fresh is False

    # FRED: requires a key that is absent -> not feeding
    assert sources["fred"].fresh is False

    # GDELT: no key, enabled, approved -> feeding
    assert sources["gdelt"].fresh is True

    # keyed-but-present sources stay optimistic until a poll fails
    assert sources["rss"].fresh is True


def test_build_live_adapters_uses_registry():
    eng = _build_engine()
    adapters = eng._build_live_adapters()
    # every configured source with a registered class should yield an adapter
    ids = {a.id for a in adapters}
    assert "gdelt" in ids and "fred" in ids and "cftc" in ids
    # ToS-blocked FF is still built (engine gates it via is_active)
    assert "forexfactory" in ids


def test_provider_error_does_not_expose_key(monkeypatch):
    monkeypatch.setenv("FINNHUB_API_KEY", "test-secret")
    engine = _build_engine()
    engine._register_sources()
    adapter = next(a for a in engine._build_live_adapters() if a.id == "finnhub")
    adapter.health = SourceHealth(ok=False, last_error="401 /news?token=test-secret")
    engine._mark_source(adapter)
    source = engine.store.sources["finnhub"]
    assert not source.health.ok
    assert "test-secret" not in source.model_dump_json()


def test_slow_news_does_not_block_other_feeds():
    async def exercise():
        eng = _build_engine()
        eng._register_sources()
        ready = asyncio.Event()
        slow = _FixtureNews([])
        fast = _FixtureNews([])

        async def wait_for_other_feed():
            await ready.wait()
            return []

        async def publish_ready():
            ready.set()
            return []

        slow.poll = wait_for_other_feed
        fast.poll = publish_ready
        await asyncio.wait_for(eng._live_tick([slow, fast]), timeout=1)
        assert ready.is_set()

    asyncio.run(exercise())


def test_restricted_live_source_uses_rules(monkeypatch):
    from unittest.mock import AsyncMock
    eng = _build_engine()
    eng._register_sources()
    scoring = AsyncMock(wraps=eng.scorer.score)
    monkeypatch.setattr(eng.scorer, "score", scoring)
    item = _news_item("Fed signals rate cuts")
    item.source = "finnhub"
    asyncio.run(eng.on_news_item(item))
    assert scoring.await_args.kwargs["force_rules"] is True
