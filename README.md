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

## Local setup

From the directory containing the Makefile, with Python 3.12, Node 20, Bash 4.3+ and Make installed, run

```bash
make install
test -e .env || install -m 600 .env.example .env
make dev
```

Open http://127.0.0.1:5173 and check http://127.0.0.1:8000/api/v1/health.
Press Ctrl+C to stop both servers. Run `make dev` again to restart the replay.
The API reads .env at startup. Exported shell variables take precedence.

### Docker (one command, for the user's machine)

```bash
test -e .env || install -m 600 .env.example .env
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
- `GET /api/v1/positioning` — CFTC managed‑money net positioning (context only)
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

**CORS hardening (M6):** the default is now locked to the local private screen
(`ALLOWED_ORIGINS` defaults to `http://localhost:5173,http://127.0.0.1:5173`) and
is **never** `allow_origins=["*"]`. Set `API_TOKEN` to require
`Authorization: Bearer <token>` on every `/api/*` call (health stays public).
Baseline headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
`Referrer-Policy: no-referrer`) are added to every response.
- A tested market calendar drives session/holiday/DST logic — no hard‑coded
  time offsets.

## Status

- **M0 — engine skeleton + replay demo**: done. Runs keyless; streams a CPI‑day
  replay behind the REPLAY banner; unit tests green. (Merged to `main`.)
- **M1 — live free-source ingestion adapters**: done. Every paid source from the
  brief is replaced by a free/open adapter behind the same `SourceAdapter`
  interface; the engine's live loop polls them, scores the stream, and aggregates.
  - News: **GDELT** (no key), **publisher RSS** (no key), **Finnhub** free (key),
    **Marketaux** free (key).
  - Macro/calendar: **FRED** (key), **BLS** (key), **BEA** (key) — deliver actuals
    and feed the surprise engine (a released actual computes a z‑score and moves
    the cards, exactly like the replay CPI print).
  - Positioning: **CFTC COT** (no key) — weekly managed‑money net, context only.
  - **ForexFactory** is imported display‑only and ToS‑blocked (`approved: false` in
    `config/sources.yaml`); the engine never stores or scores it.
  - Every adapter fails soft: a missing key, HTTP error, or unparseable payload
    marks the source unhealthy and is skipped — the loop never crashes.
  - The dashboard now **discloses every feed's state** (live / stale / blocked /
    key required) via the feed‑status chips, using `fresh`/`mocked`/`note`
    flags on the `Source` model.
  - Tests: parser unit tests per adapter (offline fixtures in `tests/fixtures/`)
    plus a network‑free live‑loop integration test that ingests fixture news +
    a macro actual, scores them, and updates the sentiment snapshots; 35 tests
    green.

### Live mode

Run `RUN_MODE=live make dev` for one session or set `RUN_MODE=live` in .env.
Yahoo prices, GDELT, RSS and CFTC can run without keys. Add optional keys
to the root .env using the provider links in .env.example. Restart after edits
and check feed status for freshness. Keep secrets out of apps/web.

Optional LLM scoring (M2) — add your own OpenRouter free-tier key to let the
engine score stories with a model instead of the rules fallback:

```bash
OPENROUTER_API_KEY=sk-or-...            # enables LLM scoring
OPENROUTER_MODEL=meta-llama/llama-3.3-8b-instruct:free   # any :free model id
DAILY_CAP=5.0                          # Local estimate only. Set spending limits at OpenRouter.
USE_LLM=true                           # set false to force the rules scorer
```
Keyless sources (GDELT, RSS) work immediately; keyed sources activate once their
key is present and otherwise show as *stale / key required*. ForexFactory shows as
*blocked* until the owner approves its ToS. The dashboard's feed‑status chips
reflect this in real time.

> Sandbox note: this environment has no outbound network to the vendors, so the
> live adapters are verified by parser unit tests against recorded fixtures and by
> a fixture‑driven loop integration test. Against real keys + network they fetch
> live data; without network they degrade to *stale* exactly as designed.

- **M2 — LLM scoring (OpenRouter free tier)**: done. The engine now scores
  each story with an OpenAI-compatible LLM (OpenRouter `:free` models by
  default) when `OPENROUTER_API_KEY` is present, behind the `Scorer` in
  `services/analysis/score.py`. Behaviour matches the brief (§8, §15):
  - The daily spend cap (`DAILY_CAP`, default \$5) is enforced; once reached the
    engine **falls back to the rules scorer** for the rest of the session and
    logs a visible warning.
  - A model call that fails validation is **retried once**, then the story is
    **marked unscored** (never crashes the pipeline) and a warning is logged.
  - With no key (or `USE_LLM=false`) it uses the auditable rules scorer —
    the engine stays fully functional keyless.
  - Honesty preserved: no fabricated win-rate; unscored stories are shown as
    pending/unscored, not silently dropped.
  - Tests: offline provider + `Scorer` unit/integration tests (LLM success,
    rules fallback, cap trigger, retry-once-then-unscored, fenced/Invalid-JSON
    parsing, and an engine-level fail-soft check). 15 M2 tests green; 63 total.

- **M3 — live tick price feed**: done. Prices now come from a **live, key-free
  Yahoo Finance adapter** (`YahooPricesAdapter`, `services/ingest/live.py`) that
  pulls 1m bars for NQ=F / ES=F / GC=F and feeds them through the existing
  `on_bar` path. This replaces the replay-only price source so the engine
  computes the intraday move vs session open and the 15m return used by the
  price-check on the sentiment cards. The live loop's `_live_tick` now handles
  `PRICES` adapters (batched ingest + one recompute), and `Store.add_bar` de-dups
  by timestamp so a re-sent day of history never duplicates bars across polls
  (the in-progress minute bar is refreshed instead). As with every adapter it
  fails soft: a network/parse error marks the feed unhealthy and is skipped.
  - Tests: 7 new offline tests — chart parsing (incl. null-bar skipping and empty
    payloads), HTTP fail-soft, engine-level ingest updating price / session open
    / 15m return / snapshots, no-duplicate-across-polls, and source disclosure.
    **70 tests green** total.

- **M4 — expected‑move from realized vol + CFTC positioning context**: done.
  - Expected move is now computed **without any volatility feed**: when no
    implied‑vol source is available the engine falls back to an **annualized
    realized volatility** derived from the 1m price bars
    (`Store.realized_vol_pct`, `√(periods/yr)` scaling), so every card still shows
    a live expected‑move band in keyless mode.
  - CFTC COT positioning is parsed into a structured `Positioning` record
    (`parse_cftc_positioning`) and surfaced as **context only** — the specs'
    managed‑money net lean (long/short/flat + net contracts), never treated as a
    directional forecast. Exposed via `GET /api/v1/positioning` and a
    "CFTC positioning (context only)" panel on the dashboard.
  - Tests: positioning parser (gold/NQ/ES mapping, sign, non‑COT rejection) +
    store wiring; **88 tests green** total.

- **M5 — positioning + macro surprise + regime integration**: done.
  - CFTC positioning overlay is wired into the live loop (`Engine.on_news_item`
    routes `cftc` items to `set_positioning` and skips the news/scoring path).
  - Macro surprises already move the cards (M1); M5 keeps that path and adds a
    forward‑looking **decision record** per (instrument, horizon) in live mode,
    throttled to one per `DECISION_INTERVAL_MIN` (default 15), so accuracy can be
    measured honestly as signals age.
  - Regime classification hook is in place (`classify_regime`, `Store.regime`
    override) and the dashboard shows the active regime.

- **M6 — accuracy & outcome tracking + honest dashboard + security**: done.
  - Outcomes resolve when their window closes: live via `Engine._resolve_outcomes`
    (realised 15m/1h/session moves from `Store.price_at`), replay via the
    post‑hoc backtest in `finalize_outcomes`. Pending outcomes with no price are
    **left pending, never faked**.
  - `compute_accuracy` reports hit‑rate, avg |move|, and by‑score‑band stats **or
    an explicit "no outcomes yet" note** — it never invents a win‑rate.
  - The dashboard's Accuracy panel now renders live sample size, hit‑rate,
    avg |move| 15m, and a calibration table; the honesty default ("no outcomes
    yet") is shown until data exists.
  - **Security hardening**: CORS is locked to localhost (no `allow_origins=["*"]`),
    an opt‑in `API_TOKEN` gates `/api/*`, and baseline hardening headers are set
    on every response. Verified by new offline security tests.
  - Tests: outcome resolution (closed/pending), accuracy honesty, live decision
    capture, CORS lockdown, and API‑token gating; **88 tests green** total.

- All milestones M0–M6 are complete and merged to `main`.

### Market Wire article reports

Opening a report sends the selected headline, available feed excerpt, readable publisher text and the market snapshot to the configured free OpenRouter model. Background scoring is separate. The source lists in `config/sources.yaml` under `wire_reports` control which feeds supply text and which links the backend visits. Only include material you can share. The reader follows public HTTPS links and caps extracted text at 40,000 characters. An aggregator, paywall or unavailable page can leave only the feed excerpt or headline. Opening a live story also searches Google News and Bluesky using selected event terms and a date window. The model receives matching headlines and public posts as separate evidence. Community commentary is unverified. The X link opens a filtered search without calling a paid API. Replay skips online discovery.

Automatic reports use an in-memory five-minute cache. Coverage and discussion are cached for ten minutes. If OpenRouter is rate limited, the desk retains the sources and shows rule-based context for ES, NQ and gold. Market measurements use the latest stored quote timestamps, which can lag wall time. Changes since publication describe coincident moves, not a causal attribution. Unverified macro surprises are withheld.
