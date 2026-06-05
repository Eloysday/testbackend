from datetime import datetime, timezone
from typing import Any, Iterable, Optional

from beanie import PydanticObjectId
from pymongo import UpdateOne

from app.core.logging_config import logger
from app.models.data import Data
from app.models.data_collection_stats import SubTaskStats, TaskStats
from app.models.task import Task


STAT_FIELDS = [
    "current_data_count",
    "current_pass_data_count",
    "current_unevaluated_data_count",
    "current_data_duration",
    "current_pass_data_duration",
    "current_offline_pass_data_count",
    "current_offline_pass_data_duration",
    "current_evaluate_pass_data_count",
    "current_evaluate_pass_data_duration",
    "current_urdf_acone_pass_data_count",
    "current_urdf_realman_pass_data_count",
    "current_urdf_galaxea_pass_data_count",
    "current_urdf_franka_pass_data_count",
    "current_urdf_x5a_parallel_pass_data_count",
    "current_urdf_xarm6_pass_data_count",
    "current_upload_tos_count",
    "pipeline_total_count",
    "pipeline_unlabeled_count",
    "pipeline_claimed_count",
    "pipeline_auto_count",
    "pipeline_failed_count",
    "pipeline_dead_letter_count",
    "pipeline_unverified_count",
    "pipeline_pass_count",
    "pipeline_reject_count",
    "pipeline_stale_count",
]

PIPELINE_STAT_FIELDS = [
    "pipeline_total_count",
    "pipeline_unlabeled_count",
    "pipeline_claimed_count",
    "pipeline_auto_count",
    "pipeline_failed_count",
    "pipeline_dead_letter_count",
    "pipeline_unverified_count",
    "pipeline_pass_count",
    "pipeline_reject_count",
    "pipeline_stale_count",
]

EMPTY_STATS = {field: 0 for field in STAT_FIELDS}


class TaskStatsService:
    @staticmethod
    def empty_stats() -> dict[str, int]:
        return dict(EMPTY_STATS)

    @staticmethod
    def with_defaults(stats: Optional[dict[str, Any]]) -> dict[str, Any]:
        if not stats:
            return TaskStatsService.empty_stats()
        return {**EMPTY_STATS, **stats}

    @staticmethod
    def _doc_value(doc: Optional[Any], field: str) -> Any:
        if doc is None:
            return None
        if isinstance(doc, dict):
            return doc.get(field)
        return getattr(doc, field, None)

    @staticmethod
    def _active(doc: Optional[Any]) -> bool:
        if doc is None:
            return False
        return TaskStatsService._doc_value(doc, "status") != "DELETE"

    @staticmethod
    def _contribution(doc: Optional[Any]) -> dict[str, int]:
        if not TaskStatsService._active(doc):
            return TaskStatsService.empty_stats()

        duration = int(TaskStatsService._doc_value(doc, "duration") or 0)
        baseline0 = TaskStatsService._doc_value(doc, "baseline0")
        baseline1 = TaskStatsService._doc_value(doc, "baseline1")
        evaluate_status = TaskStatsService._doc_value(doc, "evaluate_status")

        stats = TaskStatsService.empty_stats()
        stats["current_data_count"] = 1
        stats["current_data_duration"] = duration
        if baseline0 == "PASS":
            stats["current_pass_data_count"] = 1
            stats["current_pass_data_duration"] = duration
        if baseline1 in (None, ""):
            stats["current_unevaluated_data_count"] = 1
        if baseline1 == "PASS":
            stats["current_offline_pass_data_count"] = 1
            stats["current_offline_pass_data_duration"] = duration
        if evaluate_status == "PASS":
            stats["current_evaluate_pass_data_count"] = 1
            stats["current_evaluate_pass_data_duration"] = duration
        if TaskStatsService._doc_value(doc, "urdf_acone") == "PASS":
            stats["current_urdf_acone_pass_data_count"] = 1
        if TaskStatsService._doc_value(doc, "urdf_realman") == "PASS":
            stats["current_urdf_realman_pass_data_count"] = 1
        if TaskStatsService._doc_value(doc, "urdf_galaxea") == "PASS":
            stats["current_urdf_galaxea_pass_data_count"] = 1
        if TaskStatsService._doc_value(doc, "urdf_franka") == "PASS":
            stats["current_urdf_franka_pass_data_count"] = 1
        if TaskStatsService._doc_value(doc, "urdf_x5a_parallel") == "PASS":
            stats["current_urdf_x5a_parallel_pass_data_count"] = 1
        if TaskStatsService._doc_value(doc, "urdf_xarm6") == "PASS":
            stats["current_urdf_xarm6_pass_data_count"] = 1
        if TaskStatsService._doc_value(doc, "upload_tos") is True:
            stats["current_upload_tos_count"] = 1
        if evaluate_status == "PASS":
            pipeline_stage = TaskStatsService._doc_value(doc, "pipeline_stage")
            pipeline_verdict = TaskStatsService._doc_value(doc, "pipeline_verdict")
            pipeline_dispatch_status = TaskStatsService._doc_value(
                doc, "pipeline_dispatch_status"
            )
            stats["pipeline_total_count"] = 1
            if pipeline_stage == "unlabeled":
                stats["pipeline_unlabeled_count"] = 1
            if pipeline_dispatch_status == "CLAIMED":
                stats["pipeline_claimed_count"] = 1
            if pipeline_stage == "auto":
                stats["pipeline_auto_count"] = 1
            if pipeline_stage == "failed":
                stats["pipeline_failed_count"] = 1
            if pipeline_stage == "dead_letter":
                stats["pipeline_dead_letter_count"] = 1
            if pipeline_verdict == "unverified":
                stats["pipeline_unverified_count"] = 1
            if pipeline_verdict == "pass":
                stats["pipeline_pass_count"] = 1
            if pipeline_verdict == "reject":
                stats["pipeline_reject_count"] = 1
        return stats

    @staticmethod
    def _delta(old_doc: Optional[Any], new_doc: Optional[Any]) -> dict[str, int]:
        old_stats = TaskStatsService._contribution(old_doc)
        new_stats = TaskStatsService._contribution(new_doc)
        return {field: new_stats[field] - old_stats[field] for field in STAT_FIELDS}

    @staticmethod
    def _has_delta(delta: dict[str, int]) -> bool:
        return any(value != 0 for value in delta.values())

    @staticmethod
    def _pipeline_relevant_changed(
        old_doc: Optional[Any], new_doc: Optional[Any]
    ) -> bool:
        fields = [
            "status",
            "evaluate_status",
            "pipeline_stage",
            "pipeline_dispatch_status",
            "pipeline_gt_id",
            "pipeline_verdict",
            "pipeline_reject_reason",
        ]
        return any(
            TaskStatsService._doc_value(old_doc, field)
            != TaskStatsService._doc_value(new_doc, field)
            for field in fields
        )

    @staticmethod
    async def _resolve_out_task_id(
        task_id: Optional[PydanticObjectId],
    ) -> Optional[str]:
        if task_id is None:
            return None
        task = await Task.get(task_id)
        return task.out_task_id if task else None

    @staticmethod
    async def _apply_task_delta(
        doc: Optional[Any], delta: dict[str, int], now: datetime
    ) -> None:
        task_id = TaskStatsService._doc_value(doc, "task_id")
        tenant_id = TaskStatsService._doc_value(doc, "tenant_id")
        if (
            task_id is None
            or tenant_id is None
            or not TaskStatsService._has_delta(delta)
        ):
            return
        out_task_id = TaskStatsService._doc_value(doc, "out_task_id")
        if not out_task_id:
            out_task_id = await TaskStatsService._resolve_out_task_id(task_id)
        update: dict[str, Any] = {
            "$inc": delta,
            "$set": {
                "tenant_id": tenant_id,
                "task_id": task_id,
                "updated_at": now,
            },
            "$setOnInsert": {"created_at": now},
        }
        if out_task_id:
            update["$set"]["out_task_id"] = out_task_id
        await TaskStats.get_motor_collection().update_one(
            {"task_id": task_id}, update, upsert=True
        )

    @staticmethod
    async def _apply_subtask_delta(
        doc: Optional[Any], delta: dict[str, int], now: datetime
    ) -> None:
        sub_task_id = TaskStatsService._doc_value(doc, "sub_task_id")
        tenant_id = TaskStatsService._doc_value(doc, "tenant_id")
        if (
            sub_task_id is None
            or tenant_id is None
            or not TaskStatsService._has_delta(delta)
        ):
            return
        task_id = TaskStatsService._doc_value(doc, "task_id")
        out_task_id = TaskStatsService._doc_value(doc, "out_task_id")
        if not out_task_id:
            out_task_id = await TaskStatsService._resolve_out_task_id(task_id)
        update: dict[str, Any] = {
            "$inc": delta,
            "$set": {
                "tenant_id": tenant_id,
                "sub_task_id": sub_task_id,
                "task_id": task_id,
                "updated_at": now,
            },
            "$setOnInsert": {"created_at": now},
        }
        if out_task_id:
            update["$set"]["out_task_id"] = out_task_id
        await SubTaskStats.get_motor_collection().update_one(
            {"sub_task_id": sub_task_id}, update, upsert=True
        )

    @staticmethod
    async def sync_for_data_change(
        old_doc: Optional[Any], new_doc: Optional[Any]
    ) -> None:
        now = datetime.now(timezone.utc)
        old_task_id = TaskStatsService._doc_value(old_doc, "task_id")
        new_task_id = TaskStatsService._doc_value(new_doc, "task_id")
        old_sub_task_id = TaskStatsService._doc_value(old_doc, "sub_task_id")
        new_sub_task_id = TaskStatsService._doc_value(new_doc, "sub_task_id")

        if old_task_id == new_task_id:
            await TaskStatsService._apply_task_delta(
                new_doc or old_doc, TaskStatsService._delta(old_doc, new_doc), now
            )
        else:
            await TaskStatsService._apply_task_delta(
                old_doc, TaskStatsService._delta(old_doc, None), now
            )
            await TaskStatsService._apply_task_delta(
                new_doc, TaskStatsService._delta(None, new_doc), now
            )

        if old_sub_task_id == new_sub_task_id:
            await TaskStatsService._apply_subtask_delta(
                new_doc or old_doc, TaskStatsService._delta(old_doc, new_doc), now
            )
        else:
            await TaskStatsService._apply_subtask_delta(
                old_doc, TaskStatsService._delta(old_doc, None), now
            )
            await TaskStatsService._apply_subtask_delta(
                new_doc, TaskStatsService._delta(None, new_doc), now
            )

        if TaskStatsService._pipeline_relevant_changed(old_doc, new_doc):
            affected_task_ids = {
                task_id for task_id in [old_task_id, new_task_id] if task_id is not None
            }
            tenant_id = TaskStatsService._doc_value(
                new_doc, "tenant_id"
            ) or TaskStatsService._doc_value(old_doc, "tenant_id")
            for task_id in affected_task_ids:
                await TaskStatsService.refresh_pipeline_stats_for_task(
                    task_id, tenant_id
                )

    @staticmethod
    async def aggregate_task_stats(
        tenant_id: PydanticObjectId,
        task_ids: Iterable[PydanticObjectId],
        allow_live_fallback: bool = True,
    ) -> dict[PydanticObjectId, dict[str, Any]]:
        ids = list(
            dict.fromkeys(task_id for task_id in task_ids if task_id is not None)
        )
        if not ids:
            return {}
        docs = await TaskStats.find(
            {"tenant_id": tenant_id, "task_id": {"$in": ids}}
        ).to_list()
        stats_map = {
            doc.task_id: TaskStatsService.with_defaults(
                doc.model_dump(exclude={"id", "revision_id"})
            )
            for doc in docs
        }
        missing_ids = [task_id for task_id in ids if task_id not in stats_map]
        if allow_live_fallback and missing_ids:
            stats_map.update(
                await TaskStatsService._aggregate_live_task_stats(
                    tenant_id, missing_ids
                )
            )
        return stats_map

    @staticmethod
    async def aggregate_subtask_stats(
        tenant_id: PydanticObjectId,
        sub_task_ids: Iterable[PydanticObjectId],
    ) -> dict[PydanticObjectId, dict[str, Any]]:
        ids = list(
            dict.fromkeys(
                sub_task_id for sub_task_id in sub_task_ids if sub_task_id is not None
            )
        )
        if not ids:
            return {}
        docs = await SubTaskStats.find(
            {"tenant_id": tenant_id, "sub_task_id": {"$in": ids}}
        ).to_list()
        stats_map = {
            doc.sub_task_id: TaskStatsService.with_defaults(
                doc.model_dump(exclude={"id", "revision_id"})
            )
            for doc in docs
        }
        missing_ids = [
            sub_task_id for sub_task_id in ids if sub_task_id not in stats_map
        ]
        if missing_ids:
            stats_map.update(
                await TaskStatsService._aggregate_live_subtask_stats(
                    tenant_id, missing_ids
                )
            )
        return stats_map

    @staticmethod
    async def _aggregate_live_task_stats(
        tenant_id: PydanticObjectId,
        task_ids: list[PydanticObjectId],
    ) -> dict[PydanticObjectId, dict[str, Any]]:
        rows = await Data.aggregate(
            TaskStatsService._data_stats_pipeline(
                "$task_id",
                {
                    "tenant_id": tenant_id,
                    "status": {"$ne": "DELETE"},
                    "task_id": {"$in": task_ids},
                },
            )
        ).to_list()
        return {
            row["task_id"]: TaskStatsService.with_defaults(row)
            for row in rows
            if row.get("task_id") is not None
        }

    @staticmethod
    async def refresh_pipeline_stats_for_task(
        task_id: Optional[PydanticObjectId],
        tenant_id: Optional[PydanticObjectId] = None,
    ) -> None:
        """按任务重新聚合Pipeline统计并写回TaskStats，用于局部纠偏。"""
        if task_id is None:
            return
        task = await Task.get(task_id)
        if task is None:
            return
        resolved_tenant_id = tenant_id or task.tenant_id
        rows = await Data.aggregate(
            TaskStatsService._data_stats_pipeline(
                "$task_id",
                {
                    "tenant_id": resolved_tenant_id,
                    "status": {"$ne": "DELETE"},
                    "task_id": task_id,
                },
            )
        ).to_list()
        pipeline_payload = {field: 0 for field in PIPELINE_STAT_FIELDS}
        if rows:
            row = TaskStatsService.with_defaults(rows[0])
            pipeline_payload.update(
                {field: row.get(field, 0) for field in PIPELINE_STAT_FIELDS}
            )

        now = datetime.now(timezone.utc)
        await TaskStats.get_motor_collection().update_one(
            {"task_id": task_id},
            {
                "$set": {
                    "tenant_id": resolved_tenant_id,
                    "task_id": task_id,
                    "out_task_id": task.out_task_id,
                    **pipeline_payload,
                    "updated_at": now,
                },
                "$setOnInsert": {"created_at": now},
            },
            upsert=True,
        )

    @staticmethod
    async def _aggregate_live_subtask_stats(
        tenant_id: PydanticObjectId,
        sub_task_ids: list[PydanticObjectId],
    ) -> dict[PydanticObjectId, dict[str, Any]]:
        rows = await Data.aggregate(
            TaskStatsService._data_stats_pipeline(
                "$sub_task_id",
                {
                    "tenant_id": tenant_id,
                    "status": {"$ne": "DELETE"},
                    "sub_task_id": {"$in": sub_task_ids},
                },
            )
        ).to_list()
        return {
            row["sub_task_id"]: TaskStatsService.with_defaults(row)
            for row in rows
            if row.get("sub_task_id") is not None
        }

    @staticmethod
    def _stats_group_stage(group_id: str) -> dict[str, Any]:
        group: dict[str, Any] = {
            "_id": group_id,
            "tenant_id": {"$first": "$tenant_id"},
            "task_id": {"$first": "$task_id"},
            "sub_task_id": {"$first": "$sub_task_id"},
            "out_task_id": {"$first": "$out_task_id"},
        }
        for field in STAT_FIELDS:
            group[field] = {"$sum": f"${field}"}
        return {"$group": group}

    @staticmethod
    def _stats_projection_stage() -> dict[str, Any]:
        projection: dict[str, Any] = {
            "_id": 0,
            "tenant_id": 1,
            "task_id": 1,
            "sub_task_id": 1,
            "out_task_id": 1,
        }
        for field in STAT_FIELDS:
            projection[field] = 1
        return {"$project": projection}

    @staticmethod
    def _data_stats_pipeline(
        group_id: str, match: dict[str, Any]
    ) -> list[dict[str, Any]]:
        return [
            {"$match": match},
            {
                "$lookup": {
                    "from": "task",
                    "localField": "task_id",
                    "foreignField": "_id",
                    "as": "_stats_task",
                }
            },
            {"$unwind": {"path": "$_stats_task", "preserveNullAndEmptyArrays": True}},
            {
                "$project": {
                    "tenant_id": 1,
                    "task_id": 1,
                    "sub_task_id": 1,
                    "out_task_id": 1,
                    "current_data_count": {"$literal": 1},
                    "current_pass_data_count": {
                        "$cond": [{"$eq": ["$baseline0", "PASS"]}, 1, 0]
                    },
                    "current_unevaluated_data_count": {
                        "$cond": [
                            {
                                "$or": [
                                    {"$eq": ["$baseline1", None]},
                                    {"$eq": ["$baseline1", ""]},
                                ]
                            },
                            1,
                            0,
                        ]
                    },
                    "current_data_duration": {"$ifNull": ["$duration", 0]},
                    "current_pass_data_duration": {
                        "$cond": [
                            {"$eq": ["$baseline0", "PASS"]},
                            {"$ifNull": ["$duration", 0]},
                            0,
                        ]
                    },
                    "current_offline_pass_data_count": {
                        "$cond": [{"$eq": ["$baseline1", "PASS"]}, 1, 0]
                    },
                    "current_offline_pass_data_duration": {
                        "$cond": [
                            {"$eq": ["$baseline1", "PASS"]},
                            {"$ifNull": ["$duration", 0]},
                            0,
                        ]
                    },
                    "current_evaluate_pass_data_count": {
                        "$cond": [{"$eq": ["$evaluate_status", "PASS"]}, 1, 0]
                    },
                    "current_evaluate_pass_data_duration": {
                        "$cond": [
                            {"$eq": ["$evaluate_status", "PASS"]},
                            {"$ifNull": ["$duration", 0]},
                            0,
                        ]
                    },
                    "current_urdf_acone_pass_data_count": {
                        "$cond": [{"$eq": ["$urdf_acone", "PASS"]}, 1, 0]
                    },
                    "current_urdf_realman_pass_data_count": {
                        "$cond": [{"$eq": ["$urdf_realman", "PASS"]}, 1, 0]
                    },
                    "current_urdf_galaxea_pass_data_count": {
                        "$cond": [{"$eq": ["$urdf_galaxea", "PASS"]}, 1, 0]
                    },
                    "current_urdf_franka_pass_data_count": {
                        "$cond": [{"$eq": ["$urdf_franka", "PASS"]}, 1, 0]
                    },
                    "current_urdf_x5a_parallel_pass_data_count": {
                        "$cond": [{"$eq": ["$urdf_x5a_parallel", "PASS"]}, 1, 0]
                    },
                    "current_urdf_xarm6_pass_data_count": {
                        "$cond": [{"$eq": ["$urdf_xarm6", "PASS"]}, 1, 0]
                    },
                    "current_upload_tos_count": {
                        "$cond": [{"$eq": ["$upload_tos", True]}, 1, 0]
                    },
                    "pipeline_total_count": {
                        "$cond": [{"$eq": ["$evaluate_status", "PASS"]}, 1, 0]
                    },
                    "pipeline_unlabeled_count": {
                        "$cond": [
                            {
                                "$and": [
                                    {"$eq": ["$evaluate_status", "PASS"]},
                                    {"$eq": ["$pipeline_stage", "unlabeled"]},
                                ]
                            },
                            1,
                            0,
                        ]
                    },
                    "pipeline_claimed_count": {
                        "$cond": [
                            {
                                "$and": [
                                    {"$eq": ["$evaluate_status", "PASS"]},
                                    {
                                        "$eq": [
                                            "$pipeline_dispatch_status",
                                            "CLAIMED",
                                        ]
                                    },
                                ]
                            },
                            1,
                            0,
                        ]
                    },
                    "pipeline_auto_count": {
                        "$cond": [
                            {
                                "$and": [
                                    {"$eq": ["$evaluate_status", "PASS"]},
                                    {"$eq": ["$pipeline_stage", "auto"]},
                                ]
                            },
                            1,
                            0,
                        ]
                    },
                    "pipeline_failed_count": {
                        "$cond": [
                            {
                                "$and": [
                                    {"$eq": ["$evaluate_status", "PASS"]},
                                    {"$eq": ["$pipeline_stage", "failed"]},
                                ]
                            },
                            1,
                            0,
                        ]
                    },
                    "pipeline_dead_letter_count": {
                        "$cond": [
                            {
                                "$and": [
                                    {"$eq": ["$evaluate_status", "PASS"]},
                                    {"$eq": ["$pipeline_stage", "dead_letter"]},
                                ]
                            },
                            1,
                            0,
                        ]
                    },
                    "pipeline_unverified_count": {
                        "$cond": [
                            {
                                "$and": [
                                    {"$eq": ["$evaluate_status", "PASS"]},
                                    {"$eq": ["$pipeline_verdict", "unverified"]},
                                ]
                            },
                            1,
                            0,
                        ]
                    },
                    "pipeline_pass_count": {
                        "$cond": [
                            {
                                "$and": [
                                    {"$eq": ["$evaluate_status", "PASS"]},
                                    {"$eq": ["$pipeline_verdict", "pass"]},
                                ]
                            },
                            1,
                            0,
                        ]
                    },
                    "pipeline_reject_count": {
                        "$cond": [
                            {
                                "$and": [
                                    {"$eq": ["$evaluate_status", "PASS"]},
                                    {"$eq": ["$pipeline_verdict", "reject"]},
                                ]
                            },
                            1,
                            0,
                        ]
                    },
                    "pipeline_stale_count": {
                        "$cond": [
                            {
                                "$and": [
                                    {"$eq": ["$evaluate_status", "PASS"]},
                                    {"$ne": ["$pipeline_stage", "dead_letter"]},
                                    {"$ne": ["$pipeline_gt_id", None]},
                                    {"$ne": ["$_stats_task.gt_id", None]},
                                    {"$ne": ["$pipeline_gt_id", "$_stats_task.gt_id"]},
                                ]
                            },
                            1,
                            0,
                        ]
                    },
                }
            },
            TaskStatsService._stats_group_stage(group_id),
            TaskStatsService._stats_projection_stage(),
        ]

    @staticmethod
    async def recompute_tenant_stats(tenant_id: PydanticObjectId) -> dict[str, int]:
        now = datetime.now(timezone.utc)
        task_rows = await Data.aggregate(
            TaskStatsService._data_stats_pipeline(
                "$task_id",
                {
                    "tenant_id": tenant_id,
                    "status": {"$ne": "DELETE"},
                    "task_id": {"$ne": None},
                },
            )
        ).to_list()
        subtask_rows = await Data.aggregate(
            TaskStatsService._data_stats_pipeline(
                "$sub_task_id",
                {
                    "tenant_id": tenant_id,
                    "status": {"$ne": "DELETE"},
                    "sub_task_id": {"$ne": None},
                },
            )
        ).to_list()
        task_ids = [
            row["task_id"] for row in task_rows if row.get("task_id") is not None
        ]
        sub_task_ids = [
            row["sub_task_id"]
            for row in subtask_rows
            if row.get("sub_task_id") is not None
        ]
        task_ops = [
            UpdateOne(
                {"task_id": row["task_id"]},
                {
                    "$set": {
                        **row,
                        "last_recomputed_at": now,
                        "updated_at": now,
                    },
                    "$setOnInsert": {"created_at": now},
                },
                upsert=True,
            )
            for row in task_rows
            if row.get("task_id") is not None
        ]
        subtask_ops = [
            UpdateOne(
                {"sub_task_id": row["sub_task_id"]},
                {
                    "$set": {
                        **row,
                        "last_recomputed_at": now,
                        "updated_at": now,
                    },
                    "$setOnInsert": {"created_at": now},
                },
                upsert=True,
            )
            for row in subtask_rows
            if row.get("sub_task_id") is not None
        ]
        zero_payload = {field: 0 for field in STAT_FIELDS}
        if task_ops:
            await TaskStats.get_motor_collection().bulk_write(task_ops, ordered=False)
        if subtask_ops:
            await SubTaskStats.get_motor_collection().bulk_write(
                subtask_ops, ordered=False
            )
        stale_task_filter: dict[str, Any] = {"tenant_id": tenant_id}
        if task_ids:
            stale_task_filter["task_id"] = {"$nin": task_ids}
        await TaskStats.get_motor_collection().update_many(
            stale_task_filter,
            {
                "$set": {
                    **zero_payload,
                    "last_recomputed_at": now,
                    "updated_at": now,
                }
            },
        )
        stale_subtask_filter: dict[str, Any] = {"tenant_id": tenant_id}
        if sub_task_ids:
            stale_subtask_filter["sub_task_id"] = {"$nin": sub_task_ids}
        await SubTaskStats.get_motor_collection().update_many(
            stale_subtask_filter,
            {
                "$set": {
                    **zero_payload,
                    "last_recomputed_at": now,
                    "updated_at": now,
                }
            },
        )
        return {"task_updated": len(task_ops), "subtask_updated": len(subtask_ops)}

    @staticmethod
    async def ensure_tenant_stats(tenant_id: Optional[PydanticObjectId]) -> None:
        if tenant_id is None:
            return
        existing_count = await TaskStats.find({"tenant_id": tenant_id}).count()
        if existing_count == 0:
            await TaskStatsService.recompute_tenant_stats(tenant_id)

    @staticmethod
    async def refresh_all_tenant_stats() -> None:
        tenant_ids = await Data.get_motor_collection().distinct(
            "tenant_id", {"status": {"$ne": "DELETE"}}
        )
        logger.info("任务/排期统计纠偏开始: tenant_count={}", len(tenant_ids))
        success_count = 0
        for tenant_id in tenant_ids:
            try:
                await TaskStatsService.recompute_tenant_stats(tenant_id)
                success_count += 1
            except Exception:
                logger.exception("任务/排期统计纠偏失败: tenant_id={}", tenant_id)
        logger.info(
            "任务/排期统计纠偏完成: success_count={} total_target_count={}",
            success_count,
            len(tenant_ids),
        )

    @staticmethod
    async def update_out_task_id_for_task(
        task_id: PydanticObjectId, out_task_id: Optional[str]
    ) -> None:
        now = datetime.now(timezone.utc)
        await TaskStats.find_one({"task_id": task_id}).update(
            {"$set": {"out_task_id": out_task_id, "updated_at": now}}
        )
        await SubTaskStats.find({"task_id": task_id}).update_many(
            {"$set": {"out_task_id": out_task_id, "updated_at": now}}
        )
