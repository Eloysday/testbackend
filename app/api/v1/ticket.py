from typing import Optional, List
import logging
from datetime import date
from fastapi import APIRouter, Depends, Query, Path, Body, WebSocket, WebSocketDisconnect, status as http_status
from beanie import PydanticObjectId
import jwt as pyjwt
from app.core.config import settings
from app.schemas.ticket_schema import (
    TicketCreateSelfHandling,
    TicketCreateOnlineHelp,
    TicketAssignRequest,
    TicketVerifyCodeRequest,
    TicketResolveRequest,
    TicketCompleteRequest,
    TicketReturnRequest,
    TicketRemarkRequest,
    TicketEscalateRequest,
    TicketCancelRequest,
    TicketRead,
    TicketListResponse,
    TicketDashboardStats,
    TicketTodayStats,
    TopHelpersResponse,
    CategoryDistributionResponse,
    TicketTrendResponse,
    DiagnosticUsageRequest,
)
from app.schemas.response import ResponseModel
from app.services.ticket_service import TicketService
from app.core.permissions import require_permissions

from app.core.websocket_manager import ticket_websocket_manager
from app.api.v1.auth import current_active_user
from app.models.user import User
from app.core.dal import get_tenant_id_or_None

router = APIRouter(prefix="/ticket", tags=["工单管理"])
logger = logging.getLogger(__name__)


async def _has_permission(user: User, perm: str) -> bool:
    return await TicketService.has_permission(user, perm)


@router.post(
    "/self-handling",
    summary="采集员发起工单-自行处理（尝试自行解决）",
    response_model=ResponseModel[TicketRead],
)
async def create_self_handling(
    data: TicketCreateSelfHandling,
    user: User = Depends(require_permissions("ticket:add")),
):
    try:
        ticket = await TicketService.create_self_handling(
            data, reporter_id=user.id, tenant_id=user.tenant_id
        )
        return ResponseModel.ok(TicketRead.model_validate(ticket))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.post(
    "/online-help",
    summary="采集员发起工单-直接申请在线求助（不自行解决）",
    response_model=ResponseModel[TicketRead],
)
async def create_online_help(
    data: TicketCreateOnlineHelp,
    user: User = Depends(require_permissions("ticket:add")),
):
    try:
        ticket = await TicketService.create_online_help(
            data, reporter_id=user.id, tenant_id=user.tenant_id
        )
        return ResponseModel.ok(TicketRead.model_validate(ticket))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/",
    summary="工单列表",
    response_model=ResponseModel[TicketListResponse],
)
async def list_tickets(
    current: int = Query(1, ge=1, description="页码"),
    size: int = Query(20, ge=1, le=200, description="每页条数"),
    kw: str = Query("", description="关键字，模糊匹配工单号/描述"),
    status: Optional[str] = Query(None, description="状态筛选"),
    start_time: Optional[date] = Query(None, description="开始日期（YYYY-MM-DD）"),
    end_time: Optional[date] = Query(None, description="结束日期（YYYY-MM-DD）"),
    reporter_id: Optional[str] = Query(None, description="上报人"),
    assignee_id: Optional[str] = Query(None, description="处理人"),
    tenant_id: Optional[PydanticObjectId] = Query(None, description="租户ID（仅超管可指定）"),
    user: User = Depends(current_active_user),
):
    try:
        async def _resolve_user_id(user_filter: Optional[str], scope_tenant_id: Optional[PydanticObjectId]) -> Optional[PydanticObjectId]:
            if not user_filter:
                return None
            value = user_filter.strip()
            if not value:
                return None
            if "@" in value:
                query: dict = {"email": value}
                if scope_tenant_id:
                    query["tenant_id"] = scope_tenant_id
                doc = await User.find_one(query)
                return doc.id if doc else None
            try:
                return PydanticObjectId(value)
            except Exception:
                return None

        tid = tenant_id if user.is_superuser else user.tenant_id
        can_view_all = await _has_permission(user, "ticket:backend")
        reporter_id_given = bool(reporter_id and reporter_id.strip())
        assignee_id_given = bool(assignee_id and assignee_id.strip())
        resolved_reporter_id = await _resolve_user_id(reporter_id, tid)
        resolved_assignee_id = await _resolve_user_id(assignee_id, tid)

        if can_view_all and ((reporter_id_given and not resolved_reporter_id) or (assignee_id_given and not resolved_assignee_id)):
            return ResponseModel.ok(
                TicketListResponse(
                    total=0,
                    current=current,
                    size=size,
                    items=[],
                    queue_count=0,
                    waiting_time=0,
                )
            )

        filter_reporter_id = resolved_reporter_id if can_view_all else user.id
        filter_assignee_id = resolved_assignee_id if can_view_all else None
        result = await TicketService.list_tickets(
            tenant_id=tid,
            reporter_id=filter_reporter_id,
            assignee_id=filter_assignee_id,
            exclude_self_handling=can_view_all,
            status_filter=status,
            start_time=start_time,
            end_time=end_time,
            kw=kw,
            size=size,
            current=current,
        )
        if can_view_all:
            await TicketService.clear_unread_new_notify(tid, user.id)
        return ResponseModel.ok(result)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/my-reported",
    summary="我当前提交的工单",
    response_model=ResponseModel[Optional[TicketRead]],
)
async def my_reported_tickets(
    user: User = Depends(current_active_user),
):
    try:
        ticket = await TicketService.get_active_by_reporter(user.id, user.tenant_id)
        if not ticket:
            return ResponseModel.ok(None)
        read = TicketRead.model_validate(ticket)
        await TicketService._populate_details([read])
        return ResponseModel.ok(read)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/my-assigned",
    summary="我当前被分配的工单",
    response_model=ResponseModel[List[TicketRead]],
)
async def my_assigned_tickets(
    user: User = Depends(current_active_user),
):
    try:
        tid = user.tenant_id
        result = await TicketService.my_assigned(tid, user.id)
        await TicketService.clear_pending_notify(tid, user.id)
        return ResponseModel.ok(result)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/today-stats",
    summary="今日处理统计",
    response_model=ResponseModel[TicketTodayStats],
)
async def today_stats(
    tenant_id: Optional[PydanticObjectId] = Query(None, description="租户ID（仅超管可指定）"),
    user: User = Depends(current_active_user),
):
    try:
        tid = tenant_id if user.is_superuser else user.tenant_id
        can_view_all = await _has_permission(user, "ticket:backend")
        reporter_id = None if can_view_all else user.id
        result = await TicketService.today_stats(
            tenant_id=tid, reporter_id=reporter_id
        )
        return ResponseModel.ok(result)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/dashboard-stats",
    summary="工单系统仪表盘-总处理时长",
    response_model=ResponseModel[TicketDashboardStats],
    dependencies=[Depends(require_permissions("ticket:backend"))],
)
async def dashboard_stats(
    tenant_id: Optional[PydanticObjectId] = Query(None, description="租户ID（仅超管可指定）"),
    user: User = Depends(current_active_user),
):
    try:
        tid = tenant_id if user.is_superuser else user.tenant_id
        result = await TicketService.dashboard_stats(tenant_id=tid)
        return ResponseModel.ok(result)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/top-helpers",
    summary="近一周/近一月求助人员排行Top-5",
    response_model=ResponseModel[TopHelpersResponse],
    dependencies=[Depends(require_permissions("ticket:backend"))],
)
async def top_helpers(
    period: str = Query("week", description="统计周期: week(近一周) / month(近一月)"),
    tenant_id: Optional[PydanticObjectId] = Query(None, description="租户ID（仅超管可指定）"),
    user: User = Depends(current_active_user),
):
    try:
        tid = tenant_id if user.is_superuser else user.tenant_id
        days = 30 if period == "month" else 7
        result = await TicketService.top_helpers(tenant_id=tid, days=days)
        return ResponseModel.ok(result)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/category-distribution",
    summary="问题类型占比统计",
    response_model=ResponseModel[CategoryDistributionResponse],
    dependencies=[Depends(require_permissions("ticket:backend"))],
)
async def category_distribution(
    period: str = Query("week", description="统计周期: week(近一周) / month(近一月)"),
    tenant_id: Optional[PydanticObjectId] = Query(None, description="租户ID（仅超管可指定）"),
    user: User = Depends(current_active_user),
):
    try:
        tid = tenant_id if user.is_superuser else user.tenant_id
        days = 30 if period == "month" else 7
        result = await TicketService.category_distribution(tenant_id=tid, days=days)
        return ResponseModel.ok(result)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/trend",
    summary="工单趋势分析",
    response_model=ResponseModel[TicketTrendResponse],
    dependencies=[Depends(require_permissions("ticket:backend"))],
)
async def ticket_trend(
    period: str = Query("week", description="统计周期: week(近一周) / month(近一月)"),
    tenant_id: Optional[PydanticObjectId] = Query(None, description="租户ID（仅超管可指定）"),
    user: User = Depends(current_active_user),
):
    try:
        tid = tenant_id if user.is_superuser else user.tenant_id
        days = 30 if period == "month" else 7
        result = await TicketService.ticket_trend(tenant_id=tid, days=days)
        return ResponseModel.ok(result)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/{ticket_id}",
    summary="工单详情",
    response_model=ResponseModel[TicketRead],
)
async def get_ticket(
    ticket_id: PydanticObjectId = Path(..., description="工单id"),
    user: User = Depends(current_active_user),
):
    try:
        ticket = await TicketService.get(ticket_id)
        if not ticket:
            return ResponseModel.err("工单未找到")
        if not user.is_superuser and ticket.tenant_id != user.tenant_id:
            return ResponseModel.err("工单未找到")
        can_view_all = await _has_permission(user, "ticket:backend")
        if not can_view_all and ticket.reporter_id != user.id:
            assignee = TicketService._get_current_assignee(ticket)
            if assignee != user.id:
                return ResponseModel.err("无权查看此工单", code=403)
        read = TicketRead.model_validate(ticket)
        await TicketService._populate_details([read])
        return ResponseModel.ok(read)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.post(
    "/{ticket_id}/self-resolve",
    summary="自行解决-标记工单已解决",
    response_model=ResponseModel[TicketRead],
)
async def self_resolve(
    ticket_id: PydanticObjectId = Path(..., description="工单id"),
    data: TicketResolveRequest = Body(...),
    user: User = Depends(require_permissions("ticket:add")),
):
    try:
        ticket = await TicketService.self_resolve(ticket_id, user.id, user.tenant_id, data)
        return ResponseModel.ok(TicketRead.model_validate(ticket))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.post(
    "/{ticket_id}/escalate",
    summary="无法解决-申请在线求助",
    response_model=ResponseModel[TicketRead],
)
async def escalate(
    ticket_id: PydanticObjectId = Path(..., description="工单id"),
    data: TicketEscalateRequest = Body(...),
    user: User = Depends(require_permissions("ticket:add")),
):
    try:
        ticket = await TicketService.escalate(ticket_id, user.id, user.tenant_id, data)
        return ResponseModel.ok(TicketRead.model_validate(ticket))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.post(
    "/{ticket_id}/assign",
    summary="分配工单",
    response_model=ResponseModel[TicketRead],
    dependencies=[Depends(require_permissions("ticket:assign"))],
)
async def assign_ticket(
    ticket_id: PydanticObjectId = Path(..., description="工单id"),
    data: TicketAssignRequest = Body(...),
    user: User = Depends(current_active_user),
):
    try:
        ticket = await TicketService.assign(ticket_id, user.id, user.tenant_id, data)
        return ResponseModel.ok(TicketRead.model_validate(ticket))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.post(
    "/{ticket_id}/accept",
    summary="接受工单",
    response_model=ResponseModel[TicketRead],
    dependencies=[Depends(require_permissions("ticket:process"))],
)
async def accept_ticket(
    ticket_id: PydanticObjectId = Path(..., description="工单id"),
    user: User = Depends(current_active_user),
):
    try:
        ticket = await TicketService.accept(ticket_id, user.id, user.tenant_id)
        return ResponseModel.ok(TicketRead.model_validate(ticket))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.post(
    "/{ticket_id}/verify-code",
    summary="验证处理码",
    response_model=ResponseModel[TicketRead],
)
async def verify_code(
    ticket_id: PydanticObjectId = Path(..., description="工单id"),
    data: TicketVerifyCodeRequest = Body(...),
    user: User = Depends(current_active_user),
):
    try:
        ticket = await TicketService.verify_code(ticket_id, user.id, user.tenant_id, data.processing_code)
        return ResponseModel.ok(TicketRead.model_validate(ticket))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.post(
    "/{ticket_id}/complete",
    summary="完成工单",
    response_model=ResponseModel[TicketRead],
)
async def complete_ticket(
    ticket_id: PydanticObjectId = Path(..., description="工单id"),
    data: TicketCompleteRequest = Body(...),
    user: User = Depends(current_active_user),
):
    try:
        ticket = await TicketService.complete(ticket_id, user.id, user.tenant_id, data)
        return ResponseModel.ok(TicketRead.model_validate(ticket))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.post(
    "/{ticket_id}/return",
    summary="退回工单",
    response_model=ResponseModel[TicketRead],
)
async def return_ticket(
    ticket_id: PydanticObjectId = Path(..., description="工单id"),
    data: TicketReturnRequest = Body(...),
    user: User = Depends(current_active_user),
):
    try:
        ticket = await TicketService.return_ticket(ticket_id, user.id, user.tenant_id, data)
        return ResponseModel.ok(TicketRead.model_validate(ticket))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.post(
    "/{ticket_id}/cancel",
    description="取消工单。权限要求：`ticket:cancel` 或工单发起人",
    response_model=ResponseModel[TicketRead],
)
async def cancel_ticket(
    ticket_id: PydanticObjectId,
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
    data: Optional[TicketCancelRequest] = Body(None),
    user: User = Depends(current_active_user),
):
    is_admin = await _has_permission(user, "ticket:cancel")
    ticket = await TicketService.cancel(
        ticket_id,
        user.id,
        tenant_id,
        is_admin,
        data or TicketCancelRequest(),
    )
    await TicketService.clear_unread_new_notify(tenant_id, user.id)
    return ResponseModel(data=ticket)


@router.post(
    "/{ticket_id}/remark",
    summary="添加备注",
    response_model=ResponseModel[TicketRead],
)
async def add_remark(
    ticket_id: PydanticObjectId = Path(..., description="工单id"),
    data: TicketRemarkRequest = Body(...),
    user: User = Depends(current_active_user),
):
    try:
        ticket = await TicketService.add_remark(ticket_id, user.id, user.tenant_id, data)
        return ResponseModel.ok(TicketRead.model_validate(ticket))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.post(
    "/diagnostic-used",
    summary="记录智能诊断使用",
    response_model=ResponseModel[bool],
)
async def record_diagnostic_used(
    data: DiagnosticUsageRequest = Body(...),
    user: User = Depends(current_active_user),
):
    try:
        await TicketService.record_diagnostic_used(user.tenant_id, user.id, data)
        return ResponseModel.ok(True)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.delete(
    "/{ticket_id}",
    summary="删除工单（仅超管）",
    response_model=ResponseModel,
)
async def delete_ticket(
    ticket_id: PydanticObjectId = Path(..., description="工单id"),
    tenant_id: PydanticObjectId = Query(..., description="组织ID（必填）"),
    user: User = Depends(current_active_user),
):
    if not user.is_superuser:
        return ResponseModel.err("仅超管可删除工单", code=403)
    try:
        await TicketService.delete(ticket_id, tenant_id)
        return ResponseModel.ok(None, msg="删除成功")
    except Exception as e:
        return ResponseModel.err(str(e))


@router.websocket("/ws")
@router.websocket("/ws/{tenant_id}")
async def ticket_ws(
    ws: WebSocket,
    tenant_id: Optional[PydanticObjectId] = None,
    token: str = Query(..., description="JWT access token"),
):
    # 1) 验证 JWT
    try:
        payload = pyjwt.decode(
            token, settings.jwt_secret, algorithms=[settings.jwt_algorithm],
            audience=["fastapi-users:auth"],
        )
        user_id_str = payload.get("sub")
        if not user_id_str:
            logger.warning("无效的 JWT: 无 sub 字段")
            await ws.close(code=http_status.WS_1008_POLICY_VIOLATION)
            return
        user_id = PydanticObjectId(user_id_str)
    except Exception as e:
        logger.warning(f"无效的 JWT: {e}")
        await ws.close(code=http_status.WS_1008_POLICY_VIOLATION)
        return

    # 2) 验证用户
    user = await User.get(user_id)
    if not user or not user.is_active:
        logger.warning(f"用户不存在或未激活: {user_id}")
        await ws.close(code=http_status.WS_1008_POLICY_VIOLATION)
        return

    # 3) 设置 tenant_id，默认从用户解析
    if tenant_id is None:
        tenant_id = user.tenant_id
    else:
        # 超级用户可以指定任意 tenant_id，普通用户必须匹配自己的 tenant_id
        if user.tenant_id != tenant_id and not user.is_superuser:
            logger.warning(f"用户无权连接到该组织: {user.id} -> {tenant_id}")
            await ws.close(code=http_status.WS_1008_POLICY_VIOLATION)
            return

    # 4) 收集角色权限
    roles = await TicketService.get_user_permissions(user)

    await ticket_websocket_manager.connect(ws, tenant_id, str(user.id), roles)
    try:
        if TicketService.has_backend_permission(roles):
            snapshot = await TicketService.build_unread_new_notify_snapshot(
                tenant_id, user.id
            )
            await ticket_websocket_manager.send_to_ws(ws, tenant_id, snapshot)
        else:
            snapshot = await TicketService.build_pending_notify_snapshot(
                tenant_id, user.id
            )
            await ticket_websocket_manager.send_to_ws(ws, tenant_id, snapshot)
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
