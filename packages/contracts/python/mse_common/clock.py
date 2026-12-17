"""Controllable clock.

Every timestamp in the system comes from a Clock instance so that replay mode
can run on a deterministic, simulated timeline and backtests can never see the
future. In live mode the clock is just wall-clock UTC.
"""
from __future__ import annotations

import asyncio
import time
from datetime import datetime, timedelta, timezone
from typing import Callable


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Clock:
    """Wall-clock implementation used in live mode."""

    def now(self) -> datetime:
        return utcnow()


class ReplayClock:
    """Deterministic clock driven by a replay controller.

    The pipeline calls ``advance_to`` as it emits each recorded item; the clock
    then reports that simulated time to the rest of the system. Nothing reads
    the wall clock, so latency and timestamps are fully reproducible.
    """

    def __init__(self, start: datetime) -> None:
        self._current = start.astimezone(timezone.utc)
        self._listeners: list[Callable[[datetime], None]] = []

    def now(self) -> datetime:
        return self._current

    def advance_to(self, t: datetime) -> None:
        self._current = t.astimezone(timezone.utc)
        for cb in self._listeners:
            cb(self._current)

    def on_tick(self, cb: Callable[[datetime], None]) -> None:
        self._listeners.append(cb)


class ReplayController:
    """Plays a sorted list of (timestamp, emit) callbacks at a given speed.

    speed == 1.0  -> real time relative to the recording
    speed == 0    -> as fast as possible (no sleeps), for tests/backfills
    speed > 1     -> faster than real time
    """

    def __init__(self, clock: ReplayClock, speed: float = 1.0) -> None:
        self.clock = clock
        self.speed = speed
        self._items: list[tuple[datetime, Callable[[], None]]] = []
        self._next = 0

    def load(self, items: list[tuple[datetime, Callable[[], None]]]) -> None:
        self._items = sorted(items, key=lambda x: x[0])
        self._next = 0

    async def run(self) -> None:
        prev: datetime | None = None
        for ts, emit in self._items:
            self.clock.advance_to(ts)
            res = emit()
            if asyncio.iscoroutine(res):
                await res
            if prev is not None and self.speed > 0:
                delta = (ts - prev).total_seconds()
                await asyncio.sleep(max(0.0, delta / self.speed))
            prev = ts
        # park the clock at the last event time so "now" stays sensible
        if self._items:
            self.clock.advance_to(self._items[-1][0])
