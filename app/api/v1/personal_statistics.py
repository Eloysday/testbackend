from datetime import date
from typing import Optional

from beanie import PydanticObjectId
from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.dal import get_scope_filter, get_tenant_id_or_None
from app.core.permissions import require_permissions
from app.services.data_scope_service import DataScopeService
from app.schemas.personal_statistics_schema import (
    PersonalStatisticsBatchReportItem,
    PersonalStatisticsDistributionInfo,
    PersonalStatisticsSummaryInfo,
)
from app.schemas.response import ResponseModel
from app.services.personal_statistics_service import PersonalStatisticsService

router = APIRouter(prefix="/statistics/personal", tags=["个人绩效"])


@router.get(
    "/summary",
    summary="个人统计汇总",
    description="按排期日期和采集员统计个人汇总和每日明细。权限要求：`statistics:daily_total`",
    response_model=ResponseModel[PersonalStatisticsSummaryInfo],
)
async def personal_summary(
    start_date: Optional[date] = Query(None, description="开始日期", example="2026-03-01"),
    end_date: Optional[date] = Query(None, description="结束日期", example="2026-05-01"),
    email: Optional[str] = Query(None, description="采集员邮箱"),
    kw: Optional[str] = Query(None, description="采集员关键词，支持邮箱/姓名/手机号模糊匹配"),
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
    user=Depends(require_permissions("statistics:daily_total")),
    scope_filter=Depends(get_scope_filter("data")),
    subtask_scope_filter=Depends(get_scope_filter("subtask")),
):
    try:
        data = await PersonalStatisticsService.get_personal_summary(
            start_date=start_date,
            end_date=end_date,
            email=email,
            kw=kw,
            tenant_id=tenant_id,
            scope_filter=scope_filter,
            subtask_scope_filter=subtask_scope_filter,
        )
        return ResponseModel.ok(data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception:
        raise


@router.get(
    "/distribution",
    summary="个人/全员单日绩效分布",
    description="传采集员参数时返回个人单日分布，不传时返回全员单日分布。权限要求：`statistics:daily_total`",
    response_model=ResponseModel[PersonalStatisticsDistributionInfo],
)
async def personal_distribution(
    target_date: Optional[date] = Query(None, description="统计日期，默认当天", example="2026-05-01"),
    email: Optional[str] = Query(None, description="采集员邮箱"),
    kw: Optional[str] = Query(None, description="采集员关键词，支持邮箱/姓名/手机号模糊匹配"),
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
    user=Depends(require_permissions("statistics:daily_total")),
    scope_filter=Depends(get_scope_filter("data")),
):
    try:
        data = await PersonalStatisticsService.get_distribution(
            target_date=target_date,
            email=email,
            kw=kw,
            tenant_id=tenant_id,
            scope_filter=scope_filter,
        )
        return ResponseModel.ok(data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception:
        raise


@router.get(
    "/batch_report",
    summary="个人统计批量汇总报告",
    description="按日期区间汇总所有可见采集员表现。权限要求：`statistics:daily_total`",
    response_model=ResponseModel[list[PersonalStatisticsBatchReportItem]],
)
async def batch_report(
    start_date: Optional[date] = Query(None, description="开始日期", example="2026-03-01"),
    end_date: Optional[date] = Query(None, description="结束日期", example="2026-05-01"),
    email: Optional[str] = Query(None, description="采集员邮箱"),
    kw: Optional[str] = Query(None, description="采集员关键词，支持邮箱/姓名/手机号模糊匹配"),
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
    user=Depends(require_permissions("statistics:daily_total")),
    scope_filter=Depends(get_scope_filter("subtask")),
):
    try:
        data = await PersonalStatisticsService.get_batch_report(
            start_date=start_date,
            end_date=end_date,
            email=email,
            kw=kw,
            tenant_id=tenant_id,
            scope_filter=scope_filter,
            scope_context=await DataScopeService.build_scope_context(user),
        )
        return ResponseModel.ok(data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception:
        raise


@router.get(
    "/export/detail",
    summary="导出单人详情",
    description="导出指定采集员在选中日期区间内的每日工作明细。权限要求：`statistics:daily_total`",
    response_model=None,
)
async def export_personal_detail(
    start_date: Optional[date] = Query(None, description="开始日期", example="2026-03-01"),
    end_date: Optional[date] = Query(None, description="结束日期", example="2026-05-01"),
    email: Optional[str] = Query(None, description="采集员邮箱"),
    kw: Optional[str] = Query(None, description="采集员关键词，支持邮箱/姓名/手机号模糊匹配"),
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
    user=Depends(require_permissions("statistics:daily_total")),
    scope_filter=Depends(get_scope_filter("data")),
    subtask_scope_filter=Depends(get_scope_filter("subtask")),
):
    try:
        rows = await PersonalStatisticsService.export_personal_detail_rows(
            start_date=start_date,
            end_date=end_date,
            email=email,
            kw=kw,
            tenant_id=tenant_id,
            scope_filter=scope_filter,
            subtask_scope_filter=subtask_scope_filter,
        )
        return PersonalStatisticsService.build_xlsx_response(
            rows,
            filename="personal_statistics_detail.xlsx",
            sheet_name="Personal Detail",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception:
        raise


@router.get(
    "/export/report",
    summary="批量导出报告",
    description="导出日期区间内所有可见采集员的绩效汇总。权限要求：`statistics:daily_total`",
    response_model=None,
)
async def export_batch_report(
    start_date: Optional[date] = Query(None, description="开始日期", example="2026-03-01"),
    end_date: Optional[date] = Query(None, description="结束日期", example="2026-05-01"),
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
    user=Depends(require_permissions("statistics:daily_total")),
    scope_filter=Depends(get_scope_filter("subtask")),
):
    try:
        rows = await PersonalStatisticsService.export_batch_report_rows(
            start_date=start_date,
            end_date=end_date,
            tenant_id=tenant_id,
            scope_filter=scope_filter,
            scope_context=await DataScopeService.build_scope_context(user),
        )
        return PersonalStatisticsService.build_xlsx_response(
            rows,
            filename="personal_statistics_report.xlsx",
            sheet_name="Personal Report",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception:
        raise
