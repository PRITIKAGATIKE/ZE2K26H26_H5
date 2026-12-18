import asyncio
from collections import defaultdict
from fastapi import WebSocket


class ConnectionManager:
    """Manages active WebSocket connections keyed by authenticated user_id."""

    def __init__(self):
        self._connections: dict[str, set[WebSocket]] = defaultdict(set)
        self._lock = asyncio.Lock()

    async def connect(self, user_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._connections[user_id].add(websocket)

    async def disconnect(self, user_id: str, websocket: WebSocket) -> None:
        async with self._lock:
            conns = self._connections.get(user_id)
            if conns and websocket in conns:
                conns.remove(websocket)
                if not conns:
                    self._connections.pop(user_id, None)

    async def send_to_user(self, user_id: str, event: dict) -> int:
        async with self._lock:
            targets = list(self._connections.get(user_id, ()))
        delivered = 0
        dead: list[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_json(event)
                delivered += 1
            except Exception:
                dead.append(ws)
        if dead:
            async with self._lock:
                for ws in dead:
                    self._connections.get(user_id, set()).discard(ws)
        return delivered

    def active_count(self) -> int:
        return sum(len(v) for v in self._connections.values())


ws_manager = ConnectionManager()
