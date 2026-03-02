from datetime import datetime, timezone
from typing import Optional
from beanie import Document
from pydantic import Field


class Tenant(Document):
    name: str = Field(..., description="组织", example="鹿明苏州")
    remark: Optional[str] = Field(None, description="备注", example="鹿明苏州数采厂")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    status: Optional[str] = Field(
        default="NORMAL", description="状态(NORMAL, COMPLETE, CANCEL, DELETE)"
    )

    class Settings:
        name = "tenant"
