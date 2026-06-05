import re
from typing import List, Optional
from beanie import PydanticObjectId
from app.models.task import (
    Task,
)
from app.models.data import Data
from app.models.sub_task import (
    SubTask,
    Bg,
)
from app.schemas.response import PaginationModel
from app.schemas.task_schema import (
    SubTaskWithDetails,
)
from app.schemas.sub_task_schema import (
    SubTaskCreate,
    SubTaskUpdate,
    TaskWithDetails,
    SubTaskTinyOut,
    SubTaskRead,
)
from datetime import datetime, date
from app.core.logging_config import logger
import pandas as pd
import io
import numpy as np
import json
from app.utils.utc_util import date_to_utc_range, today_utc_range
from app.services.data_scope_service import DataScopeService
from app.services.data_stats_service import DataStatsService
from app.services.tag_service import TagService
from app.services.tos_config_service import TOSConfigService
from fastapi import HTTPException, status


class SubTaskService:
    @staticmethod
    async def _fill_default_upload_config_ids(
        tenant_id: PydanticObjectId, results: list[dict]
    ) -> None:
        if not results or all(result.get("upload_config_ids") for result in results):
            return
        try:
            default_config = await TOSConfigService.resolve_secret_config(tenant_id)
            default_config_id = getattr(default_config, "config_id", None)
        except Exception as exc:
            logger.warning(
                "查询默认上传配置失败，today_tasks 返回空 upload_config_ids | "
                f"tenant_id={tenant_id} error={exc}"
            )
            return
        if not default_config_id:
            return
        for result in results:
            if not result.get("upload_config_ids"):
                result["upload_config_ids"] = [default_config_id]

    @staticmethod
    async def _ensure_task_and_subtask_editable(
        task: Optional[Task] = None,
        subtask: Optional[SubTask] = None,
        target_task_id: Optional[PydanticObjectId] = None,
    ) -> Task:
        resolved_task = task
        if resolved_task is None:
            lookup_task_id = target_task_id or getattr(subtask, "task_id", None)
            if not lookup_task_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="排期缺少归属任务，无法继续操作",
                )
            resolved_task = await Task.get(lookup_task_id)
        if not resolved_task or resolved_task.status in {"CLOSE", "DELETE"}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="归属任务已关闭或删除，不能修改排期",
            )
        if subtask and subtask.status in {"CLOSE", "DELETE"}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="排期已关闭或删除，不能继续操作",
            )
        return resolved_task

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
    def _subtask_status(
        task_status: str, subtask_status: str, data_count: int, completed_count: int
    ) -> str:
        if task_status == "CLOSE":
            return "CLOSE"
        if subtask_status != "NORMAL":
            return subtask_status
        return "UNCOMPLETE" if completed_count < data_count else "COMPLETE"

    @staticmethod
    async def _to_subtask_read(subtask: Optional[SubTask]) -> Optional[SubTaskRead]:
        if not subtask:
            return None
        stats_map = await DataStatsService.aggregate_subtask_stats(
            subtask.tenant_id, [subtask.id]
        )
        payload = subtask.model_dump(exclude_none=True)
        payload.update(DataStatsService.with_defaults(stats_map.get(subtask.id)))
        return SubTaskRead(**payload)

    @staticmethod
    async def create_subtask(
        task_data: SubTaskCreate,
        created_by: Optional[str] = None,
    ) -> SubTaskRead:
        await SubTaskService._ensure_task_and_subtask_editable(
            target_task_id=task_data.task_id
        )
        payload = task_data.model_dump(exclude_none=True)
        payload["created_by"] = created_by
        t = SubTask(**payload)
        await t.insert()
        return await SubTaskService._to_subtask_read(t)

    @staticmethod
    async def list_subtasks(task_id: PydanticObjectId) -> list:
        task = await Task.get(task_id)
        pipeline = [
            {"$match": {"task_id": task_id, "status": {"$ne": "DELETE"}}},
            {
                "$lookup": {
                    "from": "user",
                    "localField": "user",
                    "foreignField": "email",
                    "as": "user_info",
                }
            },
            {"$set": {"user_info": {"$arrayElemAt": ["$user_info", 0]}}},
            {
                "$addFields": {
                    "id": "$_id",
                    "user_name": "$user_info.nickname",
                    "tag_ids": "$tag_ids",
                }
            },
            {
                "$project": {
                    "_id": 0,
                    "user_info": 0,
                }
            },
        ]
        docs = await SubTask.aggregate(pipeline).to_list()
        stats_map = (
            await DataStatsService.aggregate_subtask_stats(
                task.tenant_id,
                [doc["id"] for doc in docs],
            )
            if docs and task
            else {}
        )
        for doc in docs:
            doc.update(DataStatsService.with_defaults(stats_map.get(doc["id"])))
        return docs

    # 更详细
    @staticmethod
    async def list_sub_tasks_detail(
        tenant_id: PydanticObjectId,
        start_date: Optional[date] = None,
        task_id: Optional[PydanticObjectId] = None,
        project_id: Optional[PydanticObjectId] = None,
        task_type: Optional[str] = None,
        priority: Optional[int] = None,
        complete: Optional[bool] = None,
        task_tag_ids: Optional[List[PydanticObjectId]] = None,
        subtask_tag_ids: Optional[List[PydanticObjectId]] = None,
        include_tag_detail: bool = False,
        scope_filter: Optional[dict] = None,
    ) -> list[SubTaskWithDetails]:
        match_conditions = {
            "status": {"$ne": "DELETE"},
            "tenant_id": tenant_id,
        }
        if start_date is not None:
            start, end = date_to_utc_range(start_date)
            match_conditions["start_date"] = {"$gte": start, "$lt": end}
        if task_id is not None:
            match_conditions["task_id"] = task_id
        if subtask_tag_ids is not None:
            match_conditions["tag_ids"] = {"$in": subtask_tag_ids}
        match_conditions = DataScopeService.and_filters(match_conditions, scope_filter)

        pipeline: list[dict] = [
            {"$match": match_conditions},
            {
                "$lookup": {
                    "from": "task",
                    "localField": "task_id",
                    "foreignField": "_id",
                    "as": "task_doc",
                }
            },
            {"$unwind": "$task_doc"},
        ]

        if project_id is not None:
            pipeline.append({"$match": {"task_doc.project_id": project_id}})
        if task_type is not None:
            pipeline.append({"$match": {"task_doc.task_type": task_type}})
        if priority is not None:
            pipeline.append({"$match": {"task_doc.priority": priority}})
        if task_tag_ids is not None:
            pipeline.append({"$match": {"task_doc.tag_ids": {"$in": task_tag_ids}}})

        pipeline.extend(
            [
                {
                    "$lookup": {
                        "from": "user",
                        "localField": "user",
                        "foreignField": "email",
                        "as": "user_doc",
                    }
                },
                {
                    "$lookup": {
                        "from": "scene",
                        "let": {
                            "scene_code": "$task_doc.scene_type",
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
                                                "$eq": [
                                                    "$tenant_id",
                                                    "$$current_tenant_id",
                                                ]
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
                    "$project": {
                        "subtask": {
                            "id": "$_id",
                            "task_id": "$task_id",
                            "remark": "$remark",
                            "created_at": "$created_at",
                            "updated_at": "$updated_at",
                            "data_count": "$data_count",
                            "user": "$user",
                            "workstation": "$workstation",
                            "computer_sn": "$computer_sn",
                            "start_date": "$start_date",
                            "status": "$status",
                            "bgs": "$bgs",
                            "manual_performance_level": "$manual_performance_level",
                            "image_ids": "$image_ids",
                            "tag_ids": "$tag_ids",
                        },
                        "task": {
                            "id": "$task_doc._id",
                            "project_id": "$task_doc.project_id",
                            "scene_type": "$task_doc.scene_type",
                            "scene_name": {"$arrayElemAt": ["$scene_info.name", 0]},
                            "device_type": "$task_doc.device_type",
                            "out_task_id": "$task_doc.out_task_id",
                            "name": "$task_doc.name",
                            "en_name": "$task_doc.en_name",
                            "remark": "$task_doc.remark",
                            "arm_count": "$task_doc.arm_count",
                            "video_id": "$task_doc.video_id",
                            "created_at": "$task_doc.created_at",
                            "updated_at": "$task_doc.updated_at",
                            "time_limit": "$task_doc.time_limit",
                            "data_count": "$task_doc.data_count",
                            "priority": "$task_doc.priority",
                            "expected_day_count": "$task_doc.expected_day_count",
                            "status": "$task_doc.status",
                            "tag_ids": "$task_doc.tag_ids",
                            "task_type": "$task_doc.task_type",
                            "instant_evaluation_enabled": "$task_doc.instant_evaluation_enabled",
                            "data_source": "$task_doc.data_source",
                            "tenant_id": "$task_doc.tenant_id",
                            "dispatch_status": "$task_doc.dispatch_status",
                            "assigned_supervisor_emails": "$task_doc.assigned_supervisor_emails",
                            "deadline": "$task_doc.deadline",
                            "material_confirmer_id": "$task_doc.material_confirmer_id",
                            "material_confirm_time": "$task_doc.material_confirm_time",
                        },
                        "user": {
                            "$cond": {
                                "if": {"$gt": [{"$size": "$user_doc"}, 0]},
                                "then": {
                                    "id": {
                                        "$toString": {
                                            "$arrayElemAt": ["$user_doc._id", 0]
                                        }
                                    },
                                    "email": {"$arrayElemAt": ["$user_doc.email", 0]},
                                    "nickname": {
                                        "$arrayElemAt": ["$user_doc.nickname", 0]
                                    },
                                    "phone": {"$arrayElemAt": ["$user_doc.phone", 0]},
                                    "avatar": {"$arrayElemAt": ["$user_doc.avatar", 0]},
                                },
                                "else": None,
                            }
                        },
                        "_id": 0,
                    }
                },
                {"$sort": {"subtask.workstation": 1}},
            ]
        )

        results = await SubTask.aggregate(pipeline).to_list()
        task_stats_map = await DataStatsService.aggregate_task_stats(
            tenant_id,
            [r["task"]["id"] for r in results],
        )
        subtask_stats_map = await DataStatsService.aggregate_subtask_stats(
            tenant_id,
            [r["subtask"]["id"] for r in results],
        )
        enriched_results = []
        for result in results:
            task_stats = DataStatsService.with_defaults(
                task_stats_map.get(result["task"]["id"])
            )
            subtask_stats = DataStatsService.with_defaults(
                subtask_stats_map.get(result["subtask"]["id"])
            )
            result["task"].update(task_stats)
            result["subtask"].update(subtask_stats)
            instant_evaluation_enabled = result["task"].get(
                "instant_evaluation_enabled", True
            )
            task_completed_count = DataStatsService.get_collection_completed_count(
                task_stats, instant_evaluation_enabled
            )
            subtask_completed_count = DataStatsService.get_collection_completed_count(
                subtask_stats, instant_evaluation_enabled
            )
            result["task"]["status"] = (
                result["task"]["status"]
                if result["task"]["status"] != "NORMAL"
                else (
                    "UNCOMPLETE"
                    if task_completed_count < result["task"]["data_count"]
                    else "COMPLETE"
                )
            )
            result["subtask"]["status"] = SubTaskService._subtask_status(
                result["task"]["status"],
                result["subtask"]["status"],
                result["subtask"]["data_count"],
                subtask_completed_count,
            )
            if (
                complete is True
                and subtask_completed_count < result["subtask"]["data_count"]
            ):
                continue
            if (
                complete is False
                and subtask_completed_count >= result["subtask"]["data_count"]
            ):
                continue
            enriched_results.append(result)
        results = enriched_results
        items = [SubTaskWithDetails.model_validate(r) for r in results]
        if include_tag_detail:
            tag_ids_all: List[PydanticObjectId] = []
            for item in items:
                tag_ids_all.extend(item.task.tag_ids or [])
                tag_ids_all.extend(item.subtask.tag_ids or [])
            tag_path_map = await TagService.get_tag_path_map(tenant_id, tag_ids_all)
            for item in items:
                task_paths = [
                    tag_path_map.get(str(tid), "")
                    for tid in (item.task.tag_ids or [])
                    if tag_path_map.get(str(tid), "")
                ]
                subtask_paths = [
                    tag_path_map.get(str(tid), "")
                    for tid in (item.subtask.tag_ids or [])
                    if tag_path_map.get(str(tid), "")
                ]
                item.task.tag_paths = task_paths
                item.task.tag_names = [p.split("/")[-1] for p in task_paths]
                item.subtask.tag_paths = subtask_paths
                item.subtask.tag_names = [p.split("/")[-1] for p in subtask_paths]
        return items

    # 采集员查询今日任务, 只查找今天的排期
    @staticmethod
    async def list_today_tasks(
        tenant_id: PydanticObjectId,
        workstation: str,
        email: str,
        task_type: Optional[str] = None,
        include_tag_detail: bool = False,
    ) -> list[TaskWithDetails]:
        start, end = today_utc_range()
        pipeline = [
            {
                "$match": {
                    "start_date": {"$gte": start, "$lt": end},
                    "workstation": workstation,
                    "status": {"$nin": ["DELETE", "CLOSE"]},
                    "tenant_id": tenant_id,
                }
            },
            {
                "$lookup": {
                    "from": "task",
                    "localField": "task_id",
                    "foreignField": "_id",
                    "as": "task_doc",
                }
            },
            {"$unwind": "$task_doc"},
            {"$match": {"task_doc.status": {"$nin": ["DELETE", "CLOSE"]}}},
            *(
                [{"$match": {"task_doc.task_type": task_type}}]
                if task_type is not None
                else []
            ),
            {
                "$lookup": {
                    "from": "scene",
                    "let": {
                        "scene_code": "$task_doc.scene_type",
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
                "$unwind": {
                    "path": "$scene_info",
                    "preserveNullAndEmptyArrays": True,
                }
            },
            {
                "$project": {
                    "sub_task_id": "$_id",
                    "data_count": "$data_count",
                    "workstation": "$workstation",
                    "computer_sn": "$computer_sn",
                    "start_date": "$start_date",
                    "bgs": "$bgs",
                    "manual_performance_level": "$manual_performance_level",
                    "task_id": "$task_doc._id",
                    "project_id": "$task_doc.project_id",
                    "scene_type": "$task_doc.scene_type",
                    "scene_name": {"$ifNull": ["$scene_info.name", None]},
                    "device_type": "$task_doc.device_type",
                    "out_task_id": "$task_doc.out_task_id",
                    "group_id": "$task_doc.group_id",
                    "name": "$task_doc.name",
                    "en_name": "$task_doc.en_name",
                    "remark": "$task_doc.remark",
                    "arm_count": "$task_doc.arm_count",
                    "video_id": "$task_doc.video_id",
                    "time_limit": "$task_doc.time_limit",
                    "priority": "$task_doc.priority",
                    "expected_day_count": "$task_doc.expected_day_count",
                    "image_ids": "$image_ids",
                    "task_data_count": "$task_doc.data_count",
                    "tag_ids": "$task_doc.tag_ids",
                    "task_type": "$task_doc.task_type",
                    "instant_evaluation_enabled": "$task_doc.instant_evaluation_enabled",
                    "data_source": "$task_doc.data_source",
                    "upload_config_ids": "$task_doc.upload_config_ids",
                    "task_status": "$task_doc.status",
                    "subtask_status": "$status",
                    "_id": 0,
                }
            },
        ]
        results = await SubTask.aggregate(pipeline).to_list()
        try:
            config = await TOSConfigService.resolve_secret_config(tenant_id)
            public_base_url = TOSConfigService.get_public_base_url(config)
        except Exception:
            public_base_url = None
        task_stats_map = await DataStatsService.aggregate_task_stats(
            tenant_id, [r["task_id"] for r in results]
        )
        subtask_stats_map = await DataStatsService.aggregate_subtask_stats(
            tenant_id, [r["sub_task_id"] for r in results]
        )
        for result in results:
            task_stats = DataStatsService.with_defaults(
                task_stats_map.get(result["task_id"])
            )
            subtask_stats = DataStatsService.with_defaults(
                subtask_stats_map.get(result["sub_task_id"])
            )
            result.update(subtask_stats)
            result["task_current_data_count"] = task_stats["current_data_count"]
            result["task_current_pass_data_count"] = task_stats[
                "current_pass_data_count"
            ]
            result["task_current_unevaluated_data_count"] = task_stats[
                "current_unevaluated_data_count"
            ]
            result["task_current_offline_pass_data_count"] = task_stats[
                "current_offline_pass_data_count"
            ]
            result["task_current_evaluate_pass_data_count"] = task_stats[
                "current_evaluate_pass_data_count"
            ]
            result["task_current_urdf_acone_pass_data_count"] = task_stats[
                "current_urdf_acone_pass_data_count"
            ]
            result["task_current_urdf_realman_pass_data_count"] = task_stats[
                "current_urdf_realman_pass_data_count"
            ]
            result["task_current_urdf_galaxea_pass_data_count"] = task_stats[
                "current_urdf_galaxea_pass_data_count"
            ]
            result["task_current_urdf_franka_pass_data_count"] = task_stats[
                "current_urdf_franka_pass_data_count"
            ]
            result["task_current_urdf_x5a_parallel_pass_data_count"] = task_stats[
                "current_urdf_x5a_parallel_pass_data_count"
            ]
            result["task_current_urdf_xarm6_pass_data_count"] = task_stats[
                "current_urdf_xarm6_pass_data_count"
            ]
            result["task_current_upload_tos_count"] = task_stats[
                "current_upload_tos_count"
            ]
            task_completed_count = DataStatsService.get_collection_completed_count(
                task_stats,
                result.get("instant_evaluation_enabled", True),
            )
            subtask_completed_count = DataStatsService.get_collection_completed_count(
                subtask_stats,
                result.get("instant_evaluation_enabled", True),
            )
            result["task_status"] = (
                result["task_status"]
                if result["task_status"] != "NORMAL"
                else (
                    "UNCOMPLETE"
                    if task_completed_count < result["task_data_count"]
                    else "COMPLETE"
                )
            )
            result["subtask_status"] = SubTaskService._subtask_status(
                result["task_status"],
                result["subtask_status"],
                result["data_count"],
                subtask_completed_count,
            )
            result["video_url"] = SubTaskService._build_video_url(
                result.get("video_id"),
                public_base_url=public_base_url,
            )
        await SubTaskService._fill_default_upload_config_ids(tenant_id, results)
        items = [TaskWithDetails.model_validate(r) for r in results]
        if include_tag_detail:
            tag_ids_all: List[PydanticObjectId] = []
            for item in items:
                tag_ids_all.extend(item.tag_ids or [])
            tag_path_map = await TagService.get_tag_path_map(tenant_id, tag_ids_all)
            for item in items:
                paths = [
                    tag_path_map.get(str(tid), "")
                    for tid in (item.tag_ids or [])
                    if tag_path_map.get(str(tid), "")
                ]
                item.tag_paths = paths
                item.tag_names = [p.split("/")[-1] for p in paths]
        return items

    @staticmethod
    async def _list_tasks_by_user_in_range(
        tenant_id: PydanticObjectId,
        email: str,
        start: datetime,
        end: datetime,
        task_type: Optional[str] = None,
        include_tag_detail: bool = False,
        exclude_closed: bool = False,
    ) -> list[TaskWithDetails]:
        subtask_status_filter = (
            {"$nin": ["DELETE", "CLOSE"]} if exclude_closed else {"$ne": "DELETE"}
        )
        pipeline = [
            {
                "$match": {
                    "start_date": {"$gte": start, "$lt": end},
                    "user": email,
                    "status": subtask_status_filter,
                    "tenant_id": tenant_id,
                }
            },
            {
                "$lookup": {
                    "from": "task",
                    "localField": "task_id",
                    "foreignField": "_id",
                    "as": "task_doc",
                }
            },
            {"$unwind": "$task_doc"},
            *(
                [{"$match": {"task_doc.status": {"$nin": ["DELETE", "CLOSE"]}}}]
                if exclude_closed
                else []
            ),
            *(
                [{"$match": {"task_doc.task_type": task_type}}]
                if task_type is not None
                else []
            ),
            {
                "$lookup": {
                    "from": "scene",
                    "let": {
                        "scene_code": "$task_doc.scene_type",
                        "current_tenant_id": "$tenant_id",
                    },
                    "pipeline": [
                        {
                            "$match": {
                                "$expr": {
                                    "$and": [
                                        {"$eq": ["$code", "$$scene_code"]},
                                        {
                                            "$eq": [
                                                "$tenant_id",
                                                "$$current_tenant_id",
                                            ]
                                        },
                                    ]
                                }
                            }
                        }
                    ],
                    "as": "scene_info",
                }
            },
            {
                "$unwind": {
                    "path": "$scene_info",
                    "preserveNullAndEmptyArrays": True,
                }
            },
            {
                "$project": {
                    "sub_task_id": "$_id",
                    "data_count": "$data_count",
                    "workstation": "$workstation",
                    "computer_sn": "$computer_sn",
                    "start_date": "$start_date",
                    "bgs": "$bgs",
                    "manual_performance_level": "$manual_performance_level",
                    "task_id": "$task_doc._id",
                    "project_id": "$task_doc.project_id",
                    "scene_type": "$task_doc.scene_type",
                    "scene_name": {"$ifNull": ["$scene_info.name", None]},
                    "device_type": "$task_doc.device_type",
                    "out_task_id": "$task_doc.out_task_id",
                    "group_id": "$task_doc.group_id",
                    "name": "$task_doc.name",
                    "en_name": "$task_doc.en_name",
                    "remark": "$task_doc.remark",
                    "arm_count": "$task_doc.arm_count",
                    "video_id": "$task_doc.video_id",
                    "time_limit": "$task_doc.time_limit",
                    "priority": "$task_doc.priority",
                    "expected_day_count": "$task_doc.expected_day_count",
                    "image_ids": "$image_ids",
                    "task_data_count": "$task_doc.data_count",
                    "tag_ids": "$task_doc.tag_ids",
                    "task_type": "$task_doc.task_type",
                    "instant_evaluation_enabled": "$task_doc.instant_evaluation_enabled",
                    "data_source": "$task_doc.data_source",
                    "upload_config_ids": "$task_doc.upload_config_ids",
                    "subtask_status": "$status",
                    "task_status": "$task_doc.status",
                    "_id": 0,
                }
            },
        ]
        results = await SubTask.aggregate(pipeline).to_list()
        try:
            config = await TOSConfigService.resolve_secret_config(tenant_id)
            public_base_url = TOSConfigService.get_public_base_url(config)
        except Exception:
            public_base_url = None
        task_stats_map = await DataStatsService.aggregate_task_stats(
            tenant_id, [r["task_id"] for r in results]
        )
        subtask_stats_map = await DataStatsService.aggregate_subtask_stats(
            tenant_id, [r["sub_task_id"] for r in results]
        )
        for result in results:
            task_stats = DataStatsService.with_defaults(
                task_stats_map.get(result["task_id"])
            )
            subtask_stats = DataStatsService.with_defaults(
                subtask_stats_map.get(result["sub_task_id"])
            )
            result.update(subtask_stats)
            result["task_current_data_count"] = task_stats["current_data_count"]
            result["task_current_pass_data_count"] = task_stats[
                "current_pass_data_count"
            ]
            result["task_current_unevaluated_data_count"] = task_stats[
                "current_unevaluated_data_count"
            ]
            result["task_current_offline_pass_data_count"] = task_stats[
                "current_offline_pass_data_count"
            ]
            result["task_current_evaluate_pass_data_count"] = task_stats[
                "current_evaluate_pass_data_count"
            ]
            result["task_current_urdf_acone_pass_data_count"] = task_stats[
                "current_urdf_acone_pass_data_count"
            ]
            result["task_current_urdf_realman_pass_data_count"] = task_stats[
                "current_urdf_realman_pass_data_count"
            ]
            result["task_current_urdf_galaxea_pass_data_count"] = task_stats[
                "current_urdf_galaxea_pass_data_count"
            ]
            result["task_current_urdf_franka_pass_data_count"] = task_stats[
                "current_urdf_franka_pass_data_count"
            ]
            result["task_current_urdf_x5a_parallel_pass_data_count"] = task_stats[
                "current_urdf_x5a_parallel_pass_data_count"
            ]
            result["task_current_urdf_xarm6_pass_data_count"] = task_stats[
                "current_urdf_xarm6_pass_data_count"
            ]
            result["task_current_upload_tos_count"] = task_stats[
                "current_upload_tos_count"
            ]
            task_completed_count = DataStatsService.get_collection_completed_count(
                task_stats,
                result.get("instant_evaluation_enabled", True),
            )
            subtask_completed_count = DataStatsService.get_collection_completed_count(
                subtask_stats,
                result.get("instant_evaluation_enabled", True),
            )
            result["task_status"] = (
                result["task_status"]
                if result["task_status"] != "NORMAL"
                else (
                    "UNCOMPLETE"
                    if task_completed_count < result["task_data_count"]
                    else "COMPLETE"
                )
            )
            result["subtask_status"] = SubTaskService._subtask_status(
                result["task_status"],
                result["subtask_status"],
                result["data_count"],
                subtask_completed_count,
            )
            result["video_url"] = SubTaskService._build_video_url(
                result.get("video_id"),
                public_base_url=public_base_url,
            )
        await SubTaskService._fill_default_upload_config_ids(tenant_id, results)
        items = [TaskWithDetails.model_validate(r) for r in results]
        if include_tag_detail:
            tag_ids_all: List[PydanticObjectId] = []
            for item in items:
                tag_ids_all.extend(item.tag_ids or [])
            tag_path_map = await TagService.get_tag_path_map(tenant_id, tag_ids_all)
            for item in items:
                paths = [
                    tag_path_map.get(str(tid), "")
                    for tid in (item.tag_ids or [])
                    if tag_path_map.get(str(tid), "")
                ]
                item.tag_paths = paths
                item.tag_names = [p.split("/")[-1] for p in paths]
        return items

    # 根据账户查询今日任务
    @staticmethod
    async def list_today_tasks_by_user(
        tenant_id: PydanticObjectId,
        email: str,
        task_type: Optional[str] = None,
        include_tag_detail: bool = False,
    ) -> list[TaskWithDetails]:
        start, end = today_utc_range()
        return await SubTaskService._list_tasks_by_user_in_range(
            tenant_id=tenant_id,
            email=email,
            start=start,
            end=end,
            task_type=task_type,
            include_tag_detail=include_tag_detail,
            exclude_closed=True,
        )

    # 根据账户查询指定日期区间历史排期（按北京时间日期换算到 UTC 范围）
    @staticmethod
    async def list_history_tasks_by_user(
        tenant_id: PydanticObjectId,
        email: str,
        start_date: date,
        end_date: date,
        task_type: Optional[str] = None,
        include_tag_detail: bool = False,
    ) -> list[TaskWithDetails]:
        start, _ = date_to_utc_range(start_date)
        _, end = date_to_utc_range(end_date)
        return await SubTaskService._list_tasks_by_user_in_range(
            tenant_id=tenant_id,
            email=email,
            start=start,
            end=end,
            task_type=task_type,
            include_tag_detail=include_tag_detail,
        )

    @staticmethod
    async def filter_subtask(
        tenant_id: PydanticObjectId,
        size: int = 20,
        current: int = 1,
        kw: str = "",
        task_type: Optional[str] = None,
        include_tag_detail: bool = False,
        scope_filter: Optional[dict] = None,
    ) -> PaginationModel[SubTaskTinyOut]:
        filter_dict: dict = {"tenant_id": tenant_id}

        if kw.strip():
            keyword = re.escape(kw.strip())
            filter_dict["$or"] = [
                {"workstation": {"$regex": keyword, "$options": "i"}},
                {"computer_sn": {"$regex": keyword, "$options": "i"}},
                {"start_date": {"$regex": keyword, "$options": "i"}},
            ]
        filter_dict = DataScopeService.and_filters(filter_dict, scope_filter)

        if task_type:
            pipeline = [
                {"$match": filter_dict},
                {
                    "$lookup": {
                        "from": "task",
                        "localField": "task_id",
                        "foreignField": "_id",
                        "as": "task_doc",
                    }
                },
                {"$unwind": "$task_doc"},
                {"$match": {"task_doc.task_type": task_type}},
                {
                    "$addFields": {
                        "status": "$status",
                        "task_status": "$task_doc.status",
                        "instant_evaluation_enabled": "$task_doc.instant_evaluation_enabled",
                    }
                },
                {"$set": {"id": "$_id"}},
                {"$unset": ["_id", "task_doc"]},
                {"$sort": {"created_at": -1}},
                {
                    "$facet": {
                        "paginated_results": [
                            {"$skip": size * (current - 1)},
                            {"$limit": size},
                        ],
                        "total_count": [{"$count": "count"}],
                    }
                },
            ]
            aggregation_result = await SubTask.aggregate(pipeline).to_list()
            docs = aggregation_result[0]["paginated_results"]
            total_count_list = aggregation_result[0]["total_count"]
            total = total_count_list[0]["count"] if total_count_list else 0
        else:
            pipeline = [
                {"$match": filter_dict},
                {
                    "$lookup": {
                        "from": "task",
                        "localField": "task_id",
                        "foreignField": "_id",
                        "as": "task_doc",
                    }
                },
                {"$unwind": "$task_doc"},
                {
                    "$addFields": {
                        "status": "$status",
                        "task_status": "$task_doc.status",
                        "instant_evaluation_enabled": "$task_doc.instant_evaluation_enabled",
                    }
                },
                {"$set": {"id": "$_id"}},
                {"$unset": ["_id", "task_doc"]},
                {"$sort": {"created_at": -1}},
                {
                    "$facet": {
                        "paginated_results": [
                            {"$skip": size * (current - 1)},
                            {"$limit": size},
                        ],
                        "total_count": [{"$count": "count"}],
                    }
                },
            ]
            aggregation_result = await SubTask.aggregate(pipeline).to_list()
            docs = aggregation_result[0]["paginated_results"]
            total_count_list = aggregation_result[0]["total_count"]
            total = total_count_list[0]["count"] if total_count_list else 0
        stats_map = await DataStatsService.aggregate_subtask_stats(
            tenant_id, [doc["id"] for doc in docs]
        )
        for doc in docs:
            subtask_stats = DataStatsService.with_defaults(stats_map.get(doc["id"]))
            doc.update(subtask_stats)
            doc["status"] = SubTaskService._subtask_status(
                doc.get("task_status", "NORMAL"),
                doc["status"],
                doc["data_count"],
                DataStatsService.get_collection_completed_count(
                    subtask_stats,
                    doc.get("instant_evaluation_enabled", True),
                ),
            )
            doc.pop("task_status", None)
        if include_tag_detail:
            tag_ids_all: List[PydanticObjectId] = []
            for doc in docs:
                if isinstance(doc, dict):
                    tag_ids_all.extend(doc.get("tag_ids") or [])
                else:
                    tag_ids_all.extend(doc.tag_ids or [])
            tag_path_map = await TagService.get_tag_path_map(tenant_id, tag_ids_all)
            enriched_docs = []
            for doc in docs:
                doc_dict = (
                    doc if isinstance(doc, dict) else doc.model_dump(exclude_none=True)
                )
                paths = [
                    tag_path_map.get(str(tid), "")
                    for tid in (doc_dict.get("tag_ids") or [])
                    if tag_path_map.get(str(tid), "")
                ]
                doc_dict["tag_paths"] = paths
                doc_dict["tag_names"] = [p.split("/")[-1] for p in paths]
                enriched_docs.append(doc_dict)
            items: List[SubTaskTinyOut] = [
                SubTaskTinyOut.model_validate(doc) for doc in enriched_docs
            ]
        else:
            items = [SubTaskTinyOut.model_validate(doc) for doc in docs]
        return PaginationModel(total=total, current=current, size=size, items=items)

    @staticmethod
    async def data_count_add(
        task_id: PydanticObjectId, sub_task_id: PydanticObjectId, passed: bool = False
    ):
        return None

    @staticmethod
    async def data_duration_add(
        task_id: PydanticObjectId,
        sub_task_id: PydanticObjectId,
        duration: int,
        passed: bool = False,
    ):
        return None

    @staticmethod
    async def update_subtask(
        sub_task_id: PydanticObjectId, data: SubTaskUpdate
    ) -> Optional[SubTaskRead]:
        task = await SubTask.get(sub_task_id)
        if not task:
            return None
        await SubTaskService._ensure_task_and_subtask_editable(subtask=task)
        update_data = data.model_dump(exclude_unset=True)
        if "task_id" in update_data and update_data["task_id"] != task.task_id:
            await SubTaskService._ensure_task_and_subtask_editable(
                target_task_id=update_data["task_id"]
            )
            existing_data_count = await Data.find(
                {
                    "tenant_id": task.tenant_id,
                    "sub_task_id": task.id,
                    "status": {"$ne": "DELETE"},
                }
            ).count()
            if existing_data_count > 0:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="排期已开始，不能修改任务",
                )
        update_data["updated_at"] = datetime.utcnow()
        await task.set(update_data)
        task = await SubTask.get(task.id)
        return await SubTaskService._to_subtask_read(task)

    @staticmethod
    async def delete_subtask(sub_task_id: PydanticObjectId) -> bool:
        task = await SubTask.get(sub_task_id)
        if not task:
            return False
        await task.set({"status": "DELETE"})
        return True

    @staticmethod
    async def close_subtask(
        sub_task_id: PydanticObjectId, close_reason: Optional[str] = None
    ) -> Optional[SubTaskRead]:
        task = await SubTask.get(sub_task_id)
        if not task:
            return None
        await task.set(
            {
                "status": "CLOSE",
                "close_reason": close_reason,
                "updated_at": datetime.utcnow(),
            }
        )
        task = await SubTask.get(task.id)
        return await SubTaskService._to_subtask_read(task)

    @staticmethod
    async def reopen_subtask(sub_task_id: PydanticObjectId) -> Optional[SubTaskRead]:
        task = await SubTask.get(sub_task_id)
        if not task:
            return None
        await task.set(
            {
                "status": "NORMAL",
                "close_reason": None,
                "updated_at": datetime.utcnow(),
            }
        )
        task = await SubTask.get(task.id)
        return await SubTaskService._to_subtask_read(task)

    @staticmethod
    async def close_subtasks_by_task(
        task_id: PydanticObjectId, close_reason: Optional[str] = None
    ) -> int:
        res = await SubTask.find(
            {"task_id": task_id, "status": {"$nin": ["DELETE", "CLOSE"]}}
        ).update_many(
            {
                "$set": {
                    "status": "CLOSE",
                    "close_reason": close_reason,
                    "updated_at": datetime.utcnow(),
                }
            }
        )
        return res.modified_count

    @staticmethod
    async def batch_delete_subtasks(sub_task_ids: List[PydanticObjectId]) -> bool:
        if not sub_task_ids:
            return True
        result = await SubTask.find({"_id": {"$in": sub_task_ids}}).update(
            {"$set": {"status": "DELETE"}}
        )
        return result.modified_count > 0

    @staticmethod
    async def batch_copy_sub_tasks_by_date(
        tenant_id: PydanticObjectId,
        from_date: date,
        to_date: date,
        created_by: Optional[str] = None,
    ) -> dict:
        start, end = date_to_utc_range(from_date)
        match_conditions = {
            "start_date": {"$gte": start, "$lt": end},
            "status": {"$ne": "DELETE"},
            "tenant_id": tenant_id,
        }
        target_start, target_end = date_to_utc_range(to_date)
        existing_subtasks = await SubTask.find(
            {
                "start_date": {"$gte": target_start, "$lt": target_end},
                "status": {"$ne": "DELETE"},
                "tenant_id": tenant_id,
            }
        ).to_list()
        existing_keys = {
            (subtask.task_id, subtask.workstation, subtask.computer_sn)
            for subtask in existing_subtasks
        }
        new_sub_tasks_to_insert = []
        copied_keys = set()
        origin_subtasks = await SubTask.find(match_conditions).to_list()
        for o in origin_subtasks:
            dedupe_key = (o.task_id, o.workstation, o.computer_sn)
            if dedupe_key in existing_keys or dedupe_key in copied_keys:
                continue
            n = o.model_dump(
                exclude={
                    "id",
                    "revision_id",
                    "created_at",
                    "updated_at",
                    "status",
                    "close_reason",
                    "manual_performance_level",
                    "image_ids",
                },
                exclude_none=True,
            )
            n["start_date"] = to_date
            n["created_by"] = created_by or n.get("created_by")
            subtask_instance = SubTask(**n)
            new_sub_tasks_to_insert.append(subtask_instance)
            copied_keys.add(dedupe_key)
        if new_sub_tasks_to_insert:
            result = await SubTask.insert_many(new_sub_tasks_to_insert, ordered=False)
            copied_count = len(result.inserted_ids)
        else:
            copied_count = 0
        return {
            "copied_count": copied_count,
            "source_count": len(origin_subtasks),
            "skipped_count": len(origin_subtasks) - copied_count,
        }

    @staticmethod
    async def cacu_auto_performance_level(
        current_pass_data_count: int, data_count: int
    ) -> str:
        if data_count == 0:
            return "E"
        delta_pecent = (current_pass_data_count - data_count) / data_count
        if delta_pecent >= 0:
            return "A+"
        elif delta_pecent >= -0.1:
            return "A"
        elif delta_pecent >= -0.2:
            return "B"
        elif delta_pecent >= -0.3:
            return "C"
        elif delta_pecent >= -0.4:
            return "D"
        else:
            return "E"

    @staticmethod
    async def cacu_performance(current_pass_data_count: int, data_count: int) -> str:
        if data_count == 0:
            return "0.0%"
        performance = (current_pass_data_count / data_count) * 100
        return f"{performance:.2f}%"

    @staticmethod
    async def cacu_pass_pecent(
        current_pass_data_count: int, current_data_count: int
    ) -> str:
        if current_data_count == 0:
            return "0.0%"
        rate = (current_pass_data_count / current_data_count) * 100
        return f"{rate:.2f}%"

    @staticmethod
    async def export_subtask(
        tenant_id: PydanticObjectId,
        target_date: date,
        scope_filter: Optional[dict] = None,
    ) -> list:
        subtasks = await SubTaskService.list_sub_tasks_detail(
            tenant_id=tenant_id,
            start_date=target_date,
            scope_filter=scope_filter,
        )
        rows = []
        for t in subtasks:
            row = {
                "工位": t.subtask.workstation,
                "采集员": t.user.nickname if t.user else "",
                "主机": t.subtask.computer_sn,
                "任务ID": t.task.out_task_id,
                "场景": t.task.scene_name,
                "任务名": t.task.name,
                "任务英文名": t.task.en_name,
                "采集时长": t.task.time_limit,
                "优先级": "P" + str(t.task.priority),
                "目标采集数": t.subtask.data_count,
                "已采集": t.subtask.current_data_count,
                "已通过": t.subtask.current_pass_data_count,
                "通过率": await SubTaskService.cacu_pass_pecent(
                    t.subtask.current_pass_data_count, t.subtask.current_data_count
                ),
                "绩效": await SubTaskService.cacu_performance(
                    t.subtask.current_pass_data_count, t.subtask.data_count
                ),
                "自动评级": await SubTaskService.cacu_auto_performance_level(
                    t.subtask.current_pass_data_count, t.subtask.data_count
                ),
                "手动评级": t.subtask.manual_performance_level,
            }
            rows.append(row)
        return rows

    @staticmethod
    async def import_subtasks_from_excel(
        tenant_id: PydanticObjectId, file_content: bytes
    ) -> List[dict]:
        df = pd.read_excel(io.BytesIO(file_content)).replace({np.nan: None})
        failed_rows = []
        for row in df.to_dict(orient="records"):
            try:
                out_task_id = row.get("taskid")
                if out_task_id is None:
                    row["失败原因"] = "任务ID为空"
                    failed_rows.append(row)
                    logger.error(f"任务ID {out_task_id} 为空")
                    continue
                from app.services.task_service import TaskService

                t = await TaskService.get_task_ks_by_out_task_id(
                    tenant_id, out_task_id, ["id"]
                )
                if not t:
                    row["失败原因"] = "任务ID不存在"
                    failed_rows.append(row)
                    logger.error(f"任务ID {out_task_id} 不存在")
                else:
                    # 幂等：按组合键去重（任务+日期+工位+主机+目标数）
                    start_date = row.get("start_date")
                    workstation = str(row.get("workstation"))
                    computer_sn = str(row.get("computer_sn"))
                    if start_date is not None:
                        existing = await SubTask.find_one(
                            {
                                "task_id": t["id"],
                                "tenant_id": tenant_id,
                                "start_date": start_date,
                                "workstation": workstation,
                                "computer_sn": computer_sn,
                                "status": {"$ne": "DELETE"},
                            }
                        )
                        if existing:
                            row["失败原因"] = "类似排期已存在"
                            failed_rows.append(row)
                            continue
                    bgs = []
                    bgs_value = row.get("bgs")
                    if isinstance(bgs_value, str):
                        bgs_value = bgs_value.strip().replace('""', '"')
                        if bgs_value.startswith("'") and bgs_value.endswith("'"):
                            bgs_value = bgs_value[1:-1]
                        data = json.loads(bgs_value)
                        bgs = [Bg(**item) for item in data]
                    elif isinstance(bgs_value, list):
                        bgs = [
                            Bg(**item) if isinstance(item, dict) else item
                            for item in bgs_value
                        ]
                    sub_task_data = {
                        "task_id": t["id"],
                        "data_count": row["data_count"],
                        "workstation": str(row["workstation"]),
                        "computer_sn": str(row["computer_sn"]),
                        "remark": row.get("remark", ""),
                        "start_date": row["start_date"],
                        "bgs": bgs,
                        "tenant_id": tenant_id,
                    }
                    t = SubTaskCreate(**sub_task_data)
                    await SubTaskService.create_subtask(t)
            except Exception as e:
                logger.error(e)
                row["失败原因"] = str(e)
                failed_rows.append(row)
        return failed_rows
