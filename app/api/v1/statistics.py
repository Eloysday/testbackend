from fastapi import APIRouter, Depends, Query
from app.schemas.statistics_schema import (
    StatisticsInfo,
    DailyStatisticsInfo,
    TaskProgressInfo,
)
from app.schemas.response import ResponseModel
from app.services.statistics_service import StatisticsService
from app.core.permissions import require_permissions
from datetime import date
from app.core.dal import get_tenant_id_or_None
from typing import Optional
from beanie import PydanticObjectId

router = APIRouter(prefix="/statistics", tags=["数据统计"])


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
):
    try:
        data = await StatisticsService.get_statistics_by_date(
            target_date=target_date,
            start_date=start_date,
            end_date=end_date,
            tenant_id=tenant_id,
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
):
    try:
        data = await StatisticsService.get_daily_statistics(
            start_date=start_date, end_date=end_date, tenant_id=tenant_id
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
