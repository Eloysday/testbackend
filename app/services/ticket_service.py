import logging
import asyncio
import random
import string
from datetime import datetime, timezone, timedelta, date
from typing import Optional, List
from beanie import PydanticObjectId
from fastapi import HTTPException, status
from app.models.ticket import Ticket, TicketLog
from app.models.diagnostic import (
    DiagnosticCategory,
    DiagnosticProblem,
    DiagnosticUsageRecord,
    DiagnosticUsageCheck,
)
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
    TicketListResponse,
    TicketPeriodStats,
    TicketDashboardStats,
    TicketTodayStats,
    TopHelperItem,
    TopHelperCategoryCount,
    TopHelpersResponse,
    CategoryDistributionChildItem,
    CategoryDistributionItem,
    CategoryDistributionResponse,
    TicketTrendSeries,
    TicketTrendResponse,
    DiagnosticUsageRequest,
    TERMINAL_STATUSES,
)
from app.core.websocket_manager import ticket_websocket_manager
from app.models.user import User
from app.models.role import Role
from app.models.ticket_notify_state import TicketNotifyState
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)
BACKEND_PERMS = {"ticket:backend", "superuser"}
PENDING_NOTIFY_INTERVAL_SECONDS = 3


def _generate_ticket_no() -> str:
    beijing = datetime.now(ZoneInfo("Asia/Shanghai"))
    rand4 = "".join(random.choices(string.ascii_uppercase + string.digits, k=4))
    return "TK" + beijing.strftime("%Y%m%d%H%M%S") + rand4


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
    category_id_main: Optional[PydanticObjectId] = None,
    category_id_sub: Optional[PydanticObjectId] = None,
    solution_result: Optional[str] = None,
    problem_id: Optional[PydanticObjectId] = None,
    description: Optional[str] = None,
    use_solutions_title: Optional[List[str]] = None,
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
        category_id_main=category_id_main,
        category_id_sub=category_id_sub,
        solution_result=solution_result,
        problem_id=problem_id,
        description=description,
        use_solutions_title=use_solutions_title or [],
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
            ticket_type="self_handling",
            **data.model_dump(exclude_none=True),
            stages=[_make_log("status_change", reporter_id, to_status="sh_processing")],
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
            ticket_type="online_help",
            **data.model_dump(exclude_none=True, exclude={"description"}),
            stages=[
                _make_log(
                    "status_change",
                    reporter_id,
                    to_status="pending",
                    description=data.description,
                )
            ],
        )
        await ticket.insert()
        await TicketService._broadcast(ticket, "create_online_help")
        return ticket

    # ── 查询 ──

    @staticmethod
    async def get(ticket_id: PydanticObjectId) -> Optional[Ticket]:
        return await Ticket.get(ticket_id)

    @staticmethod
    async def get_by_no(ticket_no: str) -> Optional[Ticket]:
        return await Ticket.find_one(Ticket.ticket_no == ticket_no)

    @staticmethod
    async def delete(
        ticket_id: PydanticObjectId,
        tenant_id: PydanticObjectId,
    ) -> None:
        ticket = await TicketService._get_or_404(ticket_id, tenant_id)
        await ticket.delete()

    @staticmethod
    async def get_active_by_reporter(
        reporter_id: PydanticObjectId,
        tenant_id: PydanticObjectId,
    ) -> Optional[Ticket]:
        return await Ticket.find_one(
            {
                "reporter_id": reporter_id,
                "tenant_id": tenant_id,
                "status": {"$nin": list(TERMINAL_STATUSES)},
            },
            sort=[("created_at", -1)],
        )

    @staticmethod
    async def list_tickets(
        tenant_id: Optional[PydanticObjectId] = None,
        reporter_id: Optional[PydanticObjectId] = None,
        assignee_id: Optional[PydanticObjectId] = None,
        exclude_self_handling: bool = False,
        status_filter: Optional[str] = None,
        start_time: Optional[date] = None,
        end_time: Optional[date] = None,
        kw: str = "",
        size: int = 20,
        current: int = 1,
    ) -> TicketListResponse:
        filt: dict = {}
        if start_time and end_time and start_time > end_time:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="开始日期不能晚于结束日期",
            )
        if tenant_id:
            filt["tenant_id"] = tenant_id
        if reporter_id:
            filt["reporter_id"] = reporter_id
        if assignee_id:
            filt["stages.assignee_id"] = assignee_id
        date_filter: dict = {}
        if start_time:
            start_local = datetime.combine(
                start_time, datetime.min.time(), tzinfo=ZoneInfo("Asia/Shanghai")
            )
            date_filter["$gte"] = start_local.astimezone(timezone.utc).replace(
                tzinfo=None
            )
        if end_time:
            end_exclusive_local = datetime.combine(
                end_time + timedelta(days=1),
                datetime.min.time(),
                tzinfo=ZoneInfo("Asia/Shanghai"),
            )
            date_filter["$lt"] = end_exclusive_local.astimezone(timezone.utc).replace(
                tzinfo=None
            )

        if date_filter:
            filt["$or"] = [
                {"created_at": date_filter},
                {"completed_at": date_filter},
                {
                    "status": "cancelled",
                    "stages": {
                        "$elemMatch": {
                            "action": "status_change",
                            "to_status": "cancelled",
                            "operated_at": date_filter,
                        }
                    },
                },
            ]

        filt["ticket_type"] = {"$ne": "self_handling"}

        if status_filter:
            filt["status"] = status_filter

        if kw.strip():
            filt["$or"] = [
                {"ticket_no": {"$regex": kw.strip(), "$options": "i"}},
                {"stages.description": {"$regex": kw.strip(), "$options": "i"}},
            ]
        if assignee_id:
            candidates = await Ticket.find(filt).sort([("created_at", -1)]).to_list()
            filtered_docs = [
                doc
                for doc in candidates
                if TicketService._get_current_assignee(doc) == assignee_id
            ]
            total = len(filtered_docs)
            start_idx = size * (current - 1)
            docs = filtered_docs[start_idx : start_idx + size]
        else:
            total = await Ticket.find(filt).count()
            docs = (
                await Ticket.find(filt)
                .skip(size * (current - 1))
                .limit(size)
                .sort([("created_at", -1)])
                .to_list()
            )
        items = [TicketRead.model_validate(doc) for doc in docs]
        await TicketService._populate_details(items)

        queue_filt: dict = {"status": "pending"}
        if tenant_id:
            queue_filt["tenant_id"] = tenant_id
        queue_count = await Ticket.find(queue_filt).count()
        waiting_time = queue_count * 5

        return TicketListResponse(
            total=total,
            current=current,
            size=size,
            items=items,
            queue_count=queue_count,
            waiting_time=waiting_time,
        )

    @staticmethod
    async def my_assigned(
        tenant_id: PydanticObjectId,
        user_id: PydanticObjectId,
    ) -> List[TicketRead]:
        docs = (
            await Ticket.find(
                {
                    "tenant_id": tenant_id,
                    "status": {
                        "$in": ["assigned", "accepted", "in_progress", "completed"]
                    },
                    "stages.assignee_id": user_id,
                }
            )
            .sort([("completed_at", -1), ("created_at", -1)])
            .to_list()
        )
        docs = [
            doc for doc in docs if TicketService._get_current_assignee(doc) == user_id
        ]
        return await TicketService._build_ticket_reads(docs)

    @staticmethod
    async def get_user_permissions(user: User) -> set[str]:
        if user.is_superuser:
            return {"superuser"}
        role_codes = list(user.roles or [])
        if not role_codes:
            return set()
        roles = await Role.find({"code": {"$in": role_codes}}).to_list()
        permissions: set[str] = set()
        for role in roles:
            permissions.update(role.permissions)
        return permissions

    @staticmethod
    async def has_permission(user: User, perm: str) -> bool:
        return user.is_superuser or perm in await TicketService.get_user_permissions(
            user
        )

    @staticmethod
    def has_backend_permission(permissions: set[str]) -> bool:
        return bool(permissions & BACKEND_PERMS)

    @staticmethod
    async def _build_ticket_reads(docs: List[Ticket]) -> List[TicketRead]:
        items = [TicketRead.model_validate(doc) for doc in docs]
        await TicketService._populate_details(items)
        return items

    @staticmethod
    async def _set_notify_state(
        tenant_id: PydanticObjectId,
        user_id: PydanticObjectId,
        **changes,
    ):
        now = datetime.now(timezone.utc)
        state = await TicketNotifyState.find_one(
            {"tenant_id": tenant_id, "user_id": user_id}
        )
        payload = {**changes, "updated_at": now}
        if not state:
            await TicketNotifyState(
                tenant_id=tenant_id,
                user_id=user_id,
                **({"last_read_at": now} | payload),
            ).insert()
            return
        await state.set(payload)

    @staticmethod
    async def clear_unread_new_notify(
        tenant_id: PydanticObjectId,
        user_id: PydanticObjectId,
    ) -> int:
        now = datetime.now(timezone.utc)
        await TicketService._set_notify_state(tenant_id, user_id, last_read_at=now)
        return await TicketService._count_unread_new_notify(tenant_id, user_id)

    @staticmethod
    async def clear_pending_notify(
        tenant_id: PydanticObjectId,
        user_id: PydanticObjectId,
    ):
        await TicketService._set_notify_state(
            tenant_id,
            user_id,
            pending_notify_last_sent=None,
            pending_notify_count=0,
        )

    @staticmethod
    async def build_unread_new_notify_snapshot(
        tenant_id: PydanticObjectId,
        user_id: PydanticObjectId,
    ) -> dict:
        items = await TicketService._list_unread_new_notify_tickets(tenant_id, user_id)
        if not items:
            return {
                "event": "ticket_notify_snapshot",
                "unread_count": 0,
                "tickets": [],
            }
        return {
            "event": "ticket_notify_snapshot",
            "unread_count": len(items),
            "tickets": [item.model_dump(mode="json") for item in items],
        }

    @staticmethod
    async def build_pending_notify_snapshot(
        tenant_id: PydanticObjectId,
        user_id: PydanticObjectId,
    ) -> dict:
        state = await TicketNotifyState.find_one(
            {"tenant_id": tenant_id, "user_id": user_id}
        )
        if not state or state.pending_notify_count == 0:
            return {
                "event": "ticket_pending_notify_snapshot",
                "pending_count": 0,
                "tickets": [],
            }
        items = await TicketService._list_pending_notify_tickets(tenant_id, user_id)
        if not items:
            await TicketService.clear_pending_notify(tenant_id, user_id)
            return {
                "event": "ticket_pending_notify_snapshot",
                "pending_count": 0,
                "tickets": [],
            }
        return {
            "event": "ticket_pending_notify_snapshot",
            "pending_count": len(items),
            "tickets": [item.model_dump(mode="json") for item in items],
        }

    @staticmethod
    async def _list_unread_new_notify_tickets(
        tenant_id: PydanticObjectId,
        user_id: PydanticObjectId,
    ) -> List[TicketRead]:
        state = await TicketNotifyState.find_one(
            {"tenant_id": tenant_id, "user_id": user_id}
        )
        filt: dict = {"tenant_id": tenant_id, "status": "pending"}
        if state:
            filt["created_at"] = {"$gt": state.last_read_at}
        docs = await Ticket.find(filt).sort([("created_at", -1)]).to_list()
        return await TicketService._build_ticket_reads(docs)

    @staticmethod
    async def _list_pending_notify_tickets(
        tenant_id: PydanticObjectId,
        user_id: PydanticObjectId,
    ) -> List[TicketRead]:
        docs = (
            await Ticket.find(
                {
                    "tenant_id": tenant_id,
                    "status": "assigned",
                    "stages.assignee_id": user_id,
                }
            )
            .sort([("created_at", -1)])
            .to_list()
        )
        docs = [
            doc for doc in docs if TicketService._get_current_assignee(doc) == user_id
        ]
        return await TicketService._build_ticket_reads(docs)

    @staticmethod
    async def _count_unread_new_notify(
        tenant_id: PydanticObjectId,
        user_id: PydanticObjectId,
    ) -> int:
        state = await TicketNotifyState.find_one(
            {"tenant_id": tenant_id, "user_id": user_id}
        )
        filt: dict = {"tenant_id": tenant_id, "status": "pending"}
        if state:
            filt["created_at"] = {"$gt": state.last_read_at}
        return await Ticket.find(filt).count()

    @staticmethod
    async def _count_pending_notify(
        tenant_id: PydanticObjectId,
        user_id: PydanticObjectId,
    ) -> int:
        docs = await Ticket.find(
            {
                "tenant_id": tenant_id,
                "status": "assigned",
                "stages.assignee_id": user_id,
            }
        ).to_list()
        return sum(
            1 for doc in docs if TicketService._get_current_assignee(doc) == user_id
        )

    @staticmethod
    async def _update_pending_notify_state(
        tenant_id: PydanticObjectId,
        user_id: PydanticObjectId,
        count: int,
        last_sent: Optional[datetime] = None,
    ):
        sent_at = last_sent or datetime.now(timezone.utc)
        await TicketService._set_notify_state(
            tenant_id,
            user_id,
            pending_notify_last_sent=sent_at,
            pending_notify_count=count,
        )
        return sent_at

    @staticmethod
    async def run_pending_notify_loop():
        while True:
            await asyncio.sleep(PENDING_NOTIFY_INTERVAL_SECONDS)
            now = datetime.now(timezone.utc)
            for room_key, conn in ticket_websocket_manager.iter_connections():
                try:
                    if TicketService.has_backend_permission(conn.roles):
                        continue
                    tenant_id = PydanticObjectId(room_key)
                    user_id = PydanticObjectId(conn.user_id)
                    state = await TicketNotifyState.find_one(
                        {"tenant_id": tenant_id, "user_id": user_id}
                    )
                    if not state or state.pending_notify_count <= 0:
                        continue
                    if (
                        state.pending_notify_last_sent
                        and (now - state.pending_notify_last_sent).total_seconds()
                        < PENDING_NOTIFY_INTERVAL_SECONDS
                    ):
                        continue
                    snapshot = await TicketService.build_pending_notify_snapshot(
                        tenant_id, user_id
                    )
                    if snapshot["pending_count"] <= 0:
                        continue
                    await ticket_websocket_manager.send_to_ws(
                        conn.ws, tenant_id, snapshot
                    )
                    await TicketService._update_pending_notify_state(
                        tenant_id,
                        user_id,
                        snapshot["pending_count"],
                        now,
                    )
                except Exception as e:
                    logger.error(
                        f"Periodic notify failed for {conn.user_id} in {room_key}: {e}"
                    )

    @staticmethod
    async def _get_new_notify_user_ids(
        tenant_id: PydanticObjectId,
    ) -> List[PydanticObjectId]:
        roles = await Role.find({"permissions": "ticket:new_notify"}).to_list()
        role_codes = [role.code for role in roles]
        user_ids: set[PydanticObjectId] = set()
        if role_codes:
            users = await User.find(
                {
                    "tenant_id": tenant_id,
                    "is_active": True,
                    "roles": {"$in": role_codes},
                }
            ).to_list()
            user_ids.update(user.id for user in users)
        superusers = await User.find(
            {"is_superuser": True, "is_active": True}
        ).to_list()
        user_ids.update(user.id for user in superusers)
        return list(user_ids)

    # ── 今日统计 ──

    @staticmethod
    async def today_stats(
        tenant_id: Optional[PydanticObjectId] = None,
        reporter_id: Optional[PydanticObjectId] = None,
        tz_name: str = "Asia/Shanghai",
    ) -> TicketTodayStats:
        tz = ZoneInfo(tz_name)
        now_utc = datetime.utcnow()
        now_local = now_utc.replace(tzinfo=timezone.utc).astimezone(tz)
        today_start_local = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
        today_start_utc = today_start_local.astimezone(timezone.utc).replace(
            tzinfo=None
        )

        filt: dict = {
            "created_at": {"$gte": today_start_utc},
        }
        if tenant_id:
            filt["tenant_id"] = tenant_id
        if reporter_id:
            filt["reporter_id"] = reporter_id

        tickets = await Ticket.find(filt).to_list()

        usage_filter: dict = {
            "used_at": {"$gte": today_start_utc},
        }
        if tenant_id:
            usage_filter["tenant_id"] = tenant_id
        if reporter_id:
            usage_filter["user_id"] = reporter_id

        diagnostic_used = await DiagnosticUsageRecord.find(usage_filter).count()

        total_seconds = 0
        self_handling = 0
        escalated = 0
        direct_help = 0

        for t in tickets:
            # 累计处理时间
            if t.completed_at:
                total_seconds += int((t.completed_at - t.created_at).total_seconds())
            elif t.status == "cancelled":
                cancel_at = None
                for log in reversed(t.stages):
                    if log.action == "status_change" and log.to_status == "cancelled":
                        cancel_at = log.operated_at
                        break
                if cancel_at is None and t.stages:
                    cancel_at = t.stages[-1].operated_at
                if cancel_at is None:
                    cancel_at = now_utc
                if getattr(cancel_at, "tzinfo", None) is not None:
                    cancel_at = cancel_at.astimezone(timezone.utc).replace(tzinfo=None)
                created_at = t.created_at
                if getattr(created_at, "tzinfo", None) is not None:
                    created_at = created_at.astimezone(timezone.utc).replace(
                        tzinfo=None
                    )
                total_seconds += max(0, int((cancel_at - created_at).total_seconds()))
            elif t.status not in TERMINAL_STATUSES:
                total_seconds += int((now_utc - t.created_at).total_seconds())

            first_status = t.stages[0].to_status if t.stages else None

            # 自行处理
            if first_status == "sh_processing":
                self_handling += 1

            # 直接求助
            if first_status == "pending":
                direct_help += 1

            # 自行处理转求助
            for log in t.stages:
                if log.from_status == "sh_processing" and log.to_status == "pending":
                    escalated += 1
                    break

        online_help = escalated + direct_help

        return TicketTodayStats(
            total_processing_seconds=total_seconds,
            self_handling_count=self_handling,
            diagnostic_used_count=diagnostic_used,
            online_help_count=online_help,
            escalated_count=escalated,
            direct_help_count=direct_help,
        )

    # ── 仪表盘统计 ──

    @staticmethod
    def _get_processing_start(ticket: Ticket) -> datetime:
        """获取工单正式开始处理的时间点"""
        for log in ticket.stages:
            if log.action == "status_change" and log.to_status in (
                "assigned",
                "accepted",
                "in_progress",
                "sh_processing",
            ):
                return log.operated_at
        return ticket.created_at

    @staticmethod
    def _cumulative_stats(tickets: list) -> TicketPeriodStats:
        total = len(tickets)
        pending = assigned = in_progress = completed = returned = cancelled = 0
        total_seconds = 0
        time_counted_docs = 0

        for t in tickets:
            st = t.status
            if st == "pending":
                pending += 1
            elif st == "assigned":
                assigned += 1
            elif st == "returned":
                returned += 1
            elif st == "in_progress":
                in_progress += 1
            elif st == "completed":
                completed += 1
                if t.completed_at:
                    total_seconds += int(
                        (t.completed_at - t.created_at).total_seconds()
                    )
                    time_counted_docs += 1
            elif st == "cancelled":
                cancelled += 1

        total_hours = round(total_seconds / 3600, 1) if total_seconds else 0
        effective = total - cancelled
        completion_rate = round(completed / effective * 100, 1) if effective > 0 else 0
        return_rate = round(returned / total * 100, 1) if total > 0 else 0

        return TicketPeriodStats(
            total=total,
            total_processing_hours=total_hours,
            pending_count=pending,
            returned_count=returned,
            return_rate=return_rate,
            assigned_count=assigned,
            in_progress_count=in_progress,
            completed_count=completed,
            completion_rate=completion_rate,
            cancelled_count=cancelled,
        )

    @staticmethod
    def _today_stats_dashboard(
        all_tickets: list, today_start_utc: datetime
    ) -> TicketPeriodStats:
        # 统计口径：今日创建 OR 今日完成 OR 今日取消
        today_tickets = []
        for t in all_tickets:
            # 1. 今日创建
            if t.created_at >= today_start_utc:
                today_tickets.append(t)
                continue
            # 2. 今日完成
            if t.completed_at and t.completed_at >= today_start_utc:
                today_tickets.append(t)
                continue
            # 3. 今日取消
            if t.status == "cancelled":
                for log in reversed(t.stages):
                    if log.action == "status_change" and log.to_status == "cancelled":
                        if log.operated_at >= today_start_utc:
                            today_tickets.append(t)
                        break

        return TicketService._cumulative_stats(today_tickets)

    @staticmethod
    async def dashboard_stats(
        tenant_id: Optional[PydanticObjectId] = None,
        tz_name: str = "Asia/Shanghai",
    ) -> TicketDashboardStats:
        tz = ZoneInfo(tz_name)
        now_utc = datetime.utcnow()
        now_local = now_utc.replace(tzinfo=timezone.utc).astimezone(tz)
        today_start_local = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
        today_start_utc = today_start_local.astimezone(timezone.utc).replace(
            tzinfo=None
        )

        base_filt: dict = {"ticket_type": {"$ne": "self_handling"}}
        if tenant_id:
            base_filt["tenant_id"] = tenant_id
        all_tickets = await Ticket.find(base_filt).to_list()

        cumulative = TicketService._cumulative_stats(all_tickets)
        today = TicketService._today_stats_dashboard(all_tickets, today_start_utc)

        return TicketDashboardStats(cumulative=cumulative, today=today)

    @staticmethod
    async def top_helpers(
        tenant_id: Optional[PydanticObjectId] = None,
        days: int = 7,
        top_n: int = 5,
        tz_name: str = "Asia/Shanghai",
    ) -> TopHelpersResponse:
        tz = ZoneInfo(tz_name)
        now_local = datetime.utcnow().replace(tzinfo=timezone.utc).astimezone(tz)
        start_local = (now_local - timedelta(days=days - 1)).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        start_utc = start_local.astimezone(timezone.utc).replace(tzinfo=None)

        filt: dict = {
            "status": {"$in": list(TERMINAL_STATUSES)},
            "created_at": {"$gte": start_utc},
        }
        if tenant_id:
            filt["tenant_id"] = tenant_id
        tickets = await Ticket.find(filt).to_list()

        cat_ids: set = set()
        reporter_cat: dict = {}
        for t in tickets:
            cat_id = None
            for log in reversed(t.stages):
                if log.to_status in TERMINAL_STATUSES and log.category_id_main:
                    cat_id = log.category_id_main
                    break
            if not cat_id:
                continue
            cat_ids.add(cat_id)
            key = (t.reporter_id, cat_id)
            reporter_cat[key] = reporter_cat.get(key, 0) + 1

        cat_map = {}
        # parent_map = {}
        if cat_ids:
            cats = await DiagnosticCategory.find(
                {"_id": {"$in": list(cat_ids)}}
            ).to_list()
            missing_parent_ids = {
                c.parent_id for c in cats if c.parent_id and c.parent_id not in cat_ids
            }
            if missing_parent_ids:
                cats.extend(
                    await DiagnosticCategory.find(
                        {"_id": {"$in": list(missing_parent_ids)}}
                    ).to_list()
                )
            cat_map = {c.id: c.name for c in cats}
            # parent_map = {c.id: c.parent_id for c in cats}

        totals: dict = {}
        breakdown: dict = {}
        for (rid, cid), cnt in reporter_cat.items():
            if cid not in cat_map:
                continue
            totals[rid] = totals.get(rid, 0) + cnt
            breakdown.setdefault(rid, {})[cat_map[cid]] = (
                breakdown.get(rid, {}).get(cat_map[cid], 0) + cnt
            )

        sorted_reporters = sorted(totals.items(), key=lambda x: -x[1])[:top_n]
        user_ids = [rid for rid, _ in sorted_reporters]
        users = await User.find({"_id": {"$in": user_ids}}).to_list()
        nick_map = {u.id: u.nickname or u.email for u in users}

        items = []
        for rid, total in sorted_reporters:
            cats = [
                TopHelperCategoryCount(category_name=name, count=cnt)
                for name, cnt in breakdown.get(rid, {}).items()
            ]
            items.append(
                TopHelperItem(
                    reporter_id=rid,
                    reporter_nickname=nick_map.get(rid),
                    total=total,
                    categories=cats,
                )
            )
        return TopHelpersResponse(items=items)

    @staticmethod
    async def category_distribution(
        tenant_id: Optional[PydanticObjectId] = None,
        days: int = 7,
        tz_name: str = "Asia/Shanghai",
    ) -> CategoryDistributionResponse:
        tz = ZoneInfo(tz_name)
        now_local = datetime.utcnow().replace(tzinfo=timezone.utc).astimezone(tz)
        start_local = (now_local - timedelta(days=days - 1)).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        start_utc = start_local.astimezone(timezone.utc).replace(tzinfo=None)

        filt: dict = {
            "status": {"$in": list(TERMINAL_STATUSES)},
            "created_at": {"$gte": start_utc},
        }
        if tenant_id:
            filt["tenant_id"] = tenant_id
        tickets = await Ticket.find(filt).to_list()

        main_counter: dict = {}
        sub_counter: dict = {}
        for t in tickets:
            for log in reversed(t.stages):
                if log.to_status in TERMINAL_STATUSES:
                    if log.category_id_main:
                        main_counter[log.category_id_main] = (
                            main_counter.get(log.category_id_main, 0) + 1
                        )
                    if log.category_id_sub:
                        sub_counter[log.category_id_sub] = (
                            sub_counter.get(log.category_id_sub, 0) + 1
                        )
                    break

        all_cat_ids = set(main_counter.keys()) | set(sub_counter.keys())
        cat_map = {}
        parent_map = {}
        if all_cat_ids:
            cats = await DiagnosticCategory.find(
                {"_id": {"$in": list(all_cat_ids)}}
            ).to_list()
            cat_map = {c.id: c.name for c in cats}
            parent_map = {c.id: c.parent_id for c in cats}

        total_sub = sum(sub_counter.values())
        children_map: dict = {}
        for cid, cnt in sub_counter.items():
            parent_id = parent_map.get(cid)
            if not parent_id:
                continue
            children_map.setdefault(parent_id, []).append(
                CategoryDistributionChildItem(
                    category_id=cid,
                    category_name=cat_map.get(cid, "未知"),
                    count=cnt,
                    percentage=round(cnt / total_sub * 100, 1) if total_sub else 0,
                )
            )

        main_ids = set(main_counter.keys()) | set(children_map.keys())
        parent_counts = {
            cid: main_counter.get(
                cid, sum(child.count for child in children_map.get(cid, []))
            )
            for cid in main_ids
        }
        total_main = sum(parent_counts.values())
        items = sorted(
            [
                CategoryDistributionItem(
                    category_id=cid,
                    category_name=cat_map.get(cid, "未知"),
                    count=cnt,
                    percentage=round(cnt / total_main * 100, 1) if total_main else 0,
                    children=sorted(children_map.get(cid, []), key=lambda x: -x.count),
                )
                for cid, cnt in parent_counts.items()
            ],
            key=lambda x: -x.count,
        )

        return CategoryDistributionResponse(
            main_categories=items,
        )

    @staticmethod
    async def ticket_trend(
        tenant_id: Optional[PydanticObjectId] = None,
        days: int = 7,
        tz_name: str = "Asia/Shanghai",
    ) -> TicketTrendResponse:
        tz = ZoneInfo(tz_name)
        now_local = datetime.utcnow().replace(tzinfo=timezone.utc).astimezone(tz)
        start_local = (now_local - timedelta(days=days - 1)).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        start_utc = start_local.astimezone(timezone.utc).replace(tzinfo=None)

        # 统计范围对齐 dashboard：排除自行处理，且包含创建、完成或取消在时间范围内的工单
        filt: dict = {
            "ticket_type": {"$ne": "self_handling"},
            "$or": [
                {"created_at": {"$gte": start_utc}},
                {"completed_at": {"$gte": start_utc}},
                {
                    "status": "cancelled",
                    "stages": {
                        "$elemMatch": {
                            "action": "status_change",
                            "to_status": "cancelled",
                            "operated_at": {"$gte": start_utc},
                        }
                    },
                },
            ],
        }
        if tenant_id:
            filt["tenant_id"] = tenant_id
        tickets = await Ticket.find(filt).to_list()

        date_keys = []
        for i in range(days):
            d = start_local + timedelta(days=i)
            date_keys.append(f"{d.month}/{d.day}")

        total_map: dict = {k: 0 for k in date_keys}
        completed_map: dict = {k: 0 for k in date_keys}
        cancelled_map: dict = {k: 0 for k in date_keys}

        for t in tickets:
            # 一个工单在某一天只要有动作（创建/完成/取消），就在那一天的 Total 中计数
            # 使用 set 防止同一工单在同一天的多个动作导致 Total 重复计数
            active_days = set()

            # 1. 创建动作
            c_dt = t.created_at.replace(tzinfo=timezone.utc).astimezone(tz)
            c_key = f"{c_dt.month}/{c_dt.day}"
            if c_key in date_keys:
                active_days.add(c_key)

            # 2. 完成动作
            if t.completed_at:
                comp_dt = t.completed_at.replace(tzinfo=timezone.utc).astimezone(tz)
                comp_key = f"{comp_dt.month}/{comp_dt.day}"
                if comp_key in date_keys:
                    active_days.add(comp_key)
                    completed_map[comp_key] += 1

            # 3. 取消动作
            if t.status == "cancelled":
                for log in reversed(t.stages):
                    if log.action == "status_change" and log.to_status == "cancelled":
                        can_dt = log.operated_at.replace(
                            tzinfo=timezone.utc
                        ).astimezone(tz)
                        can_key = f"{can_dt.month}/{can_dt.day}"
                        if can_key in date_keys:
                            active_days.add(can_key)
                            cancelled_map[can_key] += 1
                        break

            # 更新 Total 映射
            for k in active_days:
                total_map[k] += 1

        return TicketTrendResponse(
            dates=date_keys,
            series=[
                TicketTrendSeries(
                    name="总工单数", values=[total_map[k] for k in date_keys]
                ),
                TicketTrendSeries(
                    name="已完成", values=[completed_map[k] for k in date_keys]
                ),
                TicketTrendSeries(
                    name="已取消", values=[cancelled_map[k] for k in date_keys]
                ),
            ],
        )

    # ── 状态操作 ──

    @staticmethod
    async def self_resolve(
        ticket_id: PydanticObjectId,
        operator_id: PydanticObjectId,
        tenant_id: PydanticObjectId,
        data: TicketResolveRequest,
    ) -> Ticket:
        ticket = await TicketService._get_or_404(ticket_id, tenant_id)
        TicketService._assert_status(ticket, "sh_processing")
        TicketService._assert_reporter(ticket, operator_id)
        log = _make_log(
            "status_change",
            operator_id,
            from_status="sh_processing",
            to_status="sh_resolved",
            remark=data.remark,
            category_id_main=data.category_id_main,
            category_id_sub=data.category_id_sub,
            problem_id=data.problem_id,
            description=data.description,
            use_solutions_title=data.use_solutions_title,
        )
        await ticket.set(
            {
                "status": "sh_resolved",
                "completed_at": datetime.now(timezone.utc),
                "stages": ticket.stages + [log],
            }
        )
        return ticket

    @staticmethod
    async def escalate(
        ticket_id: PydanticObjectId,
        operator_id: PydanticObjectId,
        tenant_id: PydanticObjectId,
        data: TicketEscalateRequest,
    ) -> Ticket:
        ticket = await TicketService._get_or_404(ticket_id, tenant_id)
        TicketService._assert_status(ticket, "sh_processing")
        TicketService._assert_reporter(ticket, operator_id)
        log = _make_log(
            "status_change",
            operator_id,
            from_status="sh_processing",
            to_status="pending",
            remark=data.remark,
            category_id_main=data.category_id_main,
            category_id_sub=data.category_id_sub,
            problem_id=data.problem_id,
            description=data.description,
            use_solutions_title=data.use_solutions_title,
        )
        await ticket.set(
            {
                "status": "pending",
                "ticket_type": "online_help",
                "stages": ticket.stages + [log],
            }
        )
        await TicketService._broadcast(ticket, "escalate")
        return ticket

    @staticmethod
    async def assign(
        ticket_id: PydanticObjectId,
        operator_id: PydanticObjectId,
        tenant_id: PydanticObjectId,
        data: TicketAssignRequest,
    ) -> Ticket:
        ticket = await TicketService._get_or_404(ticket_id, tenant_id)
        if ticket.status not in ("pending", "returned"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"当前状态 {ticket.status} 不可分配",
            )
        assignee = await User.find_one(
            {"email": data.assignee_email, "tenant_id": tenant_id}
        )
        if not assignee:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="被分配人邮箱未找到",
            )
        code = _generate_processing_code()
        log = _make_log(
            "status_change",
            operator_id,
            from_status=ticket.status,
            to_status="assigned",
            remark=data.remark,
            assignee_id=assignee.id,
            processing_code=code,
        )
        await ticket.set(
            {
                "status": "assigned",
                "stages": ticket.stages + [log],
            }
        )
        await TicketService._broadcast(ticket, "assign")
        return ticket

    @staticmethod
    async def accept(
        ticket_id: PydanticObjectId,
        operator_id: PydanticObjectId,
        tenant_id: PydanticObjectId,
    ) -> Ticket:
        ticket = await TicketService._get_or_404(ticket_id, tenant_id)
        TicketService._assert_status(ticket, "assigned")
        TicketService._assert_current_assignee(ticket, operator_id)
        assignee = TicketService._get_current_assignee(ticket)
        log = _make_log(
            "status_change",
            assignee,
            from_status="assigned",
            to_status="accepted",
        )
        await ticket.set(
            {
                "status": "accepted",
                "stages": ticket.stages + [log],
            }
        )
        await TicketService._broadcast(ticket, "accept")
        return ticket

    @staticmethod
    async def verify_code(
        ticket_id: PydanticObjectId,
        operator_id: PydanticObjectId,
        tenant_id: PydanticObjectId,
        processing_code: str,
    ) -> Ticket:
        ticket = await TicketService._get_or_404(ticket_id, tenant_id)
        TicketService._assert_status(ticket, "accepted")
        TicketService._assert_current_assignee(ticket, operator_id)
        assignee = TicketService._get_current_assignee(ticket)
        # 找到最近一条 assigned 日志，验证处理码
        assign_log = None
        for log in reversed(ticket.stages):
            if log.action == "status_change" and log.to_status == "assigned":
                assign_log = log
                break
        if not assign_log or assign_log.processing_code != processing_code:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="处理码不正确",
            )
        log = _make_log(
            "status_change",
            assignee,
            from_status="accepted",
            to_status="in_progress",
        )
        await ticket.set(
            {
                "status": "in_progress",
                "stages": ticket.stages + [log],
            }
        )
        await TicketService._broadcast(ticket, "verify_code")
        return ticket

    @staticmethod
    async def complete(
        ticket_id: PydanticObjectId,
        operator_id: PydanticObjectId,
        tenant_id: PydanticObjectId,
        data: TicketCompleteRequest,
    ) -> Ticket:
        ticket = await TicketService._get_or_404(ticket_id, tenant_id)
        TicketService._assert_status(ticket, "in_progress")
        TicketService._assert_current_assignee(ticket, operator_id)
        assignee = TicketService._get_current_assignee(ticket)
        log = _make_log(
            "status_change",
            assignee,
            from_status="in_progress",
            to_status="completed",
            remark=data.remark,
            category_id_main=data.category_id_main,
            category_id_sub=data.category_id_sub,
            solution_result=data.solution_result,
        )
        await ticket.set(
            {
                "status": "completed",
                "completed_at": datetime.now(timezone.utc),
                "stages": ticket.stages + [log],
            }
        )
        await TicketService._broadcast(ticket, "complete")
        return ticket

    @staticmethod
    async def return_ticket(
        ticket_id: PydanticObjectId,
        operator_id: PydanticObjectId,
        tenant_id: PydanticObjectId,
        data: TicketReturnRequest,
    ) -> Ticket:
        ticket = await TicketService._get_or_404(ticket_id, tenant_id)
        if ticket.status not in ("assigned", "accepted", "in_progress"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"当前状态 {ticket.status} 不可退回",
            )
        TicketService._assert_current_assignee(ticket, operator_id)
        log = _make_log(
            "status_change",
            operator_id,
            from_status=ticket.status,
            to_status="returned",
            remark=data.remark,
        )
        await ticket.set(
            {
                "status": "returned",
                "stages": ticket.stages + [log],
            }
        )
        await TicketService._broadcast(ticket, "return")
        return ticket

    @staticmethod
    async def cancel(
        ticket_id: PydanticObjectId,
        operator_id: PydanticObjectId,
        tenant_id: PydanticObjectId,
        is_admin: bool,
        data: TicketCancelRequest,
    ) -> Ticket:
        ticket = await TicketService._get_or_404(ticket_id, tenant_id)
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
            "status_change",
            operator_id,
            from_status=ticket.status,
            to_status="cancelled",
            remark=data.remark,
        )
        await ticket.set(
            {
                "status": "cancelled",
                "stages": ticket.stages + [log],
            }
        )
        await TicketService._broadcast(ticket, "cancel")
        return ticket

    # ── 备注 ──

    @staticmethod
    async def add_remark(
        ticket_id: PydanticObjectId,
        operator_id: PydanticObjectId,
        tenant_id: PydanticObjectId,
        data: TicketRemarkRequest,
    ) -> Ticket:
        ticket = await TicketService._get_or_404(ticket_id, tenant_id)
        if ticket.status in TERMINAL_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="终态工单不可添加备注",
            )
        assignee = TicketService._get_current_assignee(ticket)
        if ticket.reporter_id != operator_id and assignee != operator_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="仅上报人或当前处理人可添加备注",
            )
        log = _make_log("remark", operator_id, remark=data.remark)
        await ticket.set({"stages": ticket.stages + [log]})
        await TicketService._broadcast(ticket, "remark")
        return ticket

    @staticmethod
    async def record_diagnostic_used(
        tenant_id: PydanticObjectId,
        operator_id: PydanticObjectId,
        data: DiagnosticUsageRequest,
    ) -> bool:
        record = DiagnosticUsageRecord(
            tenant_id=tenant_id,
            user_id=operator_id,
            workstation_on=data.workstation_on,
            checks=[
                DiagnosticUsageCheck(
                    key=item.key,
                    label=item.label,
                    passed=item.passed,
                    detail=item.detail,
                )
                for item in data.checks
            ],
        )
        await record.insert()
        return True

    # ── 广播 ──

    @staticmethod
    async def _broadcast(ticket: Ticket, action: str):
        message = {
            "event": "ticket_updated",
            "action": action,
            "ticket": TicketRead.model_validate(ticket).model_dump(mode="json"),
        }
        if action in ("create_online_help", "escalate", "cancel", "return"):
            await TicketService._broadcast_related(
                ticket, message, include_assignee=True
            )
            notify_msg = {**message, "event": "ticket_new_notify"}
            notify_user_ids = await TicketService._get_new_notify_user_ids(
                ticket.tenant_id
            )
            if notify_user_ids:
                for user_id in notify_user_ids:
                    user = await User.get(user_id)
                    if user and user.is_active:
                        permissions = await TicketService.get_user_permissions(user)
                        if TicketService.has_backend_permission(permissions):
                            unread_count = await TicketService._count_unread_new_notify(
                                ticket.tenant_id, user_id
                            )
                            await ticket_websocket_manager.broadcast_to_user(
                                ticket.tenant_id,
                                {**notify_msg, "unread_count": unread_count},
                                str(user_id),
                            )
        elif action == "assign":
            # 分配 → 后台同步 + 上报人 + 被分配人
            await TicketService._broadcast_related(
                ticket, message, include_assignee=True
            )
            assignee_id = TicketService._get_current_assignee(ticket)
            if assignee_id:
                assignee = await User.get(assignee_id)
                if assignee and assignee.is_active:
                    permissions = await TicketService.get_user_permissions(assignee)
                    if not TicketService.has_backend_permission(permissions):
                        pending_count = await TicketService._count_pending_notify(
                            ticket.tenant_id, assignee_id
                        )
                        await TicketService._update_pending_notify_state(
                            ticket.tenant_id, assignee_id, pending_count
                        )
                        pending_msg = {
                            "event": "ticket_pending_notify",
                            "action": action,
                            "ticket": message["ticket"],
                            "pending_count": pending_count,
                        }
                        await ticket_websocket_manager.broadcast_to_user(
                            ticket.tenant_id, pending_msg, str(assignee_id)
                        )
        elif action in (
            "cancel",
            "return",
            "accept",
            "verify_code",
            "complete",
            "remark",
        ):
            # 状态/备注变更 → 后台同步 + 上报人 + 当前处理人
            await TicketService._broadcast_related(
                ticket, message, include_assignee=True
            )
        else:
            # 兜底仅通知相关人员
            include_assignee = action not in ("create", "create_online_help")
            await TicketService._broadcast_related(
                ticket, message, include_assignee=include_assignee
            )

    @staticmethod
    async def _broadcast_related(
        ticket: Ticket, message: dict = None, include_assignee: bool = False
    ):
        if message is None:
            message = {
                "event": "ticket_updated",
                "action": "unknown",
                "ticket": TicketRead.model_validate(ticket).model_dump(mode="json"),
            }
        # 通知当前租户的后台用户
        backend_user_ids = ticket_websocket_manager.get_tenant_backend_user_ids(
            ticket.tenant_id
        )
        for user_id in backend_user_ids:
            if user_id != str(ticket.reporter_id):  # 避免重复通知
                await ticket_websocket_manager.broadcast_to_user(
                    ticket.tenant_id, message, user_id
                )
        # 通知上报人
        await ticket_websocket_manager.broadcast_to_user(
            ticket.tenant_id, message, str(ticket.reporter_id)
        )
        if include_assignee:
            assignee_id = TicketService._get_current_assignee(ticket)
            if assignee_id:
                await ticket_websocket_manager.broadcast_to_user(
                    ticket.tenant_id, message, str(assignee_id)
                )

    # ── 内部工具 ──

    @staticmethod
    async def _populate_details(items: List[TicketRead]):
        # 1) 收集所有需要查询的 ID
        user_ids: set = set()
        category_ids: set = set()
        problem_ids: set = set()
        for item in items:
            user_ids.add(item.reporter_id)
            for log in item.stages:
                user_ids.add(log.operator_id)
                category_ids.discard(None)
                category_ids.update(
                    filter(None, [log.category_id_main, log.category_id_sub])
                )
                if log.problem_id:
                    problem_ids.add(log.problem_id)
        if not user_ids:
            return

        # 2) 并行批量查询
        users, cats, probs = await asyncio.gather(
            User.find({"_id": {"$in": list(user_ids)}}).to_list(),
            DiagnosticCategory.find({"_id": {"$in": list(category_ids)}}).to_list(),
            DiagnosticProblem.find({"_id": {"$in": list(problem_ids)}}).to_list(),
        )

        nick_map = {u.id: u.nickname or u.email for u in users}
        cat_map = {c.id: c.name for c in cats}
        prob_map = {p.id: p for p in probs}

        # 3) 回填
        for item in items:
            item.reporter_nickname = nick_map.get(item.reporter_id)
            for log in item.stages:
                log.operator_nickname = nick_map.get(log.operator_id)
                log.category_name_main = cat_map.get(log.category_id_main)
                log.category_name_sub = cat_map.get(log.category_id_sub)
                prob = prob_map.get(log.problem_id)
                if prob:
                    log.problem_title = prob.title
                    log.problem_error_code = prob.error_code

    @staticmethod
    async def _get_or_404(
        ticket_id: PydanticObjectId,
        tenant_id: PydanticObjectId,
    ) -> Ticket:
        ticket = await Ticket.get(ticket_id)
        if not ticket or ticket.tenant_id != tenant_id:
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
    def _get_current_assignee(ticket: Ticket) -> Optional[PydanticObjectId]:
        for log in reversed(ticket.stages):
            if log.assignee_id:
                return log.assignee_id
        return None

    @staticmethod
    def _assert_current_assignee(ticket: Ticket, user_id: PydanticObjectId):
        if ticket.reporter_id == user_id:
            return
        current_assignee = None
        for log in reversed(ticket.stages):
            if log.assignee_id:
                current_assignee = log.assignee_id
                break
        if current_assignee != user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="仅工单相关人员可执行此操作",
            )
