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

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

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

# CORS: locked to the local private screen by default. Override ALLOWED_ORIGINS
# (comma-separated) only behind a reverse proxy on a trusted network, and add
# auth + HTTPS before any public exposure (see README "Security").
ALLOWED_ORIGINS = [
    o.strip()
    for o in os.environ.get(
        "ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    ).split(",")
    if o.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
    allow_credentials=True,
)

# Optional API auth. Off by default for the local private screen; set API_TOKEN to
# require `Authorization: Bearer <token>` on every /api/* call except /health.
API_TOKEN = os.environ.get("API_TOKEN") or None


@app.middleware("http")
async def security_middleware(request: Request, call_next):
    if (
        API_TOKEN
        and request.url.path.startswith("/api")
        and request.url.path != "/api/v1/health"
    ):
        auth = request.headers.get("Authorization", "")
        if auth != f"Bearer {API_TOKEN}":
            return JSONResponse(status_code=401, content={"detail": "unauthorized"})
    resp = await call_next(request)
    # baseline hardening headers
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "no-referrer")
    return resp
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
