from datetime import datetime, timezone
from typing import Optional

from beanie import Document, PydanticObjectId
from pydantic import Field


class Team(Document):
    name: str = Field(..., description="小组名称", example="A组")
    tenant_id: PydanticObjectId = Field(..., description="归属组织id")
    team_leader_email: Optional[str] = Field(None, description="督导员邮箱")
    group_leader_email: Optional[str] = Field(None, description="组长邮箱")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    created_by: Optional[str] = Field(None, description="创建人邮箱")

    class Settings:
        name = "team"
        indexes = ["tenant_id", "team_leader_email", "group_leader_email"]
