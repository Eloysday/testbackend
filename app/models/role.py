from datetime import datetime, timezone
from typing import List, Optional

from beanie import Document, Indexed
from pydantic import Field

from app.core.data_scope import DATA_SCOPE_SELF, get_default_data_scope_weight


class Role(Document):
    code: Indexed(str, unique=True) = Field(description="角色代号", example="manager")
    name: str = Field(description="角色名称", example="管理员")
    description: Optional[str] = Field(
        None, description="描述信息", example="可以管理所有工位"
    )
    permissions: List[str] = Field(default_factory=list, description="拥有的权限列表")
    data_scope: str = Field(
        default=DATA_SCOPE_SELF,
        description="数据范围",
        example="tenant",
    )
    data_scope_weight: int = Field(
        default_factory=lambda: get_default_data_scope_weight(DATA_SCOPE_SELF),
        description="数据范围权重",
        example=40,
    )
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "role"
