from datetime import datetime
from typing import Any, Optional

from beanie import PydanticObjectId
from pydantic import BaseModel, ConfigDict, Field


class AuditLogRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(..., description="日志ID")
    created_at: datetime = Field(..., description="创建时间")
    tenant_id: Optional[PydanticObjectId] = Field(None, description="组织ID")
    operator_id: Optional[PydanticObjectId] = Field(None, description="操作人ID")
    operator_name: Optional[str] = Field(None, description="操作人姓名")
    operator_email: Optional[str] = Field(None, description="操作人邮箱")
    method: str = Field(..., description="HTTP 方法")
    path: str = Field(..., description="请求路径")
    module: str = Field(..., description="模块标识")
    module_label: str = Field(..., description="模块名称")
    query_params: dict[str, Any] = Field(default_factory=dict, description="查询参数")
    request_body: Optional[Any] = Field(None, description="请求体（已脱敏）")
    status_code: int = Field(..., description="响应状态码")
    success: bool = Field(..., description="是否成功")
    duration_ms: int = Field(..., description="请求耗时(毫秒)")
    client_ip: Optional[str] = Field(None, description="客户端IP")
    user_agent: Optional[str] = Field(None, description="User-Agent")
    content_type: Optional[str] = Field(None, description="请求 Content-Type")
