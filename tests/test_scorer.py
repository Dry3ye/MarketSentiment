"""Tests for M2 — LLM (OpenRouter free tier) scoring + fail-soft fallback.

These run fully offline: the network calls are isolated behind ``LLMProvider``,
so we exercise the real ``Scorer`` decision logic (LLM vs rules, daily cap,
retry-once-then-unscored) with a fake provider. ``OpenRouterScorer._parse`` is
tested directly (no HTTP), and the engine-level fail-soft path is verified by
running a live tick with a deliberately failing LLM.
"""
from __future__ import annotations

import asyncio
import httpx

from mse_common import utcnow
from mse_common.enums import SourceType
from mse_common.llm import LLMProvider, OpenRouterScorer, ScoreFailed
from mse_common.schemas import RawItem, ScoreOutput
from services.api.config import Config
from services.api.engine import Engine
from services.api.store import Store
from services.api.ws import WSHub
from services.analysis.score import Scorer
from services.ingest.base import SourceMeta
from services.ingest import live as live_mod
from mse_common.enums import RunMode


def _valid_output() -> ScoreOutput:
    """A well-formed ScoreOutput that passes Pydantic validation."""
    return ScoreOutput.model_validate(
        {
            "relevant": True,
            "category": "fed",
            "summary": "Fed cut odds rise as inflation cools",
            "status": "reported",
            "is_new_information": True,
            "impacts": [
                {"instrument": "NQ", "direction": 0.4, "magnitude": "medium", "confidence": 0.6, "horizon": "session", "channel": "rates"},
                {"instrument": "ES", "direction": 0.3, "magnitude": "medium", "confidence": 0.6, "horizon": "session", "channel": "rates"},
                {"instrument": "GC", "direction": -0.2, "magnitude": "low", "confidence": 0.5, "horizon": "session", "channel": "rates"},
            ],
        }
    )


class _FakeLLM(LLMProvider):
    """Stand-in for an OpenRouter-style provider. No network."""

    def __init__(self, out: ScoreOutput | None = None, fail: bool = False) -> None:
        self._out = out if out is not None else _valid_output()
        self._fail = fail
        self.model = "fake-model"
        self.calls = 0

    @property
    def available(self) -> bool:
        return True

    async def score(self, story_text: str, context: str) -> ScoreOutput:
        self.calls += 1
        if self._fail:
            raise ScoreFailed("provider exploded")
        return self._out


# --------------------------------------------------------------------------- #
# Scorer decision logic
# --------------------------------------------------------------------------- #
def test_llm_success_uses_provider_and_reports_cost():
    llm = _FakeLLM()
    sc = Scorer(llm=llm, use_llm=True, free_model_cost_usd=0.0003)
    res = asyncio.run(sc.score("Fed signals rate cuts"))

    assert res.used_llm is True
    assert res.unscored is False
    assert res.output is not None
    assert res.model == "fake-model"
    assert res.cost_usd == 0.0003
    assert sc._spend == 0.0003
    assert llm.calls == 1


def test_no_llm_falls_back_to_rules():
    sc = Scorer(llm=None, use_llm=True)
    assert sc.available is False
    res = asyncio.run(sc.score("Fed signals rate cuts"))

    assert res.used_llm is False
    assert res.unscored is False
    assert res.output is not None  # rules scored it
    assert res.model == "rules-v1"


def test_use_llm_false_forces_rules_even_with_key():
    llm = _FakeLLM()
    sc = Scorer(llm=llm, use_llm=False)
    res = asyncio.run(sc.score("Fed signals rate cuts"))

    assert res.used_llm is False
    assert llm.calls == 0
    assert res.output is not None


def test_force_rules_overrides_provider():
    llm = _FakeLLM()
    sc = Scorer(llm=llm, use_llm=True)
    res = asyncio.run(sc.score("Fed signals rate cuts", force_rules=True))

    assert res.used_llm is False
    assert llm.calls == 0


def test_provider_failure_marks_unscored_not_crash():
    llm = _FakeLLM(fail=True)
    sc = Scorer(llm=llm, use_llm=True)
    res = asyncio.run(sc.score("ambiguous headline"))

    # retry-once-then-unscored: the call was attempted, then marked unscored
    assert res.unscored is True
    assert res.output is None
    assert res.used_llm is True  # it did try the LLM
    assert llm.calls == 1  # one attempt (parse retry is internal, no re-call)


def test_daily_cap_triggers_rules_fallback():
    # each call "costs" 0.0003; cap at 0.0005 -> 2nd call hits the cap
    llm = _FakeLLM()
    sc = Scorer(llm=llm, use_llm=True, daily_cap_usd=0.0005, free_model_cost_usd=0.0003)

    first = asyncio.run(sc.score("headline one"))
    assert first.used_llm is True
    assert sc.cap_reached is False

    second = asyncio.run(sc.score("headline two"))
    assert sc.cap_reached is True
    assert second.used_llm is False  # fell back to rules
    assert second.output is not None

    # subsequent calls keep using rules
    third = asyncio.run(sc.score("headline three"))
    assert third.used_llm is False


def test_daily_cap_emits_visible_warning(caplog):
    import logging

    llm = _FakeLLM()
    sc = Scorer(llm=llm, use_llm=True, daily_cap_usd=0.0005, free_model_cost_usd=0.0003)
    with caplog.at_level(logging.WARNING, logger="mse.scorer"):
        asyncio.run(sc.score("one"))
        asyncio.run(sc.score("two"))  # this trips the cap
    assert any("cap" in r.message.lower() for r in caplog.records)
    assert sc.cap_reached is True


def test_llm_failure_emits_warning(caplog):
    import logging

    llm = _FakeLLM(fail=True)
    sc = Scorer(llm=llm, use_llm=True)
    with caplog.at_level(logging.WARNING, logger="mse.scorer"):
        res = asyncio.run(sc.score("ambiguous headline"))
    assert res.unscored is True
    assert any("unscored" in r.message.lower() for r in caplog.records)


# --------------------------------------------------------------------------- #
# OpenRouterScorer parsing robustness (no network)
# --------------------------------------------------------------------------- #
def test_openrouter_parse_fenced_json():
    s = OpenRouterScorer(api_key="x")
    content = '```json\n{"relevant": true, "category":"fed", "summary":"s", "status":"reported", "impacts":[]}\n```'
    out = s._parse(content)
    assert out.relevant is True
    assert out.category.value == "fed"


def test_openrouter_parse_bare_json():
    s = OpenRouterScorer(api_key="x")
    out = s._parse('{"relevant": true, "category":"fed", "summary":"s", "status":"reported", "impacts":[]}')
    assert out.category.value == "fed"


def test_openrouter_parse_no_json_raises():
    s = OpenRouterScorer(api_key="x")
    try:
        s._parse("sorry, no json here")
        assert False, "expected ScoreFailed"
    except ScoreFailed:
        pass


def test_openrouter_score_invalid_schema_raises_score_failed(monkeypatch):
    """A model that returns valid JSON but a schema-violating impact must be
    surfaced as ScoreFailed (the provider retries once, then fails)."""

    s = OpenRouterScorer(api_key="x")
    bad = (
        '{"relevant": true, "category":"fed", "summary":"s", "status":"reported", '
        '"impacts":[{"instrument":"NQ","direction":5,"magnitude":"medium",'
        '"confidence":0.5,"horizon":"session","channel":"rates"}]}'
    )

    class _Resp:
        def raise_for_status(self) -> None:
            pass

        def json(self):
            return {"choices": [{"message": {"content": bad}}]}

    async def _post(self, *args, **kwargs):
        return _Resp()

    monkeypatch.setattr(httpx.AsyncClient, "post", _post)
    try:
        asyncio.run(s.score("story", "ctx"))
        assert False, "expected ScoreFailed"
    except ScoreFailed:
        pass


def test_openrouter_available_gate():
    assert OpenRouterScorer(api_key="x").available is True
    assert OpenRouterScorer(api_key=None).available is False


# --------------------------------------------------------------------------- #
# Engine-level fail-soft: a failing scorer must not break the pipeline
# --------------------------------------------------------------------------- #
def _news_item(title: str) -> RawItem:
    t = utcnow()
    return RawItem(id=f"t-{title[:8]}", source="fixture-news", external_id=title, url=None,
                   title=title, text=title, published_at=t, received_at=t, processed_at=t)


class _FixtureNews(live_mod.GdeltAdapter):
    def __init__(self, items):
        super().__init__(SourceMeta(id="fixture-news", type=SourceType.NEWS, weight=1.0, enabled=True, requires_key=False, approved=True), {})
        self._items = items

    async def poll(self):
        return self._items


def test_engine_marks_story_unscored_on_score_failure():
    config = Config.load()
    store = Store(run_mode=RunMode.LIVE)
    scorer = Scorer(llm=_FakeLLM(fail=True), use_llm=True)
    eng = Engine(config, store, scorer, WSHub(), run_mode=RunMode.LIVE)

    news = [_news_item("Fed signals rate cuts as inflation cools")]
    asyncio.run(eng._live_tick([_FixtureNews(news)]))

    stories = eng.store.story_list()
    assert stories, "a story should still be created despite scoring failure"
    assert stories[0].unscored is True
    assert stories[0].latest_score is None
    assert stories[0].status.value == "reported"


def test_engine_scores_via_llm_when_available():
    config = Config.load()
    store = Store(run_mode=RunMode.LIVE)
    scorer = Scorer(llm=_FakeLLM(), use_llm=True)
    eng = Engine(config, store, scorer, WSHub(), run_mode=RunMode.LIVE)

    news = [_news_item("Fed signals rate cuts as inflation cools")]
    asyncio.run(eng._live_tick([_FixtureNews(news)]))

    stories = eng.store.story_list()
    assert stories
    assert stories[0].unscored is False
    assert stories[0].latest_score is not None
    assert stories[0].summary == "Fed cut odds rise as inflation cools"
