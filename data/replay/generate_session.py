"""Generate a deterministic replay session (a CPI-day) for offline development.

Run:  python data/replay/generate_session.py
Produces data/replay/session_1.jsonl consumed by the engine in replay mode.

Includes: 3h of 1m bars for NQ/ES/GC, IV records (VXN/VIX/GVZ), a CPI release
with a hot surprise, a scheduled Fed speaker, and ~40 news items with duplicate /
near-duplicate tariff headlines (to show dedupe + clustering) and a deliberately
divergent gold move (price rises while news leans down -> divergence flag).
"""
from __future__ import annotations

import json
import random
from datetime import datetime, timedelta, timezone

START = datetime(2026, 12, 16, 13, 30, 0, tzinfo=timezone.utc)
N = 180  # minutes
CPI_MIN = 60
CPI_ACTUAL_MIN = 62


def iso(dt: datetime) -> str:
    return dt.isoformat().replace("+00:00", "Z")


def targets(instrument: str):
    if instrument == "NQ":
        def f(m):
            if m < CPI_MIN:
                return 21000.0
            if m < CPI_MIN + 5:
                return 21000.0 - 50 * (m - CPI_MIN)
            if m < CPI_MIN + 35:
                return 20750.0 + 30 * ((m - CPI_MIN - 5) / 30.0)
            return 20780.0
        return f, 21000.0
    if instrument == "ES":
        def f(m):
            if m < CPI_MIN:
                return 5900.0
            if m < CPI_MIN + 5:
                return 5900.0 - 14 * (m - CPI_MIN)
            if m < CPI_MIN + 35:
                return 5830.0 + 8 * ((m - CPI_MIN - 5) / 30.0)
            return 5838.0
        return f, 5900.0
    # GC
    def f(m):
        if m < CPI_MIN:
            return 2650.0
        if m < CPI_MIN + 5:
            return 2650.0 + 4 * (m - CPI_MIN)
        if m < CPI_MIN + 35:
            return 2670.0 + 1 * ((m - CPI_MIN - 5) / 30.0)
        return 2671.0
    return f, 2650.0


def gen():
    rng = random.Random(42)
    records = []

    # regime
    records.append({"type": "regime", "regime": "inflation_focused"})

    # IV at start
    records.append({"type": "vol", "ts": iso(START), "instrument": "NQ", "iv_pct": 18.0, "realised_pct": 17.0, "stale": False})
    records.append({"type": "vol", "ts": iso(START), "instrument": "ES", "iv_pct": 15.0, "realised_pct": 14.0, "stale": False})
    records.append({"type": "vol", "ts": iso(START), "instrument": "GC", "iv_pct": 16.0, "realised_pct": 15.0, "stale": False})

    # events
    records.append({
        "type": "event", "id": "cpi-2026-12", "series_id": "cpi", "name": "CPI (MoM, SA)",
        "release_time": iso(START + timedelta(minutes=CPI_MIN)), "tier": "t1",
        "forecast": 0.3, "previous": 0.2, "actual": None, "source": "bls",
    })
    records.append({
        "type": "event", "id": "fed-speaker-1", "series_id": "fed_speaker", "name": "Fed Speaker (Bullard)",
        "release_time": iso(START + timedelta(minutes=100)), "tier": "t2",
        "forecast": None, "previous": None, "actual": None, "source": "federal_reserve",
    })

    # news: (minute, source, external_id, title, text, cluster_key)
    news = [
        (10, "finnhub", "n1", "NVIDIA beats Q3 earnings, raises data-center guidance",
         "NVIDIA reported third-quarter earnings above estimates and lifted full-year data-center guidance, citing surging AI demand.", None),
        (15, "marketaux", "n2", "Apple supplier warns of soft iPhone demand into holidays",
         "A key Apple supplier cut its outlook, pointing to weaker iPhone demand and cautious holiday inventory.", None),
        (20, "rss", "n3", "US to impose 15% tariff on Chinese semiconductors",
         "The White House said it will impose a 15% tariff on Chinese semiconductor imports, effective next month.", "tariff-1"),
        (22, "finnhub", "n4", "White House announces 15% tariff on Chinese chips, effective next month",
         "The administration announced a 15% tariff on Chinese chips, effective next month, hitting hardware makers.", "tariff-1"),
        (24, "marketaux", "n5", "China vows reciprocal tariffs on US tech exports",
         "Beijing promised reciprocal tariffs on US technology exports in response to new chip duties.", "tariff-1"),
        (26, "rss", "n3dup", "US to impose 15% tariff on Chinese semiconductors",
         "The White House said it will impose a 15% tariff on Chinese semiconductor imports, effective next month.", "tariff-1"),
        (55, "finnhub", "n6", "CPI report due at 8:30 ET; economists expect 0.3% MoM",
         "November CPI is due shortly; the consensus forecast is 0.3% month-over-month, down from 0.2% prior.", None),
        (63, "marketaux", "n7", "CPI prints 0.5% vs 0.3% expected, hottest reading in months",
         "Headline CPI came in at 0.5% against a 0.3% consensus, the hottest print in months and well above the prior 0.2%.", None),
        (70, "rss", "n8", "Middle East tensions escalate after missile strike",
         "Geopolitical tensions escalated after a missile strike, raising risk premiums across markets.", None),
        (75, "finnhub", "n9", "Fed's Powell: rates to stay higher for longer",
         "Chair Powell said the Fed will keep rates higher for longer until inflation is clearly contained.", None),
        (80, "marketaux", "n10", "Gold rallies as haven demand builds",
         "Gold prices rallied as investors sought safe-haven assets amid geopolitical and rate uncertainty.", None),
        (90, "finnhub", "n11", "Mega-cap tech leads broad futures selloff",
         "Mega-cap technology shares led a broad futures selloff as yields climbed following the hot CPI.", None),
        (110, "marketaux", "n12", "Jobless claims come in line with forecasts",
         "Initial jobless claims were in line with expectations, suggesting a still-resilient labour market.", None),
        (130, "rss", "n13", "Dovish Fed commentary lifts futures off lows",
         "Dovish commentary from a Fed official helped futures pare losses as rate-cut hopes revived.", None),
        (150, "finnhub", "n14", "Tariff fears ease as negotiators signal talks",
         "Tariff fears eased after negotiators signaled willingness to talk, lifting risk assets.", None),
        (170, "marketaux", "n15", "End-of-session: NQ pares losses, gold holds gains",
         "Equities pared losses into the close while gold held its haven-driven gains.", None),
    ]
    for m, src, eid, title, text, ck in news:
        records.append({
            "type": "news", "ts": iso(START + timedelta(minutes=m)), "source": src,
            "external_id": eid, "title": title, "text": text, "url": f"https://example.com/{eid}",
            "cluster_key": ck,
        })

    # CPI actual
    records.append({
        "type": "event_actual", "id": "cpi-2026-12", "actual": 0.5,
        "release_time": iso(START + timedelta(minutes=CPI_ACTUAL_MIN)),
    })

    # IV spike at CPI, then ease
    records.append({"type": "vol", "ts": iso(START + timedelta(minutes=CPI_MIN)), "instrument": "NQ", "iv_pct": 24.0, "realised_pct": 22.0, "stale": False})
    records.append({"type": "vol", "ts": iso(START + timedelta(minutes=CPI_MIN)), "instrument": "ES", "iv_pct": 20.0, "realised_pct": 18.0, "stale": False})
    records.append({"type": "vol", "ts": iso(START + timedelta(minutes=CPI_MIN)), "instrument": "GC", "iv_pct": 19.0, "realised_pct": 18.0, "stale": False})
    records.append({"type": "vol", "ts": iso(START + timedelta(minutes=95)), "instrument": "NQ", "iv_pct": 20.0, "realised_pct": 19.0, "stale": False})
    records.append({"type": "vol", "ts": iso(START + timedelta(minutes=95)), "instrument": "ES", "iv_pct": 16.0, "realised_pct": 15.0, "stale": False})
    records.append({"type": "vol", "ts": iso(START + timedelta(minutes=95)), "instrument": "GC", "iv_pct": 17.0, "realised_pct": 16.0, "stale": False})

    # bars (interleaved last so they sort by time with news/events)
    prev_close = {}
    for sym, inst in (("NQ.v.0", "NQ"), ("ES.v.0", "ES"), ("GC.v.0", "GC")):
        fn, base = targets(inst)
        for m in range(N):
            dt = START + timedelta(minutes=m)
            target = fn(m)
            close = target + rng.gauss(0, base * 0.0003)
            open_px = prev_close.get(inst, close)
            high = max(open_px, close) + abs(rng.gauss(0, base * 0.0002))
            low = min(open_px, close) - abs(rng.gauss(0, base * 0.0002))
            vol = int(rng.uniform(800, 2500))
            records.append({
                "type": "bar", "ts": iso(dt), "symbol": sym, "timeframe": "1m",
                "open": round(open_px, 2), "high": round(high, 2), "low": round(low, 2),
                "close": round(close, 2), "volume": vol,
            })
            prev_close[inst] = close

    # write (chrono order handled by engine; sort here by event time for readability)
    records.sort(key=lambda r: (r.get("release_time") or r.get("ts") or ""))
    out = "data/replay/session_1.jsonl"
    with open(out, "w", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r) + "\n")
    print(f"wrote {len(records)} records to {out}")


if __name__ == "__main__":
    gen()
