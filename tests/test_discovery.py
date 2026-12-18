import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

import httpx

from mse_common.enums import RunMode
from mse_common.llm import OpenRouterScorer
from mse_common.schemas import Story
from services.analysis.score import Scorer
from services.api.discovery import discover, release_metadata
from services.api.reports import Reporter
from services.api.store import Store
from services.ingest.live import BlsAdapter


def cpi():
    rows = [{"year": "2026", "period": m, "value": v} for m, v in
            [("M13", "1"), ("M11", "337.196"), ("M10", "337.476"), ("M09", "336.298")]]
    return BlsAdapter(None, {})._parse_one({"data": rows}, "cpi", "CPI (MoM, SA)")


def test_cpi_change_and_release_date():
    event = cpi()
    assert event.actual == -0.08 and event.previous == 0.35
    assert event.forecast is None and event.surprise_z is None
    assert release_metadata(event)["date"] == "2026-12-10"


def test_rate_limit_preserves_evidence_and_cools_down(monkeypatch):
    now = datetime.now(timezone.utc)
    engine = SimpleNamespace(store=Store(run_mode=RunMode.LIVE), config=SimpleNamespace(sources={}),
                             clock=SimpleNamespace(now=lambda: now),
                             scorer=Scorer(OpenRouterScorer("dummy", model="openrouter/free"), use_llm=True))
    story = Story(id="r", cluster_id="r", headline="CPI", source_ids=["calendar"],
                  first_seen=now, release=release_metadata(cpi()))
    attempts = []

    async def context(story):
        return {"posts": [{"text": "Commentary", "date": "2026-12-10", "author": "@test"}]}

    async def limited(self, url, **kwargs):
        import json
        data = json.loads(kwargs["json"]["messages"][1]["content"])
        assert data["official_release"]["actual"] == -0.08
        assert data["posts"][0]["label"] == "[P1]"
        attempts.append(1)
        return httpx.Response(429, request=httpx.Request("POST", url), headers={"Retry-After": "60"})

    monkeypatch.setattr(httpx.AsyncClient, "post", limited)
    monkeypatch.setattr("services.api.reports.discover", context)
    reporter = Reporter(engine)
    for _ in range(2):
        report = asyncio.run(reporter.report(story))
        assert report["context"]["posts"] and "rate limited" in report["error"]
        assert set(report["markets"]) == {"ES", "NQ", "GC"}
    assert len(attempts) == 1


def test_discussion_filtered_by_event_and_date(monkeypatch):
    from services.api import discovery
    when = datetime(2025, 7, 11, tzinfo=timezone.utc)
    story = Story(id="r", cluster_id="r", headline="CPI", first_seen=when,
                  release={"series":"cpi", "period":"2025-06", "date":"2025-07-10"})

    async def posts(client, query, since, end):
        assert since == "2025-07-10T12:30:00Z" and end == "2025-07-11"
        return [dict(text=text, author="@user", url="https://bsky.app/test", date=date)
                for text, date in [("US CPI shows inflation cooling more than expected", "2024-07-10"),
                                   ("The Bank of Canada released Canadian CPI data today", "2025-07-10"),
                                   ("US CPI shows inflation cooling more than expected", "2025-07-10")]]

    async def failure(*args):
        raise httpx.ReadTimeout("retry")

    monkeypatch.setattr(discovery, "news_search", failure)
    monkeypatch.setattr(discovery, "post_search", posts)
    result = asyncio.run(discover(story))
    assert result["news_error"] and len(result["posts"]) == 1
    assert "x.com/search" in result["x_search"]
