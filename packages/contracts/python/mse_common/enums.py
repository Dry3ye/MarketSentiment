"""Enums for the Market Sentiment Engine.

These are the only places where the "vocabulary" of the system is defined.
Keep them in sync with the TypeScript types in apps/web/src/types.ts.
"""
from __future__ import annotations

from enum import Enum


class Instrument(str, Enum):
    """Primary tradeable instruments tracked by the engine."""

    NQ = "NQ"  # E-mini Nasdaq-100
    ES = "ES"  # E-mini S&P 500
    GC = "GC"  # COMEX Gold


class CrossAsset(str, Enum):
    """Context symbols from the same CME feed (rate / dollar proxies)."""

    ZN = "ZN"  # 10Y Treasury note future
    ZT = "ZT"  # 2Y Treasury note future
    EU6 = "6E"  # Euro FX future (dollar proxy)
    JY6 = "6J"  # Yen FX future (dollar proxy)


class Category(str, Enum):
    FED = "fed"
    INFLATION = "inflation"
    LABOUR = "labour"
    GROWTH = "growth"
    EARNINGS = "earnings"
    TARIFFS = "tariffs"
    GEOPOLITICS = "geopolitics"
    REGULATION = "regulation"
    CREDIT = "credit"
    FLOWS = "flows"
    OTHER = "other"


class StoryStatus(str, Enum):
    RUMOUR = "rumour"
    REPORTED = "reported"
    CONFIRMED = "confirmed"
    DENIED = "denied"


class Horizon(str, Enum):
    INTRADAY = "intraday"  # next 1-2 hours
    SESSION = "session"  # current session
    MULTI_DAY = "multi_day"


class Magnitude(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    EXTREME = "extreme"


class Channel(str, Enum):
    RATES = "rates"
    DOLLAR = "dollar"
    EARNINGS = "earnings"
    RISK_APPETITE = "risk_appetite"
    SAFE_HAVEN = "safe_haven"
    LIQUIDITY = "liquidity"


class SentimentLabel(str, Enum):
    STRONG_BULLISH = "strong_bullish"
    BULLISH = "bullish"
    NEUTRAL = "neutral"
    BEARISH = "bearish"
    STRONG_BEARISH = "strong_bearish"
    MIXED = "mixed"
    NO_NEWS = "no_material_news"


class PriceCheck(str, Enum):
    CONFIRMING = "confirming"
    DIVERGING = "diverging"
    NOT_YET = "not_yet"


class SourceType(str, Enum):
    NEWS = "news"
    CALENDAR = "calendar"
    PRICES = "prices"
    FILINGS = "filings"
    GEO = "geo"
    POSITIONING = "positioning"
    REPLAY = "replay"


class EventTier(str, Enum):
    """Importance tier for calendar events."""

    T1 = "t1"  # tier 1 / high
    T2 = "t2"  # tier 2 / medium
    T3 = "t3"  # tier 3 / low


class RunMode(str, Enum):
    REPLAY = "replay"
    LIVE = "live"


class DirectionMeaning(str, Enum):
    """What a higher-than-expected print means for the economy."""

    STRONGER_ECONOMY = "stronger_economy"
    WEAKER_ECONOMY = "weaker_economy"
    HOTTER_INFLATION = "hotter_inflation"
    COOLER_INFLATION = "cooler_inflation"
    AMBIGUOUS = "ambiguous"
