from typing import List, Optional, Any
from fastapi import HTTPException, status
from beanie import PydanticObjectId
from pathlib import Path
import tempfile
import re
from app.models.task import (
    Task,
    normalize_task_usage_type,
)
from app.models.data_collection_stats import TaskStats
from app.models.project import Project
from app.models.scene import Scene
from app.models.task_gt import TaskGT
from app.models.user import User
from app.models.data import Data
from app.models.sub_task import SubTask
from app.models.task_close_notify import TaskCloseNotify
from app.models.tos_config import TOSConfig
from app.core.websocket_manager import ticket_websocket_manager
from app.schemas.response import PaginationModel
from app.services.data_scope_service import DataScopeService
from app.services.sub_task_service import SubTaskService
from app.services.data_stats_service import DataStatsService
from app.services.task_stats_service import TaskStatsService
from app.services.tag_service import TagService
from app.services.storage_service import StorageService
from app.services.tos_config_service import TOSConfigService
from app.schemas.task_schema import (
    TaskCreate,
    TaskVideoDirectUploadPrepareRead,
    TaskRead,
    TaskUpdate,
    TaskTinyOut,
    TaskUnlistedPageItem,
    UploadConfigTinyRead,
)
from app.schemas.task_gt_schema import TaskGTRead
from datetime import datetime, date, time, timedelta, timezone
from app.core.logging_config import logger
import pandas as pd
import asyncio
import io
import json
from app.core.translate import translate_text
import numpy as np
from app.utils.utc_util import today_local_date
from app.utils.keyword_regex import build_keyword_regex
from app.utils.mongo_query import prefix_query_fields
from pymongo.errors import DuplicateKeyError

TEAM_LEADER_ROLE = "team_leader"


class TaskService:
    TASK_VIDEO_DIRECT_UPLOAD_MAX_SIZE = 1024 * 1024 * 1024
    TASK_VIDEO_DIRECT_UPLOAD_CONTENT_TYPE = "video/mp4"
    TASK_GT_STATUS_VALUES = {"no_gt", "has_gt", "gt_updated"}
    TASK_FILTER_STATUS_NOT_DISPATCHED = "not_dispatched"
    TASK_FILTER_STATUS_UNSCHEDULED = "unscheduled"
    TASK_FILTER_STATUS_SCHEDULING = "scheduling"
    TASK_FILTER_STATUS_PENDING = "pending"
    TASK_FILTER_STATUS_IN_PROGRESS = "in_progress"
    TASK_FILTER_STATUS_COMPLETE = "complete"
    TASK_FILTER_STATUS_UNCOMPLETE = "uncomplete"
    TASK_FILTER_STATUS_CLOSED = "closed"
    TASK_FILTER_STATUS_ALIASES = {
        "not_dispatched": TASK_FILTER_STATUS_NOT_DISPATCHED,
        "unscheduled": TASK_FILTER_STATUS_UNSCHEDULED,
        "scheduling": TASK_FILTER_STATUS_SCHEDULING,
        "pending": TASK_FILTER_STATUS_PENDING,
        "in_progress": TASK_FILTER_STATUS_IN_PROGRESS,
        "complete": TASK_FILTER_STATUS_COMPLETE,
        "uncomplete": TASK_FILTER_STATUS_UNCOMPLETE,
        "closed": TASK_FILTER_STATUS_CLOSED,
        "COMPLETE": TASK_FILTER_STATUS_COMPLETE,
        "UNCOMPLETE": TASK_FILTER_STATUS_UNCOMPLETE,
        "CLOSE": TASK_FILTER_STATUS_CLOSED,
    }
    TASK_FILTER_STATUS_VALUES = {
        TASK_FILTER_STATUS_NOT_DISPATCHED,
        TASK_FILTER_STATUS_UNSCHEDULED,
        TASK_FILTER_STATUS_SCHEDULING,
        TASK_FILTER_STATUS_PENDING,
        TASK_FILTER_STATUS_IN_PROGRESS,
        TASK_FILTER_STATUS_COMPLETE,
        TASK_FILTER_STATUS_UNCOMPLETE,
        TASK_FILTER_STATUS_CLOSED,
    }
    TASK_PIPELINE_STATUS_NOT_STARTED = "not_started"
    TASK_PIPELINE_STATUS_QUEUED = "queued"
    TASK_PIPELINE_STATUS_RUNNING = "running"
    TASK_PIPELINE_STATUS_FAILED = "failed"
    TASK_PIPELINE_STATUS_COMPLETED = "completed"
    TASK_PIPELINE_STATUS_VALUES = {
        TASK_PIPELINE_STATUS_NOT_STARTED,
        TASK_PIPELINE_STATUS_QUEUED,
        TASK_PIPELINE_STATUS_RUNNING,
        TASK_PIPELINE_STATUS_FAILED,
        TASK_PIPELINE_STATUS_COMPLETED,
    }

    @staticmethod
    def _to_current_gt_read(current_gt_doc: Optional[TaskGT]) -> Optional[TaskGTRead]:
        if current_gt_doc is None:
            return None
        read = TaskGTRead.model_validate(current_gt_doc)
        read.is_current = True
        return read

    @staticmethod
    async def _list_task_close_collector_emails(
        task_id: PydanticObjectId,
    ) -> List[str]:
        docs = (
            await SubTask.get_motor_collection()
            .find(
                {
                    "task_id": task_id,
                    "status": {"$ne": "DELETE"},
                    "user": {"$type": "string"},
                },
                {"user": 1},
            )
            .to_list(length=None)
        )
        emails: List[str] = []
        seen: set[str] = set()
        for doc in docs:
            user_email = doc.get("user") if isinstance(doc, dict) else None
            if not user_email:
                continue
            email = str(user_email).strip()
            if not email or email in seen:
                continue
            seen.add(email)
            emails.append(email)
        return emails

    @staticmethod
    async def _collect_task_close_recipient_sources(
        task: Task,
    ) -> dict[str, dict[str, bool]]:
        recipients: dict[str, dict[str, bool]] = {}
        for email in task.assigned_supervisor_emails or []:
            normalized = str(email).strip()
            if not normalized:
                continue
            recipients.setdefault(
                normalized,
                {"from_supervisor": False, "from_collector": False},
            )["from_supervisor"] = True
        for email in await TaskService._list_task_close_collector_emails(task.id):
            recipients.setdefault(
                email,
                {"from_supervisor": False, "from_collector": False},
            )["from_collector"] = True
        return recipients

    @staticmethod
    async def _resolve_task_close_users(
        tenant_id: PydanticObjectId,
        recipient_sources: dict[str, dict[str, bool]],
    ) -> List[dict[str, Any]]:
        emails = list(recipient_sources.keys())
        if not emails:
            return []
        users = await User.find(
            {
                "tenant_id": tenant_id,
                "email": {"$in": emails},
                "is_active": True,
            }
        ).to_list()
        recipients: List[dict[str, Any]] = []
        resolved_emails = set()
        for user in users:
            email = str(getattr(user, "email", "") or "").strip()
            if not email:
                continue
            resolved_emails.add(email)
            recipient = recipient_sources.get(email)
            if not recipient:
                continue
            recipients.append(
                {
                    "user_id": str(user.id),
                    "email": email,
                    "from_supervisor": bool(recipient.get("from_supervisor")),
                    "from_collector": bool(recipient.get("from_collector")),
                }
            )
        missing_emails = [email for email in emails if email not in resolved_emails]
        if missing_emails:
            logger.warning(
                "任务关闭通知存在未匹配用户 tenant_id={} emails={}",
                tenant_id,
                missing_emails,
            )
        return recipients

    @staticmethod
    def _build_task_closed_ws_message(task_read: TaskRead) -> dict[str, Any]:
        return {
            "event": "task_updated",
            "action": "close",
            "task_closed": True,
            "task": task_read.model_dump(mode="json"),
        }

    @staticmethod
    async def _upsert_task_close_notify_record(
        tenant_id: PydanticObjectId,
        user_id: PydanticObjectId,
        client_type: str,
        task_id: PydanticObjectId,
        message: dict[str, Any],
    ):
        now = datetime.now(timezone.utc)
        record = await TaskCloseNotify.find_one(
            {
                "tenant_id": tenant_id,
                "user_id": user_id,
                "client_type": client_type,
                "task_id": task_id,
                "event": "task_updated",
                "action": "close",
                "is_sent": False,
            }
        )
        if record:
            await record.set({"message": message, "updated_at": now})
            return
        await TaskCloseNotify(
            tenant_id=tenant_id,
            user_id=user_id,
            client_type=client_type,
            task_id=task_id,
            message=message,
            updated_at=now,
        ).insert()

    @staticmethod
    async def _mark_task_close_notify_sent(record_id: PydanticObjectId):
        now = datetime.now(timezone.utc)
        record = await TaskCloseNotify.get(record_id)
        if not record:
            return
        await record.set({"is_sent": True, "sent_at": now, "updated_at": now})

    @staticmethod
    async def _dispatch_task_close_message(
        tenant_id: PydanticObjectId,
        user_id: str,
        client_type: str,
        task_id: PydanticObjectId,
        message: dict[str, Any],
    ):
        user_object_id = PydanticObjectId(user_id)
        if not ticket_websocket_manager.has_user_connection(
            tenant_id,
            user_id,
            client_type,
        ):
            await TaskService._upsert_task_close_notify_record(
                tenant_id,
                user_object_id,
                client_type,
                task_id,
                message,
            )
            return
        if client_type == "backend":
            result = await ticket_websocket_manager.broadcast_to_user_backend_only(
                tenant_id,
                message,
                user_id,
            )
        else:
            result = await ticket_websocket_manager.broadcast_to_user_collector_only(
                tenant_id,
                message,
                user_id,
            )
        if result.sent > 0:
            pending = await TaskCloseNotify.find_one(
                {
                    "tenant_id": tenant_id,
                    "user_id": user_object_id,
                    "client_type": client_type,
                    "task_id": task_id,
                    "event": "task_updated",
                    "action": "close",
                    "is_sent": False,
                }
            )
            if pending:
                await TaskService._mark_task_close_notify_sent(pending.id)
            return
        await TaskService._upsert_task_close_notify_record(
            tenant_id,
            user_object_id,
            client_type,
            task_id,
            message,
        )

    @staticmethod
    async def _dispatch_task_closed_notifications(
        tenant_id: PydanticObjectId,
        task_id: PydanticObjectId,
        recipients: List[dict[str, Any]],
        message: dict[str, Any],
    ):
        for recipient in recipients:
            user_id = recipient["user_id"]
            await TaskService._dispatch_task_close_message(
                tenant_id,
                user_id,
                "collector",
                task_id,
                message,
            )
            if recipient.get("from_supervisor"):
                await TaskService._dispatch_task_close_message(
                    tenant_id,
                    user_id,
                    "backend",
                    task_id,
                    message,
                )

    @staticmethod
    async def build_task_close_replay_messages(
        tenant_id: PydanticObjectId,
        user_id: PydanticObjectId,
        client_type: str,
    ) -> List[dict[str, Any]]:
        records = (
            await TaskCloseNotify.find(
                {
                    "tenant_id": tenant_id,
                    "user_id": user_id,
                    "client_type": client_type,
                    "is_sent": False,
                }
            )
            .sort([("created_at", 1)])
            .to_list()
        )
        return [record.message for record in records]

    @staticmethod
    async def mark_task_close_replay_message_sent(
        tenant_id: PydanticObjectId,
        user_id: PydanticObjectId,
        client_type: str,
        task_id: PydanticObjectId,
    ):
        record = await TaskCloseNotify.find_one(
            {
                "tenant_id": tenant_id,
                "user_id": user_id,
                "client_type": client_type,
                "task_id": task_id,
                "event": "task_updated",
                "action": "close",
                "is_sent": False,
            }
        )
        if not record:
            return
        await TaskService._mark_task_close_notify_sent(record.id)

    @staticmethod
    async def _resolve_upload_configs(
        tenant_id: PydanticObjectId,
        upload_config_ids: Optional[List[PydanticObjectId]],
    ) -> Optional[List[PydanticObjectId]]:
        if upload_config_ids is None:
            return None
        normalized_ids = list(
            dict.fromkeys(str(config_id) for config_id in upload_config_ids)
        )
        if not normalized_ids:
            return None
        object_ids = [PydanticObjectId(config_id) for config_id in normalized_ids]
        configs = await TOSConfig.find(
            {
                "tenant_id": tenant_id,
                "status": {"$ne": "DELETE"},
                "_id": {"$in": object_ids},
            }
        ).to_list()
        found_ids = {str(config.id) for config in configs}
        missing_ids = [
            config_id for config_id in normalized_ids if config_id not in found_ids
        ]
        if missing_ids:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"上传配置不存在或不属于当前组织: {', '.join(missing_ids)}",
            )
        return object_ids

    @staticmethod
    async def _get_upload_config_payloads(
        tenant_id: PydanticObjectId,
        upload_config_ids: Optional[List[PydanticObjectId]],
    ) -> tuple[Optional[List[str]], Optional[List[dict[str, Any]]]]:
        if not upload_config_ids:
            return None, None
        docs = await TOSConfig.find(
            {
                "tenant_id": tenant_id,
                "_id": {"$in": list(upload_config_ids)},
            }
        ).to_list()
        by_id = {str(doc.id): doc for doc in docs}
        names: List[str] = []
        items: List[dict[str, Any]] = []
        for config_id in upload_config_ids:
            key = str(config_id)
            doc = by_id.get(key)
            if doc:
                config_name = TOSConfigService._fallback_config_name(doc)
                is_valid = getattr(doc, "status", None) != "DELETE"
                display_name = (
                    f"{config_name}（已失效）" if not is_valid else config_name
                )
                names.append(display_name)
                items.append(
                    UploadConfigTinyRead(
                        id=doc.id,
                        name=display_name,
                        storage_type=TOSConfigService._normalize_storage_type(
                            getattr(doc, "storage_type", None)
                        ),
                        is_default=bool(getattr(doc, "is_default", False)) and is_valid,
                    ).model_dump()
                )
                continue
            display_name = f"{key}（已失效）"
            names.append(display_name)
            items.append(
                UploadConfigTinyRead(
                    id=PydanticObjectId(key),
                    name=display_name,
                    storage_type="UNKNOWN",
                    is_default=False,
                ).model_dump()
            )
        return names, items or None

    @staticmethod
    async def _get_supervisor_map(emails: List[str]) -> dict[str, User]:
        if not emails:
            return {}
        leaders = await User.find({"email": {"$in": list(set(emails))}}).to_list()
        return {u.email: u for u in leaders}

    @staticmethod
    def _build_assigned_supervisor_payloads(
        emails: List[str], supervisor_map: dict[str, User]
    ) -> tuple[Optional[List[str]], Optional[List[dict[str, str]]]]:
        if not emails:
            return None, None
        names: List[str] = []
        supervisors: List[dict[str, str]] = []
        for email in emails:
            user = supervisor_map.get(email)
            name = (user.nickname or email) if user else email
            names.append(name)
            supervisors.append({"email": email, "name": name})
        return names, supervisors

    @staticmethod
    def _is_team_leader_user(user: Optional[User]) -> bool:
        if not user:
            return False
        user_roles = set(getattr(user, "roles", []) or [])
        return TEAM_LEADER_ROLE in user_roles

    @staticmethod
    def _normalize_out_task_id(out_task_id: Optional[str]) -> Optional[str]:
        if out_task_id is None:
            return None
        normalized = str(out_task_id).strip()
        return normalized or None

    @staticmethod
    async def _resolve_supervisor_emails(
        emails: List[str],
        tenant_id: Optional[PydanticObjectId] = None,
    ) -> List[str]:
        validated = []
        for email in emails:
            query: dict = {"email": email}
            if tenant_id is not None:
                query["tenant_id"] = tenant_id
            user = await User.find_one(query)
            if not user:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"用户 {email} 不存在",
                )
            if not TaskService._is_team_leader_user(user):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"用户 {email} 不是督导员",
                )
            validated.append(email)
        return validated

    @staticmethod
    def _task_status(base_status: str, data_count: int, pass_count: int) -> str:
        if base_status != "NORMAL":
            return base_status
        return "UNCOMPLETE" if pass_count < data_count else "COMPLETE"

    @staticmethod
    def _normalize_task_filter_statuses(
        values: Optional[List[str]],
    ) -> Optional[set[str]]:
        if not values:
            return None
        normalized: set[str] = set()
        invalid_values: List[str] = []
        for value in values:
            if value is None:
                continue
            text = str(value).strip()
            if not text:
                continue
            mapped = TaskService.TASK_FILTER_STATUS_ALIASES.get(text, text.lower())
            if mapped in TaskService.TASK_FILTER_STATUS_VALUES:
                normalized.add(mapped)
            else:
                invalid_values.append(text)
        if invalid_values:
            allowed = ", ".join(sorted(TaskService.TASK_FILTER_STATUS_VALUES))
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    "task_statuses 包含非法值: "
                    f"{', '.join(invalid_values)}; 可选值: {allowed}"
                ),
            )
        return normalized or None

    @staticmethod
    def _normalize_gt_status(value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        normalized = str(value).strip()
        if not normalized:
            return None
        if normalized not in TaskService.TASK_GT_STATUS_VALUES:
            allowed = ", ".join(sorted(TaskService.TASK_GT_STATUS_VALUES))
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"gt_status 非法: {normalized}; 可选值: {allowed}",
            )
        return normalized

    @staticmethod
    def _normalize_pipeline_status(value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        normalized = str(value).strip()
        if not normalized:
            return None
        if normalized not in TaskService.TASK_PIPELINE_STATUS_VALUES:
            allowed = ", ".join(sorted(TaskService.TASK_PIPELINE_STATUS_VALUES))
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"pipeline_status 非法: {normalized}; 可选值: {allowed}",
            )
        return normalized

    @staticmethod
    def _resolve_pipeline_status(doc: dict[str, Any]) -> Optional[str]:
        gt_status = doc.get("gt_status")
        gt_id = doc.get("gt_id")
        if gt_status == "no_gt" or gt_id is None:
            return None

        claimed_count = int(doc.get("pipeline_claimed_count") or 0)
        failed_count = int(doc.get("pipeline_failed_count") or 0)
        dead_letter_count = int(doc.get("pipeline_dead_letter_count") or 0)
        unlabeled_count = int(doc.get("pipeline_unlabeled_count") or 0)
        auto_count = int(doc.get("pipeline_auto_count") or 0)
        unverified_count = int(doc.get("pipeline_unverified_count") or 0)
        pass_count = int(doc.get("pipeline_pass_count") or 0)
        reject_count = int(doc.get("pipeline_reject_count") or 0)
        stale_count = int(doc.get("pipeline_stale_count") or 0)
        total_count = int(doc.get("pipeline_total_count") or 0)

        if claimed_count > 0:
            return TaskService.TASK_PIPELINE_STATUS_RUNNING
        if failed_count > 0 or dead_letter_count > 0:
            return TaskService.TASK_PIPELINE_STATUS_FAILED
        if stale_count > 0:
            return TaskService.TASK_PIPELINE_STATUS_QUEUED
        if unlabeled_count > 0:
            if (
                auto_count > 0
                or unverified_count > 0
                or pass_count > 0
                or reject_count > 0
            ):
                return TaskService.TASK_PIPELINE_STATUS_QUEUED
            return TaskService.TASK_PIPELINE_STATUS_NOT_STARTED
        if total_count > 0:
            return TaskService.TASK_PIPELINE_STATUS_COMPLETED
        return None

    @staticmethod
    def _calc_rate_percent(pass_count: int, total_count: int) -> float:
        if not total_count:
            return 0.0
        return (pass_count / total_count) * 100

    @staticmethod
    def _matches_range(
        value: Optional[float],
        min_value: Optional[float],
        max_value: Optional[float],
    ) -> bool:
        if value is None:
            return False
        if min_value is not None and value < min_value:
            return False
        if max_value is not None and value > max_value:
            return False
        return True

    @staticmethod
    def _normalize_local_date(value: Optional[Any]) -> Optional[date]:
        if value is None:
            return None
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        return None

    @staticmethod
    def _calc_display_status(
        *,
        base_status: str,
        dispatch_status: Optional[str],
        data_count: int,
        current_data_count: int,
        completed_count: int,
        scheduled_target_count: int,
        earliest_subtask_start_date: Optional[date],
        is_overdue: bool,
        today: date,
    ) -> str:
        earliest_subtask_start_date = TaskService._normalize_local_date(
            earliest_subtask_start_date
        )
        if base_status == "CLOSE":
            return TaskService.TASK_FILTER_STATUS_CLOSED
        if completed_count >= data_count:
            return TaskService.TASK_FILTER_STATUS_COMPLETE
        if is_overdue:
            return TaskService.TASK_FILTER_STATUS_UNCOMPLETE
        if dispatch_status != "dispatched":
            return TaskService.TASK_FILTER_STATUS_NOT_DISPATCHED
        if scheduled_target_count <= 0:
            return TaskService.TASK_FILTER_STATUS_UNSCHEDULED
        if scheduled_target_count < data_count:
            if earliest_subtask_start_date and earliest_subtask_start_date <= today:
                return TaskService.TASK_FILTER_STATUS_IN_PROGRESS
            return TaskService.TASK_FILTER_STATUS_SCHEDULING
        if earliest_subtask_start_date and earliest_subtask_start_date > today:
            return TaskService.TASK_FILTER_STATUS_PENDING
        if current_data_count > 0:
            return TaskService.TASK_FILTER_STATUS_IN_PROGRESS
        return TaskService.TASK_FILTER_STATUS_PENDING

    @staticmethod
    def _matches_task_filter_statuses(
        doc: dict[str, Any], statuses: Optional[set[str]]
    ) -> bool:
        if not statuses:
            return True
        display_status = doc.get("display_status")
        return bool(display_status and display_status in statuses)

    @staticmethod
    def _matches_task_pipeline_status(
        doc: dict[str, Any], pipeline_status: Optional[str]
    ) -> bool:
        if not pipeline_status:
            return True
        resolved_pipeline_status = (
            doc.get("pipeline_status")
            if "pipeline_status" in doc
            else TaskService._resolve_pipeline_status(doc)
        )
        return resolved_pipeline_status == pipeline_status

    @staticmethod
    def _build_task_pipeline_status_filter_stages(
        pipeline_status: Optional[str],
    ) -> list[dict[str, Any]]:
        if not pipeline_status:
            return []

        has_gt_expr: dict[str, Any] = {
            "$and": [
                {"$ne": ["$gt_id", None]},
                {"$ne": [{"$ifNull": ["$gt_status", "no_gt"]}, "no_gt"]},
            ]
        }
        any_result_expr: dict[str, Any] = {
            "$or": [
                {"$gt": ["$_pipeline_auto_count", 0]},
                {"$gt": ["$_pipeline_unverified_count", 0]},
                {"$gt": ["$_pipeline_pass_count", 0]},
                {"$gt": ["$_pipeline_reject_count", 0]},
            ]
        }

        status_expr_map: dict[str, dict[str, Any]] = {
            TaskService.TASK_PIPELINE_STATUS_RUNNING: {
                "$gt": ["$_pipeline_claimed_count", 0]
            },
            TaskService.TASK_PIPELINE_STATUS_FAILED: {
                "$or": [
                    {"$gt": ["$_pipeline_failed_count", 0]},
                    {"$gt": ["$_pipeline_dead_letter_count", 0]},
                ]
            },
            TaskService.TASK_PIPELINE_STATUS_QUEUED: {
                "$or": [
                    {"$gt": ["$_pipeline_stale_count", 0]},
                    {
                        "$and": [
                            {"$gt": ["$_pipeline_unlabeled_count", 0]},
                            {"$lte": ["$_pipeline_claimed_count", 0]},
                            {"$lte": ["$_pipeline_failed_count", 0]},
                            {"$lte": ["$_pipeline_dead_letter_count", 0]},
                            any_result_expr,
                        ]
                    },
                ]
            },
            TaskService.TASK_PIPELINE_STATUS_NOT_STARTED: {
                "$and": [
                    {"$lte": ["$_pipeline_stale_count", 0]},
                    {"$gt": ["$_pipeline_unlabeled_count", 0]},
                    {"$lte": ["$_pipeline_claimed_count", 0]},
                    {"$lte": ["$_pipeline_failed_count", 0]},
                    {"$lte": ["$_pipeline_dead_letter_count", 0]},
                    {"$lte": ["$_pipeline_auto_count", 0]},
                    {"$lte": ["$_pipeline_unverified_count", 0]},
                    {"$lte": ["$_pipeline_pass_count", 0]},
                    {"$lte": ["$_pipeline_reject_count", 0]},
                ]
            },
            TaskService.TASK_PIPELINE_STATUS_COMPLETED: {
                "$and": [
                    {"$gt": ["$_pipeline_total_count", 0]},
                    {"$lte": ["$_pipeline_stale_count", 0]},
                    {"$lte": ["$_pipeline_unlabeled_count", 0]},
                    {"$lte": ["$_pipeline_claimed_count", 0]},
                    {"$lte": ["$_pipeline_failed_count", 0]},
                    {"$lte": ["$_pipeline_dead_letter_count", 0]},
                ]
            },
        }
        status_expr = status_expr_map.get(pipeline_status)
        if status_expr is None:
            return []

        return [
            {
                "$lookup": {
                    "from": "task_stats",
                    "localField": "_id",
                    "foreignField": "task_id",
                    "as": "_task_stats_doc",
                }
            },
            {
                "$unwind": {
                    "path": "$_task_stats_doc",
                    "preserveNullAndEmptyArrays": True,
                }
            },
            {
                "$addFields": {
                    "_pipeline_total_count": {
                        "$ifNull": ["$_task_stats_doc.pipeline_total_count", 0]
                    },
                    "_pipeline_unlabeled_count": {
                        "$ifNull": ["$_task_stats_doc.pipeline_unlabeled_count", 0]
                    },
                    "_pipeline_claimed_count": {
                        "$ifNull": ["$_task_stats_doc.pipeline_claimed_count", 0]
                    },
                    "_pipeline_auto_count": {
                        "$ifNull": ["$_task_stats_doc.pipeline_auto_count", 0]
                    },
                    "_pipeline_failed_count": {
                        "$ifNull": ["$_task_stats_doc.pipeline_failed_count", 0]
                    },
                    "_pipeline_dead_letter_count": {
                        "$ifNull": ["$_task_stats_doc.pipeline_dead_letter_count", 0]
                    },
                    "_pipeline_unverified_count": {
                        "$ifNull": ["$_task_stats_doc.pipeline_unverified_count", 0]
                    },
                    "_pipeline_pass_count": {
                        "$ifNull": ["$_task_stats_doc.pipeline_pass_count", 0]
                    },
                    "_pipeline_reject_count": {
                        "$ifNull": ["$_task_stats_doc.pipeline_reject_count", 0]
                    },
                    "_pipeline_stale_count": {
                        "$ifNull": ["$_task_stats_doc.pipeline_stale_count", 0]
                    },
                }
            },
            {
                "$match": {
                    "$expr": {
                        "$and": [
                            has_gt_expr,
                            status_expr,
                        ]
                    }
                }
            },
            {
                "$unset": [
                    "_task_stats_doc",
                    "_pipeline_total_count",
                    "_pipeline_unlabeled_count",
                    "_pipeline_claimed_count",
                    "_pipeline_auto_count",
                    "_pipeline_failed_count",
                    "_pipeline_dead_letter_count",
                    "_pipeline_unverified_count",
                    "_pipeline_pass_count",
                    "_pipeline_reject_count",
                    "_pipeline_stale_count",
                ]
            },
        ]

    @staticmethod
    def _build_video_url(
        video_id: Optional[str], public_base_url: Optional[str] = None
    ) -> Optional[str]:
        if not video_id:
            return None
        if "/" in video_id:
            cdn_base = (public_base_url or "").rstrip("/")
            return f"{cdn_base}/{video_id.lstrip('/')}" if cdn_base else video_id
        return f"/videos/{video_id}"

    @staticmethod
    def _build_task_video_object_key(task_id: PydanticObjectId) -> str:
        timestamp = int(datetime.now(timezone.utc).timestamp())
        return f"task_videos/{task_id}_{timestamp}.mp4"

    @staticmethod
    def _build_task_origin_video_object_key(task_id: PydanticObjectId) -> str:
        return f"task_origin_videos/{task_id}"

    @staticmethod
    def _sanitize_video_filename(filename: str) -> str:
        sanitized = re.sub(r"[^A-Za-z0-9._-]+", "_", filename).strip("._")
        return sanitized or "video"

    @staticmethod
    async def _download_object_to_local(
        tenant_id: PydanticObjectId,
        bucket: str,
        object_key: str,
        output_path: Path,
    ) -> None:
        await StorageService.download_object_to_local(
            tenant_id=tenant_id,
            bucket=bucket,
            object_key=object_key,
            output_path=output_path,
        )

    @staticmethod
    async def _transcode_local_video_to_mp4(
        input_path: Path,
        output_path: Path,
    ) -> None:
        cmd = [
            "ffmpeg",
            "-i",
            str(input_path),
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "23",
            "-threads",
            "4",
            "-c:a",
            "aac",
            "-y",
            str(output_path),
            "-loglevel",
            "error",
        ]
        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _, stderr = await process.communicate()
        if process.returncode != 0:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"视频转码失败: {stderr.decode().strip()}",
            )

    @staticmethod
    async def _probe_local_video(input_path: Path) -> dict:
        cmd = [
            "ffprobe",
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(input_path),
        ]
        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await process.communicate()
        if process.returncode != 0:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"视频探测失败: {stderr.decode().strip()}",
            )
        try:
            return json.loads(stdout.decode() or "{}")
        except json.JSONDecodeError as e:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"视频探测结果解析失败: {e}",
            ) from e

    @staticmethod
    def _can_play_video_without_transcode(probe_result: dict) -> bool:
        format_name = (
            (probe_result.get("format") or {}).get("format_name") or ""
        ).lower()
        if "mp4" not in {
            item.strip() for item in format_name.split(",") if item.strip()
        }:
            return False

        video_codec = None
        audio_codec = None
        for stream in probe_result.get("streams") or []:
            codec_type = (stream.get("codec_type") or "").lower()
            codec_name = (stream.get("codec_name") or "").lower()
            if codec_type == "video" and not video_codec:
                video_codec = codec_name
            elif codec_type == "audio" and not audio_codec:
                audio_codec = codec_name

        if video_codec != "h264":
            return False
        if audio_codec and audio_codec != "aac":
            return False
        return True

    @staticmethod
    async def _aggregate_subtask_meta(
        task_ids: List[PydanticObjectId],
    ) -> dict[PydanticObjectId, dict[str, Any]]:
        if not task_ids:
            return {}
        pipeline = [
            {
                "$match": {
                    "task_id": {"$in": task_ids},
                    "status": {"$ne": "DELETE"},
                }
            },
            {
                "$group": {
                    "_id": "$task_id",
                    "scheduled_count": {"$sum": {"$ifNull": ["$data_count", 0]}},
                    "earliest_start_date": {"$min": "$start_date"},
                }
            },
        ]
        rows = await SubTask.aggregate(pipeline).to_list()
        return {
            row["_id"]: {
                "scheduled_count": row.get("scheduled_count", 0) or 0,
                "earliest_start_date": row.get("earliest_start_date"),
            }
            for row in rows
        }

    @staticmethod
    async def out_task_id_is_exist(
        out_task_id: str,
        tenant_id: Optional[PydanticObjectId] = None,
        exclude_task_id: Optional[PydanticObjectId] = None,
    ) -> bool:
        normalized_out_task_id = TaskService._normalize_out_task_id(out_task_id)
        if not normalized_out_task_id:
            return False
        query: dict[str, Any] = {"out_task_id": normalized_out_task_id}
        if exclude_task_id is not None:
            query["_id"] = {"$ne": exclude_task_id}
        existing_task = await Task.find_one(query)
        return existing_task is not None

    @staticmethod
    async def _to_task_read(task: Task) -> TaskRead:
        task_stats = DataStatsService.with_defaults(
            (
                await DataStatsService.aggregate_task_stats(
                    task.tenant_id,
                    [task.id],
                )
            ).get(task.id)
        )
        subtask_meta = (await TaskService._aggregate_subtask_meta([task.id])).get(
            task.id, {}
        )
        current_gt_doc = None
        if task.gt_id:
            current_gt_doc = await TaskGT.find_one(
                TaskGT.id == task.gt_id,
                TaskGT.tenant_id == task.tenant_id,
                TaskGT.task_id == task.id,
            )

        project_name = None
        public_base_url = None
        if task.project_id:
            project = await Project.get(task.project_id)
            project_name = project.name if project else None
        try:
            config = await TOSConfigService.resolve_secret_config(task.tenant_id)
            public_base_url = TOSConfigService.get_public_base_url(config)
        except Exception:
            public_base_url = None

        tag_paths = []
        tag_names = []
        if task.tag_ids:
            tag_path_map = await TagService.get_tag_path_map(
                task.tenant_id, task.tag_ids
            )
            tag_paths = [
                tag_path_map.get(str(tid), "")
                for tid in task.tag_ids
                if tag_path_map.get(str(tid), "")
            ]
            tag_names = [p.split("/")[-1] for p in tag_paths]

        task_data = task.model_dump(exclude_none=True)
        emails = task_data.get("assigned_supervisor_emails") or []
        supervisor_map = await TaskService._get_supervisor_map(emails)
        assigned_supervisor_names, assigned_supervisors = (
            TaskService._build_assigned_supervisor_payloads(emails, supervisor_map)
        )
        task_data.update(task_stats)
        task_data["pipeline_status"] = TaskService._resolve_pipeline_status(task_data)
        scheduled_target_count = subtask_meta.get("scheduled_count", 0) or 0
        task_data["scheduled_target_count"] = scheduled_target_count
        task_data["unscheduled_count"] = max(
            0, task.data_count - scheduled_target_count
        )
        completed_count = DataStatsService.get_collection_completed_count(
            task_stats, task.instant_evaluation_enabled
        )
        task_data["status"] = TaskService._task_status(
            task.status,
            task.data_count,
            completed_count,
        )
        task_data["display_status"] = TaskService._calc_display_status(
            base_status=str(task_data["status"]).upper(),
            dispatch_status=task.dispatch_status,
            data_count=task.data_count,
            current_data_count=task_stats["current_data_count"],
            completed_count=completed_count,
            scheduled_target_count=scheduled_target_count,
            earliest_subtask_start_date=subtask_meta.get("earliest_start_date"),
            is_overdue=bool(task.is_overdue),
            today=today_local_date(),
        )
        task_data["video_url"] = TaskService._build_video_url(
            task.video_id,
            public_base_url=public_base_url,
        )
        (
            upload_config_names,
            upload_configs,
        ) = await TaskService._get_upload_config_payloads(
            task.tenant_id, task_data.get("upload_config_ids")
        )

        return TaskRead(
            **task_data,
            project_name=project_name,
            tag_paths=tag_paths,
            tag_names=tag_names,
            assigned_supervisor_names=assigned_supervisor_names or None,
            assigned_supervisors=assigned_supervisors,
            upload_config_names=upload_config_names,
            upload_configs=upload_configs,
            current_gt=TaskService._to_current_gt_read(current_gt_doc),
        )

    @staticmethod
    async def create_task(
        task_data: TaskCreate,
        created_by: Optional[str] = None,
    ) -> TaskRead:
        normalized_out_task_id = TaskService._normalize_out_task_id(
            task_data.out_task_id
        )
        if normalized_out_task_id:
            if await TaskService.out_task_id_is_exist(normalized_out_task_id):
                logger.error(f"任务ID '{normalized_out_task_id}' 已存在")
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,  # 或 400
                    detail=f"任务ID '{normalized_out_task_id}' 已存在",
                )
        task_dict = task_data.model_dump(exclude_none=True)
        if normalized_out_task_id:
            task_dict["out_task_id"] = normalized_out_task_id
        else:
            task_dict.pop("out_task_id", None)
        if "assigned_supervisor_emails" in task_dict:
            task_dict[
                "assigned_supervisor_emails"
            ] = await TaskService._resolve_supervisor_emails(
                task_dict["assigned_supervisor_emails"],
                task_data.tenant_id,
            )
        if "upload_config_ids" in task_dict:
            task_dict["upload_config_ids"] = await TaskService._resolve_upload_configs(
                task_data.tenant_id, task_dict["upload_config_ids"]
            )
        if normalized_out_task_id:
            task_dict["group_id"] = normalized_out_task_id[:12]
        task_dict["created_by"] = created_by
        t = Task(**task_dict)
        try:
            await t.insert()
        except DuplicateKeyError:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"任务ID '{normalized_out_task_id}' 已存在",
            )
        return await TaskService._to_task_read(t)

    @staticmethod
    async def get_task(
        task_id: PydanticObjectId,
        scope_filter: Optional[dict[str, Any]] = None,
    ) -> Optional[TaskRead]:
        task = await Task.find_one(
            DataScopeService.and_filters({"_id": task_id}, scope_filter)
        )
        if not task:
            return None

        project = await Project.get(task.project_id)
        sub_tasks = await SubTaskService.list_subtasks(task_id)
        subtask_meta = (await TaskService._aggregate_subtask_meta([task.id])).get(
            task.id, {}
        )
        current_gt_doc = None
        if task.gt_id:
            current_gt_doc = await TaskGT.find_one(
                TaskGT.id == task.gt_id,
                TaskGT.tenant_id == task.tenant_id,
                TaskGT.task_id == task.id,
            )
        task_stats = DataStatsService.with_defaults(
            (
                await DataStatsService.aggregate_task_stats(
                    task.tenant_id,
                    [task.id],
                )
            ).get(task.id)
        )
        completed_count = DataStatsService.get_collection_completed_count(
            task_stats, task.instant_evaluation_enabled
        )
        task_status = TaskService._task_status(
            task.status,
            task.data_count,
            completed_count,
        )
        subtask_tag_ids: List[PydanticObjectId] = []
        for st in sub_tasks:
            st["status"] = (
                "CLOSE"
                if task_status == "CLOSE"
                else (
                    st.get("status")
                    if st.get("status") != "NORMAL"
                    else (
                        "UNCOMPLETE"
                        if DataStatsService.get_collection_completed_count(
                            st,
                            task.instant_evaluation_enabled,
                        )
                        < (st.get("data_count", 0) or 0)
                        else "COMPLETE"
                    )
                )
            )
            subtask_tag_ids.extend(st.get("tag_ids") or [])
        subtask_tag_path_map = await TagService.get_tag_path_map(
            task.tenant_id, subtask_tag_ids
        )
        for st in sub_tasks:
            paths = [
                subtask_tag_path_map.get(str(tid), "")
                for tid in (st.get("tag_ids") or [])
                if subtask_tag_path_map.get(str(tid), "")
            ]
            st["tag_paths"] = paths
            st["tag_names"] = [p.split("/")[-1] for p in paths]
        tag_paths = []
        tag_names = []
        if task.tag_ids:
            tag_path_map = await TagService.get_tag_path_map(
                task.tenant_id, task.tag_ids
            )
            tag_paths = [
                tag_path_map.get(str(tid), "")
                for tid in task.tag_ids
                if tag_path_map.get(str(tid), "")
            ]
            tag_names = [p.split("/")[-1] for p in tag_paths]
        task_data = task.model_dump(exclude_none=True)
        task_data["status"] = task_status
        task_data.update(task_stats)
        task_data["pipeline_status"] = TaskService._resolve_pipeline_status(task_data)
        scheduled_target_count = subtask_meta.get("scheduled_count", 0) or 0
        task_data["scheduled_target_count"] = scheduled_target_count
        task_data["unscheduled_count"] = max(
            0, task.data_count - scheduled_target_count
        )
        task_data["display_status"] = TaskService._calc_display_status(
            base_status=str(task_status).upper(),
            dispatch_status=task.dispatch_status,
            data_count=task.data_count,
            current_data_count=task_stats["current_data_count"],
            completed_count=completed_count,
            scheduled_target_count=scheduled_target_count,
            earliest_subtask_start_date=subtask_meta.get("earliest_start_date"),
            is_overdue=bool(task.is_overdue),
            today=today_local_date(),
        )
        emails = task_data.get("assigned_supervisor_emails") or []
        supervisor_map = await TaskService._get_supervisor_map(emails)
        assigned_supervisor_names, assigned_supervisors = (
            TaskService._build_assigned_supervisor_payloads(emails, supervisor_map)
        )
        return TaskRead(
            **task_data,
            project_name=project.name if project else None,
            sub_tasks=sub_tasks,
            tag_paths=tag_paths,
            tag_names=tag_names,
            assigned_supervisor_names=assigned_supervisor_names or None,
            assigned_supervisors=assigned_supervisors,
            current_gt=TaskService._to_current_gt_read(current_gt_doc),
        )

    @staticmethod
    async def get_task_ks(
        task_id: PydanticObjectId, ks: List[str]
    ) -> Optional[dict[str, Any]]:
        try:
            task = await Task.find_one(Task.id == task_id)
            if not task:
                return None
            return {k: getattr(task, k) for k in ks if hasattr(task, k)}
        except Exception as e:
            logger.error(f"获取任务字段失败: {e}")
            return None

    @staticmethod
    async def get_task_ks_by_out_task_id(
        tenant_id: PydanticObjectId, out_task_id: str, ks: List[str]
    ) -> Optional[dict[str, Any]]:
        try:
            task = await Task.find_one(
                Task.out_task_id == out_task_id, Task.tenant_id == tenant_id
            )
            if not task:
                return None
            return {k: getattr(task, k) for k in ks if hasattr(task, k)}
        except Exception as e:
            logger.error(f"获取任务字段失败: {e}")
            return None

    @staticmethod
    async def mark_overdue_tasks() -> int:
        today = today_local_date()
        candidates = await Task.find(
            {
                "status": {"$nin": ["CLOSE", "DELETE"]},
                "is_overdue": {"$ne": True},
                "deadline": {"$ne": None, "$lt": today},
            }
        ).to_list()
        if not candidates:
            return 0

        # aggregate_task_stats requires tenant scope; process by tenant for correctness
        by_tenant: dict[PydanticObjectId, list[Task]] = {}
        for task in candidates:
            by_tenant.setdefault(task.tenant_id, []).append(task)

        marked = 0
        now = datetime.now(timezone.utc)
        for tenant_id, tenant_tasks in by_tenant.items():
            tenant_stats = await DataStatsService.aggregate_task_stats(
                tenant_id, [task.id for task in tenant_tasks]
            )
            for task in tenant_tasks:
                stats = DataStatsService.with_defaults(tenant_stats.get(task.id))
                if (
                    DataStatsService.get_collection_completed_count(
                        stats, task.instant_evaluation_enabled
                    )
                    >= task.data_count
                ):
                    continue
                await task.set({"is_overdue": True, "overdue_at": now})
                marked += 1

        if marked:
            logger.info("任务逾期扫描完成: marked={} today={}", marked, today)
        return marked

    @staticmethod
    def _normalize_out_task_ids(values: Optional[List[str]]) -> List[str]:
        if not values:
            return []
        normalized: List[str] = []
        for value in values:
            for item in str(value or "").split(","):
                text = item.strip()
                if text:
                    normalized.append(text)
        return list(dict.fromkeys(normalized))

    @staticmethod
    async def _aggregate_page_task_stats(
        docs: List[dict[str, Any]],
    ) -> dict[PydanticObjectId, dict[str, int]]:
        by_tenant: dict[PydanticObjectId, List[PydanticObjectId]] = {}
        for doc in docs:
            task_id = doc.get("id")
            tenant_id = doc.get("tenant_id")
            if task_id is not None and tenant_id is not None:
                by_tenant.setdefault(tenant_id, []).append(task_id)

        stats_map: dict[PydanticObjectId, dict[str, int]] = {}
        for tenant_id, task_ids in by_tenant.items():
            stats_map.update(
                await DataStatsService.aggregate_task_stats(tenant_id, task_ids)
            )
        return stats_map

    @staticmethod
    def _task_unlisted_scene_lookup_pipeline() -> List[dict[str, Any]]:
        return [
            {
                "$lookup": {
                    "from": "scene",
                    "let": {
                        "scene_code": "$scene_type",
                        "current_tenant_id": "$tenant_id",
                    },
                    "pipeline": [
                        {
                            "$match": {
                                "$expr": {
                                    "$and": [
                                        {"$eq": ["$code", "$$scene_code"]},
                                        {"$eq": ["$tenant_id", "$$current_tenant_id"]},
                                        {"$ne": ["$status", "DELETE"]},
                                    ]
                                }
                            }
                        }
                    ],
                    "as": "scene_info",
                }
            },
            {
                "$addFields": {
                    "scene_name": {
                        "$ifNull": [{"$arrayElemAt": ["$scene_info.name", 0]}, None]
                    }
                }
            },
            {"$unset": ["scene_info"]},
        ]

    @staticmethod
    async def list_unlisted_tasks(
        tenant_id: Optional[PydanticObjectId] = None,
        size: int = 20,
        current: int = 1,
        kw: str = "",
        out_task_id: Optional[str] = None,
        device_types: Optional[List[str]] = None,
        arm_count: Optional[int] = None,
        out_task_ids: Optional[List[str]] = None,
        current_evaluate_pass_data_count_min: Optional[int] = None,
    ) -> PaginationModel[TaskUnlistedPageItem]:
        excluded_out_task_ids = TaskService._normalize_out_task_ids(out_task_ids)
        match_conditions: dict[str, Any] = {
            "status": {"$ne": "DELETE"},
            "out_task_id": {"$type": "string", "$ne": ""},
        }
        if tenant_id is not None:
            match_conditions["tenant_id"] = tenant_id
        if excluded_out_task_ids:
            match_conditions["out_task_id"]["$nin"] = excluded_out_task_ids
        if kw.strip():
            keyword = build_keyword_regex(kw)
            match_conditions["$or"] = [
                {"name": {"$regex": keyword, "$options": "i"}},
                {"en_name": {"$regex": keyword, "$options": "i"}},
                {"out_task_id": {"$regex": keyword, "$options": "i"}},
            ]
        if out_task_id and out_task_id.strip():
            match_conditions["out_task_id"] = out_task_id.strip()
        if device_types:
            match_conditions["device_type"] = {"$in": device_types}
        if arm_count is not None:
            match_conditions["arm_count"] = arm_count

        projection_stage = {
            "$project": {
                "_id": 0,
                "id": "$_id",
                "tenant_id": 1,
                "out_task_id": 1,
                "name": 1,
                "en_name": 1,
                "scene_type": 1,
                "scene_name": 1,
                "device_type": 1,
                "arm_count": 1,
                "current_evaluate_pass_data_count": 1,
                "video_id": 1,
                "time_limit": 1,
                "created_at": 1,
            }
        }
        try:
            config = await TOSConfigService.resolve_secret_config(tenant_id)
            public_base_url = TOSConfigService.get_public_base_url(config)
        except Exception:
            public_base_url = None

        min_count = current_evaluate_pass_data_count_min
        if min_count is None or min_count <= 0:
            total = await Task.find(match_conditions).count()
            docs = await Task.aggregate(
                [
                    {"$match": match_conditions},
                    {"$sort": {"created_at": -1}},
                    {"$skip": size * (current - 1)},
                    {"$limit": size},
                    {"$set": {"id": "$_id"}},
                    *TaskService._task_unlisted_scene_lookup_pipeline(),
                    projection_stage,
                ]
            ).to_list()
            stats_map = await TaskService._aggregate_page_task_stats(docs)
            for doc in docs:
                stats = DataStatsService.with_defaults(stats_map.get(doc["id"]))
                doc["current_evaluate_pass_data_count"] = stats[
                    "current_evaluate_pass_data_count"
                ]
                doc["video_url"] = TaskService._build_video_url(
                    doc.get("video_id"),
                    public_base_url=public_base_url,
                )
            items = [TaskUnlistedPageItem.model_validate(doc) for doc in docs]
            return PaginationModel(total=total, current=current, size=size, items=items)

        stats_match: dict[str, Any] = {
            "current_evaluate_pass_data_count": {"$gte": min_count}
        }
        if tenant_id is not None:
            stats_match["tenant_id"] = tenant_id
        if excluded_out_task_ids:
            stats_match["out_task_id"] = {"$nin": excluded_out_task_ids}
        if out_task_id and out_task_id.strip():
            stats_match["out_task_id"] = out_task_id.strip()

        task_match_conditions = prefix_query_fields(match_conditions, "task_doc")
        pipeline = [
            {"$match": stats_match},
            {
                "$lookup": {
                    "from": "task",
                    "localField": "task_id",
                    "foreignField": "_id",
                    "as": "task_docs",
                }
            },
            {"$unwind": "$task_docs"},
            {
                "$set": {
                    "task_doc": {
                        "$mergeObjects": [
                            "$task_docs",
                            {
                                "current_evaluate_pass_data_count": (
                                    "$current_evaluate_pass_data_count"
                                )
                            },
                        ]
                    },
                }
            },
            {"$match": task_match_conditions},
            {"$replaceRoot": {"newRoot": "$task_doc"}},
            {"$set": {"id": "$_id"}},
            {
                "$facet": {
                    "paginated_results": [
                        {"$sort": {"created_at": -1}},
                        {"$skip": size * (current - 1)},
                        {"$limit": size},
                        *TaskService._task_unlisted_scene_lookup_pipeline(),
                        projection_stage,
                    ],
                    "total_count": [{"$count": "count"}],
                }
            },
        ]
        aggregation_result = await TaskStats.aggregate(pipeline).to_list(length=1)
        result = aggregation_result[0] if aggregation_result else {}
        docs = result.get("paginated_results", [])
        total_count_list = result.get("total_count", [])
        total = total_count_list[0]["count"] if total_count_list else 0
        for doc in docs:
            doc["video_url"] = TaskService._build_video_url(
                doc.get("video_id"),
                public_base_url=public_base_url,
            )
        items = [TaskUnlistedPageItem.model_validate(doc) for doc in docs]
        return PaginationModel(total=total, current=current, size=size, items=items)

    @staticmethod
    async def list_tasks(
        tenant_id: PydanticObjectId,
        size: int = 20,
        current: int = 1,
        kw: str = "",
        project_id: Optional[PydanticObjectId] = None,
        priority: Optional[int] = None,
        priorities: Optional[List[int]] = None,
        complete: Optional[bool] = None,
        due_in_days: Optional[int] = None,
        out_task_id: Optional[str] = None,
        task_type: Optional[str] = None,
        task_usage_type: Optional[str] = None,
        device_types: Optional[List[str]] = None,
        arm_count: Optional[int] = None,
        task_statuses: Optional[List[str]] = None,
        gt_status: Optional[str] = None,
        pipeline_status: Optional[str] = None,
        data_count_min: Optional[int] = None,
        data_count_max: Optional[int] = None,
        current_data_count_min: Optional[int] = None,
        current_data_count_max: Optional[int] = None,
        current_pass_data_count_min: Optional[int] = None,
        current_pass_data_count_max: Optional[int] = None,
        current_evaluate_pass_data_count_min: Optional[int] = None,
        current_evaluate_pass_data_count_max: Optional[int] = None,
        current_pass_rate_min: Optional[float] = None,
        current_pass_rate_max: Optional[float] = None,
        current_offline_pass_rate_min: Optional[float] = None,
        current_offline_pass_rate_max: Optional[float] = None,
        current_evaluate_pass_rate_min: Optional[float] = None,
        current_evaluate_pass_rate_max: Optional[float] = None,
        deadline_start: Optional[date] = None,
        deadline_end: Optional[date] = None,
        tag_ids: Optional[List[PydanticObjectId]] = None,
        include_tag_detail: bool = False,
        assigned_supervisor_email: Optional[str] = None,
        assigned_supervisor_emails: Optional[List[str]] = None,
        dispatch_status: Optional[str] = None,
        scope_filter: Optional[dict[str, Any]] = None,
    ) -> PaginationModel[TaskRead]:
        match_conditions = {"tenant_id": tenant_id}
        normalized_gt_status = TaskService._normalize_gt_status(gt_status)
        normalized_pipeline_status = TaskService._normalize_pipeline_status(
            pipeline_status
        )

        if kw.strip():
            keyword = build_keyword_regex(kw)
            match_conditions["$or"] = [
                {"name": {"$regex": keyword, "$options": "i"}},
                {"en_name": {"$regex": keyword, "$options": "i"}},
                {"remark": {"$regex": keyword, "$options": "i"}},
                {"out_task_id": {"$regex": keyword, "$options": "i"}},
            ]
        if project_id:
            match_conditions["project_id"] = project_id
        if out_task_id:
            match_conditions["out_task_id"] = out_task_id
        if task_type:
            match_conditions["task_type"] = task_type
        if task_usage_type:
            match_conditions["task_usage_type"] = normalize_task_usage_type(
                task_usage_type
            )
        if device_types:
            match_conditions["device_type"] = {"$in": device_types}
        if tag_ids is not None:
            match_conditions["tag_ids"] = {"$in": tag_ids}
        if priority is not None:
            match_conditions["priority"] = priority
        elif priorities:
            match_conditions["priority"] = {"$in": priorities}
        if arm_count is not None:
            match_conditions["arm_count"] = arm_count
        if normalized_gt_status is not None:
            match_conditions["gt_status"] = normalized_gt_status
        if assigned_supervisor_email is not None:
            match_conditions["assigned_supervisor_emails"] = assigned_supervisor_email
        elif assigned_supervisor_emails:
            match_conditions["assigned_supervisor_emails"] = {
                "$in": assigned_supervisor_emails
            }
        if dispatch_status is not None:
            match_conditions["dispatch_status"] = dispatch_status
        if due_in_days is not None:
            today_shanghai = today_local_date()
            cutoff_date = today_shanghai + timedelta(days=due_in_days)
            match_conditions["deadline"] = {
                "$ne": None,
                "$lte": datetime.combine(cutoff_date, time.max, tzinfo=timezone.utc),
            }
        elif deadline_start or deadline_end:
            deadline_condition: dict[str, Any] = {"$ne": None}
            if deadline_start:
                deadline_condition["$gte"] = datetime.combine(
                    deadline_start, time.min, tzinfo=timezone.utc
                )
            if deadline_end:
                deadline_condition["$lte"] = datetime.combine(
                    deadline_end, time.max, tzinfo=timezone.utc
                )
            match_conditions["deadline"] = deadline_condition
        if data_count_min is not None or data_count_max is not None:
            data_count_condition: dict[str, Any] = {}
            if data_count_min is not None:
                data_count_condition["$gte"] = data_count_min
            if data_count_max is not None:
                data_count_condition["$lte"] = data_count_max
            match_conditions["data_count"] = data_count_condition

        match_conditions["status"] = {"$ne": "DELETE"}
        match_conditions = DataScopeService.and_filters(match_conditions, scope_filter)
        normalized_task_statuses = TaskService._normalize_task_filter_statuses(
            task_statuses
        )
        pipeline_status_filter_stages = (
            TaskService._build_task_pipeline_status_filter_stages(
                normalized_pipeline_status
            )
        )
        requires_enriched_filter = any(
            value is not None
            for value in (
                complete,
                current_data_count_min,
                current_data_count_max,
                current_pass_data_count_min,
                current_pass_data_count_max,
                current_evaluate_pass_data_count_min,
                current_evaluate_pass_data_count_max,
                current_pass_rate_min,
                current_pass_rate_max,
                current_offline_pass_rate_min,
                current_offline_pass_rate_max,
                current_evaluate_pass_rate_min,
                current_evaluate_pass_rate_max,
            )
        ) or bool(normalized_task_statuses)

        base_sort_pipeline = [
            {"$match": match_conditions},
            {"$sort": {"group_id": 1, "created_at": -1}},
            {
                "$group": {
                    "_id": "$group_id",
                    "max_time": {"$max": "$created_at"},
                    "docs": {"$push": "$$ROOT"},
                }
            },
            {"$sort": {"max_time": -1}},
            {"$unwind": "$docs"},
            {"$replaceRoot": {"newRoot": "$docs"}},
        ]
        detail_lookup_pipeline = [
            {
                "$lookup": {
                    "from": "project",
                    "localField": "project_id",
                    "foreignField": "_id",
                    "as": "project_info",
                }
            },
            {
                "$addFields": {
                    "project_name": {
                        "$ifNull": [{"$arrayElemAt": ["$project_info.name", 0]}, None]
                    }
                }
            },
            {
                "$lookup": {
                    "from": "scene",
                    "let": {
                        "scene_code": "$scene_type",
                        "current_tenant_id": "$tenant_id",  # 当前文档的 tenant_id
                    },
                    "pipeline": [
                        {
                            "$match": {
                                "$expr": {
                                    "$and": [
                                        {
                                            "$eq": ["$code", "$$scene_code"]
                                        },  # 匹配 scene_type
                                        {
                                            "$eq": ["$tenant_id", "$$current_tenant_id"]
                                        },  # 匹配 tenant_id
                                    ]
                                }
                            }
                        }
                    ],
                    "as": "scene_info",
                }
            },
            {
                "$addFields": {
                    "scene_name": {
                        "$ifNull": [{"$arrayElemAt": ["$scene_info.name", 0]}, None]
                    }
                }
            },
            {
                "$lookup": {
                    "from": "user",
                    "localField": "assigned_supervisor_emails",
                    "foreignField": "email",
                    "as": "supervisor_info",
                }
            },
            {
                "$addFields": {
                    "assigned_supervisor_names": {
                        "$cond": {
                            "if": {
                                "$gt": [
                                    {"$size": {"$ifNull": ["$supervisor_info", []]}},
                                    0,
                                ]
                            },
                            "then": "$supervisor_info.nickname",
                            "else": None,
                        }
                    },
                }
            },
            {"$set": {"id": "$_id"}},
            {
                "$unset": [
                    "project_info",
                    "scene_info",
                    "supervisor_info",
                    "_id",
                ]
            },
        ]
        if requires_enriched_filter:
            docs = await Task.aggregate(
                base_sort_pipeline
                + pipeline_status_filter_stages
                + detail_lookup_pipeline
            ).to_list()
            total = None
        elif pipeline_status_filter_stages:
            aggregation_result = await Task.aggregate(
                base_sort_pipeline
                + pipeline_status_filter_stages
                + [
                    {
                        "$facet": {
                            "paginated_results": [
                                {"$skip": size * (current - 1)},
                                {"$limit": size},
                                *detail_lookup_pipeline,
                            ],
                            "total_count": [{"$count": "count"}],
                        }
                    }
                ]
            ).to_list(length=1)
            result = aggregation_result[0] if aggregation_result else {}
            docs = result.get("paginated_results", [])
            total_count_list = result.get("total_count", [])
            total = total_count_list[0]["count"] if total_count_list else 0
        else:
            total = await Task.find(match_conditions).count()
            docs = await Task.aggregate(
                base_sort_pipeline
                + [
                    {"$skip": size * (current - 1)},
                    {"$limit": size},
                ]
                + detail_lookup_pipeline
            ).to_list()
        subtask_meta_map = await TaskService._aggregate_subtask_meta(
            [doc["id"] for doc in docs]
        )
        try:
            config = await TOSConfigService.resolve_secret_config(tenant_id)
            public_base_url = TOSConfigService.get_public_base_url(config)
        except Exception:
            public_base_url = None
        stats_map = await DataStatsService.aggregate_task_stats(
            tenant_id,
            [doc["id"] for doc in docs],
            allow_live_fallback=False,
        )
        enriched_docs = []
        today = today_local_date()
        for doc in docs:
            stats = DataStatsService.with_defaults(stats_map.get(doc["id"]))
            doc.update(stats)
            doc["pipeline_status"] = TaskService._resolve_pipeline_status(doc)
            subtask_meta = subtask_meta_map.get(doc["id"], {})
            scheduled_count = subtask_meta.get("scheduled_count", 0) or 0
            earliest_subtask_start_date = subtask_meta.get("earliest_start_date")
            completed_count = DataStatsService.get_collection_completed_count(
                doc,
                doc.get("instant_evaluation_enabled", True),
            )
            doc["scheduled_target_count"] = scheduled_count
            doc["unscheduled_count"] = max(0, doc["data_count"] - scheduled_count)
            doc["status"] = TaskService._task_status(
                doc["status"],
                doc["data_count"],
                completed_count,
            )
            doc["display_status"] = TaskService._calc_display_status(
                base_status=str(doc.get("status") or "").upper(),
                dispatch_status=doc.get("dispatch_status"),
                data_count=doc.get("data_count", 0) or 0,
                current_data_count=doc.get("current_data_count", 0) or 0,
                completed_count=completed_count,
                scheduled_target_count=scheduled_count,
                earliest_subtask_start_date=earliest_subtask_start_date,
                is_overdue=bool(doc.get("is_overdue")),
                today=today,
            )
            doc["video_url"] = TaskService._build_video_url(
                doc.get("video_id"),
                public_base_url=public_base_url,
            )
            if complete is True and completed_count < doc["data_count"]:
                continue
            if complete is False and completed_count >= doc["data_count"]:
                continue
            if not TaskService._matches_range(
                doc.get("data_count"), data_count_min, data_count_max
            ):
                continue
            if not TaskService._matches_range(
                doc.get("current_data_count"),
                current_data_count_min,
                current_data_count_max,
            ):
                continue
            if not TaskService._matches_range(
                doc.get("current_pass_data_count"),
                current_pass_data_count_min,
                current_pass_data_count_max,
            ):
                continue
            if not TaskService._matches_range(
                doc.get("current_evaluate_pass_data_count"),
                current_evaluate_pass_data_count_min,
                current_evaluate_pass_data_count_max,
            ):
                continue
            current_pass_rate = TaskService._calc_rate_percent(
                doc.get("current_pass_data_count", 0) or 0,
                doc.get("current_data_count", 0) or 0,
            )
            current_offline_pass_rate = TaskService._calc_rate_percent(
                doc.get("current_offline_pass_data_count", 0) or 0,
                doc.get("current_data_count", 0) or 0,
            )
            current_evaluate_pass_rate = TaskService._calc_rate_percent(
                doc.get("current_evaluate_pass_data_count", 0) or 0,
                doc.get("current_data_count", 0) or 0,
            )
            if not TaskService._matches_range(
                current_pass_rate, current_pass_rate_min, current_pass_rate_max
            ):
                continue
            if not TaskService._matches_range(
                current_offline_pass_rate,
                current_offline_pass_rate_min,
                current_offline_pass_rate_max,
            ):
                continue
            if not TaskService._matches_range(
                current_evaluate_pass_rate,
                current_evaluate_pass_rate_min,
                current_evaluate_pass_rate_max,
            ):
                continue
            if not TaskService._matches_task_filter_statuses(
                doc, normalized_task_statuses
            ):
                continue
            if not TaskService._matches_task_pipeline_status(
                doc, normalized_pipeline_status
            ):
                continue
            enriched_docs.append(doc)

        if requires_enriched_filter:
            total = len(enriched_docs)
            paginated_docs_data = enriched_docs[size * (current - 1) : size * current]
        else:
            paginated_docs_data = enriched_docs
        all_supervisor_emails = list(
            {
                email
                for doc in paginated_docs_data
                for email in (doc.get("assigned_supervisor_emails") or [])
            }
        )
        supervisor_map = await TaskService._get_supervisor_map(all_supervisor_emails)
        for doc in paginated_docs_data:
            assigned_supervisor_names, assigned_supervisors = (
                TaskService._build_assigned_supervisor_payloads(
                    doc.get("assigned_supervisor_emails") or [],
                    supervisor_map,
                )
            )
            doc["assigned_supervisor_names"] = assigned_supervisor_names
            doc["assigned_supervisors"] = assigned_supervisors
            (
                upload_config_names,
                upload_configs,
            ) = await TaskService._get_upload_config_payloads(
                tenant_id, doc.get("upload_config_ids")
            )
            doc["upload_config_names"] = upload_config_names
            doc["upload_configs"] = upload_configs

        if include_tag_detail:
            tag_ids_all: List[PydanticObjectId] = []
            for doc in paginated_docs_data:
                tag_ids_all.extend(doc.get("tag_ids") or [])
            tag_path_map = await TagService.get_tag_path_map(tenant_id, tag_ids_all)
            for doc in paginated_docs_data:
                paths = [
                    tag_path_map.get(str(tid), "")
                    for tid in (doc.get("tag_ids") or [])
                    if tag_path_map.get(str(tid), "")
                ]
                doc["tag_paths"] = paths
                doc["tag_names"] = [p.split("/")[-1] for p in paths]

        items: List[TaskRead] = [
            TaskRead.model_validate(doc) for doc in paginated_docs_data
        ]
        return PaginationModel(total=total, current=current, size=size, items=items)

    @staticmethod
    async def filter_task(
        tenant_id: PydanticObjectId,
        size: int = 20,
        current: int = 1,
        kw: str = "",
        task_type: Optional[str] = None,
        task_usage_type: Optional[str] = None,
        include_tag_detail: bool = False,
    ) -> PaginationModel[TaskTinyOut]:
        match_conditions: dict = {"tenant_id": tenant_id}

        if kw.strip():
            keyword = build_keyword_regex(kw)
            match_conditions["$or"] = [
                {"name": {"$regex": keyword, "$options": "i"}},
                {"en_name": {"$regex": keyword, "$options": "i"}},
                {"remark": {"$regex": keyword, "$options": "i"}},
            ]
        if task_type:
            match_conditions["task_type"] = task_type
        if task_usage_type:
            match_conditions["task_usage_type"] = normalize_task_usage_type(
                task_usage_type
            )

        pipeline = [
            {"$match": match_conditions},
            {"$set": {"id": "$_id"}},
            {"$unset": ["_id"]},
            {"$sort": {"group_id": 1, "created_at": -1}},
            {
                "$group": {
                    "_id": "$group_id",
                    "max_time": {"$max": "$created_at"},
                    "docs": {"$push": "$$ROOT"},
                }
            },
            {"$sort": {"max_time": -1}},
            {"$unwind": "$docs"},
            {"$replaceRoot": {"newRoot": "$docs"}},
        ]

        docs = await Task.aggregate(pipeline).to_list()
        stats_map = await DataStatsService.aggregate_task_stats(
            tenant_id,
            [doc["id"] for doc in docs],
        )
        for doc in docs:
            stats = DataStatsService.with_defaults(stats_map.get(doc["id"]))
            doc.update(stats)
            doc["status"] = TaskService._task_status(
                doc["status"],
                doc["data_count"],
                DataStatsService.get_collection_completed_count(
                    doc,
                    doc.get("instant_evaluation_enabled", True),
                ),
            )

        total = len(docs)
        paginated_docs_data = docs[size * (current - 1) : size * current]

        if include_tag_detail:
            tag_ids_all: List[PydanticObjectId] = []
            for doc in paginated_docs_data:
                tag_ids_all.extend(doc.get("tag_ids") or [])
            tag_path_map = await TagService.get_tag_path_map(tenant_id, tag_ids_all)
            for doc in paginated_docs_data:
                paths = [
                    tag_path_map.get(str(tid), "")
                    for tid in (doc.get("tag_ids") or [])
                    if tag_path_map.get(str(tid), "")
                ]
                doc["tag_paths"] = paths
                doc["tag_names"] = [p.split("/")[-1] for p in paths]

        items: List[TaskTinyOut] = [
            TaskTinyOut.model_validate(doc) for doc in paginated_docs_data
        ]
        return PaginationModel(total=total, current=current, size=size, items=items)

    @staticmethod
    async def update_task(
        task_id: PydanticObjectId, data: TaskUpdate
    ) -> Optional[TaskRead]:
        task = await Task.get(task_id)
        if not task:
            return None
        update_data = data.model_dump(exclude_unset=True)
        if "assigned_supervisor_emails" in update_data:
            emails = update_data["assigned_supervisor_emails"]
            if emails:
                update_data[
                    "assigned_supervisor_emails"
                ] = await TaskService._resolve_supervisor_emails(emails, task.tenant_id)
            else:
                update_data["assigned_supervisor_emails"] = None
        if "upload_config_ids" in update_data:
            update_data[
                "upload_config_ids"
            ] = await TaskService._resolve_upload_configs(
                task.tenant_id, update_data["upload_config_ids"]
            )
        if "out_task_id" in update_data and TaskService._normalize_out_task_id(
            update_data["out_task_id"]
        ) != TaskService._normalize_out_task_id(task.out_task_id):
            normalized_out_task_id = TaskService._normalize_out_task_id(
                update_data["out_task_id"]
            )
            existing_data_count = await Data.find(
                {
                    "tenant_id": task.tenant_id,
                    "task_id": task.id,
                    "status": {"$ne": "DELETE"},
                }
            ).count()
            if existing_data_count > 0:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="任务已产生数据，不能修改任务ID",
                )
            if normalized_out_task_id:
                if await TaskService.out_task_id_is_exist(
                    normalized_out_task_id,
                    exclude_task_id=task.id,
                ):
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"任务ID '{normalized_out_task_id}' 已存在",
                    )
                update_data["out_task_id"] = normalized_out_task_id
                update_data["group_id"] = normalized_out_task_id[:12]
            else:
                update_data["out_task_id"] = None
                update_data["group_id"] = None
        elif "out_task_id" in update_data:
            update_data["out_task_id"] = TaskService._normalize_out_task_id(
                update_data["out_task_id"]
            )
        update_data["updated_at"] = datetime.utcnow()
        try:
            await task.set(update_data)
        except DuplicateKeyError:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"任务ID '{update_data.get('out_task_id')}' 已存在",
            )
        task = await Task.get(task.id)
        if "out_task_id" in update_data:
            await TaskStatsService.update_out_task_id_for_task(
                task.id, task.out_task_id
            )
        return await TaskService._to_task_read(task)

    async def prepare_direct_video_upload(
        task_id: PydanticObjectId,
        tenant_id: PydanticObjectId,
        filename: str,
        content_type: Optional[str],
        size_bytes: Optional[int],
    ) -> TaskVideoDirectUploadPrepareRead:
        task = await Task.get(task_id)
        if not task or task.status == "DELETE":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="任务不存在",
            )
        if task.tenant_id != tenant_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="无权为该任务申请上传凭证",
            )
        filename = Path(filename or "").name.strip()
        if not filename:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="文件名不能为空",
            )
        if content_type and not content_type.startswith("video/"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="仅支持视频文件上传",
            )
        if (
            size_bytes is not None
            and size_bytes > TaskService.TASK_VIDEO_DIRECT_UPLOAD_MAX_SIZE
        ):
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=(
                    "文件大小超过直传上限 "
                    f"{TaskService.TASK_VIDEO_DIRECT_UPLOAD_MAX_SIZE} bytes"
                ),
            )

        object_key = TaskService._build_task_origin_video_object_key(task_id)
        upload_content_type = content_type or "application/octet-stream"
        config = await StorageService.resolve_config(tenant_id)
        target_bucket = (
            config.oss_dis_bucket
            if config.storage_type == TOSConfigService.STORAGE_TYPE_OSS
            else config.tos_dis_bucket
        )
        logger.info(
            "prepare_direct_video_upload: task_id={} tenant_id={} storage_type={} bucket={} object_key={} filename={} size_bytes={} content_type={}",
            task_id,
            tenant_id,
            config.storage_type,
            target_bucket,
            object_key,
            TaskService._sanitize_video_filename(filename),
            size_bytes,
            upload_content_type,
        )
        config, upload_url = await StorageService.generate_presigned_put_url(
            tenant_id=tenant_id,
            bucket=target_bucket,
            object_key=object_key,
            content_type=upload_content_type,
            expires_in_seconds=TOSConfigService.PRESIGNED_UPLOAD_EXPIRES_SECONDS,
        )
        return TaskVideoDirectUploadPrepareRead(
            tenant_id=tenant_id,
            task_id=task_id,
            bucket=target_bucket,
            object_key=object_key,
            upload_url=upload_url,
            method="PUT",
            content_type=upload_content_type,
            expires_in_seconds=TOSConfigService.PRESIGNED_UPLOAD_EXPIRES_SECONDS,
            max_file_size_bytes=TaskService.TASK_VIDEO_DIRECT_UPLOAD_MAX_SIZE,
        )

    @staticmethod
    async def confirm_direct_video_upload(
        task_id: PydanticObjectId,
        tenant_id: PydanticObjectId,
        object_key: Optional[str] = None,
    ) -> Optional[TaskRead]:
        task = await Task.get(task_id)
        if not task or task.status == "DELETE":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="任务不存在",
            )
        if task.tenant_id != tenant_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="无权确认该任务视频",
            )
        source_object_key = (
            object_key or TaskService._build_task_origin_video_object_key(task_id)
        )
        final_object_key = TaskService._build_task_video_object_key(task_id)
        config = await StorageService.resolve_config(tenant_id)
        target_bucket = (
            config.oss_dis_bucket
            if config.storage_type == TOSConfigService.STORAGE_TYPE_OSS
            else config.tos_dis_bucket
        )
        logger.info(
            "confirm_direct_video_upload: task_id={} tenant_id={} storage_type={} source_object_key={} final_object_key={} bucket={}",
            task_id,
            tenant_id,
            config.storage_type,
            source_object_key,
            final_object_key,
            target_bucket,
        )
        with tempfile.TemporaryDirectory(prefix=f"task_video_{task_id}_") as tmp_dir:
            temp_dir = Path(tmp_dir)
            raw_input_path = temp_dir / "source.upload"
            output_mp4_path = temp_dir / f"{task_id}.mp4"
            logger.info(
                "confirm_direct_video_upload downloading source video: task_id={} object_key={} local_path={}",
                task_id,
                source_object_key,
                raw_input_path,
            )
            await TaskService._download_object_to_local(
                tenant_id=tenant_id,
                bucket=target_bucket,
                object_key=source_object_key,
                output_path=raw_input_path,
            )
            probe_result = await TaskService._probe_local_video(raw_input_path)
            can_direct_use = TaskService._can_play_video_without_transcode(probe_result)
            logger.info(
                "confirm_direct_video_upload probe result: task_id={} can_direct_use={} format_name={}",
                task_id,
                can_direct_use,
                ((probe_result.get("format") or {}).get("format_name") or ""),
            )
            upload_source_path = output_mp4_path
            if can_direct_use:
                upload_source_path = raw_input_path
                logger.info(
                    "confirm_direct_video_upload skipping transcode: task_id={} source_path={}",
                    task_id,
                    raw_input_path,
                )
            else:
                logger.info(
                    "confirm_direct_video_upload transcoding video: task_id={} source_path={} output_path={}",
                    task_id,
                    raw_input_path,
                    output_mp4_path,
                )
                await TaskService._transcode_local_video_to_mp4(
                    input_path=raw_input_path,
                    output_path=output_mp4_path,
                )
            logger.info(
                "confirm_direct_video_upload uploading transcoded video: task_id={} object_key={}",
                task_id,
                final_object_key,
            )
            await StorageService.upload_local_file(
                tenant_id=tenant_id,
                local_path=str(upload_source_path),
                bucket=target_bucket,
                object_key=final_object_key,
                content_type=TaskService.TASK_VIDEO_DIRECT_UPLOAD_CONTENT_TYPE,
            )
        logger.info(
            "confirm_direct_video_upload completed: task_id={} final_object_key={}",
            task_id,
            final_object_key,
        )
        update_data = {
            "video_id": final_object_key,
            "updated_at": datetime.utcnow(),
        }
        await task.set(update_data)
        task = await Task.get(task.id)
        return await TaskService._to_task_read(task)

    @staticmethod
    async def dispatch_task(
        task_id: PydanticObjectId,
        current_user_id: PydanticObjectId,
    ) -> Optional[TaskRead]:
        task = await Task.get(task_id)
        if not task:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="任务不存在",
            )
        if task.dispatch_status == "dispatched":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="任务已下发，不可重复下发",
            )
        await task.set(
            {
                "dispatch_status": "dispatched",
                "material_confirmer_id": current_user_id,
                "material_confirm_time": datetime.utcnow(),
                "updated_at": datetime.utcnow(),
            }
        )
        task = await Task.get(task.id)
        return await TaskService._to_task_read(task)

    @staticmethod
    async def assign_team_leader(
        task_id: PydanticObjectId,
        assigned_supervisor_emails: List[str],
    ) -> TaskRead:
        task = await Task.get(task_id)
        if not task:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="任务不存在",
            )
        emails = await TaskService._resolve_supervisor_emails(
            assigned_supervisor_emails,
            task.tenant_id,
        )
        await task.set(
            {"assigned_supervisor_emails": emails, "updated_at": datetime.utcnow()}
        )
        task = await Task.get(task.id)
        return await TaskService._to_task_read(task)

    @staticmethod
    async def delete_task(task_id: PydanticObjectId) -> bool:
        task = await Task.get(task_id)
        if not task:
            return False
        await task.set({"status": "DELETE"})
        return True

    @staticmethod
    async def close_task(
        task_id: PydanticObjectId, close_reason: Optional[str] = None
    ) -> Optional[int]:
        task = await Task.get(task_id)
        if not task:
            return None
        recipient_sources = await TaskService._collect_task_close_recipient_sources(
            task
        )
        recipients = await TaskService._resolve_task_close_users(
            task.tenant_id,
            recipient_sources,
        )
        closed_subtask_count = await SubTaskService.close_subtasks_by_task(
            task_id, close_reason
        )
        await task.set(
            {
                "status": "CLOSE",
                "close_reason": close_reason,
                "updated_at": datetime.now(timezone.utc),
            }
        )
        task = await Task.get(task.id)
        if task and recipients:
            task_read = await TaskService._to_task_read(task)
            message = TaskService._build_task_closed_ws_message(task_read)
            await TaskService._dispatch_task_closed_notifications(
                task.tenant_id,
                task.id,
                recipients,
                message,
            )
        logger.info(
            f"关闭任务并自动关闭旗下排期: task_id={task_id}, "
            f"closed_subtask_count={closed_subtask_count}"
        )
        return closed_subtask_count

    @staticmethod
    async def reopen_task(task_id: PydanticObjectId) -> bool:
        task = await Task.get(task_id)
        if not task:
            return False
        await task.set(
            {
                "status": "NORMAL",
                "close_reason": None,
                "updated_at": datetime.utcnow(),
            }
        )
        return True

    @staticmethod
    async def import_tasks_from_excel(
        tenant_id: PydanticObjectId, file_content: bytes
    ) -> List[dict]:
        df = pd.read_excel(io.BytesIO(file_content)).replace({np.nan: None})
        failed_rows = []
        c = 0
        for row in df.to_dict(orient="records"):
            c += 1
            logger.info(f"insert task {c}")
            try:
                out_task_id = TaskService._normalize_out_task_id(row.get("taskid"))
                if out_task_id is None:
                    row["失败原因"] = "任务ID为空"
                    failed_rows.append(row)
                    logger.error(f"任务ID {out_task_id} 为空")
                    continue
                row["taskid"] = out_task_id
                existing_task = await Task.find_one(Task.out_task_id == out_task_id)
                if existing_task and existing_task.tenant_id != tenant_id:
                    row["失败原因"] = "任务ID已在其他组织存在"
                    failed_rows.append(row)
                    logger.error(f"任务ID {out_task_id} 已在其他组织存在")
                    continue
                en_name = ""
                if not existing_task:
                    en_name = await asyncio.to_thread(translate_text, row["name"])
                raw_project_id = row.get("project_id")
                project_name = row.get("project_name") or row.get("project")
                project = None
                project_id = None
                if raw_project_id:
                    try:
                        project_id = PydanticObjectId(raw_project_id)
                        project = await Project.get(project_id)
                        if (
                            not project
                            or project.tenant_id != tenant_id
                            or project.status == "DELETE"
                        ):
                            row["失败原因"] = "项目不存在、已删除或不属于当前组织"
                            failed_rows.append(row)
                            logger.error(
                                f"项目不存在、已删除或不属于当前组织: {raw_project_id}"
                            )
                            continue
                    except Exception:
                        project = await Project.find_one(
                            Project.name == str(raw_project_id),
                            Project.tenant_id == tenant_id,
                            Project.status != "DELETE",
                        )
                        if project:
                            project_id = project.id
                        else:
                            row["失败原因"] = "项目ID格式不正确且未找到匹配项目名称"
                            failed_rows.append(row)
                            logger.error(
                                f"项目ID格式不正确且未找到匹配项目名称: {raw_project_id}"
                            )
                            continue
                else:
                    if project_name:
                        project = await Project.find_one(
                            Project.name == str(project_name),
                            Project.tenant_id == tenant_id,
                            Project.status != "DELETE",
                        )
                        if project:
                            project_id = project.id
                        else:
                            row["失败原因"] = "项目名称不存在"
                            failed_rows.append(row)
                            logger.error(f"项目名称 {project_name} 不存在")
                            continue
                    else:
                        row["失败原因"] = "项目ID为空"
                        failed_rows.append(row)
                        logger.error("项目ID为空")
                        continue
                if not project:
                    row["失败原因"] = "项目不存在"
                    failed_rows.append(row)
                    logger.error("项目不存在")
                    continue
                scene_type = row.get("scene_type")
                if not scene_type:
                    row["失败原因"] = "场景编码为空"
                    failed_rows.append(row)
                    logger.error("场景编码为空")
                    continue
                scene = await Scene.find_one(
                    Scene.code == str(scene_type), Scene.tenant_id == tenant_id
                )
                if not scene:
                    row["失败原因"] = "场景编码不存在"
                    failed_rows.append(row)
                    logger.error(f"场景编码不存在: {scene_type}")
                    continue
                task_data = {
                    "out_task_id": row["taskid"],
                    "name": row["name"],
                    "en_name": en_name,
                    "remark": row.get("remark", None),
                    "project_id": project_id,
                    "time_limit": row.get("time_limit"),
                    "data_count": row["data_count"],
                    "priority": row["priority"],
                    "expected_day_count": row["expected_day_count"],
                    "scene_type": str(scene_type),
                    "device_type": row["device_type"],
                    "arm_count": row["arm_count"],
                    "tenant_id": tenant_id,
                    "task_type": row.get("task_type", "PRO"),
                    "task_usage_type": row.get("task_usage_type", "PROD"),
                }
                if existing_task:
                    update_data = {
                        **task_data,
                        "group_id": task_data["out_task_id"][:12],
                        "updated_at": datetime.utcnow(),
                    }
                    update_data.pop("en_name", None)
                    if task_data["remark"] is None:
                        update_data.pop("remark", None)
                    await existing_task.set(update_data)
                else:
                    t = TaskCreate(**task_data)
                    await TaskService.create_task(t)
            except Exception as e:
                logger.error(e)
                row["失败原因"] = str(e)
                failed_rows.append(row)
        return failed_rows
