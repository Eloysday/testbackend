from datetime import datetime, timezone, timedelta
from typing import Any, Dict, Optional

from beanie import PydanticObjectId
from fastapi import HTTPException, status
from pymongo import ReturnDocument

from app.core.logging_config import logger
from app.models.data import Data
from app.models.pipeline_run_history import PipelineRunHistory
from app.models.task import Task
from app.models.task_gt import TaskGT
from app.schemas.data_schema import DataRead
from app.schemas.pipeline_schema import PipelineHistoryItem
from app.schemas.response import PaginationModel
from app.services.data_service import DataService
from app.services.data_scope_service import DataScopeService
from app.services.task_stats_service import TaskStatsService


class PipelineService:
    PIPELINE_DISPATCH_MAX_LIMIT = 500
    PIPELINE_DISPATCH_LEASE_HOURS = 2
    PIPELINE_DISPATCH_MAX_RETRY_COUNT = 3
    PIPELINE_HISTORY_LIST_PROJECTION = {
        "_id": 1,
        "task_id": 1,
        "out_task_id": 1,
        "data_id": 1,
        "session_path": 1,
        "tos_bucket": 1,
        "pipeline_batch_id": 1,
        "gt_id": 1,
        "attempt_no": 1,
        "pipeline_stage": 1,
        "pipeline_verdict": 1,
        "pipeline_gt_id": 1,
        "pipeline_confidence_score": 1,
        "pipeline_error_reason": 1,
        "pipeline_dispatch_status": 1,
        "pipeline_dispatch_machine_id": 1,
        "pipeline_dispatch_claimed_at": 1,
        "pipeline_dispatch_lease_expire_at": 1,
        "pipeline_checked_by": 1,
        "pipeline_checked_at": 1,
        "pipeline_reject_reason": 1,
        "pipeline_updated_at": 1,
        "created_at": 1,
        "updated_at": 1,
    }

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
    async def _close_open_history_records(
        data_ids: list[PydanticObjectId],
        now: datetime,
        error_reason: Optional[str] = None,
        pipeline_stage: Optional[str] = None,
        pipeline_verdict: Optional[str] = None,
        tenant_id: Optional[PydanticObjectId] = None,
    ) -> None:
        if not data_ids:
            return

        filter_dict: Dict[str, Any] = {
            "data_id": {"$in": data_ids},
            "pipeline_dispatch_status": "CLAIMED",
        }
        if tenant_id is not None:
            filter_dict["tenant_id"] = tenant_id

        update_data: Dict[str, Any] = {
            "pipeline_dispatch_status": "DONE",
            "pipeline_updated_at": now,
            "updated_at": now,
        }
        if error_reason is not None:
            update_data["pipeline_error_reason"] = error_reason
        if pipeline_stage is not None:
            update_data["pipeline_stage"] = pipeline_stage
        if pipeline_verdict is not None:
            update_data["pipeline_verdict"] = pipeline_verdict

        await PipelineRunHistory.find(filter_dict).update_many({"$set": update_data})

    @staticmethod
    async def _create_claim_history_records(
        claimed_docs: list[Data],
        task: Optional[Task],
        gt: Optional[TaskGT],
        pipeline_batch_id: int,
        now: datetime,
    ) -> None:
        if not claimed_docs:
            return

        histories = [
            PipelineRunHistory(
                tenant_id=item.tenant_id,
                task_id=item.task_id,
                out_task_id=getattr(task, "out_task_id", None) or item.out_task_id,
                data_id=item.id,
                session_path=item.session_path,
                tos_bucket=getattr(item, "tos_bucket", None),
                pipeline_batch_id=pipeline_batch_id,
                gt_id=gt.id if gt else getattr(task, "gt_id", None),
                attempt_no=item.pipeline_retry_count or 0,
                pipeline_stage=item.pipeline_stage,
                pipeline_verdict=item.pipeline_verdict,
                pipeline_gt_id=item.pipeline_gt_id,
                pipeline_label_segments=list(item.pipeline_label_segments or []),
                pipeline_confidence_score=item.pipeline_confidence_score,
                pipeline_error_reason=item.pipeline_error_reason,
                pipeline_dispatch_status=item.pipeline_dispatch_status,
                pipeline_dispatch_machine_id=item.pipeline_dispatch_machine_id,
                pipeline_dispatch_claimed_at=item.pipeline_dispatch_claimed_at,
                pipeline_dispatch_lease_expire_at=item.pipeline_dispatch_lease_expire_at,
                pipeline_checked_by=item.pipeline_checked_by,
                pipeline_checked_at=item.pipeline_checked_at,
                pipeline_reject_reason=item.pipeline_reject_reason,
                pipeline_updated_at=item.pipeline_updated_at or now,
                created_at=now,
                updated_at=now,
            )
            for item in claimed_docs
        ]
        await PipelineRunHistory.insert_many(histories, ordered=False)

    @staticmethod
    async def _allocate_task_batch_id(task: Task) -> int:
        collection = Task.get_motor_collection()
        initialized = await collection.find_one_and_update(
            {
                "_id": task.id,
                "tenant_id": task.tenant_id,
                "$or": [
                    {"pipeline_last_batch_id": {"$exists": False}},
                    {"pipeline_last_batch_id": None},
                    {"pipeline_last_batch_id": -1},
                ],
            },
            {"$set": {"pipeline_last_batch_id": 0}},
            return_document=ReturnDocument.AFTER,
        )
        if initialized is not None:
            task.pipeline_last_batch_id = int(
                initialized.get("pipeline_last_batch_id", 0)
            )
            return task.pipeline_last_batch_id

        updated = await collection.find_one_and_update(
            {
                "_id": task.id,
                "tenant_id": task.tenant_id,
            },
            {"$inc": {"pipeline_last_batch_id": 1}},
            return_document=ReturnDocument.AFTER,
        )
        if updated is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="任务不存在"
            )
        task.pipeline_last_batch_id = int(updated.get("pipeline_last_batch_id", 0))
        return task.pipeline_last_batch_id

    @staticmethod
    async def _get_active_history_record(
        data_id: PydanticObjectId,
        tenant_id: Optional[PydanticObjectId] = None,
    ) -> Optional[PipelineRunHistory]:
        filter_dict: Dict[str, Any] = {
            "data_id": data_id,
            "pipeline_dispatch_status": "CLAIMED",
        }
        if tenant_id is not None:
            filter_dict["tenant_id"] = tenant_id
        docs = (
            await PipelineRunHistory.find(filter_dict)
            .sort([("created_at", -1)])
            .limit(1)
            .to_list()
        )
        return docs[0] if docs else None

    @staticmethod
    async def _get_latest_history_record(
        data_id: PydanticObjectId,
        tenant_id: Optional[PydanticObjectId] = None,
    ) -> Optional[PipelineRunHistory]:
        filter_dict: Dict[str, Any] = {"data_id": data_id}
        if tenant_id is not None:
            filter_dict["tenant_id"] = tenant_id
        docs = (
            await PipelineRunHistory.find(filter_dict)
            .sort([("created_at", -1)])
            .limit(1)
            .to_list()
        )
        return docs[0] if docs else None

    @staticmethod
    async def _get_accessible_task(
        task_id: PydanticObjectId,
        tenant_id: PydanticObjectId,
        scope_filter: Optional[dict[str, Any]] = None,
    ) -> Task:
        match_conditions = DataScopeService.and_filters(
            {
                "_id": task_id,
                "tenant_id": tenant_id,
                "status": {"$ne": "DELETE"},
            },
            scope_filter,
        )
        task = await Task.find_one(match_conditions)
        if not task:
            raise HTTPException(status_code=404, detail="任务不存在或无权限访问")
        return task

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
    async def list_history(
        tenant_id: PydanticObjectId,
        task_id: PydanticObjectId,
        current: int = 1,
        size: int = 20,
        pipeline_batch_id: Optional[int] = None,
        scope_filter: Optional[dict[str, Any]] = None,
    ) -> PaginationModel[PipelineHistoryItem]:
        await PipelineService._get_accessible_task(task_id, tenant_id, scope_filter)

        filter_dict: Dict[str, Any] = {
            "tenant_id": tenant_id,
            "task_id": task_id,
        }
        if pipeline_batch_id is not None:
            filter_dict["pipeline_batch_id"] = pipeline_batch_id

        collection = PipelineRunHistory.get_motor_collection()
        total = await collection.count_documents(filter_dict)
        docs = (
            await collection.find(
                filter_dict, PipelineService.PIPELINE_HISTORY_LIST_PROJECTION
            )
            .sort([("pipeline_batch_id", -1), ("created_at", -1)])
            .skip(size * (current - 1))
            .limit(size)
            .to_list(length=size)
        )

        items: list[PipelineHistoryItem] = []
        for doc in docs:
            doc["id"] = doc.pop("_id")
            items.append(PipelineHistoryItem.model_validate(doc))

        return PaginationModel(total=total, current=current, size=size, items=items)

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
        expired_rows = await Data.aggregate(
            [
                {"$match": filter_dict},
                {"$project": {"_id": 1, "task_id": 1}},
            ]
        ).to_list()
        affected_data_ids = [item["_id"] for item in expired_rows if item.get("_id")]
        affected_task_ids = list(
            {item["task_id"] for item in expired_rows if item.get("task_id")}
        )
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
        await PipelineService._close_open_history_records(
            data_ids=affected_data_ids,
            now=now,
            error_reason="Pipeline批跑领取超限且租约过期",
            pipeline_stage="dead_letter",
            pipeline_verdict="na",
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
        selected_pipeline_batch_id: Optional[int] = None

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
                    pipeline_batch_id = await PipelineService._allocate_task_batch_id(
                        task
                    )
                    claimed_ids = [item.id for item in claimed_batch if item.id]
                    await Data.find({"_id": {"$in": claimed_ids}}).update_many(
                        {"$set": {"pipeline_batch_id": pipeline_batch_id}}
                    )
                    for item in claimed_batch:
                        item.pipeline_batch_id = pipeline_batch_id
                    await PipelineService._close_open_history_records(
                        data_ids=claimed_ids,
                        now=now,
                        error_reason="Pipeline批跑任务被重新领取，关闭旧领取记录",
                        tenant_id=task.tenant_id,
                    )
                    await PipelineService._create_claim_history_records(
                        claimed_docs=claimed_batch,
                        task=task,
                        gt=gt,
                        pipeline_batch_id=pipeline_batch_id,
                        now=now,
                    )
                    claimed_docs.extend(claimed_batch)
                    selected_task = task
                    selected_gt = gt
                    selected_pipeline_batch_id = pipeline_batch_id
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
            "pipeline_batch_id": selected_pipeline_batch_id,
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
        history_record = await PipelineService._get_active_history_record(
            existing.id,
            existing.tenant_id,
        )
        if history_record:
            history_update = {
                "pipeline_confidence_score": data.confidence_score,
                "pipeline_stage": update_data["pipeline_stage"],
                "pipeline_verdict": update_data["pipeline_verdict"],
                "pipeline_gt_id": update_data["pipeline_gt_id"],
                "pipeline_label_segments": update_data["pipeline_label_segments"],
                "pipeline_error_reason": update_data["pipeline_error_reason"],
                "pipeline_reject_reason": update_data["pipeline_reject_reason"],
                "pipeline_dispatch_status": "DONE",
                "pipeline_updated_at": now,
                "updated_at": now,
            }
            await history_record.set(history_update)
        else:
            logger.warning(
                "pipeline_result_callback 未找到对应历史记录: data_id={} machine_id={}",
                existing.id,
                machine_id,
            )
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
        history_record = await PipelineService._get_latest_history_record(
            existing.id,
            existing.tenant_id,
        )
        if history_record:
            await history_record.set(
                {
                    "pipeline_verdict": data.verdict,
                    "pipeline_checked_by": reviewer_email,
                    "pipeline_checked_at": now,
                    "pipeline_reject_reason": (
                        data.reject_reason if data.verdict == "reject" else None
                    ),
                    "pipeline_updated_at": now,
                    "updated_at": now,
                }
            )
        else:
            logger.warning(
                "pipeline_review 未找到对应历史记录: data_id={} reviewer_email={}",
                existing.id,
                reviewer_email or "-",
            )
        refreshed = await Data.get(existing.id)
        await DataService._sync_stats_for_data_change(old_existing, refreshed)
        await PipelineService._refresh_task_gt_status(task, now)
        return DataRead.model_validate(refreshed)
