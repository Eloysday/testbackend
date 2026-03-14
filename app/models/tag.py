from typing import Optional
from datetime import datetime, timezone
from beanie import Document, PydanticObjectId
from pydantic import Field


class Tag(Document):
    name: str = Field(..., description="标签名称")
    code: Optional[str] = Field(None, description="标签编码")
    parent_id: Optional[PydanticObjectId] = Field(None, description="父级标签ID")
    path: str = Field(..., description="路径(物化路径)")
    level: int = Field(..., description="层级")
    sort: int = Field(default=0, description="排序")
    status: str = Field(default="NORMAL", description="状态")
    tenant_id: PydanticObjectId = Field(..., description="归属组织id")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "tag"
        indexes = [
            [("tenant_id", 1), ("path", 1)],
            [("tenant_id", 1), ("parent_id", 1)],
            [("tenant_id", 1), ("code", 1)],
        ]
