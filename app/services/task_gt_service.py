from datetime import datetime, timezone
from typing import Optional

from beanie import PydanticObjectId
from fastapi import HTTPException

from app.models.data import Data
from app.models.pipeline_run_history import PipelineRunHistory
from app.models.task import Task
from app.models.task_gt import TaskGT
from app.schemas.response import PaginationModel
from app.schemas.task_gt_schema import (
    TaskGTRerunPipelineResponse,
    TaskGTCreate,
    TaskGTRead,
)
from app.services.task_stats_service import TaskStatsService


class TaskGTService:
    @staticmethod
    async def _get_normal_task(
        task_id: PydanticObjectId, tenant_id: PydanticObjectId
    ) -> Task:
        task = await Task.find_one(
            Task.id == task_id,
            Task.tenant_id == tenant_id,
            Task.status != "DELETE",
        )
        if not task:
            raise HTTPException(status_code=404, detail="任务不存在")
        return task

    @staticmethod
    async def _get_normal_data(
        data_id: PydanticObjectId, tenant_id: PydanticObjectId
    ) -> Data:
        data = await Data.find_one(
            Data.id == data_id,
            Data.tenant_id == tenant_id,
            Data.status != "DELETE",
        )
        if not data:
            raise HTTPException(status_code=404, detail="数据不存在")
        return data

    @staticmethod
    def _to_read(doc: TaskGT, task: Optional[Task] = None) -> TaskGTRead:
        read = TaskGTRead.model_validate(doc)
        read.is_current = bool(task and task.gt_id == doc.id)
        return read

    @staticmethod
    async def _reset_task_pipeline_data(
        task: Task,
        tenant_id: PydanticObjectId,
        now: datetime,
    ):
        result = await Data.get_motor_collection().update_many(
            {
                "tenant_id": tenant_id,
                "task_id": task.id,
                "status": {"$ne": "DELETE"},
                "evaluate_status": "PASS",
            },
            {
                "$set": {
                    "pipeline_stage": "unlabeled",
                    "pipeline_verdict": "na",
                    "pipeline_gt_id": None,
                    "pipeline_label_segments": [],
                    "pipeline_batch_id": None,
                    "pipeline_confidence_score": None,
                    "pipeline_error_reason": None,
                    "pipeline_dispatch_status": "PENDING",
                    "pipeline_dispatch_machine_id": None,
                    "pipeline_dispatch_claimed_at": None,
                    "pipeline_dispatch_lease_expire_at": None,
                    "pipeline_retry_count": 0,
                    "pipeline_checked_by": None,
                    "pipeline_checked_at": None,
                    "pipeline_reject_reason": None,
                    "pipeline_updated_at": now,
                }
            },
        )
        await PipelineRunHistory.find(
            {
                "tenant_id": tenant_id,
                "task_id": task.id,
                "pipeline_dispatch_status": "CLAIMED",
            }
        ).update_many(
            {
                "$set": {
                    "pipeline_dispatch_status": "DONE",
                    "pipeline_error_reason": "Task Pipeline状态被重置，关闭旧领取记录",
                    "pipeline_updated_at": now,
                    "updated_at": now,
                }
            }
        )
        return result

    @staticmethod
    async def create_gt(
        data: TaskGTCreate,
        tenant_id: PydanticObjectId,
        created_by: Optional[str] = None,
    ) -> TaskGTRead:
        task = await TaskGTService._get_normal_task(data.task_id, tenant_id)
        source_data = await TaskGTService._get_normal_data(data.data_id, tenant_id)
        if source_data.task_id != task.id:
            raise HTTPException(status_code=400, detail="数据不属于当前任务")

        gt = TaskGT(
            tenant_id=tenant_id,
            task_id=task.id,
            out_task_id=task.out_task_id,
            data_id=source_data.id,
            session_path=source_data.session_path,
            tos_bucket=source_data.tos_bucket,
            label_segments=data.label_segments,
            created_by=created_by,
            remark=data.remark,
        )
        await gt.insert()
        return TaskGTService._to_read(gt, task)

    @staticmethod
    async def list_gts(
        tenant_id: PydanticObjectId,
        size: int = 20,
        current: int = 1,
        task_id: Optional[PydanticObjectId] = None,
        data_id: Optional[PydanticObjectId] = None,
    ) -> PaginationModel[TaskGTRead]:
        filter_dict: dict = {"tenant_id": tenant_id}
        if task_id is not None:
            filter_dict["task_id"] = task_id
        if data_id is not None:
            filter_dict["data_id"] = data_id

        total = await TaskGT.find(filter_dict).count()
        docs = (
            await TaskGT.find(filter_dict)
            .skip(size * (current - 1))
            .limit(size)
            .sort([("created_at", -1)])
            .to_list()
        )

        current_task_ids = list({doc.task_id for doc in docs})
        tasks = (
            await Task.find(
                {"_id": {"$in": current_task_ids}, "tenant_id": tenant_id}
            ).to_list()
            if current_task_ids
            else []
        )
        task_map = {task.id: task for task in tasks}
        items = [TaskGTService._to_read(doc, task_map.get(doc.task_id)) for doc in docs]
        return PaginationModel(total=total, current=current, size=size, items=items)

    @staticmethod
    async def get_gt(
        gt_id: PydanticObjectId, tenant_id: PydanticObjectId
    ) -> TaskGTRead:
        gt = await TaskGT.find_one(
            TaskGT.id == gt_id,
            TaskGT.tenant_id == tenant_id,
        )
        if not gt:
            raise HTTPException(status_code=404, detail="真值记录不存在")
        task = await Task.find_one(Task.id == gt.task_id, Task.tenant_id == tenant_id)
        return TaskGTService._to_read(gt, task)

    @staticmethod
    async def get_current_gt(
        task_id: PydanticObjectId, tenant_id: PydanticObjectId
    ) -> Optional[TaskGTRead]:
        task = await TaskGTService._get_normal_task(task_id, tenant_id)
        if not task.gt_id:
            return None
        gt = await TaskGT.find_one(
            TaskGT.id == task.gt_id,
            TaskGT.tenant_id == tenant_id,
            TaskGT.task_id == task.id,
        )
        if not gt:
            return None
        return TaskGTService._to_read(gt, task)

    @staticmethod
    async def set_current_gt(
        task_id: PydanticObjectId,
        gt_id: PydanticObjectId,
        tenant_id: PydanticObjectId,
        pipeline_priority: int = 0,
        rerun_pipeline: bool = False,
    ) -> TaskGTRead:
        task = await TaskGTService._get_normal_task(task_id, tenant_id)
        gt = await TaskGT.find_one(
            TaskGT.id == gt_id,
            TaskGT.tenant_id == tenant_id,
        )
        if not gt:
            raise HTTPException(status_code=404, detail="真值记录不存在")
        if gt.task_id != task.id:
            raise HTTPException(status_code=400, detail="真值记录不属于当前任务")

        now = datetime.now(timezone.utc)
        # 真值记录保持不可变；当前生效版本只通过Task.gt_id表达。
        await task.set(
            {
                "gt_id": gt.id,
                "gt_status": "gt_updated",
                "pipeline_priority": pipeline_priority,
                "updated_at": now,
            }
        )
        task.gt_id = gt.id
        task.gt_status = "gt_updated"
        task.pipeline_priority = pipeline_priority

        if rerun_pipeline:
            # 选择立即重跑时，任务下已通过离线评估的数据重新进入批跑队列。
            # 旧Pipeline结果基于旧GT，必须清空，避免stage/verdict/segments出现矛盾状态。
            await TaskGTService._reset_task_pipeline_data(task, tenant_id, now)
            await TaskStatsService.refresh_pipeline_stats_for_task(task.id, tenant_id)
        return TaskGTService._to_read(gt, task)

    @staticmethod
    async def rerun_task_pipeline(
        task_id: PydanticObjectId,
        tenant_id: PydanticObjectId,
        pipeline_priority: Optional[int] = None,
    ) -> TaskGTRerunPipelineResponse:
        task = await TaskGTService._get_normal_task(task_id, tenant_id)
        if not task.gt_id:
            raise HTTPException(status_code=400, detail="任务未设置GT，不能触发重跑")

        now = datetime.now(timezone.utc)
        if pipeline_priority is not None:
            await task.set(
                {
                    "pipeline_priority": pipeline_priority,
                    "gt_status": "gt_updated",
                    "updated_at": now,
                }
            )
            task.pipeline_priority = pipeline_priority
            task.gt_status = "gt_updated"
        elif task.gt_status != "gt_updated":
            await task.set({"gt_status": "gt_updated", "updated_at": now})
            task.gt_status = "gt_updated"

        result = await TaskGTService._reset_task_pipeline_data(task, tenant_id, now)
        await TaskStatsService.refresh_pipeline_stats_for_task(task.id, tenant_id)
        return TaskGTRerunPipelineResponse(
            task_id=task.id,
            gt_id=task.gt_id,
            pipeline_priority=task.pipeline_priority,
            matched_count=result.matched_count,
            modified_count=result.modified_count,
        )
