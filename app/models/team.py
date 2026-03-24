from datetime import datetime, timezone
from typing import Optional, List
from beanie import Document, PydanticObjectId
from pydantic import Field


class Team(Document):
    name: str = Field(..., description="小组名称", example="A组")
    tenant_id: PydanticObjectId = Field(..., description="归属组织id")
    leader_id: Optional[PydanticObjectId] = Field(None, description="组长用户ID")
    member_ids: List[PydanticObjectId] = Field(
        default_factory=list, description="组员用户ID列表（含组长）"
    )
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "team"
        indexes = ["tenant_id"]
