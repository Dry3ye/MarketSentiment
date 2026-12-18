"""Unit tests for the free live adapters (brief §4, M1).

These exercise the parsing of each provider offline using recorded fixtures in
``tests/fixtures`` — the sandbox has no outbound network to the vendors, so the
fetch methods themselves are not executed here, but the normalisation that turns
a vendor payload into RawItem/EconomicEvent is fully covered.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from mse_common.enums import SourceType
from mse_common.schemas import EconomicEvent, RawItem
from services.ingest.base import SourceMeta
from services.ingest import live as live_mod

FIX = Path(__file__).parent / "fixtures"


def _meta(id: str, kind=SourceType.NEWS, requires_key: bool = False):
    return SourceMeta(id=id, type=kind, weight=1.0, enabled=True, requires_key=requires_key, approved=True)


def _read(name: str) -> str:
    return (FIX / name).read_text()


def _json(name: str):
    import json

    return json.loads(_read(name))


# --------------------------------------------------------------------------
# News adapters
# --------------------------------------------------------------------------
def test_gdelt_parse():
    ad = live_mod.GdeltAdapter(_meta("gdelt"), {})
    items = ad._parse(_json("gdelt.json")["articles"])
    assert len(items) == 2
    assert isinstance(items[0], RawItem)
    assert all(i.source == "gdelt" for i in items)
    assert "rate cuts" in items[0].title.lower()


def test_rss_parse():
    ad = live_mod.RssAdapter(_meta("rss"), {"feeds": [{"name": "Reuters", "url": "x"}]})
    items = ad._parse_feed("Reuters", _read("rss.xml"))
    assert len(items) == 2
    assert items[0].title.startswith("Gold")
    assert items[0].url == "https://www.reuters.com/markets/gold-haven"


def test_finnhub_parse():
    ad = live_mod.FinnhubAdapter(_meta("finnhub"), {})
    items = ad._parse(_json("finnhub.json"))
    assert len(items) == 2
    assert items[0].external_id == "102931"
    assert "Apple" in items[0].title


def test_marketaux_parse():
    ad = live_mod.MarketauxAdapter(_meta("marketaux"), {})
    items = ad._parse(_json("marketaux.json")["data"])
    assert len(items) == 1
    assert items[0].external_id == "a1b2c3"


# --------------------------------------------------------------------------
# Calendar / macro adapters
# --------------------------------------------------------------------------
def test_forexfactory_parse_display_only():
    ad = live_mod.ForexFactoryAdapter(_meta("forexfactory", SourceType.CALENDAR), {})
    events = ad._parse(_json("forexfactory.json"))
    assert len(events) == 2
    assert events[0].series_id == "cpi"
    assert events[0].forecast == 0.3
    assert events[0].previous == 0.4
    assert events[0].actual is None  # FF supplies no actuals


def test_fred_parse_one():
    ad = live_mod.FredAdapter(_meta("fred", SourceType.CALENDAR, requires_key=True), {})
    ev = ad._parse_one(_json("fred.json"), "pce", "PCE Price Index")
    assert isinstance(ev, EconomicEvent)
    assert ev.series_id == "pce"
    assert ev.actual == 3.0
    assert ev.previous == 2.8
    assert ev.forecast is None  # previous is not a consensus estimate


def test_bls_parse_one():
    ad = live_mod.BlsAdapter(_meta("bls", SourceType.CALENDAR, requires_key=True), {})
    series_json = _json("bls.json")["Results"]["series"][0]
    ev = ad._parse_one(series_json, "nfp", "Non-Farm Payrolls")
    assert ev.series_id == "nfp"
    assert ev.actual == 114.0
    assert ev.previous == 206.0


def test_bea_parse_one():
    ad = live_mod.BeaAdapter(_meta("bea", SourceType.CALENDAR, requires_key=True), {})
    ev = ad._parse_one(_json("bea.json"), "gdp", "GDP")
    assert ev.series_id == "gdp"
    assert ev.actual == 2.8  # HTML span stripped


def test_cftc_parse_csv():
    ad = live_mod.CftcAdapter(_meta("cftc"), {})
    items = ad._parse_csv(_read("cftc.csv"))
    assert len(items) == 3
    assert all(isinstance(i, RawItem) for i in items)
    titles = " ".join(i.title for i in items).lower()
    assert "gold" in titles and "nasdaq" in titles and "s&p 500" in titles
    # managed-money net for GOLD = 123450 - 45678 = 77772 (long)
    gold = next(i for i in items if "gold" in i.title.lower())
    assert "77,772" in gold.title


@pytest.mark.parametrize("name", list(live_mod.LIVE_ADAPTERS))
def test_registry_has_class(name):
    assert callable(live_mod.LIVE_ADAPTERS[name])


def test_bea_inactive_key_is_unhealthy(monkeypatch):
    import asyncio
    import httpx

    async def inactive(self, url, **kwargs):
        return httpx.Response(200, request=httpx.Request("GET", url),
                              json={"BEAAPI": {"Results": {"Error": {"APIErrorDescription": "UserID not active"}}}})

    monkeypatch.setattr(httpx.AsyncClient, "get", inactive)
    adapter = live_mod.BeaAdapter(_meta("bea", SourceType.CALENDAR, requires_key=True), {"api_key": "test"})
    assert asyncio.run(adapter.fetch_events()) == []
    assert not adapter.health.ok


def test_sec_declared_contact_and_filings(monkeypatch):
    import asyncio
    import httpx

    async def fixture(self, url, **kwargs):
        assert "test@example.org" in self.headers["User-Agent"]
        recent = {"form": ["4", "8-K"], "accessionNumber": ["a", "b"],
                  "acceptanceDateTime": ["", "2026-11-12T12:30:00Z"]}
        return httpx.Response(200, request=httpx.Request("GET", url),
                              json={"filings": {"recent": recent}})

    monkeypatch.setattr(httpx.AsyncClient, "get", fixture)
    ad = live_mod.SecAdapter(_meta("sec"), {"contact": "test@example.org"})
    rows = asyncio.run(ad.poll())
    assert len(rows) == 3 and all("8-K" in row.title for row in rows)


def test_rss_preserves_published_time():
    ad = live_mod.RssAdapter(_meta("rss"), {})
    assert ad._parse_feed("wire", _read("rss.xml"))[0].published_at.year == 2024
