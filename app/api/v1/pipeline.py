from typing import Optional

from beanie import PydanticObjectId
from fastapi import APIRouter, Body, Depends, HTTPException, Query

from app.core.dal import get_scope_filter, get_tenant_id
from app.schemas.data_schema import DataRead
from app.schemas.pipeline_schema import (
    PipelineDispatchPullRequest,
    PipelineDispatchPullResponse,
    PipelineHistoryItem,
    PipelineOverviewResponse,
    PipelineReviewRequest,
    PipelineResultCallbackRequest,
)
from app.schemas.response import PaginationModel, ResponseModel
from app.core.permissions import require_permissions
from app.services.pipeline_service import PipelineService

router = APIRouter(prefix="/pipeline", tags=["Pipeline批跑"])


@router.get(
    "/overview",
    summary="Pipeline总览统计",
    description=(
        "按任务维度返回Pipeline总览卡片统计。"
        "口径包括Task总数、未建立GT、运行中、排队中、有失败待处理、GT已更新待重跑。"
        "权限要求：`task:list`"
    ),
    response_model=ResponseModel[PipelineOverviewResponse],
)
async def pipeline_overview(
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
    _user=Depends(require_permissions("task:list")),
    scope_filter=Depends(get_scope_filter("task")),
):
    try:
        result = await PipelineService.get_overview_stats(
            tenant_id=tenant_id,
            scope_filter=scope_filter,
        )
        return ResponseModel.ok(PipelineOverviewResponse(**result))
    except HTTPException:
        raise
    except Exception:
        raise


@router.get(
    "/history",
    summary="按任务分页查询Pipeline批跑历史",
    description=(
        "按任务维度分页返回Pipeline批跑历史摘要。"
        "支持按任务级批次号过滤。权限要求：`task:list`"
    ),
    response_model=ResponseModel[PaginationModel[PipelineHistoryItem]],
)
async def pipeline_history(
    task_id: PydanticObjectId = Query(..., description="任务ID"),
    current: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
    pipeline_batch_id: Optional[int] = Query(
        None, ge=0, description="任务级批次号过滤"
    ),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
    _user=Depends(require_permissions("task:list")),
    scope_filter=Depends(get_scope_filter("task")),
):
    try:
        result = await PipelineService.list_history(
            tenant_id=tenant_id,
            task_id=task_id,
            current=current,
            size=size,
            pipeline_batch_id=pipeline_batch_id,
            scope_filter=scope_filter,
        )
        return ResponseModel.ok(result)
    except HTTPException:
        raise
    except Exception:
        raise


@router.post(
    "/dispatch_pull",
    summary="Pipeline机器主动拉取待批跑数据",
    description=(
        "按任务领取待Pipeline批跑数据，单次只返回一个任务下的数据。"
        "候选条件：任务已设置GT，数据evaluate_status=PASS，"
        "pipeline_stage=unlabeled/failed，pipeline_dispatch_status=PENDING或租约过期。"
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
        result = await PipelineService.pull_dispatch_data(
            machine_id=data.machine_id,
            limit=data.limit,
        )
        return ResponseModel.ok(PipelineDispatchPullResponse(**result))
    except HTTPException:
        raise
    except Exception:
        raise


@router.put(
    "/result_callback",
    summary="Pipeline批跑结果回传",
    description=(
        "Pipeline机器回传单条数据的批跑结果。成功时写入最新切分结果；"
        "失败时未超限则进入failed并重新进入PENDING，达到重试上限后进入dead_letter。"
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
        result = await PipelineService.update_result(data)
        return ResponseModel.ok(result)
    except HTTPException:
        raise
    except Exception:
        raise


@router.put(
    "/review",
    summary="人工核验Pipeline结果",
    description="人工核验切分成功的数据，写入pass/reject及驳回原因。权限要求：`task_gt:set`",
    response_model=ResponseModel[DataRead],
)
async def pipeline_review(
    data: PipelineReviewRequest = Body(
        ...,
        description="Pipeline人工核验参数",
    ),
    user=Depends(require_permissions("task_gt:set")),
):
    try:
        result = await PipelineService.review_result(
            data,
            reviewer_email=getattr(user, "email", None),
        )
        return ResponseModel.ok(result)
    except HTTPException:
        raise
    except Exception:
        raise
