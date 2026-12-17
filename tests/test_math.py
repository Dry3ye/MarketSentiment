"""Tests for the deterministic math (brief §8, §9, §10, §11)."""
from datetime import datetime, timezone

from mse_common.enums import (
    Category, Channel, Horizon, Instrument, Magnitude, StoryStatus,
)
from mse_common.math.aggregation import Weights, aggregate
from mse_common.math.expected_move import compute_expected_move, daily_sigma_points, VolInputs
from mse_common.math.surprise import compute_surprise
from mse_common.math.dedupe import content_hash, is_near_duplicate, tokenize
from mse_common.math.cluster import cluster_items, Clusterable
from mse_common.math.rules import score_text
from mse_common.schemas import Impact, ScoreOutput, Story


def _imp(inst, direction, mag=Magnitude.MEDIUM, conf=0.7, hor=Horizon.SESSION, hl=180):
    return Impact(
        instrument=inst, direction=direction, magnitude=mag, confidence=conf,
        horizon=hor, half_life_minutes=hl, channel=Channel.RATES, reasoning="t",
    )


def _story(sid, impacts, age_minutes=0, is_new=True, status=StoryStatus.REPORTED, source="rss"):
    now = datetime.now(timezone.utc)
    return Story(
        id=sid, cluster_id=sid, headline="h", first_seen=now,
        source_ids=[source], status=status, latest_score=ScoreOutput(
            relevant=True, category=Category.OTHER, summary="s", status=status,
            is_new_information=is_new, impacts=impacts,
        ),
    )


def test_daily_sigma_matches_brief():
    # NQ 26000, VXN 20 -> ~328 pts
    assert abs(daily_sigma_points(26000, 20.0) - 327.7) < 0.5


def test_aggregation_single_bearish_story():
    w = Weights()
    stories = [_story("s1", [_imp(Instrument.NQ, -0.6, Magnitude.HIGH, 0.8)])]
    now = datetime.now(timezone.utc)
    res = aggregate(stories, now, w)
    snap = res[(Instrument.NQ, Horizon.SESSION)]
    assert snap.score < 0
    assert snap.label.value in ("bearish", "strong_bearish")
    assert 0 < snap.conviction <= 1


def test_aggregation_decay_over_time():
    w = Weights()
    fresh = _story("s1", [_imp(Instrument.NQ, -0.6, Magnitude.HIGH, 0.8)])
    now = datetime.now(timezone.utc)
    r_fresh = aggregate([fresh], now, w)[(Instrument.NQ, Horizon.SESSION)].score
    # age the same story 6 hours -> decay 0.5^(360/180)=0.25
    old = _story("s1", [_imp(Instrument.NQ, -0.6, Magnitude.HIGH, 0.8)])
    old.first_seen = now  # will override below
    from datetime import timedelta
    old.first_seen = now - timedelta(minutes=360)
    r_old = aggregate([old], now, w)[(Instrument.NQ, Horizon.SESSION)].score
    assert abs(r_old) < abs(r_fresh)
    assert r_old != 0


def test_aggregation_mixed_agreement():
    w = Weights()
    # two opposite stories of equal weight -> Mixed
    stories = [
        _story("a", [_imp(Instrument.NQ, 0.6, Magnitude.HIGH, 0.8)]),
        _story("b", [_imp(Instrument.NQ, -0.6, Magnitude.HIGH, 0.8)]),
    ]
    res = aggregate(stories, datetime.now(timezone.utc), w)
    snap = res[(Instrument.NQ, Horizon.SESSION)]
    assert snap.label.value == "mixed"
    assert snap.agreement < 0.35 + 1e-9


def test_aggregation_denied_excluded():
    w = Weights()
    stories = [_story("s1", [_imp(Instrument.NQ, -0.6)], status=StoryStatus.DENIED)]
    res = aggregate(stories, datetime.now(timezone.utc), w)
    assert (Instrument.NQ, Horizon.SESSION) not in res


def test_expected_move_band_and_amount_used():
    vi = VolInputs(price=21000, implied_vol_pct=18.0, prior_close=20900, minutes_elapsed=0)
    em = compute_expected_move(Instrument.NQ, vi, Horizon.SESSION)
    mid = 21000
    sigma = daily_sigma_points(21000, 18.0)
    assert abs(em.range_low - (mid - sigma)) < 0.5
    assert abs(em.range_high - (mid + sigma)) < 0.5
    assert em.stale is False
    assert em.amount_used_pct is not None and 0 <= em.amount_used_pct <= 1


def test_expected_move_falls_back_to_realised():
    vi = VolInputs(price=21000, implied_vol_pct=None, realised_vol_pct=20.0, prior_close=20900)
    em = compute_expected_move(Instrument.NQ, vi, Horizon.SESSION)
    assert em.stale is True
    assert em.range_high > em.range_low


def test_surprise_with_history():
    ev = compute_surprise(_ev(0.5, 0.3), [0.1, -0.1, 0.2, 0.05])
    assert ev.surprise_z is not None
    # (0.5-0.3)/std; std of [0.1,-0.1,0.2,0.05] ~0.116 -> z ~1.72
    assert 1.0 < ev.surprise_z < 2.5
    assert ev.low_confidence in (True, False)


def test_surprise_no_history_uses_default_sigma():
    ev = compute_surprise(_ev(0.5, 0.3), [], default_sigma=0.1)
    assert abs(ev.surprise_z - 2.0) < 1e-6
    assert ev.low_confidence is True


def _ev(actual, forecast):
    from mse_common.schemas import EconomicEvent, EventTier
    return EconomicEvent(
        id="x", series_id="cpi", name="CPI", release_time=datetime.now(timezone.utc),
        tier=EventTier.T1, forecast=forecast, previous=0.2, actual=actual,
    )


def test_dedupe_hash_and_near_dup():
    h1 = content_hash("Markets rose today", "http://a")
    h2 = content_hash("Markets rose today", "http://a")
    assert h1 == h2
    assert is_near_duplicate(
        "US stocks rose sharply on strong earnings reports", [("US stocks rose sharply on strong earnings data", datetime.now(timezone.utc))], threshold=0.7
    ) is not None
    assert is_near_duplicate("Completely unrelated headline about weather", [("Markets rose today", datetime.now(timezone.utc))], threshold=0.7) is None


def test_cluster_by_explicit_key():
    items = [
        Clusterable("1", "US tariffs on chips", cluster_key="t1"),
        Clusterable("2", "China responds to chip tariffs", cluster_key="t1"),
        Clusterable("3", "Fed holds rates", cluster_key="fed"),
    ]
    clusters = cluster_items(items)
    assert len(clusters) == 2
    keys = {c[0].cluster_key for c in clusters}
    assert "t1" in keys and "fed" in keys


def test_rules_scorer_returns_three_impacts():
    out = score_text("Hotter than expected CPI prints at 0.5%, well above the 0.3% consensus")
    assert out.relevant is True
    assert len(out.impacts) == 3
    by_inst = {i.instrument: i for i in out.impacts}
    assert by_inst[Instrument.NQ].direction < 0  # inflation shock bearish for NQ
    assert by_inst[Instrument.GC].direction < 0  # brief prior: GC down on hot inflation
