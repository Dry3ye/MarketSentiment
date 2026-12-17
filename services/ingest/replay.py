"""Replay loader (brief §5, two run modes: replay + live).

A replay file is a JSON-lines stream of recorded market activity. It lets the
whole system run with no paid keys and a controllable clock. Each line is one of:

  {"type":"news", "ts":<iso>, "source","external_id","title","text","url","cluster_key"}
  {"type":"bar",  "ts":<iso>, "symbol","timeframe","open","high","low","close","volume"}
  {"type":"event","id","series_id","name","release_time","tier","forecast","previous","actual","source"}
  {"type":"event_actual","id","actual","release_time"}      # release update
  {"type":"vol",  "ts":<iso>, "instrument","iv_pct","realised_pct","stale"}
  {"type":"regime","regime":"inflation_focused|growth_focused|risk_off"}

The engine turns these into store writes and WebSocket messages in timestamp order.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Iterable


def parse_ts(value: str | datetime) -> datetime:
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc)
    s = value.replace("Z", "+00:00")
    return datetime.fromisoformat(s).astimezone(timezone.utc)


@dataclass
class NewsRecord:
    ts: datetime
    source: str
    external_id: str
    title: str
    text: str
    url: str | None
    cluster_key: str | None


@dataclass
class BarRecord:
    ts: datetime
    symbol: str
    timeframe: str
    open: float
    high: float
    low: float
    close: float
    volume: float


@dataclass
class EventRecord:
    id: str
    series_id: str
    name: str
    release_time: datetime
    tier: str
    forecast: float | None
    previous: float | None
    actual: float | None
    source: str


@dataclass
class EventActualRecord:
    id: str
    actual: float
    release_time: datetime


@dataclass
class VolRecord:
    ts: datetime
    instrument: str
    iv_pct: float | None
    realised_pct: float | None
    stale: bool


@dataclass
class RegimeRecord:
    regime: str


def load(path: str) -> list[dict[str, Any]]:
    """Read a replay JSONL file into a list of raw record dicts (ts parsed)."""
    records: list[dict[str, Any]] = []
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            rec = __import__("json").loads(line)
            for k in ("ts", "release_time"):
                if k in rec and rec[k] is not None:
                    rec[k] = parse_ts(rec[k])
            records.append(rec)
    return records


def chrono(records: Iterable[dict[str, Any]]) -> list[tuple[datetime, dict[str, Any]]]:
    """Order records by their event time for deterministic replay."""
    out = []
    for r in records:
        ts = r.get("release_time") or r.get("ts")
        if ts is None:
            continue
        out.append((ts, r))
    out.sort(key=lambda x: x[0])
    return out
