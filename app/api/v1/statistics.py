from fastapi import APIRouter, Depends, Query
from app.schemas.statistics_schema import (
    StatisticsInfo,
    StatisticsOverviewInfo,
    DailyStatisticsInfo,
    TaskProgressInfo,
    DateProgressInfo,
    TodayAvgDurationInfo,
    PassRateSummaryInfo,
    ProjectDataCountInfo,
    TaskUploadSummaryInfo,
)
from app.schemas.response import ResponseModel
from app.services.statistics_service import StatisticsService
from app.core.permissions import require_permissions
from datetime import date
from app.core.dal import get_tenant_id_or_None, get_user_filter
from typing import Optional
from beanie import PydanticObjectId

router = APIRouter(prefix="/statistics", tags=["数据统计"])


@router.get(
    "/overview",
    summary="统一总览统计",
    description="返回总量、即时通过、最终通过、通过率和时长信息；支持指定日期或时间段。权限要求：`statistics:total`",
    response_model=ResponseModel[StatisticsOverviewInfo],
)
async def overview(
    target_date: date = Query(None, description="指定日期", example="2026-01-22"),
    start_date: date = Query(None, description="指定起始日期", example="2026-01-22"),
    end_date: date = Query(None, description="指定截止日期", example="2026-01-29"),
    user=Depends(require_permissions("statistics:total")),
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
):
    try:
        data = await StatisticsService.get_statistics_overview(
            target_date=target_date,
            start_date=start_date,
            end_date=end_date,
            tenant_id=tenant_id,
        )
        return ResponseModel.ok(data)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/total",
    summary="数据总量信息查询",
    description="支持指定日期或时间段。权限要求：`statistics:total`",
    response_model=ResponseModel[StatisticsInfo],
)
async def total(
    target_date: date = Query(None, description="指定日期", example="2026-01-22"),
    start_date: date = Query(None, description="指定起始日期", example="2026-01-22"),
    end_date: date = Query(None, description="指定截止日期", example="2026-01-29"),
    user=Depends(require_permissions("statistics:total")),
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
    user_filter=Depends(get_user_filter),
):
    try:
        data = await StatisticsService.get_statistics_by_date(
            target_date=target_date,
            start_date=start_date,
            end_date=end_date,
            tenant_id=tenant_id,
            user_filter=user_filter,
        )
        return ResponseModel.ok(data)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/daily_total",
    summary="按天统计的数据总量信息查询",
    description="支持指定时间段。权限要求：`statistics:total`",
    response_model=ResponseModel[list[DailyStatisticsInfo]],
)
async def daily_total(
    start_date: date = Query(..., description="指定起始日期", example="2026-01-22"),
    end_date: date = Query(..., description="指定截止日期", example="2026-01-29"),
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
    user=Depends(require_permissions("statistics:daily_total")),
    user_filter=Depends(get_user_filter),
):
    try:
        data = await StatisticsService.get_daily_statistics(
            start_date=start_date, end_date=end_date, tenant_id=tenant_id, user_filter=user_filter
        )
        return ResponseModel.ok(data)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/task_progress",
    summary="任务完成度",
    description="权限要求：`statistics:total`",
    response_model=ResponseModel[TaskProgressInfo],
)
async def task_progress(
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
    user=Depends(require_permissions("statistics:daily_total")),
):
    try:
        data = await StatisticsService.get_task_progress(tenant_id)
        return ResponseModel.ok(data)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/progress_by_date",
    summary="任务进度统计",
    description="支持指定日期或日期区间，不传参数统计全部。权限要求：`statistics:total`",
    response_model=ResponseModel[DateProgressInfo],
)
async def progress_by_date(
    target_date: date = Query(None, description="指定日期", example="2026-01-22"),
    start_date: date = Query(None, description="指定起始日期", example="2026-01-22"),
    end_date: date = Query(None, description="指定截止日期", example="2026-01-29"),
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
    user=Depends(require_permissions("statistics:daily_total")),
):
    try:
        data = await StatisticsService.get_progress_by_date(
            target_date=target_date,
            start_date=start_date,
            end_date=end_date,
            tenant_id=tenant_id,
        )
        return ResponseModel.ok(data)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/today_avg_duration",
    summary="今日人均采集时长",
    description="统计今日人均采集时长。权限要求：`statistics:total`",
    response_model=ResponseModel[TodayAvgDurationInfo],
)
async def today_avg_duration(
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
    user=Depends(require_permissions("statistics:daily_total")),
):
    try:
        data = await StatisticsService.get_today_avg_duration(tenant_id)
        return ResponseModel.ok(data)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/pass_rate",
    summary="合格率汇总",
    description="统计总合格率与今日合格率。权限要求：`statistics:total`",
    response_model=ResponseModel[PassRateSummaryInfo],
)
async def pass_rate_summary(
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
    user=Depends(require_permissions("statistics:daily_total")),
):
    try:
        total = await StatisticsService.get_total_pass_rate(tenant_id)
        today = await StatisticsService.get_today_pass_rate(tenant_id)
        return ResponseModel.ok({"total": total, "today": today})
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/project_total_counts",
    summary="按项目统计采集总数",
    description="统计各项目采集总数。权限要求：`statistics:total`",
    response_model=ResponseModel[list[ProjectDataCountInfo]],
)
async def project_total_counts(
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
    user=Depends(require_permissions("statistics:daily_total")),
):
    try:
        data = await StatisticsService.get_project_total_counts(tenant_id)
        return ResponseModel.ok(data)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/task_upload_summary",
    summary="任务上传汇总",
    description="按 out_task_id 统计上传开始时间、完成时间、总数据量和耗时。权限要求：`statistics:total`",
    response_model=ResponseModel[TaskUploadSummaryInfo],
)
async def task_upload_summary(
    out_task_id: str = Query(..., description="任务外部ID", example="20260202W001"),
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
    user=Depends(require_permissions("statistics:daily_total")),
):
    try:
        data = await StatisticsService.get_task_upload_summary(
            out_task_id=out_task_id,
            tenant_id=tenant_id,
        )
        return ResponseModel.ok(data)
    except Exception as e:
        return ResponseModel.err(str(e))
