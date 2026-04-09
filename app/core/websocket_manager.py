from fastapi import WebSocket
from beanie import PydanticObjectId
from collections import defaultdict


class ConnectionManager:
    def __init__(self):
        self._rooms: dict[str, set[WebSocket]] = defaultdict(set)

    async def connect(self, ws: WebSocket, tenant_id: PydanticObjectId):
        await ws.accept()
        self._rooms[str(tenant_id)].add(ws)

    def disconnect(self, ws: WebSocket, tenant_id: PydanticObjectId):
        self._rooms[str(tenant_id)].discard(ws)

    async def broadcast(self, tenant_id: PydanticObjectId, message: dict):
        dead = []
        for ws in self._rooms[str(tenant_id)]:
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._rooms[str(tenant_id)].discard(ws)


ticket_websocket_manager = ConnectionManager()
