"""WebSocket bridge between the Python backend and the Electron overlay.

A single FastAPI app exposes:

* ``GET /healthz`` — basic liveness probe
* ``GET /status``  — current build, meta freshness, last sync time
* ``GET /ws``     — push channel for ``battle_prediction`` / ``advice`` /
  ``status`` messages

The frontend connects once and receives JSON messages whenever the backend's
:class:`Broadcaster` pushes them.
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

logger = logging.getLogger(__name__)


class StatusPayload(BaseModel):
    """Snapshot of sync / data freshness for the overlay status bar."""

    build: int | None
    meta_week: str | None
    last_synced_at: datetime | None
    online: bool = True


class Message(BaseModel):
    """Envelope wrapping every push payload."""

    type: str  # "status" | "battle_prediction" | "advice"
    payload: dict[str, Any]
    ts: datetime = datetime.now(timezone.utc)


class Broadcaster:
    """Fan-out hub from backend producers to all connected websocket clients."""

    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()
        self._lock = asyncio.Lock()
        self._last_status: StatusPayload | None = None

    async def register(self, ws: WebSocket) -> None:
        await ws.accept()
        async with self._lock:
            self._clients.add(ws)
        # Replay the most recent status so newcomers don't have to wait for the
        # next tick to render the header bar.
        if self._last_status is not None:
            await ws.send_text(
                Message(type="status", payload=self._last_status.model_dump(mode="json")).model_dump_json()
            )

    async def unregister(self, ws: WebSocket) -> None:
        async with self._lock:
            self._clients.discard(ws)

    async def publish(self, msg_type: str, payload: dict[str, Any]) -> None:
        msg = Message(type=msg_type, payload=payload)
        if msg_type == "status":
            self._last_status = StatusPayload.model_validate(payload)
        data = msg.model_dump_json()
        async with self._lock:
            dead: list[WebSocket] = []
            for client in self._clients:
                try:
                    await client.send_text(data)
                except Exception as e:  # client gone
                    logger.debug("dropping ws client: %s", e)
                    dead.append(client)
            for d in dead:
                self._clients.discard(d)


def create_app(broadcaster: Broadcaster, lifespan=None) -> FastAPI:
    app = FastAPI(title="hs-bg-assistant backend", lifespan=lifespan)

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/status")
    async def status() -> dict[str, Any]:
        return (
            broadcaster._last_status.model_dump(mode="json")
            if broadcaster._last_status
            else {"build": None, "meta_week": None, "last_synced_at": None, "online": False}
        )

    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket) -> None:
        await broadcaster.register(ws)
        try:
            while True:
                # Clients don't need to send anything; we just hold the socket.
                await ws.receive_text()
        except WebSocketDisconnect:
            pass
        finally:
            await broadcaster.unregister(ws)

    return app


__all__ = ["Broadcaster", "Message", "StatusPayload", "create_app"]
