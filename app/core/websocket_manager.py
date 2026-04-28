from fastapi import WebSocket
from beanie import PydanticObjectId
from collections import defaultdict
from typing import Optional, Set, List
import logging

logger = logging.getLogger(__name__)

class _Conn:
    __slots__ = ("ws", "user_id", "roles", "client_type")

    def __init__(
        self,
        ws: WebSocket,
        user_id: str,
        roles: Set[str],
        client_type: str = "backend",
    ):
        self.ws = ws
        self.user_id = user_id
        self.roles = roles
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
        roles: Optional[Set[str]] = None,
        client_type: str = "backend",
    ):
        await ws.accept()
        self._rooms[str(tenant_id)].append(
            _Conn(ws, user_id, roles or set(), client_type)
        )

    def disconnect(self, ws: WebSocket, tenant_id: PydanticObjectId):
        room = self._rooms[str(tenant_id)]
        self._rooms[str(tenant_id)] = [c for c in room if c.ws is not ws]

    async def _send(self, connections: List[_Conn], message: dict, room_key: str):
        if not connections:
            return
        dead_connections = []
        for conn in connections:
            try:
                await conn.ws.send_json(message)
            except Exception as e:
                logger.error(f"发送失败 {room_key} -> {conn.user_id}: {e}")
                dead_connections.append(conn)
        if dead_connections:
            self._rooms[room_key] = [
                c for c in self._rooms[room_key] if c not in dead_connections
            ]

    async def send_to_ws(
        self,
        ws: WebSocket,
        tenant_id: PydanticObjectId,
        message: dict,
    ):
        key = str(tenant_id)
        await self._send([c for c in self._rooms[key] if c.ws is ws], message, key)

    async def broadcast(self, tenant_id: PydanticObjectId, message: dict):
        """全量广播给租户内所有连接"""
        key = str(tenant_id)
        await self._send(list(self._rooms[key]), message, key)

    async def broadcast_to_roles(
        self,
        tenant_id: PydanticObjectId,
        message: dict,
        roles: Set[str],
    ):
        """仅广播给具有指定角色的连接"""
        key = str(tenant_id)
        targets = [c for c in self._rooms[key] if c.roles & roles]
        await self._send(targets, message, key)

    async def broadcast_to_user(
        self,
        tenant_id: PydanticObjectId,
        message: dict,
        user_id: str,
    ):
        """仅推送给指定用户"""
        key = str(tenant_id)
        targets = self._get_user_targets(key, user_id)
        await self._send(targets, message, key)

    async def broadcast_to_user_backend_only(
        self,
        tenant_id: PydanticObjectId,
        message: dict,
        user_id: str,
    ):
        """仅推送给指定用户的管理端连接，排除采集端"""
        key = str(tenant_id)
        targets = self._get_user_targets(key, user_id, "backend")
        await self._send(targets, message, key)

    async def broadcast_to_user_collector_only(
        self,
        tenant_id: PydanticObjectId,
        message: dict,
        user_id: str,
    ):
        key = str(tenant_id)
        targets = self._get_user_targets(key, user_id, "collector")
        await self._send(targets, message, key)
        
    def get_tenant_user_ids_by_permissions(
        self,
        tenant_id: PydanticObjectId,
        required_permissions: Set[str],
        exclude_permissions: Optional[Set[str]] = None,
    ) -> List[str]:
        key = str(tenant_id)
        seen: set[str] = set()
        user_ids: List[str] = []
        for conn in self._rooms.get(key, []):
            if conn.user_id in seen:
                continue
            if not conn.roles & required_permissions:
                continue
            if exclude_permissions and conn.roles & exclude_permissions:
                continue
            seen.add(conn.user_id)
            user_ids.append(conn.user_id)
        return user_ids

    def get_tenant_backend_user_ids(self, tenant_id: PydanticObjectId) -> List[str]:
        return self.get_tenant_user_ids_by_permissions(
            tenant_id,
            {"ticket:backend", "superuser"},
        )

    def iter_connections(self) -> List[tuple[str, _Conn]]:
        items: List[tuple[str, _Conn]] = []
        for room_key, conns in self._rooms.items():
            for conn in conns:
                items.append((room_key, conn))
        return items


ticket_websocket_manager = ConnectionManager()
