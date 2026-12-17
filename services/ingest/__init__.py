"""Ingestion layer: every vendor sits behind a SourceAdapter (brief §5).

Swap a vendor by writing a new adapter and registering it in sources.yaml — no
business logic changes. Live adapters degrade gracefully: missing keys or
rate-limit errors flip the source health to unhealthy and the engine greys it out
instead of crashing.
"""
from .base import SourceAdapter, AdapterKind
from .replay import NewsRecord, BarRecord, EventRecord, EventActualRecord, VolRecord, RegimeRecord, load, chrono

__all__ = [
    "SourceAdapter",
    "AdapterKind",
    "NewsRecord",
    "BarRecord",
    "EventRecord",
    "EventActualRecord",
    "VolRecord",
    "RegimeRecord",
    "load",
    "chrono",
]
