from datetime import datetime
from typing import Optional

from beanie import PydanticObjectId
from fastapi import APIRouter, Depends, Query

from app.core.dal import get_tenant_id
from app.core.permissions import require_permissions
from app.schemas.audit_log_schema import AuditLogRead
from app.schemas.response import PaginationModel, ResponseModel
from app.services.audit_service import AUDIT_HIDDEN_MODULES, AUDIT_MODULES, AuditService

router = APIRouter(prefix="/audit_log", tags=["操作日志"])


@router.get(
    "/modules",
    summary="操作日志模块列表",
    description="返回操作日志支持的模块筛选项。权限要求：`audit_log:list`",
    response_model=ResponseModel[list[dict]],
)
async def list_audit_log_modules(
    user=Depends(require_permissions("audit_log:list")),
):
    items = [
        {"label": "全部", "value": "all"},
        *[
            {"label": config["label"], "value": module}
            for module, config in AUDIT_MODULES.items()
            if module not in AUDIT_HIDDEN_MODULES
        ],
    ]
    return ResponseModel.ok(items)


@router.get(
    "/",
    summary="分页查询操作日志",
    description="支持内容、操作人、模块、方法和时间范围筛选。权限要求：`audit_log:list`",
    response_model=ResponseModel[PaginationModel[AuditLogRead]],
)
async def list_audit_logs(
    current: int = Query(1, ge=1, description="第几页，从 1 开始", example=1),
    size: int = Query(20, ge=1, le=200, description="每页条数", example=20),
    kw: str = Query("", description="关键词，匹配路径、操作人、方法和请求内容"),
    operator_email: Optional[str] = Query(None, description="操作人邮箱"),
    module: str = Query("all", description="模块标识，all 表示全部"),
    method: Optional[str] = Query(None, description="HTTP 方法"),
    start_at: Optional[datetime] = Query(None, description="开始时间"),
    end_at: Optional[datetime] = Query(None, description="结束时间"),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
    user=Depends(require_permissions("audit_log:list")),
):
    data = await AuditService.list_logs(
        size=size,
        current=current,
        tenant_id=tenant_id,
        kw=kw,
        operator_email=operator_email,
        module=module,
        method=method,
        start_at=start_at,
        end_at=end_at,
    )
    return ResponseModel.ok(data)
