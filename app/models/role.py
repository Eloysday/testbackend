from beanie import Document, Indexed
from typing import List, Optional
from datetime import datetime, timezone
from pydantic import Field


class Role(Document):
    code: Indexed(str, unique=True) = Field(description="角色代号", example="manager")
    name: str = Field(description="角色名称", example="管理员")
    description: Optional[str] = Field(
        None, description="描述信息", example="可以管理所有工位"
    )
    permissions: List[str] = Field(default_factory=list, description="拥有的权限列表")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "role"
