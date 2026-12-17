"""FastAPI entrypoint. Wires config -> store -> scorer -> engine -> WebSocket hub.

Run with:  uvicorn services.api.main:app --reload --port 8000
(or `make dev`). One command starts the whole system in replay mode with no keys.
"""
from __future__ import annotations

import asyncio
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

# make the repo root and the shared package importable regardless of CWD
ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT, ROOT / "packages" / "contracts" / "python"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from mse_common.enums import Instrument, RunMode
from mse_common.schemas import HealthReport
from services.api.config import Config
from services.api.engine import Engine
from services.api.api import create_api
from services.api.store import Store
from services.api.ws import WSHub
from services.analysis.score import Scorer
from mse_common.llm import OpenRouterScorer

REPLAY_DEFAULT = ROOT / "data" / "replay" / "session_1.jsonl"


def build_engine() -> Engine:
    config = Config.load()
    run_mode = RunMode(os.environ.get("RUN_MODE", "replay").lower())
    store = Store(run_mode=run_mode, config_version="cfg-1")
    hub = WSHub()

    api_key = os.environ.get("OPENROUTER_API_KEY") or None
    model = os.environ.get("OPENROUTER_MODEL", "meta-llama/llama-3.3-8b-instruct:free")
    llm = OpenRouterScorer(api_key=api_key, model=model)
    use_llm = (os.environ.get("USE_LLM", "true").lower() != "false") and llm.available
    scorer = Scorer(llm=llm, daily_cap_usd=float(os.environ.get("DAILY_CAP", "5.0")), use_llm=use_llm)

    replay_path = os.environ.get("REPLAY_PATH") or str(REPLAY_DEFAULT)
    speed = float(os.environ.get("REPLAY_SPEED", "120"))
    return Engine(config, store, scorer, hub, run_mode=run_mode, replay_path=replay_path, replay_speed=speed)


def _snapshot(engine: Engine) -> dict:
    store = engine.store
    return {
        "replay": store.replay,
        "regime": store.regime.value,
        "sources": [s.model_dump(mode="json") for s in store.sources.values()],
        "stories": [s.model_dump(mode="json") for s in store.story_list(limit=100)],
        "events": [e.model_dump(mode="json") for e in store.event_list()],
        "snapshots": [s.model_dump(mode="json") for s in store.snapshot_list()],
        "expected": [e.model_dump(mode="json") for e in store.expected_list()],
    }


# Build the engine once and attach it to the app.
engine = build_engine()


@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(_run(engine))
    yield
    task.cancel()


async def _run(engine: Engine) -> None:
    try:
        await engine.start()
    except asyncio.CancelledError:
        return
    except Exception as e:  # noqa: BLE001
        print(f"[engine] error: {e}")


app = FastAPI(title="Market Sentiment Engine", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # localhost private screen; tighten before any remote access
    allow_methods=["*"],
    allow_headers=["*"],
)
app.state.engine = engine


@app.get("/")
def root():
    return {"service": "Market Sentiment Engine", "docs": "/docs", "ws": "/ws"}


@app.get("/api/v1/health")
def health():
    return HealthReport(
        run_mode=engine.run_mode.value,
        replay=engine.store.replay,
        sources=list(engine.store.sources.values()),
        price_fresh=all(engine.store.price(i) is not None for i in (Instrument.NQ, Instrument.ES, Instrument.GC)),
        news_fresh=bool(engine.store.last_update.get("news")),
    ).model_dump(mode="json")


app.include_router(create_api(engine))


@app.websocket("/ws")
async def ws_endpoint(websocket: WebSocket):
    hub = engine.hub
    await hub.connect(websocket)
    await hub.send_snapshot(websocket, _snapshot(engine))
    try:
        while True:
            await websocket.receive_text()  # keep-alive; client messages ignored for now
    except WebSocketDisconnect:
        await hub.disconnect(websocket)
