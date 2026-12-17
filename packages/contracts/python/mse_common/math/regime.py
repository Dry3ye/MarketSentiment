"""Regime detector (brief §10).

Classifies the market as inflation-focused, growth-focused or risk-off stress
using rolling stock/bond-future correlation, recent reactions to surprises and
the volatility level. The owner can override; the override always wins.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Optional


class Regime(str, Enum):
    INFLATION_FOCUSED = "inflation_focused"
    GROWTH_FOCUSED = "growth_focused"
    RISK_OFF = "risk_off"


@dataclass
class RegimeInputs:
    stock_bond_corr: float = 0.0  # rolling corr of ES vs ZN (negative = flight to safety)
    inflation_reaction: float = 0.0  # avg market move per +1 sigma inflation surprise
    growth_reaction: float = 0.0  # avg market move per +1 sigma growth surprise
    vol_level: float = 0.2  # normalised volatility (VIX-like), e.g. 0.15 calm, 0.4 stress


def classify_regime(inputs: RegimeInputs, override: Optional[Regime] = None) -> tuple[Regime, float]:
    """Returns (regime, confidence)."""
    if override is not None:
        return override, 1.0

    if inputs.vol_level >= 0.35 or inputs.stock_bond_corr <= -0.3:
        return Regime.RISK_OFF, 0.7

    if abs(inputs.inflation_reaction) >= abs(inputs.growth_reaction) and inputs.inflation_reaction != 0:
        return Regime.INFLATION_FOCUSED, min(0.9, 0.4 + abs(inputs.inflation_reaction))

    if inputs.growth_reaction != 0:
        return Regime.GROWTH_FOCUSED, min(0.9, 0.4 + abs(inputs.growth_reaction))

    return Regime.INFLATION_FOCUSED, 0.3  # weak default
