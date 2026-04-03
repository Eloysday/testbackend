from datetime import datetime, timezone
from typing import Optional
from beanie import Document, PydanticObjectId
from pydantic import Field


class Company(Document):
    name: str = Field(..., description="外包公司名称", example="XXX公司")
    remark: Optional[str] = Field(None, description="备注", example="电信项目1")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    created_by: Optional[str] = Field(None, description="创建人邮箱")
    status: Optional[str] = Field(
        default="NORMAL", description="状态(NORMAL, COMPLETE, CANCEL, DELETE)"
    )
    tenant_id: PydanticObjectId = Field(..., description="归属组织id")

    class Settings:
        name = "company"
