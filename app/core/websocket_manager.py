from fastapi import WebSocket
from beanie import PydanticObjectId
from collections import defaultdict
from dataclasses import dataclass
from typing import Optional, List
from app.core.logging_config import logger


@dataclass(frozen=True)
class SendResult:
    attempted: int = 0
    sent: int = 0
    failed: int = 0


class _Conn:
    __slots__ = ("ws", "user_id", "client_type")

    def __init__(
        self,
        ws: WebSocket,
        user_id: str,
        client_type: str = "backend",
    ):
        self.ws = ws
        self.user_id = user_id
        self.client_type = client_type


class ConnectionManager:
    def __init__(self):
        self._rooms: dict[str, list[_Conn]] = defaultdict(list)

    def _get_user_targets(
        self,
        room_key: str,
        user_id: str,
        client_type: Optional[str] = None,
    ) -> List[_Conn]:
        targets = [c for c in self._rooms[room_key] if c.user_id == user_id]
        if client_type is not None:
            targets = [c for c in targets if c.client_type == client_type]
        return targets

    async def connect(
        self,
        ws: WebSocket,
        tenant_id: PydanticObjectId,
        user_id: str,
        client_type: str = "backend",
    ):
        await ws.accept()
        self._rooms[str(tenant_id)].append(
            _Conn(ws, user_id, client_type)
        )

    def disconnect(self, ws: WebSocket, tenant_id: PydanticObjectId):
        room = self._rooms[str(tenant_id)]
        self._rooms[str(tenant_id)] = [c for c in room if c.ws is not ws]

    async def _send(
        self,
        connections: List[_Conn],
        message: dict,
        room_key: str,
    ) -> SendResult:
        if not connections:
            return SendResult()
        dead_connections = []
        sent = 0
        failed = 0
        for conn in connections:
            try:
                await conn.ws.send_json(message)
                sent += 1
            except Exception as e:
                logger.error(f"发送失败 {room_key} -> {conn.user_id}: {e}")
                failed += 1
                dead_connections.append(conn)
        if dead_connections:
            self._rooms[room_key] = [
                c for c in self._rooms[room_key] if c not in dead_connections
            ]
        return SendResult(attempted=len(connections), sent=sent, failed=failed)

    async def send_to_ws(
        self,
        ws: WebSocket,
        tenant_id: PydanticObjectId,
        message: dict,
    ) -> SendResult:
        key = str(tenant_id)
        return await self._send(
            [c for c in self._rooms[key] if c.ws is ws],
            message,
            key,
        )

    async def broadcast(self, tenant_id: PydanticObjectId, message: dict) -> SendResult:
        """全量广播给租户内所有连接"""
        key = str(tenant_id)
        return await self._send(list(self._rooms[key]), message, key)

    async def broadcast_to_user(
        self,
        tenant_id: PydanticObjectId,
        message: dict,
        user_id: str,
    ) -> SendResult:
        """仅推送给指定用户"""
        key = str(tenant_id)
        targets = self._get_user_targets(key, user_id)
        return await self._send(targets, message, key)

    async def broadcast_to_user_backend_only(
        self,
        tenant_id: PydanticObjectId,
        message: dict,
        user_id: str,
    ) -> SendResult:
        """仅推送给指定用户的管理端连接，排除采集端"""
        key = str(tenant_id)
        targets = self._get_user_targets(key, user_id, "backend")
        return await self._send(targets, message, key)

    async def broadcast_to_user_collector_only(
        self,
        tenant_id: PydanticObjectId,
        message: dict,
        user_id: str,
    ) -> SendResult:
        key = str(tenant_id)
        targets = self._get_user_targets(key, user_id, "collector")
        return await self._send(targets, message, key)

    def has_user_connection(
        self,
        tenant_id: PydanticObjectId,
        user_id: str,
        client_type: Optional[str] = None,
    ) -> bool:
        key = str(tenant_id)
        return bool(self._get_user_targets(key, user_id, client_type))

    def get_tenant_backend_user_ids(
        self,
        tenant_id: PydanticObjectId,
    ) -> List[str]:
        key = str(tenant_id)
        seen: set[str] = set()
        user_ids: List[str] = []
        for conn in self._rooms.get(key, []):
            if conn.user_id in seen:
                continue
            if conn.client_type != "backend":
                continue
            seen.add(conn.user_id)
            user_ids.append(conn.user_id)
        return user_ids

    def iter_connections(self) -> List[tuple[str, _Conn]]:
        items: List[tuple[str, _Conn]] = []
        for room_key, conns in self._rooms.items():
            for conn in conns:
                items.append((room_key, conn))
        return items


ticket_websocket_manager = ConnectionManager()
