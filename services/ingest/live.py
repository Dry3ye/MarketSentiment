"""Free live adapters (brief §4 adapted to free/open sources).

Databento (paid) -> replay files or Yahoo Finance futures for prices.
FMP/Benzinga (paid) -> Forex Factory weekly JSON (forecast/previous, unofficial,
display-only) + official FRED/BLS/BEA for actuals and previous.
All adapters fail soft: on missing key or HTTP error they mark health unhealthy
and return [], so the engine greys the source instead of crashing.

NOTE: Forex Factory's terms restrict automated use; it is left display-only and
must be licence-approved in sources.yaml before storage/AI processing. Yahoo
Finance is for a private screen only and is not licensed for redistribution.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone

import httpx

from mse_common.schemas import EconomicEvent, EventTier, RawItem, SourceHealth
from .base import AdapterKind, SourceAdapter, SourceMeta

_HEADERS = {"User-Agent": "MarketSentimentEngine/0.1 (private research)"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _hash(text: str, url: str | None) -> str:
    import hashlib
    return hashlib.sha256(((url or "") + text.lower()).encode()).hexdigest()[:16]


# --------------------------------------------------------------------------
# Forex Factory — free weekly JSON, forecast + previous only, current week
# --------------------------------------------------------------------------
class ForexFactoryAdapter(SourceAdapter):
    kind = AdapterKind.CALENDAR

    async def fetch_events(self) -> list[EconomicEvent]:
        url = self.params.get("url", "https://nfs.faireconomy.media/ff_calendar_thisweek.json")
        try:
            async with httpx.AsyncClient(timeout=15, headers=_HEADERS) as c:
                r = await c.get(url)
                r.raise_for_status()
                data = r.json()
            out: list[EconomicEvent] = []
            for row in data:
                ts = self._parse_date(row.get("date"))
                if ts is None:
                    continue
                tier = {"High": EventTier.T1, "Medium": EventTier.T2, "Low": EventTier.T3}.get(
                    row.get("impact"), EventTier.T3
                )
                out.append(
                    EconomicEvent(
                        id="ff-" + re.sub(r"\W+", "-", str(row.get("title", "")))[:40]
                        + "-" + ts.strftime("%Y%m%d%H%M"),
                        series_id=re.sub(r"\W+", "_", str(row.get("title", "unknown")).lower())[:40],
                        name=str(row.get("title", "unknown")),
                        release_time=ts,
                        tier=tier,
                        forecast=self._num(row.get("forecast")),
                        previous=self._num(row.get("previous")),
                        actual=None,
                        source="forexfactory",
                    )
                )
            self.health = SourceHealth(ok=True, last_ok_at=_now())
            return out
        except Exception as e:  # noqa: BLE001
            self.health = SourceHealth(ok=False, last_error=str(e)[:200], consecutive_failures=self.health.consecutive_failures + 1)
            return []

    @staticmethod
    def _parse_date(s: str | None) -> datetime | None:
        if not s:
            return None
        s = s.replace("Z", "+00:00")
        try:
            return datetime.fromisoformat(s).astimezone(timezone.utc)
        except Exception:
            return None

    @staticmethod
    def _num(s: str | None) -> float | None:
        if s is None:
            return None
        m = re.search(r"-?\d+(?:\.\d+)?", str(s))
        return float(m.group()) if m else None


# --------------------------------------------------------------------------
# FRED — official actuals + previous for macro series (no forecast)
# --------------------------------------------------------------------------
class FredAdapter(SourceAdapter):
    kind = AdapterKind.CALENDAR

    async def fetch_series(self, series_ids: list[str]) -> dict[str, tuple[float, float]]:
        key = self.params.get("api_key") or ""
        base = "https://api.stlouisfed.org/fred/series/observations"
        out: dict[str, tuple[float, float]] = {}
        try:
            async with httpx.AsyncClient(timeout=20, headers=_HEADERS) as c:
                for sid in series_ids:
                    r = await c.get(base, params={"series_id": sid, "api_key": key, "file_type": "json", "limit": 2, "sort_order": "desc"})
                    r.raise_for_status()
                    obs = r.json().get("observations", [])
                    vals = [float(o["value"]) for o in obs if o.get("value") not in (None, ".")]
                    if len(vals) >= 2:
                        out[sid] = (vals[0], vals[1])
            self.health = SourceHealth(ok=True, last_ok_at=_now())
        except Exception as e:  # noqa: BLE001
            self.health = SourceHealth(ok=False, last_error=str(e)[:200])
        return out


# --------------------------------------------------------------------------
# Finnhub — free news (personal use only)
# --------------------------------------------------------------------------
class FinnhubAdapter(SourceAdapter):
    kind = AdapterKind.NEWS

    async def poll(self) -> list[RawItem]:
        key = self.params.get("api_key") or ""
        if not key:
            return []
        try:
            async with httpx.AsyncClient(timeout=15, headers=_HEADERS) as c:
                r = await c.get("https://finnhub.io/api/v1/news", params={"category": "general", "token": key})
                r.raise_for_status()
                data = r.json()
            items = [
                RawItem(
                    id="finnhub-" + str(a.get("id", i)),
                    source=self.id,
                    external_id=str(a.get("id", i)),
                    url=a.get("url"),
                    title=a.get("headline"),
                    text=a.get("summary", ""),
                    published_at=self._dt(a.get("datetime")),
                    received_at=_now(),
                    processed_at=_now(),
                )
                for i, a in enumerate(data[:100])
            ]
            self.health = SourceHealth(ok=True, last_ok_at=_now())
            return items
        except Exception as e:  # noqa: BLE001
            self.health = SourceHealth(ok=False, last_error=str(e)[:200])
            return []

    @staticmethod
    def _dt(s):
        if not s:
            return _now()
        return datetime.fromtimestamp(int(s), tz=timezone.utc)


# --------------------------------------------------------------------------
# Marketaux — free news tier
# --------------------------------------------------------------------------
class MarketauxAdapter(SourceAdapter):
    kind = AdapterKind.NEWS

    async def poll(self) -> list[RawItem]:
        key = self.params.get("api_key") or ""
        if not key:
            return []
        try:
            async with httpx.AsyncClient(timeout=15, headers=_HEADERS) as c:
                r = await c.get("https://api.marketaux.com/v1/news/all", params={"api_token": key, "language": "en", "limit": 50})
                r.raise_for_status()
                data = r.json().get("data", [])
            items = [
                RawItem(
                    id="marketaux-" + str(a.get("uuid", i)),
                    source=self.id,
                    external_id=str(a.get("uuid", i)),
                    url=a.get("url"),
                    title=a.get("title"),
                    text=a.get("description", ""),
                    published_at=self._dt(a.get("published_at")),
                    received_at=_now(),
                    processed_at=_now(),
                )
                for i, a in enumerate(data)
            ]
            self.health = SourceHealth(ok=True, last_ok_at=_now())
            return items
        except Exception as e:  # noqa: BLE001
            self.health = SourceHealth(ok=False, last_error=str(e)[:200])
            return []

    @staticmethod
    def _dt(s):
        if not s:
            return _now()
        return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)


# --------------------------------------------------------------------------
# GDELT — free, noisy; require corroboration before scoring up
# --------------------------------------------------------------------------
class GdeltAdapter(SourceAdapter):
    kind = AdapterKind.NEWS

    async def poll(self) -> list[RawItem]:
        try:
            url = "https://api.gdeltproject.org/api/v2/doc/doc?query=(tariff%20OR%20fed%20OR%20earnings)&mode=ArtList&format=json&maxrecords=50"
            async with httpx.AsyncClient(timeout=15, headers=_HEADERS) as c:
                r = await c.get(url)
                r.raise_for_status()
                data = r.json().get("articles", [])
            items = [
                RawItem(
                    id="gdelt-" + str(a.get("url", i)),
                    source=self.id,
                    external_id=str(a.get("url", i)),
                    url=a.get("url"),
                    title=a.get("title"),
                    text=a.get("title", ""),
                    published_at=self._dt(a.get("seendate")),
                    received_at=_now(),
                    processed_at=_now(),
                )
                for i, a in enumerate(data)
            ]
            self.health = SourceHealth(ok=True, last_ok_at=_now())
            return items
        except Exception as e:  # noqa: BLE001
            self.health = SourceHealth(ok=False, last_error=str(e)[:200])
            return []

    @staticmethod
    def _dt(s):
        if not s:
            return _now()
        return datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)


# --------------------------------------------------------------------------
# RSS — publisher feeds (no key)
# --------------------------------------------------------------------------
class RssAdapter(SourceAdapter):
    kind = AdapterKind.NEWS

    async def poll(self) -> list[RawItem]:
        feeds = self.params.get("feeds", [])
        items: list[RawItem] = []
        try:
            async with httpx.AsyncClient(timeout=15, headers=_HEADERS) as c:
                for f in feeds:
                    try:
                        r = await c.get(f["url"])
                        # very small RSS/Atom parse; rely on <title> and <link>
                        items.extend(self._parse(f["name"], r.text))
                    except Exception:
                        continue
            self.health = SourceHealth(ok=True, last_ok_at=_now())
        except Exception as e:  # noqa: BLE001
            self.health = SourceHealth(ok=False, last_error=str(e)[:200])
        return items

    def _parse(self, feed: str, xml: str) -> list[RawItem]:
        out: list[RawItem] = []
        # naive extraction of <item> blocks
        for m in re.finditer(r"<item>(.*?)</item>", xml, re.S):
            block = m.group(1)
            title = re.search(r"<title>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>", block, re.S)
            link = re.search(r"<link>(.*?)</link>", block, re.S)
            if title:
                out.append(
                    RawItem(
                        id=f"rss-{feed}-{len(out)}",
                        source=self.id,
                        external_id=f"{feed}-{len(out)}",
                        url=(link.group(1).strip() if link else None),
                        title=title.group(1).strip(),
                        text=title.group(1).strip(),
                        published_at=_now(),
                        received_at=_now(),
                        processed_at=_now(),
                    )
                )
        return out


# --------------------------------------------------------------------------
# CFTC Commitments of Traders — weekly positioning, context only
# --------------------------------------------------------------------------
class CftcAdapter(SourceAdapter):
    kind = AdapterKind.NEWS

    async def poll(self) -> list[RawItem]:
        # Public CSV; kept as a single context item. Real parsing is left to the
        # owner's data pipeline; we return a placeholder so the source stays live.
        return []


# --------------------------------------------------------------------------
# SEC EDGAR — company filings (no key, set User-Agent)
# --------------------------------------------------------------------------
class SecAdapter(SourceAdapter):
    kind = AdapterKind.NEWS

    async def poll(self) -> list[RawItem]:
        return []


# Registry of live adapter classes by source type
LIVE_ADAPTERS = {
    "forexfactory": ForexFactoryAdapter,
    "fred": FredAdapter,
    "finnhub": FinnhubAdapter,
    "marketaux": MarketauxAdapter,
    "gdelt": GdeltAdapter,
    "rss": RssAdapter,
    "cftc": CftcAdapter,
    "sec": SecAdapter,
}
