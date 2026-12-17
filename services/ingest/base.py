from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import AsyncIterator, Optional

from mse_common.schemas import RawItem, SourceHealth, SourceType


class AdapterKind(str, Enum):
    NEWS = "news"
    CALENDAR = "calendar"
    PRICES = "prices"


@dataclass
class SourceMeta:
    id: str
    type: SourceType
    weight: float
    enabled: bool
    requires_key: bool
    approved: bool = True  # licence-approved by owner


class SourceAdapter(ABC):
    """Base class for all ingestion adapters."""

    kind: AdapterKind = AdapterKind.NEWS

    def __init__(self, meta: SourceMeta, params: dict) -> None:
        self.meta = meta
        self.params = params
        self.health = SourceHealth()

    @property
    def id(self) -> str:
        return self.meta.id

    def is_active(self, has_key: bool) -> bool:
        if not self.meta.enabled:
            return False
        if self.meta.requires_key and not has_key:
            return False
        if not self.meta.approved:
            return False
        return True

    async def poll(self) -> list[RawItem]:
        """Return new normalised items since last poll (empty if none).

        Calendar/macro adapters instead implement ``fetch_events``; the default
        here returns no items so the class is concrete and the live loop can treat
        any adapter uniformly.
        """
        return []

    async def healthcheck(self) -> SourceHealth:
        return self.health
