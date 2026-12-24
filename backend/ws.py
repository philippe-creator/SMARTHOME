"""Gestion des connexions WebSocket et diffusion des evenements.

Deux evenements sont pousses par le serveur (voir docs/api.md) :
  {"event": "device_updated", "data": {...}}
  {"event": "alert_created",  "data": {...}}
"""

import asyncio
import logging

from fastapi import WebSocket

logger = logging.getLogger("smarthome.ws")


class ConnectionManager:
    """Garde la liste des clients connectes et leur diffuse les evenements."""

    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._clients.add(websocket)
        logger.info("client connecte (%d au total)", len(self._clients))

    async def disconnect(self, websocket: WebSocket) -> None:
        async with self._lock:
            self._clients.discard(websocket)
        logger.info("client deconnecte (%d restants)", len(self._clients))

    @property
    def count(self) -> int:
        return len(self._clients)

    async def broadcast(self, event: str, data: dict) -> None:
        """Envoie un evenement a tous les clients. Retire ceux qui ont lache."""
        async with self._lock:
            targets = list(self._clients)

        if not targets:
            return

        message = {"event": event, "data": data}
        dead: list[WebSocket] = []

        for client in targets:
            try:
                await client.send_json(message)
            except Exception:
                dead.append(client)

        if dead:
            async with self._lock:
                for client in dead:
                    self._clients.discard(client)
            logger.info("%d client(s) injoignable(s) retire(s)", len(dead))


manager = ConnectionManager()
