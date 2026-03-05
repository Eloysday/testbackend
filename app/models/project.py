from datetime import datetime, timezone
from typing import Optional
from beanie import Document, PydanticObjectId
from pydantic import Field


class Project(Document):
    name: str = Field(..., description="项目名称", example="电信项目")
    remark: Optional[str] = Field(None, description="备注", example="电信项目1")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    status: Optional[str] = Field(
        default="NORMAL", description="状态(NORMAL, COMPLETE, CANCEL, DELETE)"
    )
    tenant_id: Optional[PydanticObjectId] = Field(None, description="归属组织id")

    class Settings:
        name = "project"
