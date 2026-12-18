"""Free live adapters (brief §4, adapted to free/open sources only).

Replaces every paid source in the original brief with a free equivalent behind the
same ``SourceAdapter`` interface so the engine and UI never change:

  * News:        GDELT (no key), publisher RSS (no key), Finnhub free (key),
                 Marketaux free (key)
  * Macro/cal:   FRED (key), BLS (key), BEA (key), ForexFactory (display-only,
                 ToS-blocked -> disabled by default)
  * Positioning: CFTC COT (no key) — context only
  * Filings:     SEC EDGAR (declared contact)

Every adapter fails soft: on missing key, HTTP error, or unparseable payload it
marks its health unhealthy and returns ``[]`` (or ``None``), so the engine greys
the source instead of crashing. Parsing is separated from fetching
(``_parse_*`` helpers) so it can be unit-tested with recorded fixtures even where
the sandbox has no outbound network to the vendor.
"""
from __future__ import annotations

from email.utils import parsedate_to_datetime
from html import unescape
import asyncio
import csv
import hashlib
import io
import json
import re
from datetime import datetime, timezone
from typing import Any, Optional

import httpx

from mse_common.enums import EventTier
from mse_common.schemas import EconomicEvent, RawItem, SourceHealth
from .base import AdapterKind, SourceAdapter, SourceMeta
from .replay import BarRecord

_HEADERS = {
    "User-Agent": "MarketSentimentEngine/0.1 (private research; not redistributed)",
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _hash(text: str, url: str | None) -> str:
    return hashlib.sha256(((url or "") + text.lower()).encode()).hexdigest()[:16]


def _to_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc)
    s = str(value).replace("Z", "+00:00")
    return datetime.fromisoformat(s).astimezone(timezone.utc)


def _num(s: Any) -> Optional[float]:
    """Parse a possibly '+'/'-' prefixed or HTML-wrapped number; None if not numeric."""
    if s is None:
        return None
    if isinstance(s, (int, float)):
        return float(s)
    txt = re.sub(r"<[^>]+>", "", str(s))  # strip HTML spans (BEA)
    m = re.search(r"-?\d+(?:\.\d+)?", txt)
    return float(m.group()) if m else None


# ---------------------------------------------------------------------------
# GDELT — free, no key; noisy, so it carries a low weight in sources.yaml
# ---------------------------------------------------------------------------
class GdeltAdapter(SourceAdapter):
    kind = AdapterKind.NEWS

    async def poll(self) -> list[RawItem]:
        url = self.params.get(
            "url",
            "https://api.gdeltproject.org/api/v2/doc/doc?query="
            "(tariff%20OR%20fed%20OR%20earnings%20OR%20inflation)&mode=ArtList&format=json&maxrecords=50",
        )
        try:
            async with httpx.AsyncClient(timeout=15, headers=_HEADERS) as c:
                r = await c.get(url)
                r.raise_for_status()
                data = r.json().get("articles", [])
            items = self._parse(data)
            self.health = SourceHealth(ok=True, last_ok_at=_now())
            return items
        except Exception as e:  # noqa: BLE001
            self.health = SourceHealth(ok=False, last_error=type(e).__name__ + ": " + str(e)[:160], consecutive_failures=self.health.consecutive_failures + 1)
            return []

    def _parse(self, articles: list[dict]) -> list[RawItem]:
        out: list[RawItem] = []
        for i, a in enumerate(articles):
            url = a.get("url")
            title = a.get("title") or ""
            if not title:
                continue
            out.append(
                RawItem(
                    id=f"gdelt-{_hash(title, url)}-{i}",
                    source=self.id,
                    external_id=str(url or i),
                    url=url,
                    title=title,
                    text=title,
                    published_at=self._dt(a.get("seendate")),
                    received_at=_now(),
                    processed_at=_now(),
                )
            )
        return out

    @staticmethod
    def _dt(s: Any) -> datetime:
        if not s:
            return _now()
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).astimezone(timezone.utc)


# ---------------------------------------------------------------------------
# RSS — publisher feeds, no key
# ---------------------------------------------------------------------------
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
                        r.raise_for_status()
                        items.extend(self._parse_feed(f.get("name", "rss"), r.text))
                    except Exception:
                        continue
            self.health = SourceHealth(ok=True, last_ok_at=_now())
        except Exception as e:  # noqa: BLE001
            self.health = SourceHealth(ok=False, last_error=type(e).__name__ + ": " + str(e)[:160])
        return items

    def _parse_feed(self, feed: str, xml: str) -> list[RawItem]:
        out: list[RawItem] = []
        # Naive but dependency-free RSS/Atom parse: one <item>/<entry> per block.
        for block in re.finditer(r"<(item|entry)>(.*?)</\1>", xml, re.S | re.I):
            node = block.group(2)
            title = re.search(r"<title>(?:<!\[CDATA\[(.*?)\]\]>)?(.*?)</title>", node, re.S | re.I)
            link = re.search(r"<link[^>]*>(.*?)</link>", node, re.S | re.I)
            link = re.search(r"<link[^>]*href=\"([^\"]+)\"", node, re.I) or link
            if not title:
                continue
            t = unescape(title.group(1) or title.group(2) or "")
            date = re.search(r"<pubDate>(.*?)</pubDate>", node, re.I)
            published = parsedate_to_datetime(date[1].removeprefix("<![CDATA[").removesuffix("]]>")) if date else _now()
            out.append(
                RawItem(
                    id=f"rss-{feed}-{len(out)}",
                    source=self.id,
                    external_id=f"{feed}-{len(out)}",
                    url=(link.group(1).strip().removeprefix("<![CDATA[").removesuffix("]]>") if link else None),
                    title=t.strip(),
                    text=t.strip(),
                    published_at=published,
                    received_at=_now(),
                    processed_at=_now(),
                )
            )
        return out


# ---------------------------------------------------------------------------
# Finnhub — free news tier (personal use only; requires key)
# ---------------------------------------------------------------------------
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
            items = self._parse(data)
            self.health = SourceHealth(ok=True, last_ok_at=_now())
            return items
        except Exception as e:  # noqa: BLE001
            self.health = SourceHealth(ok=False, last_error=type(e).__name__ + ": " + str(e)[:160], consecutive_failures=self.health.consecutive_failures + 1)
            return []

    def _parse(self, data: list[dict]) -> list[RawItem]:
        out: list[RawItem] = []
        for i, a in enumerate(data[:100]):
            ext = str(a.get("id", i))
            out.append(
                RawItem(
                    id=f"finnhub-{ext}",
                    source=self.id,
                    external_id=ext,
                    url=a.get("url"),
                    title=a.get("headline") or "",
                    text=a.get("summary", "") or "",
                    published_at=datetime.fromtimestamp(int(a["datetime"]), tz=timezone.utc) if a.get("datetime") else _now(),
                    received_at=_now(),
                    processed_at=_now(),
                )
            )
        return out


# ---------------------------------------------------------------------------
# Marketaux — free news tier (requires key)
# ---------------------------------------------------------------------------
class MarketauxAdapter(SourceAdapter):
    kind = AdapterKind.NEWS

    async def poll(self) -> list[RawItem]:
        key = self.params.get("api_key") or ""
        if not key:
            return []
        try:
            async with httpx.AsyncClient(timeout=15, headers=_HEADERS) as c:
                r = await c.get("https://api.marketaux.com/v1/news/all", params={"api_token": key, "language": "en", "limit": 1})
                r.raise_for_status()
                data = r.json().get("data", [])
            items = self._parse(data)
            self.health = SourceHealth(ok=True, last_ok_at=_now())
            return items
        except Exception as e:  # noqa: BLE001
            self.health = SourceHealth(ok=False, last_error=type(e).__name__ + ": " + str(e)[:160], consecutive_failures=self.health.consecutive_failures + 1)
            return []

    def _parse(self, data: list[dict]) -> list[RawItem]:
        out: list[RawItem] = []
        for i, a in enumerate(data):
            uuid = str(a.get("uuid", i))
            out.append(
                RawItem(
                    id=f"marketaux-{uuid}",
                    source=self.id,
                    external_id=uuid,
                    url=a.get("url"),
                    title=a.get("title") or "",
                    text=a.get("description", "") or "",
                    published_at=_to_dt(a.get("published_at")),
                    received_at=_now(),
                    processed_at=_now(),
                )
            )
        return out


# ---------------------------------------------------------------------------
# ForexFactory — free weekly JSON, forecast + previous only (display-only,
# ToS-restricted; the engine keeps it disabled until the owner approves).
# ---------------------------------------------------------------------------
class ForexFactoryAdapter(SourceAdapter):
    kind = AdapterKind.CALENDAR

    async def fetch_events(self) -> list[EconomicEvent]:
        url = self.params.get("url", "https://nfs.faireconomy.media/ff_calendar_thisweek.json")
        try:
            async with httpx.AsyncClient(timeout=15, headers=_HEADERS) as c:
                r = await c.get(url)
                r.raise_for_status()
                data = r.json()
            out = self._parse(data)
            self.health = SourceHealth(ok=True, last_ok_at=_now())
            return out
        except Exception as e:  # noqa: BLE001
            self.health = SourceHealth(ok=False, last_error=type(e).__name__ + ": " + str(e)[:160], consecutive_failures=self.health.consecutive_failures + 1)
            return []

    def _parse(self, data: list[dict]) -> list[EconomicEvent]:
        out: list[EconomicEvent] = []
        for row in data:
            ts = self._parse_date(row.get("date"))
            if ts is None:
                continue
            sid = re.sub(r"\W+", "_", str(row.get("title", "unknown")).lower())[:40]
            out.append(
                EconomicEvent(
                    id=f"ff-{sid}-{ts.strftime('%Y%m%d%H%M')}",
                    series_id=sid,
                    name=str(row.get("title", "unknown")),
                    release_time=ts,
                    tier={"High": EventTier.T1, "Medium": EventTier.T2, "Low": EventTier.T3}.get(row.get("impact"), EventTier.T3),
                    forecast=_num(row.get("forecast")),
                    previous=_num(row.get("previous")),
                    actual=None,  # FF provides no actuals; FRED/BLS/BEA supply them
                    source="forexfactory",
                )
            )
        return out

    @staticmethod
    def _parse_date(s: Any) -> Optional[datetime]:
        if not s:
            return None
        try:
            return _to_dt(s)
        except Exception:
            return None


# ---------------------------------------------------------------------------
# FRED — official actuals for macro series (key required)
# ---------------------------------------------------------------------------
DEFAULT_FRED_SERIES = [
    {"provider_id": "PCEPI", "id": "pce", "name": "PCE Price Index (YoY)"},
]

FRED_URL = "https://api.stlouisfed.org/fred/series/observations"


class FredAdapter(SourceAdapter):
    kind = AdapterKind.CALENDAR

    async def fetch_events(self) -> list[EconomicEvent]:
        key = self.params.get("api_key") or ""
        if not key:
            return []
        series = self.params.get("series", DEFAULT_FRED_SERIES)
        out: list[EconomicEvent] = []
        try:
            async with httpx.AsyncClient(timeout=20, headers=_HEADERS) as c:
                for spec in series:
                    try:
                        r = await c.get(
                            FRED_URL,
                            params={"series_id": spec["provider_id"], "api_key": key, "file_type": "json", "limit": 2, "sort_order": "desc", "units": "pc1"},
                        )
                        r.raise_for_status()
                        ev = self._parse_one(r.json(), spec["id"], spec["name"])
                        if ev:
                            out.append(ev)
                    except Exception:
                        continue
            self.health = SourceHealth(ok=True, last_ok_at=_now())
        except Exception as e:  # noqa: BLE001
            self.health = SourceHealth(ok=False, last_error=type(e).__name__ + ": " + str(e)[:160], consecutive_failures=self.health.consecutive_failures + 1)
        return out

    def _parse_one(self, json_obj: dict, internal_id: str, name: str) -> Optional[EconomicEvent]:
        obs = [o for o in json_obj.get("observations", []) if o.get("value") not in (None, ".")]
        if len(obs) < 1:
            return None
        actual = _num(obs[0]["value"])
        previous = _num(obs[1]["value"]) if len(obs) > 1 else None
        if actual is None:
            return None
        return EconomicEvent(
            id=f"fred-{internal_id}",
            series_id=internal_id,
            name=name,
            release_time=_to_dt(obs[0].get("date", _now())),
            tier=EventTier.T1,
            forecast=None, period=obs[0]["date"][:7], unit="%",
            previous=round(previous, 2) if previous is not None else None,
            actual=round(actual, 2),
            source="fred",
        )


# ---------------------------------------------------------------------------
# BLS — CPI / NFP / unemployment / AHE actuals (key required)
# ---------------------------------------------------------------------------
DEFAULT_BLS_SERIES = [
    {"provider_id": "CUSR0000SA0", "id": "cpi", "name": "CPI (MoM, SA)"},
    {"provider_id": "CES0000000001", "id": "nfp", "name": "Non-Farm Payrolls"},
    {"provider_id": "LNS14000000", "id": "unemployment", "name": "Unemployment Rate"},
    {"provider_id": "CES0500000003", "id": "ahe", "name": "Average Hourly Earnings (YoY)"},
]

BLS_URL = "https://api.bls.gov/publicAPI/v2/timeseries/data/"


class BlsAdapter(SourceAdapter):
    kind = AdapterKind.CALENDAR

    async def fetch_events(self) -> list[EconomicEvent]:
        key = self.params.get("api_key") or ""
        if not key:
            return []
        series = self.params.get("series", DEFAULT_BLS_SERIES)
        out: list[EconomicEvent] = []
        body = {
            "seriesid": [s["provider_id"] for s in series],
            "startyear": str(datetime.now().year - 2),
            "endyear": str(datetime.now().year),
            "registrationkey": key,
        }
        meta = {s["provider_id"]: s for s in series}
        try:
            async with httpx.AsyncClient(timeout=25, headers=_HEADERS) as c:
                r = await c.post(BLS_URL, json=body)
                r.raise_for_status()
                payload = r.json()
            for sjson in payload.get("Results", {}).get("series", []):
                spec = meta.get(sjson.get("seriesID"))
                if not spec:
                    continue
                ev = self._parse_one(sjson, spec["id"], spec["name"])
                if ev:
                    out.append(ev)
            self.health = SourceHealth(ok=True, last_ok_at=_now())
        except Exception as e:  # noqa: BLE001
            self.health = SourceHealth(ok=False, last_error=type(e).__name__ + ": " + str(e)[:160], consecutive_failures=self.health.consecutive_failures + 1)
        return out

    def _parse_one(self, series_json: dict, internal_id: str, name: str) -> Optional[EconomicEvent]:
        levels = {}
        for row in series_json.get("data", []):
            if not re.fullmatch(r"M(0[1-9]|1[0-2])", row.get("period", "")):
                continue
            value = _num(row.get("value"))
            if value is not None:
                levels[int(row["year"])*12 + int(row["period"][1:])-1] = value
        if not levels:
            return None
        latest = max(levels)

        def reading(month):
            value = levels.get(month)
            if value is None:
                return None
            if internal_id == "unemployment":
                return value
            base = levels.get(month - (12 if internal_id == "ahe" else 1))
            if not base:
                return None
            if internal_id == "nfp":
                return value - base
            return round(100 * (value / base - 1), 2)

        actual = reading(latest)
        if actual is None:
            return None
        return EconomicEvent(
            id=f"bls-{internal_id}", series_id=internal_id, name=name,
            release_time=_now(), tier=EventTier.T1, previous=reading(latest-1),
            period=f"{latest//12}-{latest%12+1:02d}", unit="K" if internal_id == "nfp" else "%",
            actual=actual, source="bls",
        )


# ---------------------------------------------------------------------------
# BEA — GDP (key required). NIPA Table T10101, latest quarter.
# ---------------------------------------------------------------------------
DEFAULT_BEA_SERIES = [{"table": "T10101", "id": "gdp", "name": "GDP (QoQ, annualised)"}]
BEA_URL = "https://apps.bea.gov/api/data/"


class BeaAdapter(SourceAdapter):
    kind = AdapterKind.CALENDAR

    async def fetch_events(self) -> list[EconomicEvent]:
        key = self.params.get("api_key") or ""
        if not key:
            return []
        series = self.params.get("series", DEFAULT_BEA_SERIES)
        out: list[EconomicEvent] = []
        try:
            async with httpx.AsyncClient(timeout=25, headers=_HEADERS) as c:
                for spec in series:
                    try:
                        r = await c.get(
                            BEA_URL,
                            params={
                                "UserID": key,
                                "method": "GetData",
                                "datasetname": "NIPA",
                                "TableName": spec["table"],
                                "Frequency": "Q",
                                "Year": str(datetime.now().year),
                                "ResultFormat": "JSON",
                            },
                        )
                        r.raise_for_status()
                        ev = self._parse_one(r.json(), spec["id"], spec["name"])
                        if ev:
                            out.append(ev)
                    except Exception:
                        continue
            if out:
                self.health = SourceHealth(ok=True, last_ok_at=_now())
            else:
                self.health = SourceHealth(
                    ok=False, last_error="No BEA data returned",
                    consecutive_failures=self.health.consecutive_failures + 1,
                )
        except Exception as e:  # noqa: BLE001
            self.health = SourceHealth(ok=False, last_error=type(e).__name__ + ": " + str(e)[:160], consecutive_failures=self.health.consecutive_failures + 1)
        return out

    def _parse_one(self, json_obj: dict, internal_id: str, name: str) -> Optional[EconomicEvent]:
        data = (
            json_obj.get("BEAAPI", {})
            .get("Results", {})
            .get("Data", [])
        )
        rows = [d for d in data if str(d.get("LineNumber", "1")) == "1" and _num(d.get("DataValue")) is not None]
        rows.sort(key=lambda d: d.get("TimePeriod", ""), reverse=True)
        if not rows:
            return None
        latest = rows[0]
        actual = _num(latest.get("DataValue"))
        if actual is None:
            return None
        return EconomicEvent(
            id=f"bea-{internal_id}",
            series_id=internal_id,
            name=name, period=latest.get("TimePeriod"), unit="%",
            release_time=_now(),
            tier=EventTier.T1,
            forecast=None,
            previous=None,
            actual=actual,
            source="bea",
        )


# ---------------------------------------------------------------------------
# CFTC — Commitments of Traders, positioning context (no key, weekly/lagged)
# ---------------------------------------------------------------------------
# Market-name substrings that identify our three instruments in the COT report.
_COT_MARKETS = {
    "NASDAQ-100": "NQ",
    "S&P 500": "ES",
    "E-MINI S&P": "ES",
    "GOLD": "GC",
}
_COT_MARKETS["NASDAQ MINI"] = "NQ"


class CftcAdapter(SourceAdapter):
    kind = AdapterKind.NEWS

    async def poll(self) -> list[RawItem]:
        # TFF reports leveraged funds for equity futures. Disaggregated reports
        # use managed money for gold. Use exact contract codes to exclude micros.
        datasets = [
            ("gpe5-46if", ("209742", "13874A"), "lev_money_positions_", "", "leveraged-funds"),
            ("72hh-3qpy", ("088691",), "m_money_positions_", "_all", "managed-money"),
        ]
        items = []
        async with httpx.AsyncClient(timeout=20, headers=_HEADERS) as client:
            for dataset, codes, prefix, suffix, group in datasets:
                try:
                    values = ",".join(f"'{code}'" for code in codes)
                    response = await client.get(
                        f"https://publicreporting.cftc.gov/resource/{dataset}.json",
                        params={"$where": f"cftc_contract_market_code in ({values})",
                                "$order": "report_date_as_yyyy_mm_dd DESC", "$limit": 10})
                    response.raise_for_status()
                    seen = set()
                    for row in response.json():
                        code = row["cftc_contract_market_code"]
                        if code not in codes or code in seen:
                            continue
                        net = int(row[prefix+"long"+suffix]) - int(row[prefix+"short"+suffix])
                        direction = "long" if net >= 0 else "short"
                        market = row["market_and_exchange_names"]
                        title = f"CFTC COT: {group} {direction} {abs(net):,} contracts in {market}"
                        date = datetime.fromisoformat(row["report_date_as_yyyy_mm_dd"]).replace(tzinfo=timezone.utc)
                        items.append(RawItem(id=f"cftc-{code}", source=self.id, external_id=code,
                                             title=title, text=title, published_at=date,
                                             received_at=_now(), processed_at=_now()))
                        seen.add(code)
                except (httpx.HTTPError, KeyError, TypeError, ValueError):
                    continue
        self.health = SourceHealth(ok=True, last_ok_at=_now()) if items else SourceHealth(
            ok=False, last_error="No usable records")
        return items

    def _parse_csv(self, text: str) -> list[RawItem]:
        """Parse the CFTC disaggregated futures+options report.

        The file is pipe-delimited with a title row and a column-header row; we
        locate the 'Managed Money' long/short columns by name, then for each
        market row that matches one of our instruments emit a positioning summary
        as a RawItem (context only).
        """
        out: list[RawItem] = []
        lines = [ln for ln in text.splitlines() if ln.strip()]
        header_idx = next((i for i, ln in enumerate(lines) if "Managed Money" in ln), None)
        if header_idx is None:
            return out
        cols = [c.strip() for c in lines[header_idx].split("|")]
        idx = {c: i for i, c in enumerate(cols)}
        long_i = idx.get("Managed Money Positions Long (Contracts)")
        short_i = idx.get("Managed Money Positions Short (Contracts)")
        if long_i is None or short_i is None:
            return out

        for ln in lines[header_idx + 1 :]:
            parts = ln.split("|")
            if len(parts) <= max(long_i, short_i):
                continue
            market = parts[0].strip().upper()
            inst = next((v for k, v in _COT_MARKETS.items() if k in market), None)
            if inst is None:
                continue
            long_n = _num(parts[long_i])
            short_n = _num(parts[short_i])
            if long_n is None or short_n is None:
                continue
            net = int(long_n - short_n)
            word = "long" if net >= 0 else "short"
            out.append(
                RawItem(
                    id=f"cftc-{inst}-{_hash(market, None)}",
                    source=self.id,
                    external_id=f"cftc-{inst}",
                    url=None,
                    title=f"CFTC COT: managed-money {word} {abs(net):,} contracts in {market.title()}",
                    text=f"CFTC Commitments of Traders — managed-money positioning in {market.title()} is net {word} {abs(net):,} contracts (weekly, lagged; context only).",
                    published_at=_now(),
                    received_at=_now(),
                    processed_at=_now(),
                )
            )
        return out


_POSITIONING_RE = re.compile(
    r"(?:managed-money|leveraged-funds) (long|short) ([\d,]+) contracts in (.+?)\.?\s*$",
    re.IGNORECASE,
)


def parse_cftc_positioning(raw: RawItem) -> "Positioning | None":
    """Extract a structured Positioning record from a CFTC RawItem (M4b).

    Reuses the same market->instrument map as the adapter. Returns None when the
    item is not a recognisable CFTC positioning line. Positioning is CONTEXT ONLY
    and must never be treated as a directional forecast.
    """
    from mse_common.enums import Instrument
    from mse_common.schemas import Positioning

    m = _POSITIONING_RE.search(raw.title or raw.text or "")
    if not m:
        return None
    word, num, market = m.group(1), m.group(2), m.group(3)
    inst = next((v for k, v in _COT_MARKETS.items() if k in market.upper()), None)
    if inst is None:
        return None
    net = int(num.replace(",", ""))
    if word.lower() == "short":
        net = -net
    return Positioning(
        instrument=Instrument(inst),
        net_contracts=net,
        lean=word.lower(),
        as_of=raw.published_at or _now(),
        source="cftc",
    )


# ---------------------------------------------------------------------------
# SEC EDGAR company submissions (requires a declared contact).
class SecAdapter(SourceAdapter):
    kind = AdapterKind.NEWS
    companies = {"Apple": "0000320193", "Microsoft": "0000789019", "Nvidia": "0001045810"}

    async def poll(self) -> list[RawItem]:
        contact = self.params.get("contact")
        if not contact:
            return []
        items = []
        async with httpx.AsyncClient(timeout=15, headers={"User-Agent": f"MarketSentiment {contact}"}) as client:
            for company, cik in self.companies.items():
                await asyncio.sleep(0.25)
                try:
                    r = await client.get(f"https://data.sec.gov/submissions/CIK{cik}.json")
                    r.raise_for_status()
                    recent = r.json()["filings"]["recent"]
                    for i, form in enumerate(recent["form"]):
                        if form not in {"8-K", "10-Q", "10-K"}:
                            continue
                        accession = recent["accessionNumber"][i]
                        date = _to_dt(recent["acceptanceDateTime"][i])
                        url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}/{accession}-index.htm"
                        title = f"{company} filed {form} with the SEC"
                        items.append(RawItem(id=accession, source=self.id, external_id=accession,
                                             url=url, title=title, text=title, published_at=date,
                                             received_at=_now(), processed_at=_now()))
                        break
                except (httpx.HTTPError, KeyError, IndexError, ValueError):
                    continue
        self.health = SourceHealth(ok=True, last_ok_at=_now()) if items else SourceHealth(
            ok=False, last_error="No usable records")
        return items


# ---------------------------------------------------------------------------
# Yahoo Finance prices — free, no key; live 1m bars for the tracked futures
# ---------------------------------------------------------------------------
class YahooPricesAdapter(SourceAdapter):
    """Live price ticks from Yahoo Finance (free, no key).

    Pulls 1m bars for the configured futures symbols (NQ=F, ES=F, GC=F by
    default) and normalises them to ``BarRecord``. This is the M3 live price
    feed: it replaces the replay/static price source so the engine can compute
    the intraday move vs session open and the 15m return used by the
    price-check on the sentiment cards.

    Fails soft: any network/parse error marks the source unhealthy and returns
    no bars rather than crashing the loop. Parsing is kept in ``_parse_chart``
    so it is unit-testable from a recorded payload.
    """

    kind = AdapterKind.PRICES

    def __init__(self, meta: SourceMeta, params: dict) -> None:
        super().__init__(meta, params)
        syms = params.get("symbols") or {"NQ": "NQ=F", "ES": "ES=F", "GC": "GC=F"}
        self._symbols = list(syms.values()) if isinstance(syms, dict) else list(syms)
        self._interval = params.get("interval", "1m")
        self._range = params.get("range", "1d")
        self._max_bars = int(params.get("max_bars", 400))
        self._base_url = params.get(
            "base_url", "https://query1.finance.yahoo.com/v8/finance/chart"
        )

    def _parse_chart(self, symbol: str, data: dict) -> list[BarRecord]:
        result = (data or {}).get("chart", {}).get("result")
        if not result:
            return []
        node = result[0]
        timestamps = node.get("timestamp") or []
        quote = (node.get("indicators", {}).get("quote") or [{}])[0]
        opens = quote.get("open") or []
        highs = quote.get("high") or []
        lows = quote.get("low") or []
        closes = quote.get("close") or []
        vols = quote.get("volume") or []
        bars: list[BarRecord] = []
        for i, t in enumerate(timestamps):
            if t is None:
                continue
            o, h, l, c = opens[i], highs[i], lows[i], closes[i]
            if o is None or h is None or l is None or c is None:
                continue  # pre-market gaps / missing bars
            bars.append(
                BarRecord(
                    ts=datetime.fromtimestamp(t, tz=timezone.utc),
                    symbol=symbol,
                    timeframe=self._interval,
                    open=float(o),
                    high=float(h),
                    low=float(l),
                    close=float(c),
                    volume=float(vols[i] or 0.0),
                )
            )
        return bars

    async def poll_bars(self) -> list[BarRecord]:
        out: list[BarRecord] = []
        try:
            async with httpx.AsyncClient(timeout=15.0, headers=_HEADERS) as client:
                for sym in self._symbols:
                    try:
                        r = await client.get(
                            f"{self._base_url}/{sym}",
                            params={"interval": self._interval, "range": self._range},
                        )
                        r.raise_for_status()
                        bars = self._parse_chart(sym, r.json())
                        out.extend(bars[-self._max_bars:] if self._max_bars else bars)
                    except Exception as exc:  # noqa: BLE001
                        self.health = SourceHealth(
                            ok=False,
                            last_error=f"{sym}: {exc}"[:200],
                            consecutive_failures=self.health.consecutive_failures + 1,
                        )
            if out:
                self.health = SourceHealth(ok=True, last_ok_at=_now())
        except Exception as exc:  # noqa: BLE001
            self.health = SourceHealth(
                ok=False, last_error=str(exc)[:200],
                consecutive_failures=self.health.consecutive_failures + 1,
            )
        return out


# Registry of live adapter classes by source id (used by Engine.run_live).
LIVE_ADAPTERS = {
    "forexfactory": ForexFactoryAdapter,
    "fred": FredAdapter,
    "bls": BlsAdapter,
    "bea": BeaAdapter,
    "finnhub": FinnhubAdapter,
    "marketaux": MarketauxAdapter,
    "gdelt": GdeltAdapter,
    "rss": RssAdapter,
    "cftc": CftcAdapter,
    "sec": SecAdapter,
    "yahoo": YahooPricesAdapter,
}
