from beanie import Document, PydanticObjectId
from datetime import datetime, timezone
from pydantic import Field
from typing import Optional


class Scene(Document):
    code: str = Field(..., description="场景代号", example="O")
    name: str = Field(..., description="场景名称", example="办公室场景")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    status: Optional[str] = Field(
        default="NORMAL", description="状态(NORMAL, COMPLETE, CANCEL, DELETE)"
    )
    tenant_id: Optional[PydanticObjectId] = Field(None, description="归属组织id")

    class Settings:
        name = "scene"
