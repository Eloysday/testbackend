from typing import List, Optional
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
)
from app.services.task_service import TaskService
from app.services.sub_task_service import SubTaskService
from datetime import datetime, date, timezone, timedelta
from app.core.logging_config import logger
import asyncio
from fastapi import HTTPException, status
from concurrent.futures import ThreadPoolExecutor
from app.utils.tos_util import tos_publish
import traceback


TOS_THREAD_POOL = ThreadPoolExecutor(max_workers=20)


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
    async def find_pass_data_count_by_out_task_ids(out_task_ids: List[str]) -> dict:
        # 1. 入参校验
        if not out_task_ids:
            raise ValueError("外部任务ID列表（out_task_ids）不能为空")
        if not isinstance(out_task_ids, list):
            raise TypeError("外部任务ID列表（out_task_ids）必须为列表类型")

        # 过滤空值/空白字符的ID，避免无效查询
        valid_out_task_ids = [
            tid.strip() for tid in out_task_ids if tid and tid.strip()
        ]
        if not valid_out_task_ids:
            raise ValueError("外部任务ID列表中无有效ID（均为空或空白字符）")
        try:
            pipeline = [
                # 第一步：匹配条件
                {
                    "$match": {
                        "out_task_id": {"$in": valid_out_task_ids},
                        "evaluate_status": "PASS",
                        "session_path": {"$regex": "^all_raw_data"},
                        "status": "NORMAL",
                    }
                },
                # 第二步：按out_task_id和session_path分组（去重）
                {
                    "$group": {
                        "_id": {
                            "out_task_id": "$out_task_id",
                            "session_path": "$session_path",
                        }
                    }
                },
                # 第三步：按out_task_id统计去重后的数量
                {"$group": {"_id": "$_id.out_task_id", "count": {"$sum": 1}}},
            ]

            # 执行聚合查询（直接调用MongoDB原生聚合，兼容所有Beanie版本）
            agg_result = await Data.collection.aggregate(pipeline).to_list(length=None)

            # 初始化结果字典
            count_result = {tid: 0 for tid in out_task_ids}
            for item in agg_result:
                task_id = item["_id"]
                count = item["count"]
                count_result[task_id] = count

            return count_result
        except Exception as e:
            raise RuntimeError(
                f"批量统计合格数据失败 | 任务ID列表={out_task_ids} | 错误：{str(e)}"
            )

    @staticmethod
    async def find_pass_data_by_out_task_id(out_task_id: str, limit: int) -> List[str]:
        """
        根据外部任务ID查询符合条件的session_path列表
        查询条件：
        1. out_task_id 严格匹配传入值
        2. evaluate_status = "PASS"
        3. session_path 以 "all_raw_data" 为前缀
        4. 状态为正常（status = "NORMAL"，排除已删除数据）

        :param out_task_id: 外部任务ID
        :return: 符合条件的session_path字符串列表
        """
        # 校验入参：避免空值查询
        if not out_task_id or not out_task_id.strip():
            raise ValueError("外部任务ID（out_task_id）不能为空或仅包含空白字符")

        try:
            # 构建查询条件（Beanie/ODMantic 语法）
            query = (
                Data.out_task_id
                == out_task_id.strip()  # 匹配外部任务ID（去空格）
                & (Data.evaluate_status == "PASS")  # 总评估状态为PASS
                & Data.session_path.startswith("all_raw_data")  # 路径以all_raw_data开头
                & (Data.status == "NORMAL")  # 排除已删除数据（可选，根据业务需求）
            )

            # 执行查询：仅返回session_path字段，减少数据传输
            # .only("session_path") 只加载需要的字段，提升性能
            # .to_list() 转为列表（异步）
            pass_data_list = (
                await Data.find(
                    query,
                    projection=Data.session_path,  # 仅投影session_path字段（性能优化）
                )
                .limit(limit + 50)
                .to_list()
            )

            # 提取session_path列表并去重（避免重复路径）
            session_paths = list({item.session_path for item in pass_data_list})

            return session_paths[:limit]

        except Exception as e:
            # 捕获并抛出有意义的异常，便于排查
            raise RuntimeError(
                f"查询合格数据失败 | out_task_id={out_task_id} | 错误：{str(e)}"
            ) from e

    @staticmethod
    async def update_publish_status(
        publish_id: str, status: str, result: dict = {}
    ) -> bool:
        logger.info(f"publish_id {publish_id} status {status} result {result}")

    @staticmethod
    async def publish(publish_id: str, session_path_list: List[str]) -> bool:
        if not publish_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="发布ID（publish_id）不能为空",
            )

        if not session_path_list or len(session_path_list) == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="会话路径列表（session_path_list）不能为空",
            )

        # 校验路径格式（示例：必须以 all_raw_data/ 开头）
        invalid_paths = [
            p for p in session_path_list if not p.startswith("all_raw_data/")
        ]
        if invalid_paths:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"无效的会话路径（必须以all_raw_data/开头）：{invalid_paths}",
            )

        # ==================== 步骤3：定义后台执行的TOS任务 ====================
        def _run_tos_publish():
            """
            后台同步执行TOS发布逻辑（运行在线程池）
            """
            try:
                try:
                    loop = asyncio.get_running_loop()
                except RuntimeError:
                    # 若当前线程无事件循环，使用主线程的循环（需确保主线程已创建）
                    loop = asyncio.get_event_loop()

                async def update_running_status():
                    return await update_publish_status.update_publish_status(
                        publish_id, "running"
                    )

                future_running = asyncio.run_coroutine_threadsafe(
                    update_running_status(), loop
                )
                future_running.result(timeout=3)
                logger.info(f"任务状态更新为运行中 | publish_id={publish_id}")

                result = tos_publish(publish_id, session_path_list)

                if result["success"]:
                    logger.success(
                        f"TOS发布任务完成 | publish_id={publish_id} | 总文件数={result['total_count']}"
                    )

                    async def update_publish_status():
                        await update_publish_status.update_publish_status(
                            publish_id, "success", result
                        )

                    future_success = asyncio.run_coroutine_threadsafe(
                        update_publish_status(), loop
                    )
                    future_success.result(timeout=3)
                else:
                    logger.error(
                        f"TOS发布任务失败 | publish_id={publish_id} | {result['msg']}"
                    )

                    async def update_publish_status():
                        await update_publish_status.update_publish_status(
                            publish_id, "faild", result
                        )

                    future_success = asyncio.run_coroutine_threadsafe(
                        update_publish_status(), loop
                    )
                    future_success.result(timeout=3)
            except Exception as e:
                # 捕获所有异常，更新任务状态为失败
                error_detail = f"{str(e)}\n{traceback.format_exc()}"
                logger.error(
                    f"TOS发布任务失败 | publish_id={publish_id} | 错误={error_detail}"
                )
                loop = asyncio.get_event_loop()

                async def update_publish_status():
                    await update_publish_status.update_publish_status(
                        publish_id, "faild", {"msg": error_detail}
                    )

                future_success = asyncio.run_coroutine_threadsafe(
                    update_publish_status(), loop
                )
                future_success.result(timeout=3)

        # ==================== 步骤4：提交后台任务到线程池 ====================
        loop = asyncio.get_running_loop()
        loop.run_in_executor(TOS_THREAD_POOL, _run_tos_publish)

        # ==================== 步骤5：立即返回任务信息（不阻塞） ====================
        return True
