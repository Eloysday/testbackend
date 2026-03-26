from datetime import datetime, timezone, date
from typing import Optional
from beanie import Document, PydanticObjectId
from pydantic import Field


class Project(Document):
    name: str = Field(..., description="项目名称", example="电信项目")
    remark: Optional[str] = Field(None, description="备注", example="电信项目1")
    delivery_date: Optional[date] = Field(None, description="交付日期")
    production_owner: Optional[str] = Field(
        None, description="项目生产主管邮箱", example="zhangsan@example.com"
    )
    delivery_owner: Optional[str] = Field(
        None, description="项目交付主管邮箱", example="lisi@example.com"
    )
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    status: Optional[str] = Field(
        default="NORMAL", description="状态(NORMAL, COMPLETE, CANCEL, DELETE)"
    )
    tenant_id: PydanticObjectId = Field(..., description="归属组织id")

    class Settings:
        name = "project"
