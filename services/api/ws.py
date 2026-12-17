"""WebSocket hub (brief §14). Typed messages with sequence numbers.

Clients refetch a REST snapshot after (re)connect, then receive deltas. The hub is
in-process; in production this is replaced by Redis Streams pub/sub without changing
the message contract.
"""
from __future__ import annotations

import asyncio
import json
from typing import Any

from fastapi import WebSocket


class WSHub:
    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()
        self._seq = 0
        self._lock = asyncio.Lock()

    def next_seq(self) -> int:
        self._seq += 1
        return self._seq

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.clients.add(ws)

    async def disconnect(self, ws: WebSocket) -> None:
        self.clients.discard(ws)

    async def publish(self, channel: str, payload: Any) -> None:
        msg = json.dumps({"channel": channel, "seq": self.next_seq(), "data": payload})
        # copy to avoid mutation during iteration
        for ws in list(self.clients):
            try:
                await ws.send_text(msg)
            except Exception:
                self.clients.discard(ws)

    async def send_snapshot(self, ws: WebSocket, snapshot: dict) -> None:
        msg = json.dumps({"channel": "snapshot", "seq": self.next_seq(), "data": snapshot})
        try:
            await ws.send_text(msg)
        except Exception:
            self.clients.discard(ws)
