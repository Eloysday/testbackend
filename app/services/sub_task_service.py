from typing import List, Optional
from beanie import PydanticObjectId
from app.models.task import (
    Task,
)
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
from app.services.tag_service import TagService
from fastapi import HTTPException, status


class SubTaskService:
    @staticmethod
    async def create_subtask(task_data: SubTaskCreate) -> SubTask:
        t = SubTask(**task_data.model_dump(exclude_none=True))
        await t.insert()
        return t

    @staticmethod
    async def list_subtasks(task_id: PydanticObjectId) -> list:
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
        return await SubTask.aggregate(pipeline).to_list()

    # 更详细
    @staticmethod
    async def list_sub_tasks_detail(
        tenant_id: PydanticObjectId,
        start_date: date,
        project_id: Optional[PydanticObjectId] = None,
        task_type: Optional[str] = None,
        priority: Optional[int] = None,
        complete: Optional[bool] = None,
        task_tag_ids: Optional[List[PydanticObjectId]] = None,
        subtask_tag_ids: Optional[List[PydanticObjectId]] = None,
        include_tag_detail: bool = False,
    ) -> list[SubTaskWithDetails]:
        start, end = date_to_utc_range(start_date)
        match_conditions = {
            "start_date": {"$gte": start, "$lt": end},
            "status": {"$ne": "DELETE"},
            "tenant_id": tenant_id,
        }
        if subtask_tag_ids is not None:
            match_conditions["tag_ids"] = {"$in": subtask_tag_ids}

        if complete is not None:
            expr_condition = {
                "$gte" if complete else "$lt": [
                    "$current_pass_data_count",
                    "$data_count",
                ]
            }
            if "$expr" in match_conditions:
                match_conditions["$expr"] = {
                    "$and": [match_conditions["$expr"], expr_condition]
                }
            else:
                match_conditions["$expr"] = expr_condition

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
                            "status": {
                                "$cond": [
                                    {"$eq": ["$task_doc.status", "CLOSE"]},
                                    "CLOSE",
                                    {
                                        "$cond": [
                                            {"$eq": ["$status", "NORMAL"]},
                                            {
                                                "$cond": [
                                                    {
                                                        "$lt": [
                                                            "$current_pass_data_count",
                                                            "$data_count",
                                                        ]
                                                    },
                                                    "UNCOMPLETE",
                                                    "COMPLETE",
                                                ]
                                            },
                                            "$status",
                                        ]
                                    },
                                ]
                            },
                            "bgs": "$bgs",
                            "manual_performance_level": "$manual_performance_level",
                            "current_data_count": "$current_data_count",
                            "current_pass_data_count": "$current_pass_data_count",
                            "current_data_duration": "$current_data_duration",
                            "current_pass_data_duration": "$current_pass_data_duration",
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
                            "status": {
                                "$cond": [
                                    {"$eq": ["$task_doc.status", "NORMAL"]},
                                    {
                                        "$cond": [
                                            {
                                                "$lt": [
                                                    "$task_doc.current_pass_data_count",
                                                    "$task_doc.data_count",
                                                ]
                                            },
                                            "UNCOMPLETE",
                                            "COMPLETE",
                                        ]
                                    },
                                    "$task_doc.status",
                                ]
                            },
                            "current_data_count": "$task_doc.current_data_count",
                            "current_pass_data_count": "$task_doc.current_pass_data_count",
                            "current_data_duration": "$task_doc.current_data_duration",
                            "current_pass_data_duration": "$task_doc.current_pass_data_duration",
                            "tag_ids": "$task_doc.tag_ids",
                            "task_type": "$task_doc.task_type",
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
                    "status": {"$ne": "DELETE"},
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
            {"$unwind": "$scene_info"},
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
                    "scene_name": "$scene_info.name",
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
                    "current_data_count": "$current_data_count",
                    "current_pass_data_count": "$current_pass_data_count",
                    "current_data_duration": "$current_data_duration",
                    "current_pass_data_duration": "$current_pass_data_duration",
                    "image_ids": "$image_ids",
                    "task_data_count": "$task_doc.data_count",
                    "task_current_data_count": "$task_doc.current_data_count",
                    "task_current_pass_data_count": "$task_doc.current_pass_data_count",
                    "tag_ids": "$task_doc.tag_ids",
                    "task_type": "$task_doc.task_type",
                    "task_status": {
                        "$cond": [
                            {"$eq": ["$task_doc.status", "NORMAL"]},
                            {
                                "$cond": [
                                    {
                                        "$lt": [
                                            "$task_doc.current_pass_data_count",
                                            "$task_doc.data_count",
                                        ]
                                    },
                                    "UNCOMPLETE",
                                    "COMPLETE",
                                ]
                            },
                            "$task_doc.status",
                        ]
                    },
                    "subtask_status": {
                        "$cond": [
                            {"$eq": ["$task_doc.status", "CLOSE"]},
                            "CLOSE",
                            {
                                "$cond": [
                                    {"$eq": ["$status", "NORMAL"]},
                                    {
                                        "$cond": [
                                            {
                                                "$lt": [
                                                    "$current_pass_data_count",
                                                    "$data_count",
                                                ]
                                            },
                                            "UNCOMPLETE",
                                            "COMPLETE",
                                        ]
                                    },
                                    "$status",
                                ]
                            },
                        ]
                    },
                    "_id": 0,
                }
            },
        ]
        results = await SubTask.aggregate(pipeline).to_list()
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
    ) -> list[TaskWithDetails]:
        pipeline = [
            {
                "$match": {
                    "start_date": {"$gte": start, "$lt": end},
                    "user": email,
                    "status": {"$ne": "DELETE"},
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
            {"$unwind": "$scene_info"},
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
                    "scene_name": "$scene_info.name",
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
                    "current_data_count": "$current_data_count",
                    "current_pass_data_count": "$current_pass_data_count",
                    "current_data_duration": "$current_data_duration",
                    "current_pass_data_duration": "$current_pass_data_duration",
                    "image_ids": "$image_ids",
                    "task_data_count": "$task_doc.data_count",
                    "task_current_data_count": "$task_doc.current_data_count",
                    "task_current_pass_data_count": "$task_doc.current_pass_data_count",
                    "tag_ids": "$task_doc.tag_ids",
                    "task_type": "$task_doc.task_type",
                    "subtask_status": {
                        "$cond": [
                            {"$eq": ["$task_doc.status", "CLOSE"]},
                            "CLOSE",
                            {
                                "$cond": [
                                    {"$eq": ["$status", "NORMAL"]},
                                    {
                                        "$cond": [
                                            {
                                                "$lt": [
                                                    "$current_pass_data_count",
                                                    "$data_count",
                                                ]
                                            },
                                            "UNCOMPLETE",
                                            "COMPLETE",
                                        ]
                                    },
                                    "$status",
                                ]
                            },
                        ]
                    },
                    "task_status": {
                        "$cond": [
                            {"$eq": ["$task_doc.status", "NORMAL"]},
                            {
                                "$cond": [
                                    {
                                        "$lt": [
                                            "$task_doc.current_pass_data_count",
                                            "$task_doc.data_count",
                                        ]
                                    },
                                    "UNCOMPLETE",
                                    "COMPLETE",
                                ]
                            },
                            "$task_doc.status",
                        ]
                    },
                    "_id": 0,
                }
            },
        ]
        results = await SubTask.aggregate(pipeline).to_list()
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
        )

    # 根据账户查询指定日期历史排期
    @staticmethod
    async def list_history_tasks_by_user(
        tenant_id: PydanticObjectId,
        email: str,
        target_date: date,
        task_type: Optional[str] = None,
        include_tag_detail: bool = False,
    ) -> list[TaskWithDetails]:
        start, end = date_to_utc_range(target_date)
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
    ) -> PaginationModel[SubTaskTinyOut]:
        filter_dict: dict = {"tenant_id": tenant_id}

        if kw.strip():
            filter_dict["$or"] = [
                {"workstation": {"$regex": kw.strip(), "$options": "i"}},
                {"computer_sn": {"$regex": kw.strip(), "$options": "i"}},
                {"start_date": {"$regex": kw.strip(), "$options": "i"}},
            ]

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
                        "status": {
                            "$cond": [
                                {"$eq": ["$task_doc.status", "CLOSE"]},
                                "CLOSE",
                                {
                                    "$cond": [
                                        {"$eq": ["$status", "NORMAL"]},
                                        {
                                            "$cond": [
                                                {
                                                    "$lt": [
                                                        "$current_pass_data_count",
                                                        "$data_count",
                                                    ]
                                                },
                                                "UNCOMPLETE",
                                                "COMPLETE",
                                            ]
                                        },
                                        "$status",
                                    ]
                                },
                            ]
                        }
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
                        "status": {
                            "$cond": [
                                {"$eq": ["$task_doc.status", "CLOSE"]},
                                "CLOSE",
                                {
                                    "$cond": [
                                        {"$eq": ["$status", "NORMAL"]},
                                        {
                                            "$cond": [
                                                {
                                                    "$lt": [
                                                        "$current_pass_data_count",
                                                        "$data_count",
                                                    ]
                                                },
                                                "UNCOMPLETE",
                                                "COMPLETE",
                                            ]
                                        },
                                        "$status",
                                    ]
                                },
                            ]
                        }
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
        ud = {"current_data_count": 1}
        if passed:
            ud["current_pass_data_count"] = 1
        await SubTask.find_one(SubTask.id == sub_task_id).update({"$inc": ud})
        await Task.find_one(Task.id == task_id).update({"$inc": ud})

    @staticmethod
    async def data_duration_add(
        task_id: PydanticObjectId,
        sub_task_id: PydanticObjectId,
        duration: int,
        passed: bool = False,
    ):
        ud = {"current_data_duration": duration}
        if passed:
            ud["current_pass_data_duration"] = duration
        await SubTask.find_one(SubTask.id == sub_task_id).update({"$inc": ud})
        await Task.find_one(Task.id == task_id).update({"$inc": ud})

    @staticmethod
    async def update_subtask(
        sub_task_id: PydanticObjectId, data: SubTaskUpdate
    ) -> Optional[SubTask]:
        task = await SubTask.get(sub_task_id)
        if not task:
            return None
        update_data = data.model_dump(exclude_unset=True)
        if (
            "task_id" in update_data
            and update_data["task_id"] != task.task_id
            and task.current_data_count > 0
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="排期已开始，不能修改任务",
            )
        update_data["updated_at"] = datetime.utcnow()
        await task.set(update_data)
        task = await SubTask.get(task.id)
        return task

    @staticmethod
    async def delete_subtask(sub_task_id: PydanticObjectId) -> bool:
        task = await SubTask.get(sub_task_id)
        if not task:
            return False
        await task.set({"status": "DELETE"})
        return True

    @staticmethod
    async def close_subtask(sub_task_id: PydanticObjectId) -> bool:
        task = await SubTask.get(sub_task_id)
        if not task:
            return False
        await task.set({"status": "CLOSE", "updated_at": datetime.utcnow()})
        return True

    @staticmethod
    async def reopen_subtask(sub_task_id: PydanticObjectId) -> bool:
        task = await SubTask.get(sub_task_id)
        if not task:
            return False
        await task.set({"status": "NORMAL", "updated_at": datetime.utcnow()})
        return True

    @staticmethod
    async def close_subtasks_by_task(task_id: PydanticObjectId) -> int:
        res = await SubTask.find(
            {"task_id": task_id, "status": {"$ne": "DELETE"}}
        ).update_many({"$set": {"status": "CLOSE", "updated_at": datetime.utcnow()}})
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
    ) -> dict:
        start, end = date_to_utc_range(from_date)
        match_conditions = {
            "start_date": {"$gte": start, "$lt": end},
            "status": {"$ne": "DELETE"},
            "tenant_id": tenant_id,
        }
        pipeline = [
            {"$match": match_conditions},
            {
                "$project": {
                    "_id": 0,
                    "task_id": 1,
                    "remark": 1,
                    "data_count": 1,
                    "user": 1,
                    "workstation": 1,
                    "computer_sn": 1,
                    "bgs": 1,
                    "manual_performance_level": 1,
                    "tenant_id": 1,
                }
            },
        ]
        new_sub_tasks_to_insert = []
        origin_subtasks = await SubTask.aggregate(pipeline).to_list()
        for o in origin_subtasks:
            n = o.copy()
            n["start_date"] = to_date
            subtask_instance = SubTask(**n)
            new_sub_tasks_to_insert.append(subtask_instance)
        if new_sub_tasks_to_insert:
            result = await SubTask.insert_many(new_sub_tasks_to_insert, ordered=False)
            copied_count = len(result.inserted_ids)
        else:
            copied_count = 0
        return {"copied_count": copied_count}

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
    async def export_subtask(tenant_id: PydanticObjectId, target_date: date) -> list:
        subtasks = await SubTaskService.list_sub_tasks_detail(
            tenant_id=tenant_id, start_date=target_date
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
                    data_count = row.get("data_count")
                    if start_date is not None:
                        existing = await SubTask.find_one(
                            {
                                "task_id": t["id"],
                                "tenant_id": tenant_id,
                                "start_date": start_date,
                                "workstation": workstation,
                                "computer_sn": computer_sn,
                                "data_count": data_count,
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

    @staticmethod
    async def associate_image_with_sub_task(
        sub_task_id: PydanticObjectId, generated_file_id: str
    ) -> Optional[SubTaskRead]:
        subtask = await SubTask.get(sub_task_id)
        if not subtask:
            return None
        existing_images = subtask.image_ids or []
        existing_images.append(generated_file_id)
        update_data = {"image_ids": existing_images, "updated_at": datetime.utcnow()}
        await subtask.set(update_data)
        subtask = await SubTask.get(subtask.id)
        return SubTaskRead(**subtask.model_dump(exclude_none=True))
