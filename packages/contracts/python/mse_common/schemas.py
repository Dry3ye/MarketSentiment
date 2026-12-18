"""Pydantic schemas — the single source of truth for the data model (brief §6).

These are imported by the API, the analysis services and the tests. The web
frontend mirrors them in TypeScript (apps/web/src/types.ts). Times are always
UTC and timezone-aware.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from .enums import (
    Category,
    Channel,
    CrossAsset,
    DirectionMeaning,
    EventTier,
    Horizon,
    Instrument,
    Magnitude,
    PriceCheck,
    SentimentLabel,
    SourceType,
    StoryStatus,
)


def _now() -> datetime:
    return datetime.now(__import__("datetime").timezone.utc)


# --------------------------------------------------------------------------
# Sources & raw ingestion
# --------------------------------------------------------------------------
class LicenceFlags(BaseModel):
    """Per-source permissions. If any is unknown the source must be disabled
    until the owner approves it (brief §4 source rules)."""

    store: bool = False
    display: bool = False
    ai_processing: bool = False


class SourceHealth(BaseModel):
    ok: bool = True
    last_ok_at: Optional[datetime] = None
    last_error: Optional[str] = None
    latency_ms: Optional[float] = None
    consecutive_failures: int = 0


class Source(BaseModel):
    model_config = ConfigDict(use_enum_values=False)

    id: str
    type: SourceType
    weight: float = 1.0
    licence: LicenceFlags = Field(default_factory=LicenceFlags)
    enabled: bool = True
    health: SourceHealth = Field(default_factory=SourceHealth)
    note: Optional[str] = None
    # runtime disclosure flags consumed by the dashboard's feed-status chips
    fresh: bool = True  # False => missing / stale / not currently feeding
    mocked: bool = False  # True => simulated data (never true for a real live feed)


class RawItem(BaseModel):
    """One normalised record from a source."""

    model_config = ConfigDict(use_enum_values=False)

    id: str
    source: str
    external_id: str
    url: Optional[str] = None
    title: Optional[str] = None
    text: str = ""
    published_at: datetime
    received_at: datetime
    processed_at: datetime
    payload: dict = Field(default_factory=dict)
    hash: Optional[str] = None  # content hash for dedup


# --------------------------------------------------------------------------
# Stories & analyses
# --------------------------------------------------------------------------
class Impact(BaseModel):
    """One instrument's read on a story (brief §8 output)."""

    model_config = ConfigDict(use_enum_values=False)

    instrument: Instrument
    direction: float = Field(..., ge=-1.0, le=1.0)  # -1 very bearish .. +1 very bullish
    magnitude: Magnitude
    confidence: float = Field(..., ge=0.0, le=1.0)
    horizon: Horizon
    half_life_minutes: int = 180
    channel: Channel
    reasoning: str = ""


class ScoreOutput(BaseModel):
    """Structured output the scorer (LLM or rules) must return per story."""

    model_config = ConfigDict(use_enum_values=False)

    relevant: bool
    category: Category
    summary: str
    status: StoryStatus
    is_new_information: bool = True
    invalidated_if: Optional[str] = None
    impacts: list[Impact] = Field(default_factory=list)

    def impacts_for(self, instrument: Instrument) -> list[Impact]:
        return [i for i in self.impacts if i.instrument == instrument]


class Analysis(BaseModel):
    model_config = ConfigDict(use_enum_values=False)

    id: str
    story_id: str
    model: str  # e.g. "rules-v1" or "openrouter:meta-llama/...:free"
    prompt_version: str
    output: ScoreOutput
    cost_usd: float = 0.0
    created_at: datetime = Field(default_factory=_now)
    unscored: bool = False  # True when scoring failed and the story is marked unscored


class Story(BaseModel):
    release: Optional[dict] = None
    source_url: Optional[str] = None
    source_excerpt: Optional[str] = None
    model_config = ConfigDict(use_enum_values=False)

    id: str
    cluster_id: str
    headline: str
    first_seen: datetime
    item_count: int = 1
    source_count: int = 1
    status: StoryStatus = StoryStatus.REPORTED
    relevant: bool = True
    summary: Optional[str] = None
    category: Optional[Category] = None
    is_new_information: bool = True
    invalidated_if: Optional[str] = None
    source_ids: list[str] = Field(default_factory=list)
    latest_score: Optional[ScoreOutput] = None
    unscored: bool = False


# --------------------------------------------------------------------------
# Economic calendar & surprise engine
# --------------------------------------------------------------------------
class EventSeriesConfig(BaseModel):
    """Configuration for one macro series (brief §10)."""

    model_config = ConfigDict(use_enum_values=False)

    id: str
    name: str
    unit: str
    higher_means: DirectionMeaning
    std_window: int = 24  # number of past surprises used for the z denominator
    source: str
    typical_surprise: float = 0.1  # fallback sigma when history is short
    instrument_lean: dict[Instrument, float] = Field(
        default_factory=dict
    )  # default directional prior per instrument


class EconomicEvent(BaseModel):
    period: Optional[str] = None
    unit: Optional[str] = None
    model_config = ConfigDict(use_enum_values=False)

    id: str
    series_id: str
    name: str
    release_time: datetime
    tier: EventTier = EventTier.T2
    forecast: Optional[float] = None
    previous: Optional[float] = None
    actual: Optional[float] = None
    revision: Optional[float] = None
    source: str = ""
    # computed fields (filled by the surprise engine)
    surprise_z: Optional[float] = None
    low_confidence: bool = False
    first_read_at: Optional[datetime] = None


# --------------------------------------------------------------------------
# Prices / bars
# --------------------------------------------------------------------------
class Bar(BaseModel):
    model_config = ConfigDict(use_enum_values=False)

    symbol: str  # e.g. NQ.v.0 or NQZ4
    contract: Optional[str] = None
    ts: datetime
    timeframe: str = "1m"
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0


# --------------------------------------------------------------------------
# Aggregated sentiment, expected move, outcomes
# --------------------------------------------------------------------------
class Contributor(BaseModel):
    story_id: str
    headline: str
    direction: float
    magnitude: Magnitude
    confidence: float
    signed_share: float  # contribution / sum(|contribution|)
    reasoning: str = ""
    invalidated_if: Optional[str] = None


class SentimentSnapshot(BaseModel):
    model_config = ConfigDict(use_enum_values=False)

    instrument: Instrument
    horizon: Horizon
    score: float = 0.0  # -100..+100
    conviction: float = 0.0  # 0..1
    label: SentimentLabel = SentimentLabel.NEUTRAL
    agreement: float = 0.0
    top_contributors: list[Contributor] = Field(default_factory=list)
    config_version: str = ""
    price_check: PriceCheck = PriceCheck.NOT_YET
    ts: datetime = Field(default_factory=_now)
    uncalibrated: bool = True


class ExpectedMove(BaseModel):
    instrument: Instrument
    horizon: Horizon
    sigma_points: float = 0.0
    range_low: float = 0.0
    range_high: float = 0.0
    method: str = "implied_vol"
    inputs: dict = Field(default_factory=dict)
    sample_size: int = 0
    stale: bool = False
    amount_used_pct: Optional[float] = None  # how much of the day's range is used


class Outcome(BaseModel):
    """Realised reaction recorded after the fact (brief §12)."""

    model_config = ConfigDict(use_enum_values=False)

    ref_type: str  # "snapshot" or "impact"
    ref_id: str
    instrument: Instrument
    horizon: Horizon
    score: Optional[float] = None  # snapshot/impact score at decision time
    ret_15m: Optional[float] = None
    ret_1h: Optional[float] = None
    ret_session: Optional[float] = None
    ret_1d: Optional[float] = None
    recorded_at: datetime = Field(default_factory=_now)
    hit: Optional[bool] = None


class Positioning(BaseModel):
    """CFTC managed-money net positioning, surfaced as CONTEXT ONLY (brief §4).

    This is not a forecast and is never used to compute a directional score on
    its own; it is shown so the reader can see how large speculators are stacked.
    """

    model_config = ConfigDict(use_enum_values=False)

    instrument: Instrument
    net_contracts: int = 0  # + long bias, - short bias (managed-money)
    lean: str = "flat"  # "long" | "short" | "flat"
    net_pct: Optional[float] = None  # share of OI, when known
    as_of: datetime = Field(default_factory=_now)
    source: str = ""
    note: str = "CFTC managed-money net positioning (weekly, lagged) — context only, not a forecast"


# --------------------------------------------------------------------------
# Feedback & health
# --------------------------------------------------------------------------
class Feedback(BaseModel):
    story_id: Optional[str] = None
    kind: str  # wrong | irrelevant | duplicate | other
    note: Optional[str] = None
    ts: datetime = Field(default_factory=_now)


class HealthReport(BaseModel):
    run_mode: str
    replay: bool
    sources: list[Source]
    price_fresh: bool = True
    news_fresh: bool = True
    generated_at: datetime = Field(default_factory=_now)
