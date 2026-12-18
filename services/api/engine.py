"""Engine: orchestrates ingest -> normalise -> dedupe -> cluster -> score ->
aggregate -> expected move -> surprise, and publishes to the WebSocket hub.

Replay mode plays a recorded file against a controllable clock. Live mode polls
free adapters. Both paths share the same store and publish the same message types.
"""
from __future__ import annotations

import asyncio
import os
from datetime import datetime, timezone, timedelta
from typing import Any, Optional

from mse_common import utcnow
from mse_common.enums import (
    Category,
    Channel,
    Horizon,
    Instrument,
    Magnitude,
    RunMode,
    SentimentLabel,
    StoryStatus,
)
from mse_common.math.aggregation import Weights, aggregate
from mse_common.math.dedupe import content_hash, is_near_duplicate
from mse_common.math.expected_move import VolInputs, compute_expected_move
from mse_common.math.regime import classify_regime, Regime
from mse_common.math.rules import guess_category
from mse_common.math.surprise import compute_surprise
from mse_common.schemas import (
    Bar,
    EconomicEvent,
    EventTier,
    ExpectedMove,
    Impact,
    Outcome,
    RawItem,
    ScoreOutput,
    SentimentSnapshot,
    Source,
    SourceHealth,
    SourceType,
    Story,
)
from mse_common.clock import Clock, ReplayClock, ReplayController

from services.ingest.replay import (
    BarRecord,
    EventActualRecord,
    EventRecord,
    NewsRecord,
    RegimeRecord,
    VolRecord,
    chrono,
    load,
)
from services.ingest.base import AdapterKind, SourceMeta, SourceAdapter
from services.analysis.score import Scorer
from services.api.store import Store
from services.api.ws import WSHub

INSTRUMENTS = [Instrument.NQ, Instrument.ES, Instrument.GC]
HORIZONS = [Horizon.INTRADAY, Horizon.SESSION, Horizon.MULTI_DAY]

_SERIES_CATEGORY = {
    "cpi": Category.INFLATION, "ppi": Category.INFLATION, "pce": Category.INFLATION,
    "mich_inflation": Category.INFLATION, "fomc": Category.FED, "fed_speaker": Category.FED,
    "nfp": Category.LABOUR, "unemployment": Category.LABOUR, "ahe": Category.LABOUR,
    "jobless_claims": Category.LABOUR, "jolts": Category.LABOUR, "adp": Category.LABOUR,
    "gdp": Category.GROWTH, "retail_sales": Category.GROWTH, "ism_manufacturing": Category.GROWTH,
    "ism_services": Category.GROWTH, "mich_sentiment": Category.GROWTH,
}

_CHANNEL_BY_CAT = {
    Category.INFLATION: Channel.RATES, Category.FED: Channel.RATES,
    Category.REGULATION: Channel.RATES, Category.LABOUR: Channel.RISK_APPETITE,
    Category.GROWTH: Channel.RISK_APPETITE, Category.TARIFFS: Channel.RISK_APPETITE,
    Category.GEOPOLITICS: Channel.RISK_APPETITE, Category.CREDIT: Channel.RISK_APPETITE,
    Category.EARNINGS: Channel.EARNINGS, Category.FLOWS: Channel.SAFE_HAVEN,
    Category.OTHER: Channel.RATES,
}


class Engine:
    def __init__(
        self,
        config,
        store: Store,
        scorer: Scorer,
        hub: WSHub,
        run_mode: RunMode = RunMode.REPLAY,
        replay_path: Optional[str] = None,
        replay_speed: float = 120.0,
        clock: Optional[Clock] = None,
    ) -> None:
        self.config = config
        self.store = store
        self.scorer = scorer
        self.hub = hub
        self.run_mode = run_mode
        self.replay_path = replay_path
        self.replay_speed = replay_speed
        self.clock: Clock = clock or Clock()
        self._open: dict[Instrument, float] = {}
        self._open_ts: dict[Instrument, datetime] = {}
        # accuracy / outcome tracking (M5): record a "decision" at most every
        # DECISION_INTERVAL_MIN per (instrument, horizon), then resolve its
        # realised move once the window has elapsed.
        self._decision_interval_min = float(os.environ.get("DECISION_INTERVAL_MIN", "15"))
        self._last_decision_at: dict[tuple[Instrument, Horizon], datetime] = {}
        self._dup_hash_to_story: dict[str, str] = {}
        self._cluster_to_story: dict[str, str] = {}
        self._surprise_history: dict[str, list[float]] = {}
        self._counter = 0
        self._sec_contact = os.environ.get("SEC_CONTACT_EMAIL", "").strip()

    # ------------------------------------------------------------------
    def build_weights(self) -> Weights:
        w = self.config.weights
        return Weights(
            magnitude=w.get("magnitude", {}),
            k=w.get("k", 2.0),
            M=w.get("M", 3.0),
            source_weights=w.get("source_weights", {}),
            default_half_life_minutes=w.get("default_half_life_minutes", 180),
            novelty_new=w.get("novelty_new", 1.0),
            novelty_not_new=w.get("novelty_not_new", 0.4),
            mixed_agreement_threshold=w.get("mixed_agreement_threshold", 0.35),
            evidence_min=w.get("evidence_min", 0.05),
        )

    # ------------------------------------------------------------------
    async def start(self) -> None:
        self._register_sources()
        if self.run_mode == RunMode.REPLAY:
            await self.run_replay()
        else:
            await self.run_live()

    def _register_sources(self) -> None:
        for s in self.config.sources.get("sources", []):
            is_replay_source = s.get("type") == "replay"
            enabled = bool(s.get("enabled", True))
            requires_key = bool(s.get("requires_key", False))
            approved = bool(s.get("approved", True))
            has_key = bool(self.config.key_for(s["id"]))
            note = s.get("note")

            if s["id"] == "sec" and not self._sec_contact:
                enabled = False
                note = "Set SEC_CONTACT_EMAIL in .env to identify requests to EDGAR"
            if self.run_mode == RunMode.LIVE and is_replay_source:
                # replay file is not a live feed
                active, mocked, fresh = False, True, False
                note = note or "replay mode only"
            elif self.run_mode == RunMode.REPLAY and not is_replay_source:
                # live vendors are not polled during replay
                active, mocked, fresh = False, False, False
                note = note or "live source (replay mode)"
            else:
                active = enabled and (not requires_key or has_key) and approved
                # ToS-blocked / display-only sources (e.g. ForexFactory) are flagged
                # as not-ingested; the dashboard discloses this instead of faking data.
                mocked = not approved
                fresh = active and not mocked
                if not active:
                    note = note or ("key required" if requires_key else "disabled")
                if mocked:
                    note = "Display only · awaiting source approval"

            self.store.sources[s["id"]] = Source(
                id=s["id"],
                type=SourceType(s.get("type", "news")),
                weight=float(s.get("weight", 1.0)),
                enabled=active, licence=s.get("licence", {}),
                health=SourceHealth(ok=active),
                note=note,
                fresh=fresh,
                mocked=mocked,
            )

    async def run_replay(self) -> None:
        records = load(self.replay_path)
        chrono_items = chrono(records)
        start = chrono_items[0][0] if chrono_items else utcnow()
        rclock = ReplayClock(start=start)
        self.clock = rclock
        items = []
        for ts, rec in chrono_items:
            items.append((ts, lambda r=rec: self.dispatch(r)))
        controller = ReplayController(rclock, speed=self.replay_speed)
        controller.load(items)
        await controller.run()
        # post-hoc backtest: record realised moves relative to each decision time.
        # (For live use this is done forward in time; here it runs after the file ends.)
        await self.finalize_outcomes()

    async def finalize_outcomes(self) -> None:
        """Record realised moves vs each decision-time score (post-hoc backtest)."""
        for story in self.store.story_list():
            sc = story.latest_score
            if sc is None or story.unscored:
                continue
            t0 = story.first_seen
            for imp in sc.impacts:
                inst = imp.instrument
                p0 = self.store.price_at(inst, t0)
                if p0 is None or p0 == 0:
                    continue
                p15 = self.store.price_at(inst, t0 + timedelta(minutes=15))
                p1h = self.store.price_at(inst, t0 + timedelta(minutes=60))
                pses = self.store.price_at(inst, t0 + timedelta(hours=8))
                r15 = (p15 - p0) / p0 if p15 else None
                r1h = (p1h - p0) / p0 if p1h else None
                rses = (pses - p0) / p0 if pses else None
                hit = None
                if imp.direction != 0 and r15 is not None:
                    hit = (imp.direction > 0) == (r15 > 0)
                self.store.record_outcome(
                    Outcome(
                        ref_type="impact", ref_id=f"{story.id}:{inst.value}",
                        instrument=inst, horizon=imp.horizon,
                        score=round(imp.direction * imp.confidence, 3),
                        ret_15m=r15, ret_1h=r1h, ret_session=rses, hit=hit,
                    )
                )

    async def dispatch(self, rec: dict[str, Any]) -> None:
        try:
            t = rec.get("type")
            if t == "news":
                await self.on_news(NewsRecord(**self._news_kwargs(rec)))
            elif t == "bar":
                await self.on_bar(BarRecord(**self._bar_kwargs(rec)))
            elif t == "event":
                await self.on_event(EventRecord(**self._event_kwargs(rec)))
            elif t == "event_actual":
                await self.on_event_actual(EventActualRecord(**self._event_actual_kwargs(rec)))
            elif t == "vol":
                await self.on_vol(VolRecord(**self._vol_kwargs(rec)))
            elif t == "regime":
                await self.on_regime(RegimeRecord(**rec))
        except Exception as e:  # noqa: BLE001
            # one bad record must not kill the replay
            print(f"[engine] skipped record {rec.get('type')}: {e}")

    # ---- record parsing helpers ----
    @staticmethod
    def _news_kwargs(rec):
        return dict(
            ts=rec["ts"], source=rec.get("source", "replay"), external_id=rec.get("external_id", rec.get("id", "x")),
            title=rec.get("title", ""), text=rec.get("text", ""), url=rec.get("url"),
            cluster_key=rec.get("cluster_key"),
        )

    @staticmethod
    def _bar_kwargs(rec):
        return dict(
            ts=rec["ts"], symbol=rec["symbol"], timeframe=rec.get("timeframe", "1m"),
            open=float(rec["open"]), high=float(rec["high"]), low=float(rec["low"]),
            close=float(rec["close"]), volume=float(rec.get("volume", 0)),
        )

    @staticmethod
    def _event_kwargs(rec):
        return dict(
            id=rec["id"], series_id=rec.get("series_id", rec["id"]), name=rec.get("name", rec["id"]),
            release_time=rec["release_time"], tier=rec.get("tier", "t2"),
            forecast=rec.get("forecast"), previous=rec.get("previous"), actual=rec.get("actual"),
            source=rec.get("source", ""),
        )

    @staticmethod
    def _event_actual_kwargs(rec):
        return dict(id=rec["id"], actual=float(rec["actual"]), release_time=rec["release_time"])

    @staticmethod
    def _vol_kwargs(rec):
        return dict(
            ts=rec["ts"], instrument=rec["instrument"], iv_pct=rec.get("iv_pct"),
            realised_pct=rec.get("realised_pct"), stale=bool(rec.get("stale", False)),
        )

    # ------------------------------------------------------------------
    # News pipeline
    # ------------------------------------------------------------------
    async def on_news(self, rec: NewsRecord) -> None:
        text = (rec.title or "") + " " + rec.text
        h = content_hash(text, rec.url)

        # exact duplicate
        if h in self._dup_hash_to_story:
            self._merge_into(self._dup_hash_to_story[h], rec)
            return
        # near duplicate within 24h
        near = is_near_duplicate(text, [(t, ts) for (t, ts) in self.store.recent_texts()], threshold=0.7)
        if near and near in self._dup_hash_to_story:
            self._merge_into(self._dup_hash_to_story[near], rec)
            return

        # relevance filter (cheap, auditable). Drop obvious non-market text.
        if not self._relevant(text):
            return

        # clustering by explicit key or new story
        story = None
        if rec.cluster_key and rec.cluster_key in self._cluster_to_story:
            story = self.store.stories.get(self._cluster_to_story[rec.cluster_key])
        if story is None:
            story = self._new_story(rec, h)

        self.store.remember_text(text, rec.ts)
        self._dup_hash_to_story[h] = story.id
        if rec.cluster_key:
            self._cluster_to_story[rec.cluster_key] = story.id

        # publish raw immediately with pending state
        await self.hub.publish("story.raw", self._story_view(story, scoring="pending"))

        # score
        context = self._context()
        source = self.store.sources.get(rec.source)
        rules_only = source is not None and not source.licence.ai_processing
        result = await self.scorer.score(text, context, force_rules=rules_only)
        if result.unscored or result.output is None:
            story.unscored = True
            story.latest_score = None
            story.status = StoryStatus.REPORTED
        else:
            out = result.output
            story.latest_score = out
            story.category = out.category
            story.summary = out.summary
            story.status = out.status
            story.is_new_information = out.is_new_information
            story.invalidated_if = out.invalidated_if
            story.relevant = out.relevant
        self.store.add_story(story)
        await self.hub.publish("story.scored", self._story_view(story, scoring="done", model=result.model))
        await self.recompute()

    def _new_story(self, rec: NewsRecord, h: str) -> Story:
        self._counter += 1
        sid = f"st-{self._counter:05d}"
        cluster = rec.cluster_key or f"c-{h[:10]}"
        return Story(
            id=sid,
            cluster_id=cluster,
            source_url=rec.url, source_excerpt=(rec.text or "")[:40000],
            headline=rec.title or rec.text[:200],
            first_seen=rec.ts,
            item_count=1,
            source_count=1,
            source_ids=[rec.source],
            status=StoryStatus.REPORTED,
        )

    def _merge_into(self, story_id: str, rec: NewsRecord) -> None:
        story = self.store.stories.get(story_id)
        if not story:
            return
        story.item_count += 1
        if rec.source not in story.source_ids:
            story.source_ids.append(rec.source)
            story.source_count = len(story.source_ids)
        self.store.add_story(story)

    @staticmethod
    def _relevant(text: str) -> bool:
        low = text.lower()
        market_kw = ["fed", "cpi", "inflation", "jobs", "payroll", "gdp", "earnings", "tariff",
                     "rate", "yield", "nasdaq", "s&p", "gold", "ecb", "fomc", "guidance", "war",
                     "geopolit", "chip", "semiconduct", "apple", "nvidia", "microsoft", "recession",
                     "dollar", "treasur", "oil", "china", "powell", "nfp", "ism", "retail"]
        return any(k in low for k in market_kw)

    def _context(self) -> str:
        rr = {i.value: self.store.recent_return(i) for i in INSTRUMENTS}
        rr_s = ", ".join(f"{k}={(v*100 if v else 0):.2f}%" for k, v in rr.items())
        return f"Regime: {self.store.regime.value}. Recent 15m returns: {rr_s}."

    # ------------------------------------------------------------------
    # Bars / prices
    # ------------------------------------------------------------------
    async def _ingest_bar(self, rec: BarRecord) -> None:
        """Normalise one price bar and push it into the store + WS stream."""
        bar = Bar(
            symbol=rec.symbol, ts=rec.ts, timeframe=rec.timeframe,
            open=rec.open, high=rec.high, low=rec.low, close=rec.close, volume=rec.volume,
        )
        inst = self._inst_for(rec.symbol)
        if inst and inst not in self._open:
            # first bar we see for this instrument seeds the session open
            self._open[inst] = rec.close
            self._open_ts[inst] = rec.ts
        self.store.add_bar(bar)
        await self.hub.publish("bar", bar.model_dump(mode="json"))

    async def on_bar(self, rec: BarRecord) -> None:
        await self._ingest_bar(rec)
        await self.recompute()

    async def _ingest_bars(self, bars: list[BarRecord]) -> None:
        """Batch ingest (used by live price feeds); recomputes once at the end."""
        for bar in bars:
            await self._ingest_bar(bar)
        if bars:
            await self.recompute()

    # ------------------------------------------------------------------
    # Events / surprise engine
    # ------------------------------------------------------------------
    async def on_event(self, rec: Any) -> None:
        # Accepts both a replay EventRecord and a live EconomicEvent.
        if isinstance(rec, EconomicEvent):
            event = rec
        else:
            event = EconomicEvent(
                id=rec.id, series_id=rec.series_id, name=rec.name, release_time=rec.release_time,
                tier=EventTier(rec.tier), forecast=rec.forecast, previous=rec.previous,
                actual=rec.actual, source=rec.source,
            )
        self.store.add_event(event)
        await self.hub.publish("event.update", event.model_dump(mode="json"))
        # Live macro feeds deliver the actual with the event; apply surprise now.
        if event.actual is not None:
            await self._apply_actual(event)
        else:
            await self.recompute()

    async def on_event_actual(self, rec: EventActualRecord) -> None:
        event = self.store.events.get(rec.id)
        if event is None:
            return
        event.actual = rec.actual
        event.first_read_at = rec.release_time  # replay timeline, not wall-clock
        await self._apply_actual(event)

    async def _apply_actual(self, event: EconomicEvent) -> None:
        """Compute the surprise z-score for a released event and move the cards."""
        history = list(self._surprise_history.get(event.series_id, []))
        series_cfg = next(
            (s for s in self.config.events.get("series", []) if s["id"] == event.series_id), None
        )
        typical = float(series_cfg.get("typical_surprise", 0.1)) if series_cfg else 0.1
        event = compute_surprise(event, history, default_sigma=typical)
        if event.actual is not None and event.forecast is not None:
            self._surprise_history.setdefault(event.series_id, []).append(event.actual - event.forecast)
        if event.first_read_at is None:
            event.first_read_at = event.release_time
        self.store.add_event(event)
        await self.hub.publish("event.update", event.model_dump(mode="json"))
        if event.surprise_z is not None:
            await self._synthetic_event_story(event)
        elif event.unit and event.period and not self.store.replay:
            await self._release_story(event)
        await self.recompute()

    async def _release_story(self, event):
        # Observed values without a consensus are informational, never directional signals.
        key = f"release-{event.id}-{event.period}-{event.actual}"
        if key in self.store.stories:
            return
        from .discovery import release_metadata
        release = release_metadata(event)
        story = Story(
            id=key, cluster_id=key, release=release,
            headline=f"{event.name} · {event.period} · {event.actual:g}{event.unit}",
            source_ids=["calendar"], source_url=release.get("url"),
            first_seen=event.first_read_at or event.release_time,
            status=StoryStatus.CONFIRMED, category=_SERIES_CATEGORY.get(event.series_id, Category.OTHER),
        )
        self.store.add_story(story)
        await self.hub.publish("story.raw", self._story_view(story, scoring="reference"))

    async def _synthetic_event_story(self, event: EconomicEvent) -> None:
        if event.surprise_z is None:
            return
        series_cfg = next(
            (s for s in self.config.events.get("series", []) if s["id"] == event.series_id), None
        )
        lean = series_cfg.get("instrument_lean", {}) if series_cfg else {}
        category = _SERIES_CATEGORY.get(event.series_id, Category.OTHER)
        z = event.surprise_z
        scale = min(1.0, abs(z) / 2.0)
        impacts: list[Impact] = []
        for inst in INSTRUMENTS:
            base = lean.get(inst.value, 0.0)
            direction = max(-1.0, min(1.0, base * scale))
            mag = (Magnitude.EXTREME if abs(direction) >= 0.85 else Magnitude.HIGH if abs(direction) >= 0.6
                   else Magnitude.MEDIUM if abs(direction) >= 0.35 else Magnitude.LOW)
            conf = max(0.3, min(0.85, 0.5 + 0.2 * scale))
            impacts.append(Impact(
                instrument=inst, direction=round(direction, 2), magnitude=mag,
                confidence=round(conf, 2), horizon=Horizon.SESSION, half_life_minutes=120,
                channel=_CHANNEL_BY_CAT.get(category, Channel.RATES),
                reasoning=f"{event.name} surprise z={z:+.2f}; prior {base:+.2f} for {inst.value}.",
            ))
        out = ScoreOutput(
            relevant=True, category=category,
            summary=f"{event.name} {event.actual} vs forecast {event.forecast} (surprise z={z:+.2f}, low_conf={event.low_confidence}).",
            status=StoryStatus.CONFIRMED, is_new_information=True,
            invalidated_if="A revision to the print would change the read.",
            impacts=impacts,
        )
        self._counter += 1
        story = Story(
            id=f"ev-{self._counter:05d}", cluster_id=f"evt-{event.id}",
            headline=f"{event.name}: {event.actual} (surprise {z:+.2f}σ)",
            first_seen=event.first_read_at or event.release_time, item_count=1, source_count=1,
            source_ids=["calendar"], status=StoryStatus.CONFIRMED, latest_score=out,
            category=category, summary=out.summary, is_new_information=True,
            invalidated_if=out.invalidated_if,
        )
        self.store.add_story(story)
        await self.hub.publish("story.raw", self._story_view(story, scoring="pending"))
        await self.hub.publish("story.scored", self._story_view(story, scoring="done", model="surprise-engine"))

    # ------------------------------------------------------------------
    # Vol / regime
    # ------------------------------------------------------------------
    async def on_vol(self, rec: VolRecord) -> None:
        inst = Instrument(rec.instrument)
        self.store.iv[inst] = {
            "iv": rec.iv_pct, "realised": rec.realised_pct, "stale": rec.stale,
        }
        await self.recompute()

    async def on_regime(self, rec: RegimeRecord) -> None:
        try:
            reg = Regime(rec.regime)
        except ValueError:
            return
        self.store.regime_override = reg
        self.store.set_regime(reg, 1.0)
        await self.recompute()

    # ------------------------------------------------------------------
    # Recompute sentiment + expected moves
    # ------------------------------------------------------------------
    async def recompute(self) -> None:
        now = self.clock.now()
        weights = self.build_weights()
        recent_returns = {i: self.store.recent_return(i) for i in INSTRUMENTS}
        # resolve any pending outcomes whose window has elapsed (M5)
        self._resolve_outcomes(now)
        # regime: use override if set, else classify from a light heuristic
        regime, conf = classify_regime(self._regime_inputs(), self.store.regime_override)
        self.store.set_regime(regime, conf)

        snaps = aggregate(self.store.story_list(), now, weights, recent_returns)
        for inst in INSTRUMENTS:
            for h in HORIZONS:
                snap = snaps.get((inst, h))
                if snap is None:
                    snap = SentimentSnapshot(
                        instrument=inst, horizon=h, score=0.0, conviction=0.0,
                        label=SentimentLabel.NO_NEWS, agreement=0.0,
                        price_check=self._price_check(inst, recent_returns[inst]),
                        ts=now, uncalibrated=True,
                    )
                self.store.set_snapshot(snap)
                await self.hub.publish("sentiment.update", snap.model_dump(mode="json"))

        # record forward-looking decisions so accuracy can be measured honestly (M5)
        self._capture_decisions(now, snaps)

        # expected moves
        for inst in INSTRUMENTS:
            price = self.store.price(inst)
            if price is None:
                continue
            iv = self.store.iv.get(inst, {})
            realised = iv.get("realised")
            if realised is None:
                # Live fallback: derive realized vol from the M3 price bars so the
                # expected-move band is populated even without a VIX/GVZ feed (M4).
                realised = self.store.realized_vol_pct(inst)
            open_px = self._open.get(inst, price)
            elapsed = 0.0
            if inst in self._open_ts:
                elapsed = max(0.0, (now - self._open_ts[inst]).total_seconds() / 60.0)
            vi = VolInputs(
                price=price, implied_vol_pct=iv.get("iv"), realised_vol_pct=realised,
                prior_close=open_px, minutes_elapsed=elapsed, iv_stale=iv.get("stale", False),
            )
            for h in (Horizon.SESSION, Horizon.INTRADAY):
                em = compute_expected_move(inst, vi, h, source_label="implied_vol")
                self.store.set_expected(em)
                await self.hub.publish("expected-move", em.model_dump(mode="json"))

    # ------------------------------------------------------------------
    # Accuracy / outcome tracking (M5) — honest, forward-looking
    # ------------------------------------------------------------------
    def _capture_decisions(self, now: datetime, snaps: dict) -> None:
        """Record a 'decision' per (instrument, horizon) when a real directional
        read exists, throttled to one per DECISION_INTERVAL_MIN.

        Only runs in live mode; replay records outcomes post-hoc via
        finalize_outcomes so the two never double count.
        """
        if self.run_mode != RunMode.LIVE:
            return
        for (inst, h), snap in snaps.items():
            if snap is None or snap.score is None:
                continue
            if abs(snap.score) < 20:  # no meaningful directional read yet
                continue
            key = (inst, h)
            last = self._last_decision_at.get(key)
            if last is not None and (now - last).total_seconds() < self._decision_interval_min * 60:
                continue
            self._last_decision_at[key] = now
            self.store.record_outcome(
                Outcome(
                    ref_type="snapshot",
                    ref_id=f"snap-{inst.value}-{h.value}-{now.isoformat()}",
                    instrument=inst,
                    horizon=h,
                    score=round(snap.score, 1),
                    recorded_at=now,
                )
            )

    def _resolve_outcomes(self, now: datetime) -> None:
        """Fill in realised returns (and hit) for outcomes whose window elapsed.

        Uses the same price_at() look-back as finalize_outcomes so live and replay
        agree. Outcomes with no price at the window are left pending, never faked.
        """
        for o in self.store.outcomes:
            if o.hit is not None:
                continue
            t0 = o.recorded_at
            if (now - t0).total_seconds() < 15 * 60:
                continue
            p0 = self.store.price_at(o.instrument, t0)
            if p0 in (None, 0):
                continue
            p15 = self.store.price_at(o.instrument, t0 + timedelta(minutes=15))
            p1h = self.store.price_at(o.instrument, t0 + timedelta(minutes=60))
            pses = self.store.price_at(o.instrument, t0 + timedelta(hours=8))
            o.ret_15m = (p15 - p0) / p0 if p15 else None
            o.ret_1h = (p1h - p0) / p0 if p1h else None
            o.ret_session = (pses - p0) / p0 if pses else None
            if o.ret_15m is not None and o.score is not None:
                o.hit = (o.score > 0) == (o.ret_15m > 0)

    def _regime_inputs(self):
        from mse_common.math.regime import RegimeInputs
        # lightweight defaults; in live mode these come from bars/events
        return RegimeInputs(vol_level=0.18)

    def _price_check(self, inst, ret):
        from mse_common.enums import PriceCheck
        snap = self.store.snapshots.get((inst, Horizon.SESSION))
        if snap is None or ret is None or abs(snap.score) < 20 or abs(ret) < 1e-9:
            return PriceCheck.NOT_YET
        return PriceCheck.CONFIRMING if (snap.score > 0) == (ret > 0) else PriceCheck.DIVERGING

    # ------------------------------------------------------------------
    def _inst_for(self, symbol: str):
        from services.api.store import symbol_to_instrument
        return symbol_to_instrument(symbol)

    def _story_view(self, story: Story, scoring: str, model: str = "") -> dict:
        return {
            "id": story.id, "headline": story.headline, "first_seen": story.first_seen.isoformat(),
            "source_ids": story.source_ids, "status": story.status.value, "scoring": scoring,
            "model": model, "relevant": story.relevant, "unscored": story.unscored,
            "score": story.latest_score.model_dump(mode="json") if story.latest_score else None,
        }

    # ------------------------------------------------------------------
    # Live mode (free adapters, key-gated)
    # ------------------------------------------------------------------
    def _build_live_adapters(self) -> list[SourceAdapter]:
        from services.ingest import live as live_mod

        adapters: list[SourceAdapter] = []
        for s in self.config.sources.get("sources", []):
            cls = live_mod.LIVE_ADAPTERS.get(s["id"])
            if not cls:
                continue
            meta = SourceMeta(
                id=s["id"], type=SourceType(s.get("type", "news")), weight=float(s.get("weight", 1.0)),
                enabled=bool(s.get("enabled", True)), requires_key=bool(s.get("requires_key", False)),
                approved=bool(s.get("approved", True)),
            )
            key = self.config.key_for(s["id"])
            params = dict(s.get("params", {}))
            if s["id"] == "sec":
                meta.enabled = meta.enabled and bool(self._sec_contact)
                params["contact"] = self._sec_contact
            if key:
                params["api_key"] = key
            adapters.append(cls(meta, params))
        return adapters

    async def run_live(self, max_ticks: int | None = None) -> None:
        adapters = self._build_live_adapters()
        self._live_adapters = adapters
        interval = float(os.environ.get("LIVE_POLL_SECONDS", "30"))
        # A slow news batch must never delay the next price or calendar poll.
        async def worker(ad):
            if not ad.is_active(bool(self.config.key_for(ad.id))):
                self._mark_source(ad)
                return
            ticks = 0
            while max_ticks is None or ticks < max_ticks:
                await self._poll_source(ad)
                ticks += 1
                if max_ticks is None or ticks < max_ticks:
                    delay = max(interval, ad.params.get("poll_seconds", 0))
                    if not ad.health.ok and ad.id in {"bea", "fred", "cftc"}:
                        delay = max(interval, 120)
                    await asyncio.sleep(delay)

        await asyncio.gather(*(worker(ad) for ad in adapters))

    async def _live_tick(self, adapters: list[SourceAdapter]) -> None:
        await asyncio.gather(*(self._poll_source(ad) for ad in adapters))

    async def _poll_source(self, ad: SourceAdapter) -> None:
        if not ad.is_active(bool(self.config.key_for(ad.id))):
            self._mark_source(ad)
            return
        src = self.store.sources.get(ad.id)
        try:
            if ad.kind == AdapterKind.CALENDAR:
                rows = await ad.fetch_events()
            elif ad.kind == AdapterKind.PRICES:
                rows = await ad.poll_bars()
            else:
                rows = await ad.poll()
            if src:
                src.note = f"{len(rows)} record{'s' if len(rows) != 1 else ''} in last response"
                if ad.id == "rss":
                    src.note += " · Federal Reserve"
                if ad.kind == AdapterKind.NEWS and ad.id != "cftc" and not src.licence.ai_processing:
                    src.note += " · rules scoring"
            if not rows and ad.health.ok:
                ad.health = SourceHealth(ok=False, last_error="No usable records")
            self._mark_source(ad)
            if ad.kind == AdapterKind.PRICES:
                await self._ingest_bars(rows)
            elif ad.kind == AdapterKind.CALENDAR:
                for event in rows:
                    await self.on_event(event)
            else:
                for item in rows:
                    await self.on_news_item(item)
        except Exception as exc:
            ad.health = SourceHealth(ok=False, last_error=type(exc).__name__,
                                     consecutive_failures=ad.health.consecutive_failures + 1)
            self._mark_source(ad)

    def _mark_source(self, ad: SourceAdapter) -> None:
        src = self.store.sources.get(ad.id)
        if src is None:
            return
        active = ad.is_active(bool(self.config.key_for(ad.id)))
        if not active:
            # missing key / disabled / ToS-blocked -> disclosed as not feeding
            src.fresh = False
            return
        # sync health + freshness from the adapter's own health report
        src.fresh = ad.health.ok
        # Only publish controlled diagnostics. URLs may contain credentials.
        if ad.health.last_error:
            error = ad.health.last_error
            reason = "Provider request failed"
            if "429" in error:
                reason = "Rate limited (429)"
            elif "Timeout" in error:
                reason = "Request timed out"
            elif "403" in error:
                reason = "Access denied (403)"
            elif "401" in error:
                reason = "Authentication failed (401)"
            elif error == "No usable records":
                reason = error
            src.note = reason + " · retry scheduled"
            src.health = ad.health.model_copy(update={"last_error": reason, "last_ok_at": src.health.last_ok_at})
        else:
            src.health = ad.health

    async def on_news_item(self, item: RawItem) -> None:
        # surface CFTC COT positioning as structured context (never scored as a
        # forecast) so the dashboard can show how specs are stacked (M4b).
        if item.source == "cftc":
            from services.ingest.live import parse_cftc_positioning

            pos = parse_cftc_positioning(item)
            if pos is not None:
                self.store.set_positioning(pos)
            # positioning is context only — never scored or aggregated as news
            return
        # adapt a RawItem into the news path
        rec = NewsRecord(
            ts=item.published_at, source=item.source, external_id=item.external_id,
            title=item.title or "", text=item.text, url=item.url, cluster_key=None,
        )
        await self.on_news(rec)
