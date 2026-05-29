from datetime import datetime, timezone
from typing import Optional, Any
from beanie import Document, PydanticObjectId
from pymongo import ASCENDING, DESCENDING, IndexModel
from pydantic import Field


class AuditLog(Document):
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    tenant_id: Optional[PydanticObjectId] = Field(None, description="组织ID")
    operator_id: Optional[PydanticObjectId] = Field(None, description="操作人ID")
    operator_email: Optional[str] = Field(None, description="操作人邮箱")
    method: str = Field(..., description="HTTP 方法")
    path: str = Field(..., description="请求路径")
    module: Optional[str] = Field(None, description="实际业务模块")
    query_params: dict[str, Any] = Field(default_factory=dict, description="查询参数")
    request_body: Optional[Any] = Field(None, description="请求体（已脱敏）")
    status_code: int = Field(..., description="响应状态码")
    success: bool = Field(..., description="是否成功")
    duration_ms: int = Field(..., description="请求耗时(毫秒)")
    client_ip: Optional[str] = Field(None, description="客户端IP")
    user_agent: Optional[str] = Field(None, description="User-Agent")
    content_type: Optional[str] = Field(None, description="请求 Content-Type")

    class Settings:
        name = "audit_log"
        indexes = [
            "created_at",
            "operator_id",
            "tenant_id",
            [("path", 1), ("created_at", -1)],
            IndexModel(
                [("tenant_id", ASCENDING), ("created_at", DESCENDING)],
                name="idx_audit_tenant_created_at",
            ),
            IndexModel(
                [
                    ("tenant_id", ASCENDING),
                    ("module", ASCENDING),
                    ("created_at", DESCENDING),
                ],
                name="idx_audit_tenant_module_created_at",
            ),
            IndexModel(
                [
                    ("tenant_id", ASCENDING),
                    ("path", ASCENDING),
                    ("created_at", DESCENDING),
                ],
                name="idx_audit_tenant_path_created_at",
            ),
            IndexModel(
                [
                    ("tenant_id", ASCENDING),
                    ("operator_email", ASCENDING),
                    ("created_at", DESCENDING),
                ],
                name="idx_audit_tenant_operator_created_at",
            ),
        ]
