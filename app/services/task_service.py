from typing import List, Optional, Any
from fastapi import HTTPException, status
from beanie import PydanticObjectId
from app.models.task import (
    Task,
    SubTask,
)
from app.models.project import Project
from app.schemas.response import PaginationModel
from app.schemas.user_schema import UserRead
from app.schemas.task_schema import (
    TaskCreate,
    TaskRead,
    TaskUpdate,
    SubTaskRead,
    SubTaskCreate,
    SubTaskUpdate,
    SubTaskWithDetails,
    TaskWithDetails,
    TaskTinyOut,
    SubTaskTinyOut,
)
from datetime import datetime, date, timezone
from app.core.logging_config import logger


class TaskService:
    @staticmethod
    async def out_task_id_is_exist(out_task_id: str) -> bool:
        if out_task_id:
            existing_task = await Task.find_one({"out_task_id": out_task_id})
            return existing_task is not None
        else:
            return False

    @staticmethod
    async def create_task(task_data: TaskCreate) -> Task:
        if task_data.out_task_id:
            if await TaskService.out_task_id_is_exist(task_data.out_task_id):
                logger.error(f"任务ID '{task_data.out_task_id}' 已存在")
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,  # 或 400
                    detail=f"任务ID '{task_data.out_task_id}' 已存在",
                )
        task_dict = task_data.model_dump(exclude_none=True)
        if task_data.out_task_id:
            task_dict["group_id"] = task_data.out_task_id[:12]
        t = Task(**task_dict)
        await t.insert()
        return t

    @staticmethod
    async def get_task(task_id: PydanticObjectId) -> Optional[TaskRead]:
        task = await Task.get(task_id)
        if not task:
            return None

        project = await Project.get(task.project_id)
        sub_tasks = await TaskService.list_subtasks(task_id)
        return TaskRead(
            **task.model_dump(exclude_none=True),
            project_name=project.name if project else None,
            sub_tasks=sub_tasks,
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
    async def list_tasks(
        size: int = 20,
        current: int = 1,
        kw: str = "",
        project_id: Optional[PydanticObjectId] = None,
        priority: Optional[int] = None,
        complete: Optional[bool] = None,
    ) -> PaginationModel[TaskRead]:
        match_conditions = {}

        if kw.strip():
            match_conditions["$or"] = [
                {"name": {"$regex": kw.strip(), "$options": "i"}},
                {"en_name": {"$regex": kw.strip(), "$options": "i"}},
                {"remark": {"$regex": kw.strip(), "$options": "i"}},
            ]
        if project_id:
            match_conditions["project_id"] = project_id
        if priority is not None:
            match_conditions["priority"] = priority

        if complete is True:
            expr_condition = {"$gte": ["$current_pass_data_count", "$data_count"]}
            if "$expr" in match_conditions:
                existing_expr = match_conditions["$expr"]
                match_conditions["$expr"] = {"$and": [existing_expr, expr_condition]}
            else:
                match_conditions["$expr"] = expr_condition
        elif complete is False:
            expr_condition = {"$lt": ["$current_pass_data_count", "$data_count"]}
            if "$expr" in match_conditions:
                existing_expr = match_conditions["$expr"]
                match_conditions["$expr"] = {"$and": [existing_expr, expr_condition]}
            else:
                match_conditions["$expr"] = expr_condition

        match_conditions["status"] = {"$ne": "DELETE"}

        pipeline = [
            {"$match": match_conditions},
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
                    "localField": "scene_type",
                    "foreignField": "code",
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
            {"$set": {"id": "$_id"}},
            {"$unset": ["project_info", "scene_info", "_id"]},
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
        aggregation_result = await Task.aggregate(pipeline).to_list()
        paginated_docs_data = aggregation_result[0]["paginated_results"]
        total_count_list = aggregation_result[0]["total_count"]
        total = total_count_list[0]["count"] if total_count_list else 0
        items: List[TaskRead] = [
            TaskRead.model_validate(doc) for doc in paginated_docs_data
        ]
        return PaginationModel(total=total, current=current, size=size, items=items)

    @staticmethod
    async def filter_task(
        size: int = 20,
        current: int = 1,
        kw: str = "",
    ) -> PaginationModel[TaskTinyOut]:
        match_conditions: dict = {}

        if kw.strip():
            match_conditions["$or"] = [
                {"name": {"$regex": kw.strip(), "$options": "i"}},
                {"en_name": {"$regex": kw.strip(), "$options": "i"}},
                {"remark": {"$regex": kw.strip(), "$options": "i"}},
            ]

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

        aggregation_result = await Task.aggregate(pipeline).to_list()
        paginated_docs_data = aggregation_result[0]["paginated_results"]
        total_count_list = aggregation_result[0]["total_count"]
        total = total_count_list[0]["count"] if total_count_list else 0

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
        update_data["updated_at"] = datetime.utcnow()
        await task.set(update_data)
        task = await Task.get(task.id)
        return TaskRead(**task.model_dump(exclude_none=True))

    @staticmethod
    async def associate_video_with_task(
        task_id: PydanticObjectId, generated_file_id: str
    ) -> Optional[TaskRead]:
        task = await Task.get(task_id)
        if not task:
            return None
        update_data = {"video_id": generated_file_id, "updated_at": datetime.utcnow()}
        await task.set(update_data)
        task = await Task.get(task.id)
        return TaskRead(**task.model_dump(exclude_none=True))

    @staticmethod
    async def delete_task(task_id: PydanticObjectId) -> bool:
        task = await Task.get(task_id)
        if not task:
            return False
        await task.set({"status": "DELETE"})
        return True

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
            {"$unwind": "$user_info"},
            {
                "$addFields": {
                    "id": "$_id",
                    "user_name": "$user_info.nickname",
                }
            },
            {"$project": {"_id": 0}},
        ]
        return await SubTask.aggregate(pipeline).to_list()

    # 更详细
    @staticmethod
    async def list_sub_tasks_detail(
        start_date: date,
        project_id: Optional[PydanticObjectId] = None,
        priority: Optional[int] = None,
        complete: Optional[bool] = None,
    ) -> list[SubTaskWithDetails]:
        match_conditions = {
            "start_date": datetime.combine(
                start_date, datetime.min.time().replace(tzinfo=timezone.utc)
            ),
            "status": {"$ne": "DELETE"},
        }
        if complete is True:
            expr_condition = {"$gte": ["$current_pass_data_count", "$data_count"]}
            if "$expr" in match_conditions:
                existing_expr = match_conditions["$expr"]
                match_conditions["$expr"] = {"$and": [existing_expr, expr_condition]}
            else:
                match_conditions["$expr"] = expr_condition
        elif complete is False:
            expr_condition = {"$lt": ["$current_pass_data_count", "$data_count"]}
            if "$expr" in match_conditions:
                existing_expr = match_conditions["$expr"]
                match_conditions["$expr"] = {"$and": [existing_expr, expr_condition]}
            else:
                match_conditions["$expr"] = expr_condition

        pipeline = [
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
            {"$match": {"task_doc.project_id": project_id}}
            if project_id
            else {"$match": {}},
            {"$match": {"task_doc.priority": priority}} if priority else {"$match": {}},
            {
                "$lookup": {
                    "from": "user",
                    "localField": "user",
                    "foreignField": "email",
                    "as": "user_doc",
                }
            },
            {"$unwind": "$user_doc"},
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
                        "performance_base": "$performance_base",
                        "current_data_count": "$current_data_count",
                        "current_pass_data_count": "$current_pass_data_count",
                        "current_data_duration": "$current_data_duration",
                        "current_pass_data_duration": "$current_pass_data_duration",
                    },
                    "task": {
                        "id": "$task_doc._id",
                        "project_id": "$task_doc.project_id",
                        "scene_type": "$task_doc.scene_type",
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
                        "current_data_count": "$task_doc.current_data_count",
                        "current_pass_data_count": "$task_doc.current_pass_data_count",
                        "current_data_duration": "$task_doc.current_data_duration",
                        "current_pass_data_duration": "$task_doc.current_pass_data_duration",
                    },
                    "user": {
                        "id": "$user_doc._id",
                        "email": "$user_doc.email",
                        "nickname": "$user_doc.nickname",
                        "phone": "$user_doc.phone",
                        "avatar": "$user_doc.avatar",
                    },
                    "_id": 0,
                }
            },
            {"$sort": {"subtask.workstation": 1}},
        ]

        results = await SubTask.aggregate(pipeline).to_list()

        parsed_results = []
        for r in results:
            task_obj = TaskRead.model_validate(r.get("task", {}))
            subtask_obj = SubTaskRead.model_validate(r.get("subtask", {}))
            user_obj = UserRead.model_validate(r.get("user", {}))
            item = SubTaskWithDetails(task=task_obj, subtask=subtask_obj, user=user_obj)
            parsed_results.append(item)
        return parsed_results

    # 采集员查询今日任务, 只查找今天的排期
    @staticmethod
    async def list_today_tasks(email: str) -> list[TaskWithDetails]:
        pipeline = [
            {
                "$match": {
                    "start_date": datetime.combine(
                        date.today(), datetime.min.time().replace(tzinfo=timezone.utc)
                    ),
                    # "start_date": {
                    #     "$lte": datetime.combine(
                    #         date.today(),
                    #         datetime.min.time().replace(tzinfo=timezone.utc),
                    #     )
                    # },
                    # "current_pass_data_count": {"$lt": "$data_count"},
                    "user": email,
                    "status": {"$ne": "DELETE"},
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
            {
                "$project": {
                    "sub_task_id": "$_id",
                    "data_count": "$data_count",
                    "workstation": "$workstation",
                    "computer_sn": "$computer_sn",
                    "start_date": "$start_date",
                    "bgs": "$bgs",
                    "manual_performance_level": "$manual_performance_level",
                    "performance_base": "$performance_base",
                    "task_id": "$task_doc._id",
                    "project_id": "$task_doc.project_id",
                    "scene_type": "$task_doc.scene_type",
                    "device_type": "$task_doc.device_type",
                    "out_task_id": "$task_doc.out_task_id",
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
                    "_id": 0,
                }
            },
        ]

        results = await SubTask.aggregate(pipeline).to_list()

        parsed_results = []
        for r in results:
            item = TaskWithDetails.model_validate(r)
            parsed_results.append(item)
        return parsed_results

    @staticmethod
    async def filter_subtask(
        size: int = 20,
        current: int = 1,
        kw: str = "",
    ) -> PaginationModel[SubTaskTinyOut]:
        filter_dict: dict = {}

        if kw.strip():
            filter_dict["$or"] = [
                {"workstation": {"$regex": kw.strip(), "$options": "i"}},
                {"computer_sn": {"$regex": kw.strip(), "$options": "i"}},
                {"start_date": {"$regex": kw.strip(), "$options": "i"}},
            ]

        total = await SubTask.find(filter_dict).count()
        docs = (
            await SubTask.find(filter_dict)
            .skip(size * (current - 1))
            .limit(size)
            .sort([("created_at", -1)])
            .to_list()
        )
        items: List[SubTaskTinyOut] = [
            SubTaskTinyOut.model_validate(doc) for doc in docs
        ]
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
    async def batch_delete_subtasks(sub_task_ids: List[PydanticObjectId]) -> bool:
        if not sub_task_ids:
            return True
        result = await SubTask.find({"_id": {"$in": sub_task_ids}}).update(
            {"$set": {"status": "DELETE"}}
        )
        return result.modified_count > 0

    @staticmethod
    async def batch_copy_sub_tasks_by_date(
        from_date: date,
        to_date: date,
    ) -> dict:
        match_conditions = {
            "start_date": datetime.combine(
                from_date, datetime.min.time().replace(tzinfo=timezone.utc)
            ),
            "status": {"$ne": "DELETE"},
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
                    "performance_base": 1,
                }
            },
        ]
        start_date = datetime.combine(
            to_date, datetime.min.time().replace(tzinfo=timezone.utc)
        )
        new_sub_tasks_to_insert = []
        origin_subtasks = await SubTask.aggregate(pipeline).to_list()
        for o in origin_subtasks:
            n = o.copy()
            n["start_date"] = start_date
            subtask_instance = SubTask(**n)
            new_sub_tasks_to_insert.append(subtask_instance)
        if new_sub_tasks_to_insert:
            result = await SubTask.insert_many(new_sub_tasks_to_insert, ordered=False)
            copied_count = len(result.inserted_ids)
        else:
            copied_count = 0
        return {"copied_count": copied_count}

    @staticmethod
    async def export_subtask(target_date: date) -> list:
        subtasks = await TaskService.list_sub_tasks_detail(start_date=target_date)
        rows = []
        for t in subtasks:
            row = {
                "采集员": t.user.nickname,
                "工位": t.subtask.workstation,
                "主机": t.subtask.computer_sn,
                "任务ID": t.task.out_task_id,
                "场景": t.task.scene_type,
                "任务名": t.task.name,
                "手臂数量": t.task.arm_count,
                "采集时长": t.task.time_limit,
                "优先级": t.task.priority,
                "手动评级": t.subtask.manual_performance_level,
                "绩效基数": t.subtask.performance_base,
                "目标采集数": t.subtask.data_count,
                "已通过": t.subtask.current_pass_data_count,
            }
            rows.append(row)
        return rows
