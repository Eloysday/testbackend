from datetime import datetime
from typing import Optional

from beanie import PydanticObjectId
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.models.delivery import DeliveryResult
from app.models.offline_delivery import OfflineDeliveryTaskPlan


class OfflineDeliveryTaskItem(BaseModel):
    task_id: PydanticObjectId = Field(..., description="任务ID")
    planned_count: int = Field(..., gt=0, description="本次计划交付数量")


class OfflineDeliveryCreateRequest(BaseModel):
    company: str = Field(..., description="客户公司名称")
    mobile: str = Field(..., description="客户手机号")
    email: Optional[EmailStr] = Field(None, description="客户邮箱")
    history_order_ids: list[str] = Field(
        default_factory=list, description="参与去重的历史订单编号"
    )
    tasks: list[OfflineDeliveryTaskItem] = Field(
        ..., min_length=1, description="任务列表"
    )
    tenant_id: Optional[PydanticObjectId] = Field(None, description="组织ID")

    @field_validator("company", "mobile", mode="before")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        text = str(value or "").strip()
        if not text:
            raise ValueError("字段不能为空")
        return text

    @field_validator("history_order_ids", mode="before")
    @classmethod
    def normalize_history_order_ids(cls, value):
        values = value or []
        normalized = [str(item).strip() for item in values if str(item).strip()]
        return list(dict.fromkeys(normalized))


class OfflineDeliveryTaskListItem(BaseModel):
    model_config = ConfigDict(json_encoders={PydanticObjectId: str})

    task_id: PydanticObjectId = Field(..., description="任务ID")
    out_task_id: Optional[str] = Field(None, description="任务外部ID")
    name: str = Field(..., description="任务名称")
    scene_name: Optional[str] = Field(None, description="场景名称")
    current_evaluate_pass_data_count: int = Field(..., description="库存数量")


class OfflineDeliveryTaskRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    task_id: PydanticObjectId = Field(..., description="任务ID")
    out_task_id: str = Field(..., description="任务外部ID")
    task_name: str = Field(..., description="任务名称")
    scene_name: Optional[str] = Field(None, description="场景名称")
    planned_count: int = Field(..., description="计划交付数量")


class OfflineDeliveryHistoryItem(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(..., description="主键ID")
    order_id: str = Field(..., description="订单编号")
    company: str = Field(..., description="公司名称")
    mobile: str = Field(..., description="联系电话")
    task_names: list[str] = Field(default_factory=list, description="包含任务名称")
    valid_total_count: int = Field(..., description="有效交付数量")
    estimated_total_amount: float = Field(0, description="预计总金额")
    delivery_status: str = Field(..., description="交付处理状态")
    created_by: Optional[str] = Field(None, description="创建人")
    created_at: datetime = Field(..., description="创建时间")


class OfflineDeliveryPreviewTaskResult(BaseModel):
    model_config = ConfigDict(json_encoders={PydanticObjectId: str})

    task_id: PydanticObjectId = Field(..., description="任务ID")
    out_task_id: str = Field(..., description="任务外部ID")
    task_name: str = Field(..., description="任务名称")
    scene_name: Optional[str] = Field(None, description="场景名称")
    planned_count: int = Field(..., description="计划交付数量")
    filtered_count: int = Field(..., description="过滤数量")
    valid_count: int = Field(..., description="有效数量")


class OfflineDeliveryPreviewRead(BaseModel):
    model_config = ConfigDict(json_encoders={PydanticObjectId: str})

    company: str = Field(..., description="客户公司名称")
    mobile: str = Field(..., description="客户手机号")
    email: Optional[EmailStr] = Field(None, description="客户邮箱")
    estimated_total_amount: float = Field(0, description="预计总金额")
    history_order_ids: list[str] = Field(
        default_factory=list, description="历史订单编号"
    )
    planned_total_count: int = Field(..., description="本次计划交付总量")
    filtered_count: int = Field(..., description="去重过滤数量")
    valid_total_count: int = Field(..., description="最终有效交付数量")
    selected_history_order_count: int = Field(..., description="选定历史订单数量")
    task_results: list[OfflineDeliveryPreviewTaskResult] = Field(
        default_factory=list, description="任务维度结果"
    )


class OfflineDeliveryRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(..., description="主键ID")
    order_id: str = Field(..., description="订单编号")
    tenant_id: PydanticObjectId = Field(..., description="组织ID")
    company: str = Field(..., description="客户公司名称")
    mobile: str = Field(..., description="客户手机号")
    email: Optional[EmailStr] = Field(None, description="客户邮箱")
    task_plans: list[OfflineDeliveryTaskPlan] = Field(
        default_factory=list, description="任务计划"
    )
    planned_total_count: int = Field(..., description="本次计划交付总量")
    filtered_count: int = Field(..., description="去重过滤数量")
    valid_total_count: int = Field(..., description="最终有效交付数量")
    estimated_total_amount: float = Field(0, description="预计总金额")
    history_order_ids: list[str] = Field(
        default_factory=list, description="历史订单编号"
    )
    delivery_status: str = Field(..., description="交付处理状态")
    delivery_message: Optional[str] = Field(None, description="处理进度或失败原因")
    delivery_result: Optional[DeliveryResult] = Field(None, description="打包结果明细")
    task_started_at: Optional[datetime] = Field(None, description="异步任务开始时间")
    task_finished_at: Optional[datetime] = Field(None, description="异步任务结束时间")
    status: str = Field(..., description="订单业务状态")
    created_by: Optional[str] = Field(None, description="创建人")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="更新时间")


class OfflineDeliveryRecordRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(..., description="记录ID")
    offline_delivery_id: PydanticObjectId = Field(..., description="主表ID")
    order_id: str = Field(..., description="订单编号")
    tenant_id: PydanticObjectId = Field(..., description="组织ID")
    task_id: PydanticObjectId = Field(..., description="任务ID")
    out_task_id: str = Field(..., description="任务外部ID")
    task_name: str = Field(..., description="任务名称")
    scene_name: Optional[str] = Field(None, description="场景名称")
    session_path: str = Field(..., description="会话路径")
    status: str = Field(..., description="状态")
    delivery_status: str = Field(..., description="交付状态")
    tos_error: Optional[str] = Field(None, description="TOS失败错误信息")
    published_at: Optional[datetime] = Field(None, description="TOS发布时间")
    failed_at: Optional[datetime] = Field(None, description="TOS失败时间")
    retry_count: int = Field(..., description="TOS重试次数")
    created_at: datetime = Field(..., description="创建时间")
