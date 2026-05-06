from typing import List, Optional, Literal
from datetime import datetime, timezone
from beanie import Document, Indexed, PydanticObjectId
from pydantic import BaseModel, Field


# ========== 1. 嵌套模型：产品信息（products 列表项） ==========
class DeliveryProduct(BaseModel):
    out_task_id: str = Field(..., description="产品ID/任务id", example="20260309W001")
    name: str = Field(..., description="产品名称", example="UMI-基础版")
    count: int = Field(
        ..., description="产品发布数量（对应session_path条数）", example=1000
    )


class DeliveryZipResult(BaseModel):
    out_task_id: str = Field(..., description="任务id/商品id", example="20260202W001")
    filename: str = Field(..., description="文件名", example="擦杯子.zip")
    name: str = Field(..., description="任务名/商品名", example="擦杯子")
    cdn_url: str = Field(
        ...,
        description="cdn下载地址",
        example="https://delivery.lumosbot.tech/publish/DEL20260305006/擦杯子.zip",
    )
    size_mb: float = Field(..., description="文件大小", example=122.2)
    session_count: int = Field(..., description="数据条数", example=122)
    file_count: int = Field(..., description="文件数", example=322)


class DeliveryFailedZipResult(BaseModel):
    out_task_id: str = Field(..., description="任务id/商品id", example="20260202W001")
    filename: str = Field(..., description="文件名", example="擦杯子.zip")
    name: str = Field(..., description="任务名/商品名", example="擦杯子")
    size_mb: float = Field(default=0, description="文件大小", example=5120.5)
    error: str = Field(default="", description="失败原因")


class DeliveryResult(BaseModel):
    total_time_sec: float = Field(..., description="总耗时", example=55)
    total_files: int = Field(..., description="总文件数", example=1155)
    failed_count: int = Field(..., description="失败数据条数", example=55)
    success_files: int = Field(..., description="成功文件数", example=1155)
    zip_packages: list[DeliveryZipResult] = Field([], description="压缩包信息")
    failed_packages: list[DeliveryFailedZipResult] = Field(
        [], description="失败压缩包信息"
    )
    package_total_size_mb: float = Field(..., description="总大小", example=155)


# ========== 2. 核心模型：发布主表（Delivery） ==========
class Delivery(Document):
    # 核心业务字段（你要求的）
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
        example=[{"out_task_id": "20260202W002", "name": "UMI-基础版", "count": 1000}],
    )
    status: Optional[str] = Field(
        default="NORMAL", description="状态(NORMAL, COMPLETE, CANCEL, DELETE)"
    )
    # 发布任务元信息（补充必需字段）
    delivery_status: str = Field(
        default="pending",
        description="发布状态：pending-待发布、running-发布中、success-发布成功、failed-发布失败",
        example="running",
    )
    total_count: int = Field(
        default=0, description="本次发布总条数（所有产品count之和）", example=1000
    )
    tenant_id: PydanticObjectId = Field(
        ..., description="租户ID（数据隔离）", example="65e8f8f8b8b8b8b8b8b8b8b8"
    )
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc), description="创建时间"
    )
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    start_time: Optional[datetime] = Field(None, description="开始时间")
    finish_time: Optional[datetime] = Field(None, description="完成时间")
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
    executed_by: Optional[str] = Field(None, description="交付执行人")
    delivery_result: Optional[DeliveryResult] = Field(None, description="交付结果")
    delivery_result_stage: Optional[str] = Field(
        None, description="cdn数据stage；NORMAL, BACKUP, CLOSE"
    )
    backup_at: Optional[datetime] = Field(None, description="备份时间")
    closed_at: Optional[datetime] = Field(None, description="关闭下载时间")

    # ========== MongoDB 配置 ==========
    class Settings:
        name = "delivery"  # 集合名称
        indexes = [
            [("tenant_id", 1), ("order_id", 1)],
            [("company", 1), ("tenant_id", 1)],
            [("mobile", 1), ("tenant_id", 1)],
            [("email", 1), ("tenant_id", 1)],
            [("status", 1), ("created_at", 1)],
        ]


class DeliveryRecord(Document):
    order_id: str = Field(
        ..., description="订单ID（唯一标识一次发布）", example="order_20260309001"
    )
    # 关联发布主表
    delivery_id: PydanticObjectId = Field(
        ..., description="关联的发布ID", example="65e8f8f8b8b8b8b8b8b8b8b8"
    )
    # 发布主体信息（同步自 Publish 表，用于快速过滤）
    company: str = Field(
        ..., description="发布主体-公司名称", example="某某智能科技有限公司"
    )
    mobile: str = Field(..., description="发布主体-手机号", example="13812345678")
    email: str = Field(..., description="发布主体-邮箱", example="contact@company.com")
    # 核心数据：发布的 session_path
    session_path: Indexed(str) = Field(
        ..., description="发布的路径", example="all_raw_data/xxx/session_001"
    )
    # 产品关联：该路径归属的产品ID
    out_task_id: str = Field(
        ..., description="归属产品ID/out_task_id", example="20260202W001"
    )
    # 基础元信息
    tenant_id: PydanticObjectId = Field(..., description="租户ID")
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc), description="发布时间"
    )
    status: Optional[str] = Field(
        default="NORMAL", description="状态(NORMAL, COMPLETE, CANCEL, DELETE)"
    )
    delivery_status: str = Field(
        default="pending",
        description="状态：pending-待发布/published-已发布/tos_failed-发布失败/CANCEL-已取消",
    )
    tos_error: Optional[str] = Field(None, description="TOS失败错误信息")
    published_at: Optional[datetime] = Field(None, description="TOS发布时间")
    failed_at: Optional[datetime] = Field(None, description="TOS失败时间")
    retry_count: int = Field(default=0, description="TOS重试次数")

    # ========== MongoDB 配置 ==========
    class Settings:
        name = "delivery_record"  # 集合名称
        indexes = [
            # 核心复合索引：按「租户+主体+路径」快速过滤已发布路径
            [("tenant_id", 1), ("company", 1), ("session_path", 1)],
            [("tenant_id", 1), ("mobile", 1), ("session_path", 1)],
            [("tenant_id", 1), ("email", 1), ("session_path", 1)],
            # 关联索引：按订单ID/产品ID查询发布路径
            [("delivery_id", 1), ("out_task_id", 1)],
            [("delivery_id", 1), ("session_path", 1)],
        ]
