from datetime import datetime, timezone
from typing import Optional
from beanie import Document, PydanticObjectId
from pydantic import Field


class Organisation(Document):
    name: str = Field(..., description="客户名称", example="鹿明机器人")
    parent_id: Optional[PydanticObjectId] = Field(
        None, description="上级组织id, 指向上级组织，如果无则为集团顶级"
    )
    level: int = Field(1, description=" 1 = 集团／一级, 2 = 分公司／二级…")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "organisation"
        indexes = ["parent_id"]
