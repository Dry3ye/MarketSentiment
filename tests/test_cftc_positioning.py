"""Offline tests for M4b — CFTC COT positioning parse + store (brief §4, §13).

No network: we feed parse_cftc_positioning() hand-built RawItems and confirm the
structured Positioning is extracted, mapped to the right instrument, and signed
correctly. Positioning is CONTEXT ONLY and must never be a directional forecast.
"""
from __future__ import annotations

from datetime import datetime, timezone

from mse_common.enums import Instrument
from mse_common.schemas import RawItem
from services.ingest import live as live_mod

_NOW = datetime(2026, 1, 2, 13, 30, 0, tzinfo=timezone.utc)


def _item(source: str, title: str) -> RawItem:
    return RawItem(
        id="x",
        source=source,
        external_id="x",
        url="",
        title=title,
        text="",
        published_at=_NOW,
        received_at=_NOW,
        processed_at=_NOW,
    )


def test_parse_gold_long():
    pos = live_mod.parse_cftc_positioning(
        _item("cftc", "Managed-money long 77,772 contracts in GOLD.")
    )
    assert pos is not None
    assert pos.instrument == Instrument.GC
    assert pos.lean == "long"
    assert pos.net_contracts == 77772
    assert pos.source == "cftc"


def test_parse_sp500_short_negative():
    pos = live_mod.parse_cftc_positioning(
        _item("cftc", "Managed-money short 12,345 contracts in S&P 500.")
    )
    assert pos is not None
    assert pos.instrument == Instrument.ES
    assert pos.lean == "short"
    assert pos.net_contracts == -12345


def test_parse_nasdaq_maps_to_nq():
    pos = live_mod.parse_cftc_positioning(
        _item("cftc", "Managed-money long 9,001 contracts in NASDAQ-100.")
    )
    assert pos is not None
    assert pos.instrument == Instrument.NQ
    assert pos.net_contracts == 9001


def test_non_cot_text_returns_none():
    # A normal news line must not be mistaken for positioning.
    assert live_mod.parse_cftc_positioning(
        _item("gdelt", "Fed officials signal patience on rates.")
    ) is None


def test_store_set_positioning_and_list():
    from services.api.store import Store

    store = Store(run_mode="replay", config_version="cfg-1")
    store.set_positioning(
        live_mod.parse_cftc_positioning(
            _item("cftc", "Managed-money long 77,772 contracts in GOLD.")
        )
    )
    store.set_positioning(
        live_mod.parse_cftc_positioning(
            _item("cftc", "Managed-money short 12,345 contracts in S&P 500.")
        )
    )
    out = store.positioning_list()
    assert {p.instrument for p in out} == {Instrument.GC, Instrument.ES}
    assert store.positioning[Instrument.GC].net_contracts == 77772
