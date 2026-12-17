"""REST API (brief §14). All endpoints read from the in-memory store; the engine
writes to it and pushes the same data over the WebSocket. No business logic here.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from mse_common.enums import Horizon, Instrument
from mse_common.schemas import Feedback
from .accuracy import compute_accuracy

HORIZONS = [Horizon.INTRADAY, Horizon.SESSION, Horizon.MULTI_DAY]


def _inst(symbol: str) -> Instrument:
    try:
        return Instrument(symbol.upper())
    except ValueError:
        raise HTTPException(400, f"unknown instrument {symbol}; use NQ, ES or GC")


def create_api(engine) -> APIRouter:
    router = APIRouter(prefix="/api/v1")
    store = engine.store

    @router.get("/sentiment/{symbol}")
    def sentiment(symbol: str):
        inst = _inst(symbol)
        snaps = [store.snapshots.get((inst, h)) for h in HORIZONS]
        exp = [store.expected.get((inst, h)) for h in (Horizon.SESSION, Horizon.INTRADAY)]
        return {
            "instrument": inst.value,
            "replay": store.replay,
            "regime": store.regime.value,
            "regime_override": store.regime_override.value if store.regime_override else None,
            "price": store.price(inst),
            "recent_return_15m": store.recent_return(inst),
            "config_version": store.config_version,
            "snapshots": [s.model_dump(mode="json") for s in snaps if s],
            "expected_moves": [e.model_dump(mode="json") for e in exp if e],
        }

    @router.get("/expected-move/{symbol}")
    def expected_move(symbol: str):
        inst = _inst(symbol)
        moves = [e.model_dump(mode="json") for h in HORIZONS if (e := store.expected.get((inst, h)))]
        return {"instrument": inst.value, "moves": moves}

    @router.get("/stories")
    def stories(limit: int = 200, instrument: Optional[str] = None, category: Optional[str] = None):
        items = store.story_list(limit=limit, instrument=instrument, category=category)
        return {
            "count": len(items),
            "items": [s.model_dump(mode="json") for s in items],
        }

    @router.get("/events")
    def events():
        now = engine.clock.now()
        out = []
        for e in store.event_list():
            countdown = (e.release_time - now).total_seconds()
            out.append({**e.model_dump(mode="json"), "countdown_seconds": round(countdown, 1)})
        return {"count": len(out), "items": out, "now": now.isoformat()}

    @router.get("/accuracy")
    def accuracy():
        return compute_accuracy(store.outcomes)

    @router.get("/positioning")
    def positioning():
        # CFTC managed-money net positioning, surfaced as CONTEXT ONLY (brief §4).
        return [p.model_dump(mode="json") for p in store.positioning_list()]

    @router.get("/health")
    def health():
        from mse_common.schemas import HealthReport
        return HealthReport(
            run_mode=engine.run_mode.value,
            replay=store.replay,
            sources=list(store.sources.values()),
            price_fresh=all(store.price(i) is not None for i in (Instrument.NQ, Instrument.ES, Instrument.GC)),
            news_fresh=bool(store.last_update.get("news")),
        ).model_dump(mode="json")

    @router.post("/feedback")
    def feedback(body: Feedback):
        store.feedback.append(body)
        return {"ok": True, "stored": len(store.feedback)}

    return router
