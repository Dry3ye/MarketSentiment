"""Analysis layer (brief §5 services/analysis): scoring, aggregation, expected
move, surprise engine. Aggregation/expected-move/surprise math lives in
mse_common.math (deterministic, tested). This module wires the LLM or rules
scorer and the spend cap.
"""
from .score import Scorer, ScoreResult

__all__ = ["Scorer", "ScoreResult"]
