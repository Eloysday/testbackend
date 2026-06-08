from fastapi import (
    APIRouter,
    Depends,
    Path,
    Body,
    Query,
    HTTPException,
    Request,
    UploadFile,
    File,
)
from app.schemas.sub_task_schema import (
    SubTaskUpdate,
    SubTaskCreate,
    SubTaskRead,
    TaskWithDetails,
    CopyDateRangeRequest,
    SubTaskCloseRequest,
)
from app.schemas.task_schema import (
    SubTaskWithDetails,
)
from typing import Optional, List
from app.schemas.response import ResponseModel
from app.services.sub_task_service import SubTaskService
from app.core.permissions import require_permissions
from beanie import PydanticObjectId
from datetime import date
from fastapi.responses import StreamingResponse
import pandas as pd
import io
from app.api.v1.auth import current_active_user
from app.core.dal import get_scope_filter, get_tenant_id, get_tenant_id_or_None
from app.core.logging_config import logger
from app.services.tag_service import TagService
from app.models.sub_task import SubTask
from app.models.task import Task
from app.schemas.filter_schema import FilterOption
from app.services.data_scope_service import DataScopeService
from app.services.filter_option_service import FilterOptionService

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


def _apply_subtask_audit_target(
    request: Request, subtask: Optional[SubTaskRead]
) -> None:
    if not subtask:
        return

    target = {
        "computer_sn": subtask.computer_sn,
        "workstation": subtask.workstation,
        "start_date": subtask.start_date.isoformat() if subtask.start_date else None,
    }
    target = {key: value for key, value in target.items() if value not in (None, "")}
    if not target:
        return

    audit_request_body = getattr(request.state, "audit_request_body", None)
    audit_payload = (
        dict(audit_request_body) if isinstance(audit_request_body, dict) else {}
    )
    audit_payload["_audit_target"] = {
        **(
            audit_payload.get("_audit_target", {})
            if isinstance(audit_payload.get("_audit_target"), dict)
            else {}
        ),
        **target,
    }
    request.state.audit_request_body = audit_payload or audit_request_body


@router.post(
    "/",
    summary="新增排期",
    description="新增排期。权限要求：`subtask:add`",
    response_model=ResponseModel[SubTaskRead],
)
async def create_subtask(
    request: Request,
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
        _apply_subtask_audit_target(request, task)
        return ResponseModel.ok(task)
    except HTTPException:
        raise
    except Exception:
        raise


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
    task_type: str = Query(
        None, description="任务类型(PRO/GO/TOUCH/MOS/Ego)", example="PRO"
    ),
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
    scope_filter=Depends(get_scope_filter("subtask")),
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
            scope_filter=scope_filter,
        )
        return ResponseModel.ok(data)
    except Exception:
        raise


@router.get(
    "/filter",
    summary="快速筛选排期",
    description="支持关键字筛选，不分页，最多返回20条。权限要求：`subtask:filter`",
    response_model=ResponseModel[list[FilterOption]],
)
async def filter_subtask(
    limit: int = Query(20, ge=1, le=20, description="返回条数上限"),
    kw: Optional[str] = Query("", description="关键词，支持模糊匹配名称等"),
    task_type: str = Query(
        None, description="任务类型(PRO/GO/TOUCH/MOS/Ego)", example="PRO"
    ),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
    user=Depends(require_permissions("subtask:filter")),
    scope_filter=Depends(get_scope_filter("subtask")),
):
    try:
        filter_dict = {
            "tenant_id": tenant_id,
            "status": {"$ne": "DELETE"},
        }
        filter_dict = DataScopeService.and_filters(filter_dict, scope_filter)
        if task_type:
            task_docs = (
                await Task.find(
                    {
                        "tenant_id": tenant_id,
                        "status": {"$ne": "DELETE"},
                        "task_type": task_type,
                    }
                )
                .limit(200)
                .to_list()
            )
            task_ids = [task.id for task in task_docs]
            if not task_ids:
                return ResponseModel.ok([])
            filter_dict["task_id"] = {"$in": task_ids}
        filter_dict.update(
            FilterOptionService.keyword_filter(
                kw, ["user", "workstation", "computer_sn"]
            )
        )
        docs = (
            await SubTask.find(filter_dict)
            .sort([("start_date", -1), ("created_at", -1)])
            .limit(limit)
            .to_list()
        )
        items = [
            FilterOptionService.option(
                subtask,
                label=" / ".join(
                    [
                        item
                        for item in [
                            subtask.workstation,
                            subtask.start_date.isoformat()
                            if subtask.start_date
                            else None,
                            subtask.user,
                        ]
                        if item
                    ]
                ),
                name=subtask.user,
                code=subtask.workstation,
                extra={
                    "task_id": subtask.task_id,
                    "user": subtask.user,
                    "workstation": subtask.workstation,
                    "computer_sn": subtask.computer_sn,
                    "start_date": subtask.start_date,
                    "status": subtask.status,
                },
            )
            for subtask in docs
        ]
        return ResponseModel.ok(items)
    except Exception:
        raise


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
        created_by=getattr(user, "email", None),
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
    scope_filter=Depends(get_scope_filter("subtask")),
):
    try:
        rows = await SubTaskService.export_subtask(
            tenant_id=tenant_id,
            target_date=target_date,
            scope_filter=scope_filter,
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
    except Exception:
        raise


@router.get(
    "/today_tasks",
    summary="今日任务",
    description="采集员查询今日任务（采集端）。权限要求：`subtask:read`",
    response_model=ResponseModel[list[TaskWithDetails]],
)
async def list_today_tasks(
    workstation: str = Query(..., description="工位sn", example="1"),
    task_type: str = Query(
        None, description="任务类型(PRO/GO/TOUCH/MOS/Ego)", example="PRO"
    ),
    include_tag_detail: bool = Query(False, description="返回标签名称与路径"),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
    user=Depends(require_permissions("subtask:read")),
):
    try:
        data = await SubTaskService.list_today_tasks(
            tenant_id, workstation, user.email, task_type, include_tag_detail
        )
        return ResponseModel.ok(data)
    except Exception:
        raise


@router.get(
    "/today_tasks_by_user",
    summary="今日任务(按账户)",
    description="按账户查询今日任务。权限要求：`subtask:read`",
    response_model=ResponseModel[list[TaskWithDetails]],
)
async def list_today_tasks_by_user(
    task_type: str = Query(
        None, description="任务类型(PRO/GO/TOUCH/MOS/Ego)", example="PRO"
    ),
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
    except Exception:
        raise


@router.get(
    "/history_tasks_by_user",
    summary="历史排期(按账户)",
    description="按账户查询指定日期或日期区间历史排期。权限要求：`subtask:read`",
    response_model=ResponseModel[list[TaskWithDetails]],
)
async def list_history_tasks_by_user(
    target_date: Optional[date] = Query(
        None, description="指定日期（兼容旧参数）", example="2026-01-22"
    ),
    start_date: Optional[date] = Query(
        None, description="开始日期（北京时间）", example="2026-01-22"
    ),
    end_date: Optional[date] = Query(
        None, description="结束日期（北京时间，包含当天）", example="2026-01-24"
    ),
    task_type: str = Query(
        None, description="任务类型(PRO/GO/TOUCH/MOS/Ego)", example="PRO"
    ),
    include_tag_detail: bool = Query(False, description="返回标签名称与路径"),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
    user=Depends(require_permissions("subtask:read")),
):
    try:
        if start_date is not None or end_date is not None:
            range_start_date = start_date or end_date
            range_end_date = end_date or start_date
        elif target_date is not None:
            range_start_date = target_date
            range_end_date = target_date
        else:
            raise HTTPException(status_code=400, detail="未指定查询日期")

        if range_start_date > range_end_date:
            raise HTTPException(status_code=400, detail="开始日期不能晚于结束日期")

        data = await SubTaskService.list_history_tasks_by_user(
            tenant_id=tenant_id,
            email=user.email,
            start_date=range_start_date,
            end_date=range_end_date,
            task_type=task_type,
            include_tag_detail=include_tag_detail,
        )
        return ResponseModel.ok(data)
    except Exception:
        raise


@router.put(
    "/{subtask_id}",
    summary="修改分配任务信息",
    description="修改指定分配任务信息。权限要求：`subtask:update`",
    response_model=ResponseModel[SubTaskRead],
    dependencies=[Depends(require_permissions("subtask:update"))],
)
async def update_task(
    request: Request,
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
        _apply_subtask_audit_target(request, task)
        return ResponseModel.ok(task)
    except HTTPException:
        raise
    except Exception:
        raise


@router.put(
    "/accept/{subtask_id}",
    summary="接排期",
    description="采集员接受指定排期",
    response_model=ResponseModel[SubTaskRead],
)
async def accept_sub_task(
    request: Request,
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
        _apply_subtask_audit_target(request, task)
        logger.info(f"{user.email} 接收排期 {subtask_id}")
        return ResponseModel.ok(task)
    except HTTPException:
        raise
    except Exception:
        raise


@router.delete(
    "/{subtask_id}",
    summary="删除分配的任务",
    description="删除指定任务。权限要求：`subtask:delete`",
    response_model=ResponseModel[str],
)
async def delete_task(
    request: Request,
    subtask_id: PydanticObjectId = Path(
        ...,
        description="子任务id",
        example="64b2f9a8d65f9a0012345678",
    ),
    user=Depends(require_permissions("subtask:delete")),
):
    try:
        subtask = await SubTaskService._to_subtask_read(await SubTask.get(subtask_id))
        r = await SubTaskService.delete_subtask(subtask_id)
        if r:
            _apply_subtask_audit_target(request, subtask)
            return ResponseModel.ok()
        raise HTTPException(status_code=404, detail="subtask not found")
    except Exception:
        raise


@router.put(
    "/close/{subtask_id}",
    summary="关闭排期",
    description="关闭指定排期。权限要求：`subtask:update`",
    response_model=ResponseModel[str],
)
async def close_subtask(
    request: Request,
    subtask_id: PydanticObjectId = Path(
        ...,
        description="排期id",
        example="64b2f9a8d65f9a0012345678",
    ),
    data: SubTaskCloseRequest = Body(default_factory=SubTaskCloseRequest),
    user=Depends(require_permissions("subtask:update")),
):
    try:
        task = await SubTaskService.close_subtask(subtask_id, data.close_reason)
        if task:
            _apply_subtask_audit_target(request, task)
            return ResponseModel.ok()
        raise HTTPException(status_code=404, detail="subtask not found")
    except Exception:
        raise


@router.put(
    "/reopen/{subtask_id}",
    summary="重新打开排期",
    description="重新打开指定排期。权限要求：`subtask:update`",
    response_model=ResponseModel[str],
)
async def reopen_subtask(
    request: Request,
    subtask_id: PydanticObjectId = Path(
        ...,
        description="排期id",
        example="64b2f9a8d65f9a0012345678",
    ),
    user=Depends(require_permissions("subtask:update")),
):
    try:
        task = await SubTaskService.reopen_subtask(subtask_id)
        if task:
            _apply_subtask_audit_target(request, task)
            return ResponseModel.ok()
        raise HTTPException(status_code=404, detail="subtask not found")
    except Exception:
        raise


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
            raise HTTPException(
                status_code=404,
                detail=f"No subtasks were found or updated for the provided IDs: {ids}",
            )
    except Exception:
        raise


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
    except Exception:
        raise
