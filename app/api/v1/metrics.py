from fastapi import APIRouter, Depends, Query
from datetime import datetime
from app.services.metrics_service import MetricsService
from app.schemas.response import ResponseModel
from app.schemas.metrics_schema import MetricsList
from app.core.permissions import require_permissions

router = APIRouter(prefix="/metrics", tags=["指标数据"])


@router.get(
    "/",
    summary="查询历史指标",
    description="查询历史指标。权限要求：`metrics:list`",
    response_model=ResponseModel[MetricsList],
)
async def list_metrics(
    sn: str = Query(description="设备sn", example="nix_111"),
    start: datetime = Query(
        description="起始时间ISO-8601 字符串", example="2025-12-29T02:46:26.120Z"
    ),
    end: datetime = Query(
        description="结束时间ISO-8601 字符串", example="2025-12-29T02:46:26.120Z"
    ),
    user=Depends(require_permissions("metrics:list")),
):
    try:
        data = await MetricsService.list_metrics(sn=sn, start=start, end=end)
        return ResponseModel.ok(data)
    except Exception as e:
        return ResponseModel.err(str(e))
