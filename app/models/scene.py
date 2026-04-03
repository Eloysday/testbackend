from beanie import Document, PydanticObjectId
from datetime import datetime, timezone
from pydantic import Field
from typing import Optional


class Scene(Document):
    code: str = Field(..., description="场景代号", example="O")
    name: str = Field(..., description="场景名称", example="办公室场景")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    created_by: Optional[str] = Field(None, description="创建人邮箱")
    status: Optional[str] = Field(
        default="NORMAL", description="状态(NORMAL, COMPLETE, CANCEL, DELETE)"
    )
    tenant_id: PydanticObjectId = Field(..., description="归属组织id")

    class Settings:
        name = "scene"
