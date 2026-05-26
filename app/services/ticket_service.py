import asyncio
import random
import string
import re
from collections.abc import Iterable
from datetime import datetime, timezone, timedelta, date
from typing import Any, Optional, List
from beanie import PydanticObjectId
from fastapi import HTTPException, status
from app.core.logging_config import logger
from app.core.data_scope import (
    DATA_SCOPE_PROJECT,
    DATA_SCOPE_SELF,
    DATA_SCOPE_SUPERVISED,
    DATA_SCOPE_TEAM,
    DATA_SCOPE_TENANT,
)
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
from app.models.team import Team
from app.models.ticket_notify_state import TicketNotifyState
from app.models.sub_task import SubTask
from app.services.data_scope_service import DataScopeService, ScopeContext
from zoneinfo import ZoneInfo

TICKET_BACKEND_PERMISSION = "ticket:backend"
TICKET_MANAGED_SCOPE_PERMISSION = "ticket:managed_scope"
TICKET_NEW_NOTIFY_PERMISSION = "ticket:new_notify"
BACKEND_PERMS = {TICKET_BACKEND_PERMISSION, "superuser"}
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


async def _check_active_ticket(
    reporter_id: PydanticObjectId,
    tenant_id: PydanticObjectId,
):
    active = await Ticket.find_one(
        {
            "reporter_id": reporter_id,
            "tenant_id": tenant_id,
            "status": {"$nin": list(TERMINAL_STATUSES)},
        }
    )
    if active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"存在未完结工单 {active.ticket_no}，不可重复创建",
        )


class TicketService:
    @staticmethod
    async def _resolve_user_filter_id(
        user_filter: Optional[str],
        tenant_id: Optional[PydanticObjectId],
    ) -> Optional[PydanticObjectId]:
        if not user_filter:
            return None
        value = str(user_filter).strip()
        if not value:
            return None
        if "@" in value:
            query: dict = {"email": value}
            if tenant_id:
                query["tenant_id"] = tenant_id
            doc = await User.find_one(query)
            return doc.id if doc else None
        try:
            return PydanticObjectId(value)
        except Exception:
            return None

    @staticmethod
    def _empty_ticket_list_response(
        current: int,
        size: int,
    ) -> TicketListResponse:
        return TicketListResponse(
            total=0,
            current=current,
            size=size,
            items=[],
            queue_count=0,
            waiting_time=0,
        )

    @staticmethod
    def has_managed_scope_permission(permissions: set[str]) -> bool:
        return TICKET_MANAGED_SCOPE_PERMISSION in permissions

    @staticmethod
    def has_new_notify_permission(permissions: set[str]) -> bool:
        return TICKET_NEW_NOTIFY_PERMISSION in permissions

    @staticmethod
    def can_receive_new_notify(permissions: set[str]) -> bool:
        return TicketService.has_backend_permission(permissions) or (
            TicketService.has_managed_scope_permission(permissions)
            and TicketService.has_new_notify_permission(permissions)
        )

    @staticmethod
    def normalize_client_type(client_type: Optional[str]) -> str:
        return "collector" if str(client_type).lower() == "collector" else "backend"

    @staticmethod
    def can_receive_ws_new_notify(
        permissions: set[str],
        client_type: Optional[str] = "backend",
    ) -> bool:
        return TicketService.normalize_client_type(
            client_type
        ) == "backend" and TicketService.can_receive_new_notify(permissions)

    @staticmethod
    def _dedupe_object_ids(
        values: Optional[Iterable[Any]],
    ) -> list[PydanticObjectId]:
        result: list[PydanticObjectId] = []
        seen: set[str] = set()
        for value in values or []:
            if not value:
                continue
            key = str(value)
            if key in seen:
                continue
            seen.add(key)
            result.append(value)
        return result

    @staticmethod
    def _non_empty_strings(values: Optional[Iterable[Any]]) -> list[str]:
        result: list[str] = []
        seen: set[str] = set()
        for value in values or []:
            text = str(value).strip() if value is not None else ""
            if not text or text in seen:
                continue
            seen.add(text)
            result.append(text)
        return result

    @staticmethod
    def _or_filters(*filters: Optional[dict[str, Any]]) -> dict[str, Any]:
        parts: list[dict[str, Any]] = []
        for filter_item in filters:
            if not filter_item:
                continue
            if "$or" in filter_item and len(filter_item) == 1:
                parts.extend(
                    child for child in filter_item["$or"] if isinstance(child, dict)
                )
            else:
                parts.append(filter_item)
        if not parts:
            return {}
        if len(parts) == 1:
            return parts[0]
        return {"$or": parts}

    @staticmethod
    def _reporter_or_assignee_filter(
        user_ids: Optional[Iterable[PydanticObjectId]],
    ) -> Optional[dict[str, Any]]:
        normalized_user_ids = TicketService._dedupe_object_ids(user_ids)
        if not normalized_user_ids:
            return None
        return TicketService._or_filters(
            {"reporter_id": {"$in": normalized_user_ids}},
            TicketService._build_current_assignee_scope_filter(normalized_user_ids),
        )

    @staticmethod
    def _task_link_filter(
        task_ids: Optional[Iterable[PydanticObjectId]] = None,
        out_task_ids: Optional[Iterable[str]] = None,
        sub_task_ids: Optional[Iterable[PydanticObjectId]] = None,
    ) -> Optional[dict[str, Any]]:
        task_clauses: list[dict[str, Any]] = []
        normalized_task_ids = TicketService._dedupe_object_ids(task_ids)
        normalized_out_task_ids = TicketService._non_empty_strings(out_task_ids)
        normalized_sub_task_ids = TicketService._dedupe_object_ids(sub_task_ids)

        if normalized_task_ids:
            task_clauses.append({"task_id": {"$in": normalized_task_ids}})
        if normalized_out_task_ids:
            task_clauses.append({"out_task_id": {"$in": normalized_out_task_ids}})
        if normalized_sub_task_ids:
            task_clauses.append({"sub_task_id": {"$in": normalized_sub_task_ids}})
        return TicketService._or_filters(*task_clauses) or None

    @staticmethod
    def _ticket_matches_user_ids(
        ticket: Ticket,
        user_ids: Optional[Iterable[PydanticObjectId]],
    ) -> bool:
        normalized_user_ids = {
            str(user_id) for user_id in TicketService._dedupe_object_ids(user_ids)
        }
        if not normalized_user_ids:
            return False
        if str(ticket.reporter_id) in normalized_user_ids:
            return True
        assignee_id = TicketService._get_current_assignee(ticket)
        return assignee_id is not None and str(assignee_id) in normalized_user_ids

    @staticmethod
    async def _resolve_subtask_ids_by_task_ids(
        task_ids: Optional[Iterable[PydanticObjectId]],
        tenant_id: Optional[PydanticObjectId],
    ) -> list[PydanticObjectId]:
        normalized_task_ids = TicketService._dedupe_object_ids(task_ids)
        if not normalized_task_ids or not tenant_id:
            return []
        docs = await SubTask.aggregate(
            [
                {
                    "$match": {
                        "tenant_id": tenant_id,
                        "task_id": {"$in": normalized_task_ids},
                    }
                },
                {"$project": {"_id": 1}},
            ]
        ).to_list()
        return TicketService._dedupe_object_ids(
            item.get("_id") for item in docs if item.get("_id")
        )

    @staticmethod
    async def _build_ticket_scope_filter_from_context(
        context: ScopeContext,
    ) -> dict[str, Any]:
        if context.is_superuser:
            return {}

        if DATA_SCOPE_TENANT in context.effective_data_scopes:
            if context.tenant_id is None:
                return DataScopeService.empty_filter()
            return {"tenant_id": context.tenant_id}

        scope_filters: list[dict[str, Any]] = []
        if DATA_SCOPE_SELF in context.effective_data_scopes and context.user_id:
            self_filter = TicketService._reporter_or_assignee_filter([context.user_id])
            if self_filter:
                scope_filters.append(self_filter)

        if DATA_SCOPE_TEAM in context.effective_data_scopes:
            team_filter = TicketService._reporter_or_assignee_filter(
                context.team_member_user_ids
            )
            if team_filter:
                scope_filters.append(team_filter)

        if DATA_SCOPE_SUPERVISED in context.effective_data_scopes:
            supervised_sub_task_ids = await TicketService._resolve_subtask_ids_by_task_ids(
                context.supervised_task_ids,
                context.tenant_id,
            )
            supervised_filter = TicketService._task_link_filter(
                task_ids=context.supervised_task_ids,
                out_task_ids=context.supervised_out_task_ids,
                sub_task_ids=supervised_sub_task_ids,
            )
            if supervised_filter:
                scope_filters.append(supervised_filter)

        if DATA_SCOPE_PROJECT in context.effective_data_scopes:
            project_sub_task_ids = await TicketService._resolve_subtask_ids_by_task_ids(
                context.project_task_ids,
                context.tenant_id,
            )
            project_filter = TicketService._task_link_filter(
                task_ids=context.project_task_ids,
                out_task_ids=context.project_out_task_ids,
                sub_task_ids=project_sub_task_ids,
            )
            if project_filter:
                scope_filters.append(project_filter)

        base_filter = TicketService._or_filters(*scope_filters)
        if not base_filter:
            base_filter = DataScopeService.empty_filter()

        if context.tenant_id is None:
            return base_filter
        return DataScopeService.and_filters(
            {"tenant_id": context.tenant_id},
            base_filter,
        )

    @staticmethod
    async def build_ticket_scope_filter(
        user: Optional[User],
        tenant_id: Optional[PydanticObjectId] = None,
    ) -> tuple[ScopeContext, dict[str, Any]]:
        context = await DataScopeService.build_scope_context(user)
        if tenant_id is not None:
            context.tenant_id = tenant_id
        if context.is_superuser:
            scope_filter = {"tenant_id": tenant_id} if tenant_id is not None else {}
        else:
            scope_filter = await TicketService._build_ticket_scope_filter_from_context(
                context
            )
        logger.info("工单范围解析完成 有效数据范围={}", context.effective_data_scopes)
        return context, scope_filter

    @staticmethod
    async def get_managed_member_user_ids(
        tenant_id: PydanticObjectId,
        team_leader_email: str,
    ) -> List[PydanticObjectId]:
        rows = await User.aggregate(
            [
                {
                    "$match": {
                        "tenant_id": tenant_id,
                        "team_id": {"$ne": None},
                    }
                },
                {
                    "$lookup": {
                        "from": Team.Settings.name,
                        "localField": "team_id",
                        "foreignField": "_id",
                        "as": "team_info",
                    }
                },
                {"$unwind": "$team_info"},
                {
                    "$match": {
                        "team_info.tenant_id": tenant_id,
                        "team_info.team_leader_email": team_leader_email,
                    }
                },
                {
                    "$group": {
                        "_id": None,
                        "user_ids": {"$addToSet": "$_id"},
                    }
                },
            ]
        ).to_list()
        if not rows:
            return []
        return rows[0].get("user_ids", [])

    @staticmethod
    def _build_current_assignee_scope_filter(
        user_ids: List[PydanticObjectId],
    ) -> dict:
        normalized_user_ids = TicketService._dedupe_object_ids(user_ids)
        if not normalized_user_ids:
            return {"_id": {"$in": []}}
        return {
            "stages.assignee_id": {"$in": normalized_user_ids},
            "$expr": {
                "$in": [TicketService._current_assignee_expr(), normalized_user_ids]
            },
        }

    @staticmethod
    def build_managed_list_access_filter(
        current_user_id: PydanticObjectId,
        managed_user_ids: List[PydanticObjectId],
    ) -> dict:
        return TicketService._or_filters(
            TicketService._reporter_or_assignee_filter([current_user_id]),
            TicketService._reporter_or_assignee_filter(managed_user_ids),
        )

    @staticmethod
    def build_managed_stats_reporter_filter(
        current_user_id: PydanticObjectId,
        managed_user_ids: List[PydanticObjectId],
    ) -> Optional[dict]:
        """构建统计接口的数据范围过滤条件"""
        return TicketService._reporter_or_assignee_filter(
            [current_user_id, *managed_user_ids]
        )

    @staticmethod
    def _ticket_matches_current_user_scope(
        ticket: Ticket,
        user_id: PydanticObjectId,
    ) -> bool:
        return TicketService._ticket_matches_user_ids(ticket, [user_id])

    @staticmethod
    def _ticket_matches_managed_member_scope(
        ticket: Ticket,
        managed_user_ids: List[PydanticObjectId],
    ) -> bool:
        return TicketService._ticket_matches_user_ids(ticket, managed_user_ids)

    @staticmethod
    async def can_access_ticket(
        ticket: Ticket,
        user: User,
        permissions: set[str] | None = None,
    ) -> bool:
        _, scope_filter = await TicketService.build_ticket_scope_filter(
            user,
            ticket.tenant_id,
        )
        query_filter = DataScopeService.and_filters({"_id": ticket.id}, scope_filter)
        return await Ticket.find(query_filter).count() > 0


    # ── 创建 ──

    @staticmethod
    async def create_self_handling(
        data: TicketCreateSelfHandling,
        reporter_id: PydanticObjectId,
        tenant_id: PydanticObjectId,
    ) -> Ticket:
        await _check_active_ticket(reporter_id, tenant_id)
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
        await _check_active_ticket(reporter_id, tenant_id)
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
    async def list_tickets_for_user(
        user: User,
        *,
        current: int = 1,
        size: int = 20,
        kw: str = "",
        status: Optional[str] = None,
        start_time: Optional[date] = None,
        end_time: Optional[date] = None,
        reporter_id: Optional[str] = None,
        assignee_id: Optional[str] = None,
        tenant_id: Optional[PydanticObjectId] = None,
    ) -> TicketListResponse:
        tid = tenant_id if user.is_superuser else user.tenant_id
        permissions = await TicketService.get_user_permissions(user)
        can_receive_new_notify = TicketService.can_receive_new_notify(permissions)
        _, access_filter = await TicketService.build_ticket_scope_filter(user, tid)

        reporter_id_given = bool(reporter_id and str(reporter_id).strip())
        assignee_id_given = bool(assignee_id and str(assignee_id).strip())
        resolved_reporter_id = await TicketService._resolve_user_filter_id(
            reporter_id, tid
        )
        resolved_assignee_id = await TicketService._resolve_user_filter_id(
            assignee_id, tid
        )

        if reporter_id_given and not resolved_reporter_id:
            return TicketService._empty_ticket_list_response(current, size)
        if assignee_id_given and not resolved_assignee_id:
            return TicketService._empty_ticket_list_response(current, size)

        filter_reporter_id = resolved_reporter_id if reporter_id_given else None
        filter_assignee_id = resolved_assignee_id if assignee_id_given else None

        result = await TicketService.list_tickets(
            tenant_id=tid,
            reporter_id=filter_reporter_id,
            assignee_id=filter_assignee_id,
            access_filter=access_filter,
            exclude_self_handling=True,
            status_filter=status,
            start_time=start_time,
            end_time=end_time,
            kw=kw,
            size=size,
            current=current,
        )
        if can_receive_new_notify:
            await TicketService.clear_unread_new_notify(tid, user.id)
        return result

    @staticmethod
    async def get_ticket_for_user(
        ticket_id: PydanticObjectId,
        user: User,
    ) -> TicketRead:
        ticket = await TicketService.get(ticket_id)
        if not ticket:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="工单未找到",
            )
        if not user.is_superuser and ticket.tenant_id != user.tenant_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="工单未找到",
            )
        if not await TicketService.can_access_ticket(ticket, user):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="无权查看此工单",
            )
        items = await TicketService._build_ticket_reads([ticket])
        return items[0]

    @staticmethod
    async def list_tickets(
        tenant_id: Optional[PydanticObjectId] = None,
        reporter_id: Optional[PydanticObjectId] = None,
        assignee_id: Optional[PydanticObjectId] = None,
        access_filter: Optional[dict] = None,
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
        if exclude_self_handling:
            filt["ticket_type"] = {"$ne": "self_handling"}
        if status_filter:
            filt["status"] = status_filter

        and_filters: list[dict] = []
        if access_filter:
            and_filters.append(access_filter)
        if reporter_id:
            and_filters.append({"reporter_id": reporter_id})
        if assignee_id:
            and_filters.append(
                {
                    "stages.assignee_id": assignee_id,
                    "$expr": {
                        "$eq": [TicketService._current_assignee_expr(), assignee_id]
                    },
                }
            )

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
            and_filters.append(
                {
                    "$or": [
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
                }
            )

        if kw.strip():
            keyword = re.escape(kw.strip())
            and_filters.append(
                {
                    "$or": [
                        {"ticket_no": {"$regex": keyword, "$options": "i"}},
                        {
                            "stages.description": {
                                "$regex": keyword,
                                "$options": "i",
                            }
                        },
                    ]
                }
            )

        if and_filters:
            filt["$and"] = and_filters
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
        if exclude_self_handling:
            queue_filt["ticket_type"] = {"$ne": "self_handling"}
        if access_filter:
            queue_filt["$and"] = [access_filter]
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
                    "$expr": {"$eq": [TicketService._current_assignee_expr(), user_id]},
                }
            )
            .sort([("completed_at", -1), ("created_at", -1)])
            .to_list()
        )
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
    async def build_ticket_read(ticket: Ticket) -> TicketRead:
        items = await TicketService._build_ticket_reads([ticket])
        return items[0]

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
            create_payload = dict(payload)
            if "last_read_at" not in create_payload:
                create_payload["last_read_at"] = datetime.fromtimestamp(0, timezone.utc)
            await TicketNotifyState(
                tenant_id=tenant_id,
                user_id=user_id,
                **create_payload,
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
        return 0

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
    async def _clear_assignee_collector_pending_notify(
        tenant_id: PydanticObjectId,
        assignee_id: Optional[PydanticObjectId],
        ticket: Optional[Ticket] = None,
    ) -> None:
        if not assignee_id:
            return
        await TicketService.clear_pending_notify(tenant_id, assignee_id)
        snapshot = await TicketService.build_pending_notify_snapshot(
            tenant_id, assignee_id
        )
        await ticket_websocket_manager.broadcast_to_user_collector_only(
            tenant_id,
            snapshot,
            str(assignee_id),
        )
        if ticket is not None:
            ticket_read = await TicketService.build_ticket_read(ticket)
            await ticket_websocket_manager.broadcast_to_user_collector_only(
                tenant_id,
                {
                    "event": "ticket_new_notify",
                    "action": "cancel",
                    "ticket": ticket_read.model_dump(mode="json"),
                    "pending_count": snapshot.get("pending_count", 0),
                },
                str(assignee_id),
            )

    @staticmethod
    async def build_unread_new_notify_snapshot(
        tenant_id: PydanticObjectId,
        user: User,
        permissions: set[str],
    ) -> dict:
        items = await TicketService._list_unread_new_notify_tickets(
            tenant_id, user, permissions
        )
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
    async def _build_unread_new_notify_filter(
        tenant_id: PydanticObjectId,
        user: User,
        permissions: set[str],
        state: Optional[TicketNotifyState] = None,
    ) -> Optional[dict]:
        if not TicketService.can_receive_new_notify(permissions):
            return None

        _, scope_filter = await TicketService.build_ticket_scope_filter(user, tenant_id)
        filt = DataScopeService.and_filters(
            scope_filter,
            {"tenant_id": tenant_id, "status": "pending"},
        )
        if state:
            filt["created_at"] = {"$gt": state.last_read_at}
        return filt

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
    async def build_pending_notify_replay_messages(
        tenant_id: PydanticObjectId,
        user: User,
        permissions: set[str],
        client_type: Optional[str] = "backend",
    ) -> List[dict]:
        docs = await TicketService._list_pending_notify_ticket_docs(tenant_id, user.id)
        state = await TicketNotifyState.find_one(
            {"tenant_id": tenant_id, "user_id": user.id}
        )
        if not docs:
            if state and state.pending_notify_count != 0:
                await TicketService.clear_pending_notify(tenant_id, user.id)
            return []

        latest_assigned_at = TicketService._latest_assignment_operated_at(docs, user.id)
        if (
            state
            and state.pending_notify_count == 0
            and latest_assigned_at
            and TicketService._ensure_aware_utc(state.updated_at) >= latest_assigned_at
        ):
            return []

        items = await TicketService._build_ticket_reads(docs)
        pending_count = len(items)
        await TicketService._update_pending_notify_state(
            tenant_id, user.id, pending_count
        )
        unread_count = None
        if TicketService.can_receive_ws_new_notify(permissions, client_type):
            unread_count = await TicketService._count_unread_new_notify(
                tenant_id, user, permissions
            )

        messages: List[dict] = []
        for item in items:
            payload = {
                "event": "ticket_new_notify",
                "action": "assign",
                "ticket": item.model_dump(mode="json"),
                "pending_count": pending_count,
            }
            if unread_count is not None:
                payload["unread_count"] = unread_count
            messages.append(payload)
        return messages

    @staticmethod
    async def _list_unread_new_notify_tickets(
        tenant_id: PydanticObjectId,
        user: User,
        permissions: set[str],
    ) -> List[TicketRead]:
        state = await TicketNotifyState.find_one(
            {"tenant_id": tenant_id, "user_id": user.id}
        )
        filt = await TicketService._build_unread_new_notify_filter(
            tenant_id, user, permissions, state
        )
        if not filt:
            return []
        docs = await Ticket.find(filt).sort([("created_at", -1)]).to_list()
        return await TicketService._build_ticket_reads(docs)

    @staticmethod
    async def _list_pending_notify_tickets(
        tenant_id: PydanticObjectId,
        user_id: PydanticObjectId,
    ) -> List[TicketRead]:
        docs = await TicketService._list_pending_notify_ticket_docs(tenant_id, user_id)
        return await TicketService._build_ticket_reads(docs)

    @staticmethod
    async def _count_unread_new_notify(
        tenant_id: PydanticObjectId,
        user: User,
        permissions: set[str],
    ) -> int:
        state = await TicketNotifyState.find_one(
            {"tenant_id": tenant_id, "user_id": user.id}
        )
        filt = await TicketService._build_unread_new_notify_filter(
            tenant_id, user, permissions, state
        )
        if not filt:
            return 0
        return await Ticket.find(filt).count()

    @staticmethod
    async def _count_pending_notify(
        tenant_id: PydanticObjectId,
        user_id: PydanticObjectId,
    ) -> int:
        return await Ticket.find(
            TicketService._pending_notify_filter(tenant_id, user_id)
        ).count()

    @staticmethod
    def _pending_notify_filter(
        tenant_id: PydanticObjectId,
        user_id: PydanticObjectId,
    ) -> dict:
        return {
            "tenant_id": tenant_id,
            "status": "assigned",
            "stages.assignee_id": user_id,
            "$expr": {"$eq": [TicketService._current_assignee_expr(), user_id]},
        }

    @staticmethod
    async def _list_pending_notify_ticket_docs(
        tenant_id: PydanticObjectId,
        user_id: PydanticObjectId,
    ) -> List[Ticket]:
        return (
            await Ticket.find(TicketService._pending_notify_filter(tenant_id, user_id))
            .sort([("created_at", -1)])
            .to_list()
        )

    @staticmethod
    def _latest_assignment_operated_at(
        tickets: List[Ticket],
        user_id: PydanticObjectId,
    ) -> Optional[datetime]:
        latest: Optional[datetime] = None
        for ticket in tickets:
            for log in ticket.stages:
                if log.to_status != "assigned" or log.assignee_id != user_id:
                    continue
                operated_at = TicketService._ensure_aware_utc(log.operated_at)
                if latest is None or operated_at > latest:
                    latest = operated_at
        return latest

    @staticmethod
    def _ensure_aware_utc(value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    @staticmethod
    async def _update_pending_notify_state(
        tenant_id: PydanticObjectId,
        user_id: PydanticObjectId,
        count: int,
        last_sent: Optional[datetime] = None,
    ):
        sent_at = TicketService._ensure_aware_utc(
            last_sent or datetime.now(timezone.utc)
        )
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
                    if TicketService.can_receive_ws_new_notify(
                        conn.roles, conn.client_type
                    ):
                        continue
                    tenant_id = PydanticObjectId(room_key)
                    user_id = PydanticObjectId(conn.user_id)
                    state = await TicketNotifyState.find_one(
                        {"tenant_id": tenant_id, "user_id": user_id}
                    )
                    if not state or state.pending_notify_count <= 0:
                        continue
                    last_sent = (
                        TicketService._ensure_aware_utc(state.pending_notify_last_sent)
                        if state.pending_notify_last_sent
                        else None
                    )
                    if (
                        last_sent
                        and (now - last_sent).total_seconds()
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
    async def _list_new_notify_users(
        tenant_id: PydanticObjectId,
    ) -> List[User]:
        roles = await Role.find({"permissions": TICKET_NEW_NOTIFY_PERMISSION}).to_list()
        role_codes = [role.code for role in roles]
        query: dict = {"is_active": True}
        if role_codes:
            query["$or"] = [
                {"tenant_id": tenant_id, "roles": {"$in": role_codes}},
                {"is_superuser": True},
            ]
        else:
            query["is_superuser"] = True
        return await User.find(query).to_list()

    # ── 今日统计 ──

    @staticmethod
    async def today_stats(
        user: User,
        tenant_id: Optional[PydanticObjectId] = None,
        tz_name: str = "Asia/Shanghai",
    ) -> TicketTodayStats:
        tid = tenant_id if user.is_superuser else user.tenant_id
        context, ticket_scope_filter = await TicketService.build_ticket_scope_filter(
            user,
            tid,
        )
        tz = ZoneInfo(tz_name)
        now_utc = datetime.utcnow()
        now_local = now_utc.replace(tzinfo=timezone.utc).astimezone(tz)
        today_start_local = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
        today_start_utc = today_start_local.astimezone(timezone.utc).replace(
            tzinfo=None
        )

        filt = DataScopeService.and_filters(
            ticket_scope_filter,
            {"created_at": {"$gte": today_start_utc}},
        )

        usage_filter: dict[str, Any] = {"used_at": {"$gte": today_start_utc}}
        if tid:
            usage_filter["tenant_id"] = tid
        if context.is_superuser and tid is None:
            pass
        elif DATA_SCOPE_TENANT in context.effective_data_scopes:
            pass
        else:
            usage_user_ids: list[PydanticObjectId] = []
            if DATA_SCOPE_SELF in context.effective_data_scopes and context.user_id:
                usage_user_ids.append(context.user_id)
            if DATA_SCOPE_TEAM in context.effective_data_scopes:
                usage_user_ids.extend(context.team_member_user_ids)
            usage_user_ids = TicketService._dedupe_object_ids(usage_user_ids)
            if usage_user_ids:
                usage_filter["user_id"] = {"$in": usage_user_ids}
            else:
                usage_filter["user_id"] = {"$in": []}

        diagnostic_used = await DiagnosticUsageRecord.find(usage_filter).count()
        pipeline = [
            {"$match": filt},
            {
                "$addFields": {
                    "_first_status": {"$arrayElemAt": ["$stages.to_status", 0]},
                    "_is_escalated": {
                        "$gt": [
                            {
                                "$size": {
                                    "$filter": {
                                        "input": "$stages",
                                        "as": "stage",
                                        "cond": {
                                            "$and": [
                                                {
                                                    "$eq": [
                                                        "$$stage.from_status",
                                                        "sh_processing",
                                                    ]
                                                },
                                                {
                                                    "$eq": [
                                                        "$$stage.to_status",
                                                        "pending",
                                                    ]
                                                },
                                            ]
                                        },
                                    }
                                }
                            },
                            0,
                        ]
                    },
                    "_cancelled_at": TicketService._last_cancelled_operated_at_expr(),
                    "_last_stage_at": {"$arrayElemAt": ["$stages.operated_at", -1]},
                }
            },
            {
                "$project": {
                    "_self_handling": {
                        "$cond": [{"$eq": ["$_first_status", "sh_processing"]}, 1, 0]
                    },
                    "_direct_help": {
                        "$cond": [{"$eq": ["$_first_status", "pending"]}, 1, 0]
                    },
                    "_escalated": {"$cond": ["$_is_escalated", 1, 0]},
                    "_processing_seconds": {
                        "$max": [
                            0,
                            {
                                "$switch": {
                                    "branches": [
                                        {
                                            "case": {"$ne": ["$completed_at", None]},
                                            "then": {
                                                "$dateDiff": {
                                                    "startDate": "$created_at",
                                                    "endDate": "$completed_at",
                                                    "unit": "second",
                                                }
                                            },
                                        },
                                        {
                                            "case": {"$eq": ["$status", "cancelled"]},
                                            "then": {
                                                "$dateDiff": {
                                                    "startDate": "$created_at",
                                                    "endDate": {
                                                        "$ifNull": [
                                                            "$_cancelled_at",
                                                            {
                                                                "$ifNull": [
                                                                    "$_last_stage_at",
                                                                    now_utc,
                                                                ]
                                                            },
                                                        ]
                                                    },
                                                    "unit": "second",
                                                }
                                            },
                                        },
                                        {
                                            "case": {
                                                "$and": [
                                                    {"$ne": ["$status", "sh_resolved"]},
                                                    {"$ne": ["$status", "completed"]},
                                                    {"$ne": ["$status", "cancelled"]},
                                                ]
                                            },
                                            "then": {
                                                "$dateDiff": {
                                                    "startDate": "$created_at",
                                                    "endDate": now_utc,
                                                    "unit": "second",
                                                }
                                            },
                                        },
                                    ],
                                    "default": 0,
                                }
                            },
                        ]
                    },
                }
            },
            {
                "$group": {
                    "_id": None,
                    "total_processing_seconds": {
                        "$sum": {"$toInt": "$_processing_seconds"}
                    },
                    "self_handling_count": {"$sum": "$_self_handling"},
                    "direct_help_count": {"$sum": "$_direct_help"},
                    "escalated_count": {"$sum": "$_escalated"},
                }
            },
        ]
        rows = await Ticket.aggregate(pipeline).to_list()
        row = rows[0] if rows else {}
        total_seconds = int(row.get("total_processing_seconds", 0))
        self_handling = int(row.get("self_handling_count", 0))
        direct_help = int(row.get("direct_help_count", 0))
        escalated = int(row.get("escalated_count", 0))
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
        user: User,
        tenant_id: Optional[PydanticObjectId] = None,
        tz_name: str = "Asia/Shanghai",
    ) -> TicketDashboardStats:
        tid = tenant_id if user.is_superuser else user.tenant_id
        _, ticket_scope_filter = await TicketService.build_ticket_scope_filter(user, tid)

        tz = ZoneInfo(tz_name)
        now_utc = datetime.utcnow()
        now_local = now_utc.replace(tzinfo=timezone.utc).astimezone(tz)
        today_start_local = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
        today_start_utc = today_start_local.astimezone(timezone.utc).replace(
            tzinfo=None
        )

        base_filt = DataScopeService.and_filters(
            ticket_scope_filter,
            {"ticket_type": {"$ne": "self_handling"}},
        )
        grouped_stats = {
            "_id": None,
            "total": {"$sum": 1},
            "pending_count": {
                "$sum": {"$cond": [{"$eq": ["$status", "pending"]}, 1, 0]}
            },
            "returned_count": {
                "$sum": {"$cond": [{"$eq": ["$status", "returned"]}, 1, 0]}
            },
            "assigned_count": {
                "$sum": {"$cond": [{"$eq": ["$status", "assigned"]}, 1, 0]}
            },
            "in_progress_count": {
                "$sum": {"$cond": [{"$eq": ["$status", "in_progress"]}, 1, 0]}
            },
            "completed_count": {
                "$sum": {"$cond": [{"$eq": ["$status", "completed"]}, 1, 0]}
            },
            "cancelled_count": {
                "$sum": {"$cond": [{"$eq": ["$status", "cancelled"]}, 1, 0]}
            },
            "total_processing_seconds": {
                "$sum": {
                    "$cond": [
                        {
                            "$and": [
                                {"$eq": ["$status", "completed"]},
                                {"$ne": ["$completed_at", None]},
                            ]
                        },
                        {
                            "$dateDiff": {
                                "startDate": "$created_at",
                                "endDate": "$completed_at",
                                "unit": "second",
                            }
                        },
                        0,
                    ]
                }
            },
        }
        pipeline = [
            {"$match": base_filt},
            {
                "$addFields": {
                    "_cancelled_at": TicketService._last_cancelled_operated_at_expr()
                }
            },
            {
                "$facet": {
                    "cumulative": [
                        {"$group": grouped_stats},
                    ],
                    "today": [
                        {
                            "$match": {
                                "$expr": {
                                    "$or": [
                                        {"$gte": ["$created_at", today_start_utc]},
                                        {"$gte": ["$completed_at", today_start_utc]},
                                        {
                                            "$and": [
                                                {"$eq": ["$status", "cancelled"]},
                                                {
                                                    "$gte": [
                                                        "$_cancelled_at",
                                                        today_start_utc,
                                                    ]
                                                },
                                            ]
                                        },
                                    ]
                                }
                            }
                        },
                        {"$group": grouped_stats},
                    ],
                }
            },
        ]
        rows = await Ticket.aggregate(pipeline).to_list()
        row = rows[0] if rows else {}
        cumulative_row = (row.get("cumulative") or [{}])[0]
        today_row = (row.get("today") or [{}])[0]

        def _build_period_stats(stats_row: dict) -> TicketPeriodStats:
            total = int(stats_row.get("total", 0))
            pending = int(stats_row.get("pending_count", 0))
            returned = int(stats_row.get("returned_count", 0))
            assigned = int(stats_row.get("assigned_count", 0))
            in_progress = int(stats_row.get("in_progress_count", 0))
            completed = int(stats_row.get("completed_count", 0))
            cancelled = int(stats_row.get("cancelled_count", 0))
            total_seconds = int(stats_row.get("total_processing_seconds", 0))
            total_hours = round(total_seconds / 3600, 1) if total_seconds else 0
            effective = total - cancelled
            completion_rate = (
                round(completed / effective * 100, 1) if effective > 0 else 0
            )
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

        return TicketDashboardStats(
            cumulative=_build_period_stats(cumulative_row),
            today=_build_period_stats(today_row),
        )

    @staticmethod
    async def top_helpers(
        user: User,
        tenant_id: Optional[PydanticObjectId] = None,
        days: int = 7,
        top_n: int = 5,
        tz_name: str = "Asia/Shanghai",
    ) -> TopHelpersResponse:
        tid = tenant_id if user.is_superuser else user.tenant_id
        _, ticket_scope_filter = await TicketService.build_ticket_scope_filter(user, tid)

        tz = ZoneInfo(tz_name)
        now_local = datetime.utcnow().replace(tzinfo=timezone.utc).astimezone(tz)
        start_local = (now_local - timedelta(days=days - 1)).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        start_utc = start_local.astimezone(timezone.utc).replace(tzinfo=None)

        filt = DataScopeService.and_filters(
            ticket_scope_filter,
            {
                "status": {"$in": list(TERMINAL_STATUSES)},
                "created_at": {"$gte": start_utc},
            },
        )
        pipeline = [
            {"$match": filt},
            {
                "$addFields": {
                    "_terminal_main_logs": {
                        "$filter": {
                            "input": {"$reverseArray": "$stages"},
                            "as": "stage",
                            "cond": {
                                "$and": [
                                    {
                                        "$in": [
                                            "$$stage.to_status",
                                            list(TERMINAL_STATUSES),
                                        ]
                                    },
                                    {"$ne": ["$$stage.category_id_main", None]},
                                ]
                            },
                        }
                    }
                }
            },
            {
                "$addFields": {
                    "_main_cat": {
                        "$arrayElemAt": ["$_terminal_main_logs.category_id_main", 0]
                    }
                }
            },
            {"$match": {"_main_cat": {"$ne": None}}},
            {
                "$group": {
                    "_id": {"reporter_id": "$reporter_id", "category_id": "$_main_cat"},
                    "count": {"$sum": 1},
                }
            },
        ]
        grouped = await Ticket.aggregate(pipeline).to_list()
        if not grouped:
            return TopHelpersResponse(items=[])

        cat_ids = list({row["_id"]["category_id"] for row in grouped})
        cats = await DiagnosticCategory.find({"_id": {"$in": cat_ids}}).to_list()
        cat_map = {c.id: c.name for c in cats}

        totals: dict = {}
        breakdown: dict = {}
        for row in grouped:
            reporter = row["_id"]["reporter_id"]
            cat_id = row["_id"]["category_id"]
            count = int(row.get("count", 0))
            cat_name = cat_map.get(cat_id)
            if not cat_name:
                continue
            totals[reporter] = totals.get(reporter, 0) + count
            breakdown.setdefault(reporter, {})[cat_name] = (
                breakdown.get(reporter, {}).get(cat_name, 0) + count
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
        user: User,
        tenant_id: Optional[PydanticObjectId] = None,
        days: int = 7,
        tz_name: str = "Asia/Shanghai",
    ) -> CategoryDistributionResponse:
        tid = tenant_id if user.is_superuser else user.tenant_id
        _, ticket_scope_filter = await TicketService.build_ticket_scope_filter(user, tid)

        tz = ZoneInfo(tz_name)
        now_local = datetime.utcnow().replace(tzinfo=timezone.utc).astimezone(tz)
        start_local = (now_local - timedelta(days=days - 1)).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        start_utc = start_local.astimezone(timezone.utc).replace(tzinfo=None)

        filt = DataScopeService.and_filters(
            ticket_scope_filter,
            {
                "status": {"$in": list(TERMINAL_STATUSES)},
                "created_at": {"$gte": start_utc},
            },
        )
        pipeline = [
            {"$match": filt},
            {
                "$addFields": {
                    "_terminal_logs": {
                        "$filter": {
                            "input": {"$reverseArray": "$stages"},
                            "as": "stage",
                            "cond": {
                                "$in": ["$$stage.to_status", list(TERMINAL_STATUSES)]
                            },
                        }
                    }
                }
            },
            {
                "$addFields": {
                    "_main_cat": {
                        "$arrayElemAt": ["$_terminal_logs.category_id_main", 0]
                    },
                    "_sub_cat": {
                        "$arrayElemAt": ["$_terminal_logs.category_id_sub", 0]
                    },
                }
            },
            {
                "$facet": {
                    "main": [
                        {"$match": {"_main_cat": {"$ne": None}}},
                        {"$group": {"_id": "$_main_cat", "count": {"$sum": 1}}},
                    ],
                    "sub": [
                        {"$match": {"_sub_cat": {"$ne": None}}},
                        {"$group": {"_id": "$_sub_cat", "count": {"$sum": 1}}},
                    ],
                }
            },
        ]
        agg_rows = await Ticket.aggregate(pipeline).to_list()
        agg = agg_rows[0] if agg_rows else {}
        main_counter = {
            row["_id"]: int(row.get("count", 0)) for row in agg.get("main", [])
        }
        sub_counter = {
            row["_id"]: int(row.get("count", 0)) for row in agg.get("sub", [])
        }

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

        for item in items:
            if item.category_id not in cat_map:
                item.category_name = "Unknown"
            for child in item.children:
                if child.category_id not in cat_map:
                    child.category_name = "Unknown"

        return CategoryDistributionResponse(
            main_categories=items,
        )

    @staticmethod
    async def ticket_trend(
        user: User,
        tenant_id: Optional[PydanticObjectId] = None,
        days: int = 7,
        tz_name: str = "Asia/Shanghai",
    ) -> TicketTrendResponse:
        tid = tenant_id if user.is_superuser else user.tenant_id
        _, ticket_scope_filter = await TicketService.build_ticket_scope_filter(user, tid)

        tz = ZoneInfo(tz_name)
        now_local = datetime.utcnow().replace(tzinfo=timezone.utc).astimezone(tz)
        start_local = (now_local - timedelta(days=days - 1)).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        start_utc = start_local.astimezone(timezone.utc).replace(tzinfo=None)

        filt = DataScopeService.and_filters(
            ticket_scope_filter,
            {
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
            },
        )

        date_keys = []
        for i in range(days):
            d = start_local + timedelta(days=i)
            date_keys.append(f"{d.month}/{d.day}")
        pipeline = [
            {"$match": filt},
            {
                "$addFields": {
                    "_cancelled_at": TicketService._last_cancelled_operated_at_expr()
                }
            },
            {
                "$project": {
                    "_created_key": {
                        "$concat": [
                            {
                                "$toString": {
                                    "$month": {
                                        "date": "$created_at",
                                        "timezone": tz_name,
                                    }
                                }
                            },
                            "/",
                            {
                                "$toString": {
                                    "$dayOfMonth": {
                                        "date": "$created_at",
                                        "timezone": tz_name,
                                    }
                                }
                            },
                        ]
                    },
                    "_completed_key": {
                        "$cond": [
                            {"$ne": ["$completed_at", None]},
                            {
                                "$concat": [
                                    {
                                        "$toString": {
                                            "$month": {
                                                "date": "$completed_at",
                                                "timezone": tz_name,
                                            }
                                        }
                                    },
                                    "/",
                                    {
                                        "$toString": {
                                            "$dayOfMonth": {
                                                "date": "$completed_at",
                                                "timezone": tz_name,
                                            }
                                        }
                                    },
                                ]
                            },
                            None,
                        ]
                    },
                    "_cancelled_key": {
                        "$cond": [
                            {
                                "$and": [
                                    {"$eq": ["$status", "cancelled"]},
                                    {"$ne": ["$_cancelled_at", None]},
                                ]
                            },
                            {
                                "$concat": [
                                    {
                                        "$toString": {
                                            "$month": {
                                                "date": "$_cancelled_at",
                                                "timezone": tz_name,
                                            }
                                        }
                                    },
                                    "/",
                                    {
                                        "$toString": {
                                            "$dayOfMonth": {
                                                "date": "$_cancelled_at",
                                                "timezone": tz_name,
                                            }
                                        }
                                    },
                                ]
                            },
                            None,
                        ]
                    },
                }
            },
            {
                "$project": {
                    "_created_arr": {
                        "$cond": [
                            {"$ne": ["$_created_key", None]},
                            ["$_created_key"],
                            [],
                        ]
                    },
                    "_completed_arr": {
                        "$cond": [
                            {"$ne": ["$_completed_key", None]},
                            ["$_completed_key"],
                            [],
                        ]
                    },
                    "_cancelled_arr": {
                        "$cond": [
                            {"$ne": ["$_cancelled_key", None]},
                            ["$_cancelled_key"],
                            [],
                        ]
                    },
                    "_completed_key": 1,
                    "_cancelled_key": 1,
                }
            },
            {
                "$project": {
                    "_active_keys": {
                        "$setUnion": [
                            "$_created_arr",
                            "$_completed_arr",
                            "$_cancelled_arr",
                        ]
                    },
                    "_completed_key": 1,
                    "_cancelled_key": 1,
                }
            },
            {
                "$facet": {
                    "total": [
                        {"$unwind": "$_active_keys"},
                        {"$group": {"_id": "$_active_keys", "count": {"$sum": 1}}},
                    ],
                    "completed": [
                        {"$match": {"_completed_key": {"$ne": None}}},
                        {"$group": {"_id": "$_completed_key", "count": {"$sum": 1}}},
                    ],
                    "cancelled": [
                        {"$match": {"_cancelled_key": {"$ne": None}}},
                        {"$group": {"_id": "$_cancelled_key", "count": {"$sum": 1}}},
                    ],
                }
            },
        ]
        rows = await Ticket.aggregate(pipeline).to_list()
        row = rows[0] if rows else {}
        total_map: dict = {k: 0 for k in date_keys}
        completed_map: dict = {k: 0 for k in date_keys}
        cancelled_map: dict = {k: 0 for k in date_keys}

        for item in row.get("total", []):
            key = item.get("_id")
            if key in total_map:
                total_map[key] = int(item.get("count", 0))
        for item in row.get("completed", []):
            key = item.get("_id")
            if key in completed_map:
                completed_map[key] = int(item.get("count", 0))
        for item in row.get("cancelled", []):
            key = item.get("_id")
            if key in cancelled_map:
                cancelled_map[key] = int(item.get("count", 0))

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
        operator = await User.get(operator_id)
        if not operator or operator.tenant_id != tenant_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="无权分配该工单",
            )
        # operator_permissions = await TicketService.get_user_permissions(operator)
        # await TicketService._validate_managed_scope_assignment(
        #     ticket, operator, operator_permissions, data.assignee_email
        # )

        assignee = await User.find_one(
            {"email": data.assignee_email, "tenant_id": tenant_id}
        )
        if not assignee:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="被分配人邮箱未找到",
            )
        code = _generate_processing_code()
        from_status = ticket.status
        log = _make_log(
            "status_change",
            operator_id,
            from_status=from_status,
            to_status="assigned",
            remark=data.remark,
            assignee_id=assignee.id,
            processing_code=code,
        )
        # 标记退回后再分配，便于通知判断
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
        assignee_id = TicketService._get_current_assignee(ticket)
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
        await TicketService._clear_assignee_collector_pending_notify(
            ticket.tenant_id, assignee_id, ticket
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
        ticket_read = await TicketService.build_ticket_read(ticket)
        message = {
            "event": "ticket_updated",
            "action": action,
            "ticket": ticket_read.model_dump(mode="json"),
        }
        if action in ("create_online_help", "escalate", "cancel", "return"):
            await TicketService._broadcast_scoped_related(
                ticket, message, include_assignee=True
            )
            notify_msg = {**message, "event": "ticket_new_notify"}
            notify_users = await TicketService._list_new_notify_users(ticket.tenant_id)
            for user in notify_users:
                permissions = await TicketService.get_user_permissions(user)
                should_send = await TicketService.can_access_ticket(ticket, user)
                if not should_send:
                    continue
                unread_count = await TicketService._count_unread_new_notify(
                    ticket.tenant_id, user, permissions
                )
                await ticket_websocket_manager.broadcast_to_user_backend_only(
                    ticket.tenant_id,
                    {**notify_msg, "unread_count": unread_count},
                    str(user.id),
                )
        elif action == "assign":
            # 分配 → 后台同步 + 上报人 + 被分配人
            await TicketService._broadcast_scoped_related(
                ticket, message, include_assignee=True
            )
            assignee_id = TicketService._get_current_assignee(ticket)
            if assignee_id:
                assignee = await User.get(assignee_id)
                if assignee and assignee.is_active:
                    # 退回后再分配时，标记退回状态-发送通知给被分配人
                    stages = ticket.stages
                    last_stage = stages[-1] if stages else None
                    should_notify_assignee = getattr(
                        last_stage, "from_status", None
                    ) in {"pending", "returned"}
                    if should_notify_assignee:
                        permissions = await TicketService.get_user_permissions(assignee)
                        pending_count = await TicketService._count_pending_notify(
                            ticket.tenant_id, assignee_id
                        )
                        await TicketService._update_pending_notify_state(
                            ticket.tenant_id, assignee_id, pending_count
                        )
                        if TicketService.can_receive_new_notify(permissions):
                            unread_count = await TicketService._count_unread_new_notify(
                                ticket.tenant_id, assignee, permissions
                            )
                            backend_notify_msg = {
                                **message,
                                "event": "ticket_new_notify",
                                "unread_count": unread_count,
                            }
                            collector_notify_msg = {
                                **message,
                                "event": "ticket_new_notify",
                                "pending_count": pending_count,
                            }
                            await (
                                ticket_websocket_manager.broadcast_to_user_backend_only(
                                    ticket.tenant_id,
                                    backend_notify_msg,
                                    str(assignee_id),
                                )
                            )
                            await ticket_websocket_manager.broadcast_to_user_collector_only(
                                ticket.tenant_id,
                                collector_notify_msg,
                                str(assignee_id),
                            )
                        else:
                            notify_msg = {
                                "event": "ticket_pending_notify",
                                "action": action,
                                "ticket": message["ticket"],
                                "pending_count": pending_count,
                            }
                            await ticket_websocket_manager.broadcast_to_user(
                                ticket.tenant_id, notify_msg, str(assignee_id)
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
            await TicketService._broadcast_scoped_related(
                ticket, message, include_assignee=True
            )
        else:
            # 兜底仅通知相关人员
            include_assignee = action not in ("create", "create_online_help")
            await TicketService._broadcast_scoped_related(
                ticket, message, include_assignee=include_assignee
            )

    @staticmethod
    async def _broadcast_related(
        ticket: Ticket, message: dict = None, include_assignee: bool = False
    ):
        await TicketService._broadcast_scoped_related(
            ticket, message, include_assignee=include_assignee
        )
        return

    # ── 内部工具 ──

    @staticmethod
    async def _broadcast_scoped_related(
        ticket: Ticket, message: dict = None, include_assignee: bool = False
    ):
        if message is None:
            ticket_read = await TicketService.build_ticket_read(ticket)
            message = {
                "event": "ticket_updated",
                "action": "unknown",
                "ticket": ticket_read.model_dump(mode="json"),
            }

        notified_user_ids: set[str] = set()
        tenant_user_ids = {
            conn.user_id
            for room_key, conn in ticket_websocket_manager.iter_connections()
            if room_key == str(ticket.tenant_id)
        }
        candidate_user_ids = [
            PydanticObjectId(user_id)
            for user_id in tenant_user_ids
            if user_id not in notified_user_ids
        ]
        if candidate_user_ids:
            candidate_users = await User.find(
                {
                    "_id": {"$in": candidate_user_ids},
                    "tenant_id": ticket.tenant_id,
                    "is_active": True,
                }
            ).to_list()
            for user in candidate_users:
                user_id_str = str(user.id)
                if user_id_str in notified_user_ids or user.id == ticket.reporter_id:
                    continue
                if not await TicketService.can_access_ticket(ticket, user):
                    continue
                await ticket_websocket_manager.broadcast_to_user(
                    ticket.tenant_id, message, user_id_str
                )
                notified_user_ids.add(user_id_str)

        await ticket_websocket_manager.broadcast_to_user(
            ticket.tenant_id, message, str(ticket.reporter_id)
        )
        notified_user_ids.add(str(ticket.reporter_id))
        if include_assignee:
            assignee_id = TicketService._get_current_assignee(ticket)
            if assignee_id and str(assignee_id) not in notified_user_ids:
                await ticket_websocket_manager.broadcast_to_user(
                    ticket.tenant_id, message, str(assignee_id)
                )

    @staticmethod
    async def _populate_details(items: List[TicketRead]):
        if not items:
            return

        ticket_ids = [item.id for item in items]

        pipeline = [
            {"$match": {"_id": {"$in": ticket_ids}}},
            {
                "$lookup": {
                    "from": User.Settings.name,
                    "let": {"reporter_id": "$reporter_id"},
                    "pipeline": [
                        {
                            "$match": {
                                "$expr": {
                                    "$eq": [
                                        {"$toString": "$_id"},
                                        {"$toString": "$$reporter_id"},
                                    ]
                                }
                            }
                        },
                        {"$project": {"nickname": 1, "email": 1}},
                    ],
                    "as": "reporter_info",
                }
            },
            {"$unwind": {"path": "$reporter_info", "preserveNullAndEmptyArrays": True}},
            {
                "$addFields": {
                    "reporter_nickname": {
                        "$ifNull": [
                            "$reporter_info.nickname",
                            "$reporter_info.email",
                        ]
                    }
                }
            },
            {
                "$lookup": {
                    "from": User.Settings.name,
                    "let": {
                        "assignee_ids": {
                            "$map": {
                                "input": {
                                    "$filter": {
                                        "input": "$stages.assignee_id",
                                        "as": "aid",
                                        "cond": {"$ne": ["$$aid", None]},
                                    }
                                },
                                "as": "aid",
                                "in": {"$toString": "$$aid"},
                            }
                        }
                    },
                    "pipeline": [
                        {
                            "$match": {
                                "$expr": {
                                    "$and": [
                                        {"$ne": ["$_id", None]},
                                        {
                                            "$in": [
                                                {"$toString": "$_id"},
                                                "$$assignee_ids",
                                            ]
                                        },
                                    ]
                                }
                            }
                        },
                        {"$project": {"nickname": 1, "email": 1}},
                    ],
                    "as": "assignee_users",
                }
            },
            {
                "$addFields": {
                    "stages": {
                        "$map": {
                            "input": "$stages",
                            "as": "stage",
                            "in": {
                                "$mergeObjects": [
                                    "$$stage",
                                    {
                                        "assignee_nickname": {
                                            "$let": {
                                                "vars": {
                                                    "assignee": {
                                                        "$arrayElemAt": [
                                                            {
                                                                "$filter": {
                                                                    "input": "$assignee_users",
                                                                    "as": "u",
                                                                    "cond": {
                                                                        "$eq": [
                                                                            {
                                                                                "$toString": "$$u._id"
                                                                            },
                                                                            {
                                                                                "$toString": "$$stage.assignee_id"
                                                                            },
                                                                        ]
                                                                    },
                                                                }
                                                            },
                                                            0,
                                                        ]
                                                    }
                                                },
                                                "in": {
                                                    "$ifNull": [
                                                        "$$assignee.nickname",
                                                        "$$assignee.email",
                                                    ]
                                                },
                                            }
                                        },
                                        "assignee_email": {
                                            "$let": {
                                                "vars": {
                                                    "assignee": {
                                                        "$arrayElemAt": [
                                                            {
                                                                "$filter": {
                                                                    "input": "$assignee_users",
                                                                    "as": "u",
                                                                    "cond": {
                                                                        "$eq": [
                                                                            {
                                                                                "$toString": "$$u._id"
                                                                            },
                                                                            {
                                                                                "$toString": "$$stage.assignee_id"
                                                                            },
                                                                        ]
                                                                    },
                                                                }
                                                            },
                                                            0,
                                                        ]
                                                    }
                                                },
                                                "in": "$$assignee.email",
                                            }
                                        },
                                    },
                                ]
                            },
                        }
                    }
                }
            },
            {
                "$lookup": {
                    "from": DiagnosticCategory.Settings.name,
                    "let": {
                        "cat_ids": {
                            "$map": {
                                "input": {
                                    "$filter": {
                                        "input": {
                                            "$setUnion": [
                                                "$stages.category_id_main",
                                                "$stages.category_id_sub",
                                            ]
                                        },
                                        "as": "cid",
                                        "cond": {"$ne": ["$$cid", None]},
                                    }
                                },
                                "as": "cid",
                                "in": {"$toString": "$$cid"},
                            }
                        }
                    },
                    "pipeline": [
                        {
                            "$match": {
                                "$expr": {
                                    "$in": [
                                        {"$toString": "$_id"},
                                        "$$cat_ids",
                                    ]
                                }
                            }
                        },
                        {"$project": {"name": 1}},
                    ],
                    "as": "categories",
                }
            },
            {
                "$addFields": {
                    "stages": {
                        "$map": {
                            "input": "$stages",
                            "as": "stage",
                            "in": {
                                "$mergeObjects": [
                                    "$$stage",
                                    {
                                        "category_name_main": {
                                            "$let": {
                                                "vars": {
                                                    "category": {
                                                        "$arrayElemAt": [
                                                            {
                                                                "$filter": {
                                                                    "input": "$categories",
                                                                    "as": "c",
                                                                    "cond": {
                                                                        "$eq": [
                                                                            {
                                                                                "$toString": "$$c._id"
                                                                            },
                                                                            {
                                                                                "$toString": "$$stage.category_id_main"
                                                                            },
                                                                        ]
                                                                    },
                                                                }
                                                            },
                                                            0,
                                                        ]
                                                    }
                                                },
                                                "in": {
                                                    "$ifNull": ["$$category.name", None]
                                                },
                                            }
                                        },
                                        "category_name_sub": {
                                            "$let": {
                                                "vars": {
                                                    "category": {
                                                        "$arrayElemAt": [
                                                            {
                                                                "$filter": {
                                                                    "input": "$categories",
                                                                    "as": "c",
                                                                    "cond": {
                                                                        "$eq": [
                                                                            {
                                                                                "$toString": "$$c._id"
                                                                            },
                                                                            {
                                                                                "$toString": "$$stage.category_id_sub"
                                                                            },
                                                                        ]
                                                                    },
                                                                }
                                                            },
                                                            0,
                                                        ]
                                                    }
                                                },
                                                "in": {
                                                    "$ifNull": ["$$category.name", None]
                                                },
                                            }
                                        },
                                    },
                                ]
                            },
                        }
                    },
                }
            },
            {
                "$lookup": {
                    "from": DiagnosticProblem.Settings.name,
                    "let": {
                        "prob_ids": {
                            "$map": {
                                "input": {
                                    "$filter": {
                                        "input": "$stages.problem_id",
                                        "as": "pid",
                                        "cond": {"$ne": ["$$pid", None]},
                                    }
                                },
                                "as": "pid",
                                "in": {"$toString": "$$pid"},
                            }
                        }
                    },
                    "pipeline": [
                        {
                            "$match": {
                                "$expr": {
                                    "$and": [
                                        {"$ne": ["$_id", None]},
                                        {
                                            "$in": [
                                                {"$toString": "$_id"},
                                                "$$prob_ids",
                                            ]
                                        },
                                    ]
                                }
                            }
                        },
                        {"$project": {"title": 1, "error_code": 1}},
                    ],
                    "as": "problems",
                }
            },
            {
                "$addFields": {
                    "stages": {
                        "$map": {
                            "input": "$stages",
                            "as": "stage",
                            "in": {
                                "$mergeObjects": [
                                    "$$stage",
                                    {
                                        "problem_title": {
                                            "$let": {
                                                "vars": {
                                                    "problem": {
                                                        "$arrayElemAt": [
                                                            {
                                                                "$filter": {
                                                                    "input": "$problems",
                                                                    "as": "p",
                                                                    "cond": {
                                                                        "$eq": [
                                                                            {
                                                                                "$toString": "$$p._id"
                                                                            },
                                                                            {
                                                                                "$toString": "$$stage.problem_id"
                                                                            },
                                                                        ]
                                                                    },
                                                                }
                                                            },
                                                            0,
                                                        ]
                                                    }
                                                },
                                                "in": {
                                                    "$ifNull": ["$$problem.title", None]
                                                },
                                            }
                                        },
                                        "problem_error_code": {
                                            "$let": {
                                                "vars": {
                                                    "problem": {
                                                        "$arrayElemAt": [
                                                            {
                                                                "$filter": {
                                                                    "input": "$problems",
                                                                    "as": "p",
                                                                    "cond": {
                                                                        "$eq": [
                                                                            {
                                                                                "$toString": "$$p._id"
                                                                            },
                                                                            {
                                                                                "$toString": "$$stage.problem_id"
                                                                            },
                                                                        ]
                                                                    },
                                                                }
                                                            },
                                                            0,
                                                        ]
                                                    }
                                                },
                                                "in": {
                                                    "$ifNull": [
                                                        "$$problem.error_code",
                                                        None,
                                                    ]
                                                },
                                            }
                                        },
                                    },
                                ]
                            },
                        }
                    },
                }
            },
            {
                "$lookup": {
                    "from": User.Settings.name,
                    "let": {
                        "op_ids": {
                            "$map": {
                                "input": {
                                    "$filter": {
                                        "input": "$stages.operator_id",
                                        "as": "oid",
                                        "cond": {"$ne": ["$$oid", None]},
                                    }
                                },
                                "as": "oid",
                                "in": {"$toString": "$$oid"},
                            }
                        }
                    },
                    "pipeline": [
                        {
                            "$match": {
                                "$expr": {
                                    "$and": [
                                        {"$ne": ["$_id", None]},
                                        {
                                            "$in": [
                                                {"$toString": "$_id"},
                                                "$$op_ids",
                                            ]
                                        },
                                    ]
                                }
                            }
                        },
                        {"$project": {"nickname": 1, "email": 1}},
                    ],
                    "as": "operators",
                }
            },
            {
                "$addFields": {
                    "stages": {
                        "$map": {
                            "input": "$stages",
                            "as": "stage",
                            "in": {
                                "$mergeObjects": [
                                    "$$stage",
                                    {
                                        "operator_nickname": {
                                            "$let": {
                                                "vars": {
                                                    "operator": {
                                                        "$arrayElemAt": [
                                                            {
                                                                "$filter": {
                                                                    "input": "$operators",
                                                                    "as": "op",
                                                                    "cond": {
                                                                        "$eq": [
                                                                            {
                                                                                "$toString": "$$op._id"
                                                                            },
                                                                            {
                                                                                "$toString": "$$stage.operator_id"
                                                                            },
                                                                        ]
                                                                    },
                                                                }
                                                            },
                                                            0,
                                                        ]
                                                    }
                                                },
                                                "in": {
                                                    "$ifNull": [
                                                        "$$operator.nickname",
                                                        "$$operator.email",
                                                    ]
                                                },
                                            }
                                        }
                                    },
                                ]
                            },
                        }
                    },
                }
            },
            {
                "$project": {
                    "reporter_info": 0,
                    "assignee_users": 0,
                    "categories": 0,
                    "problems": 0,
                    "operators": 0,
                }
            },
        ]

        results = await Ticket.aggregate(pipeline).to_list()
        result_map = {r["_id"]: r for r in results}

        for item in items:
            if item.id in result_map:
                result = result_map[item.id]
                item.reporter_nickname = result.get("reporter_nickname")
                for i, log in enumerate(item.stages):
                    if i < len(result["stages"]):
                        result_stage = result["stages"][i]
                        log.assignee_nickname = result_stage.get("assignee_nickname")
                        log.assignee_email = result_stage.get("assignee_email")
                        log.operator_nickname = result_stage.get("operator_nickname")
                        log.category_name_main = result_stage.get("category_name_main")
                        log.category_name_sub = result_stage.get("category_name_sub")
                        log.problem_title = result_stage.get("problem_title")
                        log.problem_error_code = result_stage.get("problem_error_code")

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
    def _current_assignee_expr() -> dict:
        return {
            "$let": {
                "vars": {
                    "assignee_logs": {
                        "$filter": {
                            "input": {"$reverseArray": "$stages"},
                            "as": "stage",
                            "cond": {"$ne": ["$$stage.assignee_id", None]},
                        }
                    }
                },
                "in": {"$arrayElemAt": ["$$assignee_logs.assignee_id", 0]},
            }
        }

    @staticmethod
    def _last_cancelled_operated_at_expr() -> dict:
        return {
            "$let": {
                "vars": {
                    "cancel_logs": {
                        "$filter": {
                            "input": {"$reverseArray": "$stages"},
                            "as": "stage",
                            "cond": {
                                "$and": [
                                    {"$eq": ["$$stage.action", "status_change"]},
                                    {"$eq": ["$$stage.to_status", "cancelled"]},
                                ]
                            },
                        }
                    }
                },
                "in": {"$arrayElemAt": ["$$cancel_logs.operated_at", 0]},
            }
        }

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
