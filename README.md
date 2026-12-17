# Market Sentiment Engine

A web market‑sentiment engine for one trader (NQ / ES / GC). It ingests news and
economic calendars, scores sentiment, derives an expected move, tracks live
prices, fires alerts, keeps history, and reports honest accuracy — across
milestones M0–M6.

This is **decision support only**: the engine outputs **Bullish / Bearish /
Neutral / Mixed** with a **confidence** level. It never prints buy/sell
instructions.

## Two run modes (both mandatory)

| Mode | Keys needed | Clock | Banner |
|------|-------------|-------|--------|
| **replay** (default) | **none** — runs keyless | controllable (REPLAY_SPEED) | big **REPLAY MODE** banner |
| **live** | only the free keys you fill in `.env` | real time | none |

Replay reads a recorded session from `data/replay/session_1.jsonl` and replays
it on a fast clock, so you can watch a full CPI‑day scenario unfold in ~90
seconds. Every data source is behind an adapter; free/open‑source alternatives
are used for each paid source in the brief.

## Free / open‑source stack (no paid keys)

- **LLM scoring** — OpenRouter free‑tier accounts (`*:free` models). With no key,
  a built‑in **rules scorer** ships so the demo runs with zero keys.
- **Prices** — replay JSONL instead of a paid tick feed.
- **Macro** — FRED / BLS / BEA free keys (optional; replay covers M0).
- **News** — Finnhub free tier + GDELT + RSS (no key).
- **Positioning** — CFTC COT (free, no key).
- **ForexFactory** — imported **display‑only** and ToS‑blocked for storage/AI
  processing until the owner approves; disabled by default.
- The UI **discloses any missing / stale / mocked feed** (see the status chips).

## Quick start (replay, one command)

```bash
# backend (FastAPI) — no keys required
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
PYTHONPATH=packages/contracts/python uvicorn services.api.main:app --port 8000
#   or: RUN_MODE=replay REPLAY_SPEED=120 uvicorn services.api.main:app

# frontend (React + Vite)
cd apps/web && npm install && npm run dev   # http://localhost:5173
```

Open the dashboard — you'll see the **REPLAY MODE** banner and a live headline
stream driving the NQ / ES / GC sentiment cards.

### Docker (one command, for the user's machine)

```bash
cp .env.example .env     # all keys blank => replay mode
docker compose up --build
# dashboard: http://localhost:8080   api docs: http://localhost:8000/docs
```

> The sandbox has no Docker, so the backend was verified by running `uvicorn`
> directly and the frontend by `vite build` + dev server. `docker-compose.yml`
> and `Dockerfile`s are provided for local use.

## Architecture

```
packages/contracts/python/mse_common/   shared enums, schemas, math
  math/  aggregation, expected_move, surprise, regime, dedupe, cluster, rules
services/
  ingest/   adapters: replay (+ live stubs for free sources)
  analysis/ score.py  rules + LLM scorer (OpenRouter)
  api/      store, engine, ws hub, REST (api.py), FastAPI app (main.py), accuracy
config/     drivers / weights / events / sources YAML
data/replay/ generate_session.py + session_1.jsonl
apps/web/   React dashboard (replay banner, live stream, instrument cards)
tests/      pytest for all scoring & math code
```

The engine shares one store for replay and live; both publish the same
WebSocket contract (`{channel, seq, data}`): `snapshot`, `story.raw`,
`story.scored`, `bar`, `event.update`, `sentiment.update`, `expected-move`.

## API (REST + WebSocket)

- `GET /api/v1/health` — mode, replay flag, active sources, freshness
- `GET /api/v1/sentiment/{NQ|ES|GC}` — price, regime, expected move, per‑horizon snapshots
- `GET /api/v1/stories` — recent headlines with sentiment
- `GET /api/v1/events` — economic calendar with surprise (z) once actuals print
- `GET /api/v1/accuracy` — honest hit‑rate / bucket stats (no invented wins)
- `WS  /ws` — live pushes (snapshot on connect, then deltas)

## Testing

```bash
PYTHONPATH=packages/contracts/python python -m pytest   # scoring & math
cd apps/web && npm run build                            # frontend typecheck+build
```

## Security

- Secrets live in `.env` only (never committed; never shipped to the browser).
- Bind localhost by default; before any remote access add auth + HTTPS and
  tighten CORS (currently `allow_origins=["*"]` for the local private screen).
- A tested market calendar drives session/holiday/DST logic — no hard‑coded
  time offsets.

## Status

- **M0 — engine skeleton + replay demo**: done. Runs keyless; streams a CPI‑day
  replay behind the REPLAY banner; unit tests green.
- M1–M6: build next, each demonstrated before the following one.
