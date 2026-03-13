from typing import List, Optional, Dict
from beanie import PydanticObjectId
from app.models.data import (
    Data,
)
from app.models.task import Task
from app.models.user import User
from app.schemas.response import PaginationModel
from app.schemas.data_schema import (
    DataCreate,
    DataRead,
    DataUpdate,
)
from app.services.task_service import TaskService
from app.services.sub_task_service import SubTaskService
from datetime import datetime, date, timezone, timedelta
from app.core.logging_config import logger
import asyncio
from fastapi import HTTPException, status
import re
from app.utils.tos_util2 import tos_transcode_hand_videos_async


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
    async def create_data(data: DataCreate, email: str) -> DataRead:
        d = data.model_dump(exclude_none=True)
        d["evaluate_status"] = DataService.check_evaluate_status(d["arms"])
        d["user"] = email
        if not d["session_path"].startswith("all_raw_data"):
            pattern = r"multi_session_(\d{8})"
            match = re.search(pattern, d["session_path"])
            if match:
                datestr = match.group(1)
                d["session_path"] = "all_raw_data/" + datestr + "/" + d["session_path"]
            else:
                logger.error("Date not found in the expected format.")

        t = await TaskService.get_task_ks(d["task_id"], ["project_id", "out_task_id"])
        if t:
            d["project_id"] = t.get("project_id")
            d["out_task_id"] = t.get("out_task_id")
            d["scene_type"] = t.get("scene_type")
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
    async def get_data(data_id: PydanticObjectId) -> DataRead:
        d = await Data.get(data_id)
        if not d:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="数据未找到"
            )
        try:
            task_future = Task.get(d.task_id)
            user_future = User.find_one({"email": d.user})
            task_doc, user_doc = await asyncio.gather(
                task_future, user_future, return_exceptions=True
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
        except Exception as e:
            logger.warning(f"Error during concurrent fetch for task/user: {e}")
            task_name = None
            user_name = None

        return DataRead(
            id=data_id,
            task_id=d.task_id,
            task_name=task_name,
            sub_task_id=d.sub_task_id,
            workstation=d.workstation,
            computer_sn=d.computer_sn,
            user=d.user,
            user_name=user_name,
            created_at=d.created_at,
            session_path=d.session_path,
            arms=d.arms,
            duration=d.duration,
            evaluate_status=d.evaluate_status,
            project_id=d.project_id,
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
        if start_date:
            start_of_day = datetime.combine(
                start_date, datetime.min.time().replace(tzinfo=timezone.utc)
            )
            next_day_start = datetime.combine(
                start_date + timedelta(days=1),
                datetime.min.time().replace(tzinfo=timezone.utc),
            )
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
        if start_date:
            start_of_day = datetime.combine(
                start_date, datetime.min.time().replace(tzinfo=timezone.utc)
            )
            next_day_start = datetime.combine(
                start_date + timedelta(days=1),
                datetime.min.time().replace(tzinfo=timezone.utc),
            )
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
        start_of_day = datetime.combine(
            target_date, datetime.min.time().replace(tzinfo=timezone.utc)
        )
        next_day_start = datetime.combine(
            target_date + timedelta(days=1),
            datetime.min.time().replace(tzinfo=timezone.utc),
        )
        filter_dict: dict = {
            "created_at": {"$gte": start_of_day, "$lt": next_day_start},
            "workstation": workstation,
        }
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
