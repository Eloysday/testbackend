from datetime import datetime, timezone, date
from typing import Optional, List
from beanie import Document, PydanticObjectId
from pydantic import Field
from pymongo import IndexModel


class Project(Document):
    name: str = Field(..., description="项目名称", example="电信项目")
    remark: Optional[str] = Field(None, description="备注", example="电信项目1")
    demander: Optional[str] = Field(None, description="需求方", example="某某客户")
    delivery_date: Optional[date] = Field(None, description="交付日期")
    expected_delivery_date: Optional[date] = Field(None, description="期望交付日期")
    production_owner: List[str] = Field(
        default_factory=list,
        description="项目生产主管邮箱列表",
        example=["zhangsan@example.com"],
    )
    delivery_owner: List[str] = Field(
        default_factory=list,
        description="项目交付主管邮箱列表",
        example=["lisi@example.com"],
    )
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    created_by: Optional[str] = Field(None, description="创建人邮箱")
    status: Optional[str] = Field(
        default="NORMAL", description="状态(NORMAL, CLOSE, DELETE)"
    )
    close_reason: Optional[str] = Field(None, description="关闭原因")
    tenant_id: PydanticObjectId = Field(..., description="归属组织id")

    class Settings:
        name = "project"
        indexes = [
            IndexModel(
                [("tenant_id", 1), ("status", 1), ("production_owner", 1)],
                name="idx_project_tenant_status_production_owner",
            ),
            IndexModel(
                [("tenant_id", 1), ("status", 1), ("delivery_owner", 1)],
                name="idx_project_tenant_status_delivery_owner",
            ),
        ]
