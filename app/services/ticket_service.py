import random
import string
from datetime import datetime, timezone
from typing import Optional, List
from beanie import PydanticObjectId
from fastapi import HTTPException, status
from app.models.ticket import Ticket, TicketLog
from app.schemas.ticket_schema import (
    TicketCreateSelfHandling,
    TicketCreateOnlineHelp,
    TicketAssignRequest,
    TicketResolveRequest,
    TicketCompleteRequest,
    TicketReturnRequest,
    TicketRemarkRequest,
    TicketEscalateRequest,
    TicketCancelRequest,
    TicketRead,
    TERMINAL_STATUSES,
)
from app.schemas.response import PaginationModel


def _generate_ticket_no() -> str:
    return "TK" + datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")[:18]


def _generate_processing_code() -> str:
    return "".join(random.choices(string.digits, k=4))


def _make_log(
    action: str,
    operator_id: PydanticObjectId,
    from_status: Optional[str] = None,
    to_status: Optional[str] = None,
    remark: Optional[str] = None,
    assignee_id: Optional[PydanticObjectId] = None,
    processing_code: Optional[str] = None,
) -> TicketLog:
    return TicketLog(
        action=action,
        from_status=from_status,
        to_status=to_status,
        operator_id=operator_id,
        operated_at=datetime.now(timezone.utc),
        remark=remark,
        assignee_id=assignee_id,
        processing_code=processing_code,
    )


async def _check_active_ticket(reporter_id: PydanticObjectId):
    active = await Ticket.find_one(
        Ticket.reporter_id == reporter_id,
        {"status": {"$nin": list(TERMINAL_STATUSES)}},
    )
    if active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"存在未完结工单 {active.ticket_no}，不可重复创建",
        )


class TicketService:

    # ── 创建 ──

    @staticmethod
    async def create_self_handling(
        data: TicketCreateSelfHandling,
        reporter_id: PydanticObjectId,
        tenant_id: PydanticObjectId,
    ) -> Ticket:
        await _check_active_ticket(reporter_id)
        ticket = Ticket(
            ticket_no=_generate_ticket_no(),
            reporter_id=reporter_id,
            tenant_id=tenant_id,
            status="sh_processing",
            **data.model_dump(exclude_none=True),
            stages=[
                _make_log("status_change", reporter_id, to_status="sh_processing")
            ],
        )
        await ticket.insert()
        return ticket

    @staticmethod
    async def create_online_help(
        data: TicketCreateOnlineHelp,
        reporter_id: PydanticObjectId,
        tenant_id: PydanticObjectId,
    ) -> Ticket:
        await _check_active_ticket(reporter_id)
        ticket = Ticket(
            ticket_no=_generate_ticket_no(),
            reporter_id=reporter_id,
            tenant_id=tenant_id,
            status="pending",
            **data.model_dump(exclude_none=True),
            stages=[
                _make_log("status_change", reporter_id, to_status="pending")
            ],
        )
        await ticket.insert()
        return ticket

    # ── 查询 ──

    @staticmethod
    async def get(ticket_id: PydanticObjectId) -> Optional[Ticket]:
        return await Ticket.get(ticket_id)

    @staticmethod
    async def get_by_no(ticket_no: str) -> Optional[Ticket]:
        return await Ticket.find_one(Ticket.ticket_no == ticket_no)

    @staticmethod
    async def list_tickets(
        tenant_id: PydanticObjectId,
        reporter_id: Optional[PydanticObjectId] = None,
        status_filter: Optional[str] = None,
        kw: str = "",
        size: int = 20,
        current: int = 1,
    ) -> PaginationModel[TicketRead]:
        filt: dict = {"tenant_id": tenant_id}
        if reporter_id:
            filt["reporter_id"] = reporter_id
        if status_filter:
            filt["status"] = status_filter
        if kw.strip():
            filt["$or"] = [
                {"ticket_no": {"$regex": kw.strip(), "$options": "i"}},
                {"description": {"$regex": kw.strip(), "$options": "i"}},
            ]
        total = await Ticket.find(filt).count()
        docs = (
            await Ticket.find(filt)
            .skip(size * (current - 1))
            .limit(size)
            .sort([("created_at", -1)])
            .to_list()
        )
        items = [TicketRead.model_validate(doc) for doc in docs]
        return PaginationModel(total=total, current=current, size=size, items=items)

    # ── 状态操作 ──

    @staticmethod
    async def self_resolve(
        ticket_id: PydanticObjectId,
        operator_id: PydanticObjectId,
        data: TicketResolveRequest,
    ) -> Ticket:
        ticket = await TicketService._get_or_404(ticket_id)
        TicketService._assert_status(ticket, "sh_processing")
        TicketService._assert_reporter(ticket, operator_id)
        log = _make_log(
            "status_change", operator_id,
            from_status="sh_processing", to_status="sh_resolved",
            remark=data.resolution,
        )
        await ticket.set({
            "status": "sh_resolved",
            "resolution": data.resolution,
            "completed_at": datetime.now(timezone.utc),
            "stages": ticket.stages + [log],
        })
        return ticket

    @staticmethod
    async def escalate(
        ticket_id: PydanticObjectId,
        operator_id: PydanticObjectId,
        data: TicketEscalateRequest,
    ) -> Ticket:
        ticket = await TicketService._get_or_404(ticket_id)
        TicketService._assert_status(ticket, "sh_processing")
        TicketService._assert_reporter(ticket, operator_id)
        update: dict = {
            "status": "pending",
            "stages": ticket.stages + [
                _make_log(
                    "status_change", operator_id,
                    from_status="sh_processing", to_status="pending",
                )
            ],
        }
        if data.description:
            update["description"] = data.description
        await ticket.set(update)
        return ticket

    @staticmethod
    async def assign(
        ticket_id: PydanticObjectId,
        operator_id: PydanticObjectId,
        data: TicketAssignRequest,
    ) -> Ticket:
        ticket = await TicketService._get_or_404(ticket_id)
        if ticket.status not in ("pending", "returned"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"当前状态 {ticket.status} 不可分配",
            )
        code = _generate_processing_code()
        log = _make_log(
            "status_change", operator_id,
            from_status=ticket.status, to_status="assigned",
            remark=data.remark,
            assignee_id=data.assignee_id,
            processing_code=code,
        )
        await ticket.set({
            "status": "assigned",
            "stages": ticket.stages + [log],
        })
        return ticket

    @staticmethod
    async def accept(
        ticket_id: PydanticObjectId,
        operator_id: PydanticObjectId,
    ) -> Ticket:
        ticket = await TicketService._get_or_404(ticket_id)
        TicketService._assert_status(ticket, "assigned")
        TicketService._assert_current_assignee(ticket, operator_id)
        log = _make_log(
            "status_change", operator_id,
            from_status="assigned", to_status="in_progress",
        )
        await ticket.set({
            "status": "in_progress",
            "stages": ticket.stages + [log],
        })
        return ticket

    @staticmethod
    async def complete(
        ticket_id: PydanticObjectId,
        operator_id: PydanticObjectId,
        data: TicketCompleteRequest,
    ) -> Ticket:
        ticket = await TicketService._get_or_404(ticket_id)
        TicketService._assert_status(ticket, "in_progress")
        TicketService._assert_current_assignee(ticket, operator_id)
        log = _make_log(
            "status_change", operator_id,
            from_status="in_progress", to_status="completed",
            remark=data.resolution,
        )
        await ticket.set({
            "status": "completed",
            "resolution": data.resolution,
            "completed_at": datetime.now(timezone.utc),
            "stages": ticket.stages + [log],
        })
        return ticket

    @staticmethod
    async def return_ticket(
        ticket_id: PydanticObjectId,
        operator_id: PydanticObjectId,
        data: TicketReturnRequest,
    ) -> Ticket:
        ticket = await TicketService._get_or_404(ticket_id)
        TicketService._assert_status(ticket, "in_progress")
        TicketService._assert_current_assignee(ticket, operator_id)
        log = _make_log(
            "status_change", operator_id,
            from_status="in_progress", to_status="returned",
            remark=data.remark,
        )
        await ticket.set({
            "status": "returned",
            "stages": ticket.stages + [log],
        })
        return ticket

    @staticmethod
    async def cancel(
        ticket_id: PydanticObjectId,
        operator_id: PydanticObjectId,
        is_admin: bool,
        data: TicketCancelRequest,
    ) -> Ticket:
    
        ticket = await TicketService._get_or_404(ticket_id)
        if is_admin:
            if ticket.status in TERMINAL_STATUSES:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="终态工单不可取消",
                )
        else:
            if ticket.status not in ("sh_processing", "pending"):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="采集员仅可取消未分配的工单",
                )
            TicketService._assert_reporter(ticket, operator_id)
        log = _make_log(
            "status_change", operator_id,
            from_status=ticket.status, to_status="cancelled",
            remark=data.remark,
        )
        await ticket.set({
            "status": "cancelled",
            "stages": ticket.stages + [log],
        })
        return ticket

    # ── 备注 ──

    @staticmethod
    async def add_remark(
        ticket_id: PydanticObjectId,
        operator_id: PydanticObjectId,
        data: TicketRemarkRequest,
    ) -> Ticket:
        ticket = await TicketService._get_or_404(ticket_id)
        if ticket.status in TERMINAL_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="终态工单不可添加备注",
            )
        log = _make_log("remark", operator_id, remark=data.remark)
        await ticket.set({"stages": ticket.stages + [log]})
        return ticket

    # ── 内部工具 ──

    @staticmethod
    async def _get_or_404(ticket_id: PydanticObjectId) -> Ticket:
        ticket = await Ticket.get(ticket_id)
        if not ticket:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="工单未找到"
            )
        return ticket

    @staticmethod
    def _assert_status(ticket: Ticket, expected: str):
        if ticket.status != expected:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"当前状态 {ticket.status}，需要 {expected}",
            )

    @staticmethod
    def _assert_reporter(ticket: Ticket, user_id: PydanticObjectId):
        if ticket.reporter_id != user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="仅工单上报人可执行此操作",
            )

    @staticmethod
    def _assert_current_assignee(ticket: Ticket, user_id: PydanticObjectId):
        current_assignee = None
        for log in reversed(ticket.stages):
            if log.assignee_id:
                current_assignee = log.assignee_id
                break
        if current_assignee != user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="仅当前处理人可执行此操作",
            )
