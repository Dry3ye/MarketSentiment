"""Rules-based scorer (brief §8 fallback, and the keyless default for replay).

This is a transparent heuristic, NOT a substitute for the LLM. It exists so the
pipeline never crashes and the demo runs with no API key. Every output is
labelled model="rules-v1" and the dashboard shows it is uncalibrated. The
category->instrument priors below are the brief's starting hypotheses (§10),
not laws, and are overridden by the live regime where relevant.
"""
from __future__ import annotations

import re
from typing import Optional

from ..enums import Category, Channel, Horizon, Instrument, Magnitude, StoryStatus
from ..schemas import Impact, ScoreOutput

# base directional read per category, per instrument (-1 .. +1)
PRIORS = {
    Category.INFLATION: {Instrument.NQ: -0.5, Instrument.ES: -0.5, Instrument.GC: -0.3},
    Category.FED: {Instrument.NQ: -0.5, Instrument.ES: -0.5, Instrument.GC: -0.4},
    Category.LABOUR: {Instrument.NQ: -0.3, Instrument.ES: -0.3, Instrument.GC: 0.2},
    Category.GROWTH: {Instrument.NQ: 0.3, Instrument.ES: 0.3, Instrument.GC: -0.1},
    Category.EARNINGS: {Instrument.NQ: 0.5, Instrument.ES: 0.4, Instrument.GC: 0.0},
    Category.TARIFFS: {Instrument.NQ: -0.4, Instrument.ES: -0.4, Instrument.GC: 0.2},
    Category.GEOPOLITICS: {Instrument.NQ: -0.4, Instrument.ES: -0.4, Instrument.GC: 0.4},
    Category.REGULATION: {Instrument.NQ: -0.3, Instrument.ES: -0.1, Instrument.GC: 0.0},
    Category.CREDIT: {Instrument.NQ: -0.4, Instrument.ES: -0.4, Instrument.GC: 0.2},
    Category.FLOWS: {Instrument.NQ: 0.0, Instrument.ES: 0.0, Instrument.GC: 0.2},
    Category.OTHER: {Instrument.NQ: 0.0, Instrument.ES: 0.0, Instrument.GC: 0.0},
}

# categories where "good news" is bullish for risk assets
GOOD_IS_BULLISH = {Category.GROWTH, Category.EARNINGS, Category.FLOWS}

POS_WORDS = ["beat", "beats", "top", "tops", "exceed", "surge", "jump", "rally", "gain", "strong", "upgrade", "better", "ease", "eases", "relief", "dovish", "cut", "cuts", "stimulus", "record high"]
NEG_WORDS = ["miss", "misses", "weak", "slump", "plunge", "crash", "fall", "drop", "downgrade", "hawkish", "hike", "recession", "default", "warning", "fear", "selloff", "sell-off"]
INVERTERS = ["dovish", "eases", "ease", "relief", "better than feared", "less than feared", "cooling", "softens"]
EXTREME_WORDS = ["crash", "plunge", "surge", "explode", "collapse", "record", "meltdown", "squeeze"]

CATEGORY_KEYWORDS = {
    Category.INFLATION: ["cpi", "ppi", "pce", "inflation", "price index", "core inflation"],
    Category.FED: ["fed", "fomc", "powell", "rate decision", "rate cut", "rate hike", "federal reserve", "minutes", "testimony"],
    Category.LABOUR: ["payroll", "jobs", "unemployment", "jobless", "claims", "nfp", "wage", "nonfarm"],
    Category.GROWTH: ["gdp", "retail sales", "ism", "pmi", "growth", "manufacturing", "services index"],
    Category.EARNINGS: ["earnings", "guidance", "beat estimates", "miss estimates", "quarterly", "results", "revenue"],
    Category.TARIFFS: ["tariff", "trade war", "sanction", "export control", "import"],
    Category.GEOPOLITICS: ["war", "strike", "missile", "invasion", "geopolitical", "conflict", "sanction"],
    Category.REGULATION: ["antitrust", "regulation", "lawsuit", "probe", "sec", "doj", "fine"],
    Category.CREDIT: ["credit", "default", "spread", "downgrade", "solvency", "bond"],
    Category.FLOWS: ["etf", "flow", "inflow", "outflow", "central bank buying", "reserve"],
}

HORIZON_KEYWORDS = {
    Horizon.INTRADAY: ["today", "intraday", "this morning", "pre-market", "premarket", "now"],
    Horizon.MULTI_DAY: ["week", "month", "quarter", "outlook", "forecast", "year"],
}


def guess_category(text: str) -> Category:
    low = text.lower()
    best, best_n = Category.OTHER, 0
    for cat, kws in CATEGORY_KEYWORDS.items():
        n = sum(1 for k in kws if k in low)
        if n > best_n:
            best, best_n = cat, n
    return best


def _count(words: list[str], text: str) -> int:
    return sum(len(re.findall(r"\b" + re.escape(w) + r"\b", text.lower())) for w in words)


def score_text(text: str, category: Optional[Category] = None, channel: Channel = Channel.RATES) -> ScoreOutput:
    text_l = text.lower()
    category = category or guess_category(text)
    priors = PRIORS.get(category, PRIORS[Category.OTHER])

    pos = _count(POS_WORDS, text)
    neg = _count(NEG_WORDS, text)
    tone = (pos - neg) / (pos + neg + 1)
    intensity = min(1.0, (pos + neg) / 4.0)
    invert = any(w in text_l for w in INVERTERS)
    extreme = any(w in text_l for w in EXTREME_WORDS)

    horizon = Horizon.SESSION
    for h, kws in HORIZON_KEYWORDS.items():
        if any(k in text_l for k in kws):
            horizon = h
            break

    impacts: list[Impact] = []
    for inst in (Instrument.NQ, Instrument.ES, Instrument.GC):
        d = priors.get(inst, 0.0)
        if invert:
            d = -d
        # nudge by tone depending on whether good news is bullish for this category
        sign = 1.0 if category in GOOD_IS_BULLISH else -1.0
        d = max(-1.0, min(1.0, d + 0.15 * tone * sign))
        if abs(d) < 0.05:
            mag = Magnitude.LOW
        elif abs(d) < 0.35:
            mag = Magnitude.LOW if not extreme else Magnitude.MEDIUM
        elif abs(d) < 0.6:
            mag = Magnitude.MEDIUM
        elif abs(d) < 0.85:
            mag = Magnitude.HIGH
        else:
            mag = Magnitude.EXTREME
        conf = max(0.3, min(0.75, 0.45 + 0.2 * intensity))
        impacts.append(
            Impact(
                instrument=inst,
                direction=round(d, 2),
                magnitude=mag,
                confidence=round(conf, 2),
                horizon=horizon,
                half_life_minutes=180,
                channel=channel,
                reasoning=f"Rules fallback ({category.value} prior, tone={tone:+.2f}). Uncalibrated heuristic, not a model read.",
            )
        )

    return ScoreOutput(
        relevant=True,
        category=category,
        summary=text.strip()[:200],
        status=StoryStatus.REPORTED,
        is_new_information=True,
        invalidated_if="A confirmed denial or an opposing data print would reverse this read.",
        impacts=impacts,
    )
