from typing import Optional

from beanie import PydanticObjectId
from fastapi import APIRouter, Body, Depends, Path, Query

from app.core.dal import get_tenant_id
from app.core.permissions import require_permissions
from app.schemas.response import PaginationModel, ResponseModel
from app.schemas.task_gt_schema import (
    TaskGTRerunPipelineRequest,
    TaskGTRerunPipelineResponse,
    TaskGTCreate,
    TaskGTRead,
    TaskGTSetCurrent,
)
from app.services.task_gt_service import TaskGTService

router = APIRouter(prefix="/task_gt", tags=["任务GT"])


@router.post(
    "/",
    summary="创建任务真值记录",
    description=(
        "创建一条不可变的任务真值快照。"
        "out_task_id、session_path、tos_bucket由后端从Task/Data自动快照。"
        "权限要求：`task_gt:add`"
    ),
    response_model=ResponseModel[TaskGTRead],
)
async def create_task_gt(
    data: TaskGTCreate = Body(..., description="GT记录创建参数"),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
    user=Depends(require_permissions("task_gt:add")),
):
    gt = await TaskGTService.create_gt(
        data=data,
        tenant_id=tenant_id,
        created_by=getattr(user, "email", None),
    )
    return ResponseModel.ok(gt)


@router.get(
    "/",
    summary="分页查询任务真值记录",
    description="按任务或数据筛选真值记录。权限要求：`task_gt:list`",
    response_model=ResponseModel[PaginationModel[TaskGTRead]],
)
async def list_task_gts(
    current: int = Query(1, ge=1, description="第几页，从1开始"),
    size: int = Query(20, ge=1, le=200, description="每页条数"),
    task_id: Optional[PydanticObjectId] = Query(None, description="归属任务ID"),
    data_id: Optional[PydanticObjectId] = Query(None, description="来源数据ID"),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
    user=Depends(require_permissions("task_gt:list")),
):
    data = await TaskGTService.list_gts(
        tenant_id=tenant_id,
        size=size,
        current=current,
        task_id=task_id,
        data_id=data_id,
    )
    return ResponseModel.ok(data)


@router.get(
    "/task/{task_id}/current",
    summary="获取任务当前生效真值",
    description="返回Task.gt_id指向的真值记录；未建立时data为null。权限要求：`task_gt:read`",
    response_model=ResponseModel[Optional[TaskGTRead]],
)
async def get_current_task_gt(
    task_id: PydanticObjectId = Path(..., description="任务ID"),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
    user=Depends(require_permissions("task_gt:read")),
):
    gt = await TaskGTService.get_current_gt(task_id, tenant_id)
    return ResponseModel.ok(gt)


@router.post(
    "/task/{task_id}/current",
    summary="设置任务当前生效真值",
    description=(
        "将指定真值记录设置为任务当前生效真值。"
        "该操作只更新Task.gt_id，不修改task_gt记录。"
        "权限要求：`task_gt:set`"
    ),
    response_model=ResponseModel[TaskGTRead],
)
async def set_current_task_gt(
    task_id: PydanticObjectId = Path(..., description="任务ID"),
    data: TaskGTSetCurrent = Body(..., description="当前GT设置参数"),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
    user=Depends(require_permissions("task_gt:set")),
):
    gt = await TaskGTService.set_current_gt(
        task_id=task_id,
        gt_id=data.gt_id,
        tenant_id=tenant_id,
        pipeline_priority=data.pipeline_priority,
        rerun_pipeline=data.rerun_pipeline,
    )
    return ResponseModel.ok(gt)


@router.post(
    "/task/{task_id}/rerun_pipeline",
    summary="触发任务Pipeline重跑",
    description=(
        "任务已设置GT后，手动清空当前任务下PASS数据的旧批跑结果并重新入队。"
        "可选同步更新任务Pipeline批跑优先级。权限要求：`task_gt:set`"
    ),
    response_model=ResponseModel[TaskGTRerunPipelineResponse],
)
async def rerun_task_pipeline(
    task_id: PydanticObjectId = Path(..., description="任务ID"),
    data: TaskGTRerunPipelineRequest = Body(
        ...,
        description="Pipeline重跑参数",
    ),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
    user=Depends(require_permissions("task_gt:set")),
):
    result = await TaskGTService.rerun_task_pipeline(
        task_id=task_id,
        tenant_id=tenant_id,
        pipeline_priority=data.pipeline_priority,
    )
    return ResponseModel.ok(result)


@router.get(
    "/{gt_id}",
    summary="获取任务真值记录详情",
    description="获取单条不可变真值快照详情。权限要求：`task_gt:read`",
    response_model=ResponseModel[TaskGTRead],
)
async def get_task_gt(
    gt_id: PydanticObjectId = Path(..., description="真值记录ID"),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
    user=Depends(require_permissions("task_gt:read")),
):
    gt = await TaskGTService.get_gt(gt_id, tenant_id)
    return ResponseModel.ok(gt)
