from beanie import Document, Indexed
from typing import Optional
from datetime import datetime, timezone
from pydantic import Field


class Permission(Document):
    code: Indexed(str, unique=True) = Field(
        description="权限代号", example="workstation:read"
    )
    name: str = Field(description="权限名称", example="查看工位信息")
    description: Optional[str] = Field(
        None, description="描述信息", example="可以查看工位的详细信息"
    )
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "permission"
