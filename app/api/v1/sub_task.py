from fastapi import (
    APIRouter,
    Depends,
    Path,
    Body,
    Query,
    HTTPException,
    File,
    UploadFile,
)
from app.schemas.sub_task_schema import (
    SubTaskUpdate,
    SubTaskCreate,
    SubTaskRead,
    TaskWithDetails,
    CopyDateRangeRequest,
    SubTaskTinyOut,
    SubTaskCloseRequest,
)
from app.schemas.task_schema import (
    SubTaskWithDetails,
)
from typing import Optional, List
from app.schemas.response import ResponseModel, PaginationModel
from app.services.sub_task_service import SubTaskService
from app.core.permissions import require_permissions
from beanie import PydanticObjectId
from datetime import date
from fastapi.responses import StreamingResponse
import pandas as pd
import io
from app.api.v1.auth import current_active_user
from app.core.dal import get_tenant_id, get_tenant_id_or_None, get_user_filter
from app.core.logging_config import logger
from app.core.file_util import save_image_file_to_storage
import traceback
from app.services.tag_service import TagService

router = APIRouter(prefix="/subtask", tags=["任务排期"])

MAX_FILE_SIZE = 2 * 1024 * 1024  # 字节
EXCEL_XLS_SIGNATURE = bytes.fromhex("D0CF11E0A1B11AE1")
EXCEL_XLSX_SIGNATURE = b"PK\x03\x04"


def _is_excel_file(filename: str, content: bytes) -> bool:
    lower_name = (filename or "").lower()
    if not lower_name.endswith((".xlsx", ".xls")):
        return False
    return content.startswith(EXCEL_XLSX_SIGNATURE) or content.startswith(
        EXCEL_XLS_SIGNATURE
    )


@router.post(
    "/{sub_task_id}/upload_image",
    summary="上传排期图像帧",
    description="为指定排期上传图片。",
    response_model=ResponseModel[SubTaskRead],
)
async def upload_video_to_task(
    sub_task_id: PydanticObjectId, file: UploadFile = File(...)
):
    try:
        logger.info(
            f"upload_image: {file.filename}, Size: {file.size} bytes, Type: {file.content_type}"
        )
        if file.size and file.size > MAX_FILE_SIZE:
            raise HTTPException(
                status_code=413,
                detail=f"File size exceeds maximum allowed size of 100MB ({MAX_FILE_SIZE} bytes). Actual size: {file.size} bytes.",
            )
        if not file.content_type.startswith("image/"):
            raise HTTPException(status_code=400, detail="Uploaded file is not a image")
        generated_file_id = await save_image_file_to_storage(file)
        logger.info(f"Image saved: {generated_file_id}")
        updated_sub_task = await SubTaskService.associate_image_with_sub_task(
            sub_task_id, generated_file_id
        )
        return ResponseModel.ok(updated_sub_task)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.post(
    "/",
    summary="新增排期",
    description="新增排期。权限要求：`subtask:add`",
    response_model=ResponseModel[SubTaskRead],
)
async def create_subtask(
    data: SubTaskCreate,
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
    user=Depends(require_permissions("subtask:add")),
):
    try:
        if tenant_id:
            data.tenant_id = tenant_id
        if not data.tenant_id:
            raise HTTPException(status_code=400, detail="未指定 tenant_id")
        task = await SubTaskService.create_subtask(
            data,
            created_by=getattr(user, "email", None),
        )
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
    start_date: Optional[date] = Query(
        None,
        description="日期",
        example="2026-01-22",
    ),
    task_id: PydanticObjectId = Query(
        None,
        description="任务id",
        example="64b2f9a8d65f9a0012345678",
    ),
    project_id: PydanticObjectId = Query(
        None,
        description="项目id",
        example="64b2f9a8d65f9a0012345678",
    ),
    task_type: str = Query(None, description="任务类型", example="PRO"),
    priority: int = Query(None, description="优先级", example=0),
    complete: bool = Query(None, description="是否已完成", example=True),
    task_tag_ids: Optional[list[PydanticObjectId]] = Query(
        None, description="任务标签ID(支持多值)"
    ),
    subtask_tag_ids: Optional[list[PydanticObjectId]] = Query(
        None, description="排期标签ID(支持多值)"
    ),
    include_child_tags: bool = Query(True, description="包含子标签"),
    include_tag_detail: bool = Query(False, description="返回标签名称与路径"),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
    user=Depends(require_permissions("subtask:list")),
    user_filter=Depends(get_user_filter),
):
    try:
        if task_tag_ids and include_child_tags:
            task_tag_ids = await TagService.expand_tag_ids(tenant_id, task_tag_ids)
        if subtask_tag_ids and include_child_tags:
            subtask_tag_ids = await TagService.expand_tag_ids(
                tenant_id, subtask_tag_ids
            )
        data = await SubTaskService.list_sub_tasks_detail(
            tenant_id=tenant_id,
            start_date=start_date,
            task_id=task_id,
            project_id=project_id,
            task_type=task_type,
            priority=priority,
            complete=complete,
            task_tag_ids=task_tag_ids,
            subtask_tag_ids=subtask_tag_ids,
            include_tag_detail=include_tag_detail,
            user_filter=user_filter,
        )
        return ResponseModel.ok(data)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/filter",
    summary="快速筛选排期",
    description="支持关键字筛选，返回分页结构。权限要求：`subtask:list`",
    response_model=ResponseModel[PaginationModel[SubTaskTinyOut]],
)
async def filter_subtask(
    current: int = Query(1, ge=1, description="第几页"),
    size: int = Query(20, ge=1, le=200, description="每页条数"),
    kw: Optional[str] = Query("", description="关键词，支持模糊匹配名称等"),
    task_type: str = Query(None, description="任务类型", example="PRO"),
    include_tag_detail: bool = Query(False, description="返回标签名称与路径"),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
    user=Depends(require_permissions("subtask:list")),
    user_filter=Depends(get_user_filter),
):
    try:
        data = await SubTaskService.filter_subtask(
            tenant_id=tenant_id,
            current=current,
            size=size,
            kw=kw,
            task_type=task_type,
            include_tag_detail=include_tag_detail,
            user_filter=user_filter,
        )
        return ResponseModel.ok(data)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.post(
    "/batch_copy",
    summary="批量拷贝排期",
    description="按指定日期批量复制排期。权限要求：`subtask:add`",
    response_model=ResponseModel[dict],
)
async def batch_copy_sub_tasks_by_date(
    request: CopyDateRangeRequest = Body(...),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
    user=Depends(require_permissions("subtask:add")),
):
    r = await SubTaskService.batch_copy_sub_tasks_by_date(
        tenant_id=tenant_id,
        from_date=request.from_date,
        to_date=request.to_date,
    )
    return ResponseModel.ok(r)


@router.get(
    "/export",
    summary="排期导出",
    description="根据日期。权限要求：`subtask:list`",
    response_model=None,
)
async def export_data(
    target_date: date = Query(..., description="日期", example="2026-01-11"),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
    user=Depends(require_permissions("subtask:list")),
):
    try:
        rows = await SubTaskService.export_subtask(
            tenant_id=tenant_id,
            target_date=target_date,
        )
        df = pd.DataFrame(rows)
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine="openpyxl") as writer:
            df.to_excel(writer, index=False, sheet_name="subtask Export")
        processed_data = output.getvalue()
        filename = f"subtask_export_{target_date}.xlsx"

        return StreamingResponse(
            io.BytesIO(processed_data),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Access-Control-Expose-Headers": "Content-Disposition",
            },
        )
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/today_tasks",
    summary="今日任务",
    description="采集员查询今日任务（采集端）。权限要求：`subtask:read`",
    response_model=ResponseModel[list[TaskWithDetails]],
)
async def list_today_tasks(
    workstation: str = Query(..., description="工位sn", example="1"),
    task_type: str = Query(None, description="任务类型", example="PRO"),
    include_tag_detail: bool = Query(False, description="返回标签名称与路径"),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
    user=Depends(require_permissions("subtask:read")),
):
    try:
        data = await SubTaskService.list_today_tasks(
            tenant_id, workstation, user.email, task_type, include_tag_detail
        )
        return ResponseModel.ok(data)
    except Exception as e:
        logger.error(traceback.format_exc())
        return ResponseModel.err(str(e))


@router.get(
    "/today_tasks_by_user",
    summary="今日任务(按账户)",
    description="按账户查询今日任务。权限要求：`subtask:read`",
    response_model=ResponseModel[list[TaskWithDetails]],
)
async def list_today_tasks_by_user(
    task_type: str = Query(None, description="任务类型", example="PRO"),
    include_tag_detail: bool = Query(False, description="返回标签名称与路径"),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
    user=Depends(require_permissions("subtask:read")),
):
    try:
        data = await SubTaskService.list_today_tasks_by_user(
            tenant_id=tenant_id,
            email=user.email,
            task_type=task_type,
            include_tag_detail=include_tag_detail,
        )
        return ResponseModel.ok(data)
    except Exception as e:
        logger.error(traceback.format_exc())
        return ResponseModel.err(str(e))


@router.get(
    "/history_tasks_by_user",
    summary="历史排期(按账户)",
    description="按账户查询指定日期历史排期。权限要求：`subtask:read`",
    response_model=ResponseModel[list[TaskWithDetails]],
)
async def list_history_tasks_by_user(
    target_date: date = Query(..., description="指定日期", example="2026-01-22"),
    task_type: str = Query(None, description="任务类型", example="PRO"),
    include_tag_detail: bool = Query(False, description="返回标签名称与路径"),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
    user=Depends(require_permissions("subtask:read")),
):
    try:
        data = await SubTaskService.list_history_tasks_by_user(
            tenant_id=tenant_id,
            email=user.email,
            target_date=target_date,
            task_type=task_type,
            include_tag_detail=include_tag_detail,
        )
        return ResponseModel.ok(data)
    except Exception as e:
        logger.error(traceback.format_exc())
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
        description="排期id",
        example="64b2f9a8d65f9a0012345678",
    ),
    data: SubTaskUpdate = Body(
        ...,
        description="要修改的任务信息",
    ),
):
    try:
        task = await SubTaskService.update_subtask(subtask_id, data)
        return ResponseModel.ok(task)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.put(
    "/accept/{subtask_id}",
    summary="接排期",
    description="采集员接受指定排期",
    response_model=ResponseModel[SubTaskRead],
)
async def accept_sub_task(
    subtask_id: PydanticObjectId = Path(
        ...,
        description="排期id",
        example="64b2f9a8d65f9a0012345678",
    ),
    workstation: Optional[str] = Query(None, description="工位号"),
    user=Depends(current_active_user),
):
    try:
        update_payload = {"user": user.email}
        if workstation:
            update_payload["workstation"] = workstation
        task = await SubTaskService.update_subtask(
            subtask_id, SubTaskUpdate(**update_payload)
        )
        logger.info(f"{user.email} 接收排期 {subtask_id}")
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
        r = await SubTaskService.delete_subtask(subtask_id)
        if r:
            return ResponseModel.ok()
        return ResponseModel.err("subtask not found")
    except Exception as e:
        return ResponseModel.err(str(e))


@router.put(
    "/close/{subtask_id}",
    summary="关闭排期",
    description="关闭指定排期。权限要求：`subtask:update`",
    response_model=ResponseModel[str],
)
async def close_subtask(
    subtask_id: PydanticObjectId = Path(
        ...,
        description="排期id",
        example="64b2f9a8d65f9a0012345678",
    ),
    data: SubTaskCloseRequest = Body(default_factory=SubTaskCloseRequest),
    user=Depends(require_permissions("subtask:update")),
):
    try:
        r = await SubTaskService.close_subtask(subtask_id, data.close_reason)
        if r:
            return ResponseModel.ok()
        return ResponseModel.err("subtask not found")
    except Exception as e:
        return ResponseModel.err(str(e))


@router.put(
    "/reopen/{subtask_id}",
    summary="重新打开排期",
    description="重新打开指定排期。权限要求：`subtask:update`",
    response_model=ResponseModel[str],
)
async def reopen_subtask(
    subtask_id: PydanticObjectId = Path(
        ...,
        description="排期id",
        example="64b2f9a8d65f9a0012345678",
    ),
    user=Depends(require_permissions("subtask:update")),
):
    try:
        r = await SubTaskService.reopen_subtask(subtask_id)
        if r:
            return ResponseModel.ok()
        return ResponseModel.err("subtask not found")
    except Exception as e:
        return ResponseModel.err(str(e))


@router.post(
    "/batch_delete",
    summary="批量删除排期",
    description="根据ID列表批量删除排期。权限要求：`subtask:delete`",
    response_model=ResponseModel[dict],
)
async def batch_delete_tasks(
    ids: List[PydanticObjectId] = Body(..., embed=True),
    user=Depends(require_permissions("subtask:delete")),
):
    try:
        success = await SubTaskService.batch_delete_subtasks(ids)
        if success:
            return ResponseModel.ok()
        else:
            return ResponseModel.err(
                f"No subtasks were found or updated for the provided IDs: {ids}"
            )
    except Exception as e:
        return ResponseModel.err(str(e))


@router.post(
    "/import_sub_tasks",
    summary="导入排期",
    description="导入excel的排期，返回失败的excel",
    response_model=None,
    dependencies=[Depends(require_permissions("subtask:add"))],
)
async def import_sub_tasks(
    file: UploadFile = File(...),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
):
    try:
        file_content = await file.read()
        if not _is_excel_file(file.filename, file_content):
            raise HTTPException(
                status_code=400,
                detail="文件必须是合法的 Excel 格式 (.xlsx 或 .xls)",
            )
        failed_rows = await SubTaskService.import_subtasks_from_excel(
            tenant_id, file_content
        )
        if failed_rows:
            df = pd.DataFrame(failed_rows)
            output = io.BytesIO()
            with pd.ExcelWriter(output, engine="openpyxl") as writer:
                df.to_excel(writer, index=False, sheet_name="subtask Export")
            processed_data = output.getvalue()
            filename = "subtask_import_faild.xlsx"

            return StreamingResponse(
                io.BytesIO(processed_data),
                media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                headers={
                    "Content-Disposition": f'attachment; filename="{filename}"',
                    "Access-Control-Expose-Headers": "Content-Disposition",
                },
            )
        else:
            return ResponseModel.ok("所有排期均导入成功！")
    except Exception as e:
        logger.error(e)
        return ResponseModel.err(str(e))
