import jwt as pyjwt
from typing import Optional

from beanie import PydanticObjectId
from fastapi import (
    APIRouter,
    Query,
    WebSocket,
    WebSocketDisconnect,
    status as http_status,
)

from app.core.config import settings
from app.core.logging_config import logger
from app.core.websocket_manager import ticket_websocket_manager
from app.models.user import User
from app.services.task_service import TaskService
from app.services.ticket_service import TicketService

router = APIRouter()


@router.websocket("/ticket/ws")
@router.websocket("/ticket/ws/{tenant_id}")
async def ticket_ws(
    ws: WebSocket,
    tenant_id: Optional[PydanticObjectId] = None,
    token: str = Query(..., description="JWT access token"),
    client_type: str = Query(
        "backend", description="客户端类型: backend(管理端) / collector(采集端)"
    ),
):
    try:
        payload = pyjwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            audience=["fastapi-users:auth"],
        )
        user_id_str = payload.get("sub")
        if not user_id_str:
            logger.warning("无效的 JWT：缺少 sub 字段")
            await ws.close(code=http_status.WS_1008_POLICY_VIOLATION)
            return
        user_id = PydanticObjectId(user_id_str)
    except Exception as e:
        logger.warning(f"无效的 JWT：{e}")
        await ws.close(code=http_status.WS_1008_POLICY_VIOLATION)
        return

    user = await User.get(user_id)
    if not user or not user.is_active:
        logger.warning(f"用户不存在或未激活：{user_id}")
        await ws.close(code=http_status.WS_1008_POLICY_VIOLATION)
        return

    tenant_id = user.tenant_id or tenant_id
    if tenant_id is None:
        logger.warning(f"用户无可用租户信息，拒绝连接：{user.id}")
        await ws.close(code=http_status.WS_1008_POLICY_VIOLATION)
        return

    client_type = TicketService.normalize_client_type(client_type)

    await ticket_websocket_manager.connect(
        ws, tenant_id, str(user.id), client_type
    )
    try:
        replay_messages = await TicketService.build_pending_notify_replay_messages(
            tenant_id, user, client_type
        )
        task_close_replay_messages = await TaskService.build_task_close_replay_messages(
            tenant_id,
            user.id,
            client_type,
        )
        if await TicketService.can_receive_ws_new_notify(user, client_type):
            snapshot = await TicketService.build_unread_new_notify_snapshot(
                tenant_id, user
            )
            await ticket_websocket_manager.send_to_ws(ws, tenant_id, snapshot)
        else:
            snapshot = await TicketService.build_pending_notify_snapshot(
                tenant_id, user.id
            )
            await ticket_websocket_manager.send_to_ws(ws, tenant_id, snapshot)
        for message in replay_messages:
            await ticket_websocket_manager.send_to_ws(ws, tenant_id, message)
        for message in task_close_replay_messages:
            result = await ticket_websocket_manager.send_to_ws(ws, tenant_id, message)
            if result.sent > 0:
                task_payload = message.get("task") or {}
                task_id = task_payload.get("id")
                if task_id:
                    try:
                        await TaskService.mark_task_close_replay_message_sent(
                            tenant_id,
                            user.id,
                            client_type,
                            PydanticObjectId(task_id),
                        )
                    except Exception as exc:
                        logger.warning(
                            "任务关闭补发记录标记已发送失败 tenant_id={} user_id={} client_type={} task_id={} err={}",
                            tenant_id,
                            user.id,
                            client_type,
                            task_id,
                            exc,
                        )
        while True:
            payload = await ws.receive_text()
            if payload == "ping":
                await ticket_websocket_manager.send_to_ws(
                    ws,
                    tenant_id,
                    {"event": "pong"},
                )
    except WebSocketDisconnect:
        ticket_websocket_manager.disconnect(ws, tenant_id)
    except Exception:
        ticket_websocket_manager.disconnect(ws, tenant_id)
