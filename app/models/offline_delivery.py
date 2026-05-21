from datetime import datetime, timezone
from typing import Optional

from beanie import Document, PydanticObjectId
from pydantic import BaseModel, Field

from app.models.delivery import DeliveryResult


class OfflineDeliveryTaskPlan(BaseModel):
    task_id: PydanticObjectId = Field(..., description="任务ID")
    out_task_id: str = Field(..., description="任务外部ID")
    task_name: str = Field(..., description="任务名称")
    scene_name: Optional[str] = Field(None, description="场景名称")
    planned_count: int = Field(..., description="本次计划交付数量")


class OfflineDelivery(Document):
    order_id: str = Field(..., description="线下交付订单编号")
    tenant_id: PydanticObjectId = Field(..., description="组织ID")
    company: str = Field(..., description="客户公司名称")
    mobile: str = Field(..., description="客户手机号")
    email: Optional[str] = Field(None, description="客户邮箱")
    task_plans: list[OfflineDeliveryTaskPlan] = Field(
        default_factory=list, description="本次交付任务计划"
    )
    planned_total_count: int = Field(default=0, description="本次计划交付总量")
    filtered_count: int = Field(default=0, description="去重过滤数量")
    valid_total_count: int = Field(default=0, description="最终有效交付数量")
    estimated_total_amount: float = Field(default=0, description="预计总金额")
    history_order_ids: list[str] = Field(
        default_factory=list, description="参与去重的历史订单编号"
    )
    delivery_status: str = Field(
        default="PENDING", description="交付处理状态：PENDING/PROCESSING/SUCCESS/FAILED"
    )
    delivery_message: Optional[str] = Field(None, description="处理进度或失败原因")
    delivery_result: Optional[DeliveryResult] = Field(None, description="打包结果明细")
    task_started_at: Optional[datetime] = Field(None, description="异步任务开始时间")
    task_finished_at: Optional[datetime] = Field(None, description="异步任务结束时间")
    status: str = Field(default="NORMAL", description="订单业务状态")
    created_by: Optional[str] = Field(None, description="创建人")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "offline_delivery"
        indexes = [
            [("tenant_id", 1), ("order_id", 1)],
            [("tenant_id", 1), ("company", 1)],
            [("tenant_id", 1), ("mobile", 1)],
            [("tenant_id", 1), ("status", 1), ("created_at", -1)],
            [("tenant_id", 1), ("delivery_status", 1), ("created_at", -1)],
        ]


class OfflineDeliveryRecord(Document):
    offline_delivery_id: PydanticObjectId = Field(..., description="线下交付主表ID")
    order_id: str = Field(..., description="线下交付订单编号")
    tenant_id: PydanticObjectId = Field(..., description="组织ID")
    task_id: PydanticObjectId = Field(..., description="任务ID")
    out_task_id: str = Field(..., description="任务外部ID")
    task_name: str = Field(..., description="任务名称")
    scene_name: Optional[str] = Field(None, description="场景名称")
    session_path: str = Field(..., description="会话路径")
    status: str = Field(default="NORMAL", description="记录状态")
    delivery_status: str = Field(
        default="pending",
        description="交付状态：pending-待交付/published-已交付/tos_failed-交付失败",
    )
    tos_error: Optional[str] = Field(None, description="TOS失败错误信息")
    published_at: Optional[datetime] = Field(None, description="TOS发布时间")
    failed_at: Optional[datetime] = Field(None, description="TOS失败时间")
    retry_count: int = Field(default=0, description="TOS重试次数")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "offline_delivery_record"
        indexes = [
            [("offline_delivery_id", 1), ("out_task_id", 1)],
            [("offline_delivery_id", 1), ("session_path", 1)],
            [("tenant_id", 1), ("session_path", 1)],
            [("tenant_id", 1), ("order_id", 1)],
        ]
