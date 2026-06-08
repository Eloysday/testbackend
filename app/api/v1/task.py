from fastapi import (
    APIRouter,
    Depends,
    Query,
    Path,
    Body,
    HTTPException,
    Request,
    UploadFile,
    File,
)
from typing import Optional
from datetime import date
from app.schemas.task_schema import (
    AssignTeamLeaderRequest,
    TaskCreate,
    TaskVideoDirectUploadConfirmRequest,
    TaskVideoDirectUploadPrepareRead,
    TaskVideoDirectUploadPrepareRequest,
    TaskRead,
    TaskUpdate,
    TaskCloseRequest,
    TaskUnlistedPageItem,
    TaskUnlistedPageRequest,
)
import asyncio
from app.schemas.response import ResponseModel, PaginationModel
from app.services.task_service import TaskService
from app.core.permissions import require_permissions
from beanie import PydanticObjectId
from app.core.translate import translate_text
from fastapi.responses import StreamingResponse
import pandas as pd
import io
from app.core.dal import get_scope_filter, get_tenant_id, get_tenant_id_or_None
from app.services.tag_service import TagService
from app.models.task import Task, normalize_task_usage_type
from app.schemas.filter_schema import FilterOption
from app.services.data_scope_service import DataScopeService
from app.services.filter_option_service import FilterOptionService

router = APIRouter(prefix="/task", tags=["任务管理"])

MAX_FILE_SIZE = 1024 * 1024 * 1024  # 字节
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
    "/{task_id}/prepare_direct_video_upload",
    summary="准备任务大视频直传",
    description=(
        "为指定任务生成大视频直传 TOS 所需的对象 key 和预签名上传地址。"
        "权限要求：`task:update`。该接口只负责准备直传，不修改现有视频字段。"
    ),
    response_model=ResponseModel[TaskVideoDirectUploadPrepareRead],
    dependencies=[Depends(require_permissions("task:update"))],
)
async def prepare_direct_video_upload(
    task_id: PydanticObjectId,
    data: TaskVideoDirectUploadPrepareRequest = Body(...),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
):
    try:
        result = await TaskService.prepare_direct_video_upload(
            task_id=task_id,
            tenant_id=tenant_id,
            filename=data.filename,
            content_type=data.content_type,
            size_bytes=data.size_bytes,
        )
        return ResponseModel.ok(result)
    except HTTPException:
        raise
    except Exception:
        raise


@router.post(
    "/{task_id}/confirm_direct_video_upload",
    summary="确认任务大视频直传完成",
    description=(
        "前端直传 TOS 成功后调用，回写任务视频路径。权限要求：`task:update`。"
    ),
    response_model=ResponseModel[TaskRead],
    dependencies=[Depends(require_permissions("task:update"))],
)
async def confirm_direct_video_upload(
    task_id: PydanticObjectId,
    data: TaskVideoDirectUploadConfirmRequest = Body(
        default=TaskVideoDirectUploadConfirmRequest()
    ),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
):
    try:
        result = await TaskService.confirm_direct_video_upload(
            task_id=task_id,
            tenant_id=tenant_id,
            object_key=data.object_key,
        )
        return ResponseModel.ok(result)
    except HTTPException:
        raise
    except Exception:
        raise


@router.post(
    "/translate",
    summary="中译英",
    description="权限要求：`task:add`",
    response_model=ResponseModel[str],
    dependencies=[Depends(require_permissions("task:add"))],
)
async def translate(query: str = Body(..., embed=True)):
    r = await asyncio.to_thread(translate_text, query)
    return ResponseModel.ok(r)


@router.put(
    "/dispatch/{task_id}",
    summary="下发任务",
    description="生产主管下发任务.权限要求：`task:update`",
    response_model=ResponseModel[TaskRead],
)
async def dispatch_task(
    task_id: PydanticObjectId = Path(
        ...,
        description="任务id",
        example="64b2f9a8d65f9a0012345678",
    ),
    user=Depends(require_permissions("task:update")),
):
    try:
        task = await TaskService.dispatch_task(
            task_id=task_id,
            current_user_id=user.id,
        )
        return ResponseModel.ok(task)
    except HTTPException:
        raise
    except Exception:
        raise


@router.put(
    "/assign_team_leader/{task_id}",
    summary="指派督导员",
    description="为任务指派督导员。权限要求：`task:update`",
    response_model=ResponseModel[TaskRead],
)
async def assign_team_leader(
    task_id: PydanticObjectId = Path(
        ...,
        description="任务id",
        example="64b2f9a8d65f9a0012345678",
    ),
    data: AssignTeamLeaderRequest = Body(...),
    user=Depends(require_permissions("task:update")),
):
    try:
        task = await TaskService.assign_team_leader(
            task_id=task_id,
            assigned_supervisor_emails=data.assigned_supervisor_emails,
        )
        return ResponseModel.ok(task)
    except HTTPException:
        raise
    except Exception:
        raise


@router.get(
    "/check_out_task_id",
    summary="检查taskid是否全局可用",
    description="权限要求：`task:add`；任务ID全局唯一",
    response_model=ResponseModel[bool],
    dependencies=[Depends(require_permissions("task:add"))],
)
async def check_out_task_id(
    out_task_id: str = Query(..., description="任务id", example="20260202W001"),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
):
    exist = await TaskService.out_task_id_is_exist(out_task_id, tenant_id)
    if exist:
        return ResponseModel.ok(False)
    return ResponseModel.ok(True)


@router.post(
    "/",
    summary="新增任务",
    description="新增任务。权限要求：`task:add`",
    response_model=ResponseModel[TaskRead],
)
async def create_task(
    data: TaskCreate,
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
    user=Depends(require_permissions("task:add")),
):
    if tenant_id:
        data.tenant_id = tenant_id
    if not data.tenant_id:
        raise HTTPException(status_code=400, detail="未指定 tenant_id")
    task = await TaskService.create_task(
        data,
        created_by=getattr(user, "email", None),
    )
    return ResponseModel.ok(task)


@router.get(
    "/",
    summary="分页查询任务列表",
    description="支持关键字筛选，返回分页结构。权限要求：`task:list`",
    response_model=ResponseModel[PaginationModel[TaskRead]],
)
async def list_tasks(
    current: int = Query(1, ge=1, description="第几页，从 1 开始", example=1),
    size: int = Query(20, ge=1, le=200, description="每页条数", example=20),
    kw: str = Query("", description="关键字, 模糊匹配名字和描述", example="小鹿"),
    project_id: PydanticObjectId = Query(
        None,
        description="项目id",
        example="64b2f9a8d65f9a0012345678",
    ),
    out_task_id: str = Query(None, description="任务id", example="20260202"),
    priority: int = Query(None, description="优先级", example=0),
    priorities: Optional[list[int]] = Query(None, description="优先级(支持多值)"),
    complete: bool = Query(None, description="是否已完成", example=True),
    due_in_days: Optional[int] = Query(
        None, ge=0, description="距离到期天数，小于该值则命中", example=3
    ),
    task_type: str = Query(
        None, description="任务类型(PRO/GO/TOUCH/MOS/Ego)", example="PRO"
    ),
    task_usage_type: str = Query(None, description="任务用途类型", example="PROD"),
    device_types: Optional[list[str]] = Query(None, description="夹爪类型(支持多值)"),
    arm_count: Optional[int] = Query(
        None, description="手臂数量，1=单臂，2=双臂", example=2
    ),
    display_statuses: Optional[list[str]] = Query(
        None,
        description=(
            "任务状态筛选(支持多值): "
            "not_dispatched/unscheduled/scheduling/pending/in_progress/"
            "complete/uncomplete/closed; "
            "含义分别为 未下发/未排期/排期中/待执行/进行中/已完成/未完成/已关闭"
        ),
    ),
    gt_status: Optional[str] = Query(
        None, description="GT状态: no_gt/has_gt/gt_updated"
    ),
    pipeline_status: Optional[str] = Query(
        None,
        description="批跑状态: not_started/queued/running/failed/completed",
    ),
    data_count_min: Optional[int] = Query(None, description="目标量最小值"),
    data_count_max: Optional[int] = Query(None, description="目标量最大值"),
    current_data_count_min: Optional[int] = Query(None, description="已采集最小值"),
    current_data_count_max: Optional[int] = Query(None, description="已采集最大值"),
    current_pass_data_count_min: Optional[int] = Query(
        None, description="即时通过量最小值"
    ),
    current_pass_data_count_max: Optional[int] = Query(
        None, description="即时通过量最大值"
    ),
    current_evaluate_pass_data_count_min: Optional[int] = Query(
        None, description="最终通过量最小值"
    ),
    current_evaluate_pass_data_count_max: Optional[int] = Query(
        None, description="最终通过量最大值"
    ),
    current_pass_rate_min: Optional[float] = Query(
        None, ge=0, le=100, description="即时通过率最小值(0-100)"
    ),
    current_pass_rate_max: Optional[float] = Query(
        None, ge=0, le=100, description="即时通过率最大值(0-100)"
    ),
    current_offline_pass_rate_min: Optional[float] = Query(
        None, ge=0, le=100, description="离线通过率最小值(0-100)"
    ),
    current_offline_pass_rate_max: Optional[float] = Query(
        None, ge=0, le=100, description="离线通过率最大值(0-100)"
    ),
    current_evaluate_pass_rate_min: Optional[float] = Query(
        None, ge=0, le=100, description="最终通过率最小值(0-100)"
    ),
    current_evaluate_pass_rate_max: Optional[float] = Query(
        None, ge=0, le=100, description="最终通过率最大值(0-100)"
    ),
    assigned_supervisor_email: Optional[str] = Query(
        None, description="督导员邮箱，用于督导员查看分配给自己的任务"
    ),
    assigned_supervisor_emails: Optional[list[str]] = Query(
        None, description="督导员邮箱列表(支持多值)"
    ),
    dispatch_status: Optional[str] = Query(
        None, description="下发状态(not_dispatched/dispatched)"
    ),
    deadline_start: Optional[date] = Query(None, description="截止日期起始"),
    deadline_end: Optional[date] = Query(None, description="截止日期结束"),
    tag_ids: Optional[list[PydanticObjectId]] = Query(
        None, description="标签ID(支持多值)"
    ),
    include_child_tags: bool = Query(True, description="包含子标签"),
    include_tag_detail: bool = Query(False, description="返回标签名称与路径"),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
    user=Depends(require_permissions("task:list")),
    scope_filter=Depends(get_scope_filter("task")),
):
    try:
        if tag_ids and include_child_tags:
            tag_ids = await TagService.expand_tag_ids(tenant_id, tag_ids)
        data = await TaskService.list_tasks(
            tenant_id=tenant_id,
            size=size,
            current=current,
            kw=kw,
            project_id=project_id,
            priority=priority,
            complete=complete,
            due_in_days=due_in_days,
            out_task_id=out_task_id,
            task_type=task_type,
            task_usage_type=task_usage_type,
            device_types=device_types,
            arm_count=arm_count,
            task_statuses=display_statuses,
            gt_status=gt_status,
            pipeline_status=pipeline_status,
            priorities=priorities,
            data_count_min=data_count_min,
            data_count_max=data_count_max,
            current_data_count_min=current_data_count_min,
            current_data_count_max=current_data_count_max,
            current_pass_data_count_min=current_pass_data_count_min,
            current_pass_data_count_max=current_pass_data_count_max,
            current_evaluate_pass_data_count_min=current_evaluate_pass_data_count_min,
            current_evaluate_pass_data_count_max=current_evaluate_pass_data_count_max,
            current_pass_rate_min=current_pass_rate_min,
            current_pass_rate_max=current_pass_rate_max,
            current_offline_pass_rate_min=current_offline_pass_rate_min,
            current_offline_pass_rate_max=current_offline_pass_rate_max,
            current_evaluate_pass_rate_min=current_evaluate_pass_rate_min,
            current_evaluate_pass_rate_max=current_evaluate_pass_rate_max,
            tag_ids=tag_ids,
            include_tag_detail=include_tag_detail,
            assigned_supervisor_email=assigned_supervisor_email,
            assigned_supervisor_emails=assigned_supervisor_emails,
            dispatch_status=dispatch_status,
            deadline_start=deadline_start,
            deadline_end=deadline_end,
            scope_filter=scope_filter,
        )
        return ResponseModel.ok(data)
    except HTTPException:
        raise
    except Exception:
        raise


@router.post(
    "/unlisted",
    summary="分页查询未上架任务列表",
    description=(
        "轻量查询未上架任务列表，out_task_ids 用于排除已上架任务。权限要求：`task:list`"
    ),
    response_model=ResponseModel[PaginationModel[TaskUnlistedPageItem]],
)
async def list_unlisted_tasks(
    request: TaskUnlistedPageRequest = Body(default=TaskUnlistedPageRequest()),
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
    user=Depends(require_permissions("task:list")),
):
    try:
        request.tenant_id = tenant_id or request.tenant_id
        data = await TaskService.list_unlisted_tasks(
            tenant_id=request.tenant_id,
            size=request.size,
            current=request.current,
            kw=request.kw,
            out_task_id=request.out_task_id,
            device_types=request.device_types,
            arm_count=request.arm_count,
            out_task_ids=request.out_task_ids,
            current_evaluate_pass_data_count_min=(
                request.current_evaluate_pass_data_count_min
            ),
        )
        return ResponseModel.ok(data)
    except HTTPException:
        raise
    except Exception:
        raise


@router.get(
    "/filter",
    summary="快速筛选任务",
    description="支持关键字筛选，不分页，最多返回20条。权限要求：`task:filter`",
    response_model=ResponseModel[list[FilterOption]],
)
async def filter_task(
    limit: int = Query(20, ge=1, le=20, description="返回条数上限"),
    kw: Optional[str] = Query("", description="关键词，支持模糊匹配名称等"),
    task_type: str = Query(
        None, description="任务类型(PRO/GO/TOUCH/MOS/Ego)", example="PRO"
    ),
    task_usage_type: str = Query(None, description="任务用途类型", example="PROD"),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
    user=Depends(require_permissions("task:filter")),
    scope_filter=Depends(get_scope_filter("task")),
):
    try:
        filter_dict = {
            "tenant_id": tenant_id,
            "status": {"$ne": "DELETE"},
        }
        if task_type:
            filter_dict["task_type"] = task_type
        if task_usage_type:
            filter_dict["task_usage_type"] = normalize_task_usage_type(task_usage_type)
        filter_dict.update(
            FilterOptionService.keyword_filter(
                kw, ["out_task_id", "group_id", "name", "en_name"]
            )
        )
        filter_dict = DataScopeService.and_filters(filter_dict, scope_filter)
        docs = (
            await Task.find(filter_dict)
            .sort([("created_at", -1)])
            .limit(limit)
            .to_list()
        )
        items = [
            FilterOptionService.option(
                task,
                label=(
                    f"{task.out_task_id} {task.name}" if task.out_task_id else task.name
                ),
                name=task.name,
                code=task.out_task_id,
                extra={
                    "out_task_id": task.out_task_id,
                    "group_id": task.group_id,
                    "en_name": task.en_name,
                    "project_id": task.project_id,
                    "scene_type": task.scene_type,
                    "task_type": task.task_type,
                    "task_usage_type": task.task_usage_type,
                    "status": task.status,
                    "dispatch_status": task.dispatch_status,
                },
            )
            for task in docs
        ]
        return ResponseModel.ok(items)
    except Exception:
        raise


@router.get(
    "/{task_id}",
    summary="任务详情含分配信息",
    description="根据指定任务id返回任务所有信息。权限要求：`task:read`",
    response_model=ResponseModel[TaskRead],
    dependencies=[Depends(require_permissions("task:read"))],
)
async def get_task(
    task_id: PydanticObjectId = Path(
        ...,
        description="任务id",
        example="64b2f9a8d65f9a0012345678",
    ),
    scope_filter=Depends(get_scope_filter("task")),
):
    try:
        task = await TaskService.get_task(task_id, scope_filter=scope_filter)
        return ResponseModel.ok(task)
    except HTTPException:
        raise
    except Exception:
        raise


@router.put(
    "/{task_id}",
    summary="修改任务信息",
    description="修改指定任务信息。权限要求：`task:update`",
    response_model=ResponseModel[TaskRead],
    dependencies=[Depends(require_permissions("task:update"))],
)
async def update_task(
    task_id: PydanticObjectId = Path(
        ...,
        description="任务id",
        example="64b2f9a8d65f9a0012345678",
    ),
    data: TaskUpdate = Body(
        ...,
        description="要修改的任务信息",
    ),
):
    try:
        task = await TaskService.update_task(task_id, data)
        return ResponseModel.ok(task)
    except HTTPException:
        raise
    except Exception:
        raise


@router.delete(
    "/{task_id}",
    summary="删除任务",
    description="删除指定任务。权限要求：`task:delete`",
    response_model=ResponseModel[str],
)
async def delete_task(
    task_id: PydanticObjectId = Path(
        ...,
        description="任务id",
        example="64b2f9a8d65f9a0012345678",
    ),
    user=Depends(require_permissions("task:delete")),
):
    try:
        r = await TaskService.delete_task(task_id)
        if r:
            return ResponseModel.ok()
        raise HTTPException(status_code=404, detail="task not found")
    except Exception:
        raise


@router.put(
    "/close/{task_id}",
    summary="关闭任务",
    description="关闭指定任务。权限要求：`task:status`",
    response_model=ResponseModel[str],
)
async def close_task(
    request: Request,
    task_id: PydanticObjectId = Path(
        ...,
        description="任务id",
        example="64b2f9a8d65f9a0012345678",
    ),
    data: TaskCloseRequest = Body(default_factory=TaskCloseRequest),
    user=Depends(require_permissions("task:status")),
):
    try:
        closed_subtask_count = await TaskService.close_task(task_id, data.close_reason)
        if closed_subtask_count is not None:
            audit_request_body = getattr(request.state, "audit_request_body", None)
            audit_payload = data.model_dump(exclude_none=True)
            if isinstance(audit_request_body, dict):
                audit_payload = {**audit_request_body, **audit_payload}
            audit_payload["auto_closed_subtask_count"] = closed_subtask_count
            request.state.audit_request_body = audit_payload
            return ResponseModel.ok()
        raise HTTPException(status_code=404, detail="task not found")
    except Exception:
        raise


@router.put(
    "/reopen/{task_id}",
    summary="重新打开任务",
    description="重新打开指定任务。权限要求：`task:status`",
    response_model=ResponseModel[str],
)
async def reopen_task(
    task_id: PydanticObjectId = Path(
        ...,
        description="任务id",
        example="64b2f9a8d65f9a0012345678",
    ),
    user=Depends(require_permissions("task:status")),
):
    try:
        r = await TaskService.reopen_task(task_id)
        if r:
            return ResponseModel.ok()
        raise HTTPException(status_code=404, detail="task not found")
    except Exception:
        raise


@router.post(
    "/import_tasks",
    summary="导入任务",
    description="导入excel的任务，返回失败的excel",
    response_model=None,
    dependencies=[Depends(require_permissions("task:add"))],
)
async def import_tasks(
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
        failed_rows = await TaskService.import_tasks_from_excel(tenant_id, file_content)
        if failed_rows:
            df = pd.DataFrame(failed_rows)
            output = io.BytesIO()
            with pd.ExcelWriter(output, engine="openpyxl") as writer:
                df.to_excel(writer, index=False, sheet_name="subtask Export")
            processed_data = output.getvalue()
            filename = "task_import_faild.xlsx"

            return StreamingResponse(
                io.BytesIO(processed_data),
                media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                headers={
                    "Content-Disposition": f'attachment; filename="{filename}"',
                    "Access-Control-Expose-Headers": "Content-Disposition",
                },
            )
        else:
            return ResponseModel.ok("所有任务均导入成功！")
    except Exception:
        raise
