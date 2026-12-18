import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest

from mse_common.enums import RunMode
from mse_common.llm import OpenRouterScorer
from mse_common.schemas import Bar, Story
from services.analysis.score import Scorer
from services.api.reports import Reporter, evidence
from services.api.store import Store


def setup_report():
    now = datetime(2026, 12, 18, 9, tzinfo=timezone.utc)
    engine = SimpleNamespace(store=Store(run_mode=RunMode.LIVE),
                             clock=SimpleNamespace(now=lambda: now),
                             scorer=Scorer(OpenRouterScorer("dummy", model="openrouter/free"), use_llm=True))
    story = Story(id="1", cluster_id="a", headline="Oil supply XYZ confidential",
                  source_excerpt="private excerpt", source_url="https://example.org/",
                  source_ids=["finnhub"], first_seen=now-timedelta(minutes=15))
    for minutes, price in [(45, 80), (15, 100), (0, 101)]:
        engine.store.add_bar(Bar(symbol="ES=F", ts=now-timedelta(minutes=minutes),
                                  open=price, high=price, low=price, close=price))
    return engine, story


def test_evidence_uses_correct_base_and_missing_values():
    engine, story = setup_report()
    facts = evidence(engine, story)
    assert facts["markets"]["ES"]["move_15m"] == 1
    assert facts["markets"]["ES"]["since_wire"] == 1
    assert facts["markets"]["NQ"]["move_15m"] is None
    story.first_seen -= timedelta(hours=1)
    assert evidence(engine, story)["markets"]["ES"]["since_wire"] is None
    story.source_ids = ["calendar"]
    assert evidence(engine, story)["unverified"]


def test_report_cache_and_restricted_text(monkeypatch):
    engine, story = setup_report()
    calls = []

    async def post(self, url, headers, json):
        calls.append(json)
        text = json["messages"][1]["content"]
        assert "oil supply" in text
        assert all(word not in text for word in ("XYZ", "example.org", "private excerpt", "confidential"))
        body = '{"overview":"Test overview","ES":"ES scenario","NQ":"NQ scenario","GC":"GC scenario","watch":"Watch yields"}'
        return httpx.Response(200, request=httpx.Request("POST", url),
                              json={"choices": [{"message": {"content": body}}]})

    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    reporter = Reporter(engine)

    async def run():
        return await asyncio.gather(reporter.report(story), reporter.report(story))

    first, second = asyncio.run(run())
    assert first == second and len(calls) == 1
    assert first["analysis"]["GC"] == "GC scenario"


@pytest.mark.parametrize("status", [200, 429])
def test_report_failure_preserves_stats(monkeypatch, status):
    engine, story = setup_report()

    async def post(self, url, **kwargs):
        return httpx.Response(status, request=httpx.Request("POST", url), json={"choices": []})

    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    result = asyncio.run(Reporter(engine).report(story))
    assert result["error"] and "analysis" not in result
    assert result["markets"]["ES"]["price"] == 101


def test_reports_cannot_trigger_paid_route():
    engine, story = setup_report()
    engine.scorer.llm.model = "openrouter/auto"
    assert not Reporter(engine).enabled()


def test_selected_report_includes_article_and_numbers(monkeypatch):
    import json
    from unittest.mock import AsyncMock
    engine, story = setup_report()
    engine.config = SimpleNamespace(sources={"wire_reports": {
        "text_sources": ["finnhub"], "publisher_pages": ["finnhub"]}})
    monkeypatch.setattr("services.api.reports.discover", AsyncMock(return_value={}))
    read = AsyncMock(return_value=("Article body " * 500, ""))
    monkeypatch.setattr("services.api.reports.read_article", read)
    requests = []

    async def post(self, url, **kwargs):
        requests.append(json.loads(kwargs["json"]["messages"][1]["content"]))
        content = {"overview": "News overview", "facts": ["Data from the source"],
                   "implications": "Concrete effects", "gaps": "Unknown forecast",
                   "ES": "Equity market", "NQ": "Nasdaq impact", "GC": "Gold impact",
                   "watch": "Monitor yields"}
        return httpx.Response(200, request=httpx.Request("POST", url),
                              json={"choices": [{"message": {"content": json.dumps(content)}}]})

    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    reporter = Reporter(engine)
    result = asyncio.run(reporter.report(story))
    assert result["coverage"] == "Publisher page"
    assert requests[0]["headline"] == story.headline
    assert requests[0]["feed_text"] == story.source_excerpt
    assert requests[0]["article_text"] == "Article body " * 500
    assert requests[0]["markets"]["ES"]["move_15m"] == 1
    assert requests[0]["markets"]["ES"]["price"] == 101
    pasted = asyncio.run(reporter.report(story, "Additional source text"))
    assert pasted["coverage"] == "Pasted article"
    assert requests[1]["article_text"] == "Additional source text"
    assert asyncio.run(reporter.report(story))["coverage"] == "Publisher page"
    read.assert_awaited_once()


@pytest.mark.parametrize("url", ["https://127.0.0.1", "https://10.0.0.5", "http://example.org",
                                 "https://user:pw@example.org", "https://example.org:8080"])
def test_article_fetch_rejects_non_public_links(url):
    from services.api.articles import read_article
    assert not asyncio.run(read_article(url))[0]


def test_article_redirect_rechecks_host(monkeypatch):
    from services.api.articles import read_article

    def respond(request):
        assert request.url.host == "8.8.8.8"
        return httpx.Response(302, headers={"Location": "https://127.0.0.1/admin"})

    real_client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real_client(transport=httpx.MockTransport(respond)))
    text, message = asyncio.run(read_article("https://8.8.8.8/"))
    assert not text and "address unavailable" in message
