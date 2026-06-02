from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Path,
    Body,
    BackgroundTasks,
)
from app.schemas.data_schema import (
    DataCreate,
    DataDirectCreate,
    DataRead,
    DataUpdate,
    DataUploadResultUpdate,
    DataEvaluateUpdate,
    EvaluateDispatchPullRequest,
    EvaluateDispatchPullResponse,
    PipelineDispatchPullRequest,
    PipelineDispatchPullResponse,
    PipelineResultCallbackRequest,
)
from app.schemas.data_query_schema import (
    DataQueryRequest,
    DataQueryExportTaskAcceptedResponse,
)
from app.schemas.public_query_export_record_schema import PublicQueryExportRecordRead
from app.schemas.response import ResponseModel, PaginationModel
from app.services.data_service import DataService
from app.core.permissions import require_permissions
from beanie import PydanticObjectId
from datetime import date
from fastapi.responses import StreamingResponse
import pandas as pd
import io
from app.core.dal import get_scope_filter, get_tenant_id, get_tenant_id_or_None
from typing import Optional

router = APIRouter(prefix="/data", tags=["数据管理"])


@router.post(
    "/",
    summary="上传数据",
    description="上传数据（采集端）。权限要求：`data:add`",
    response_model=ResponseModel[DataRead],
)
async def create_data(
    data: DataCreate,
    user=Depends(require_permissions("data:add")),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
):
    try:
        if not getattr(user, "is_superuser", False):
            user_tenant_id = getattr(user, "tenant_id", None)
            if not user_tenant_id:
                raise HTTPException(status_code=400, detail="未分配组织，无法上传数据")
            if data.tenant_id and data.tenant_id != user_tenant_id:
                raise HTTPException(status_code=403, detail="不允许跨组织上传数据")
        data.tenant_id = tenant_id
        r = await DataService.create_data(data, user.email)
        return ResponseModel.ok(r)
    except HTTPException:
        raise
    except Exception:
        raise


@router.post(
    "/insert",
    summary="上传数据",
    description="上传数据（导入）。权限要求：`data:add`",
    response_model=ResponseModel[DataRead],
)
async def insert_data(
    data: DataCreate,
    user=Depends(require_permissions("data:add")),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
):
    try:
        if not getattr(user, "is_superuser", False):
            user_tenant_id = getattr(user, "tenant_id", None)
            if not user_tenant_id:
                raise HTTPException(status_code=400, detail="未分配组织，无法上传数据")
            if data.tenant_id and data.tenant_id != user_tenant_id:
                raise HTTPException(status_code=403, detail="不允许跨组织上传数据")
        data.tenant_id = tenant_id
        r = await DataService.insert_data(data)
        return ResponseModel.ok(r)
    except HTTPException:
        raise
    except Exception:
        raise


@router.post(
    "/direct",
    summary="最小字段上传数据",
    description="只按传入字段直接入库，无需登录。",
    response_model=ResponseModel[DataRead],
)
async def create_direct_data(
    data: DataDirectCreate,
):
    try:
        r = await DataService.create_direct_data(data)
        return ResponseModel.ok(r)
    except HTTPException:
        raise
    except Exception:
        raise


@router.get(
    "/",
    summary="分页查询项目列表",
    description="支持关键字筛选，返回分页结构。权限要求：`data:list`",
    response_model=ResponseModel[PaginationModel[DataRead]],
)
async def list_data(
    current: int = Query(1, ge=1, description="第几页，从 1 开始", example=1),
    size: int = Query(20, ge=1, le=200, description="每页条数", example=20),
    task_id: PydanticObjectId = Query(
        None, description="任务id", example="64b2f9a8d65f9a0012345678"
    ),
    sub_task_id: PydanticObjectId = Query(
        None, description="(子任务)排期id", example="64b2f9a8d65f9a0012345678"
    ),
    project_id: PydanticObjectId = Query(
        None, description="项目id", example="64b2f9a8d65f9a0012345678"
    ),
    start_date: date = Query(None, description="日期", example="2026-01-11"),
    start_time: Optional[str] = Query(
        None,
        description="采集时间区间开始，支持 ISO 时间或 YYYY-MM-DD，可单独传",
        example="2026-03-19T09:21:40.000Z",
    ),
    end_time: Optional[str] = Query(
        None,
        description="采集时间区间结束，支持 ISO 时间或 YYYY-MM-DD，可单独传",
        example="2026-03-19T10:21:40.000Z",
    ),
    email: str = Query(None, description="采集员邮箱", example="xxx@qq.com"),
    workstation: str = Query(None, description="工位号", example="1"),
    scene_type: str = Query(None, description="场景", example="O"),
    task_type: str = Query(None, description="任务类型", example="PRO"),
    task_usage_type: Optional[str] = Query(
        None, description="任务用途类型", example="PROD"
    ),
    user=Depends(require_permissions("data:list")),
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
    out_task_id: str = Query(None, description="任务ID", example="20260202W001"),
    scope_filter=Depends(get_scope_filter("data")),
):
    try:
        r = await DataService.list_data(
            size=size,
            current=current,
            task_id=task_id,
            sub_task_id=sub_task_id,
            project_id=project_id,
            start_date=start_date,
            start_time=start_time,
            end_time=end_time,
            email=email,
            workstation=workstation,
            scene_type=scene_type,
            task_type=task_type,
            task_usage_type=task_usage_type,
            tenant_id=tenant_id,
            out_task_id=out_task_id,
            scope_filter=scope_filter,
        )
        return ResponseModel.ok(r)
    except Exception:
        raise


@router.get(
    "/export",
    summary="数据导出",
    description="根据日期和工位导出。权限要求：`data:list`",
    response_model=None,
)
async def export_data(
    target_date: date = Query(..., description="日期", example="2026-01-11"),
    workstation: str = Query(..., description="工位号", example="1"),
    user=Depends(require_permissions("data:list")),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
    scope_filter=Depends(get_scope_filter("data")),
):
    try:
        rows = await DataService.export(
            target_date=target_date,
            workstation=workstation,
            tenant_id=tenant_id,
            scope_filter=scope_filter,
        )
        df = pd.DataFrame(rows)
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine="openpyxl") as writer:
            df.to_excel(writer, index=False, sheet_name="Data Export")
        processed_data = output.getvalue()
        filename = f"data_export_{target_date}_{workstation}.xlsx"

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
    "/{data_id}",
    summary="数据详情",
    description="根据指定数据id返回所有信息。权限要求：`data:read`",
    response_model=ResponseModel[DataRead],
    dependencies=[Depends(require_permissions("data:read"))],
)
async def get_data(
    data_id: PydanticObjectId = Path(
        ...,
        description="数据id",
        example="64b2f9a8d65f9a0012345678",
    ),
    scope_filter=Depends(get_scope_filter("data")),
):
    try:
        r = await DataService.get_data(data_id, scope_filter=scope_filter)
        return ResponseModel.ok(r)
    except HTTPException:
        raise
    except Exception:
        raise


@router.post(
    "/query_public",
    summary="数据异步导出(给算法)",
    description="按条件异步导出全部匹配数据到TOS，接口立即返回预分配的结果地址。",
    response_model=ResponseModel[DataQueryExportTaskAcceptedResponse],
)
async def query_public_data(
    background_tasks: BackgroundTasks,
    params: Optional[DataQueryRequest] = Body(None, description="查询条件"),
    tenant_id: Optional[PydanticObjectId] = Query(
        None,
        description="租户ID。不传则跨租户查询，并使用系统最早组织的默认上传配置生成导出文件",
    ),
):
    try:
        if params is None:
            params = DataQueryRequest()
        result = await DataService.query_public_data(
            tenant_id, params, background_tasks
        )
        return ResponseModel.ok(result)
    except HTTPException:
        raise
    except Exception:
        raise


@router.get(
    "/query_public/{record_id}",
    summary="查询异步导出进度(给算法)",
    description="根据导出记录ID查询 query_public 导出任务状态。",
    response_model=ResponseModel[PublicQueryExportRecordRead],
)
async def get_query_public_export_record(
    record_id: PydanticObjectId = Path(..., description="导出记录ID"),
):
    try:
        result = await DataService.get_public_query_export_record(record_id)
        return ResponseModel.ok(result)
    except HTTPException:
        raise
    except Exception:
        raise


@router.get(
    "/{data_id}/preview",
    summary="数据预览",
    description="根据指定数据id返回预览所有信息。权限要求：`data:read`",
    response_model=ResponseModel[dict],
    dependencies=[Depends(require_permissions("data:read"))],
)
async def get_data_preview(
    data_id: PydanticObjectId = Path(
        ...,
        description="数据id",
        example="64b2f9a8d65f9a0012345678",
    ),
    scope_filter=Depends(get_scope_filter("data")),
):
    try:
        r = await DataService.transcode_video_by_data_id(
            data_id,
            scope_filter=scope_filter,
        )
        return ResponseModel.ok(r)
    except HTTPException:
        raise
    except Exception:
        raise


@router.put(
    "/",
    summary="数据上传tos后结果回传",
    description="数据上传tos后结果回传。权限要求：`data:add`",
    response_model=ResponseModel[DataRead],
    dependencies=[Depends(require_permissions("data:add"))],
)
async def upload_tos_callback_data(
    data: DataUpdate = Body(
        ...,
        description="要修改的数据信息",
    ),
):
    try:
        data = await DataService.update_data(data)
        return ResponseModel.ok(data)
    except HTTPException:
        raise
    except Exception:
        raise


@router.put(
    "/upload_result",
    summary="数据多上传配置结果回传",
    description=(
        "采集端按上传配置回传上传结果。老字段仍只保存默认配置结果；"
        "所有配置结果都会写入 upload_results。权限要求：`data:add`"
    ),
    response_model=ResponseModel[DataRead],
    dependencies=[Depends(require_permissions("data:add"))],
)
async def upload_config_result_callback_data(
    data: DataUploadResultUpdate = Body(
        ...,
        description="要回传的单个上传配置结果",
    ),
):
    try:
        result = await DataService.update_upload_result(data)
        return ResponseModel.ok(result)
    except HTTPException:
        raise
    except Exception:
        raise


@router.put(
    "/evaluate",
    summary="更新评估结果数据信息",
    description="更新评估结果数据信息。",
    response_model=ResponseModel[DataRead],
)
async def update_evaluate_data(
    data: DataEvaluateUpdate = Body(
        ...,
        description="要修改的数据信息",
    ),
):
    try:
        data = await DataService.update_evaluate_data(data)
        return ResponseModel.ok(data)
    except HTTPException:
        raise
    except Exception:
        raise


@router.delete(
    "/{data_id}",
    summary="删除数据",
    description="逻辑删除指定数据。权限要求：`data:delete`",
    response_model=ResponseModel[str],
)
async def delete_data(
    data_id: PydanticObjectId = Path(
        ...,
        description="数据id",
        example="64b2f9a8d65f9a0012345678",
    ),
    user=Depends(require_permissions("data:delete")),
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
    scope_filter=Depends(get_scope_filter("data")),
):
    try:
        r = await DataService.delete_data(
            data_id=data_id,
            tenant_id=tenant_id,
            scope_filter=scope_filter,
        )
        if r:
            return ResponseModel.ok()
        raise HTTPException(status_code=404, detail="data not found")
    except HTTPException:
        raise
    except Exception:
        raise


@router.post(
    "/evaluate_dispatch_pull",
    summary="评估机主动拉取待离线评估数据",
    description="按时间顺序主动领取待离线评估数据，单次最多返回100条。",
    response_model=ResponseModel[EvaluateDispatchPullResponse],
)
async def evaluate_dispatch_pull(
    data: EvaluateDispatchPullRequest = Body(
        ...,
        description="评估机领取离线评估任务请求",
    ),
):
    try:
        result = await DataService.pull_evaluate_dispatch_data(
            machine_id=data.machine_id,
            limit=data.limit,
        )
        return ResponseModel.ok(EvaluateDispatchPullResponse(**result))
    except HTTPException:
        raise
    except Exception:
        raise


@router.post(
    "/pipeline_dispatch_pull",
    summary="Pipeline机器主动拉取待批跑数据",
    description=(
        "按任务领取待Pipeline批跑数据，单次只返回一个任务下的数据。"
        "候选条件：任务已设置GT，数据evaluate_status=PASS，"
        "pipeline_stage=unlabeled，pipeline_dispatch_status=PENDING或租约过期。"
    ),
    response_model=ResponseModel[PipelineDispatchPullResponse],
)
async def pipeline_dispatch_pull(
    data: PipelineDispatchPullRequest = Body(
        ...,
        description="Pipeline机器领取批跑任务请求",
    ),
):
    try:
        result = await DataService.pull_pipeline_dispatch_data(
            machine_id=data.machine_id,
            limit=data.limit,
        )
        return ResponseModel.ok(PipelineDispatchPullResponse(**result))
    except HTTPException:
        raise
    except Exception:
        raise


@router.put(
    "/pipeline_result_callback",
    summary="Pipeline批跑结果回传",
    description=(
        "Pipeline机器回传单条数据的批跑结果。成功时写入最新切分结果；"
        "失败时未超限则重新进入PENDING，达到重试上限后进入dead_letter。"
    ),
    response_model=ResponseModel[DataRead],
)
async def pipeline_result_callback(
    data: PipelineResultCallbackRequest = Body(
        ...,
        description="Pipeline批跑结果回传参数",
    ),
):
    try:
        result = await DataService.update_pipeline_result(data)
        return ResponseModel.ok(result)
    except HTTPException:
        raise
    except Exception:
        raise


@router.post(
    "/recompute_stats",
    summary="重算任务统计",
    description="按Data重新计算任务统计（可选排期）。权限要求：`data:add`",
    response_model=ResponseModel[dict],
    dependencies=[Depends(require_permissions("data:add"))],
)
async def recompute_stats(
    include_subtask: bool = Query(False, description="是否重算排期统计"),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
):
    try:
        result = await DataService.recompute_task_stats(
            tenant_id, include_subtask=include_subtask
        )
        return ResponseModel.ok(result)
    except Exception:
        raise
