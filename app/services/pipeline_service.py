from datetime import datetime, timezone, timedelta
from typing import Any, Dict, Optional

from beanie import PydanticObjectId
from fastapi import HTTPException, status

from app.core.logging_config import logger
from app.models.data import Data
from app.models.task import Task
from app.models.task_gt import TaskGT
from app.schemas.data_schema import DataRead
from app.services.data_service import DataService
from app.services.data_scope_service import DataScopeService
from app.services.task_stats_service import TaskStatsService


class PipelineService:
    PIPELINE_DISPATCH_MAX_LIMIT = 500
    PIPELINE_DISPATCH_LEASE_HOURS = 2
    PIPELINE_DISPATCH_MAX_RETRY_COUNT = 3

    @staticmethod
    def _build_dispatch_available_query(now: datetime) -> Dict[str, Any]:
        return {
            "status": {"$ne": "DELETE"},
            "evaluate_status": "PASS",
            "pipeline_stage": {"$in": ["unlabeled", "failed"]},
            "$and": [
                {
                    "$or": [
                        {"pipeline_retry_count": {"$exists": False}},
                        {
                            "pipeline_retry_count": {
                                "$lt": PipelineService.PIPELINE_DISPATCH_MAX_RETRY_COUNT
                            }
                        },
                    ]
                },
                {
                    "$or": [
                        {"pipeline_dispatch_status": {"$exists": False}},
                        {"pipeline_dispatch_status": None},
                        {"pipeline_dispatch_status": "PENDING"},
                        {
                            "$and": [
                                {"pipeline_dispatch_status": "CLAIMED"},
                                {"pipeline_dispatch_lease_expire_at": {"$lte": now}},
                            ]
                        },
                    ]
                },
            ],
        }

    @staticmethod
    def _build_dispatch_task_gt_stages() -> list[Dict[str, Any]]:
        return [
            {
                "$lookup": {
                    "from": "task",
                    "localField": "task_id",
                    "foreignField": "_id",
                    "as": "_pipeline_task",
                }
            },
            {"$unwind": "$_pipeline_task"},
            {
                "$match": {
                    "_pipeline_task.status": {"$ne": "DELETE"},
                    "_pipeline_task.gt_id": {"$exists": True, "$ne": None},
                }
            },
        ]

    @staticmethod
    async def get_overview_stats(
        tenant_id: PydanticObjectId,
        scope_filter: Optional[dict[str, Any]] = None,
    ) -> Dict[str, int]:
        match_conditions = DataScopeService.and_filters(
            {"tenant_id": tenant_id, "status": {"$ne": "DELETE"}},
            scope_filter,
        )
        rows = await Task.aggregate(
            [
                {"$match": match_conditions},
                {
                    "$lookup": {
                        "from": "task_stats",
                        "localField": "_id",
                        "foreignField": "task_id",
                        "as": "_pipeline_task_stats",
                    }
                },
                {
                    "$unwind": {
                        "path": "$_pipeline_task_stats",
                        "preserveNullAndEmptyArrays": True,
                    }
                },
                {
                    "$project": {
                        "gt_id": 1,
                        "gt_status": {"$ifNull": ["$gt_status", "no_gt"]},
                        "pipeline_claimed_count": {
                            "$ifNull": [
                                "$_pipeline_task_stats.pipeline_claimed_count",
                                0,
                            ]
                        },
                        "pipeline_unlabeled_count": {
                            "$ifNull": [
                                "$_pipeline_task_stats.pipeline_unlabeled_count",
                                0,
                            ]
                        },
                        "pipeline_failed_count": {
                            "$ifNull": [
                                "$_pipeline_task_stats.pipeline_failed_count",
                                0,
                            ]
                        },
                    }
                },
                {
                    "$group": {
                        "_id": None,
                        "task_total_count": {"$sum": 1},
                        "task_no_gt_count": {
                            "$sum": {
                                "$cond": [
                                    {
                                        "$or": [
                                            {"$eq": ["$gt_status", "no_gt"]},
                                            {"$eq": ["$gt_id", None]},
                                        ]
                                    },
                                    1,
                                    0,
                                ]
                            }
                        },
                        "running_task_count": {
                            "$sum": {
                                "$cond": [
                                    {
                                        "$and": [
                                            {"$ne": ["$gt_id", None]},
                                            {"$gt": ["$pipeline_claimed_count", 0]},
                                        ]
                                    },
                                    1,
                                    0,
                                ]
                            }
                        },
                        "queued_task_count": {
                            "$sum": {
                                "$cond": [
                                    {
                                        "$and": [
                                            {"$ne": ["$gt_id", None]},
                                            {"$lte": ["$pipeline_claimed_count", 0]},
                                            {"$gt": ["$pipeline_unlabeled_count", 0]},
                                        ]
                                    },
                                    1,
                                    0,
                                ]
                            }
                        },
                        "failed_task_count": {
                            "$sum": {
                                "$cond": [
                                    {"$gt": ["$pipeline_failed_count", 0]},
                                    1,
                                    0,
                                ]
                            }
                        },
                        "gt_updated_task_count": {
                            "$sum": {
                                "$cond": [
                                    {"$eq": ["$gt_status", "gt_updated"]},
                                    1,
                                    0,
                                ]
                            }
                        },
                    }
                },
                {
                    "$project": {
                        "_id": 0,
                        "task_total_count": 1,
                        "task_no_gt_count": 1,
                        "running_task_count": 1,
                        "queued_task_count": 1,
                        "failed_task_count": 1,
                        "gt_updated_task_count": 1,
                    }
                },
            ]
        ).to_list(length=1)

        if rows:
            return rows[0]
        return {
            "task_total_count": 0,
            "task_no_gt_count": 0,
            "running_task_count": 0,
            "queued_task_count": 0,
            "failed_task_count": 0,
            "gt_updated_task_count": 0,
        }

    @staticmethod
    async def _refresh_task_gt_status(task: Optional[Task], now: datetime) -> None:
        if not task or not task.gt_id:
            return

        stale_or_pending = await Data.find_one(
            {
                "task_id": task.id,
                "tenant_id": task.tenant_id,
                "status": {"$ne": "DELETE"},
                "evaluate_status": "PASS",
                "$or": [
                    {"pipeline_stage": {"$in": ["unlabeled", "failed"]}},
                    {"pipeline_dispatch_status": "CLAIMED"},
                    {
                        "$and": [
                            {"pipeline_stage": {"$nin": ["dead_letter"]}},
                            {"pipeline_gt_id": {"$ne": task.gt_id}},
                        ]
                    },
                ],
            }
        )
        next_status = "gt_updated" if stale_or_pending else "has_gt"
        if task.gt_status != next_status:
            await task.set({"gt_status": next_status, "updated_at": now})
            task.gt_status = next_status

    @staticmethod
    async def _mark_expired_dead_letters(now: datetime) -> None:
        filter_dict = {
            "status": {"$ne": "DELETE"},
            "pipeline_stage": {"$in": ["unlabeled", "failed"]},
            "pipeline_dispatch_status": "CLAIMED",
            "pipeline_dispatch_lease_expire_at": {"$lte": now},
            "pipeline_retry_count": {
                "$gte": PipelineService.PIPELINE_DISPATCH_MAX_RETRY_COUNT
            },
        }
        affected_task_ids = [
            item
            for item in await Data.get_motor_collection().distinct(
                "task_id", filter_dict
            )
            if item
        ]
        await Data.get_motor_collection().update_many(
            filter_dict,
            {
                "$set": {
                    "pipeline_stage": "dead_letter",
                    "pipeline_verdict": "na",
                    "pipeline_error_reason": "Pipeline批跑领取超限且租约过期",
                    "pipeline_reject_reason": None,
                    "pipeline_dispatch_status": "DONE",
                    "pipeline_dispatch_machine_id": None,
                    "pipeline_dispatch_claimed_at": None,
                    "pipeline_dispatch_lease_expire_at": None,
                    "pipeline_updated_at": now,
                }
            },
        )
        if affected_task_ids:
            tasks = await Task.find({"_id": {"$in": affected_task_ids}}).to_list()
            for task in tasks:
                await PipelineService._refresh_task_gt_status(task, now)
                await TaskStatsService.refresh_pipeline_stats_for_task(
                    task.id, task.tenant_id
                )

    @staticmethod
    async def pull_dispatch_data(
        machine_id: str, limit: int = PIPELINE_DISPATCH_MAX_LIMIT
    ) -> Dict[str, Any]:
        machine_id = (machine_id or "").strip()
        if not machine_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="machine_id不能为空"
            )

        target_limit = max(1, min(limit, PipelineService.PIPELINE_DISPATCH_MAX_LIMIT))
        claimed_docs: list[Data] = []
        selected_task: Optional[Task] = None
        selected_gt: Optional[TaskGT] = None
        lease_expire_at: Optional[datetime] = None

        logger.info(
            "pipeline_dispatch_pull 收到请求: "
            f"machine_id={machine_id} requested_limit={target_limit}"
        )

        for _ in range(5):
            if claimed_docs:
                break

            now = datetime.now(timezone.utc)
            await PipelineService._mark_expired_dead_letters(now)
            lease_expire_at = now + timedelta(
                hours=PipelineService.PIPELINE_DISPATCH_LEASE_HOURS
            )
            available_query = PipelineService._build_dispatch_available_query(now)
            candidate_tasks = await Data.aggregate(
                [
                    {"$match": available_query},
                    *PipelineService._build_dispatch_task_gt_stages(),
                    {
                        "$addFields": {
                            "sort_time": {"$ifNull": ["$collect_at", "$created_at"]},
                            "pipeline_priority": {
                                "$ifNull": ["$_pipeline_task.pipeline_priority", 0]
                            },
                        }
                    },
                    {
                        "$sort": {
                            "pipeline_priority": -1,
                            "sort_time": 1,
                            "created_at": 1,
                        }
                    },
                    {
                        "$group": {
                            "_id": "$task_id",
                            "task_id": {"$first": "$task_id"},
                            "out_task_id": {"$first": "$out_task_id"},
                            "gt_id": {"$first": "$_pipeline_task.gt_id"},
                            "pipeline_priority": {"$first": "$pipeline_priority"},
                            "sort_time": {"$first": "$sort_time"},
                            "created_at": {"$first": "$created_at"},
                        }
                    },
                    {
                        "$sort": {
                            "pipeline_priority": -1,
                            "sort_time": 1,
                            "created_at": 1,
                        }
                    },
                    {"$limit": 10},
                ]
            ).to_list()
            if not candidate_tasks:
                break

            for candidate_task in candidate_tasks:
                selected_task_id = candidate_task.get("task_id")
                selected_gt_id = candidate_task.get("gt_id")
                if not selected_task_id or not selected_gt_id:
                    continue

                task = await Task.find_one(
                    Task.id == selected_task_id,
                    Task.status != "DELETE",
                    Task.gt_id == selected_gt_id,
                )
                gt = await TaskGT.find_one(
                    TaskGT.id == selected_gt_id,
                    TaskGT.task_id == selected_task_id,
                )
                if not task or not gt:
                    continue

                candidate_docs = await Data.aggregate(
                    [
                        {"$match": {**available_query, "task_id": selected_task_id}},
                        {
                            "$addFields": {
                                "sort_time": {"$ifNull": ["$collect_at", "$created_at"]}
                            }
                        },
                        {"$sort": {"sort_time": 1, "created_at": 1}},
                        {"$limit": target_limit},
                        {"$project": {"_id": 1}},
                    ]
                ).to_list()
                candidate_ids = [
                    item["_id"] for item in candidate_docs if item.get("_id")
                ]
                if not candidate_ids:
                    continue

                claim_filter = {
                    "_id": {"$in": candidate_ids},
                    **PipelineService._build_dispatch_available_query(now),
                    "task_id": selected_task_id,
                }
                await Data.find(claim_filter).update_many(
                    {
                        "$set": {
                            "pipeline_dispatch_status": "CLAIMED",
                            "pipeline_dispatch_machine_id": machine_id,
                            "pipeline_dispatch_claimed_at": now,
                            "pipeline_dispatch_lease_expire_at": lease_expire_at,
                            "pipeline_updated_at": now,
                        },
                        "$inc": {"pipeline_retry_count": 1},
                    }
                )

                claimed_batch = (
                    await Data.find(
                        {
                            "_id": {"$in": candidate_ids},
                            "pipeline_dispatch_machine_id": machine_id,
                            "pipeline_dispatch_status": "CLAIMED",
                            "task_id": selected_task_id,
                        }
                    )
                    .sort([("collect_at", 1), ("created_at", 1)])
                    .to_list()
                )
                if claimed_batch:
                    claimed_docs.extend(claimed_batch)
                    selected_task = task
                    selected_gt = gt
                    await TaskStatsService.refresh_pipeline_stats_for_task(
                        task.id, task.tenant_id
                    )
                    logger.info(
                        "pipeline_dispatch_pull 本次选择单任务分发: "
                        f"machine_id={machine_id} task_id={selected_task_id} "
                        f"out_task_id={getattr(task, 'out_task_id', None) or '-'} "
                        f"gt_id={selected_gt_id} claimed_count={len(claimed_batch)}"
                    )
                    break

        items = [
            {
                "id": item.id,
                "session_path": item.session_path,
                "tos_bucket": getattr(item, "tos_bucket", None),
                "created_at": item.created_at,
                "collect_at": getattr(item, "collect_at", None),
            }
            for item in claimed_docs
        ]
        return {
            "items": items,
            "count": len(items),
            "task_id": selected_task.id if selected_task else None,
            "out_task_id": getattr(selected_task, "out_task_id", None),
            "gt_id": selected_gt.id if selected_gt else None,
            "gt_label_segments": selected_gt.label_segments if selected_gt else [],
            "lease_expire_at": lease_expire_at if items else None,
        }

    @staticmethod
    async def update_result(data) -> DataRead:
        machine_id = (data.machine_id or "").strip()
        if not machine_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="machine_id不能为空"
            )
        if not data.data_id and not data.session_path:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="data_id和session_path至少需要一个",
            )

        query: Dict[str, Any] = {"_id": data.data_id} if data.data_id else {}
        if not data.data_id and data.session_path:
            query = {"session_path": data.session_path}
        existing = await Data.find_one(query)
        if not existing:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="数据未找到"
            )
        if existing.pipeline_dispatch_status != "CLAIMED":
            raise HTTPException(status_code=400, detail="数据未处于Pipeline领取状态")
        if existing.pipeline_dispatch_machine_id != machine_id:
            raise HTTPException(status_code=403, detail="数据不属于当前批跑机器")

        task = None
        if existing.task_id:
            task = await Task.find_one(Task.id == existing.task_id)
        now = datetime.now(timezone.utc)
        base_update = {
            "pipeline_job_id": data.job_id,
            "pipeline_confidence_score": data.confidence_score,
            "pipeline_dispatch_machine_id": None,
            "pipeline_dispatch_claimed_at": None,
            "pipeline_dispatch_lease_expire_at": None,
            "pipeline_updated_at": now,
        }

        if data.success:
            update_data = {
                **base_update,
                "pipeline_stage": "auto",
                "pipeline_verdict": "unverified",
                "pipeline_gt_id": task.gt_id if task else None,
                "pipeline_label_segments": data.label_segments,
                "pipeline_error_reason": None,
                "pipeline_reject_reason": None,
                "pipeline_dispatch_status": "DONE",
            }
        else:
            retry_count = existing.pipeline_retry_count or 0
            is_dead_letter = (
                retry_count >= PipelineService.PIPELINE_DISPATCH_MAX_RETRY_COUNT
            )
            update_data = {
                **base_update,
                "pipeline_stage": "dead_letter" if is_dead_letter else "failed",
                "pipeline_verdict": "na",
                "pipeline_gt_id": None,
                "pipeline_label_segments": [],
                "pipeline_error_reason": data.error_reason,
                "pipeline_reject_reason": None,
                "pipeline_dispatch_status": "DONE" if is_dead_letter else "PENDING",
            }

        old_existing = existing.model_copy(deep=True)
        await existing.set(update_data)
        refreshed = await Data.get(existing.id)
        await DataService._sync_stats_for_data_change(old_existing, refreshed)
        await PipelineService._refresh_task_gt_status(task, now)
        return DataRead.model_validate(refreshed)

    @staticmethod
    async def review_result(data, reviewer_email: Optional[str] = None) -> DataRead:
        if not data.data_id and not data.session_path:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="data_id和session_path至少需要一个",
            )
        if data.verdict not in {"pass", "reject"}:
            raise HTTPException(status_code=400, detail="verdict只能是pass或reject")

        query: Dict[str, Any] = {"_id": data.data_id} if data.data_id else {}
        if not data.data_id and data.session_path:
            query = {"session_path": data.session_path}
        existing = await Data.find_one(query)
        if not existing:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="数据未找到"
            )
        if existing.pipeline_stage != "auto":
            raise HTTPException(status_code=400, detail="仅支持核验切分成功的数据")

        task = None
        if existing.task_id:
            task = await Task.find_one(Task.id == existing.task_id)
        now = datetime.now(timezone.utc)
        update_data = {
            "pipeline_verdict": data.verdict,
            "pipeline_checked_by": reviewer_email,
            "pipeline_checked_at": now,
            "pipeline_reject_reason": (
                data.reject_reason if data.verdict == "reject" else None
            ),
            "pipeline_updated_at": now,
        }

        old_existing = existing.model_copy(deep=True)
        await existing.set(update_data)
        refreshed = await Data.get(existing.id)
        await DataService._sync_stats_for_data_change(old_existing, refreshed)
        await PipelineService._refresh_task_gt_status(task, now)
        return DataRead.model_validate(refreshed)
