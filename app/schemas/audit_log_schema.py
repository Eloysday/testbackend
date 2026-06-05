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
    ticket_no: Optional[str] = Field(None, description="工单号")
    target_user_name: Optional[str] = Field(None, description="目标用户姓名")
    target_user_email: Optional[str] = Field(None, description="目标用户邮箱")
    project_name: Optional[str] = Field(None, description="项目名称")
    team_name: Optional[str] = Field(None, description="小组名称")
    task_name: Optional[str] = Field(None, description="任务名称")
    out_task_id: Optional[str] = Field(None, description="任务ID")
    auto_closed_subtask_count: Optional[int] = Field(
        None, description="关闭任务时同时关闭的排期数量"
    )
    delivery_order_id: Optional[str] = Field(None, description="交付订单ID")
    diagnostic_resource_name: Optional[str] = Field(
        None, description="智能诊断分类或问题名称"
    )
    related_user_names: dict[str, str] = Field(
        default_factory=dict, description="相关用户邮箱到姓名的映射"
    )
    role_names: dict[str, str] = Field(
        default_factory=dict, description="角色 code 到名称的映射"
    )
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
