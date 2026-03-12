from typing import Optional, Literal, List
from datetime import datetime
from pydantic import BaseModel, Field, ConfigDict
from beanie import PydanticObjectId
from app.models.delivery import DeliveryProduct, DeliveryResult


class DeliveryCreate(BaseModel):
    order_id: str = Field(
        ..., description="订单ID（唯一标识一次发布）", example="order_20260309001"
    )
    company: Optional[str] = Field(
        None, description="发布主体-公司名称", example="某某智能科技有限公司"
    )
    mobile: Optional[str] = Field(
        None, description="发布主体-手机号", example="13812345678"
    )
    email: Optional[str] = Field(
        None, description="发布主体-邮箱", example="contact@company.com"
    )
    products: List[DeliveryProduct] = Field(
        ...,
        description="本次发布的产品列表",
        example=[{"out_task_id": "20260202W003", "name": "UMI-基础版", "count": 1000}],
    )
    total_count: int = Field(
        default=0, description="本次发布总条数（所有产品count之和）", example=1000
    )
    tenant_id: Optional[PydanticObjectId] = Field(
        None, description="租户ID（数据隔离）", example="65e8f8f8b8b8b8b8b8b8b8b8"
    )
    remark: Optional[str] = Field(
        None, description="发布备注", example="2026年3月9日批量发布"
    )


class DeliveryRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(
        ..., description="交付id", example="64b2f9a8d65f9a0012345678"
    )
    order_id: str = Field(
        ..., description="订单ID（唯一标识一次发布）", example="order_20260309001"
    )
    company: Optional[str] = Field(
        None, description="发布主体-公司名称", example="某某智能科技有限公司"
    )
    mobile: Optional[str] = Field(
        None, description="发布主体-手机号", example="13812345678"
    )
    email: Optional[str] = Field(
        None, description="发布主体-邮箱", example="contact@company.com"
    )
    products: List[DeliveryProduct] = Field(
        ...,
        description="本次发布的产品列表",
        example=[{"product_id": "prod_001", "name": "UMI-基础版", "count": 1000}],
    )
    total_count: int = Field(
        default=0, description="本次发布总条数（所有产品count之和）", example=1000
    )
    tenant_id: PydanticObjectId = Field(
        ..., description="租户ID（数据隔离）", example="65e8f8f8b8b8b8b8b8b8b8b8"
    )
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="修改时间")
    remark: Optional[str] = Field(
        None, description="发布备注", example="2026年3月9日批量发布"
    )
    deduplication_field: Optional[Literal["company", "mobile", "order_id"]] = Field(
        None,
        description="去重依据字段（三选一）：company-按公司去重/mobile-按手机号去重/email-按邮箱去重",
        example="company",
    )
    deduplication_value: Optional[List[str]] = Field(
        None, description="去重字段对应的值", example="['1366771281', '13828132131']"
    )
    delivery_status: str = Field(
        default="pending",
        description="发布状态：pending-待发布、running-发布中、success-发布成功、failed-发布失败",
        example="running",
    )
    start_time: Optional[datetime] = Field(None, description="开始时间")
    finish_time: Optional[datetime] = Field(None, description="完成时间")
    executed_by: Optional[str] = Field(None, description="交付执行人")
    delivery_result: Optional[DeliveryResult] = Field(None, description="交付结果")
    delivery_result_stage: Optional[str] = Field(
        None, description="cdn数据stage；NORMAL, BACKUP, CLOSE"
    )
    backup_at: Optional[datetime] = Field(None, description="备份时间")
    closed_at: Optional[datetime] = Field(None, description="关闭下载时间")


class DeliveryUpdate(BaseModel):
    remark: Optional[str] = Field(
        None, description="发布备注", example="2026年3月9日批量发布"
    )
    deduplication_field: Optional[Literal["company", "mobile", "order_id"]] = Field(
        None,
        description="去重依据字段（三选一）：company-按公司去重/mobile-按手机号去重/email-按邮箱去重",
        example="company",
    )
    deduplication_value: Optional[List[str]] = Field(
        None, description="去重字段对应的值", example="['1366771281', '13828132131']"
    )
    tenant_id: Optional[PydanticObjectId] = Field(
        None, description="租户ID（数据隔离）", example="65e8f8f8b8b8b8b8b8b8b8b8"
    )


class DeliveryPreviewRequest(BaseModel):
    order_id: str = Field(
        ..., description="订单ID（唯一标识一次发布）", example="order_20260309001"
    )
    products: List[DeliveryProduct] = Field(
        ...,
        description="本次发布的产品列表",
        example=[{"out_task_id": "20260202W003", "name": "UMI-基础版", "count": 1000}],
    )
    deduplication_field: Optional[Literal["company", "mobile", "order_id"]] = Field(
        None, description="去重依据字段"
    )
    deduplication_value: Optional[List[str]] = Field(
        None, description="去重字段对应的值", example="['1366771281', '13828132131']"
    )
    tenant_id: Optional[PydanticObjectId] = Field(
        None, description="租户ID（数据隔离）", example="65e8f8f8b8b8b8b8b8b8b8b8"
    )


class ProductPreview(BaseModel):
    """产品交付预览信息（基于统计计算，非真实查询数据）"""

    out_task_id: str = Field(
        ..., description="关联OutTask任务ID", example="20260202W003"
    )
    name: str = Field(..., description="产品名称", example="UMI-基础版")
    requested: int = Field(..., description="本次请求交付数量", example=1000, ge=0)
    available: int = Field(
        ..., description="该OutTask下合格数据总量（去重前）", example=1500, ge=0
    )
    already_delivered: int = Field(
        ..., description="该客户已交付数量（去重后）", example=200, ge=0
    )
    remaining: int = Field(
        ...,
        description="剩余可交付数量 = available - already_delivered",
        example=1300,
        ge=0,
    )
    will_deliver: int = Field(
        ...,
        description="本次实际将交付数量 = min(requested, remaining)",
        example=1000,
        ge=0,
    )
    error: Optional[str] = Field(
        None,
        description="统计过程中的错误信息（如OutTask不存在）",
        example="OutTask 20260202W003 无数据",
    )


class DeliveryPreview(BaseModel):
    """交付订单预览（用于执行前确认库存状态）"""

    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    order_id: str = Field(..., description="业务订单ID", example="order_20260309001")
    deduplication_field: Optional[Literal["company", "mobile", "order_id"]] = Field(
        None, description="去重依据字段"
    )
    deduplication_value: Optional[List[str]] = Field(
        None, description="去重字段对应的值", example="['某某智能科技有限公司']"
    )
    products: List[ProductPreview] = Field(..., description="各产品的交付预览详情")
    total_requested: int = Field(
        ..., description="请求交付总量（所有产品count之和）", example=3000, ge=0
    )
    total_available: int = Field(
        ...,
        description="实际可交付总量（所有产品will_deliver之和）",
        example=2800,
        ge=0,
    )
    already_delivered_total: int = Field(
        ...,
        description="已交付",
        example=2800,
        ge=0,
    )
    estimated_completion: Optional[str] = Field(
        None, description="预估完成时间或状态说明", example="预计后台任务5分钟内完成"
    )


class DeliveryRecordRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(
        ..., description="记录id", example="64b2f9a8d65f9a0012345678"
    )
    order_id: str = Field(
        ..., description="订单ID（唯一标识一次发布）", example="order_20260309001"
    )
    delivery_id: PydanticObjectId = Field(
        ..., description="交付id", example="64b2f9a8d65f9a0012345678"
    )
    company: Optional[str] = Field(
        None, description="发布主体-公司名称", example="某某智能科技有限公司"
    )
    mobile: Optional[str] = Field(
        None, description="发布主体-手机号", example="13812345678"
    )
    email: Optional[str] = Field(
        None, description="发布主体-邮箱", example="contact@company.com"
    )
    session_path: str = Field(..., description="数据地址", example="")
    out_task_id: str = Field(..., description="任务id", example="")
    tenant_id: PydanticObjectId = Field(
        ..., description="组织id", example="64b2f9a8d65f9a0012345678"
    )
    created_at: datetime = Field(..., description="创建时间")
