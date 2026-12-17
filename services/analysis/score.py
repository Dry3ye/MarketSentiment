"""Scorer: chooses LLM (OpenRouter free tier) or the rules fallback.

Per brief §8: validate with Pydantic, retry once on failure, then mark the
story unscored. The daily spend cap is enforced here with a visible warning, and
the engine falls back to rules when the cap is reached (brief §8, §15).
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass

from mse_common.llm import LLMProvider, ScoreFailed
from mse_common.math.rules import score_text
from mse_common.schemas import ScoreOutput

log = logging.getLogger("mse.scorer")


@dataclass
class ScoreResult:
    output: ScoreOutput | None
    model: str
    cost_usd: float
    unscored: bool
    used_llm: bool


class Scorer:
    def __init__(
        self,
        llm: LLMProvider | None,
        daily_cap_usd: float = 5.0,
        use_llm: bool = True,
        free_model_cost_usd: float = 0.0,
    ) -> None:
        self.llm = llm
        self.daily_cap_usd = daily_cap_usd
        self.use_llm = use_llm
        self.free_model_cost_usd = free_model_cost_usd
        self._spend = 0.0
        self.cap_reached = False

    @property
    def available(self) -> bool:
        return bool(self.llm) and self.llm.available  # type: ignore[union-attr]

    def _estimate_cost(self, text: str) -> float:
        # crude token estimate; free models cost ~0, so this is mostly a cap guard
        toks = max(1, len(text) // 4)
        return self.free_model_cost_usd or (toks / 1_000_000.0) * 0.0001

    async def score(self, text: str, context: str = "", force_rules: bool = False) -> ScoreResult:
        if (
            self.use_llm
            and self.available
            and not force_rules
            and not self.cap_reached
        ):
            cost = self._estimate_cost(text + context)
            if self._spend + cost <= self.daily_cap_usd:
                try:
                    out = await self.llm.score(text, context)  # type: ignore[union-attr]
                    self._spend += cost
                    return ScoreResult(out, getattr(self.llm, "model", "llm"), cost, False, True)
                except ScoreFailed as exc:
                    # retry-once-then-unscored rule (brief §8): never crash the pipeline
                    log.warning("LLM scoring failed for a story; marking it unscored and "
                                "continuing with rules on a later story: %s", exc)
                    return ScoreResult(None, getattr(self.llm, "model", "llm"), 0.0, True, True)
            else:
                self.cap_reached = True
                log.warning("Daily LLM spend cap of $%.2f reached (spent $%.4f); "
                            "falling back to the rules scorer for the rest of the session.",
                            self.daily_cap_usd, self._spend)

        out = score_text(text)
        return ScoreResult(out, "rules-v1", 0.0, False, False)
