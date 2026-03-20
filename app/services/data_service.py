from typing import List, Optional, Dict, Any
from beanie import PydanticObjectId
from app.models.data import (
    Data,
)
from app.models.task import Task
from app.models.sub_task import SubTask
from app.models.user import User
from app.models.project import Project
from app.schemas.response import PaginationModel
from app.schemas.data_schema import (
    DataCreate,
    DataRead,
    DataUpdate,
    DataEvaluateUpdate,
)
from app.schemas.data_query_schema import DataQueryRequest, DataQueryResponse
from app.services.task_service import TaskService
from app.services.sub_task_service import SubTaskService
from datetime import datetime, date, timezone
from app.core.logging_config import logger
import asyncio
from fastapi import HTTPException, status
import re
from app.utils.tos_util2 import tos_transcode_hand_videos_async
from app.utils.utc_util import date_to_utc_range, parse_datetime_to_utc


class DataService:
    @staticmethod
    def check_evaluate_status(data_list):
        if not data_list:
            return "UNKNOW"
        status_set = {item.get("evaluate_status") for item in data_list}
        all_pass_set = {"PASS"}
        all_unknow_or_absent_set = {"UNKNOW", None}
        if status_set.issubset(all_pass_set):
            return "PASS"
        elif status_set.issubset(all_unknow_or_absent_set):
            return "UNKNOW"
        else:
            return "FAIL"

    @staticmethod
    def _parse_datetime_from_path(session_path: str) -> tuple[Optional[datetime], str]:
        """
        从 session_path 中尽量解析采集时间，返回 UTC 时间和命中的原始片段。
        优先匹配:
        - multi_session_YYYYMMDD_HHMMSS
        - multi_sessions_YYYYMMDD_HHMMSS
        其次退化为:
        - all_raw_data/YYYYMMDD -> 当天 00:00:00（北京时间）转 UTC
        """
        if not session_path:
            return None, ""

        dt_match = re.search(
            r"multi_sessions?_(\d{8})_(\d{6})", session_path, re.IGNORECASE
        )
        if dt_match:
            raw_value = dt_match.group(0)
            try:
                local_dt_str = (
                    f"{dt_match.group(1)[:4]}-{dt_match.group(1)[4:6]}-{dt_match.group(1)[6:8]}"
                    f"T{dt_match.group(2)[:2]}:{dt_match.group(2)[2:4]}:{dt_match.group(2)[4:6]}"
                )
                dt = parse_datetime_to_utc(local_dt_str)
                return dt, raw_value
            except Exception:
                pass

        date_match = re.search(r"all_raw_data/(\d{8})", session_path, re.IGNORECASE)
        if date_match:
            raw_value = date_match.group(0)
            try:
                local_date_str = f"{date_match.group(1)[:4]}-{date_match.group(1)[4:6]}-{date_match.group(1)[6:8]}"
                dt = parse_datetime_to_utc(local_date_str)
                return dt, raw_value
            except Exception:
                pass

        return None, ""

    @staticmethod
    async def create_data(data: DataCreate, email: str) -> DataRead:
        d = data.model_dump(exclude_none=True)
        d["evaluate_status"] = DataService.check_evaluate_status(d["arms"])
        d["baseline0"] = d["evaluate_status"]
        d["user"] = email
        if not d["session_path"].startswith("all_raw_data"):
            pattern = r"multi_session_(\d{8})"
            match = re.search(pattern, d["session_path"])
            if match:
                datestr = match.group(1)
                d["session_path"] = "all_raw_data/" + datestr + "/" + d["session_path"]
            else:
                logger.error(
                    f"Date not found in the expected format. {d['session_path']}"
                )
        existing = await Data.find_one(Data.session_path == d["session_path"])
        if existing:
            return DataRead.model_validate(existing)

        t = await TaskService.get_task_ks(
            d["task_id"], ["project_id", "out_task_id", "scene_type", "task_type"]
        )
        if t:
            d["project_id"] = t.get("project_id")
            d["out_task_id"] = t.get("out_task_id")
            d["scene_type"] = t.get("scene_type")
            d["task_type"] = t.get("task_type")
        datadoc = Data(**d)
        await datadoc.insert()
        if datadoc.status != "DELETE":
            tasks_to_run = []
            try:
                tasks_to_run.append(
                    SubTaskService.data_count_add(
                        d["task_id"], d["sub_task_id"], d["evaluate_status"] == "PASS"
                    )
                )
                tasks_to_run.append(
                    SubTaskService.data_duration_add(
                        d["task_id"],
                        d["sub_task_id"],
                        d["duration"],
                        d["evaluate_status"] == "PASS",
                    )
                )
                await asyncio.gather(*tasks_to_run)
            except Exception as e:
                logger.error(
                    f"Failed to update data count after creating data {datadoc.id}: {e}"
                )
        return DataRead.model_validate(datadoc)

    @staticmethod
    async def insert_data(data: DataCreate) -> DataRead:
        d = data.model_dump(exclude_none=True)
        session_path = d.pop("session_path")
        if not session_path.startswith("all_raw_data"):
            pattern = r"multi_session_(\d{8})"
            match = re.search(pattern, session_path)
            if match:
                datestr = match.group(1)
                session_path = "all_raw_data/" + datestr + "/" + session_path
            else:
                logger.error("Date not found in the expected format.")
        # 补齐 task_id / out_task_id / project_id / scene_type / task_type
        task = None
        if "task_id" not in d and d.get("out_task_id") and d.get("tenant_id"):
            task = await Task.find_one(
                Task.out_task_id == d["out_task_id"], Task.tenant_id == d["tenant_id"]
            )
            if task:
                d["task_id"] = task.id
                d["project_id"] = task.project_id
                d["scene_type"] = task.scene_type
                d["task_type"] = task.task_type
        # 缺少 duration 时，使用任务 time_limit 作为兜底
        if "duration" not in d and task and task.time_limit is not None:
            d["duration"] = task.time_limit
        # 导入数据默认视为已上传
        if "upload_tos" not in d:
            d["upload_tos"] = True
        # 如果已有 sub_task_id 且缺少工位信息，补齐 workstation / computer_sn
        if (d.get("sub_task_id") is not None) and (
            "workstation" not in d or "computer_sn" not in d
        ):
            subtask = await SubTask.get(d["sub_task_id"])
            if subtask:
                if "workstation" not in d:
                    d["workstation"] = subtask.workstation
                if "computer_sn" not in d:
                    d["computer_sn"] = subtask.computer_sn
        # 缺少 collect_at 时，尽量从路径推断采集时间
        if "collect_at" not in d:
            dt_utc, _ = DataService._parse_datetime_from_path(session_path)
            if dt_utc:
                d["collect_at"] = dt_utc
        # 补 evaluate_status
        if "evaluate_status" not in d:
            d["evaluate_status"] = DataService.check_evaluate_status(d.get("arms", []))
        existing = await Data.find_one(Data.session_path == session_path)
        if existing:
            for key, value in d.items():
                setattr(existing, key, value)
            await existing.save()
            return DataRead.model_validate(existing)
        else:
            d["session_path"] = session_path
            datadoc = Data(**d)
            await datadoc.insert()
            return DataRead.model_validate(datadoc)

    @staticmethod
    async def recompute_task_stats(
        tenant_id: PydanticObjectId, include_subtask: bool = False
    ) -> Dict[str, int]:
        pipeline = [
            {
                "$match": {
                    "tenant_id": tenant_id,
                    "status": {"$ne": "DELETE"},
                    "task_id": {"$ne": None},
                }
            },
            {
                "$group": {
                    "_id": "$task_id",
                    "data_count": {"$sum": 1},
                    "pass_count": {
                        "$sum": {"$cond": [{"$eq": ["$evaluate_status", "PASS"]}, 1, 0]}
                    },
                    "data_duration": {"$sum": {"$ifNull": ["$duration", 0]}},
                    "pass_duration": {
                        "$sum": {
                            "$cond": [
                                {"$eq": ["$evaluate_status", "PASS"]},
                                {"$ifNull": ["$duration", 0]},
                                0,
                            ]
                        }
                    },
                }
            },
        ]
        task_groups = await Data.aggregate(pipeline).to_list()
        task_ids = [g["_id"] for g in task_groups]
        old_values = {}
        if task_ids:
            tasks = await Task.find({"_id": {"$in": task_ids}}).to_list()
            for t in tasks:
                old_values[str(t.id)] = {
                    "out_task_id": t.out_task_id,
                    "current_data_count": t.current_data_count,
                    "current_pass_data_count": t.current_pass_data_count,
                    "current_data_duration": t.current_data_duration,
                    "current_pass_data_duration": t.current_pass_data_duration,
                }

        # Reset task counters
        await Task.find({"tenant_id": tenant_id}).update_many(
            {
                "$set": {
                    "current_data_count": 0,
                    "current_pass_data_count": 0,
                    "current_data_duration": 0,
                    "current_pass_data_duration": 0,
                }
            }
        )

        for g in task_groups:
            await Task.find_one(Task.id == g["_id"]).update(
                {
                    "$set": {
                        "current_data_count": g["data_count"],
                        "current_pass_data_count": g["pass_count"],
                        "current_data_duration": g["data_duration"],
                        "current_pass_data_duration": g["pass_duration"],
                    }
                }
            )
            old = old_values.get(str(g["_id"]), {})
            logger.info(
                f"Task {g['_id']} (out_task_id={old.get('out_task_id', '')}) stats: "
                f"data_count {old.get('current_data_count', 0)} -> {g['data_count']}, "
                f"pass_count {old.get('current_pass_data_count', 0)} -> {g['pass_count']}, "
                f"data_duration {old.get('current_data_duration', 0)} -> {g['data_duration']}, "
                f"pass_duration {old.get('current_pass_data_duration', 0)} -> {g['pass_duration']}"
            )

        subtask_updated = 0
        if include_subtask:
            sub_pipeline = [
                {
                    "$match": {
                        "tenant_id": tenant_id,
                        "status": {"$ne": "DELETE"},
                        "sub_task_id": {"$ne": None},
                    }
                },
                {
                    "$group": {
                        "_id": "$sub_task_id",
                        "data_count": {"$sum": 1},
                        "pass_count": {
                            "$sum": {
                                "$cond": [
                                    {"$eq": ["$evaluate_status", "PASS"]},
                                    1,
                                    0,
                                ]
                            }
                        },
                        "data_duration": {"$sum": {"$ifNull": ["$duration", 0]}},
                        "pass_duration": {
                            "$sum": {
                                "$cond": [
                                    {"$eq": ["$evaluate_status", "PASS"]},
                                    {"$ifNull": ["$duration", 0]},
                                    0,
                                ]
                            }
                        },
                    }
                },
            ]
            sub_groups = await Data.aggregate(sub_pipeline).to_list()
            subtask_ids = [g["_id"] for g in sub_groups]
            old_sub_values = {}
            if subtask_ids:
                subtasks = await SubTask.find({"_id": {"$in": subtask_ids}}).to_list()
                for st in subtasks:
                    old_sub_values[str(st.id)] = {
                        "current_data_count": st.current_data_count,
                        "current_pass_data_count": st.current_pass_data_count,
                        "current_data_duration": st.current_data_duration,
                        "current_pass_data_duration": st.current_pass_data_duration,
                    }
            # Reset subtask counters (for subtasks without data)
            await SubTask.find({"tenant_id": tenant_id}).update_many(
                {
                    "$set": {
                        "current_data_count": 0,
                        "current_pass_data_count": 0,
                        "current_data_duration": 0,
                        "current_pass_data_duration": 0,
                    }
                }
            )
            for g in sub_groups:
                await SubTask.find_one(SubTask.id == g["_id"]).update(
                    {
                        "$set": {
                            "current_data_count": g["data_count"],
                            "current_pass_data_count": g["pass_count"],
                            "current_data_duration": g["data_duration"],
                            "current_pass_data_duration": g["pass_duration"],
                        }
                    }
                )
                old = old_sub_values.get(str(g["_id"]), {})
                logger.info(
                    f"SubTask {g['_id']} stats: "
                    f"data_count {old.get('current_data_count', 0)} -> {g['data_count']}, "
                    f"pass_count {old.get('current_pass_data_count', 0)} -> {g['pass_count']}, "
                    f"data_duration {old.get('current_data_duration', 0)} -> {g['data_duration']}, "
                    f"pass_duration {old.get('current_pass_data_duration', 0)} -> {g['pass_duration']}"
                )
            subtask_updated = len(sub_groups)

        return {"task_updated": len(task_groups), "subtask_updated": subtask_updated}

    @staticmethod
    async def update_data(d: DataUpdate) -> DataRead:
        update_data = d.model_dump(exclude_unset=True)
        update_data["updated_at"] = datetime.utcnow()
        existing = await Data.find_one({"session_path": d.session_path})
        if existing:
            await existing.set(update_data)
            return DataRead(**existing.model_dump(exclude_none=True))
        else:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="数据未找到"
            )

    @staticmethod
    async def update_evaluate_data(d: DataEvaluateUpdate) -> DataRead:
        update_data = d.model_dump(exclude_unset=True)
        update_data["updated_at"] = datetime.utcnow()
        existing = await Data.find_one({"session_path": d.session_path})
        if not existing:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="数据未找到"
            )

        old_status = getattr(existing, "evaluate_status", None)
        new_status = update_data.get("evaluate_status", old_status)

        await existing.set(update_data)

        # 兼容老数据：无 task_id 时不更新统计
        if existing.task_id is None:
            return DataRead(**existing.model_dump(exclude_none=True))

        if old_status == new_status:
            return DataRead(**existing.model_dump(exclude_none=True))

        duration = getattr(existing, "duration", 0) or 0
        passed_delta = 0
        duration_delta = 0

        if old_status == "PASS" and new_status != "PASS":
            passed_delta = -1
            duration_delta = -duration
        elif old_status != "PASS" and new_status == "PASS":
            passed_delta = 1
            duration_delta = duration

        if passed_delta != 0 or duration_delta != 0:
            update_task = {
                "$inc": {
                    "current_pass_data_count": passed_delta,
                    "current_pass_data_duration": duration_delta,
                }
            }
            await Task.find_one(Task.id == existing.task_id).update(update_task)
            if existing.sub_task_id is not None:
                await SubTask.find_one(SubTask.id == existing.sub_task_id).update(
                    update_task
                )

        return DataRead(**existing.model_dump(exclude_none=True))

    @staticmethod
    async def query_public_data(
        tenant_id: Optional[PydanticObjectId], params: DataQueryRequest
    ) -> DataQueryResponse:
        query: Dict[str, Any] = {"status": {"$ne": "DELETE"}}
        if tenant_id:
            query["tenant_id"] = tenant_id
        current = max(getattr(params, "current", 1), 1)
        size = min(max(getattr(params, "size", 5000), 1), 5000)

        task_ids = params.task_id_query or []
        if task_ids:
            query["out_task_id"] = {"$in": task_ids}
        else:
            keyword = (getattr(params, "keyword_query", None) or "").strip()
            if keyword:
                if len(keyword) < 2:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="keyword_query 至少需要 2 个字符",
                    )
                task_query: Dict[str, Any] = {
                    "status": {"$ne": "DELETE"},
                    "$or": [
                        {"name": {"$regex": keyword, "$options": "i"}},
                        {"en_name": {"$regex": keyword, "$options": "i"}},
                    ],
                }
                if tenant_id:
                    task_query["tenant_id"] = tenant_id
                matched_tasks = await Task.find(task_query).limit(2000).to_list()
                matched_out_task_ids = list(
                    {
                        t.out_task_id
                        for t in matched_tasks
                        if getattr(t, "out_task_id", None)
                    }
                )
                if not matched_out_task_ids:
                    query["out_task_id"] = {"$in": ["__NO_MATCH__"]}
                else:
                    query["out_task_id"] = {"$in": matched_out_task_ids}

        if params.time_range_query and len(params.time_range_query) == 2:
            start = parse_datetime_to_utc(params.time_range_query[0])
            end = parse_datetime_to_utc(params.time_range_query[1])
            if start or end:
                time_filter: Dict[str, Any] = {}
                if start:
                    time_filter["$gte"] = start
                if end:
                    time_filter["$lte"] = end
                query["created_at"] = time_filter

        if params.arm_type_query:
            query["layout"] = {"$in": params.arm_type_query}
        if params.scene_type_query:
            query["scene_type"] = {"$in": params.scene_type_query}
        if params.task_type_query:
            task_type_values = params.task_type_query
            if "PRO" in task_type_values:
                query["$and"] = query.get("$and", []) + [
                    {
                        "$or": [
                            {"task_type": {"$in": task_type_values}},
                            {"task_type": {"$exists": False}},
                            {"task_type": None},
                            {"task_type": ""},
                        ]
                    }
                ]
            else:
                query["task_type"] = {"$in": task_type_values}
        if params.evaluate_status_query:
            query["evaluate_status"] = {"$in": params.evaluate_status_query}

        if params.urdf_evaluation:
            or_conditions = []
            field_map = {
                "acone": "urdf_acone",
                "realman": "urdf_realman",
                "galaxea": "urdf_galaxea",
                "franka": "urdf_franka",
            }
            for cond in params.urdf_evaluation:
                and_conditions = []
                for t in cond.urdf_type_query:
                    field = field_map.get(t.strip().lower())
                    if not field:
                        continue
                    if cond.passed:
                        and_conditions.append({field: "PASS"})
                    else:
                        and_conditions.append({field: {"$ne": "PASS"}})
                if and_conditions:
                    or_conditions.append({"$and": and_conditions})
            if or_conditions:
                query["$and"] = query.get("$and", []) + [{"$or": or_conditions}]

        total_records = await Data.find(query).count()
        docs = (
            await Data.find(query)
            .sort("-created_at")
            .skip(size * (current - 1))
            .limit(size)
            .to_list()
        )
        urdf_distribution: Dict[str, int] = {
            "acone": 0,
            "realman": 0,
            "galaxea": 0,
            "franka": 0,
        }
        evaluate_distribution: Dict[str, int] = {"PASS": 0, "FAIL": 0, "UNKNOW": 0}
        arm_distribution: Dict[str, int] = {}

        min_time = None
        max_time = None
        data_items = []
        for d in docs:
            created_at = getattr(d, "created_at", None)
            if created_at:
                min_time = created_at if min_time is None else min(min_time, created_at)
                max_time = created_at if max_time is None else max(max_time, created_at)

            for k, field in {
                "acone": "urdf_acone",
                "realman": "urdf_realman",
                "galaxea": "urdf_galaxea",
                "franka": "urdf_franka",
            }.items():
                if getattr(d, field, None) == "PASS":
                    urdf_distribution[k] += 1

            at = getattr(d, "layout", None)
            if at:
                arm_distribution[at] = arm_distribution.get(at, 0) + 1
            es = getattr(d, "evaluate_status", None)
            if es in evaluate_distribution:
                evaluate_distribution[es] += 1

            data_items.append(
                {
                    "data_id": str(d.id),
                    "session_path": d.session_path,
                    "collect_at": getattr(d, "collect_at", None),
                    "created_at": d.created_at,
                    "out_task_id": getattr(d, "out_task_id", None),
                    "scene_type": getattr(d, "scene_type", None),
                    "task_type": getattr(d, "task_type", None),
                    "arm_type": getattr(d, "layout", None),
                    "quality_info": {
                        "evaluate_status": getattr(d, "evaluate_status", None),
                        "baseline1": getattr(d, "baseline1", None),
                        "baseline1_version": getattr(d, "baseline1_version", None),
                        "baseline1_bad_reason": getattr(
                            d, "baseline1_bad_reason", None
                        ),
                        "urdf_acone": getattr(d, "urdf_acone", None),
                        "urdf_realman": getattr(d, "urdf_realman", None),
                        "urdf_galaxea": getattr(d, "urdf_galaxea", None),
                        "urdf_franka": getattr(d, "urdf_franka", None),
                        "baseline0": getattr(d, "baseline0", None),
                        "baseline0_version": getattr(d, "baseline0_version", None),
                        "merged_status": getattr(d, "merged_status", None),
                        "left_fusion": getattr(d, "left_fusion", None),
                        "right_fusion": getattr(d, "right_fusion", None),
                    },
                }
            )

        time_range = None
        if min_time and max_time:
            time_range = [
                min_time.isoformat(timespec="seconds"),
                max_time.isoformat(timespec="seconds"),
            ]

        return DataQueryResponse(
            metadata={
                "generated_at": datetime.now(timezone.utc),
                "query_params": {
                    **params.model_dump(),
                    "current": current,
                    "size": size,
                },
                "api_version": "1.0.0",
            },
            summary={
                "total_records": total_records,
                "evaluate_distribution": evaluate_distribution,
                "urdf_distribution": urdf_distribution,
                "arm_distribution": arm_distribution or None,
                "time_range": time_range,
            },
            data_items=data_items,
        )

    @staticmethod
    async def get_data(data_id: PydanticObjectId) -> DataRead:
        d = await Data.get(data_id)
        if not d:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="数据未找到"
            )
        try:
            project_future = Project.get(d.project_id)
            task_future = Task.get(d.task_id)
            user_future = User.find_one({"email": d.user})
            task_doc, user_doc, project_doc = await asyncio.gather(
                task_future, user_future, project_future, return_exceptions=True
            )
            if isinstance(task_doc, Exception):
                logger.warning(f"Error fetching task {d.task_id}: {task_doc}")
                task_name = None
            else:
                task_name = getattr(task_doc, "name", None)
            if isinstance(user_doc, Exception):
                logger.warning(f"Error fetching user {d.user}: {user_doc}")
                user_name = None
            else:
                user_name = getattr(user_doc, "nickname", None)
            if isinstance(project_doc, Exception):
                logger.warning(f"Error fetching user {d.project_id}: {project_doc}")
                project_name = None
            else:
                project_name = getattr(project_doc, "name", None)
        except Exception as e:
            logger.warning(f"Error during concurrent fetch for task/user: {e}")
            task_name = None
            user_name = None
            project_name = None

        return DataRead(
            **d.model_dump(),
            task_name=task_name,
            user_name=user_name,
            project_name=project_name,
        )

    @staticmethod
    async def list_data(
        size: int = 20,
        current: int = 1,
        task_id: PydanticObjectId = None,
        sub_task_id: PydanticObjectId = None,
        project_id: PydanticObjectId = None,
        start_date: date = None,
        email: str = None,
        scene_type: Optional[str] = None,
        task_type: Optional[str] = None,
        tenant_id: Optional[PydanticObjectId] = None,
        out_task_id: Optional[str] = None,
    ) -> PaginationModel[DataRead]:
        filter_dict: dict = {}
        if tenant_id:
            filter_dict["tenant_id"] = tenant_id
        if out_task_id:
            filter_dict["out_task_id"] = out_task_id
        if task_id:
            filter_dict["task_id"] = task_id
        if sub_task_id:
            filter_dict["sub_task_id"] = sub_task_id
        if project_id:
            filter_dict["project_id"] = project_id
        if scene_type:
            filter_dict["scene_type"] = scene_type
        if task_type:
            filter_dict["task_type"] = task_type
        if start_date:
            start_of_day, next_day_start = date_to_utc_range(start_date)
            filter_dict["created_at"] = {"$gte": start_of_day, "$lt": next_day_start}
        if email:
            filter_dict["user"] = email

        total = await Data.find(filter_dict).count()

        try:
            paginated_docs = (
                await Data.find(filter_dict)
                .sort("-created_at")
                .skip(size * (current - 1))
                .limit(size)
                .to_list()
            )
            items: List[DataRead] = [
                DataRead.model_validate(doc) for doc in paginated_docs
            ]
            return PaginationModel(total=total, current=current, size=size, items=items)
        except Exception:
            import traceback

            logger.error(traceback.format_exc())

    @staticmethod
    async def list_data_detail(
        size: int = 20,
        current: int = 1,
        task_id: PydanticObjectId = None,
        sub_task_id: PydanticObjectId = None,
        project_id: PydanticObjectId = None,
        start_date: date = None,
        email: str = None,
        scene_type: Optional[str] = None,
        task_type: Optional[str] = None,
        tenant_id: Optional[PydanticObjectId] = None,
        out_task_id: Optional[str] = None,
    ) -> PaginationModel[DataRead]:
        filter_dict: dict = {}
        if tenant_id:
            filter_dict["tenant_id"] = tenant_id
        if out_task_id:
            filter_dict["out_task_id"] = out_task_id
        if task_id:
            filter_dict["task_id"] = task_id
        if sub_task_id:
            filter_dict["sub_task_id"] = sub_task_id
        if project_id:
            filter_dict["project_id"] = project_id
        if scene_type:
            filter_dict["scene_type"] = scene_type
        if task_type:
            filter_dict["task_type"] = task_type
        if start_date:
            start_of_day, next_day_start = date_to_utc_range(start_date)
            filter_dict["created_at"] = {"$gte": start_of_day, "$lt": next_day_start}
        if email:
            filter_dict["user"] = email
        pipeline = [
            {"$match": filter_dict},
            {
                "$lookup": {
                    "from": "task",
                    "localField": "task_id",
                    "foreignField": "_id",
                    "as": "task_info",
                }
            },
            {
                "$lookup": {
                    "from": "user",
                    "localField": "user",
                    "foreignField": "email",
                    "as": "user_info",
                }
            },
            {"$unwind": {"path": "$task_info", "preserveNullAndEmptyArrays": True}},
            {"$unwind": {"path": "$user_info", "preserveNullAndEmptyArrays": True}},
            *(
                [{"$match": {"task_info.scene_type": scene_type.value}}]
                if scene_type is not None
                else []
            ),
            {
                "$project": {
                    "id": "$_id",
                    "task_id": 1,
                    "project_id": 1,
                    "task_name": "$task_info.name",
                    "sub_task_id": 1,
                    "workstation": 1,
                    "computer_sn": 1,
                    "user": 1,
                    "user_name": "$user_info.nickname",
                    "created_at": 1,
                    "session_path": 1,
                    "arms": 1,
                    "bg": 1,
                    "duration": 1,
                    "evaluate_status": 1,
                    "task_type": 1,
                    "_id": 0,
                }
            },
            {
                "$facet": {
                    "paginated_results": [
                        {"$sort": {"created_at": -1}},
                        {"$skip": size * (current - 1)},
                        {"$limit": size},
                    ],
                    "total_count": [{"$count": "count"}],
                }
            },
        ]

        aggregation_result = await Data.aggregate(pipeline).to_list()

        paginated_docs = aggregation_result[0]["paginated_results"]
        total_count_list = aggregation_result[0]["total_count"]
        total = total_count_list[0]["count"] if total_count_list else 0

        items: List[DataRead] = [DataRead.model_validate(doc) for doc in paginated_docs]
        return PaginationModel(total=total, current=current, size=size, items=items)

    @staticmethod
    async def export(
        target_date: date, workstation: str, tenant_id: PydanticObjectId
    ) -> dict:
        start_of_day, next_day_start = date_to_utc_range(target_date)
        filter_dict: dict = {
            "created_at": {"$gte": start_of_day, "$lt": next_day_start},
            "workstation": workstation,
        }
        logger.info(filter_dict)
        filter_dict["tenant_id"] = tenant_id
        pipeline = [
            {"$match": filter_dict},
            {
                "$lookup": {
                    "from": "task",
                    "localField": "task_id",
                    "foreignField": "_id",
                    "as": "task_info",
                }
            },
            {
                "$lookup": {
                    "from": "user",
                    "localField": "user",
                    "foreignField": "email",
                    "as": "user_info",
                }
            },
            {"$unwind": "$task_info"},
            {"$unwind": "$user_info"},
            {
                "$project": {
                    "id": "$_id",
                    "task_id": 1,
                    "task_name": "$task_info.name",
                    "workstation": 1,
                    "computer_sn": 1,
                    "user_name": "$user_info.nickname",
                    "created_at": 1,
                    "session_path": 1,
                    "arms": 1,
                    "bg": 1,
                    "duration": 1,
                    "evaluate_status": 1,
                    "_id": 0,
                }
            },
        ]

        documents = await Data.aggregate(pipeline).to_list()
        rows = []
        for doc in documents:
            base_row = {
                "task_id": str(doc["task_id"]),
                "created_at": doc["created_at"],
                "task_name": doc["task_name"],
                "user_name": doc["user_name"],
                "workstation": doc["workstation"],
                "computer_sn": doc["computer_sn"],
                "session_path": doc["session_path"],
                "bg": doc.get("bg", "default"),
                "duration": doc["duration"],
            }

            if not doc["arms"]:
                row = base_row.copy()
                row.update(
                    {
                        "arm": None,
                        "merged_status": None,
                        "data_status": None,
                        "overall_status": None,
                        "skipped_count": None,
                        "merged_file": None,
                        "evaluate_status": None,
                    }
                )
                rows.append(row)
            else:
                for arm_data in doc["arms"]:
                    row = base_row.copy()
                    row.update(
                        {
                            "arm": arm_data["arm"],
                            "merged_status": arm_data["merged_status"],
                            "data_status": arm_data["data_status"],
                            "overall_status": arm_data["overall_status"],
                            "skipped_count": arm_data["skipped_count"],
                            "merged_file": arm_data["merged_file"],
                            "evaluate_status": arm_data["evaluate_status"],
                        }
                    )
                    rows.append(row)
        return rows

    @staticmethod
    async def count_pass_data_by_out_task_id(
        out_task_id: str, tenant_id: PydanticObjectId
    ) -> int:
        """
        统计OutTask下合格数据的数量（仅计数，不查询具体路径）
        性能比 find_pass_data_by_out_task_id 高100倍+
        """
        if not out_task_id or not out_task_id.strip():
            raise ValueError("外部任务ID不能为空")

        try:
            pipeline = [
                {
                    "$match": {
                        "tenant_id": tenant_id,
                        "out_task_id": out_task_id.strip(),
                        "evaluate_status": "PASS",
                        "session_path": {"$regex": "^all_raw_data"},
                        "status": "NORMAL",
                    }
                },
                {"$count": "total"},
            ]
            result = await Data.aggregate(pipeline).to_list(length=1)
            return result[0]["total"] if result else 0

        except Exception as e:
            logger.error(f"统计数据数量失败 | out_task_id={out_task_id}: {e}")
            return 0

    @staticmethod
    async def find_pass_data_by_out_task_id(
        out_task_id: str, tenant_id: PydanticObjectId, limit: int
    ) -> List[str]:
        """
        根据外部任务ID查询符合条件的session_path列表
        """
        if not out_task_id or not out_task_id.strip():
            raise ValueError("外部任务ID（out_task_id）不能为空或仅包含空白字符")

        try:
            # 修复：使用字典查询（更稳定）或正确的 Beanie 语法
            # 方式1：使用字典查询（推荐，最稳定）
            query_dict = {
                "tenant_id": tenant_id,
                "out_task_id": out_task_id.strip(),
                "evaluate_status": "PASS",
                "session_path": {"$regex": "^all_raw_data"},
                "status": "NORMAL",
            }

            cursor = Data.find(query_dict).limit(limit)

            session_paths = []
            async for doc in cursor:
                session_paths.append(doc.session_path)

            return list(set(session_paths))  # 去重

        except Exception as e:
            raise RuntimeError(
                f"查询合格数据失败 | out_task_id={out_task_id} | 错误：{str(e)}"
            ) from e

    @staticmethod
    async def transcode_video_by_data_id(data_id: PydanticObjectId) -> Dict:
        """
        根据数据ID查找session_path并执行视频转码

        Args:
            data_id: 数据ID（MongoDB的_id或业务ID，根据实际存储调整）

        Returns:
            转码结果字典，包含签名URL等信息

        Raises:
            ValueError: 参数无效或数据不存在
            RuntimeError: 转码过程异常
        """
        try:
            data_doc = await Data.get(data_id)
            if not data_doc:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND, detail="数据未找到"
                )
            session_path = data_doc.session_path
            logger.info(f"✅ 已找到 data_id={data_id} | session_path={session_path}")

            # 2. 调用视频转码函数
            result = await tos_transcode_hand_videos_async(data_id, session_path)
            return result

        except Exception as e:
            logger.exception(f"视频转码服务异常 | data_id={data_id}")
            raise RuntimeError(
                f"视频转码服务执行失败 | data_id={data_id} | 错误：{str(e)}"
            ) from e
