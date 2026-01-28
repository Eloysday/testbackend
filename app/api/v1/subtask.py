from fastapi import APIRouter, Depends, HTTPException, Path, Body, Query
from app.schemas.task_schema import (
    TaskUpdate,
    SubTaskCreate,
    SubTaskRead,
    SubTaskWithDetails,
    TaskWithDetails,
)
from app.schemas.response import ResponseModel
from app.services.task_service import TaskService
from app.core.permissions import require_permissions
from beanie import PydanticObjectId
from datetime import date
from app.api.v1.auth import current_active_user

router = APIRouter(prefix="/subtask", tags=["任务分配"])


@router.post(
    "/",
    summary="新增分配任务",
    description="新增分配任务。权限要求：`subtask:add`",
    response_model=ResponseModel[SubTaskRead],
    dependencies=[Depends(require_permissions("subtask:add"))],
)
async def create_subtask(data: SubTaskCreate):
    try:
        task = await TaskService.create_subtask(data)
        return ResponseModel.ok(task)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/",
    summary="任务排期",
    description="任务排期。权限要求：`subtask:list`",
    response_model=ResponseModel[list[SubTaskWithDetails]],
)
async def list_sub_tasks(
    start_date: date = Query(
        ...,
        description="日期",
        example="2026-01-22",
    ),
    project_id: PydanticObjectId = Query(
        None,
        description="项目id",
        example="64b2f9a8d65f9a0012345678",
    ),
    user=Depends(require_permissions("subtask:list")),
):
    try:
        data = await TaskService.list_sub_tasks_detail(
            start_date=start_date, project_id=project_id
        )
        return ResponseModel.ok(data)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/today_tasks",
    summary="今日任务",
    description="今日任务。",
    response_model=ResponseModel[list[TaskWithDetails]],
)
async def list_today_tasks(
    user=Depends(current_active_user),
):
    try:
        data = await TaskService.list_today_tasks(user.email)
        return ResponseModel.ok(data)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.put(
    "/{subtask_id}",
    summary="修改分配任务信息",
    description="修改指定分配任务信息。权限要求：`subtask:update`",
    response_model=ResponseModel[SubTaskRead],
    dependencies=[Depends(require_permissions("subtask:update"))],
)
async def update_task(
    subtask_id: PydanticObjectId = Path(
        ...,
        description="子任务id",
        example="64b2f9a8d65f9a0012345678",
    ),
    data: TaskUpdate = Body(
        ...,
        description="要修改的任务信息",
    ),
):
    try:
        task = await TaskService.update_subtask(subtask_id, data)
        return ResponseModel.ok(task)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.delete(
    "/{subtask_id}",
    summary="删除分配的任务",
    description="删除指定任务。权限要求：`subtask:delete`",
    response_model=ResponseModel[str],
)
async def delete_task(
    subtask_id: PydanticObjectId = Path(
        ...,
        description="子任务id",
        example="64b2f9a8d65f9a0012345678",
    ),
    user=Depends(require_permissions("subtask:delete")),
):
    try:
        r = await TaskService.delete_subtask(subtask_id)
        if r:
            return ResponseModel.ok()
        return ResponseModel.err("subtask not found")
    except Exception as e:
        return ResponseModel.err(str(e))
